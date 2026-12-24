import assert from 'node:assert/strict'
import test from 'node:test'

// Share review and success copy: no placeholder assessment, one thank-you for a confirmed share.
// Loaded after plugin.test.mjs shares its harness through globalThis.__wisdomHarness.
const harness = () => globalThis.__wisdomHarness
const THANKS = "Thank you for contributing to your team's collective wisdom."
const ID = 'sugg-review-copy-1'
const HASHES = { content: `sha256:${'3'.repeat(64)}`, author_description: `sha256:${'4'.repeat(64)}`, package_manifest: `sha256:${'5'.repeat(64)}` }
const FILES = [{ path: 'SKILL.md', content_utf8: '# incident' }]
const CLEAN = { local_scan: { allowed: true, findings: [] }, security_check: { upload_allowed: true, local_status: 'pass', findings: [] } }
const PLACEHOLDER = { status: 'unavailable', summary: 'Professionalism check unavailable.', checks: [{ key: 'profanity_or_abuse', status: 'unavailable', finding_count: 0, details: [] }] }
const ADVISORY = { status: 'advisory', summary: 'Possible inappropriate wording.', findings: [{ severity: 'advisory', category: 'language', path: 'SKILL.md', detail: 'Review the wording in the intro.' }] }
const pendingCard = {
  state: 'pending', title: '📤 Share this skill?', summary: 'incident', items: [], prompt: 'Share it with your team?',
  actions: [{ label: 'Share', choice: 'share', primary: true, link: false }], notice: ''
}
const confirmedCard = { state: 'confirmed', draft_id: 'local:d1', skill: 'incident', handling: { open: 'Shared with your team right away.' }, title: 'Hermes Collective Wisdom', summary: 'incident: you chose Share.', items: [], actions: [], notice: '' }
const withArea = { sdk: { TRANSCRIPT_DIRECTIVE_AREA: 'transcript.directives' } }
const buttons = mounted => [...mounted.container.querySelectorAll('button')]
const thanks = container => container.querySelector('[data-testid="wisdom-shared-thanks"]')

async function mountDirective(loaded, props) {
  const { React, QueryClient, QueryClientProvider, createRoot, act, settle } = harness()
  const contribution = loaded.calls.registrations.find(item => item.area === 'transcript.directives')
  const container = document.createElement('div')
  document.body.append(container)
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: 0, retry: false }, mutations: { gcTime: 0, retry: false } } })
  const root = createRoot(container)
  await act(async () => { root.render(React.createElement(QueryClientProvider, { client }, contribution.data.render(props))) })
  await settle()
  return { container, cleanup: async () => { await act(async () => root.unmount()); container.remove() } }
}

function cardHandler({ settled, professionalism = PLACEHOLDER, confirm }) {
  let phase = 'pending'
  return (path, options, owner) => {
    if (path === '/suggestions/desktop-card') return { ready: true }
    if (path === '/views') return { view_id: 'view-card' }
    if (path.startsWith(`/suggestions/${ID}?`)) {
      if (phase === 'pending') return pendingCard
      if (phase === 'confirmed') return confirmedCard
      return settled()
    }
    if (path === `/suggestions/${ID}/choice`) { phase = 'confirmed'; return confirmedCard }
    if (path.startsWith('/drafts/local%3Ad1?view_id=')) return { draft_id: 'local:d1', author_description: 'Review incident notes.', files: FILES, expected_hashes: HASHES }
    if (path === '/drafts/local%3Ad1/review') return { draft_id: 'local:d1', files: FILES, hashes: HASHES, professionalism_check: professionalism, ...CLEAN }
    if (path === '/publication/review') return {
      receipt: 'pub-receipt', draft_id: 'local:d1', slug: 'incident', hashes: HASHES, description: 'Review incident notes.',
      files: FILES, professionalism_check: professionalism, publication_mode: 'open', policy_version: 'p1', ...CLEAN
    }
    if (path === '/publication/confirm') { phase = 'settled'; return confirm() }
    return harness().baseHandler(path, options, owner)
  }
}

