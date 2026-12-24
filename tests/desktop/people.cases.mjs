import assert from 'node:assert/strict'
import test from 'node:test'

// People-centric catalog browsing: readable names, authors, recency and install counts,
// plus the author filter. Loaded after plugin.test.mjs shares its harness through
// globalThis.__wisdomPeopleHarness. /catalog rows carry no names; names come from the
// separate optional /catalog/people read (hermes_wisdom_plugin/catalog_people.py).
const harness = () => globalThis.__wisdomPeopleHarness

const DAY = 24 * 60 * 60 * 1000
const ago = days => new Date(Date.now() - days * DAY).toISOString()
const notInstalled = { state: 'not_installed', text: 'Not installed', installed_version: null, latest_version: 1 }
const NAMES = { 'user-alex': 'Alex P', 'user-sam': 'Sam K', 'user-riley': 'Riley T' }

function people() {
  return [
    { id: 'skill-a', slug: 'incident-handoff', created_by_user_id: 'user-alex', created_by_viewer: false, latest_version: 1, latest_published_at: ago(2), first_published_at: ago(60), install_count: 3, author_description: 'Summarize an incident', installation_status: notInstalled },
    { id: 'skill-b', slug: 'release_notes', created_by_user_id: 'user-alex', created_by_viewer: false, latest_version: 1, latest_published_at: ago(10), install_count: 1, author_description: 'Draft release notes', installation_status: notInstalled },
    { id: 'skill-c', slug: 'weekly-report', created_by_user_id: 'user-sam', created_by_viewer: false, latest_version: 1, latest_published_at: ago(40), install_count: 0, author_description: 'Write the weekly report', installation_status: notInstalled },
    { id: 'skill-d', slug: 'my-own-notes', created_by_user_id: 'user-me', created_by_viewer: true, latest_version: 1, install_count: 2, author_description: 'Notes I keep', installation_status: notInstalled },
    { id: 'skill-e', slug: 'mystery-helper', created_by_user_id: 'user-unknown', created_by_viewer: false, latest_version: 1, author_description: 'Nobody resolved', installation_status: notInstalled }
  ]
}

const asked = path => new URLSearchParams(path.slice(path.indexOf('?') + 1)).getAll('ref')
const creatorOf = ref => ref.split('@').slice(2).join('@')

function namesFor(path, names = NAMES, scope = 'scope-1') {
  return { scope, people: asked(path).map(creatorOf).filter(creator => names[creator]).map(creator => ({ created_by_user_id: creator, display_name: names[creator] })) }
}

function handler(skills, { seen = [], names = path => namesFor(path), scope = 'scope-1' } = {}) {
  return (path, options, owner) => {
    seen.push(path)
    if (path.startsWith('/catalog/people?')) return names(path)
    if (path.startsWith('/catalog?')) {
      const q = new URLSearchParams(path.slice('/catalog?'.length)).get('q') || ''
      return { people_scope: scope, skills: skills.filter(item => !q || item.author_description.toLowerCase().includes(q.toLowerCase())) }
    }
    const detail = skills.find(item => path === `/catalog/${item.id}`)
    if (detail) return { skill: detail, installation_status: detail.installation_status, people_scope: scope, people_version: 1 }
    const versions = skills.find(item => path === `/catalog/${item.id}/versions`)
    if (versions) return { versions: [{ version: 1, state: 'published', published_at: versions.latest_published_at }] }
    return harness().baseHandler(path, options, owner)
  }
}

const rowOf = (mounted, id) => mounted.container.querySelector(`[data-testid="catalog-skill-${id}"]`)
const peopleOf = (mounted, id) => mounted.container.querySelector(`[data-testid="catalog-people-${id}"]`)
const authorSelect = mounted => mounted.container.querySelector('select[aria-label="Filter by author"]')
const peopleReads = seen => seen.filter(path => path.startsWith('/catalog/people?'))
const view = (mounted, id) => harness().click([...rowOf(mounted, id).querySelectorAll('button')].find(item => item.textContent === 'View'))

