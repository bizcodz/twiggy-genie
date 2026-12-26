import asyncio
import json
import logging
import re
from contextlib import suppress

from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from ..dependencies import Current, DB
from .agent import run
from .client import Emit, connect
from .llm import configured
from .state import Message, Reply, finish, reserve


router = APIRouter(prefix="/api/genie", tags=["Genie"])
PRIVATE = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
logger = logging.getLogger(__name__)


@router.get("/capabilities")
def capabilities(response: Response):
    response.headers.update(PRIVATE)
    return {"ai_available": configured()}


@router.post("/chat", response_model=Reply, responses={200: {"content": {"text/event-stream": {}}}})
async def chat(body: Message, request: Request, response: Response, identity: Current, db: DB):
    turn = await run_in_threadpool(reserve, db, identity, body)
    response.headers.update(PRIVATE)

    async def process(emit: Emit) -> Reply:
        try:
            async with asyncio.timeout(45):
                async with connect(request.app, request.headers["authorization"], emit) as tools:
                    result = await run(turn, tools, body.message, use_ai=body.use_ai)
        except Exception as exc:
            logger.error("Genie connection failed (%s)", type(exc).__name__)
            turn.confirmation = None
            turn.context = {}
            result = turn.reply("error", "I lost the connection. Check your cart or orders before retrying.")
        return await run_in_threadpool(finish, db, turn, result)

    if "text/event-stream" not in request.headers.get("accept", ""):
        return await process(lambda *_: None)

    async def events():
        queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()

        def emit(kind: str, payload: dict):
            queue.put_nowait((kind, payload))

        async def produce():
            try:
                result = await process(emit)
                for part in re.findall(r"\S+\s*", result.message):
                    emit("delta", {"text": part})
                    await asyncio.sleep(0.015)
                emit("done", result.model_dump(mode="json"))
            except Exception as exc:
                logger.error("Genie stream failed (%s)", type(exc).__name__)
                emit("error", {"message": "Check your cart and order status before retrying."})

        task = asyncio.create_task(produce())
        try:
            emit("start", {"conversation_id": str(turn.id), "turn_id": turn.number})
            while True:
                kind, data = await queue.get()
                yield f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                if kind in {"done", "error"}:
                    return
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(events(), media_type="text/event-stream", headers=PRIVATE)
