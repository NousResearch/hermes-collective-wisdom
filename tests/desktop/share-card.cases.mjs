import assert from 'node:assert/strict'
import test from 'node:test'
import { spawn } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'

// Loaded after plugin.test.mjs shares its harness through globalThis.__wisdomHarness.
const harness = () => globalThis.__wisdomHarness

const pendingCard = {
  state: 'pending', title: '📤 Something that could help your team',
  summary: 'Your teammates could reuse this approach instead of starting from scratch.',
  items: [{ title: 'What it does', detail: 'Review incident notes.' }, { title: 'Why Hermes suggests it', detail: 'Teams need it.' }, { title: 'Why now', detail: 'Hermes loaded it in this session. It has been loaded 7 times so far.' }],
  prompt: 'Share it with your team?',
  actions: [{ label: 'Not now', choice: 'dismiss', primary: false, link: false }, { label: 'Share', choice: 'share', primary: true, link: false }, { label: "Don't ask again for this skill", choice: 'never', primary: false, link: true }],
  notice: ''
}
const settled = summary => ({ state: 'settled', title: 'Not shared', summary, items: [], actions: [], notice: '' })
const ID = 'sugg-abcdef123'

function cardHandler(overrides = {}) {
  return (path, options, owner) => {
    if (path === '/suggestions/desktop-card') return { ready: true }
    if (path.startsWith(`/suggestions/${ID}?`)) {
      if (overrides.read) return overrides.read(path)
      return pendingCard
    }
    if (path === `/suggestions/${ID}/choice`) return overrides.choice(JSON.parse(JSON.stringify(options.body)))
    return harness().baseHandler(path, options, owner)
  }
}

async function mountDirective(loaded, props) {
  const { React, QueryClient, QueryClientProvider, createRoot, act, settle } = harness()
  const contribution = loaded.calls.registrations.find(item => item.area === 'transcript.directives')
  assert.ok(contribution, 'directive should be registered')
  const container = document.createElement('div')
  document.body.append(container)
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: 0, retry: false }, mutations: { gcTime: 0, retry: false } } })
  const root = createRoot(container)
  const render = next => act(async () => { root.render(React.createElement(QueryClientProvider, { client }, contribution.data.render(next))) })
  await render(props)
  await settle()
  return { container, render: async next => { await render(next); await settle() }, cleanup: async () => { await act(async () => root.unmount()); container.remove() } }
}

const withArea = { sdk: { TRANSCRIPT_DIRECTIVE_AREA: 'transcript.directives' } }
const buttons = mounted => [...mounted.container.querySelectorAll('button')]

test('share directive registers and checks in only when the SDK has the area', async () => {
  const stock = await harness().loadPlugin(cardHandler())
  assert.equal(stock.calls.registrations.some(item => item.area === 'transcript.directives'), false)
  assert.equal(stock.calls.rest.some(([path]) => path === '/suggestions/desktop-card'), false)
  stock.dispose()
  const loaded = await harness().loadPlugin(cardHandler(), withArea)
  const contribution = loaded.calls.registrations.find(item => item.area === 'transcript.directives')
  assert.equal(contribution.data.name, 'wisdom-share')
  assert.ok(loaded.calls.rest.some(([path, options]) => path === '/suggestions/desktop-card' && options.method === 'POST'))
  loaded.dispose()
})

