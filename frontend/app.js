import { api, session, stream } from './api.js'
import {
  active,
  btn,
  cartView,
  composer,
  count,
  details,
  esc,
  explore,
  home,
  icon,
  money,
  ordersView,
  preferences,
  traces,
  tracking,
  turnView,
} from './views.js'
import { profileData, profileForm } from './profile.js'

const $ = (selector) => document.querySelector(selector)
const panel = $('#panel')
const content = $('#content')
const mobileCart = $('#mobileCart')
const demo = { city: 'Bengaluru', diet: 'veg', allergens: ['peanut'], budget: 500 }
const subscriptions = new Map()
const threadKey = 'twiggy.thread'
let user, cart, picks, orders, hits, menu, selectedMenu
let aiAvailable = false
let page = 'home',
  query = {},
  busy = false,
  timer,
  recording
let thread = JSON.parse(sessionStorage.getItem(threadKey) || '[]')
const latest = () => thread.at(-1)
const save = () => sessionStorage.setItem(threadKey, JSON.stringify(thread.slice(-20)))

function notice(text) {
  const el = $('#notice')
  clearTimeout(timer)
  el.textContent = text
  el.hidden = false
  timer = setTimeout(() => (el.hidden = true), 4200)
}

function modal(html, type = '') {
  panel.className = type
  panel.innerHTML = btn('close', 'X', 'Close') + html + '<p role="alert" id="formError"></p>'
  if (!panel.open) panel.showModal()
  panel.scrollTop = 0
}

function fail(error) {
  if (error.status === 401 && error.message !== 'Invalid email or password') {
    session.token = null
    location.reload()
    return
  }
  if (panel.open) $('#formError').textContent = error.message
  else notice(error.message)
}

async function run(action) {
  if (busy) return
  $('#notice').hidden = true
  busy = true
  document.body.classList.add('pending')
  try {
    await action()
  } catch (error) {
    fail(error)
  } finally {
    busy = false
    document.body.classList.remove('pending')
    if (page !== route() && user) navigate()
  }
}

function header() {
  const nav = [
    ['home', 'Sparkles', 'Ask Genie'],
    ['explore', 'Compass', 'Explore'],
    ['orders', 'ReceiptText', 'Orders'],
  ]
  $('nav').innerHTML = nav
    .map(
      ([key, id, text]) =>
        `<a href="#${key}" ${key === page ? 'aria-current="page"' : ''}>${icon(id, 19)}${text}</a>`,
    )
    .join('')
  const guest = user.kind === 'eval'
  $('#account').innerHTML =
    `<button class="location" data-act="prefs" aria-label="Edit preferences in ${esc(user.city)}">
    ${icon('MapPin', 19)} <span><small>${guest ? 'Demo profile' : 'Deliver to'}</small>${esc(user.city)}</span>
    ${icon('ChevronDown', 15)}</button>
    ${
      guest
        ? `<button class="signin" data-act="login">${icon('UserRound', 17)} Sign in</button>`
        : `<button class="avatar round" data-act="prefs" aria-label="Your profile">${esc(user.email[0].toUpperCase())}</button>`
    }`
}

function sidebar() {
  $('#side').innerHTML = cartView(cart) + preferences(user)
  const n = count(cart)
  mobileCart.hidden = n === 0
  mobileCart.innerHTML = `${icon('ShoppingBag', 18)} Cart (${n}) ${n ? '· ' + money(cart.total) : ''}`
  if (panel.open && panel.className === 'drawer') modal(cartView(cart, true), 'drawer')
}

