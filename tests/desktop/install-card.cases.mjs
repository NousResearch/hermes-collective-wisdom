import assert from 'node:assert/strict'
import test from 'node:test'

// The install suggestion card (`::wisdom-install{id="..."}`): the Desktop half of
// hermes_wisdom_plugin/install_suggest_card.py. Loaded after plugin.test.mjs shares its harness
// through globalThis.__wisdomHarness; the card JSON below is what tests/test_install_suggest_cards.py
// pins on the Python side (desktop_install_card / desktop_install_answer).
const harness = () => globalThis.__wisdomHarness

const ID = 'inst-abcdef123'
const AREA = 'transcript.directives'
const withArea = { sdk: { TRANSCRIPT_DIRECTIVE_AREA: AREA } }
const hash = seed => seed.repeat(64).slice(0, 64)

const pendingCard = {
  state: 'pending', kind: 'install', title: '📥 Your team recommends incident-handoff',
  summary: 'A team skill your organization marked Recommended (v2). Install opens the review first; nothing is installed until you confirm it.',
  items: [{ title: 'incident-handoff', detail: "Summarize an incident for the handoff.\nHermes's reason: You were writing a handoff." }],
  prompt: 'Install it?',
  actions: [{ label: 'Not now', choice: 'dismiss', primary: false, link: false }, { label: 'Install', choice: 'install', primary: true, link: false }, { label: "Don't suggest this skill again", choice: 'never', primary: false, link: true }],
  notice: null
}
const confirmedCard = {
  state: 'confirmed', kind: 'install', reference: 'skill-1@v2', skill: 'incident-handoff', skill_id: 'skill-1', version: 2,
  title: 'Hermes Collective Wisdom', summary: 'incident-handoff: you chose Install.', items: [], actions: [], prompt: null, notice: null
}
const settled = (summary, items = []) => ({ state: 'settled', kind: 'install', title: 'Not installed', summary, items, actions: [], prompt: null, notice: null })
const installedCard = { state: 'settled', kind: 'install', title: 'Hermes Collective Wisdom', summary: 'incident-handoff', items: [{ title: 'Installed', detail: "incident-handoff is installed from your team's catalog." }], actions: [], prompt: null, notice: null }
const STALE = 'This recommendation changed since the card was shown (withdrawn, moved to another version, or already installed). Nothing was installed.'

function installReview(overrides = {}) {
  return {
    operation: 'install', receipt: 'install-receipt', skill_id: 'skill-1', slug: 'incident-handoff', version: 2,
    content_hash: hash('a'), manifest_hash: hash('b'), hashes: { content: hash('a'), manifest: hash('b') },
    files: [{ path: 'SKILL.md', mode: 'file', hash: hash('c'), size: 42 }, { path: 'skill.manifest.json', mode: 'file', hash: hash('d'), size: 64 }],
    compatibility: { outcome: 'compatible', satisfied: ['Hermes >= 0.16'], setup_actions: [], limitations: [], blocked: [] },
    server_checks: {
      security_check: { allowed: true, summary: 'Server security checks passed.', findings: [] },
      professionalism_check: { state: 'unavailable', summary: 'Model review was not requested.', findings: [] }
    },
    local_scan: { allowed: true, verdict: 'allow', summary: 'Local scanner passed.', findings: [] },
    policy: { requested_update_mode: null, requires_explicit_confirmation: true, scan_requires_confirmation: false, compatibility_requires_confirmation: false },
    permitted_actions: ['confirm_install', 'recheck'], allowed: true,
    ...overrides
  }
}
const warningReview = (accepted = false) => installReview({
  local_scan: { allowed: false, verdict: 'warning', summary: 'Local scanner found a warning.', findings: [{ path: 'SKILL.md', detail: 'curl with a token' }] },
  policy: { requested_update_mode: null, requires_explicit_confirmation: true, scan_requires_confirmation: true, compatibility_requires_confirmation: false, accepted_warnings: accepted }
})