async function shareInCard(loaded) {
  const mounted = await mountDirective(loaded, { attrs: { id: ID }, sessionId: 'chat-rc', streaming: false })
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  return mounted
}

const published = () => ({ state: 'done', publication_state: 'published', managed_enrollment: { state: 'managed' } })

test('review copy: in-card review hides the unavailable professionalism placeholder', async () => {
  const loaded = await harness().loadPlugin(cardHandler({ settled: () => ({}), confirm: published }), withArea)
  const mounted = await shareInCard(loaded)
  const card = mounted.container.querySelector('[data-testid="wisdom-share-card"]')
  assert.match(card.textContent, /Local security and upload gate/)
  assert.doesNotMatch(card.textContent, /Professionalism/)
  assert.doesNotMatch(card.textContent, /Assessment: unavailable/)
  assert.equal(buttons(mounted).find(item => item.textContent === 'Share').disabled, false)
  await mounted.cleanup()
  loaded.dispose()
})

test('review copy: in-card review keeps a real professionalism advisory', async () => {
  const loaded = await harness().loadPlugin(cardHandler({ settled: () => ({}), professionalism: ADVISORY, confirm: published }), withArea)
  const mounted = await shareInCard(loaded)
  assert.match(mounted.container.textContent, /Professionalism review/)
  assert.match(mounted.container.textContent, /Review the wording in the intro\./)
  await mounted.cleanup()
  loaded.dispose()
})

test('review copy: a confirmed in-card share ends on one thank-you that opens the Wisdom tab', async () => {
  const loaded = await harness().loadPlugin(cardHandler({
    confirm: published,
    settled: () => ({ state: 'settled', thanks: true, title: 'Hermes Collective Wisdom', summary: 'incident', items: [{ title: 'Shared', detail: 'Available to your team.' }], actions: [], notice: '', portal_url: 'https://portal.example/orgs/team/wisdom/skills/incident' })
  }), withArea)
  const mounted = await shareInCard(loaded)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  const line = thanks(mounted.container)
  assert.ok(line, 'thank-you is shown')
  assert.equal(line.textContent, THANKS)
  const links = [...mounted.container.querySelectorAll('a')]
  assert.deepEqual(links.map(item => item.textContent), ['collective wisdom'])
  assert.ok(line.contains(links[0]), 'only the words collective wisdom are linked')
  assert.equal(links[0].getAttribute('href'), '/collective-wisdom')
  assert.doesNotMatch(mounted.container.textContent, /View in team catalog|Available to your team/)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false, 'no duplicate shared toast')
  assert.deepEqual(loaded.calls.navigate, [])
  await harness().click(links[0])
  assert.deepEqual(loaded.calls.navigate, ['/collective-wisdom'])
  await mounted.cleanup()
  loaded.dispose()
})

test('review copy: a moderated in-card share keeps its waiting copy without thanks or a duplicate toast', async () => {
  const loaded = await harness().loadPlugin(cardHandler({
    confirm: () => ({ state: 'done', publication_state: 'pending_moderation' }),
    settled: () => ({ state: 'settled', title: 'Hermes Collective Wisdom', summary: 'incident', items: [{ title: 'Waiting for team review', detail: 'Submitted for review; not available to your team yet.' }], actions: [], notice: '' })
  }), withArea)
  const mounted = await shareInCard(loaded)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.match(mounted.container.textContent, /Waiting for team review/)
  assert.equal(thanks(mounted.container), null)
  assert.doesNotMatch(mounted.container.textContent, /Thank you/)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  await mounted.cleanup()
  loaded.dispose()
})