function render() {
  header()
  sidebar()
  if (page === 'explore') content.innerHTML = explore(hits, query, menu)
  else if (page === 'orders') content.innerHTML = ordersView(orders)
  else if (!thread.length) content.innerHTML = home(picks)
  else {
    content.innerHTML = `<section class="box chat">
      <div class="row chatTitle"><h2>${icon('Sparkles', 21)} Ask Genie</h2>
        <button class="link" data-act="new">${icon('Plus', 16)} New chat</button></div>
      <div id="history" role="log">${thread.map((t) => turnView(t, t === latest(), orders)).join('')}</div>
      ${composer(true)}</section>`
    scrollChat()
  }
  if (aiAvailable && $('#ask')) {
    $('#ask').insertAdjacentHTML(
      'afterend',
      `<label class="aiChoice">
      <input type="checkbox" name="useAI" ${sessionStorage.getItem('twiggy.ai') === 'yes' ? 'checked' : ''}>
      <span><b>AI suggestions</b> · Share food requests with Groq. Leave out private details.</span>
    </label>`,
    )
    scrollChat()
  }
}

function scrollChat() {
  const log = $('#history')
  if (log) log.scrollTop = log.scrollHeight
}

function route() {
  return { '#explore': 'explore', '#orders': 'orders' }[location.hash] || 'home'
}

async function navigate() {
  if (busy || !user) return
  await run(async () => {
    panel.close()
    const dest = route()
    try {
      if (dest === 'explore') await search({})
      if (dest === 'orders') await refresh()
      page = dest
      render()
      window.scrollTo(0, 0)
    } catch (err) {
      history.replaceState(null, '', '#' + page)
      throw err
    }
  })
}

function resetChat() {
  window.speechSynthesis?.cancel()
  thread = []
  save()
}

window.matchMedia('(max-width: 960px)').addEventListener('change', () => {
  if (page === 'home' && thread.length) requestAnimationFrame(scrollChat)
})

function markChanged(updated) {
  if (latest() && latest().reply?.cart?.version !== updated.version) {
    latest().invalid = true
    save()
  }
  cart = updated
}

async function edit(change) {
  try {
    const updated = await api('cart/items', { ...change, expected_version: cart.version })
    markChanged(updated)
    if (panel.className !== 'drawer' || !count(cart)) panel.close()
    sidebar()
    if (page === 'home' && thread.length) render()
    if (change.action === 'add') notice('Added to your cart')
  } catch (error) {
    if (error.code === 'STALE_CART') {
      markChanged(await api('cart'))
      render()
    }
    throw error
  }
}

async function search(data) {
  const result = await api('restaurants?' + new URLSearchParams(data))
  menu = null
  hits = result
  query = data
}

async function chat(message) {
  if (!message.trim()) return
  window.speechSynthesis?.cancel()
  recording?.abort()
  panel.close()
  page = 'home'
  history.replaceState(null, '', '#home')
  const last = latest()?.reply
  const body = {
    message: message.trim(),
    turn_id: 1,
    use_ai: aiAvailable && sessionStorage.getItem('twiggy.ai') === 'yes',
  }
  if (last?.conversation_id) {
    body.conversation_id = last.conversation_id
    body.turn_id = last.turn_id + 1
  }
  const turn = { question: body.message, reply: { message: '', trace: [] }, running: 'Connecting' }
  thread.push(turn)
  render()
  window.scrollTo(0, 0)
  const answer = $('#history .answer:last-child')
  let complete = false
  try {
    await stream(
      'genie/chat',
      body,
      (event, data) => {
        if (event === 'error') throw new Error(data.message)
        if (event === 'planning') turn.running = 'planning'
        if (event === 'tool_start') turn.running = data.tool
        if (event === 'tool_end') {
          turn.reply.trace.push(data)
          turn.running = null
        }
        if (event === 'delta') {
          turn.reply.message += data.text
          answer.querySelector('.reply').textContent = turn.reply.message
        } else if (event === 'done') {
          turn.reply = data
          complete = true
        } else {
          const tools = answer.querySelector('.tools')
          const open = tools.querySelector('details')?.open
          tools.innerHTML = traces(turn.reply.trace, turn.running)
          if (open && tools.firstElementChild) tools.firstElementChild.open = true
        }
        scrollChat()
      },
      AbortSignal.timeout(65000),
    )
    if (!complete) throw new Error('Interrupted reply')
    if (turn.reply.cart) cart = turn.reply.cart
    if (turn.reply.order) {
      updateOrder(turn.reply.order)
      cart = await api('cart')
    }
  } catch (error) {
    if (!complete) {
      // An interrupted request may already have committed. Never auto-retry checkout.
      turn.reply.message = 'The reply was interrupted. Check Orders and your cart before trying again.'
      turn.invalid = true
      await refresh().catch(() => {})
    }
    throw error
  } finally {
    const keepOpen = answer.querySelector('.trace')?.open
    turn.running = null
    save()
    render()
    if (keepOpen) {
      const trace = $('#history .answer:last-child .trace')
      if (trace) trace.open = true
    }
    if (!matchMedia('(pointer: coarse)').matches) $('#ask input')?.focus()
  }
}