// A card server: the suggestion row, the install review and confirm routes, and what each
// choice answers. `rows` records what the Desktop sent.
function installHandler({ card = pendingCard, review = installReview(), confirm, choice } = {}) {
  const sent = { choices: [], reviews: [], confirms: [], views: 0 }
  let current = card
  const handler = (path, options, owner) => {
    if (path === '/views') { sent.views += 1; return { view_id: `view-${sent.views}` } }
    if (path === '/suggestions/desktop-card') return { ready: true }
    if (path.startsWith(`/suggestions/${ID}?`)) return typeof current === 'function' ? current(path) : current
    if (path === `/suggestions/${ID}/choice`) {
      const body = JSON.parse(JSON.stringify(options.body))
      sent.choices.push(body)
      const answer = choice ? choice(body) : defaultChoice(body)
      current = answer
      return answer
    }
    if (path === '/install/review') { sent.reviews.push(JSON.parse(JSON.stringify(options.body))); return typeof review === 'function' ? review(options.body) : review }
    if (path === '/install/confirm') { sent.confirms.push(JSON.parse(JSON.stringify(options.body))); return confirm ? confirm(options.body) : { installed: true, skill_id: 'skill-1', version: 2, state: 'completed' } }
    return harness().baseHandler(path, options, owner)
  }
  return Object.assign(handler, { sent, set: next => { current = next } })
}
function defaultChoice(body) {
  if (body.choice === 'dismiss') return settled("Hermes won't suggest this version of incident-handoff again.")
  if (body.choice === 'never') return settled("Hermes won't suggest incident-handoff again. To undo: /wisdom suggestions allow install:incident-handoff")
  if (body.choice === 'install') return confirmedCard
  if (body.choice === 'cancel') return pendingCard
  if (body.choice === 'installed') return installedCard
  throw new Error(`unexpected choice ${body.choice}`)
}

const installDirective = loaded => loaded.calls.registrations.find(item => item.area === AREA && item.data.name === 'wisdom-install')

async function mountInstall(loaded, props = { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' }) {
  const { React, QueryClient, QueryClientProvider, createRoot, act, settle } = harness()
  const contribution = installDirective(loaded)
  assert.ok(contribution, 'the install directive should be registered')
  const container = document.createElement('div')
  document.body.append(container)
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: 0, retry: false }, mutations: { gcTime: 0, retry: false } } })
  const root = createRoot(container)
  const render = next => act(async () => { root.render(React.createElement(QueryClientProvider, { client }, contribution.data.render(next))) })
  await render(props)
  await settle()
  return { container, render: async next => { await render(next); await settle() }, cleanup: async () => { await act(async () => root.unmount()); container.remove() } }
}

const buttons = mounted => [...mounted.container.querySelectorAll('button')]
const button = (mounted, name) => buttons(mounted).filter(item => item.textContent === name).at(-1)
const card = mounted => mounted.container.querySelector('[data-testid="wisdom-install-card"]')
const restPaths = loaded => loaded.calls.rest.map(([path]) => path)

test('the install directive registers beside the share directive with one shared check-in', async () => {
  const stock = await harness().loadPlugin(installHandler())
  assert.equal(stock.calls.registrations.some(item => item.area === AREA), false)
  stock.dispose()
  const loaded = await harness().loadPlugin(installHandler(), withArea)
  const names = loaded.calls.registrations.filter(item => item.area === AREA).map(item => item.data.name)
  assert.deepEqual(names, ['wisdom-share', 'wisdom-install'])
  assert.equal(loaded.calls.rest.filter(([path, options]) => path === '/suggestions/desktop-card' && options.method === 'POST').length, 1)
  loaded.dispose()
})

