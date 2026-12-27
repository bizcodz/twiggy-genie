export const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (char) =>
      ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
      })[char],
  )
export const icon = (id, size = 20) =>
  `<svg class="icon" width="${size}" height="${size}" aria-hidden="true"><use href="/static/assets/icons.svg#${id}"/></svg>`
export const money = (amount) => '₹' + Number(amount).toLocaleString('en-IN')
export const btn = (act, id, label, extra = '') =>
  `<button type="button" class="round" data-act="${act}" title="${label}" aria-label="${label}" ${extra}>${icon(id)}</button>`
export const labels = {
  veg: 'Vegetarian',
  jain: 'Jain',
  eggetarian: 'Eggetarian',
  nonveg: 'Non-vegetarian',
}
const title = (s) => s[0].toUpperCase() + s.slice(1).replaceAll('_', ' ')
const names = (xs) => xs.map((x) => esc(title(x))).join(', ')
const assets = '/static/assets/'
const illustrations = new Map(
  Object.entries({
    'Aloo Paratha': 'paratha',
    'Bhel Puri': 'bhel',
    'Butter Chicken': 'butter-chicken',
    'Chettinad Chicken': 'chettinad',
    'Chicken Kathi Roll': 'kathi',
    'Chilli Paneer': 'chilli',
    'Chocolate Brownie': 'brownie',
    'Chole Bhature': 'chole',
    'Crab Masala': 'crab',
    Dabeli: 'dabeli',
    'Dal Makhani': 'dal',
    'Egg Biryani': 'egg-biryani',
    'Egg Fried Rice': 'egg-fried',
    'Fish Fry': 'fish',
    'Fruit Custard': 'custard',
    'Grilled Chicken Bowl': 'grilled',
    'Gulab Jamun': 'jamun',
    'Hyderabadi Chicken Biryani': 'chicken',
    'Idli Sambar': 'idli',
    'Jeera Rice': 'jeera',
    'Kadai Paneer': 'kadai',
    'Kung Pao Chicken': 'kung',
    'Lemon Rice': 'lemon',
    'Masala Dosa': 'dosa',
    'Medu Vada': 'medu',
    'Millet Khichdi': 'millet',
    'Mutton Biryani': 'mutton',
    'Mysore Masala Dosa': 'mysore',
    'Paneer Biryani': 'paneer-biryani',
    'Paneer Butter Masala': 'butter',
    'Paneer Tikka Salad': 'tikka',
    'Pani Puri': 'puri',
    'Pav Bhaji': 'pav',
    'Peanut Chikki': 'chikki',
    'Prawn Curry': 'prawn',
    'Quinoa Salad': 'quinoa',
    Rasmalai: 'rasmalai',
    'Rava Upma': 'upma',
    'Rogan Josh': 'rogan',
    'Schezwan Fried Rice': 'fried',
    'Sprouts Chaat': 'sprouts',
    'Vada Pav': 'vada',
    'Veg Dum Biryani': 'biryani',
    'Veg Hakka Noodles': 'noodles',
    'Veg Manchurian': 'manchurian',
    'Veg Thali': 'thali',
  }),
)

function photo(name) {
  const key = illustrations.get(name.split(' (')[0])
  return key
    ? `<img src="${assets}${key}.webp" alt="">`
    : `<span class="placeholder">${icon('CookingPot', 44)}</span>`
}

const prompts = [
  ['Flame', 'Something spicy', 'Show me spicy options'],
  ['IndianRupee', 'Under ₹300', 'Show me options under ₹300'],
  ['Timer', 'Within 30 min', 'Show me options within 30 minutes'],
  ['IceCreamBowl', 'Sweet treats', 'Show me desserts'],
]

export function composer(inChat = false) {
  return `<form class="composer" id="ask">
    ${icon('Sparkles', 23)}
    <input name="message" maxlength="500" required autocomplete="off" aria-label="Ask Genie"
      placeholder="${inChat ? 'Ask Genie or change your order…' : 'Tell Genie what you’re craving…'}">
    ${window.SpeechRecognition || window.webkitSpeechRecognition ? btn('listen', 'Mic', 'Dictate a message') : ''}
    <button class="round send" aria-label="Send message">${icon('ArrowUp', 24)}</button>
  </form>`
}

