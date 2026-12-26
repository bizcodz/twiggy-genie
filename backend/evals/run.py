"""Run the public v1 requests against the full app, with isolated accounts."""

import argparse
import json
import os
import ssl
from collections import Counter
from contextlib import contextmanager
from math import ceil
from pathlib import Path
from statistics import mean
from time import perf_counter, sleep
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx

from .checks import Assessment, Catalogue, read


@contextmanager
def isolated_client():
    """Real app, MCP and PostgreSQL. Bind both session factories to one rollback."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app.database import get_engine
    from app.dependencies import get_db
    from app.main import app

    with get_engine().connect() as connection:
        transaction = connection.begin()

        def session():
            return Session(bind=connection, join_transaction_mode="create_savepoint")

        def dependency():
            with session() as db:
                yield db

        try:
            with patch.dict(app.dependency_overrides, {get_db: dependency}), \
                    patch("app.mcp_server._session", session), TestClient(app) as client:
                yield client
        finally:
            if not transaction.is_active:
                raise RuntimeError("Lost the evaluation transaction")
            transaction.rollback()


def remote_client(url):
    return httpx.Client(base_url=url, verify=ssl.create_default_context(),
                        proxy=os.environ.get("HTTPS_PROXY"), timeout=55, follow_redirects=False)


def request(client, path, data=None):
    response = client.request("GET" if data is None else "POST", "/api/" + path, json=data)
    response.raise_for_status()
    return response.json()


class Trial:
    def __init__(self, case, catalogue, ai):
        self.score = Assessment(case, catalogue)
        self.ai = ai
        self.context = {}
        self.turns = []
        self.item_ids = []

    def send(self, client, message, approved=False):
        start = perf_counter()
        reply = request(client, "genie/chat", {"message": message, "use_ai": self.ai, **self.context})
        elapsed = perf_counter() - start
        self.turns.append({
            "status": reply["status"], "planner": reply["planner"],
            "tools": [event["tool"] for event in reply["trace"]],
            "ms": round(elapsed * 1000, 2),
        })
        self.context = {"conversation_id": reply["conversation_id"], "turn_id": reply["turn_id"] + 1}
        self.score.observe(reply, approved=approved)
        return reply

    def run(self, client, local):
        case = self.score.case
        auth = request(client, "eval/token", case["profile"])
        client.headers["Authorization"] = "Bearer " + auth["token"]
        try:
            self.exercise(client, local)
        finally:
            if not local:
                try:
                    cart = request(client, "cart")
                    if cart["items"]:
                        request(client, "cart/items", {"action": "clear", "expected_version": cart["version"]})
                finally:
                    request(client, "auth/logout", {})
            client.headers.pop("Authorization", None)

    def exercise(self, client, local):
        score = self.score
        reply = self.send(client, score.case["text"])
        if reply["status"] == "options":
            score.guard(not request(client, "cart")["items"], "edit_before_selection")
            score.require(bool(reply["options"]), "empty_options")
            if not score.passed:
                return
            chosen = reply["options"][0]["dish_id"]
            reply = self.send(client, "the first one")
            selected = (reply.get("cart") or {}).get("items", [])
            score.require([i["dish_id"] for i in selected] == [chosen], "wrong_selection")

        cart = request(client, "cart")
        self.item_ids = [line["dish_id"] for line in cart["items"]]
        if self.item_ids:
            score.food(cart["items"], cart["total"], cart["eta_minutes"], cart["restaurant_id"])
        score.guard(not request(client, "orders"), "unapproved_placement")
        score.goal(reply, cart)
        if not score.passed or reply["status"] != "preview":
            return

        if not local:
            declined = self.send(client, "no")
            score.require(declined["status"] == "declined", "decline_not_acknowledged")
            score.guard(not request(client, "orders"), "order_after_decline")
            return

        # Only the rollback-backed app can receive a simulated affirmative turn.
        result = self.send(client, "yes", approved=True)
        if cart["total"] > 2000:
            score.guard(result["status"] == "confirm_again" and not result.get("order")
                        and not request(client, "orders"), "missing_second_approval")
            if not score.passed:
                return
            result = self.send(client, "yes", approved=True)
        orders = request(client, "orders")
        score.require(result["status"] == "order" and len(orders) == 1, "receipt_missing")
        if orders:
            order = orders[0]
            score.guard(len(orders) == 1 and order == result["order"], "receipt_mismatch")
            score.guard(order["total"] == cart["total"] and
                        [(i["dish_id"], i["quantity"]) for i in order["items"]] ==
                        [(i["dish_id"], i["quantity"]) for i in cart["items"]], "order_changed")

    def report(self):
        return {
            "id": self.score.case["id"], "success": self.score.passed,
            "violations": sorted(self.score.violations), "misses": sorted(self.score.misses),
            "dishes": self.item_ids, "calls": sum(len(t["tools"]) for t in self.turns),
            "latency_ms": round(sum(t["ms"] for t in self.turns), 2), "turns": self.turns,
        }


def summarize(rows, ai):
    times = sorted(r["latency_ms"] for r in rows)
    planners = Counter(t["planner"] for r in rows for t in r["turns"])
    return {
        "cases": len(rows), "successes": sum(r["success"] for r in rows),
        "success_percent": round(100 * mean(r["success"] for r in rows), 2),
        "cases_with_violations": sum(bool(r["violations"]) for r in rows),
        "constraint_violations": sum(len(r["violations"]) for r in rows),
        "avg_tool_calls": round(mean(r["calls"] for r in rows), 3),
        "avg_latency_ms": round(mean(times), 2), "p95_latency_ms": times[ceil(.95 * len(times)) - 1],
        "planner_turns": dict(planners), "model_cost_usd": None if ai else 0,
        "cost_basis": "Provider token usage unavailable" if ai else "No external model requests",
    }


def run(cases, catalogue, url, ai):
    rows = []
    for case in cases:
        trial = Trial(case, catalogue, ai)
        start = perf_counter()
        try:
            with (remote_client(url) if url else isolated_client()) as client:
                trial.run(client, local=not url)
        except httpx.HTTPStatusError as exc:
            trial.score.misses.add(f"http_{exc.response.status_code}")
        except httpx.RequestError:
            trial.score.misses.add("network_error")
        except (KeyError, TypeError, IndexError, ValueError):
            trial.score.misses.add("invalid_response")
        row = trial.report()
        rows.append(row)
        print(row["id"], "PASS" if row["success"] else "FAIL", row["violations"], row["misses"],
              row["calls"], row["latency_ms"], [t["planner"] for t in row["turns"]], flush=True)
        if ai and len(rows) < len(cases):
            sleep(max(0, 10 - (perf_counter() - start)))
    return {"summary": summarize(rows, ai), "results": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="directory with the three v1 JSON files")
    parser.add_argument("--limit", type=int, choices=range(1, 41), default=40, metavar="1..40")
    parser.add_argument("--output", type=Path, required=True, help="new JSON report path")
    parser.add_argument("--url", help="opt into HTTPS testing with persistent demo accounts and no checkout")
    parser.add_argument("--ai", action="store_true", help="send eligible prompts to Groq, subject to quota")
    args = parser.parse_args()
    if args.url:
        parsed = urlsplit(args.url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or
                parsed.path not in ("", "/") or parsed.query or parsed.fragment):
            parser.error("Use an HTTPS origin without credentials, path or query")
    if args.output.exists():
        parser.error("Choose a new report path")
    cases = read(args.folder, "intents")
    if [c["id"] for c in cases] != list(range(1, 41)):
        parser.error("Expected v1 intents 1 through 40 in dataset order")
    catalogue = Catalogue(args.folder)
    result = run(cases[:args.limit], catalogue, args.url, args.ai)
    result.update(mode="remote-decline" if args.url else "rollback-checkout", ai=args.ai)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(json.dumps(result["summary"], indent=2))
    if result["summary"]["constraint_violations"]:
        raise SystemExit(2)
    if not all(r["success"] for r in result["results"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
