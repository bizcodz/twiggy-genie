// Only send the bearer to the same-origin API. Keep each tab's demo separate.
export const session = {
  get token() {
    return sessionStorage.getItem('twiggy.session')
  },
  set token(token) {
    sessionStorage.removeItem('twiggy.thread')
    sessionStorage.removeItem('twiggy.ai')
    sessionStorage.removeItem('twiggy.ai.v2')
    if (token) sessionStorage.setItem('twiggy.session', token)
    else sessionStorage.removeItem('twiggy.session')
  },
}

async function request(path, { body, method, signal, stream } = {}) {
  const headers = { Accept: stream ? 'text/event-stream' : 'application/json' }
  if (session.token) headers.Authorization = 'Bearer ' + session.token
  if (body) headers['Content-Type'] = 'application/json'
  const res = await fetch('/api/' + path, {
    method: method || (body ? 'POST' : 'GET'),
    headers,
    body: JSON.stringify(body),
    signal,
    cache: 'no-store',
    redirect: 'error',
  })
  if (res.ok) return res
  const { detail } = await res.json().catch(() => ({}))
  const message = Array.isArray(detail)
    ? detail[0].loc.at(-1) + ' — ' + detail[0].msg
    : detail?.message || detail || 'Service unavailable. Please try again.'
  const error = new Error(message)
  error.status = res.status
  error.code = detail?.code
  throw error
}

export async function api(path, body, method) {
  const response = await request(path, { body, method, signal: AbortSignal.timeout(55000) })
  return response.json()
}

// POST and GET streams need the Authorization header, so use fetch instead of EventSource.
export async function stream(path, body, onEvent, signal) {
  const response = await request(path, { body, signal, stream: true })
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let pending = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      const frames = (pending + value).replaceAll('\r\n', '\n').split('\n\n')
      pending = frames.pop()
      for (const frame of frames) {
        const kind = frame.match(/^event: (.+)$/m)?.[1]
        const data = frame.match(/^data: (.+)$/m)?.[1]
        if (kind && data) onEvent(kind, JSON.parse(data))
      }
    }
  } finally {
    await reader.cancel().catch(() => {})
  }
}