export function home(picks) {
  return `<div class="hero">
    <div class="orbits" aria-hidden="true"></div>
    <div class="intro"><img class="genie" src="${assets}genie.webp" alt="">
    <div class="hello">${icon('Sparkles', 17)} YOUR AI FOOD ASSISTANT</div>
    <h1>What are you<br><em>craving today?</em></h1></div>
    ${composer()}
    <div class="prompts">${prompts
      .map(
        ([id, label, msg]) => `<button data-act="ask" data-msg="${msg}">${icon(id, 17)}${label}</button>`,
      )
      .join('')}</div>
  </div>
  <div class="row heading"><h2>Picks for you</h2>
    <a class="link" href="#explore">Explore all ${icon('ArrowRight', 17)}</a></div>
  <div class="cards picks">${
    picks.length
      ? picks.slice(0, 3).map(card).join('')
      : '<p class="quiet">No matches for this profile. Try adjusting your budget.</p>'
  }</div>`
}

function card({ best_match: d, restaurant_id: id, name }) {
  return `<article class="card">
    <button class="dish" data-act="details" data-id="${esc(d.dish_id)}" data-rid="${esc(id)}">
      <span class="photo">${photo(d.name)}<span class="foodmark ${esc(d.veg_type)}" aria-label="${esc(d.veg_type)}"></span></span>
      <span class="cardBody">
        <strong>${esc(d.name)}</strong>
        <span class="restaurant">${esc(name)}</span>
        <span class="meta"><b>${money(d.price)}</b>
          <span class="rating">${icon('Star', 14)}${d.rating.toFixed(1)}</span>
          ${d.eta_minutes == null ? '' : `<span>${icon('Clock3', 14)} ${d.eta_minutes} min</span>`}
        </span>
      </span>
    </button>
    ${btn('add', 'Plus', 'Add ' + esc(d.name), `data-id="${esc(d.dish_id)}"`)}
  </article>`
}

export function explore(hits, query, menu) {
  return `<div class="row heading flush"><h2>${menu ? esc(menu.name) : 'Explore food'}</h2>
    ${menu ? '<button class="link" data-act="back">All restaurants</button>' : ''}</div>
    ${
      menu
        ? `<p class="quiet">${esc(menu.cuisine)} · ${menu.items.length} dishes that match your profile</p>`
        : `
    <form id="search">${icon('Search')}
      <input name="q" placeholder="Search dishes, cuisines or restaurants" maxlength="100" aria-label="Search food" value="${esc(query.q)}">
      <button class="primary">Search</button>
    </form>
    <div class="filters">${[
      ['under', 'Under ₹300'],
      ['max_eta', 'Within 30 min'],
      ['min_spice', 'Spicy'],
      ['min_rating', '4+ stars'],
    ]
      .map(
        ([key, label]) =>
          `<button data-act="filter" data-key="${key}" aria-pressed="${!!query[key]}">${label}</button>`,
      )
      .join('')}</div>`
    }
    <div class="cards">${
      hits.length
        ? hits.map(card).join('')
        : '<p class="quiet">No matches found. Try another dish or remove a filter.</p>'
    }</div>`
}

export function details(menu, id) {
  const item = menu.items.find((d) => d.dish_id === id)
  if (!item) throw new Error('This dish is no longer available.')
  return `<div class="detailPhoto">${photo(item.name)}</div>
    <h2 id="panelTitle">${esc(item.name)}</h2>
    <button class="link" data-act="menu">${esc(menu.name)} · View menu ${icon('ChevronRight', 16)}</button>
    <p>${item.veg_type === 'egg' ? 'Contains egg' : esc(labels[item.veg_type])} · Spice ${item.spice_level}/5 ${item.jain_friendly ? '· Jain-friendly' : ''}</p>
    <p>Listed allergens · ${names(item.allergens) || 'None listed'}</p>
    <p class="quiet">Images are illustrative. Ingredient data comes from the restaurant catalogue.</p>
    <button class="primary wide" data-act="add" data-id="${esc(id)}">Add to cart · ${money(item.price)}</button>`
}

export function preferences(user) {
  const row = (id, label, value) =>
    `<div class="pref"><i>${icon(id, 17)}</i><span>${label}</span><b>${value}</b></div>`
  return `<section class="box preferences">
    <div class="row"><h3>Your preferences</h3>${btn('prefs', 'PencilLine', 'Edit preferences')}</div>
    ${row('Leaf', 'Diet', esc(labels[user.diet]))}
    ${row('ShieldCheck', 'Avoid', names(user.allergens) || 'None')}
    ${row('Wallet', 'Budget', money(user.budget))}
  </section>`
}

