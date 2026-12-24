import assert from 'node:assert/strict'
import test from 'node:test'

// Install feedback in the Wisdom catalog list, its details, and the in-chat dialog. Loaded after
// plugin.test.mjs shares its harness through globalThis.__wisdomHarness. Each case drives the
// rendered DOM: progress while the review and the confirmation run, a confirmed result naming
// where the installed copy is managed, and an accurate message when a request fails.
const harness = () => globalThis.__wisdomHarness

function deferred() {
  let resolve
  let reject
  const promise = new Promise((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

const row = (mounted, id = 'skill-1') => mounted.container.querySelector(`[data-testid="catalog-skill-${id}"]`)
const rowButton = (mounted, name, id = 'skill-1') => [...row(mounted, id).querySelectorAll('button')].find(item => item.textContent === name)
const restCount = (loaded, path) => loaded.calls.rest.filter(([called]) => called === path || called.startsWith(path)).length
const electronError = (status, detail) => new Error(`Error invoking remote method 'hermes:api': Error: ${status}: ${JSON.stringify({ detail })}`)

// A catalog whose status, details and installed inventory move to installed after the confirmation.
function installingCatalog({ review, confirm } = {}) {
  const state = { installed: false }
  const status = () => state.installed
    ? { state: 'installed', text: 'Installed v2', installed_version: 2, latest_version: 2 }
    : { state: 'not_installed', text: 'Not installed', installed_version: null, latest_version: 2 }
  const handler = async (path, options, owner) => {
    const { baseHandler, bootstrap, hash, installReview } = harness()
    if (path === '/bootstrap') return { ...bootstrap, installations: state.installed ? [{ skill_id: 'skill-1', slug: 'one', version: 2, content_hash: hash('0'), target_path: '/tmp/managed/one' }] : [] }
    if (path.startsWith('/catalog?')) return { skills: [{ id: 'skill-1', slug: 'one', author_description: 'Useful skill', latest_version: 2, installation_status: status() }] }
    if (path === '/catalog/skill-1') return { id: 'skill-1', slug: 'one', author_description: 'Useful skill', latest_version: 2, installation_status: status() }
    if (path === '/install/review') return review ? review() : installReview()
    if (path === '/install/confirm') {
      const result = confirm ? await confirm() : { installed: true, skill_id: 'skill-1', version: 2 }
      if (result?.installed === true) state.installed = true
      return result
    }
    return baseHandler(path, options, owner)
  }
  return { handler, state }
}

test('install feedback: list Install shows progress, then a confirmed result with where to manage it', async t => {
  const { button, click, loadPlugin, renderPage, settle } = harness()
  const review = deferred()
  const confirm = deferred()
  const { handler } = installingCatalog({ review: () => review.promise, confirm: () => confirm.promise })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())

  await click(rowButton(mounted, 'Install'))
  assert.match(row(mounted).textContent, /Checking one before installing/)
  assert.equal(rowButton(mounted, 'Install').disabled, true)
  assert.ok(row(mounted).querySelector('[role="status"]'), 'progress is announced to assistive technology')

  review.resolve(harness().installReview())
  await settle()
  assert.match(row(mounted).textContent, /Installing one/)
  assert.doesNotMatch(row(mounted).textContent, /Checking one/)

  confirm.resolve({ installed: true, skill_id: 'skill-1', version: 2 })
  await settle()
  assert.match(row(mounted).textContent, /✅ one installed/)
  assert.match(row(mounted).textContent, /To update or remove it, open Installed/)
  assert.match(row(mounted).textContent, /Installed v2/)
  assert.doesNotMatch(row(mounted).textContent, /Installing one/)
  assert.equal(rowButton(mounted, 'Install'), undefined)
  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ one installed')
  assert.equal(restCount(loaded, '/install/confirm'), 1)

  await click(button(mounted, 'Installed'))
  assert.match(mounted.container.textContent, /one/)
  assert.ok(button(mounted, 'Remove'), 'the installed copy is manageable from Installed')
})

test('install feedback: slash dialog list confirms the install in its row', async t => {
  const { click, loadPlugin, renderComposerContribution, submitComposer } = harness()
  const { handler } = installingCatalog()
  const loaded = await loadPlugin(handler)
  const mounted = await renderComposerContribution(loaded)
  t.after(() => mounted.cleanup())
  assert.equal(await submitComposer(loaded, { text: '/wisdom' }), null)

  await click(rowButton(mounted, 'Install'))
  assert.match(row(mounted).textContent, /✅ one installed/)
  assert.match(row(mounted).textContent, /To update or remove it, open Installed in Collective Wisdom/)
  assert.equal(restCount(loaded, '/install/confirm'), 1)
})

test('install feedback: details Install shows progress and the confirmed result in place', async t => {
  const { button, click, loadPlugin, renderPage, settle } = harness()
  const confirm = deferred()
  const { handler } = installingCatalog({ confirm: () => confirm.promise })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())

  await click(button(mounted, 'View'))
  await click(button(mounted, 'Install'))
  assert.match(mounted.container.textContent, /Installing one/)
  confirm.resolve({ installed: true, skill_id: 'skill-1', version: 2 })
  await settle()
  assert.match(mounted.container.textContent, /Details — one/)
  assert.match(mounted.container.textContent, /✅ one installed.*To update or remove it, open Installed/)
})

test('install feedback: a refused review says nothing was installed and stays safely retryable', async t => {
  const { loadPlugin, click, renderPage } = harness()
  const { handler } = installingCatalog({ review: () => { throw electronError(409, 'This skill version is no longer offered.') } })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())

  await click(rowButton(mounted, 'Install'))
  const shown = row(mounted).textContent
  assert.match(shown, /one was not installed/)
  assert.match(shown, /This skill changed since it was listed\./)
  assert.match(shown, /Nothing was installed\. You can try again\./)
  assert.doesNotMatch(shown, /no longer offered|Error invoking remote method|hermes:api|409|"detail"/)
  assert.equal(restCount(loaded, '/install/confirm'), 0)
  assert.equal(loaded.calls.notify.at(-1)?.message, 'Could not prepare the package review')
  assert.equal(rowButton(mounted, 'Install').disabled, false)

  await click(rowButton(mounted, 'Install'))
  assert.equal(restCount(loaded, '/install/review'), 2, 'a refused review can be requested again')
  assert.equal(restCount(loaded, '/install/confirm'), 0)
})