function updateOrder(order) {
  const index = orders.findIndex((o) => o.order_id === order.order_id)
  if (index < 0) orders.unshift(order)
  else {
    if (orders[index].events.length > order.events.length) return
    orders[index] = order
  }
  document.querySelectorAll('[data-order]').forEach((el) => {
    if (el.dataset.order === order.order_id) el.outerHTML = tracking(order)
  })
  if (active(order)) follow(order)
}

async function follow(order) {
  const id = order.order_id
  if (subscriptions.has(id) || subscriptions.size >= 2) return
  const controller = new AbortController()
  subscriptions.set(id, controller)
  try {
    await stream(
      'orders/' + id + '/events',
      undefined,
      (event, snapshot) => {
        if (event === 'order' && !controller.signal.aborted) updateOrder(snapshot)
      },
      controller.signal,
    )
  } catch (error) {
    if (error.status === 401) fail(error)
    else if (!controller.signal.aborted) notice('Reconnecting to order tracking…')
  } finally {
    if (subscriptions.get(id) === controller) subscriptions.delete(id)
    if (!controller.signal.aborted) setTimeout(syncTracking, 3500)
  }
}

function syncTracking() {
  orders.filter(active).forEach(follow)
}

async function refresh() {
  const [recent, current] = await Promise.all([api('orders'), api('cart')])
  orders = recent
  markChanged(current)
  syncTracking()
}

async function start() {
  try {
    if (!session.token) session.token = (await api('eval/token', demo)).token
    user = await api('auth/me')
    const [suggestions, capabilities] = await Promise.all([
      api('restaurants/picks'),
      api('genie/capabilities').catch(() => ({})),
      refresh(),
    ])
    aiAvailable = capabilities.ai_available === true
    picks = suggestions
    page = route()
    if (page === 'explore') await search({})
    render()
  } catch (error) {
    if (error.status === 401 && session.token) return fail(error)
    user = null
    content.innerHTML =
      '<section class="box blank"><h2>Couldn’t connect to Genie</h2><p>Please check your connection.</p><button class="primary" data-act="retry">Try again</button></section>'
  }
}

async function account(form) {
  const mode = form.dataset.mode
  const data = profileData(form)
  if (mode === 'prefs') {
    await api('auth/me', data, 'PUT')
    resetChat()
  } else {
    const { token } = await api('auth/' + mode, data)
    session.token = token
  }
  history.replaceState(null, '', '#home')
  location.reload()
}

function readReply() {
  const voice = window.speechSynthesis
  if (voice.speaking) return voice.cancel()
  if (recording) recording.abort()
  const sentence = new SpeechSynthesisUtterance(latest().reply.message)
  sentence.lang = 'en-IN'
  sentence.onerror = (event) => {
    if (!['interrupted', 'canceled'].includes(event.error)) notice('No voice available in this browser.')
  }
  voice.speak(sentence)
}

function dictate() {
  window.speechSynthesis?.cancel()
  if (recording) return recording.stop()
  const input = $('#ask input')
  const mic = $('[data-act="listen"]')
  const speech = new (window.SpeechRecognition || window.webkitSpeechRecognition)()
  speech.lang = 'en-IN'
  speech.onresult = (e) => {
    input.value = e.results[0][0].transcript.slice(0, 500)
    input.focus()
  }
  speech.onend = () => {
    recording = null
    mic.classList.remove('recording')
  }
  speech.onerror = () => notice('Voice input unavailable. Type your request instead.')
  speech.start()
  recording = speech
  mic.classList.add('recording')
}