async function choose(select, value) {
  const { act, settle } = harness()
  assert.ok(select, 'expected the author filter')
  await act(async () => {
    select.value = value
    select.dispatchEvent(new window.Event('change', { bubbles: true }))
  })
  await settle()
}

test('people: catalog rows show readable names, the author, recency and install counts', async () => {
  const { loadPlugin, renderPage } = harness()
  const seen = []
  const loaded = await loadPlugin(handler(people(), { seen }))
  const mounted = await renderPage(loaded)
  const alex = rowOf(mounted, 'skill-a')
  assert.match(alex.textContent, /Incident Handoff/)
  assert.doesNotMatch(alex.textContent, /incident-handoff/)
  assert.match(peopleOf(mounted, 'skill-a').textContent, /^Alex P · Updated 2 days ago · 3 installs$/)
  assert.match(rowOf(mounted, 'skill-b').textContent, /Release Notes/)
  assert.match(rowOf(mounted, 'skill-b').textContent, /Alex P · Updated 1 week ago · 1 install(?!s)/)
  assert.match(rowOf(mounted, 'skill-c').textContent, /Sam K · Updated [A-Z][a-z]{2} \d{1,2}, \d{4} · 0 installs/)
  assert.match(rowOf(mounted, 'skill-d').textContent, /You · 2 installs/)
  assert.equal(peopleOf(mounted, 'skill-e'), null, 'an unresolved author shows nothing rather than an ID')
  assert.doesNotMatch(mounted.container.textContent, /user-alex|user-unknown|user-me/)
  assert.doesNotMatch(mounted.container.textContent, /\bused\b|\buses\b/i, 'installs are never described as usage')
  assert.ok(seen.indexOf('/catalog?q=') < seen.findIndex(path => path.startsWith('/catalog/people?')), 'names are asked for after the list')
  assert.deepEqual(asked(peopleReads(seen)[0]), ['skill-a@1@user-alex', 'skill-c@1@user-sam', 'skill-e@1@user-unknown'],
    'one exact version per creator, never the viewer')
  await mounted.cleanup()
  loaded.dispose()
})

test('people: a slow Portal never holds the list and names fill in when they arrive', async () => {
  const { loadPlugin, renderPage, settle } = harness()
  let release
  const answer = new Promise(resolve => { release = resolve })
  const loaded = await loadPlugin(handler(people(), { names: path => answer.then(() => namesFor(path)) }))
  const mounted = await renderPage(loaded)
  assert.ok(rowOf(mounted, 'skill-a'), 'the list paints while names are still pending')
  assert.match(peopleOf(mounted, 'skill-a').textContent, /^Updated 2 days ago · 3 installs$/)
  assert.match(rowOf(mounted, 'skill-d').textContent, /You · 2 installs/, 'the viewer needs no lookup')
  release()
  await settle()
  assert.match(peopleOf(mounted, 'skill-a').textContent, /^Alex P · Updated 2 days ago/)
  await mounted.cleanup()
  loaded.dispose()
})

test('people: a Portal that is down leaves rows unnamed without a catalog failure', async () => {
  const { loadPlugin, renderPage } = harness()
  const loaded = await loadPlugin(handler(people(), { names: () => { throw Object.assign(new Error('503 unavailable'), { status: 503 }) } }))
  const mounted = await renderPage(loaded)
  assert.ok(rowOf(mounted, 'skill-a') && rowOf(mounted, 'skill-c'))
  assert.match(peopleOf(mounted, 'skill-a').textContent, /^Updated 2 days ago · 3 installs$/)
  assert.doesNotMatch(mounted.container.textContent, /Team library unavailable|Alex P|Sam K/)
  assert.equal(loaded.calls.notify.length, 0, 'an optional names read never raises an error')
  await mounted.cleanup()
  loaded.dispose()
})