test('pending install card shows the recommendation, Not now, Install and the quiet Never link', async () => {
  const handler = installHandler()
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  const view = card(mounted)
  assert.ok(view, 'the install card has its own test id')
  assert.equal(mounted.container.querySelector('[data-testid="wisdom-share-card"]'), null)
  assert.match(view.textContent, /📥 Your team recommends incident-handoff/)
  assert.match(view.textContent, /nothing is installed until you confirm it/)
  assert.match(view.textContent, /Summarize an incident for the handoff\./)
  assert.match(view.textContent, /Hermes's reason: You were writing a handoff\./)
  const question = [...view.querySelectorAll('p')].find(item => item.textContent === 'Install it?')
  assert.ok(question, 'the question line is shown')
  const [row, linkRow] = [...view.querySelectorAll('div.justify-end')]
  assert.deepEqual([...row.querySelectorAll('button')].map(item => [item.textContent, item.dataset.variant]), [['Not now', 'secondary'], ['Install', 'default']])
  assert.deepEqual([...linkRow.querySelectorAll('button')].map(item => [item.textContent, item.dataset.variant]), [["Don't suggest this skill again", 'link']])
  assert.ok(question.compareDocumentPosition(row) & 4, 'question comes before the buttons')
  const read = loaded.calls.rest.find(([path]) => path.startsWith(`/suggestions/${ID}?`))[0]
  assert.match(read, /session_id=chat-7/)
  assert.equal(restPaths(loaded).includes('/install/review'), false, 'showing the card opens no review')
  await mounted.cleanup()
  loaded.dispose()
})

for (const [label, choice, expected] of [['Not now', 'dismiss', /won't suggest this version of incident-handoff again/], ["Don't suggest this skill again", 'never', /won't suggest incident-handoff again\. To undo: \/wisdom suggestions allow install:incident-handoff/]]) {
  test(`${label} posts ${choice} for the owning chat and settles the card`, async () => {
    const handler = installHandler()
    const loaded = await harness().loadPlugin(handler, withArea)
    const mounted = await mountInstall(loaded)
    await harness().click(button(mounted, label))
    assert.deepEqual(handler.sent.choices.map(body => [body.choice, body.session_id]), [[choice, 'chat-7']])
    assert.match(card(mounted).textContent, /Not installed/)
    assert.match(card(mounted).textContent, expected)
    assert.equal(buttons(mounted).length, 0)
    assert.deepEqual(handler.sent.reviews, [])
    await mounted.cleanup()
    loaded.dispose()
  })
}

test('Install turns the card into the install review and installs only on the second Install', async () => {
  const handler = installHandler()
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  await harness().click(button(mounted, 'Install'))
  assert.deepEqual(handler.sent.choices.map(body => body.choice), ['install'], 'the backend rereads the row on install')
  assert.deepEqual(handler.sent.reviews.map(body => [body.reference, body.accept_warnings]), [['skill-1@v2', false]])
  const view = card(mounted)
  const review = view.querySelector('aside[aria-label="Exact action review"]')
  assert.ok(review, 'the install review is hosted inside the card')
  assert.match(review.textContent, /Install review/)
  assert.match(review.textContent, /ready to confirm/)
  assert.match(review.textContent, /incident-handoff/)
  assert.match(review.textContent, /files2/)
  assert.match(review.textContent, /Hermes >= 0\.16/)
  assert.match(review.textContent, /Local scanner/)
  assert.match(review.textContent, /Server security/)
  assert.deepEqual(buttons(mounted).map(item => item.textContent), ['Cancel', 'Install'])
  assert.deepEqual(handler.sent.confirms, [], 'nothing is installed before the second Install')
  await harness().click(button(mounted, 'Install'))
  assert.equal(handler.sent.confirms.length, 1)
  assert.equal(handler.sent.confirms[0].receipt, 'install-receipt')
  assert.equal(handler.sent.confirms[0].accept_partial, false)
  assert.equal(handler.sent.confirms[0].view_id, handler.sent.reviews[0].view_id, 'confirmed through the view that froze the receipt')
  assert.deepEqual(handler.sent.choices.map(body => body.choice), ['install', 'installed'], 'the row is settled after the executor applied')
  assert.match(card(mounted).textContent, /Installed/)
  assert.match(card(mounted).textContent, /installed from your team's catalog/)
  assert.equal(buttons(mounted).length, 0)
  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ incident-handoff installed')
  assert.deepEqual(loaded.calls.navigate, [], 'the user never leaves the chat')
  await mounted.cleanup()
  loaded.dispose()
})

test('scanner warnings must be acknowledged in the card and bind to the exact findings', async () => {
  let reviews = 0
  const handler = installHandler({ review: body => { reviews += 1; return warningReview(body.accept_warnings === true) } })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  await harness().click(button(mounted, 'Install'))
  const view = card(mounted)
  assert.match(view.textContent, /curl with a token/)
  assert.match(view.textContent, /Before you continue/)
  assert.ok(button(mounted, 'Install').disabled, 'warnings block Install until acknowledged')
  assert.ok(button(mounted, 'Continue review').disabled, 'the acknowledgement is a checkbox, then Continue review')
  await harness().click(view.querySelector('[aria-label="Acknowledge install scanner warnings"]'))
  assert.equal(button(mounted, 'Continue review').disabled, false)
  await harness().click(button(mounted, 'Continue review'))
  assert.equal(reviews, 2)
  assert.equal(handler.sent.reviews[1].accept_warnings, true)
  assert.equal(handler.sent.reviews[1].reference, 'skill-1@v2')
  assert.equal(button(mounted, 'Install').disabled, false)
  assert.deepEqual(handler.sent.confirms, [])
  await harness().click(button(mounted, 'Install'))
  assert.equal(handler.sent.confirms.length, 1)
  assert.deepEqual(handler.sent.choices.map(body => body.choice), ['install', 'installed'])
  await mounted.cleanup()
  loaded.dispose()
})

test('changed package or findings after acknowledgement cannot be confirmed with the old acknowledgement', async () => {
  let reviews = 0
  const handler = installHandler({ review: body => {
    reviews += 1
    const value = warningReview(body.accept_warnings === true)
    return reviews === 1 ? value : { ...value, content_hash: hash('z'), hashes: { content: hash('z'), manifest: hash('b') } }
  } })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  await harness().click(button(mounted, 'Install'))
  await harness().click(card(mounted).querySelector('[aria-label="Acknowledge install scanner warnings"]'))
  await harness().click(button(mounted, 'Continue review'))
  assert.equal(reviews, 2)
  assert.ok(button(mounted, 'Install').disabled, 'the changed package is not confirmable on the old acknowledgement')
  assert.deepEqual(handler.sent.confirms, [])
  assert.ok(loaded.calls.notify.some(item => item.kind === 'error' && /acknowledge/i.test(item.message)), 'the user is told to review the new facts')
  await mounted.cleanup()
  loaded.dispose()
})

test('Cancel in the review posts cancel and brings the three choices back without installing', async () => {
  const handler = installHandler()
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  await harness().click(button(mounted, 'Install'))
  assert.ok(card(mounted).querySelector('aside[aria-label="Exact action review"]'))
  await harness().click(button(mounted, 'Cancel'))
  assert.deepEqual(handler.sent.choices.map(body => body.choice), ['install', 'cancel'])
  assert.equal(card(mounted).querySelector('aside'), null)
  assert.deepEqual(buttons(mounted).map(item => item.textContent), ['Not now', 'Install', "Don't suggest this skill again"])
  assert.deepEqual(handler.sent.confirms, [])
  await mounted.cleanup()
  loaded.dispose()
})

test('a recommendation that changed closes the card on Install and opens no review', async () => {
  const handler = installHandler({ choice: () => settled(STALE) })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  await harness().click(button(mounted, 'Install'))
  assert.deepEqual(handler.sent.choices.map(body => body.choice), ['install'])
  assert.match(card(mounted).textContent, /Nothing was installed\./)
  assert.deepEqual(handler.sent.reviews, [])
  assert.deepEqual(handler.sent.confirms, [])
  assert.equal(buttons(mounted).length, 0)
  await mounted.cleanup()
  loaded.dispose()
})

test('a reloaded chat restores the in-card review of a confirmed row', async () => {
  const handler = installHandler({ card: confirmedCard })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  assert.ok(card(mounted).querySelector('aside[aria-label="Exact action review"]'))
  assert.deepEqual(handler.sent.reviews.map(body => body.reference), ['skill-1@v2'])
  assert.deepEqual(handler.sent.choices, [])
  await mounted.cleanup()
  loaded.dispose()
})

test('a failed confirm keeps the review in the card and settles nothing', async () => {
  const handler = installHandler({ confirm: () => { throw Object.assign(new Error('executor refused'), { status: 409 }) } })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  await harness().click(button(mounted, 'Install'))
  await harness().click(button(mounted, 'Install'))
  assert.equal(handler.sent.confirms.length, 1)
  assert.deepEqual(handler.sent.choices.map(body => body.choice), ['install'], 'no installed without a completed install')
  assert.ok(card(mounted).querySelector('aside[aria-label="Exact action review"]'), 'the review stays')
  assert.ok(loaded.calls.notify.some(item => item.kind === 'error'))
  assert.doesNotMatch(card(mounted).textContent, /installed from your team's catalog/)
  await mounted.cleanup()
  loaded.dispose()
})

test('a confirm that did not install the files settles nothing and says so in the card', async () => {
  const handler = installHandler({ confirm: () => ({ installed: false, skill_id: 'skill-1', state: 'rejected', error: 'package changed' }) })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  await harness().click(button(mounted, 'Install'))
  await harness().click(button(mounted, 'Install'))
  assert.equal(handler.sent.confirms.length, 1)
  assert.deepEqual(handler.sent.choices.map(body => body.choice), ['install'], 'the row is settled only by a completed file install')
  assert.ok(card(mounted).querySelector('aside[aria-label="Exact action review"]'), 'the review stays')
  assert.match(card(mounted).textContent, /rejected|package changed/)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  await mounted.cleanup()
  loaded.dispose()
})

test('a refused review preparation stays in the card with Cancel and Try again', async () => {
  let failures = 0
  const handler = installHandler({ review: () => { if (failures === 0) { failures += 1; throw Object.assign(new Error('review refused'), { status: 409 }) } return installReview() } })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  await harness().click(button(mounted, 'Install'))
  assert.match(card(mounted).textContent, /Couldn't prepare the install review\./)
  assert.deepEqual(buttons(mounted).map(item => item.textContent), ['Cancel', 'Try again'])
  await harness().click(button(mounted, 'Try again'))
  assert.ok(card(mounted).querySelector('aside[aria-label="Exact action review"]'))
  assert.equal(handler.sent.reviews.length, 2)
  await mounted.cleanup()
  loaded.dispose()
})

test('a completed install that needs setup asks for setup permission in the card', async () => {
  const handler = installHandler({
    review: installReview({ setup_commands: ['npm install'] }),
    confirm: () => ({ installed: true, skill_id: 'skill-1', version: 2, state: 'completed', setup_required: true, ready_to_use: null })
  })
  const loaded = await harness().loadPlugin((path, options, owner) => {
    if (path === '/install/setup') return { installed: true, skill_id: 'skill-1', setup: { state: 'passed', steps: 1 }, ready_to_use: true }
    return handler(path, options, owner)
  }, withArea)
  const mounted = await mountInstall(loaded)
  await harness().click(button(mounted, 'Install'))
  assert.match(card(mounted).textContent, /Setup commands \(run only after separate permission\)/)
  await harness().click(button(mounted, 'Install'))
  assert.equal(handler.sent.confirms.length, 1)
  assert.deepEqual(handler.sent.choices.map(body => body.choice), ['install', 'installed'], 'the files are installed: the row settles')
  const permission = card(mounted).querySelector('section[aria-label="Setup permission"]')
  assert.ok(permission, 'setup is a separate consent inside the card')
  assert.match(permission.textContent, /npm install/)
  await harness().click(button(mounted, 'Run setup'))
  const setup = loaded.calls.rest.find(([path]) => path === '/install/setup')
  assert.equal(setup[1].body.receipt, 'install-receipt')
  assert.equal(card(mounted).querySelector('section[aria-label="Setup permission"]'), null)
  await mounted.cleanup()
  loaded.dispose()
})

test('foreign-session or expired install card shows its own stale line; settled cards have no actions', async () => {
  const handler = installHandler({ card: () => { throw Object.assign(new Error('not found'), { status: 404 }) } })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountInstall(loaded)
  assert.equal(mounted.container.textContent, 'This suggestion is no longer available. Team skills are in Wisdom.')
  assert.doesNotMatch(mounted.container.textContent, /wisdom share/)
  await mounted.cleanup()
  const done = installHandler({ card: installedCard })
  const reloaded = await harness().loadPlugin(done, withArea)
  const second = await mountInstall(reloaded)
  assert.match(second.container.textContent, /installed from your team's catalog/)
  assert.equal(buttons(second).length, 0)
  await second.cleanup()
  loaded.dispose()
  reloaded.dispose()
})

test('streaming, malformed attrs and missing chats render nothing and call nothing', async () => {
  const handler = installHandler()
  const loaded = await harness().loadPlugin(handler, withArea)
  const before = loaded.calls.rest.length
  for (const props of [
    { attrs: { id: ID }, sessionId: 'chat-7', streaming: true },
    { attrs: { id: '../x' }, sessionId: 'chat-7', streaming: false },
    { attrs: {}, sessionId: 'chat-7', streaming: false },
    { attrs: { id: ID }, sessionId: '', streaming: false }
  ]) {
    const mounted = await mountInstall(loaded, props)
    assert.equal(mounted.container.textContent, '')
    await mounted.cleanup()
  }
  assert.equal(loaded.calls.rest.length, before)
  loaded.dispose()
})

for (const boundary of ['profile', 'connection']) {
  test(`an answered install card clears on ${boundary} replacement`, async () => {
    const handler = installHandler({ choice: () => settled('Old answer must clear') })
    const loaded = await harness().loadPlugin((path, options, owner) => {
      if (path.startsWith(`/suggestions/${ID}?`)) return pendingCard
      return handler(path, options, owner)
    }, withArea)
    const mounted = await mountInstall(loaded)
    await harness().click(button(mounted, 'Not now'))
    assert.match(mounted.container.textContent, /Old answer must clear/)
    await harness().act(async () => boundary === 'profile' ? loaded.profile.set('B') : loaded.connectionId.set('remote-b'))
    await harness().settle()
    assert.doesNotMatch(mounted.container.textContent, /Old answer must clear/)
    assert.match(mounted.container.textContent, /Install it\?/)
    await mounted.cleanup()
    loaded.dispose()
  })
}
