import { esc, labels, icon } from './views.js'

const cities = {
  Bengaluru: [12.9716, 77.5946],
  Chennai: [13.0827, 80.2707],
  Delhi: [28.6139, 77.209],
  Hyderabad: [17.385, 78.4867],
  Mumbai: [19.076, 72.8777],
  Pune: [18.5204, 73.8567],
}
const exclusions = {
  dairy: 'Dairy',
  egg: 'Egg',
  gluten: 'Gluten',
  peanut: 'Peanut',
  shellfish: 'Shellfish',
  soy: 'Soy',
  tree_nut: 'Tree nut',
}
const select = (key, choices, user) => `<select name="${key}">
  ${Object.entries(choices)
    .map(
      ([value, label]) =>
        `<option value="${value}" ${user[key] === value ? 'selected' : ''}>${label}</option>`,
    )
    .join('')}</select>`

export function profileForm(user, mode) {
  const signup = mode === 'signup'
  const edit = mode === 'prefs'
  const registered = user.kind === 'registered'
  const heading = edit ? 'Your preferences' : signup ? 'Create account' : 'Sign in'
  const button = edit ? 'Save preferences' : heading
  const coords = [user.lat, user.lng]
  const custom = coords[0] != null && coords.some((n, i) => n !== cities[user.city][i])
  return `${!edit ? '<img class="authMark" src="/static/assets/mark.svg" alt="">' : ''}<h2 id="panelTitle">${heading}</h2>
    ${
      edit && !registered
        ? `<p class="quiet">You’re using a demo profile in this tab.</p>
      <div class="actions"><button data-act="login" class="secondary">Sign in</button>
      <button data-act="signup" class="secondary">Create account</button></div>`
        : ''
    }
    ${!edit ? '<p class="authIntro">Save your preferences and find your past orders when you return.</p>' : ''}
    <form id="profile" data-mode="${mode}">
      ${
        edit
          ? ''
          : `<label>Email<input name="email" type="email" autocomplete="email" required></label>
      <label>Password<input name="password" type="password" minlength="${signup ? 15 : 1}" maxlength="128" required
        autocomplete="${signup ? 'new-password' : 'current-password'}" placeholder="${signup ? 'At least 15 characters' : ''}"></label>`
      }
      ${
        edit || signup
          ? `
        <label>Delivery city${select('city', Object.fromEntries(Object.keys(cities).map((c) => [c, c])), user)}</label>
        ${
          signup || registered
            ? `
          <label>Delivery address<input name="address" value="${esc(user.address)}" maxlength="300" required></label>
          <label class="check"><input type="checkbox" name="center" ${custom ? '' : 'checked'}> Use city centre for demo ETA</label>
          <div class="pair" id="coords" ${custom ? '' : 'hidden'}>
            <label>Latitude<input name="lat" type="number" min="-90" max="90" step="any" value="${esc(user.lat)}"></label>
            <label>Longitude<input name="lng" type="number" min="-180" max="180" step="any" value="${esc(user.lng)}"></label>
          </div>`
            : ''
        }
        <div class="pair"><label>Diet${select('diet', labels, user)}</label>
          <label>Budget (₹)<input type="number" min="0" max="21474836" required name="budget" value="${user.budget}"></label></div>
        <fieldset><legend>Allergens to avoid</legend>
          ${Object.entries(exclusions)
            .map(
              ([key, label]) =>
                `<label class="check"><input type="checkbox" name="allergens" value="${key}" ${user.allergens.includes(key) ? 'checked' : ''}>${label}</label>`,
            )
            .join('')}
        </fieldset>`
          : ''
      }
      <button class="wide primary">${button}</button>
    </form>
    ${edit && registered ? `<p class="quiet">${esc(user.email)}</p><button class="link" data-act="logout">${icon('LogOut', 16)} Sign out</button>` : ''}
    ${
      !edit
        ? `<div class="authAlt">${signup ? 'Already registered?' : 'New to Twiggy?'}
      <button class="link" data-act="${signup ? 'login' : 'signup'}">${signup ? 'Sign in' : 'Create account'}</button></div>
      <p class="quiet accountNote">Your demo cart and orders stay separate from your account.</p>
      <button class="demoBack" data-act="close">Continue demo</button>`
        : ''
    }`
}

export function profileData(form) {
  const values = new FormData(form)
  const data = Object.fromEntries(values)
  if (values.has('address')) {
    if (!values.has('center') && (!data.lat || !data.lng))
      throw new Error('Enter both coordinates or use the city centre.')
    const [lat, lng] = values.has('center') ? cities[data.city] : [Number(data.lat), Number(data.lng)]
    Object.assign(data, { lat, lng })
    delete data.center
  }
  if (values.has('diet')) {
    data.allergens = values.getAll('allergens')
    data.budget = Number(data.budget)
  }
  return data
}