test('people: names from another account scope or for people not asked about are ignored', async () => {
  const { loadPlugin, renderPage } = harness()
  const stale = await loadPlugin(handler(people(), { names: path => namesFor(path, NAMES, 'scope-other') }))
  const first = await renderPage(stale)
  assert.ok(rowOf(first, 'skill-a'))
  assert.doesNotMatch(first.container.textContent, /Alex P|Sam K/, 'a names answer for another scope is never applied')
  await first.cleanup()
  stale.dispose()
  const skills = [
    ...people().filter(item => item.id !== 'skill-c').map(item => item.id === 'skill-e' ? { ...item, created_by_display_name: 'Listed Name' } : item),
    { id: 'skill-f', slug: 'late-addition', created_by_user_id: 'user-riley', created_by_viewer: false, latest_version: null, author_description: 'Not asked about', installation_status: notInstalled }
  ]
  const unbound = await loadPlugin(handler(skills, { names: path => ({ scope: 'scope-1', people: [...namesFor(path).people, { created_by_user_id: 'user-riley', display_name: 'Riley T' }, { created_by_user_id: 'user-me', display_name: 'Not You' }] }) }))
  const second = await renderPage(unbound)
  assert.match(peopleOf(second, 'skill-a').textContent, /Alex P/)
  assert.ok(rowOf(second, 'skill-f'))
  assert.doesNotMatch(second.container.textContent, /Riley T|Not You/, 'only the creators this read asked about are named')
  assert.doesNotMatch(second.container.textContent, /Listed Name/, 'a name in the list itself is never shown')
  assert.match(rowOf(second, 'skill-d').textContent, /You · 2 installs/)
  await second.cleanup()
  unbound.dispose()
})

test('people: namesakes stay separate people in the author filter', async () => {
  const { loadPlugin, renderPage } = harness()
  const skills = [
    { ...people()[0], id: 'skill-x', slug: 'first-alex' },
    { ...people()[2], id: 'skill-y', slug: 'second-alex', created_by_user_id: 'user-alex-2' }
  ]
  const loaded = await loadPlugin(handler(skills, { names: path => namesFor(path, { 'user-alex': 'Alex P', 'user-alex-2': 'Alex P' }) }))
  const mounted = await renderPage(loaded)
  const options = [...authorSelect(mounted).querySelectorAll('option')]
  assert.deepEqual(options.map(item => item.textContent), ['Everyone', 'Alex P (1)', 'Alex P (1)'])
  assert.equal(new Set(options.map(item => item.value)).size, 3)
  await choose(authorSelect(mounted), options[2].value)
  assert.equal(rowOf(mounted, 'skill-x'), null)
  assert.ok(rowOf(mounted, 'skill-y'), 'picking one Alex P shows only that person')
  await mounted.cleanup()
  loaded.dispose()
})

test('people: the author filter shows one person and keeps search without a full walk', async () => {
  const { loadPlugin, renderPage, enter } = harness()
  const seen = []
  const loaded = await loadPlugin(handler(people(), { seen }))
  const mounted = await renderPage(loaded)
  const select = authorSelect(mounted)
  const options = [...select.querySelectorAll('option')].map(item => item.textContent)
  assert.deepEqual(options, ['Everyone', 'You (1)', 'Alex P (2)', 'Sam K (1)'])
  await choose(select, [...select.querySelectorAll('option')].find(item => item.textContent.startsWith('Alex')).value)
  assert.ok(rowOf(mounted, 'skill-a') && rowOf(mounted, 'skill-b'))
  assert.equal(rowOf(mounted, 'skill-c'), null)
  assert.equal(rowOf(mounted, 'skill-d'), null)
  await enter(mounted.container.querySelector('input[aria-label="Search shared skills"]'), 'release')
  const listReads = seen.filter(path => path.startsWith('/catalog?'))
  assert.deepEqual(listReads, ['/catalog?q=', '/catalog?q=release'], 'one catalog read per search')
  assert.equal(rowOf(mounted, 'skill-a'), null)
  assert.ok(rowOf(mounted, 'skill-b'))
  assert.match(peopleOf(mounted, 'skill-b').textContent, /Alex P/)
  await enter(mounted.container.querySelector('input[aria-label="Search shared skills"]'), 'weekly')
  assert.equal(rowOf(mounted, 'skill-c'), null, 'the chosen person stays chosen')
  assert.match(mounted.container.textContent, /No skills from this person match this search\./)
  await choose(authorSelect(mounted), '')
  assert.ok(rowOf(mounted, 'skill-c'))
  await mounted.cleanup()
  loaded.dispose()
})

