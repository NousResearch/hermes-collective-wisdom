import assert from 'node:assert/strict'
import test from 'node:test'

// The team library: the Wisdom page catalog, the /wisdom popup and their access states.
// Loaded after plugin.test.mjs shares its harness through globalThis.__wisdomHarness.
const harness = () => globalThis.__wisdomHarness
const buttons = mounted => [...mounted.container.querySelectorAll('button')]
const buttonNamed = (mounted, name) => buttons(mounted).find(item => item.textContent === name)
const headings = mounted => [...mounted.container.querySelectorAll('h1, h2, h3')].map(node => node.textContent)

function libraryHandler(view = {}, overrides = {}) {
  return (path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}`, ...view }
    if (path in overrides) return overrides[path](path, options, owner)
    return harness().baseHandler(path, options, owner)
  }
}

async function openPopup(loaded) {
  const mounted = await harness().renderComposerContribution(loaded)
  assert.equal(await harness().submitComposer(loaded, { text: '/wisdom' }), null)
  await harness().settle()
  return mounted
}

test('library access: page calls the catalog the team library and keeps the Wisdom tab', async () => {
  const loaded = await harness().loadPlugin(libraryHandler())
  const nav = loaded.calls.registrations.find(item => item.area === 'sidebar.nav')
  assert.equal(nav.data.label, 'Wisdom')
  assert.equal(nav.data.path, '/collective-wisdom')
  const mounted = await harness().renderPage(loaded)
  assert.ok(buttonNamed(mounted, 'Team library'), 'the first section is the team library')
  assert.equal(buttonNamed(mounted, 'Catalog'), undefined)
  assert.ok(headings(mounted).includes('Team library'), 'an unnamed team falls back to the generic heading')
  assert.match(mounted.container.textContent, /Skills your team shares/)
  assert.ok(mounted.container.querySelector('[data-testid="catalog-skill-skill-1"]'), 'rows still render under the heading')
  await mounted.cleanup()
  loaded.dispose()
})

test('library access: a known team name heads the library on the page and in the popup', async () => {
  const loaded = await harness().loadPlugin(libraryHandler({ team_name: '  Acme Labs  ' }))
  const page = await harness().renderPage(loaded)
  assert.ok(headings(page).includes('Acme Labs skills'))
  assert.equal(headings(page).includes('Team library'), false)
  await page.cleanup()
  const popup = await openPopup(loaded)
  assert.ok(headings(popup).includes('Acme Labs skills'))
  await popup.cleanup()
  loaded.dispose()
})

for (const [kind, value] of [['control character', 'Acme\u0007Labs'], ['blank', '   '], ['non-string', { name: 'Acme' }], ['oversized', 'A'.repeat(201)]]) {
  test(`library access: ${kind} team name falls back to Team library`, async () => {
    const loaded = await harness().loadPlugin(libraryHandler({ team_name: value }))
    const mounted = await harness().renderPage(loaded)
    assert.ok(headings(mounted).includes('Team library'))
    assert.doesNotMatch(mounted.container.textContent, /Acme|AAAAAAAAAA|object Object/)
    await mounted.cleanup()
    loaded.dispose()
  })
}

test('library access: /wisdom popup says it shows the team library and is inset from the edges', async () => {
  const loaded = await harness().loadPlugin(libraryHandler())
  const mounted = await openPopup(loaded)
  const dialog = mounted.container.querySelector('[role="dialog"]')
  assert.ok(dialog, '/wisdom still opens the in-chat popup')
  const title = dialog.querySelector('h2')
  assert.equal(title.textContent, 'Collective Wisdom')
  assert.match(dialog.textContent, /your team shares/)
  assert.doesNotMatch(dialog.textContent, /Declared setup commands|Shared skills/)
  assert.ok(headings(mounted).includes('Team library'))
  const shell = title.parentElement.parentElement
  assert.equal(shell.style.width, 'calc(100vw - 200px)', 'about 100px on each side on wide screens')
  assert.equal(shell.style.maxWidth, '48rem')
  assert.ok(buttonNamed(mounted, 'Install'), 'install controls are unchanged')
  await mounted.cleanup()
  loaded.dispose()
})

test('library access: signed out page asks to sign in, not that Wisdom is unavailable', async () => {
  const loaded = await harness().loadPlugin(libraryHandler({}, {
    '/bootstrap': () => ({ ...harness().bootstrap, status: { configured: false, state: 'signed_out' } })
  }))
  const mounted = await harness().renderPage(loaded)
  assert.ok(headings(mounted).includes('Sign in to see your team library'))
  assert.match(mounted.container.textContent, /not signed in to Nous/)
  assert.match(mounted.container.textContent, /Nothing is shared with your team or installed without your approval\./)
  assert.doesNotMatch(mounted.container.textContent, /temporarily unavailable|does not have Collective Wisdom/)
  await harness().click(buttonNamed(mounted, 'Connect with Nous'))
  assert.deepEqual(loaded.calls.navigate, ['/settings?tab=providers&pview=accounts'])
  await mounted.cleanup()
  loaded.dispose()
})

test('library access: team disabled explains a signed-in account without offering sign-in', async () => {
  const loaded = await harness().loadPlugin(libraryHandler({}, {
    '/bootstrap': () => ({ ...harness().bootstrap, status: { configured: false, state: 'team_disabled' } })
  }))
  const mounted = await harness().renderPage(loaded)
  assert.ok(headings(mounted).includes('Your team does not have Collective Wisdom enabled.'))
  assert.match(mounted.container.textContent, /You're signed in/)
  assert.equal(buttonNamed(mounted, 'Connect with Nous'), undefined)
  assert.doesNotMatch(mounted.container.textContent, /temporarily unavailable/)
  await mounted.cleanup()
  loaded.dispose()
})

test('library access: unavailable is not reported as signed out and can be rechecked', async () => {
  let reads = 0
  const loaded = await harness().loadPlugin(libraryHandler({}, {
    '/bootstrap': () => {
      reads += 1
      return reads === 1
        ? { ...harness().bootstrap, status: { configured: false, state: 'unavailable' } }
        : harness().bootstrap
    }
  }))
  const mounted = await harness().renderPage(loaded)
  assert.ok(headings(mounted).includes('Collective Wisdom is temporarily unavailable.'))
  assert.match(mounted.container.textContent, /couldn't check your Nous account/)
  assert.doesNotMatch(mounted.container.textContent, /Connect with Nous|login|Sign in/)
  await harness().click(buttonNamed(mounted, 'Try again'))
  assert.equal(reads, 2)
  assert.ok(headings(mounted).includes('Team library'))
  assert.ok(!loaded.calls.rest.some(([path]) => /^\/(install|update|publication)/.test(path)))
  await mounted.cleanup()
  loaded.dispose()
})

for (const state of ['signed_out', 'team_disabled', 'unavailable']) {
  test(`library access: popup distinguishes ${state}`, async () => {
    const loaded = await harness().loadPlugin(libraryHandler({ access: state }))
    const mounted = await openPopup(loaded)
    const text = mounted.container.textContent
    assert.equal(/Sign in to see your team library/.test(text), state === 'signed_out')
    assert.equal(Boolean(buttonNamed(mounted, 'Connect with Nous')), state === 'signed_out')
    assert.equal(/temporarily unavailable/.test(text), state === 'unavailable')
    assert.equal(/does not have Collective Wisdom enabled/.test(text), state === 'team_disabled')
    assert.ok(!loaded.calls.rest.some(([path]) => path.startsWith('/catalog')))
    if (state === 'unavailable') {
      const views = () => loaded.calls.rest.filter(([path]) => path === '/views').length
      const before = views()
      await harness().click(buttonNamed(mounted, 'Try again'))
      assert.equal(views(), before + 1)
    }
    await mounted.cleanup()
    loaded.dispose()
  })
}

test('library access: Installed and read failures name the team library, never Catalog', async () => {
  const removed = { skill_id: 'skill-1', slug: 'one', version: 1, state: 'removed', modified: false,
    removed_outside_wisdom: true, status_text: 'Removed from this computer outside Wisdom' }
  for (const installations of [[], [removed]]) {
    const loaded = await harness().loadPlugin(libraryHandler({}, {
      '/bootstrap': () => ({ ...harness().bootstrap, installations })
    }))
    const mounted = await harness().renderPage(loaded)
    await harness().click(buttonNamed(mounted, 'Installed'))
    assert.match(mounted.container.textContent,
      installations.length ? /Install it again from the team library\./ : /Install a shared skill from the team library\./)
    assert.doesNotMatch(mounted.container.textContent, /Catalog/)
    await mounted.cleanup()
    loaded.dispose()
  }
  const failing = await harness().loadPlugin((path, options, owner) => {
    if (path.startsWith('/catalog?')) throw new Error('listing failed')
    return libraryHandler()(path, options, owner)
  })
  const page = await harness().renderPage(failing)
  assert.match(page.container.textContent, /Team library unavailable/)
  assert.doesNotMatch(page.container.textContent, /Catalog/)
  await page.cleanup()
  failing.dispose()
})

test('library access: loading states say what is loading', async () => {
  const never = new Promise(() => undefined)
  const blocked = await harness().loadPlugin(libraryHandler({}, { '/bootstrap': () => never }))
  const page = await harness().renderPage(blocked)
  assert.equal(page.container.querySelector('[role="status"]')?.textContent, 'Loading Collective Wisdom…')
  await page.cleanup()
  blocked.dispose()

  const listing = await harness().loadPlugin((path, options, owner) =>
    path.startsWith('/catalog?') ? never : libraryHandler()(path, options, owner))
  const loadingPage = await harness().renderPage(listing)
  assert.ok(headings(loadingPage).includes('Team library'))
  assert.equal(loadingPage.container.querySelector('[role="status"]')?.textContent, 'Loading skills…')
  await loadingPage.cleanup()
  listing.dispose()

  const viewing = await harness().loadPlugin((path, options, owner) =>
    path === '/views' ? never : libraryHandler()(path, options, owner))
  const popup = await openPopup(viewing)
  assert.equal(popup.container.querySelector('[role="status"]')?.textContent, 'Loading your team library…')
  await popup.cleanup()
  viewing.dispose()
})