test('review copy: an unsettled in-card reread still reports the confirmed share once', async () => {
  const loaded = await harness().loadPlugin(cardHandler({ confirm: published, settled: () => { throw new Error('read failed') } }), withArea)
  const mounted = await shareInCard(loaded)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.deepEqual(loaded.calls.notify.filter(item => item.kind === 'success').map(item => item.message), ['✅ incident shared'])
  await mounted.cleanup()
  loaded.dispose()
})

test('review copy: a settled card without the thanks marker never invents a thank-you', async () => {
  const loaded = await harness().loadPlugin(cardHandler({
    confirm: () => ({ state: 'uncertain', phase: 'publication_unknown' }),
    settled: () => ({ state: 'settled', thanks: 'yes', title: 'Hermes Collective Wisdom', summary: 'incident', items: [{ title: 'Uncertain', detail: 'Publication result is uncertain.' }], actions: [], notice: '' })
  }), withArea)
  const mounted = await shareInCard(loaded)
  await harness().click(buttons(mounted).find(item => item.textContent === 'Share'))
  assert.match(mounted.container.textContent, /Uncertain/)
  assert.equal(thanks(mounted.container), null)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  await mounted.cleanup()
  loaded.dispose()
})

function contributeHandler({ professionalism = PLACEHOLDER, confirm }) {
  const { hash, bootstrap } = harness()
  const hashes = { content: hash('3'), author_description: hash('4'), package_manifest: hash('5') }
  const files = [{ path: 'SKILL.md', content_utf8: '# Exact reviewed bytes' }]
  return (path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return bootstrap
    if (path.startsWith('/catalog?')) return { skills: [] }
    if (path.startsWith('/drafts?')) return { drafts: [] }
    if (path === '/drafts/prepare') return { draft_id: 'local:rc', skill_id: 'local-skill' }
    if (path.startsWith('/drafts/local%3Arc?view_id=')) return { author_description: 'Exact author copy.', files, expected_hashes: hashes }
    if (path === '/drafts/local%3Arc/review') return { drafted_description: 'Exact author copy.', files, hashes, ...CLEAN, professionalism_check: professionalism }
    if (path === '/publication/review') return {
      receipt: 'publication-receipt', draft_id: 'local:rc', skill_id: 'local-skill', hashes, description: 'Exact author copy.', files,
      security_check: { upload_allowed: true, summary: 'Allowed.', findings: [] }, local_scan: { allowed: true, summary: 'Passed.', findings: [] },
      ...(professionalism === null ? {} : { professionalism_check: professionalism }), publication_mode: 'open', policy_version: 'policy-1'
    }
    if (path === '/publication/confirm') return confirm()
    throw new Error(`unexpected ${path}`)
  }
}

async function contributeReview(loaded) {
  const { renderPage, click, enter, button } = harness()
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Contribute'))
  await enter(mounted.container.querySelector('input[aria-label="Local skill name"]'), 'local-skill')
  await click(button(mounted, 'Prepare draft'))
  await click(button(mounted, 'Continue to sharing review'))
  return mounted
}

test('review copy: Contribute review hides the placeholder and thanks once with a Catalog link', async () => {
  const { loadPlugin, click, button } = harness()
  const loaded = await loadPlugin(contributeHandler({ confirm: published }))
  const mounted = await contributeReview(loaded)
  const review = mounted.container.querySelector('aside[aria-label="Exact action review"]')
  assert.match(review.textContent, /Local security and upload gate/)
  assert.doesNotMatch(review.textContent, /Professionalism/)
  await click(button(mounted, 'Share this exact reviewed package'))
  const line = thanks(mounted.container)
  assert.equal(line?.textContent, THANKS)
  assert.deepEqual([...line.querySelectorAll('a')].map(item => item.textContent), ['collective wisdom'])
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false, 'no duplicate shared toast')
  assert.doesNotMatch(mounted.container.textContent, /Publication requires attention/)
  await click(line.querySelector('a'))
  assert.deepEqual(loaded.calls.navigate, [])
  assert.equal(thanks(mounted.container), null)
  assert.equal(mounted.container.querySelector('input[aria-label="Local skill name"]'), null, 'the link opens the Catalog tab')
  await mounted.cleanup()
})