export const count = (cart) => cart.items.reduce((n, i) => n + i.quantity, 0)
export function cartView(cart, drawer = false) {
  const n = count(cart)
  return `<section class="box cart">
    <div class="row cartTitle"><h2 ${drawer ? 'id="panelTitle"' : ''}>${icon('ShoppingBag', 22)} Your cart <small>${n}</small></h2>
      ${n && !drawer ? '<button class="link" data-act="clear">Clear</button>' : ''}</div>
    ${
      !n
        ? `<div class="empty">
      <img src="${assets}basket.webp" alt=""><h3>Your cart is empty</h3>
      <p>Ask Genie for ideas or explore<br>the menu to get started.</p>
      </div>`
        : `
      <div class="row source"><b>${esc(cart.restaurant_name)}</b>${drawer ? '<button class="link" data-act="clear">Clear</button>' : ''}</div>
      ${cart.items
        .map(
          (i) => `<div class="line">
        <div class="thumb">${photo(i.name)}</div>
        <div><b>${esc(i.name)}</b><div class="qty">
        ${btn('minus', i.quantity === 1 ? 'Trash2' : 'Minus', 'Decrease quantity', `data-id="${esc(i.dish_id)}"`)}
        ${i.quantity}${btn('plus', 'Plus', 'Increase quantity', `data-id="${esc(i.dish_id)}"`)}</div></div>
        <b>${money(i.subtotal)}</b></div>`,
        )
        .join('')}
      <div class="totals">
        <div class="row quiet"><span>Estimated delivery</span>${cart.eta_minutes ? cart.eta_minutes + ' min' : 'Set location'}</div>
        <div class="row"><strong>Total</strong><strong>${money(cart.total)}</strong></div>
        <button data-act="review" class="primary wide">Review order ${icon('ArrowRight', 17)}</button>
        <p class="quiet center">Simulated checkout · No payment</p>
      </div>`
    }
  </section>`
}

export const statuses = {
  PLACED: 'Placed',
  ACCEPTED: 'Accepted',
  PREPARING: 'Preparing',
  OUT_FOR_DELIVERY: 'On the way',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
}
export const active = (order) => order && !['CANCELLED', 'DELIVERED'].includes(order.status)
const time = (date) =>
  new Date(date).toLocaleTimeString('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: 'Asia/Kolkata',
  })

export function tracking(order) {
  const id = esc(order.order_id)
  const current = Object.keys(statuses).indexOf(order.status)
  return `<article class="receipt" data-order="${id}">
    <div class="row"><strong>${icon('Bike')} ${esc(statuses[order.status])}</strong>
      <span class="quiet">#${id.slice(0, 8)}</span></div>
    <p>${order.items.map((i) => i.quantity + ' × ' + esc(i.name)).join(' · ')} · <b>${money(order.total)}</b></p>
    ${
      order.status === 'CANCELLED'
        ? ''
        : `<ol class="timeline">
      ${Object.values(statuses)
        .slice(0, 5)
        .map((s, i) => `<li class="${i <= current ? 'reached' : ''}"><i></i>${s}</li>`)
        .join('')}</ol>`
    }
    <div class="row"><span class="quiet">${new Date(order.placed_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' })} · ${time(order.placed_at)} IST · Demo</span>
    ${order.can_cancel ? `<button class="link danger" data-act="cancel" data-id="${id}">Cancel order</button>` : ''}</div>
  </article>`
}

export function ordersView(orders) {
  return `<div class="row heading flush"><h2>Recent orders</h2>${btn('refresh', 'RotateCcw', 'Refresh orders')}</div>
    ${
      orders.length
        ? orders.map(tracking).join('')
        : `<div class="box blank">${icon('ReceiptText', 38)}<h3>No orders yet</h3><p>Once you confirm an order, you can track it here.</p><a href="#home" class="link">Ask Genie</a></div>`
    }`
}

const steps = {
  view_cart: ['Checking your cart', 'Checked your cart'],
  search_restaurants: ['Looking for open restaurants', 'Found restaurants that match'],
  get_menu: ['Checking the menu', 'Checked dishes against your preferences'],
  add_to_cart: ['Updating your cart', 'Updated your cart'],
  preview_order: ['Preparing your preview', 'Prepared your order preview'],
  place_order: ['Checking your approval', 'Placed your order'],
  track_order: ['Checking delivery progress', 'Checked your delivery status'],
  cancel_order: ['Cancelling your order', 'Cancelled your order'],
}

function stepTitle(t) {
  const label = steps[t.tool]
  if (!t.ok) return (label?.[0] || 'This step') + ' stopped'
  if (t.tool === 'place_order' && t.summary === 'Awaiting Second') return 'Requested a second approval'
  if (t.tool === 'search_restaurants' && t.summary.startsWith('0 ')) return 'No matching restaurants'
  return label?.[1] || 'Completed a step'
}