async function authorPage(t, respond) {
  const { loadPlugin, renderPage } = harness()
  const loaded = await loadPlugin(respond)
  const mounted = await renderPage(loaded)
  t.after(async () => {
    await mounted.cleanup()
    loaded.dispose()
  })
  return mounted
}

const searchBox = mounted => mounted.container.querySelector('input[aria-label="Search shared skills"]')

test('people: a retained dropdown forgets its selection across account changes', async t => {
  const { enter } = harness()
  const first = handler(people())
  const second = handler([people()[2]], { scope: 'scope-2', names: path => namesFor(path, { 'user-sam': 'Zed' }, 'scope-2') })
  let respond = first
  const mounted = await authorPage(t, (...args) => respond(...args))
  await choose(authorSelect(mounted), 'person:user-alex')
  assert.equal(authorSelect(mounted).selectedOptions[0].textContent, 'Alex P (2)')
  respond = second
  await enter(searchBox(mounted), 'weekly')
  assert.doesNotMatch(mounted.container.textContent, /Alex P|No skills from this person/)
  assert.match(rowOf(mounted, 'skill-c').textContent, /Zed/)
  respond = first
  await enter(searchBox(mounted), '')
  assert.equal(authorSelect(mounted).value, '', 'returning must not resurrect the old selection')
})

test('people: a selected author counts matching IDs even when the new names read is empty', async t => {
  const { enter, click, button } = harness()
  let names = NAMES
  const mounted = await authorPage(t, handler(people(), { names: path => namesFor(path, names) }))
  await click(button(mounted, 'Alex P'))
  names = {}
  await enter(searchBox(mounted), 'release')
  assert.ok(rowOf(mounted, 'skill-b'))
  assert.equal(authorSelect(mounted).selectedOptions[0].textContent, 'Alex P (1)')
  await enter(searchBox(mounted), 'weekly')
  assert.equal(authorSelect(mounted).selectedOptions[0].textContent, 'Alex P (0)')
  assert.match(mounted.container.textContent, /No skills from this person/)
})

test('people: load more authors reaches creator 49 one bounded read per click', async t => {
  const { click, button, enter } = harness()
  const seen = []
  const skills = Array.from({ length: 49 }, (_, index) => ({
    ...people()[0], id: `skill-${index + 1}`, created_by_user_id: `creator-${index + 1}`
  }))
  const names = Object.fromEntries(skills.map((item, index) => [item.created_by_user_id, `Author ${index + 1}`]))
  const rows = [...skills, { ...skills[0], id: 'another' }, people()[3]]
  const mounted = await authorPage(t, handler(rows, { seen, names: path => namesFor(path, names) }))
  assert.equal(peopleReads(seen).length, 1, 'no eager fan-out')
  for (let page = 2; page <= 4; page++) {
    await click(button(mounted, 'Load more authors'))
    assert.equal(peopleReads(seen).length, page)
  }
  assert.deepEqual(peopleReads(seen).map(path => asked(path).length), [16, 16, 16, 1])
  assert.ok(peopleReads(seen).every(path => new URLSearchParams(path.split('?')[1]).get('scope') === 'scope-1'))
  assert.deepEqual(peopleReads(seen).flatMap(asked), skills.map(item => `${item.id}@1@${item.created_by_user_id}`))
  assert.ok(!button(mounted, 'Load more authors'))
  assert.match(authorSelect(mounted).textContent, /Author 1 \(2\)/)
  assert.match(authorSelect(mounted).textContent, /Author 49 \(1\)/)
  await choose(authorSelect(mounted), 'person:creator-49')
  assert.match(rowOf(mounted, 'skill-49').textContent, /Author 49/)
  assert.ok(!rowOf(mounted, 'skill-1'))
  await choose(authorSelect(mounted), '')
  await enter(searchBox(mounted), 'incident')
  assert.deepEqual(asked(peopleReads(seen).at(-1)), asked(peopleReads(seen)[0]), 'a new search starts at the first page')
  assert.doesNotMatch(authorSelect(mounted).textContent, /Author 49/)
})