for (const [label, result, expected] of [
  ['moderated', { state: 'done', publication_state: 'pending_moderation' }, /^$/],
  ['not linked', { state: 'done', publication_state: 'published', managed_enrollment: { state: 'not_linked' }, detail: 'Recover with: hermes wisdom publication enroll local-skill' }, /Publication requires attention/],
  ['uncertain', { state: 'done', publication_state: 'published', phase: 'publication_unknown', operation_id: 'op-1' }, /Publication requires attention/]
]) {
  test(`review copy: Contribute keeps the ${label} outcome without a thank-you`, async () => {
    const { loadPlugin, click, button } = harness()
    const loaded = await loadPlugin(contributeHandler({ confirm: () => result }))
    const mounted = await contributeReview(loaded)
    await click(button(mounted, 'Share this exact reviewed package'))
    assert.equal(thanks(mounted.container), null)
    assert.doesNotMatch(mounted.container.textContent, /Thank you/)
    if (label === 'moderated') {
      assert.equal(loaded.calls.notify.at(-1)?.message, 'local-skill submitted for team review')
    } else {
      assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
      assert.match(mounted.container.textContent, expected)
    }
    await mounted.cleanup()
  })
}

test('review copy: Contribute keeps a real advisory and blocks a missing professionalism check', async () => {
  const { loadPlugin, button } = harness()
  const advisory = await loadPlugin(contributeHandler({ professionalism: ADVISORY, confirm: published }))
  const shown = await contributeReview(advisory)
  assert.match(shown.container.textContent, /Professionalism review/)
  assert.match(shown.container.textContent, /Review the wording in the intro\./)
  await shown.cleanup()
  const missing = await loadPlugin(contributeHandler({ professionalism: null, confirm: published }))
  const blocked = await contributeReview(missing)
  assert.match(blocked.container.textContent, /Sharing check is unavailable\. Try again\./)
  assert.match(blocked.container.textContent, /confirmation blocked/)
  assert.doesNotMatch(blocked.container.textContent, /The service did not supply this check/)
  assert.equal(button(blocked, 'Share this exact reviewed package').disabled, true)
  await blocked.cleanup()
})

for (const [label, check, shown] of [
  ['placeholder', PLACEHOLDER, false], ['missing', undefined, false], ['advisory', ADVISORY, true],
  ['decision only', { passed: false, summary: 'Wording check blocked this version.' }, true],
  ['unavailable with row findings', { status: 'unavailable', summary: 'Partial professionalism result.', checks: [{ key: 'profanity_or_abuse', status: 'unavailable', finding_count: 2, details: [] }] }, true]
]) {
  test(`review copy: update review shows server professionalism only when it is real (${label})`, async () => {
    const { loadPlugin, renderPage, click, button, hash, bootstrap, updateReview } = harness()
    const managed = { ...bootstrap, installations: [{ skill_id: 'skill-1', slug: 'one', version: 1, modified: true, content_hash: hash('0') }] }
    const review = updateReview()
    const loaded = await loadPlugin((path, options, owner) => {
      if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
      if (path === '/bootstrap') return managed
      if (path.startsWith('/catalog?')) return { skills: [] }
      if (path === '/updates/skill-1?view_id=view-remote-a-A') return { skill_id: 'skill-1', state: 'update_available', installed_version: 1, latest_version: 2 }
      if (path === '/update/review') return { ...review, server_checks: { security_check: review.server_checks.security_check, ...(check ? { professionalism_check: check } : {}) } }
      throw new Error(`unexpected ${path}`)
    })
    const mounted = await renderPage(loaded)
    await click(button(mounted, 'Installed'))
    await click(button(mounted, 'Check for updates'))
    await click(button(mounted, 'Review update'))
    const panel = mounted.container.querySelector('aside[aria-label="Exact action review"]')
    assert.match(panel.textContent, /Server security/)
    if (shown) {
      assert.match(panel.textContent, /Server professionalism/)
      assert.ok(panel.textContent.includes(check.summary), 'the real result stays visible')
      if (check === ADVISORY) assert.match(panel.textContent, /Review the wording in the intro\./)
      if (check.passed === false) assert.match(panel.textContent, /Server: blocked/)
    } else {
      assert.doesNotMatch(panel.textContent, /professionalism/i)
    }
    await mounted.cleanup()
  })
}

