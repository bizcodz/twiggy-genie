import assert from 'node:assert/strict'
import { test } from 'node:test'
import { turnView } from '../frontend/views.js'

test('display AI assistance only when the planner supplied it', () => {
  for (const [planner, selection_only, expected] of [
    ['groq', false, 'AI'],
    ['groq', true, 'AI pick'],
    ['fallback', false, 'Local search'],
    ['local', false, null],
  ]) {
    const reply = { planner, selection_only, message: 'A menu suggestion', trace: [] }
    const html = turnView({ question: 'What would you pick?', reply }, false, [])
    const badge = html.match(/<small class="aiStatus[^"]*">([^<]+)<\/small>/)
    assert.equal(badge?.[1] ?? null, expected)
    assert.doesNotMatch(html, /groq/i)
  }
})
