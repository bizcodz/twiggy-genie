const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition
const synth = window.speechSynthesis
const $ = (selector) => document.querySelector(selector)
const language = () => sessionStorage.getItem('twiggy.voice') === 'hi-IN' ? 'hi-IN' : 'en-IN'

let recording, speaking
const problems = {
  'not-allowed': 'Allow microphone access in site settings, then try again.',
  'service-not-allowed': 'Speech recognition is blocked by your browser. Try keyboard dictation.',
  'audio-capture': 'No microphone was found. Check the selected input device.',
  'no-speech': 'I didn’t hear anything. Tap the mic and speak after it turns red.',
  network: 'The speech service is offline. Try keyboard dictation or type your request.',
  'language-not-supported': 'Try another voice language or use keyboard dictation.',
}

export function languageControl() {
  if (!Recognition && !synth) return ''
  return `<select id="voiceLanguage" aria-label="Microphone language" title="Microphone language">
    <option value="en-IN">English (IN)</option>
    <option value="hi-IN" ${language() === 'hi-IN' ? 'selected' : ''}>हिन्दी (IN)</option>
  </select>`
}

function toggle(button, active, label) {
  if (!button) return
  button.setAttribute('aria-pressed', String(active))
  button.setAttribute('aria-label', label)
  button.title = label
}

function endInput() {
  const current = recording
  if (!current) return
  recording = null
  clearTimeout(current.timeout)
  current.input.readOnly = false
  current.form.querySelector('.send').disabled = false
  current.form.querySelector('.micStatus')?.remove()
  toggle(current.mic, false, 'Dictate a message')
}

function stopInput() {
  const current = recording
  endInput()
  current?.engine.abort()
}

function endOutput() {
  if (!speaking) return
  toggle(speaking.button, false, 'Read the latest reply')
  speaking = null
}

export function stopVoice() {
  stopInput()
  if (speaking) {
    endOutput()
    synth.cancel()
  }
}

export function setLanguage(value) {
  stopVoice()
  sessionStorage.setItem('twiggy.voice', value)
}

export function dictate(notice) {
  if (recording) {
    const current = recording
    current.engine.stop()
    current.timeout = setTimeout(() => {
      if (recording === current) stopInput()
    }, 1800)
    return
  }
  stopVoice()
  if (!Recognition || !window.isSecureContext)
    return notice('Use keyboard dictation or open this site in a supported HTTPS browser.')
  const form = $('#ask')
  const input = form.elements.message
  const mic = form.querySelector('[data-act="listen"]')
  const draft = input.value.trim()
  try {
    const engine = new Recognition()
    recording = { engine, input, mic, form }
    engine.lang = language()
    engine.interimResults = true
    engine.continuous = false
    input.readOnly = true
    form.querySelector('.send').disabled = true
    const status = document.createElement('small')
    status.setAttribute('role', 'status')
    status.className = 'micStatus'
    status.textContent = 'Starting mic…'
    mic.before(status)
    toggle(mic, true, 'Stop dictation')
    engine.onstart = () => { status.textContent = 'Listening…' }
    engine.onresult = (event) => {
      if (recording?.engine !== engine) return
      const transcript = Array.from(event.results, (part) => part[0].transcript.trim()).join(' ')
      input.value = [draft, transcript].filter(Boolean).join(' ').slice(0, 500)
      input.scrollLeft = input.scrollWidth
    }
    engine.onerror = (event) => {
      if (recording?.engine !== engine) return
      endInput()
      notice(problems[event.error] || 'Dictation stopped. Review the text or type your request.')
    }
    engine.onend = () => {
      if (recording?.engine !== engine) return
      endInput()
      input.focus()
      if (input.value.trim() === draft) notice(problems['no-speech'])
    }
    engine.start()
  } catch {
    endInput()
    notice('Couldn’t start the mic. Check site permissions or use keyboard dictation.')
  }
}

function spokenText(reply) {
  const text = reply.options?.length ? reply.option_prompt : reply.message
  const hindi = reply.language === 'hinglish'
  const choices = reply.options?.map((d, i) => hindi
    ? `${['Pehla', 'Doosra', 'Teesra'][i]}, ${d.name}, ${d.price} rupaye.`
    : `Option ${i + 1}. ${d.name}, ${d.price} rupees.`) || []
  return [text, ...choices].join(' ').replace(/₹([\d,]+)/g, (_, price) => price.replaceAll(',', '') + (hindi ? ' rupaye' : ' rupees'))
    .replace(/(\d+)\/5/g, '$1 out of 5').replace(/★/g, ' stars').replace(/×/g, ' times ')
    .replace(/\bmin\b/g, 'minutes').replaceAll('·', ',')
}

export function readReply(reply, notice) {
  if (speaking) return stopVoice()
  stopInput()
  if (!synth || !window.SpeechSynthesisUtterance) return notice('Read-aloud is unavailable in this browser.')
  const button = $('[data-act="read"]')
  const lang = reply.language === 'hinglish' ? 'hi-IN' : reply.language === 'en' ? 'en-IN' : language()
  const voices = synth.getVoices()
  const voice = voices.find((v) => v.lang.replace('_', '-') === lang) ||
    voices.find((v) => v.lang.startsWith(lang.slice(0, 2)))
  const queue = spokenText(reply).match(/.{1,140}(?:\s|$)/gu) || []
  const job = speaking = { button }
  toggle(button, true, 'Stop reading')
  function next() {
    if (speaking !== job) return
    const part = queue.shift()
    if (!part) return endOutput()
    const utterance = new SpeechSynthesisUtterance(part)
    job.utterance = utterance
    utterance.lang = voice?.lang || lang
    if (voice) utterance.voice = voice
    utterance.onend = next
    utterance.onerror = () => {
      if (speaking !== job) return
      endOutput()
      notice('Read-aloud failed. Check your device voices or try another language.')
    }
    try {
      if (synth.paused) synth.resume()
      synth.speak(utterance)
    } catch {
      utterance.onerror()
    }
  }
  next()
}

window.addEventListener('pagehide', stopVoice)