const actions = {
  retry: start,
  close: () => panel.close(),
  cart: () => modal(cartView(cart, true), 'drawer'),
  ask: (d) => chat(d.msg),
  listen: dictate,
  read: readReply,
  new: () => {
    resetChat()
    render()
  },
  add: (d) => edit({ action: 'add', dish_id: d.id, quantity: 1 }),
  minus: (d) => step(d.id, -1),
  plus: (d) => step(d.id, 1),
  clear: () => confirm('Remove everything from this cart?') && edit({ action: 'clear' }),
  review: () => chat('Review order'),
  refresh: async () => {
    await refresh()
    render()
  },
  cancel: async (d) => {
    if (!confirm('Cancel this order?')) return
    try {
      updateOrder(await api('orders/' + d.id + '/cancel', {}))
    } catch (e) {
      await refresh()
      render()
      throw e
    }
  },
  details: async (d) => {
    selectedMenu = await api('restaurants/' + d.rid + '/menu')
    modal(details(selectedMenu, d.id))
  },
  menu: () => {
    panel.close()
    menu = selectedMenu
    hits = menu.items.map((best_match) => ({ ...menu, best_match }))
    page = 'explore'
    history.pushState(null, '', '#explore')
    render()
    window.scrollTo(0, 0)
  },
  back: async () => {
    await search(query)
    render()
  },
  filter: async (d) => {
    const values = { under: 300, max_eta: 30, min_spice: 4, min_rating: 4 }
    const next = { ...query }
    if (next[d.key]) delete next[d.key]
    else next[d.key] = values[d.key]
    await search(next)
    render()
  },
  prefs: () => modal(profileForm(user, 'prefs')),
  login: () => modal(profileForm(user, 'login')),
  signup: () => modal(profileForm(user, 'signup')),
  logout: async () => {
    await api('auth/logout', {})
    session.token = null
    location.reload()
  },
}

function step(id, delta) {
  const quantity = cart.items.find((i) => i.dish_id === id).quantity + delta
  return edit(quantity ? { action: 'set', dish_id: id, quantity } : { action: 'remove', dish_id: id })
}

document.addEventListener('click', (e) => {
  const button = e.target.closest('[data-act]')
  if (button) run(() => actions[button.dataset.act](button.dataset))
})
document.addEventListener(
  'toggle',
  (e) => {
    if (
      e.target.open &&
      e.target.matches('#history .answer:last-child .trace') &&
      window.innerWidth >= 960
    ) {
      const log = $('#history')
      const top = e.target.getBoundingClientRect().top - log.getBoundingClientRect().top
      log.scrollTop += Math.min(Math.max(0, top - 5), log.scrollHeight - log.clientHeight - log.scrollTop)
    }
  },
  true,
)
document.addEventListener('change', (e) => {
  if (e.target.name === 'useAI') sessionStorage.setItem('twiggy.ai', e.target.checked ? 'yes' : 'no')
  if (e.target.name === 'center') $('#coords').hidden = e.target.checked
})
document.addEventListener('submit', (e) => {
  e.preventDefault()
  const form = e.target
  if (form.id === 'ask') run(() => chat(form.elements.message.value))
  if (form.id === 'profile') run(() => account(form))
  if (form.id === 'search')
    run(async () => {
      const next = { ...query, q: form.elements.q.value.trim() }
      if (!next.q) delete next.q
      await search(next)
      render()
    })
})
window.addEventListener('hashchange', navigate)
window.addEventListener('focus', () => {
  if (!user || busy || panel.open) return
  run(async () => {
    const version = cart.version
    await refresh()
    if (cart.version !== version || page === 'orders') render()
  })
})
run(start)