test('install feedback: a failed confirmation reports an unknown result and rereads status without retrying', async t => {
  const { loadPlugin, click, renderPage } = harness()
  const { handler } = installingCatalog({ confirm: () => { throw electronError(500, 'Install interrupted') } })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())
  const catalogReads = restCount(loaded, '/catalog?')

  await click(rowButton(mounted, 'Install'))
  const shown = row(mounted).textContent
  assert.match(shown, /Install result unknown for one/)
  assert.match(shown, /The service could not complete this request\./)
  assert.doesNotMatch(shown, /Install interrupted|hermes:api|500/)
  assert.match(shown, /Check Installed before trying again/)
  assert.doesNotMatch(shown, /✅|was not installed|Nothing was installed/)
  assert.equal(restCount(loaded, '/install/confirm'), 1)
  assert.ok(restCount(loaded, '/catalog?') > catalogReads, 'the visible status is reread after an uncertain confirmation')
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  assert.notEqual(loaded.calls.notify.at(-1)?.message, 'Could not prepare the package review')
})

test('install feedback: an unidentified non-success result stays visible in the details', async t => {
  const { button, click, loadPlugin, renderPage } = harness()
  const { handler } = installingCatalog({ confirm: () => ({ state: 'unknown', detail: 'No completion was recorded.' }) })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())

  await click(button(mounted, 'View'))
  await click(button(mounted, 'Install'))
  assert.match(mounted.container.textContent, /Install requires attention for one/)
  assert.match(mounted.container.textContent, /Check its status before trying again/)
  assert.doesNotMatch(mounted.container.textContent, /✅ one installed/)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
})