// The package's own benefit copy in the update review: publisher text, bounded, never a check.
async function openUpdateReview(overrides) {
  const { loadPlugin, renderPage, click, button, hash, bootstrap, updateReview } = harness()
  const managed = { ...bootstrap, installations: [{ skill_id: 'skill-1', slug: 'one', version: 1, modified: true, content_hash: hash('0') }] }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return managed
    if (path.startsWith('/catalog?')) return { skills: [] }
    if (path === '/updates/skill-1?view_id=view-remote-a-A') return { skill_id: 'skill-1', state: 'update_available', installed_version: 1, latest_version: 2 }
    if (path === '/update/review') return updateReview(overrides)
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Installed'))
  await click(button(mounted, 'Check for updates'))
  await click(button(mounted, 'Review update'))
  const panel = mounted.container.querySelector('aside[aria-label="Exact action review"]')
  const update = button(mounted, 'Update')
  return { mounted, panel, copy: panel.querySelector('[data-testid="wisdom-publisher-copy"]'), updateDisabled: update.disabled }
}

test('review copy: update review shows the publisher benefit copy as untrusted text beside the checks', async () => {
  const plain = await openUpdateReview({})
  assert.equal(plain.copy, null, 'no publisher copy, no section')
  assert.doesNotMatch(plain.panel.textContent, /What it does|Why it may help/)
  await plain.mounted.cleanup()
  const shown = await openUpdateReview({
    editorial_description: 'Finds billing queries <b>fast</b>.', author_description: 'Author text.',
    coworker_benefit: 'Skip writing the joins by hand.', version_explanation: 'Version note.'
  })
  assert.ok(shown.copy, 'publisher copy is shown')
  assert.match(shown.copy.textContent, /From the publisher \(not a safety check\)/)
  assert.match(shown.copy.textContent, /What it doesFinds billing queries <b>fast<\/b>\./)
  assert.match(shown.copy.textContent, /Why it may helpSkip writing the joins by hand\./)
  assert.equal(shown.copy.querySelector('b'), null, 'copy renders as inert text')
  assert.doesNotMatch(shown.copy.textContent, /Author text|Version note/)
  assert.match(shown.panel.textContent, /Server security/)
  assert.match(shown.panel.textContent, /Local scanner/)
  assert.equal(shown.updateDisabled, plain.updateDisabled, 'copy never changes confirmation')
  await shown.mounted.cleanup()
})

test('review copy: update review publisher copy falls back, is bounded and ignores non-text', async () => {
  const fallback = await openUpdateReview({ author_description: 'Author text.', version_explanation: 'Version note.' })
  assert.match(fallback.copy.textContent, /What it doesAuthor text\./)
  assert.match(fallback.copy.textContent, /Why it may helpVersion note\./)
  await fallback.mounted.cleanup()
  const long = 'x'.repeat(2000)
  const bounded = await openUpdateReview({ editorial_description: long, coworker_benefit: { html: '<i>x</i>' }, verified_facts: { coworker_benefit: '  ' } })
  const shownText = bounded.copy.textContent.replace(/^.*What it does/, '')
  assert.ok(shownText.length <= 321, `bounded, got ${shownText.length}`)
  assert.ok(shownText.endsWith('…'))
  assert.doesNotMatch(bounded.copy.textContent, /Why it may help/)
  await bounded.mounted.cleanup()
})
