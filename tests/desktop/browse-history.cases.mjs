import assert from 'node:assert/strict'
import test from 'node:test'

// Browser Back/Forward on the Wisdom page. The host's documented `host.navigate(path)` writes the
// hash route (HashRouter), and its contributed route matches the exact path `/collective-wisdom`
// whatever the query. The harness navigate below does what the real host does: it writes
// `window.location.hash`, so jsdom history (back/forward, hashchange, popstate) stands in for the
// browser. Loaded after plugin.test.mjs, which shares its harness through globalThis.__wisdomHarness.
const harness = () => globalThis.__wisdomHarness
const ROUTE = '/collective-wisdom'

async function loadRouted(handler, initial = {}) {
  const { loadPlugin, settle } = harness()
  window.location.hash = `#${ROUTE}`
  await settle()
  return loadPlugin(handler, { ...initial, onNavigate: path => { window.location.hash = `#${path}` } })
}

async function leaveRoute() {
  window.location.hash = ''
  await harness().settle()
}

async function travel(direction) {
  const { act, settle } = harness()
  await act(async () => { window.history[direction]() })
  await settle(60)
}

const hashQuery = () => window.location.hash.replace(/^#/, '')
const reviewHandler = (path, options, owner) => {
  const { baseHandler, installReview } = harness()
  if (path === '/install/review') return installReview({ setup_commands: ['npm run setup'] })
  return baseHandler(path, options, owner)
}

test('browse history: section tabs are hash routes that Back and Forward restore', async () => {
  const { baseHandler, button, click, renderPage } = harness()
  const loaded = await loadRouted(baseHandler)
  const page = await renderPage(loaded)
  try {
    assert.ok(page.container.querySelector('[data-testid="catalog-skill-skill-1"]'))
    await click(button(page, 'Installed'))
    assert.deepEqual(loaded.calls.navigate, [`${ROUTE}?tab=installed`])
    assert.equal(Boolean(page.container.querySelector('[data-testid="catalog-skill-skill-1"]')), false)
    await travel('back')
    assert.equal(hashQuery(), ROUTE)
    assert.ok(page.container.querySelector('[data-testid="catalog-skill-skill-1"]'), 'Back returns to the library list')
    await travel('forward')
    assert.equal(Boolean(page.container.querySelector('[data-testid="catalog-skill-skill-1"]')), false, 'Forward returns to Installed')
    assert.equal(button(page, 'Installed').getAttribute('data-variant'), 'secondary')
  } finally {
    await page.cleanup()
    await leaveRoute()
  }
})

test('browse history: library selection follows Back/Forward without skill ids in the URL', async () => {
  const { button, click, renderPage } = harness()
  const loaded = await loadRouted(reviewHandler)
  const page = await renderPage(loaded)
  try {
    await click(button(page, 'View'))
    assert.match(page.container.textContent, /Details — One/)
    assert.equal(loaded.calls.navigate.length, 1)
    assert.match(loaded.calls.navigate[0], /^\/collective-wisdom\?tab=catalog&skill=\d+$/)
    assert.doesNotMatch(window.location.hash, /skill-1|view-|remote-a|receipt/)
    await travel('back')
    assert.doesNotMatch(page.container.textContent, /Details — One/)
    assert.ok(page.container.querySelector('[data-testid="catalog-skill-skill-1"]'))
    await travel('forward')
    assert.match(page.container.textContent, /Details — One/, 'Forward reopens the same selection')
  } finally {
    await page.cleanup()
    await leaveRoute()
  }
})

test('browse history: a previous app session cannot alias a newly opened skill', async () => {
  const { baseHandler, button, click, renderPage } = harness()
  async function firstSelection() {
    const loaded = await loadRouted(baseHandler)
    const page = await renderPage(loaded)
    try {
      await click(button(page, 'View'))
      return hashQuery()
    } finally {
      await page.cleanup()
      await leaveRoute()
    }
  }
  const previous = await firstSelection()
  assert.notEqual(await firstSelection(), previous)
})

test('browse history: Back closes an open review and Forward never reopens its receipt', async () => {
  const { button, click, renderPage } = harness()
  const loaded = await loadRouted(reviewHandler)
  const page = await renderPage(loaded)
  const reviewCalls = () => loaded.calls.rest.filter(([path]) => path === '/install/review').length
  try {
    await click(button(page, 'View'))
    const detailInstall = [...page.container.querySelectorAll('button')].filter(item => item.textContent === 'Install').at(-1)
    await click(detailInstall)
    assert.ok(page.container.querySelector('aside[aria-label="Exact action review"]'))
    assert.equal(reviewCalls(), 1)
    await travel('back')
    // Booleans, not elements: node's assert would format a whole jsdom node on failure.
    assert.equal(Boolean(page.container.querySelector('aside[aria-label="Exact action review"]')), false)
    await travel('forward')
    assert.match(page.container.textContent, /Details — One/)
    assert.equal(Boolean(page.container.querySelector('aside[aria-label="Exact action review"]')), false, 'no receipt is reopened from history')
    assert.equal(reviewCalls(), 1, 'history travel prepares no new review')
    assert.equal(loaded.calls.rest.some(([path]) => path.includes('/confirm')), false)
  } finally {
    await page.cleanup()
    await leaveRoute()
  }
})

test('browse history: entries are scoped to connection and profile and forged queries are ignored', async () => {
  const { act, baseHandler, button, click, renderPage, settle } = harness()
  const loaded = await loadRouted(baseHandler)
  const page = await renderPage(loaded)
  try {
    await click(button(page, 'View'))
    const entry = hashQuery()
    assert.match(page.container.textContent, /Details — One/)
    await act(async () => loaded.profile.set('B'))
    await settle(60)
    assert.doesNotMatch(page.container.textContent, /Details — One/, 'another profile cannot reopen the selection')
    await act(async () => { loaded.profile.set('A'); loaded.connectionId.set('remote-b') })
    await settle(60)
    assert.doesNotMatch(page.container.textContent, /Details — One/, 'another connection cannot reopen the selection')
    await act(async () => loaded.connectionId.set('remote-a'))
    await settle(60)
    assert.equal(hashQuery(), entry, 'scope changes never rewrite the URL')
    for (const forged of ['?tab=catalog&skill=skill-1', '?tab=admin', '?tab=catalog&skill=999']) {
      window.location.hash = `#${ROUTE}${forged}`
      await settle(60)
      assert.doesNotMatch(page.container.textContent, /Details — One/, `${forged} selects nothing`)
      assert.ok(page.container.querySelector('[data-testid="catalog-skill-skill-1"]'))
    }
    assert.equal(loaded.calls.rest.some(([path]) => path === '/catalog/999'), false)
  } finally {
    await page.cleanup()
    await leaveRoute()
  }
})

test('browse history: off-route pages and the /wisdom popup keep local state and never navigate', async () => {
  const { baseHandler, button, click, loadPlugin, renderComposerContribution, renderPage, submitComposer } = harness()
  await leaveRoute()
  const offRoute = await loadPlugin(baseHandler)
  const tile = await renderPage(offRoute)
  try {
    await click(button(tile, 'Installed'))
    await click(button(tile, 'Team library'))
    await click(button(tile, 'View'))
    assert.match(tile.container.textContent, /Details — One/)
    assert.deepEqual(offRoute.calls.navigate, [])
  } finally {
    await tile.cleanup()
  }
  const loaded = await loadRouted(baseHandler)
  const chat = await renderComposerContribution(loaded)
  try {
    assert.equal(await submitComposer(loaded, { text: '/wisdom' }), null)
    await click(button(chat, 'View'))
    await click(button(chat, 'Back'))
    assert.deepEqual(loaded.calls.navigate, [])
    assert.equal(hashQuery(), ROUTE)
  } finally {
    await chat.cleanup()
    await leaveRoute()
  }
})