test('install feedback: a review needing attention takes focus instead of opening out of view', async t => {
  const { click, loadPlugin, renderPage, installReview } = harness()
  const { handler } = installingCatalog({ review: () => installReview({
    compatibility: { outcome: 'partial', satisfied: [], setup_actions: [], limitations: ['Needs a different operating system'], blocked: [] },
    policy: { requested_update_mode: null, requires_explicit_confirmation: true, scan_requires_confirmation: false, compatibility_requires_confirmation: true }
  }) })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())

  // A browser can center a tall focused region with its first warning off screen.
  const proto = mounted.container.ownerDocument.defaultView.HTMLElement.prototype
  const original = Object.getOwnPropertyDescriptor(proto, 'scrollIntoView')
  const scrolls = []
  Object.defineProperty(proto, 'scrollIntoView', { configurable: true, value(options) { scrolls.push([this, options?.block]) } })
  try {
    await click(rowButton(mounted, 'Install'))
  } finally {
    if (original) Object.defineProperty(proto, 'scrollIntoView', original)
    else delete proto.scrollIntoView
  }
  assert.ok(scrolls.some(([node, block]) => node === document.activeElement && block === 'start'), 'show the start of the focused review')
  const review = mounted.container.querySelector('aside[aria-label="Exact action review"]')
  assert.ok(review)
  assert.notEqual(document.activeElement, document.body)
  assert.ok(document.activeElement.contains(review), 'focus moves to the opened review')
  assert.equal(restCount(loaded, '/install/confirm'), 0)
})

const partialReview = () => harness().installReview({
  compatibility: { outcome: 'partial', satisfied: [], setup_actions: [], limitations: ['Needs a different operating system'], blocked: [] },
  policy: { requested_update_mode: null, requires_explicit_confirmation: true, scan_requires_confirmation: false, compatibility_requires_confirmation: true }
})

for (const failing of [false, true]) test(`install feedback: confirming an opened review reports ${failing ? 'an unknown result' : 'the installed result'}`, async t => {
  const { click, loadPlugin, renderPage } = harness()
  const { handler } = installingCatalog({ review: partialReview, confirm: () => {
    if (failing) throw electronError(500, 'Install interrupted')
    return { installed: true, skill_id: 'skill-1', version: 2 }
  } })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())

  await click(rowButton(mounted, 'Install'))
  await click(mounted.container.querySelector('[role="checkbox"][aria-label="Accept install partial compatibility"]'))
  const reviewInstall = [...mounted.container.querySelectorAll('aside[aria-label="Exact action review"] button')].find(item => item.textContent === 'Install')
  await click(reviewInstall)
  assert.equal(restCount(loaded, '/install/confirm'), 1)
  if (failing) {
    assert.equal(mounted.container.querySelector('[role="region"][aria-label="Install review for one"]'), null, 'a sent receipt cannot be submitted again')
    assert.match(row(mounted).textContent, /Install result unknown for one.*The service could not complete this request\..*Check Installed before trying again/)
    assert.doesNotMatch(row(mounted).textContent, /Install interrupted/)
    assert.equal(loaded.calls.notify.at(-1)?.message, 'The reviewed package action may not have finished. Check Installed before trying again.')
    assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  } else {
    assert.equal(mounted.container.querySelector('aside[aria-label="Exact action review"]'), null)
    assert.match(row(mounted).textContent, /✅ one installed.*To update or remove it, open Installed/)
    assert.equal(loaded.calls.notify.at(-1)?.message, '✅ one installed')
  }
})

test('install feedback: a profile switch during confirmation shows no late result', async t => {
  const { act, click, loadPlugin, renderPage, settle } = harness()
  const confirm = deferred()
  const { handler } = installingCatalog({ confirm: () => confirm.promise })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())

  await click(rowButton(mounted, 'Install'))
  assert.match(row(mounted).textContent, /Installing one/)
  await act(async () => loaded.profile.set('B'))
  await settle()
  confirm.resolve({ installed: true, skill_id: 'skill-1', version: 2 })
  await settle()
  assert.match(mounted.container.textContent, /profile B/)
  assert.doesNotMatch(mounted.container.textContent, /Installing one|✅ one installed/)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
})

test('install feedback: thrown HTML, paths and service text never reach the visible failure', async t => {
  const { loadPlugin, click, renderPage } = harness()
  const thrown = [
    new Error('<html><body><h1>502 Bad Gateway</h1></body></html>'),
    electronError(403, 'Denied by policy at /srv/wisdom/policy.py line 12'),
    Object.assign(new Error('Traceback (most recent call last): File "/home/user/app.py"'), { status: 404 }),
    electronError(503, 'upstream /var/run/socket')
  ]
  const expected = [/The service could not complete this request\./, /Your account does not have access to this skill\./, /This skill or version is no longer in the catalog\./, /Collective Wisdom is temporarily unavailable\./]
  let attempt = 0
  const { handler } = installingCatalog({ review: () => { throw thrown[attempt++] } })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())

  for (const line of expected) {
    await click(rowButton(mounted, 'Install'))
    const shown = row(mounted).textContent
    assert.match(shown, /one was not installed/)
    assert.match(shown, line)
    assert.doesNotMatch(shown, /<|html|Bad Gateway|\/srv|\/home|\/var|policy\.py|Traceback|Denied|upstream|hermes:api/)
  }
  assert.equal(restCount(loaded, '/install/confirm'), 0)
})