test('pending card asks the question with Not now, Share and a right-aligned link', async () => {
  const loaded = await harness().loadPlugin(cardHandler(), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  const card = mounted.container.querySelector('[data-testid="wisdom-share-card"]')
  const question = [...card.querySelectorAll('p')].find(item => item.textContent === 'Share it with your team?')
  assert.ok(question, 'question line is shown')
  assert.doesNotMatch(card.textContent, /Nothing is shared until/)
  const [row, linkRow] = [...card.querySelectorAll('div.justify-end')]
  assert.deepEqual([...row.querySelectorAll('button')].map(item => item.textContent), ['Not now', 'Share'])
  assert.deepEqual([...linkRow.querySelectorAll('button')].map(item => [item.textContent, item.dataset.variant]), [["Don't ask again for this skill", 'link']])
  assert.ok(question.compareDocumentPosition(row) & 4, 'question comes before the buttons')
  await mounted.cleanup()
  loaded.dispose()
})

test('share story card explains the team benefit and recorded usage before asking', async () => {
  const loaded = await harness().loadPlugin(cardHandler(), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  const card = mounted.container.querySelector('[data-testid="wisdom-share-card"]')
  const at = textValue => {
    const node = [...card.querySelectorAll('h3, p, div')].find(item => item.children.length === 0 && item.textContent === textValue)
    assert.ok(node, `${textValue} is shown`)
    return node
  }
  const order = ['📤 Something that could help your team', pendingCard.summary, 'What it does', 'Review incident notes.', 'Why Hermes suggests it', 'Teams need it.', 'Why now', 'Hermes loaded it in this session. It has been loaded 7 times so far.', 'Share it with your team?'].map(at)
  for (let index = 1; index < order.length; index++) assert.ok(order[index - 1].compareDocumentPosition(order[index]) & 4, `${order[index].textContent} follows ${order[index - 1].textContent}`)
  const [row] = [...card.querySelectorAll('div.justify-end')]
  assert.ok(order.at(-1).compareDocumentPosition(row) & 4, 'choices come after the question')
  assert.deepEqual(buttons(mounted).map(item => item.textContent), ['Not now', 'Share', "Don't ask again for this skill"])
  assert.doesNotMatch(card.textContent, /\u2014|Hermes's reason|Share this skill\?/)
  await mounted.cleanup()
  loaded.dispose()
})

test('pending card renders the messaging copy and three actions bound to the owning chat', async () => {
  const choices = []
  const loaded = await harness().loadPlugin(cardHandler({ choice: body => { choices.push(body); return settled("Hermes won't suggest this version of incident again.") } }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  assert.match(mounted.container.textContent, /📤 Something that could help your team/)
  assert.match(mounted.container.textContent, /Why Hermes suggests it/)
  assert.deepEqual(buttons(mounted).map(item => [item.textContent, item.dataset.variant]), [
    ['Not now', 'secondary'], ['Share', 'default'], ["Don't ask again for this skill", 'link']])
  const read = loaded.calls.rest.find(([path]) => path.startsWith(`/suggestions/${ID}?`))[0]
  assert.match(read, /session_id=chat-7/)
  await harness().click(buttons(mounted)[0])
  assert.equal(choices.length, 1)
  assert.equal(choices[0].choice, 'dismiss')
  assert.equal(choices[0].session_id, 'chat-7')
  assert.match(mounted.container.textContent, /Not shared/)
  assert.equal(buttons(mounted).length, 0)
  await mounted.cleanup()
  loaded.dispose()
})

test("Don't ask again calls the choice route and settles the card", async () => {
  const sent = []
  const loaded = await harness().loadPlugin(cardHandler({ choice: body => { sent.push(body.choice); return settled("Hermes won't suggest incident again.") } }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  await harness().click(buttons(mounted)[2])
  assert.deepEqual(sent, ['never'])
  assert.match(mounted.container.textContent, /Hermes won't suggest incident again\./)
  await mounted.cleanup()
  loaded.dispose()
})

test('rendered card composes real HTTP review, Gateway advisory and publication without navigation', async t => {
  const python = process.env.WISDOM_DESKTOP_TEST_PYTHON
  if (!python) return t.skip('set WISDOM_DESKTOP_TEST_PYTHON to the plugin dev interpreter for real HTTP composition')
  const root = await mkdtemp(join(tmpdir(), 'wisdom-card-'))
  const child = spawn(python, ['tests/desktop_share_bridge.py', root], { env: { ...process.env, PYTHONPATH: `${process.cwd()}:${process.cwd()}/tests`, PYTHONDONTWRITEBYTECODE: '1' }, stdio: ['pipe', 'pipe', 'pipe'] })
  const pending = []
  let errors = ''
  child.stderr.on('data', chunk => { errors += chunk.toString() })
  const lines = createInterface({ input: child.stdout })
  lines.on('line', line => pending.shift()?.resolve(JSON.parse(line)))
  child.on('exit', code => { for (const waiter of pending.splice(0)) waiter.reject(new Error(`bridge exit ${code}: ${errors}`)) })
  const request = (path, options = {}) => new Promise((resolve, reject) => {
    pending.push({ resolve, reject })
    child.stdin.write(`${JSON.stringify({ path, method: options.method || 'GET', body: options.body })}\n`)
  }).then(response => {
    if (response.status >= 400) throw Object.assign(new Error(JSON.stringify(response.body)), { status: response.status })
    return response.body
  })
  const loaded = await harness().loadPlugin((path, options, owner) => path.startsWith('/suggestions/') || path === '/views' || path.startsWith('/drafts/') || path.startsWith('/publication/') ? request(path, options) : harness().baseHandler(path, options, owner), withArea)
  let mounted
  const waitFor = async predicate => {
    for (let attempt = 0; attempt < 160; attempt++) {
      await harness().settle()
      if (predicate()) return
    }
    assert.fail(`composed card did not settle: ${mounted?.container.textContent}; ${errors}`)
  }
  try {
    mounted = await mountDirective(loaded, { attrs: { id: 'sugg-composed-1' }, sessionId: 'desktop-session-1', streaming: false })
    await waitFor(() => buttons(mounted).some(item => item.textContent === 'Share'))
    // The backend's own story copy: explanation first, then the question; no raw name.
    const story = mounted.container.textContent
    assert.ok(['Something that could help your team', 'What it does', 'Why Hermes suggests it', 'Share it with your team?'].every((part, index, parts) => story.indexOf(part) >= 0 && (index === 0 || story.indexOf(parts[index - 1]) < story.indexOf(part))), story)
    assert.ok(!story.includes('reviewed-skill'), story)
    await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
    await waitFor(() => mounted.container.querySelector('details'))
    const inspected = mounted.container.querySelector('details pre').textContent
    assert.match(inspected, /Incident review/)
    assert.equal(mounted.container.querySelectorAll('[role="checkbox"]').length, 0)
    await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
    await waitFor(() => mounted.container.textContent.includes('Looks like an API key assignment.'))
    assert.match(mounted.container.textContent, /Contains an email address/)
    assert.ok(buttons(mounted).find(item => item.textContent === 'Share').disabled)
    await harness().click(mounted.container.querySelector('[aria-label="Acknowledge displayed Gateway warnings for this exact package"]'))
    await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
    await waitFor(() => mounted.container.textContent.includes('View in team catalog'))
    assert.match(mounted.container.textContent, /Shared/)
    assert.deepEqual(loaded.calls.navigate, [])
  } finally {
    if (mounted) await mounted.cleanup()
    loaded.dispose()
    child.stdin.end()
    child.kill()
    lines.close()
    await rm(root, { recursive: true, force: true })
  }
})

// The in-card share review: the Contribute page's exact review routes, answered in the card.
const HASHES = { content: `sha256:${'3'.repeat(64)}`, author_description: `sha256:${'4'.repeat(64)}`, package_manifest: `sha256:${'5'.repeat(64)}` }
const FILES = [{ path: 'SKILL.md', content_utf8: '# incident' }, { path: 'skill.manifest.json', content_utf8: '{"name":"incident"}' }]
const HANDLING = { open: 'Shared with your team right away. The server scans it again before publishing.', moderated: 'A team reviewer approves it before it is available.', managed: "Your team's policy decides how it is published." }
const confirmed = { state: 'confirmed', draft_id: 'local:d1', skill: 'incident', handling: HANDLING, title: 'Hermes Collective Wisdom', summary: 'incident: you chose Share.', items: [], actions: [], notice: '' }
const cleanScan = { local_scan: { allowed: true, findings: [] }, security_check: { upload_allowed: true, local_status: 'pass', findings: [] } }
const warningScan = { local_scan: { allowed: false, guard: { allowed: false, findings: [{ pattern_id: 'network-rule', severity: 'high', category: 'network', file: 'SKILL.md', description: 'curl with a token' }] } }, security_check: { upload_allowed: false, local_status: 'warning_required', findings: [] } }

function shareHandler({ scan = cleanScan, confirm, choice, read, publication = {} } = {}) {
  const views = []
  const handler = cardHandler({
    read: path => (read ? read(path) : confirmed),
    choice: body => (choice ? choice(body) : confirmed)
  })
  return Object.assign((path, options, owner) => {
    if (path === '/views') { views.push(views.length); return { view_id: `view-${views.length}` } }
    if (path.startsWith('/drafts/local%3Ad1?view_id=')) return { draft_id: 'local:d1', author_description: 'Review incident notes.', files: FILES, expected_hashes: HASHES }
    if (path === '/drafts/local%3Ad1/review') return { draft_id: 'local:d1', files: FILES, hashes: HASHES, professionalism_check: { state: 'unavailable' }, ...scan }
    if (path === '/publication/review') return {
      receipt: 'pub-receipt', draft_id: 'local:d1', slug: 'incident', skill_name: 'incident', hashes: HASHES,
      description: 'Review incident notes.', files: FILES, professionalism_check: { state: 'unavailable' },
      publication_mode: 'open', policy_version: 'p1', ...cleanScan, ...publication
    }
    if (path === '/publication/confirm') return confirm(options.body)
    return handler(path, options, owner)
  }, { views })
}

const restPaths = loaded => loaded.calls.rest.map(([path]) => path)

for (const boundary of ['profile', 'connection']) {
  test(`answered card clears on ${boundary} replacement`, async () => {
    const loaded = await harness().loadPlugin((path, options, owner) => {
      if (path.startsWith(`/suggestions/${ID}?`)) return pendingCard
      return cardHandler({ choice: () => settled('Old answer must clear') })(path, options, owner)
    }, withArea)
    const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
    await harness().click(buttons(mounted).find(item => item.textContent === 'Not now'))
    assert.match(mounted.container.textContent, /Old answer must clear/)
    await harness().act(async () => boundary === 'profile' ? loaded.profile.set('B') : loaded.connectionId.set('remote-b'))
    await harness().settle()
    assert.doesNotMatch(mounted.container.textContent, /Old answer must clear/)
    assert.match(mounted.container.textContent, /Share it with your team/)
    await mounted.cleanup()
    loaded.dispose()
  })
}

const connect = { state: 'connect' }
const resume = { state: 'resume_ready' }

test('in-card login refreshes on return to a mounted chat, not in Settings', async () => {
  let state = connect
  const original = window.location.hash
  const loaded = await harness().loadPlugin(shareHandler({ read: () => state, choice: body => {
    assert.equal(body.choice, 'continue')
    return confirmed
  }}), { ...withArea, focusedSessionId: 'chat-7' })
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
  try {
    await harness().click(buttons(mounted).find(item => item.textContent === 'Connect with Nous'))
    window.location.hash = loaded.calls.navigate.at(-1)
    state = resume
    await harness().settle()
    assert.equal(restPaths(loaded).filter(path => path.endsWith('/choice')).length, 0)
    await harness().act(async () => { window.location.hash = '#/chat' })
    await harness().settle()
    await harness().settle()
    await harness().settle()
    assert.match(mounted.container.textContent, /📤 Share skill/)
    assert.equal(restPaths(loaded).filter(path => path.endsWith('/choice')).length, 1)
    assert.equal(restPaths(loaded).includes('/publication/confirm'), false)
  } finally {
    await mounted.cleanup()
    loaded.dispose()
    window.location.hash = original
    await harness().settle()
  }
})

test('in-card login roundtrip rejects an automatic continuation after profile replacement', async () => {
  let state = connect
  const loaded = await harness().loadPlugin(cardHandler({ read: () => state, choice: () => confirmed }), { ...withArea, focusedSessionId: 'chat-7' })
  const props = { attrs: { id: ID }, sessionId: 'chat-7', streaming: false }
  const mounted = await mountDirective(loaded, props)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Connect with Nous'))
  await mounted.cleanup()
  await harness().act(async () => { loaded.profile.set('B'); loaded.profile.set('A') })
  state = resume
  const back = await mountDirective(loaded, props)
  await harness().settle()
  assert.ok(!restPaths(loaded).some(path => path.endsWith('/choice')))
  assert.doesNotMatch(back.container.textContent, /Checking the original skill/)
  await back.cleanup()
  loaded.dispose()
})

test('first Share opens host account settings then resumes exact review on return without publishing', async () => {
  let state = pendingCard
  const handler = shareHandler({ read: () => state, choice: body => {
    if (body.choice === 'keep') return settled('Nothing was shared.')
    if (body.choice === 'share') return (state = connect)
    assert.equal(body.choice, 'continue')
    return (state = confirmed)
  }, confirm: () => assert.fail('publication needs another explicit Share') })
  const loaded = await harness().loadPlugin(handler, { ...withArea, focusedSessionId: 'chat-7' })
  const props = { attrs: { id: ID }, sessionId: 'chat-7', streaming: false }
  let mounted = await mountDirective(loaded, props)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.match(mounted.container.textContent, /Nothing is shared with your team or installed without your approval\./)
  assert.equal(restPaths(loaded).includes('/publication/review'), false)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Connect with Nous'))
  assert.deepEqual(loaded.calls.navigate, ['/settings?tab=providers&pview=accounts'])
  await mounted.cleanup()
  state = resume
  mounted = await mountDirective(loaded, props)
  await harness().settle()
  await harness().settle()
  assert.match(mounted.container.textContent, /📤 Share skill/)
  const choice = loaded.calls.rest.find(([path, opts]) => path.endsWith('/choice') && opts.body.choice === 'continue')
  const review = loaded.calls.rest.find(([path]) => path === '/publication/review')
  assert.equal(review[1].body.view_id, choice[1].body.view_id, 'never retarget a card after a login change')
  assert.equal(restPaths(loaded).includes('/publication/confirm'), false)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Cancel'))
  assert.match(mounted.container.textContent, /Nothing was shared/)
  assert.equal(loaded.calls.navigate.length, 1)
  await mounted.cleanup()
  loaded.dispose()
})

test('canceling in-card login never prepares a draft', async () => {
  const loaded = await harness().loadPlugin((path, options, owner) => {
    return cardHandler({ read: () => connect, choice: body => {
      assert.equal(body.choice, 'dismiss')
      return settled('Nothing was shared.')
    } })(path, options, owner)
  }, withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
  assert.match(mounted.container.textContent, /Connect with Nous/)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Cancel'))
  assert.equal(restPaths(loaded).includes('/enrollment/confirm'), false)
  assert.equal(restPaths(loaded).includes('/publication/review'), false)
  await mounted.cleanup()
  loaded.dispose()
})

for (const boundary of ['profile', 'connection']) {
  test(`visible connection clears on ${boundary} replacement`, async () => {
    const loaded = await harness().loadPlugin((path, options, owner) => {
      if (path.startsWith(`/suggestions/${ID}?`)) return pendingCard
      return cardHandler({ choice: () => connect })(path, options, owner)
    }, withArea)
    const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
    await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
    assert.match(mounted.container.textContent, /Connect with Nous/)
    await harness().act(async () => boundary === 'profile' ? loaded.profile.set('B') : loaded.connectionId.set('remote-b'))
    await harness().settle()
    assert.doesNotMatch(mounted.container.textContent, /Connect with Nous/)
    assert.match(mounted.container.textContent, /Share it with your team/)
    await mounted.cleanup()
    loaded.dispose()
  })
}

for (const boundary of ['profile', 'connection', 'reconnect', 'roundtrip']) {
  test(`in-card ${boundary} change discards late sign-in return`, async () => {
    let resolveLogin
    let first = true
    const delayed = new Promise(resolve => { resolveLogin = resolve })
    const loaded = await harness().loadPlugin((path, options, owner) => {
      if (path.startsWith(`/suggestions/${ID}?`) && first) { first = false; return delayed }
      return cardHandler({ read: () => pendingCard, choice: () => assert.fail('stale login cannot resume Share') })(path, options, owner)
    }, { ...withArea, focusedSessionId: 'chat-7' })
    const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
    assert.equal(first, false)
    await harness().act(async () => {
      if (boundary === 'profile') loaded.profile.set('B')
      else if (boundary === 'connection') loaded.connectionId.set('remote-b')
      else if (boundary === 'roundtrip') { loaded.profile.set('B'); loaded.profile.set('A') }
      else loaded.gateway.set('connecting')
    })
    await harness().settle()
    resolveLogin(resume)
    await harness().settle()
    assert.equal(restPaths(loaded).some(path => path.endsWith('/choice')), false)
    assert.deepEqual(loaded.calls.notify, [])
    assert.equal(restPaths(loaded).includes('/publication/review'), false)
    await mounted.cleanup()
    loaded.dispose()
  })
}

test('Share runs the share review and publishes inside the card without leaving the chat', async () => {
  let shared = false
  const confirms = []
  const loaded = await harness().loadPlugin(shareHandler({
    read: () => (shared ? { ...settled('incident'), title: 'Hermes Collective Wisdom', portal_url: 'https://portal.example/orgs/team/wisdom/skills/incident', items: [{ title: 'Shared', detail: 'Available to your team.' }] } : pendingCard),
    choice: body => { assert.equal(body.choice, 'share'); return confirmed },
    confirm: body => { confirms.push(body); shared = true; return { state: 'done', publication_state: 'published', skill_name: 'incident', managed_enrollment: { state: 'managed' } } }
  }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  const card = mounted.container.querySelector('[data-testid="wisdom-share-card"]')
  assert.match(card.textContent, /📤 Share skill/)
  assert.match(card.textContent, /Review incident notes\./)
  assert.match(card.textContent, /Skillincident/)
  assert.match(card.textContent, /Files2 files/)
  assert.match(card.textContent, /Professionalism reviewAssessment: unavailable/)
  const files = [...card.querySelectorAll('details')]
  assert.deepEqual(files.map(item => item.querySelector('summary').textContent), FILES.map(file => file.path))
  assert.deepEqual(files.map(item => item.querySelector('pre').textContent), FILES.map(file => file.content_utf8))
  assert.ok(files.every(item => !item.open), 'exact files start collapsed')
  assert.equal(card.querySelectorAll('[role="checkbox"]').length, 0, 'clean checks require no acknowledgement')
  assert.match(card.textContent, /Shared with your team right away/)
  assert.deepEqual(buttons(mounted).map(item => [item.textContent, item.dataset.variant]), [['Cancel', 'secondary'], ['Share', 'default']])
  assert.ok(restPaths(loaded).includes('/publication/review'))
  assert.equal(restPaths(loaded).includes('/publication/confirm'), false, 'nothing is shared before the second Share')
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.equal(confirms.length, 1)
  assert.equal(confirms[0].receipt, 'pub-receipt')
  const reviewView = loaded.calls.rest.find(([path]) => path === '/publication/review')[1].body.view_id
  assert.equal(confirms[0].view_id, reviewView, 'confirmed through the view that froze the receipt')
  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ incident shared')
  assert.match(mounted.container.textContent, /Shared/)
  assert.equal(mounted.container.querySelector('a').getAttribute('href'), 'https://portal.example/orgs/team/wisdom/skills/incident')
  assert.match(mounted.container.textContent, /Available to your team\./)
  assert.equal(buttons(mounted).length, 0)
  assert.deepEqual(loaded.calls.navigate, [])
  await mounted.cleanup()
  loaded.dispose()
})

test('local warnings are shown and acknowledged in the card with one final Share', async () => {
  const accepted = []
  const handler = shareHandler({ scan: warningScan, publication: { ...warningScan, warning_acceptance: { accepted: true } }, confirm: body => { accepted.push(body); return { state: 'done', publication_state: 'published' } } })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
  assert.match(mounted.container.textContent, /curl with a token/)
  assert.equal(restPaths(loaded).includes('/publication/review'), false)
  const share = () => buttons(mounted).find(item => item.textContent === 'Share')
  assert.ok(share()?.disabled, 'warnings require acknowledgement')
  await harness().click(mounted.container.querySelector('[aria-label="Acknowledge displayed scanner warnings for this exact package"]'))
  assert.equal(share().disabled, false)
  await harness().click(share())
  assert.equal(accepted.length, 1)
  assert.equal(loaded.calls.rest.find(([path]) => path === '/publication/review')[1].body.accept_warnings, true)
  assert.deepEqual(loaded.calls.navigate, [])
  await mounted.cleanup()
  loaded.dispose()
})

const gatewayCard = { ...confirmed, state: 'review_required', operation_id: 'op-1' }
const gatewayReview = { ...cleanScan, draft_id: 'local:d1', operation_id: 'op-1', hashes: HASHES, files: FILES, author_description: 'Review incident notes.', professionalism_check: { state: 'unavailable' }, gateway_evidence_hash: 'evidence-1', server_checks: { security_check: { status: 'advisory', findings: [{ path: 'SKILL.md', detail: 'Gateway secret-like finding' }] } } }

function gatewayHandler({ changed = false, confirm = () => ({ state: 'done', publication_state: 'published' }), choice } = {}) {
  const base = shareHandler({ read: () => gatewayCard, choice, confirm })
  return (path, options, owner) => {
    if (path.startsWith('/publication/op-1/gateway-review?')) return gatewayReview
    if (path === '/publication/review') {
      assert.equal(options.body.draft_id, 'op-1')
      assert.equal(options.body.accept_warnings, true)
      return { ...gatewayReview, receipt: 'gateway-receipt', publication_mode: 'open', policy_version: 'p1', gateway_evidence_hash: changed ? 'evidence-2' : 'evidence-1', warning_acceptance: { accepted: true } }
    }
    return base(path, options, owner)
  }
}

test('a reloaded Gateway advisory stays in-card and binds acknowledgement to the displayed evidence', async () => {
  const accepted = []
  const loaded = await harness().loadPlugin(gatewayHandler({ confirm: body => { accepted.push(body); return { state: 'done', publication_state: 'published' } } }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
  assert.match(mounted.container.textContent, /Gateway secret-like finding/)
  assert.ok(buttons(mounted).find(item => item.textContent === 'Share')?.disabled)
  await harness().click(mounted.container.querySelector('[aria-label="Acknowledge displayed Gateway warnings for this exact package"]'))
  assert.equal(restPaths(loaded).includes('/publication/confirm'), false)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.equal(accepted.length, 1)
  assert.equal(accepted[0].receipt, 'gateway-receipt')
  assert.deepEqual(loaded.calls.navigate, [])
  await mounted.cleanup()
  loaded.dispose()
})

test('changed Gateway evidence cannot be confirmed using the old acknowledgement', async () => {
  const loaded = await harness().loadPlugin(gatewayHandler({ changed: true, confirm: () => assert.fail('changed evidence must not publish') }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
  const checkbox = mounted.container.querySelector('[aria-label="Acknowledge displayed Gateway warnings for this exact package"]')
  assert.ok(checkbox, 'Gateway findings have an in-card acknowledgement')
  await harness().click(checkbox)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.equal(restPaths(loaded).includes('/publication/confirm'), false)
  assert.deepEqual(loaded.calls.navigate, [])
  await mounted.cleanup()
  loaded.dispose()
})

test('Cancel keeps the private draft and settles to Draft kept', async () => {
  const sent = []
  const kept = { ...settled('incident'), title: 'Hermes Collective Wisdom', items: [{ title: 'Draft kept', detail: 'This skill is still a local draft. Nothing was shared. Resume it from Contribute in Collective Wisdom.' }] }
  const loaded = await harness().loadPlugin(shareHandler({ choice: body => { sent.push(body.choice); return kept }, confirm: () => assert.fail('no publish') }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  await harness().click(buttons(mounted).find(item => item.textContent === 'Cancel'))
  assert.deepEqual(sent, ['keep'])
  assert.match(mounted.container.textContent, /Draft kept/)
  assert.match(mounted.container.textContent, /Nothing was shared/)
  assert.equal(buttons(mounted).length, 0)
  assert.deepEqual(loaded.calls.navigate, [])
  await mounted.cleanup()
  loaded.dispose()
})

test('a refused preparation stays in the card with Retry', async () => {
  const attention = { state: 'attention', title: 'Skill needs attention', summary: 'incident', items: [{ title: 'Not shared', detail: "SKILL.md: the skill's folder holds a file Gateway refuses." }], actions: [{ label: 'Retry', choice: 'share', primary: true, link: false }], notice: "Nothing has been uploaded. Fix this in the skill's folder, then press Retry." }
  const sent = []
  const loaded = await harness().loadPlugin(cardHandler({ choice: body => { sent.push(body.choice); return attention } }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.match(mounted.container.textContent, /Skill needs attention/)
  assert.match(mounted.container.textContent, /Gateway refuses/)
  assert.deepEqual(buttons(mounted).map(item => item.textContent), ['Retry'])
  await harness().click(buttons(mounted)[0])
  assert.deepEqual(sent, ['share', 'share'])
  assert.deepEqual(loaded.calls.navigate, [])
  await mounted.cleanup()
  loaded.dispose()
})

test('a failed answer says so in the card and keeps it answerable', async () => {
  const loaded = await harness().loadPlugin(cardHandler({ choice: () => { throw Object.assign(new Error('409 conflict'), { status: 409 }) } }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.match(mounted.container.textContent, /Couldn't complete that\. Please try again\./)
  assert.ok(buttons(mounted).some(item => item.textContent === 'Share'))
  assert.deepEqual(loaded.calls.navigate, [])
  await mounted.cleanup()
  loaded.dispose()
})

test('a reloaded chat restores the in-card review of a confirmed draft', async () => {
  const loaded = await harness().loadPlugin(shareHandler({ confirm: () => assert.fail('no publish') }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  assert.match(mounted.container.textContent, /📤 Share skill/)
  assert.deepEqual(buttons(mounted).map(item => item.textContent), ['Cancel', 'Share'])
  assert.equal(restPaths(loaded).some(path => path === `/suggestions/${ID}/choice`), false)
  await mounted.cleanup()
  loaded.dispose()
})

test('a review the card cannot confirm names why and offers no Share', async () => {
  const loaded = await harness().loadPlugin(shareHandler({ publication: { security_check: { upload_allowed: false } }, confirm: () => assert.fail('no publish') }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false, source: '' })
  assert.match(mounted.container.textContent, /This skill is not cleared for sharing\./)
  assert.match(mounted.container.textContent, /Local security: blocked/)
  assert.equal(buttons(mounted).find(item => item.textContent === 'Share').disabled, true)
  await mounted.cleanup()
  loaded.dispose()
})

test('streaming, malformed attrs and missing chats render nothing and call nothing', async () => {
  const loaded = await harness().loadPlugin(cardHandler(), withArea)
  for (const props of [
    { attrs: { id: ID }, sessionId: 'chat-7', streaming: true },
    { attrs: { id: '../../views' }, sessionId: 'chat-7', streaming: false },
    { attrs: {}, sessionId: 'chat-7', streaming: false },
    { attrs: { id: ID }, sessionId: null, streaming: false }
  ]) {
    const mounted = await mountDirective(loaded, props)
    assert.equal(mounted.container.textContent, '')
    await mounted.cleanup()
  }
  assert.equal(loaded.calls.rest.some(([path]) => path.startsWith('/suggestions/') && path !== '/suggestions/desktop-card'), false)
  loaded.dispose()
})

for (const field of ['file', 'description', 'pattern_id']) {
  test(`host scanner ${field} changes revoke the displayed acknowledgement`, async () => {
    const base = shareHandler({ scan: warningScan, confirm: () => assert.fail('changed host finding must not publish') })
    const loaded = await harness().loadPlugin(async (path, options, owner) => {
      const value = await base(path, options, owner)
      if (path === '/publication/review') return { ...value, ...warningScan, warning_acceptance: { accepted: true }, local_scan: { allowed: false, findings: [{ ...warningScan.local_scan.guard.findings[0], [field]: 'changed' }] } }
      return value
    }, withArea)
    const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
    await harness().click(mounted.container.querySelector('[role="checkbox"]'))
    await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
    assert.equal(restPaths(loaded).includes('/publication/confirm'), false)
    await mounted.cleanup()
    loaded.dispose()
  })
}

for (const caseName of ['missing findings', 'changed local findings', 'changed package']) {
  test(`${caseName} blocks in-card warning publication`, async () => {
    const scan = caseName === 'missing findings' ? { ...warningScan, local_scan: { allowed: false, findings: [] } } : warningScan
    const base = shareHandler({ scan, publication: { ...warningScan, warning_acceptance: { accepted: true } }, confirm: () => assert.fail('unreviewed warnings must not publish') })
    const loaded = await harness().loadPlugin(async (path, options, owner) => {
      const value = await base(path, options, owner)
      if (path === '/publication/review' && caseName === 'changed local findings') return { ...value, local_scan: { allowed: false, findings: [{ message: 'A new warning' }] } }
      if (path === '/publication/review' && caseName === 'changed package') return { ...value, hashes: { ...HASHES, content: 'changed-content' } }
      return value
    }, withArea)
    const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
    const checkbox = mounted.container.querySelector('[role="checkbox"]')
    if (caseName === 'missing findings') {
      assert.ok(!checkbox, 'missing details cannot be acknowledged')
      assert.ok(buttons(mounted).find(item => item.textContent === 'Share')?.disabled)
    } else {
      await harness().click(checkbox)
      await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
    }
    assert.equal(restPaths(loaded).includes('/publication/confirm'), false)
    await mounted.cleanup()
    loaded.dispose()
  })
}

for (const boundary of ['profile', 'connection', 'reconnect']) {
  test(`in-card warning consent resets after ${boundary} replacement`, async () => {
    const loaded = await harness().loadPlugin(gatewayHandler(), withArea)
    const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
    await harness().click(mounted.container.querySelector('[role="checkbox"]'))
    assert.equal(mounted.container.querySelector('[role="checkbox"]').getAttribute('aria-checked'), 'true')
    await harness().act(async () => {
      if (boundary === 'profile') loaded.profile.set('B')
      else if (boundary === 'connection') loaded.connectionId.set('remote-b')
      else loaded.gateway.set('connecting')
    })
    await harness().settle()
    if (boundary === 'reconnect') {
      await harness().act(async () => loaded.gateway.set('open'))
      await harness().settle()
    }
    assert.equal(mounted.container.querySelector('[role="checkbox"]').getAttribute('aria-checked'), 'false')
    assert.equal(restPaths(loaded).includes('/publication/confirm'), false)
    await mounted.cleanup()
    loaded.dispose()
  })

  test(`warning acceptance stops before publication after ${boundary} changes during review`, async () => {
    let resolveReview
    const pending = new Promise(resolve => { resolveReview = resolve })
    const base = gatewayHandler({ confirm: () => assert.fail('stale review cannot publish') })
    const loaded = await harness().loadPlugin((path, options, owner) => path === '/publication/review' ? pending : base(path, options, owner), withArea)
    const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
    await harness().click(mounted.container.querySelector('[role="checkbox"]'))
    await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
    await harness().act(async () => {
      if (boundary === 'profile') loaded.profile.set('B')
      else if (boundary === 'connection') loaded.connectionId.set('remote-b')
      else loaded.gateway.set('connecting')
    })
    resolveReview({ ...gatewayReview, receipt: 'gateway-receipt', publication_mode: 'open', policy_version: 'p1' })
    await harness().settle()
    assert.equal(restPaths(loaded).includes('/publication/confirm'), false)
    await mounted.cleanup()
    loaded.dispose()
  })
}

test('cancel on Gateway findings never acknowledges or shares and Open in Wisdom is optional', async () => {
  const loaded = await harness().loadPlugin(gatewayHandler({ choice: body => { assert.equal(body.choice, 'keep'); return settled('Nothing was shared.') }, confirm: () => assert.fail('cancel cannot publish') }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
  const optional = mounted.container.querySelector('a')
  assert.equal(optional.textContent, 'Open in Wisdom')
  assert.deepEqual(loaded.calls.navigate, [])
  await harness().click(buttons(mounted).find(item => item.textContent === 'Cancel'))
  assert.match(mounted.container.textContent, /Nothing was shared/)
  assert.equal(restPaths(loaded).includes('/publication/review'), false)
  assert.equal(restPaths(loaded).includes('/publication/confirm'), false)
  await mounted.cleanup()
  loaded.dispose()
})

test('foreign-session or expired card shows the stale-control line; settled cards have no actions', async () => {
  const loaded = await harness().loadPlugin(cardHandler({ read: () => { throw Object.assign(new Error('404 not found'), { status: 404 }) } }), withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'other-chat', streaming: false })
  assert.match(mounted.container.textContent, /This control is no longer available\./)
  await mounted.cleanup()
  loaded.dispose()
  const done = await harness().loadPlugin(cardHandler({ read: () => ({ ...settled('Suggestion for incident closed.'), title: 'Hermes Collective Wisdom' }) }), withArea)
  const card = await mountDirective(done, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
  assert.match(card.container.textContent, /Suggestion for incident closed\./)
  assert.equal(buttons(card).length, 0)
  await card.cleanup()
  done.dispose()
})

test('in-card publish never reverts to pending Share this skill while post-publish card refetch is in flight', async () => {
  let reads = 0
  let resolveSettledRead
  const settledRead = new Promise(resolve => { resolveSettledRead = resolve })
  const handler = shareHandler({
    read: () => {
      reads += 1
      return reads === 1 ? pendingCard : settledRead
    },
    choice: () => confirmed,
    confirm: () => ({ state: 'done', publication_state: 'published', publication_result: { skill_id: 'skill-1', version: 1 } })
  })
  const loaded = await harness().loadPlugin(handler, withArea)
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-7', streaming: false })
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.match(mounted.container.textContent, /📤 Share skill/)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  // While the post-publish GET /suggestions/{id} refetch is still in flight, the card must NEVER flash back to pending.
  assert.doesNotMatch(mounted.container.textContent, /Share this skill\?/)
  assert.doesNotMatch(mounted.container.textContent, /Not now/)
  assert.doesNotMatch(mounted.container.textContent, /Don't ask again/)
  const shareBtn = buttons(mounted).find(item => item.textContent === 'Share')
  if (shareBtn) assert.equal(shareBtn.disabled, true, 'Share button must stay disabled while settling')
  resolveSettledRead({
    state: 'settled', title: 'Hermes Collective Wisdom', summary: 'incident',
    items: [{ title: 'Shared', detail: 'Published v1.' }], actions: [], notice: '',
    portal_url: 'https://portal.nousresearch.com/orgs/nousresearch-155/wisdom/skills/skill-1'
  })
  await harness().settle()
  assert.match(mounted.container.textContent, /Shared/)
  assert.match(mounted.container.textContent, /View in team catalog/)
  assert.equal(buttons(mounted).length, 0)
  await mounted.cleanup()
  loaded.dispose()
})

test('cold plugin startup serializes the first REST call so concurrent requests never hit core hot-mount 404', async () => {
  let mounted = false
  let releaseFirst
  let startedFirst = false
  const firstMount = new Promise(resolve => { releaseFirst = resolve })
  let sawConcurrent404 = false
  const loaded = await harness().loadPlugin(async (path, options, owner) => {
    if (!mounted) {
      if (path === '/views' || path === '/suggestions/desktop-card' || path === '/bootstrap') {
        if (!startedFirst) {
          startedFirst = true
          await firstMount
          mounted = true
          return harness().baseHandler(path, options, owner)
        }
        sawConcurrent404 = true
        throw Object.assign(new Error('404: {"detail":"Not Found"}'), { status: 404 })
      }
    }
    return harness().baseHandler(path, options, owner)
  }, withArea)
  // Trigger WisdomPage (/views + /bootstrap) immediately while checkIn is still mounting the cold backend.
  const page = loaded.calls.registrations.find(item => item.id === 'page')
  const { React, QueryClient, QueryClientProvider, createRoot, act, settle } = harness()
  const container = document.createElement('div')
  document.body.append(container)
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: 0, retry: false }, mutations: { gcTime: 0, retry: false } } })
  const root = createRoot(container)
  await act(async () => { root.render(React.createElement(QueryClientProvider, { client }, page.render())) })
  assert.equal(sawConcurrent404, false, 'concurrent requests must wait for the first cold REST call to finish hot-mounting')
  releaseFirst()
  await settle()
  assert.equal(sawConcurrent404, false)
  assert.doesNotMatch(container.textContent, /404|Collective Wisdom unavailable/)
  assert.match(container.textContent, /Collective Wisdom/)
  await act(async () => { root.unmount() })
  container.remove()
  loaded.dispose()
})
