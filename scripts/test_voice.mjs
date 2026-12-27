import assert from 'node:assert/strict'
import { test } from 'node:test'

let capture, spoken, canceled, feedback
const notice = (s) => { feedback = s }
const input = { value: 'Bhai', focus() {} }
const send = {}
const mic = { setAttribute() {}, before() {} }
const form = {
  elements: { message: input },
  querySelector: (key) => key === '.send' ? send : key === '.micStatus' ? null : mic,
}
globalThis.document = {
  querySelector: (key) => key === '#ask' ? form : mic,
  createElement: () => ({ setAttribute() {} }),
}
const data = new Map()
globalThis.sessionStorage = { setItem: (k, v) => data.set(k, v), getItem: (k) => data.get(k) }
globalThis.window = {
  isSecureContext: true, addEventListener() {},
  SpeechRecognition: class {
    start() { capture = this; this.onstart() }
    stop() { this.onend() }
    abort() { this.onend() }
  },
  speechSynthesis: {
    getVoices: () => [{ lang: 'hi-IN' }, { lang: 'en-IN' }],
    speak: (u) => { spoken = u },
    cancel: () => { canceled = true },
  },
}
globalThis.SpeechSynthesisUtterance = window.SpeechSynthesisUtterance = class {
  constructor(text) { this.text = text }
}

const { dictate, readReply, setLanguage, stopVoice } = await import('../frontend/voice.js')

test('dictation preserves the draft and replaces interim segments', () => {
  setLanguage('hi-IN')
  dictate(notice)
  assert.equal(capture.lang, 'hi-IN')
  assert.equal(send.disabled, true)
  capture.onresult({ results: [[{ transcript: 'kuch' }]] })
  capture.onresult({ results: [[{ transcript: 'kuch teekha' }], [{ transcript: 'dikhao' }]] })
  dictate(notice)
  assert.equal(input.value, 'Bhai kuch teekha dikhao')
  assert.equal(send.disabled, false)
  assert.equal(input.readOnly, false)
})

test('a stale callback cannot stop a new session, errors release the input', () => {
  dictate(notice)
  const old = capture
  stopVoice()
  dictate(notice)
  old.onend()
  assert.equal(input.readOnly, true)
  capture.onerror({ error: 'not-allowed' })
  assert.match(feedback, /microphone/)
  assert.equal(input.readOnly, false)
  assert.equal(send.disabled, false)
})

test('read-aloud uses the selected language and stops queued speech', () => {
  setLanguage('en-IN')
  const reply = { message: '₹1,250 for two. ' + 'More details. '.repeat(30) }
  readReply(reply, notice)
  const first = spoken
  assert.match(first.text, /1250 rupees/)
  assert.equal(first.voice.lang, 'en-IN')
  first.onend()
  assert.notEqual(spoken, first)
  const second = spoken
  readReply(reply, notice)
  assert.equal(canceled, true)
  second.onend()
  assert.equal(spoken, second)
})

test('read-aloud follows the latest message even when dictation uses another language', () => {
  setLanguage('hi-IN')
  readReply({ language: 'en', message: 'Your total is ₹250.' }, notice)
  assert.equal(spoken.lang, 'en-IN')
  stopVoice()
  setLanguage('en-IN')
  readReply({ language: 'hinglish', message: 'Total ₹250 hai.' }, notice)
  assert.equal(spoken.lang, 'hi-IN')
  assert.match(spoken.text, /250 rupaye/)
  stopVoice()
})