test('install feedback: the next attempt clears the previous result and a sent review is never resubmitted', async t => {
  const { click, loadPlugin, renderPage, settle } = harness()
  const secondReview = deferred()
  let reviews = 0
  let confirms = 0
  const { handler } = installingCatalog({
    review: () => ++reviews === 1 ? partialReview() : secondReview.promise,
    confirm: () => { if (++confirms === 1) throw electronError(500, 'Install interrupted'); return { installed: true, skill_id: 'skill-1', version: 2 } }
  })
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())
  const reviewInstall = () => [...mounted.container.querySelectorAll('aside[aria-label="Exact action review"] button')].find(item => item.textContent === 'Install')

  await click(rowButton(mounted, 'Install'))
  await click(mounted.container.querySelector('[role="checkbox"][aria-label="Accept install partial compatibility"]'))
  await click(reviewInstall())
  assert.match(row(mounted).textContent, /Install result unknown for one/)
  assert.equal(reviewInstall(), undefined, 'the sent review offers no second Install')
  assert.equal(restCount(loaded, '/install/confirm'), 1)

  await click(rowButton(mounted, 'Install'))
  assert.match(row(mounted).textContent, /Checking one before installing/)
  assert.doesNotMatch(mounted.container.textContent, /Install result unknown|was not installed/)
  secondReview.resolve(harness().installReview())
  await settle()
  assert.match(row(mounted).textContent, /✅ one installed/)
  assert.doesNotMatch(mounted.container.textContent, /Install result unknown/)
  assert.equal(restCount(loaded, '/install/review'), 2)
  assert.equal(restCount(loaded, '/install/confirm'), 2, 'only the fresh review was confirmed')
})

test('install feedback: with several rows the result stays on its row and no second action starts mid-flight', async t => {
  const { act, baseHandler, bootstrap, click, installReview, loadPlugin, renderPage, settle } = harness()
  // two needs an acknowledged review, so its confirmation runs from the review panel.
  const confirm = deferred()
  const skill = (id, slug) => ({ id, slug, author_description: 'Useful skill', latest_version: 2, installation_status: { state: 'not_installed', text: 'Not installed', installed_version: null, latest_version: 2 } })
  const handler = async (path, options, owner) => {
    if (path === '/bootstrap') return { ...bootstrap, installations: [] }
    if (path.startsWith('/catalog?')) return { skills: [skill('skill-1', 'one'), skill('skill-2', 'two')] }
    if (path === '/install/review') {
      const body = typeof options?.body === 'string' ? JSON.parse(options.body) : options?.body
      return body?.reference?.startsWith('skill-2')
        ? { ...partialReview(), receipt: 'install-receipt-2', skill_id: 'skill-2', slug: 'two' }
        : installReview()
    }
    if (path === '/install/confirm') return confirm.promise
    return baseHandler(path, options, owner)
  }
  const loaded = await loadPlugin(handler)
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())

  await click(rowButton(mounted, 'Install', 'skill-2'))
  await click(mounted.container.querySelector('[role="checkbox"][aria-label="Accept install partial compatibility"]'))
  await click([...mounted.container.querySelectorAll('aside[aria-label="Exact action review"] button')].find(item => item.textContent === 'Install'))
  assert.match(mounted.container.querySelector('[role="region"][aria-label="Install review for two"]').textContent, /Installing two/)
  assert.doesNotMatch(row(mounted, 'skill-1').textContent, /Installing|Checking/)
  assert.equal(rowButton(mounted, 'Install', 'skill-1').disabled, true)
  await act(async () => rowButton(mounted, 'Install', 'skill-1').click())
  await act(async () => rowButton(mounted, 'Install', 'skill-2').click())
  confirm.resolve({ installed: true, skill_id: 'skill-2', version: 2 })
  await settle()
  assert.match(row(mounted, 'skill-2').textContent, /✅ two installed/)
  assert.doesNotMatch(row(mounted, 'skill-1').textContent, /✅|installed\./)
  assert.equal(restCount(loaded, '/install/review'), 1)
  assert.equal(restCount(loaded, '/install/confirm'), 1)
})