test('people: a popup can filter by its only resolved creator after empty pages', async t => {
  const { click, button, loadPlugin, renderComposerContribution, submitComposer } = harness()
  const rows = Array.from({ length: 49 }, (_, index) => ({
    ...people()[0], id: `row-${index}`, created_by_user_id: `creator-${index}`
  }))
  const loaded = await loadPlugin(handler(rows, { names: path => namesFor(path, { 'creator-48': 'Last Author' }) }))
  const mounted = await renderComposerContribution(loaded)
  t.after(async () => {
    await mounted.cleanup()
    loaded.dispose()
  })
  await submitComposer(loaded, { text: '/wisdom' })
  for (let page = 2; page <= 4; page++) await click(button(mounted, 'Load more authors'))
  await choose(authorSelect(mounted), 'person:creator-48')
  assert.match(rowOf(mounted, 'row-48').textContent, /Last Author/)
  assert.ok(!rowOf(mounted, 'row-0'))
})

test('people: a stale next page removes previous names and the chosen filter', async t => {
  const { click, button } = harness()
  const rows = Array.from({ length: 17 }, (_, index) => ({
    ...people()[0], id: `row-${index}`, created_by_user_id: `creator-${index}`
  }))
  const mounted = await authorPage(t, handler(rows, { names: path => {
    if (asked(path).includes('row-16@1@creator-16')) throw Object.assign(new Error(`401 GET ${path}`), { status: 401 })
    return namesFor(path, { 'creator-0': 'First Author' })
  } }))
  await click(button(mounted, 'First Author'))
  assert.ok(!rowOf(mounted, 'row-16'))
  await click(button(mounted, 'Load more authors'))
  assert.doesNotMatch(mounted.container.textContent, /First Author|Load more authors|creator-16|scope-1/)
  assert.ok(!rowOf(mounted, 'row-16'), 'a 401 must not uncover other rows from the previous account')
  assert.ok(!rowOf(mounted, 'row-0'))
  assert.match(mounted.container.textContent, /Team library unavailable/)
})

test('people: a teammate named You is not the viewer in details, titles or the filter', async t => {
  const { click, button } = harness()
  const mounted = await authorPage(t, handler(people(), { names: path => namesFor(path, { 'user-alex': 'You' }) }))
  await view(mounted, 'skill-a')
  assert.match(mounted.container.textContent, /Shared by You \(teammate\)/)
  await click(button(mounted, 'Back'))
  assert.equal(peopleOf(mounted, 'skill-a').querySelector('button').title, 'Show skills from You (teammate)')
  assert.deepEqual([...authorSelect(mounted).options].map(option => option.textContent), ['Everyone', 'You (1)', 'You (teammate) (2)'])
  assert.equal(peopleOf(mounted, 'skill-d').querySelector('button').title, 'Show skills from you')
  await view(mounted, 'skill-d')
  assert.match(mounted.container.textContent, /Shared by you/)
})