export function traces(trace, running) {
  if (!trace.length && !running) return ''
  const failed = trace.some((t) => !t.ok)
  const pending =
    running === 'planning' ? 'Reading your preferences' : steps[running]?.[0] || 'Getting ready'
  const count = trace.length
  const title = running
    ? pending + '…'
    : failed
      ? 'Genie paused at step ' + count
      : `Genie completed ${count} ${count === 1 ? 'step' : 'steps'}`
  return `<details class="trace ${running ? 'working' : failed ? 'stopped' : ''}">
    <summary>${icon(running ? 'Activity' : failed ? 'CircleAlert' : 'CircleCheck', 16)}
      ${esc(title)} ${icon('ChevronDown', 15)}</summary>
    <ol aria-label="Tool activity">
      ${trace
        .map(
          (t) => `<li class="${t.ok ? '' : 'issue'}">
        <i>${icon(t.ok ? 'Check' : 'CircleAlert', 13)}</i>
        <div><b>${esc(stepTitle(t))}</b>
          <span>${t.ok ? esc(t.summary) : 'Request blocked'}</span></div>
        <code>${esc(t.tool)}</code><small>${esc(t.ms)} ms</small>
      </li>`,
        )
        .join('')}
      ${running ? `<li class="current"><i>${icon('Activity', 13)}</i><b>${esc(pending)}…</b></li>` : ''}
    </ol></details>`
}

export function turnView(turn, latest, orders) {
  const { question, reply: r } = turn
  const current = latest && !turn.invalid
  const hindi = r.language === 'hinglish'
  const o = r.order
  const prompt = esc(r.option_prompt || 'Which of these would you like?')
  const browse = current && (r.options?.length > 1 || r.can_swap || r.separate_cart || r.has_more)
  return `<div class="question">${esc(question)}</div><article class="answer">
    <div class="by"><img src="${assets}mark.svg" alt=""> Genie
      ${r.planner === 'groq' ? `<small class="aiStatus">${r.selection_only ? 'Groq pick' : 'Groq'}</small>` : r.planner === 'fallback' ? '<small class="aiStatus">Using local search</small>' : ''}
      ${latest && r.message && window.speechSynthesis && window.SpeechSynthesisUtterance ? btn('read', 'Volume2', 'Read or stop the latest reply') : ''}
    </div>
    <div class="tools">${traces(r.trace, turn.running)}</div>
    <div class="reply">${r.options?.length && r.option_prompt ? prompt : esc(r.message)}</div>
    ${
      current && r.options?.length
        ? `<div class="options">${r.options
            .map((d, i) => {
              const info = [d.restaurant_name, d.eta_minutes && d.eta_minutes + ' min', 'Spice ' + d.spice_level + '/5', d.rating + '★'].filter(Boolean)
              const row = `<span class="thumb">${photo(d.name)}</span><span>${esc(d.name)}${r.pick_index === i ? ' <em class="pick">Genie’s pick</em>' : ''}
                <small>${esc(info.join(' · '))}</small></span><b>${money(d.price)}</b>`
              if (r.separate_cart) return `<div class="comparison">${row}</div>`
              return `<button data-act="ask" data-msg="${hindi ? ['Pehla', 'Doosra', 'Teesra'][i] : ['The first one', 'The second one', 'The third one'][i]}">
                ${row}${icon('ChevronRight', 17)}</button>`
            })
            .join('')}</div>`
        : ''
    }
    ${browse ? `<div class="actions">
      ${r.options?.length > 1 ? `<button class="secondary" data-act="ask" data-msg="${hindi ? 'Sabse sasta kaunsa hai?' : 'Which one is cheapest?'}">Compare prices</button>
      <button class="secondary" data-act="ask" data-msg="${hindi ? 'Kaunsa sabse jaldi aayega?' : 'Which one is fastest?'}">Fastest delivery</button>` : ''}
      ${r.separate_cart ? '<button class="secondary" data-act="ask" data-msg="Clear cart">Clear cart &amp; show options</button>' : ''}
      ${r.can_swap ? '<button class="secondary" data-act="ask" data-msg="Show swaps">Show replacements</button>' : ''}
      ${r.has_more ? `<button class="secondary" data-act="ask" data-msg="${hindi ? 'Kuch aur dikhao' : 'Show more'}">Show more</button>` : ''}
      ${r.can_swap || r.separate_cart ? `<button class="link" data-act="ask" data-msg="${hindi ? 'Cart rehne do' : 'Keep my cart'}">Keep my cart</button>` : ''}
    </div>` : ''}
    ${
      current && r.preview
        ? `<div class="actions">
      <button class="primary" data-act="ask" data-msg="${hindi ? 'Haan' : 'Yes'}">${r.status === 'confirm_again' ? 'Yes, confirm again' : 'Yes, place order'} · ${money(r.preview.total)}</button>
      <button class="secondary" data-act="ask" data-msg="${hindi ? 'Nahi' : 'No'}">No, keep cart</button>
      <span class="quiet">Simulation · No charge</span></div>`
        : ''
    }
    ${o ? tracking(orders.find((x) => x.order_id === o.order_id) || o) : ''}
  </article>`
}