test('people: choosing an author name in a row shows everything they share', async () => {
  const { loadPlugin, renderPage, click } = harness()
  const loaded = await loadPlugin(handler(people()))
  const mounted = await renderPage(loaded)
  const bySam = [...rowOf(mounted, 'skill-c').querySelectorAll('button')].find(item => item.textContent === 'Sam K')
  await click(bySam)
  assert.ok(rowOf(mounted, 'skill-c'))
  assert.equal(rowOf(mounted, 'skill-a'), null)
  assert.match(authorSelect(mounted).selectedOptions[0].textContent, /Sam K/)
  assert.equal(loaded.calls.rest.some(([path]) => path.includes('/install/')), false, 'browsing installs nothing')
  await mounted.cleanup()
  loaded.dispose()
})

test('people: the /wisdom popup shows authors and pages within the chosen person', async () => {
  const { loadPlugin, renderComposerContribution, submitComposer, click, button } = harness()
  const many = Array.from({ length: 7 }, (_, index) => ({
    id: `skill-${index + 1}`, slug: `helper-${index + 1}`, latest_version: 1, author_description: `helper ${index + 1}`,
    created_by_user_id: index < 6 ? 'user-alex' : 'user-sam',
    created_by_viewer: false, latest_published_at: ago(index + 2), install_count: index, installation_status: notInstalled
  }))
  const loaded = await loadPlugin(handler(many))
  const mounted = await renderComposerContribution(loaded)
  assert.equal(await submitComposer(loaded, { text: '/wisdom' }), null)
  assert.match(rowOf(mounted, 'skill-1').textContent, /Helper 1/)
  assert.match(rowOf(mounted, 'skill-1').textContent, /Alex P · Updated 2 days ago · 0 installs/)
  assert.match(mounted.container.textContent, /1 \/ 2/)
  await click(button(mounted, 'Next'))
  assert.ok(rowOf(mounted, 'skill-6'))
  await choose(authorSelect(mounted), [...authorSelect(mounted).querySelectorAll('option')].find(item => item.textContent.startsWith('Sam')).value)
  assert.ok(rowOf(mounted, 'skill-7'), 'changing person returns to the first page')
  assert.doesNotMatch(mounted.container.textContent, /1 \/ 2|2 \/ 2/)
  await mounted.cleanup()
  loaded.dispose()
})

test('people: details have a readable heading, the author, freshness and what installs mean', async () => {
  const { loadPlugin, renderPage } = harness()
  const seen = []
  const loaded = await loadPlugin(handler(people(), { seen }))
  const mounted = await renderPage(loaded)
  await view(mounted, 'skill-a')
  assert.match(mounted.container.textContent, /Details — Incident Handoff/)
  assert.doesNotMatch(mounted.container.textContent, /Details — incident-handoff/)
  const facts = mounted.container.querySelector('[data-testid="catalog-detail-people"]')
  assert.ok(facts, 'details carry the people facts')
  assert.match(facts.textContent, /Shared by Alex P/)
  assert.match(facts.textContent, /Updated 2 days ago/)
  assert.match(facts.textContent, /First shared /)
  assert.match(facts.textContent, /3 active installs\. This counts installed copies, not how often the skill is used\./)
  assert.equal(peopleReads(seen).length, 1, 'an author already asked about by the list is not asked again')
  await mounted.cleanup()
  loaded.dispose()
})

test('people: details ask for an author the list could not, by the exact published version', async () => {
  const { loadPlugin, renderPage } = harness()
  const seen = []
  const skills = [{ id: 'skill-f', slug: 'late-addition', created_by_user_id: 'user-riley', created_by_viewer: false, latest_version: null, author_description: 'No version in the row', installation_status: notInstalled }]
  const loaded = await loadPlugin(handler(skills, { seen }))
  const mounted = await renderPage(loaded)
  assert.equal(peopleReads(seen).length, 0, 'a row without an exact version is not asked about')
  await view(mounted, 'skill-f')
  assert.match(mounted.container.textContent, /Details — Late Addition/)
  assert.deepEqual(peopleReads(seen).map(asked), [['skill-f@1@user-riley']])
  assert.match(mounted.container.querySelector('[data-testid="catalog-detail-people"]').textContent, /Shared by Riley T/)
  await mounted.cleanup()
  loaded.dispose()
})
