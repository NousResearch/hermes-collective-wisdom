import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test, { after, afterEach } from 'node:test'
import vm from 'node:vm'
import { fileURLToPath } from 'node:url'
import { JSDOM } from 'jsdom'

const PLUGIN_URL = new URL('../../desktop/plugin.js', import.meta.url)
const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://localhost' })
globalThis.window = dom.window
globalThis.document = dom.window.document
Object.defineProperty(globalThis, 'navigator', { configurable: true, value: dom.window.navigator })
globalThis.IS_REACT_ACT_ENVIRONMENT = true

const ReactModule = await import('react')
const React = ReactModule.default
const { act } = ReactModule
const { createRoot } = await import('react-dom/client')
const ReactQuery = await import('@tanstack/react-query')
const { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } = ReactQuery
const { Fragment, jsx, jsxs } = await import('react/jsx-runtime')

after(() => dom.window.close())
afterEach(() => { document.body.replaceChildren() })

function syntheticModule(context, values) {
  return new vm.SyntheticModule(Object.keys(values), function initialize() {
    for (const [name, value] of Object.entries(values)) this.setExport(name, value)
  }, { context })
}

function atom(initial) {
  let value = initial
  const listeners = new Set()
  return {
    get: () => value,
    set(next) { value = next; listeners.forEach(listener => listener()) },
    subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener) },
    listen(listener) { listeners.add(listener); return () => listeners.delete(listener) }
  }
}

function Primitive({ as = 'div', children, loading: _loading, size: _size, variant: _variant, ...props }) {
  return React.createElement(as, props, children)
}

// The real SDK Button stamps its variant as data-variant; the harness does the same.
function Button({ variant = 'default', ...props }) {
  return React.createElement(Primitive, { ...props, as: 'button', 'data-variant': variant })
}

function Input(props) {
  return React.createElement(Primitive, { ...props, as: 'input' })
}

function Textarea(props) {
  return React.createElement(Primitive, { ...props, as: 'textarea' })
}

function Dialog({ children, onOpenChange, open }) {
  if (!open) return null
  return React.createElement('div', {
    onKeyDown: event => { if (event.key === 'Escape') onOpenChange?.(false) },
    role: 'dialog'
  }, children)
}

function DialogPart({ children, bodyClassName: _body, ...props }) {
  return React.createElement('div', props, children)
}

// Faithful to the Radix callback contract used by the real SDK component.
function Checkbox({ checked, onCheckedChange, ...props }) {
  assert.equal('onChange' in props, false, 'SDK Checkbox must not receive a native onChange handler')
  return React.createElement('button', {
    ...props,
    'aria-checked': checked ? 'true' : 'false',
    onClick: () => onCheckedChange?.(!checked),
    role: 'checkbox',
    type: 'button'
  })
}

// Menus and popovers render open, so their items are always reachable.
const Slot = ({ children }) => React.createElement(React.Fragment, {}, children)
const element = as => ({ children, ...props }) => React.createElement(Primitive, { ...props, as }, children)
const icon = name => props => React.createElement('span', { ...props, 'data-icon': name })
const teamSdk = {
  AgentOrb: ({ profile }) => React.createElement('span', { 'data-agent': profile }),
  CopyButton: ({ label }) => React.createElement('button', { type: 'button' }, label),
  DisclosureCaret: () => null,
  DropdownMenu: Slot,
  DropdownMenuContent: props => React.createElement(Primitive, { ...props, role: 'menu', align: undefined, side: undefined }),
  DropdownMenuItem: ({ children, onSelect, variant: _variant, ...props }) =>
    React.createElement('button', { ...props, onClick: () => onSelect?.(), role: props.role ?? 'menuitem', type: 'button' }, children),
  DropdownMenuSeparator: () => React.createElement('hr'),
  DropdownMenuTrigger: Slot,
  icons: { Check: icon('check'), ChevronDown: icon('chevron-down'), ChevronLeft: icon('chevron-left'), ChevronRight: icon('chevron-right'), Plus: icon('plus') },
  Kbd: element('kbd'),
  PixelIcon: () => null,
  Popover: Slot,
  PopoverContent: props => React.createElement(Primitive, { ...props, align: undefined }),
  PopoverTrigger: Slot,
  RowButton: element('button'),
  SearchField: ({ containerClassName: _container, escapeClears: _escape, hints: _hints, inputRef, onChange, onClear: _onClear, trailingAction: _trailing, ...props }) =>
    React.createElement('input', { ...props, onChange: event => onChange(event.target.value), ref: inputRef, type: 'search' }),
  SegmentedControl: ({ onChange, options, value }) => React.createElement('div', { role: 'radiogroup' },
    options.map(option => React.createElement('button', {
      'aria-checked': option.id === value, key: option.id, onClick: () => onChange(option.id), role: 'radio', type: 'button'
    }, option.label))),
  Skeleton: element('div')
}

async function loadPlugin(restHandler, initial = {}) {
  const calls = { navigate: [], notify: [], registrations: [], rest: [] }
  const events = []
  const profile = atom(initial.profile || 'A')
  const connectionId = atom(initial.connectionId || 'remote-a')
  const gateway = atom(initial.gateway || 'open')
  const focusedSessionId = atom(initial.focusedSessionId ?? 'runtime-1')
  const focusedStoredSessionId = atom(initial.focusedStoredSessionId ?? 'stored-1')
  const focusedSessionOwner = atom(initial.focusedSessionOwner === undefined
    ? { connectionId: connectionId.get(), profile: profile.get() }
    : initial.focusedSessionOwner)
  if (initial.focusedSessionOwner === undefined) {
    const update = () => focusedSessionOwner.set({ connectionId: connectionId.get(), profile: profile.get() })
    profile.listen(update)
    connectionId.listen(update)
  }
  const host = {
    ...(initial.profiles && { profiles: { list: async scope => {
      calls.roster = scope
      return { profiles: await initial.profiles }
    } } }),
    state: { connectionId, focusedSessionId, focusedSessionOwner, focusedStoredSessionId, gateway, profile },
    onEvent(type, callback) { events.push([type, callback]); return () => events.splice(events.findIndex(row => row[1] === callback), 1) },
    navigate(path) { calls.navigate.push(path) },
    notify(payload) { calls.notify.push(payload) },
    notifyError(error, fallback) { calls.notify.push({ kind: 'error', message: fallback, detail: String(error?.message || error) }) }
  }
  const sdk = {
    Badge: props => React.createElement(Primitive, { ...props, as: 'span' }),
    Button,
    Checkbox,
    Codicon: props => React.createElement(Primitive, { ...props, as: 'span' }),
    COMPOSER_AREAS: { middleware: 'composer.middleware', top: 'composer.top' },
    Dialog,
    DialogContent: DialogPart,
    DialogDescription: DialogPart,
    DialogFooter: DialogPart,
    DialogHeader: DialogPart,
    DialogTitle: ({ children, ...props }) => React.createElement('h2', props, children),
    EmptyState: ({ title, description }) => React.createElement('section', {}, React.createElement('h2', {}, title), React.createElement('p', {}, description)),
    Input,
    PALETTE_AREA: 'palette',
    ROUTES_AREA: 'routes',
    ScrollArea: props => React.createElement(Primitive, props),
    Separator: props => React.createElement(Primitive, { ...props, as: 'hr' }),
    SIDEBAR_NAV_AREA: 'sidebar.nav',
    Textarea,
    host,
    useMutation,
    useQuery,
    useQueryClient,
    useValue(source) { return React.useSyncExternalStore(source.subscribe, source.get, source.get) },
    ...teamSdk,
    ...(initial.sdk || {})
  }
  const context = vm.createContext({ console, setTimeout, clearTimeout, URLSearchParams, window })
  const source = await readFile(PLUGIN_URL, 'utf8')
  const module = new vm.SourceTextModule(source, { context, identifier: fileURLToPath(PLUGIN_URL) })
  await module.link(specifier => {
    if (specifier === '@hermes/plugin-sdk') return syntheticModule(context, sdk)
    if (specifier === 'react') return syntheticModule(context, React)
    if (specifier === 'react/jsx-runtime') return syntheticModule(context, { Fragment, jsx, jsxs })
    throw new Error(`unsupported plugin import: ${specifier}`)
  })
  await module.evaluate()

  const disposers = []
  const ctx = {
    onDispose(callback) { disposers.push(callback) },
    registerMany(contributions) { calls.registrations.push(...contributions); return () => undefined },
    async rest(path, options = {}) {
      const owner = { connectionId: connectionId.get(), gateway: gateway.get(), profile: profile.get() }
      calls.rest.push([path, options, owner])
      return restHandler(path, options, owner)
    }
  }
  const plugin = module.namespace.default
  plugin.register(ctx)
  return {
    calls,
    connectionId,
    dispose() { for (const callback of disposers.splice(0)) callback() },
    emit: async event => { for (const [type, callback] of [...events]) if (type === '*' || type === event.type) await callback(event) },
    focusedSessionId,
    focusedSessionOwner,
    focusedStoredSessionId,
    gateway,
    plugin,
    profile
  }
}

test('unbound session_end cannot consume or toast a human notice', async () => {
  const loaded = await loadPlugin(async path => { throw new Error(`unexpected ${path}`) })
  await loaded.emit({ type: 'session_end' })
  assert.equal(loaded.calls.rest.length, 0)
  assert.equal(loaded.calls.notify.length, 0)
})

test('stock SDK registers composer discovery without transcript extensions', async () => {
  const loaded = await loadPlugin(baseHandler)
  assert.ok(loaded.calls.registrations.find(item => item.area === 'composer.middleware'))
  assert.ok(loaded.calls.registrations.find(item => item.area === 'composer.top'))
  assert.equal(loaded.calls.registrations.some(item => item.area === 'chat.transcript-message'), false)
  loaded.dispose()
})

function Discovery({ route, profile, onResult, limit }) {
  const [items, publish] = React.useState([])
  return React.createElement(React.Fragment, null,
    React.createElement(route.data.discover, { publish, profile, limit }),
    ...items.map(item => React.createElement('article', { key: item.id, 'data-author': item.author },
      React.createElement('button', { 'aria-label': 'Open ' + item.name, onClick: item.open }, React.createElement('h3', null, item.name)),
      item.action && React.createElement('button', { onClick: () => item.action.run(onResult) }, item.action.label),
      !item.action && item.installed && React.createElement('button', { onClick: item.open }, 'Installed'))))
}

async function renderPage(loaded, { strict = false, area = 'routes', previews = false, profile, onResult, limit } = {}) {
  const container = document.createElement('div')
  document.body.append(container)
  const route = loaded.calls.registrations.find(item => item.area === area)
  assert.ok(route, `expected a page in ${area}`)
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: 0, retry: false }, mutations: { gcTime: 0, retry: false } } })
  const root = createRoot(container)
  const render = async cap => act(async () => {
    const page = React.createElement(QueryClientProvider, { client }, previews ? React.createElement(Discovery, { route, profile, onResult, limit: cap }) : route.render())
    root.render(strict ? React.createElement(React.StrictMode, null, page) : page)
  })
  await render(limit)
  await settle()
  return {
    container,
    async expand() { await render(undefined); await settle() },
    async cleanup() {
      await act(async () => root.unmount())
      client.clear()
      container.remove()
    }
  }
}

async function renderComposerContribution(loaded) {
  const container = document.createElement('div')
  document.body.append(container)
  const contribution = loaded.calls.registrations.find(item => item.area === 'composer.top')
  assert.ok(contribution, 'composer dialog host should be registered')
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: 0, retry: false }, mutations: { gcTime: 0, retry: false } } })
  const root = createRoot(container)
  await act(async () => { root.render(React.createElement(QueryClientProvider, { client }, contribution.render())) })
  await settle()
  return {
    container,
    async cleanup() {
      await act(async () => root.unmount())
      client.clear()
      container.remove()
    }
  }
}

const composerMiddleware = loaded => {
  const contribution = loaded.calls.registrations.find(item => item.area === 'composer.middleware')
  assert.ok(contribution?.data?.handler, 'composer middleware should be registered')
  return contribution.data.handler
}

async function submitComposer(loaded, draft) {
  let result
  await act(async () => { result = await composerMiddleware(loaded)(draft) })
  await settle()
  return result
}

async function settle(ms = 25) {
  await act(async () => { await new Promise(resolve => setTimeout(resolve, ms)) })
}

async function click(element) {
  assert.ok(element, 'expected clickable element')
  await act(async () => element.dispatchEvent(new window.MouseEvent('click', { bubbles: true })))
  await settle()
}

async function enter(input, value) {
  assert.ok(input, 'expected input')
  const prototype = input instanceof window.HTMLTextAreaElement
    ? window.HTMLTextAreaElement.prototype
    : window.HTMLInputElement.prototype
  const setter = Object.getOwnPropertyDescriptor(prototype, 'value').set
  await act(async () => {
    setter.call(input, value)
    input.dispatchEvent(new window.Event('input', { bubbles: true }))
    input.dispatchEvent(new window.Event('change', { bubbles: true }))
  })
  await settle()
}

const hash = character => `sha256:${character.repeat(64)}`
const bootstrap = {
  status: { configured: true, state: 'active', pending_operations: [] },
  surfaces: { notification_settings: false, share_suggestions: false },
  installations: []
}
// A release that ships notification settings and sharing suggestions.
const fullBootstrap = {
  ...bootstrap,
  surfaces: { notification_settings: true, share_suggestions: true },
  settings: { notifications: { delivery_mode: 'agent' } },
  activity: { mode: 'agent', assessments: [], interactions: [], installed_setup: [] }
}

function installReview(overrides = {}) {
  return {
    operation: 'install', receipt: 'install-receipt', skill_id: 'skill-1', slug: 'one', version: 2,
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

function updateReview(overrides = {}) {
  return {
    ...installReview(), operation: 'update', receipt: 'update-receipt', from_version: 1,
    previous_content_hash: hash('0'), previous_installation: { skill_id: 'skill-1', slug: 'one', version: 1, content_hash: hash('0'), target_path: '/tmp/managed/one' },
    modified: true, sensitive_expansion: ['new network destinations: api.example.test'],
    preservation: { action: 'preserve_unmanaged_copy', destination: '/tmp/one-local-before-v2' },
    authorization: { kind: 'manual_receipt', mode: 'MANUAL' },
    policy: { requested_update_mode: 'MANUAL', requires_explicit_confirmation: true, scan_requires_confirmation: false, compatibility_requires_confirmation: false, manual_only: true, accepted_sensitive: true, accepted_partial: false, accepted_modified_preservation: true },
    permitted_actions: ['confirm_update', 'recheck'], allowed: true,
    ...overrides
  }
}

// One `/team` row: a Gateway listing row plus the local installation status. Its card is named
// from the slug (`one` → "One").
function teamRow(overrides = {}) {
  return {
    id: 'skill-1', slug: 'one', state: 'active', author_description: 'Useful skill', latest_version: 2,
    install_count: 1, members_30d: null, created_by_user_id: 'user-2', author: 'Ada', mine: false, manage: [],
    installation_status: { state: 'not_installed', text: 'Not installed', installed_version: null, latest_version: 2 },
    ...overrides
  }
}
const teamListing = (...skills) => ({ organization: null, admin: false, skills })
const previewListing = (profile, ...skills) => ({ profile, view_id: 'preview-' + profile, skills })
const installedStatus = (installed, latest) => ({ state: 'installed', text: `Installed v${installed}`, installed_version: installed, latest_version: latest })

function baseHandler(path, options, owner) {
  if (path === '/discover') return previewListing(options.profile.profile, teamRow())
  if (path === '/discover/cards') return Object.fromEntries(Object.keys(options.body.versions)
    .map(id => [id, { author: 'Ada', installation_status: teamRow().installation_status }]))
  if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}`, profile: owner.profile }
  if (path === '/bootstrap') return bootstrap
  if (path === '/team') return teamListing(teamRow())
  if (path === '/team/skill-1') return { versions: [{ version: 2, published_at: '2026-11-02T10:00:00Z', summary: 'Second release', author: 'Ada', content_hash: hash('a') }] }
  if (path.startsWith('/catalog?')) return { skills: [{ id: 'skill-1', slug: 'one', author_description: 'Useful skill', latest_version: 2, installation_status: { state: 'not_installed', text: 'Not installed', installed_version: null, latest_version: 2 } }] }
  if (path === '/catalog/skill-1') return { id: 'skill-1', slug: 'one', author_description: 'Useful skill', latest_version_detail: { version: { version: 2 } }, installation_status: { state: 'not_installed', text: 'Not installed', installed_version: null, latest_version: 2 } }
  if (path === '/catalog/skill-1/versions') return { versions: [{ version: 2, state: 'published' }, { version: 1, state: 'withdrawn' }] }
  throw new Error(`unexpected REST ${options.method || 'GET'} ${path}`)
}

const button = (mounted, name) => {
  const labels = { 'Prepare draft': 'Share', 'Share this exact reviewed package': 'Share', 'Acknowledge and update': 'Update' }
  const matches = [...mounted.container.querySelectorAll('button')].filter(item => item.textContent === (labels[name] || name))
  if (name === 'Prepare draft') return matches.find(item => item.previousElementSibling?.getAttribute('aria-label') === 'Local skill name')
  return name === 'Share this exact reviewed package' || name === 'Acknowledge and update' || (name === 'Remove' && mounted.container.querySelector('aside[aria-label="Exact action review"]')) ? matches.at(-1) : matches[0]
}
// The install review's own Install button, in the skill's sheet after the cards.
const reviewInstallButton = mounted => [...mounted.container.querySelectorAll('button')].filter(item => item.textContent === 'Install').at(-1)
// A Team Skills card by its skill's name, and the sheet its "Open <name>" button opens.
const card = (mounted, name) => mounted.container.querySelector(`[aria-label="Open ${name}"]`)?.closest('article')
const openSheet = (mounted, name) => click(mounted.container.querySelector(`[aria-label="Open ${name}"]`))
const sheet = mounted => mounted.container.querySelector('[role="dialog"]')
const closeSheet = async mounted => {
  await act(async () => sheet(mounted).dispatchEvent(new window.KeyboardEvent('keydown', { bubbles: true, key: 'Escape' })))
  await settle()
}
const transient = () => new Error('Error invoking remote method: 503: {"detail":"Team Skills is temporarily unavailable."}')

test('catalog and in-chat discovery show names and status without identifier fallbacks', async () => {
  const skills = [
    { id: 'uuid-one', name: 'Friendly Helper', latest_version: 2, installation_status: { state: 'installed', installed_version: 1, latest_version: 2, text: 'Installed v1 · Update available v2' } },
    { id: 'uuid-two', latest_version: 1, installation_status: { state: 'not_installed', text: 'Not installed' } }
  ]
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(
      teamRow({ id: 'uuid-one', slug: 'friendly-helper', latest_version: 2, installation_status: installedStatus(1, 2) }),
      teamRow({ id: 'uuid-two', slug: undefined, latest_version: 1, installation_status: { state: 'not_installed', text: 'Not installed' } })
    )
    if (path === '/team/uuid-one') return { versions: [] }
    if (path.startsWith('/catalog?')) return { skills }
    if (path === '/catalog/uuid-one') return skills[0]
    if (path === '/catalog/uuid-one/versions') return { versions: [{ version: 2, state: 'published' }] }
    return baseHandler(path, options, owner)
  })
  const page = await renderPage(loaded)
  assert.match(card(page, 'Friendly Helper').textContent, /Friendly Helper.*Update v2/)
  assert.doesNotMatch(page.container.textContent, /uuid-one|uuid-two/)
  await openSheet(page, 'Friendly Helper')
  assert.match(sheet(page).textContent, /Friendly Helper.*Installed · v1/)
  assert.doesNotMatch(page.container.textContent, /uuid-one|uuid-two/)
  await page.cleanup()
  const chat = await renderComposerContribution(loaded)
  await submitComposer(loaded, { text: '/wisdom show uuid-one' })
  assert.match(chat.container.textContent, /Friendly Helper.*Installed v1/)
  assert.doesNotMatch(chat.container.textContent, /uuid-one|requirements|Installing does not authorize setup/)
  await chat.cleanup()
})

test('reviewed update and removal use name-first terse controls without technical identity', async () => {
  const installation = { skill_id: 'uuid-one', name: 'Friendly Helper', version: 1, content_hash: hash('0'), target_path: '/managed/helper' }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ id: 'uuid-one', slug: 'friendly-helper', latest_version: 1, installation_status: installedStatus(1, 1) }))
    if (path === '/team/uuid-one') return { versions: [{ version: 1, published_at: '2026-11-02T10:00:00Z', content_hash: hash('0') }] }
    if (path === '/uninstall/review') return { review_id: 'remove-secret', installation }
    if (path === '/uninstall/confirm') return { uninstalled: true, skill_id: 'uuid-one' }
    return baseHandler(path, options, owner)
  })
  const page = await renderPage(loaded)
  await click(button(page, 'Installed'))
  assert.match(sheet(page).textContent, /Friendly Helper/)
  await click(button(page, 'Uninstall'))
  assert.match(page.container.textContent, /Friendly Helper/)
  assert.doesNotMatch(page.container.textContent, /uuid-one|remove-secret|sha256:/)
  await click([...page.container.querySelectorAll('button')].filter(item => item.textContent === 'Remove').at(-1))
  assert.equal(loaded.calls.rest.find(([path]) => path === '/uninstall/confirm')?.[1].body.review_id, 'remove-secret')
  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ Friendly Helper removed')
  await page.cleanup()
})

test('Desktop does not celebrate an opaque identifier as a skill name', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ id: 'uuid-one', slug: undefined, installation_status: { state: 'not_installed', text: 'Not installed' } }))
    if (path === '/team/uuid-one') return { versions: [] }
    if (path === '/install/review') return installReview({ skill_id: 'uuid-one', slug: 'uuid-one' })
    if (path === '/install/confirm') return { installed: true, skill_id: 'uuid-one' }
    return baseHandler(path, options, owner)
  })
  const page = await renderPage(loaded)
  await click(button(page, 'Install'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/confirm').length, 1)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  assert.doesNotMatch(page.container.textContent, /uuid-one/)
  await page.cleanup()
})

test('partial setup result names the installed skill without announcing full success', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ slug: 'friendly-helper' }))
    if (path === '/install/review') return installReview({ slug: 'Friendly Helper' })
    if (path === '/install/confirm') return { installed: true, skill_id: 'skill-1', setup: { state: 'failed', step: 2, detail: 'Command exited early' } }
    return baseHandler(path, options, owner)
  })
  const page = await renderPage(loaded)
  await click(button(page, 'Install'))
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  assert.match(page.container.textContent, /Friendly Helper.*files installed|Friendly Helper.*Files installed/i)
  assert.match(page.container.textContent, /setup.*failed/i)
  assert.doesNotMatch(page.container.textContent, /skill-1/)
  await page.cleanup()
})

test('passed setup command with unknown readiness is not a Desktop install success', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ slug: 'friendly-helper' }))
    if (path === '/install/review') return installReview({ slug: 'Friendly Helper' })
    if (path === '/install/confirm') return { installed: true, skill_id: 'skill-1', setup_required: true, ready_to_use: null, setup: { state: 'passed', steps: 1 } }
    return baseHandler(path, options, owner)
  })
  const page = await renderPage(loaded)
  await click(button(page, 'Install'))
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  assert.match(page.container.textContent, /Friendly Helper.*files installed; setup incomplete/i)
  await page.cleanup()
})

test('saved private draft resumes by name in a fresh Desktop view without preparing again', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path.startsWith('/candidates?')) return { candidates: [] }
    if (path.startsWith('/drafts?')) return { drafts: [{ skill_name: 'Friendly Helper', draft_id: 'local:opaque-42', updated_at: 'now' }] }
    if (path.startsWith('/drafts/local%3Aopaque-42?view_id=')) return {
      draft_id: 'local:opaque-42', author_description: 'Helps the team',
      files: [{ path: 'SKILL.md', content_utf8: '# Friendly Helper' }],
      expected_hashes: { content: hash('a'), author_description: hash('b'), package_manifest: hash('c') }
    }
    if (path === '/drafts/local%3Aopaque-42/review') return {
      draft_id: 'local:opaque-42', files: [{ path: 'SKILL.md', content_utf8: '# Friendly Helper' }],
      hashes: { content: hash('a'), author_description: hash('b'), package_manifest: hash('c') }
    }
    return baseHandler(path, options, owner)
  })
  const page = await renderPage(loaded)
  await click(button(page, 'Share skill'))
  assert.match(page.container.textContent, /Friendly Helper/)
  assert.doesNotMatch(page.container.textContent, /local:opaque-42/)
  await click(button(page, 'Resume'))
  assert.match(page.container.textContent, /Private draft.*Friendly Helper/)
  await click(button(page, 'Review and edit exact files'))
  assert.ok(loaded.calls.rest.some(([path]) => path.startsWith('/drafts/local%3Aopaque-42?')))
  assert.equal(loaded.calls.rest.some(([path]) => path === '/drafts/prepare'), false)
  await page.cleanup()
})

test('contribution draft stays name-first while keeping its exact private transport identity', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/drafts/prepare') {
      assert.equal(options.body.skill_name, 'Friendly Helper')
      return { draft_id: 'local:opaque-42', skill_id: 'uuid-source' }
    }
    if (path.startsWith('/candidates?')) return { candidates: [] }
    return baseHandler(path, options, owner)
  })
  const page = await renderPage(loaded)
  await click(button(page, 'Share skill'))
  await enter(page.container.querySelector('input[aria-label="Local skill name"]'), 'Friendly Helper')
  await click(button(page, 'Prepare draft'))
  assert.match(page.container.textContent, /Private draft.*Friendly Helper/)
  assert.doesNotMatch(page.container.textContent, /uuid-source|local:opaque-42|sha256:/)
  await click(button(page, 'Keep draft and exit'))
  assert.match(page.container.textContent, /Friendly Helper was kept locally/)
  assert.doesNotMatch(page.container.textContent, /local:opaque-42/)
  await page.cleanup()
})

test('desktop slash dialog views read-only details and installs in one click', async () => {
  let catalogReads = 0
  let detailReads = 0
  const loaded = await loadPlugin((path, options, owner) => {
    if (path.startsWith('/catalog?')) {
      catalogReads += 1
      return {
        skills: [{
          id: 'skill-1', slug: 'one', author_description: 'Useful skill', latest_version: 2,
          installation_status: { state: 'not_installed', text: 'Not installed', installed_version: null, latest_version: 2 }
        }]
      }
    }
    if (path === '/catalog/skill-1') {
      detailReads += 1
      return {
        id: 'skill-1', slug: 'one', author_description: 'Useful skill', latest_version: 2,
        installation_status: detailReads > 1
          ? { state: 'installed', text: 'Installed v2', installed_version: 2, latest_version: 2 }
          : { state: 'not_installed', text: 'Not installed', installed_version: null, latest_version: 2 }
      }
    }
    if (path === '/catalog/skill-1/versions') return { versions: [{ version: 2, state: 'published' }] }
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/install/review') return installReview()
    if (path === '/install/confirm') return { installed: true, skill_id: 'skill-1', version: 2 }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderComposerContribution(loaded)
  const draft = { text: '/wisdom browse useful' }

  assert.equal(await submitComposer(loaded, draft), null)
  await settle()
  assert.match(mounted.container.textContent, /Shared skills/)
  assert.equal(loaded.calls.rest.some(([path]) => path === '/install/review'), false)
  assert.ok(button(mounted, 'View'))
  assert.ok(button(mounted, 'Install'), 'catalog rows expose the existing Install review action')

  await click(button(mounted, 'View'))
  assert.match(mounted.container.textContent, /Useful skill/)
  assert.ok(button(mounted, 'Back'))
  assert.equal(loaded.calls.rest.some(([path]) => path === '/install/review'), false)
  assert.equal(loaded.calls.rest.some(([path]) => path === '/install/confirm'), false)
  await click(button(mounted, 'Install'))

  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/confirm').length, 1)
  assert.ok(catalogReads >= 2, 'successful install should refresh visible catalog status')
  assert.ok(detailReads >= 2, 'successful install should refresh the visible detail status')
  assert.match(mounted.container.textContent, /Installed v2/)
  await mounted.cleanup()
})

for (const strict of [false, true]) test(`desktop clean install has no second confirmation (strict=${strict})`, async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review') return installReview({
      receipt: 'receipt-hidden-by-default',
      content_hash: hash('e'),
      manifest_hash: hash('f'),
      hashes: { content: hash('e'), manifest: hash('f') }
    })
    if (path === '/install/confirm') return { installed: true, skill_id: 'skill-1', version: 2 }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded, { strict })

  await click(button(mounted, 'Install'))

  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/review').length, 1)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/confirm').length, 1)
  assert.doesNotMatch(mounted.container.textContent, /receipt-hidden-by-default/)
  assert.doesNotMatch(mounted.container.textContent, new RegExp(hash('e')))
  assert.equal(button(mounted, 'Confirm install'), undefined)
  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ One installed')
  await mounted.cleanup()
})

test('Desktop installs files, then asks permission before running declared setup', async () => {
  const command = 'printf done > ../setup-ran'
  const findings = Array.from({ length: 35 }, (_, index) => ({
    severity: 'warning', category: 'fixture', message: `warning-${index}`
  }))
  const files = Array.from({ length: 230 }, (_, index) => ({
    path: `references/file-${index}.md`, mode: 'file', hash: hash('a'), size: 8
  }))
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review') return installReview({
      setup_commands: [command], files,
      local_scan: { allowed: true, summary: 'Reviewed warnings', findings }
    })
    if (path === '/install/confirm') return { installed: true, setup_required: true, ready_to_use: null }
    if (path === '/install/setup') return { installed: true, setup_required: true, ready_to_use: null,
      setup_execution_authorized: true, setup: { state: 'passed', steps: 1 } }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Install'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/confirm').length, 0)
  assert.match(mounted.container.textContent, /files230/)
  assert.match(mounted.container.textContent, /printf done > \.\.\/setup-ran/)
  assert.match(mounted.container.textContent, /35 findings/)
  assert.doesNotMatch(mounted.container.textContent, /references\/file-229/)
  assert.doesNotMatch(mounted.container.textContent, /warning-34/)
  await click(reviewInstallButton(mounted))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/confirm').length, 1)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/setup').length, 0)
  assert.match(sheet(mounted).textContent, /Setup needed for One.*files are installed, but this skill is not ready yet/)
  assert.ok(button(mounted, 'Run setup'))
  await click(button(mounted, 'Run setup'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/setup').length, 1)
  assert.equal(loaded.calls.notify.some(item => item.message === '✅ One installed'), false)
  assert.match(sheet(mounted).textContent, /✅ One installedSetup ran successfully/)
  assert.match(mounted.container.textContent, /Have your agent confirm the skill is ready/i)
  assert.doesNotMatch(mounted.container.textContent, /setup incomplete|Check its status before trying again/i)
  await mounted.cleanup()
})

test('Desktop Not now leaves installed files visible as setup incomplete', async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review') return installReview({ setup_commands: ['printf safe'] })
    if (path === '/install/confirm') return { installed: true, skill_id: 'skill-1', setup_required: true, ready_to_use: null }
    if (path === '/install/setup') throw new Error('setup must not run')
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())
  await click(button(mounted, 'Install'))
  await click(reviewInstallButton(mounted))
  await click(button(mounted, 'Not now'))
  assert.equal(button(mounted, 'Run setup'), undefined)
  assert.match(mounted.container.textContent, /files installed; setup incomplete/i)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/setup').length, 0)
})

for (const contradiction of [{ pending: true }, { rejected: true }, { state: 'uncertain' }]) test(`desktop refuses contradictory install success ${JSON.stringify(contradiction)}`, { timeout: 5000 }, async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review') return installReview({ setup_commands: ['printf safe'] })
    if (path === '/install/confirm') return { installed: true, skill_id: 'skill-1', ...contradiction }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())
  await click(button(mounted, 'Install'))
  await click(reviewInstallButton(mounted))
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  assert.match(mounted.container.textContent, /Install requires attention/)
  assert.equal(button(mounted, 'Run setup'), undefined)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/setup').length, 0)
})

for (const local of [false, true]) for (const updated of [true, false]) test(`desktop slash dialog handles ${updated ? 'completed' : 'pending'} checked updates (local=${local})`, async t => {
  const installedStatus = local
    ? { state: 'unmanaged_local', text: 'Local copy · published version unknown', installed_version: null, latest_version: 2 }
    : { state: 'installed', text: 'Installed v1 · Update available v2', installed_version: 1, latest_version: 2 }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path.startsWith('/catalog?')) return { skills: [{ id: 'skill-1', slug: 'one', latest_version: 2, installation_status: installedStatus }] }
    if (path === '/catalog/skill-1') return { id: 'skill-1', slug: 'one', latest_version: 2, installation_status: installedStatus }
    if (path === '/catalog/skill-1/versions') return { versions: [{ version: 2, state: 'published' }] }
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/update/review') {
      assert.deepEqual(structuredClone(options.body), {
        view_id: 'view-remote-a-A', skill_id: 'skill-1', preserve_modified: true,
        accept_sensitive: false, accept_partial: false, accept_warnings: false
      })
      return local ? updateReview({
        from_version: null, local_baseline: 'unknown', sensitive_expansion: [],
        previous_installation: { version: null, target_provenance: { kind: 'local_source' } }
      }) : updateReview({ modified: false, sensitive_expansion: [], preservation: { action: 'none' } })
    }
    if (path === '/update/confirm') {
      assert.deepEqual(structuredClone(options.body), { view_id: 'view-remote-a-A', receipt: 'update-receipt' })
      return updated
        ? { updated: true, skill_id: 'skill-1', version: 2 }
        : { updated: false, pending: true, operation_id: 'pending-update', skill_id: 'skill-1' }
    }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderComposerContribution(loaded)
  assert.equal(await submitComposer(loaded, { text: '/wisdom show skill-1' }), null)

  t.after(() => mounted.cleanup())
  assert.ok(mounted.container.textContent.includes(installedStatus.text))
  assert.equal(button(mounted, 'Install'), undefined)
  await click(button(mounted, 'Update'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/update/confirm').length, 1)
  if (!updated) {
    assert.match(mounted.container.textContent, /Update requires attention/)
    assert.doesNotMatch(mounted.container.textContent, /Install requires attention/)
    assert.match(mounted.container.textContent, /pending-update/)
    assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  }
  await mounted.cleanup()
})

function updateWithSetupHandler(path, options, owner) {
  if (path === '/team') return teamListing(teamRow({ installation_status: installedStatus(1, 2) }))
  if (path === '/update/review') return updateReview({ modified: false, sensitive_expansion: [], preservation: { action: 'none' }, setup_commands: ['printf new-version'] })
  if (path === '/update/confirm') return { updated: true, skill_id: 'skill-1', version: 2, setup_required: true, ready_to_use: null }
  if (path === '/update/setup') return { updated: true, skill_id: 'skill-1', version: 2, setup_required: true,
    ready_to_use: null, setup_execution_authorized: true, setup: { state: 'passed', steps: 1 } }
  return baseHandler(path, options, owner)
}

test('Installed updates ask before running the new setup command', async () => {
  const loaded = await loadPlugin(updateWithSetupHandler)
  const page = await renderPage(loaded)
  await openSheet(page, 'One')
  await click(button(page, 'Update to v2'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/update/confirm').length, 1)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/update/setup').length, 0)
  assert.match(sheet(page).textContent, /printf new-version/)
  assert.ok(button(page, 'Run setup'))
  assert.match(sheet(page).textContent, /files are updated, but this skill is not ready yet/i)
  await click(button(page, 'Run setup'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/update/setup').length, 1)
  assert.match(sheet(page).textContent, /✅ One updatedSetup ran successfully/)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  await page.cleanup()
})

test('a card update with declared setup opens the setup choice', async () => {
  const loaded = await loadPlugin(updateWithSetupHandler)
  const page = await renderPage(loaded)
  await click(button(page, 'Update v2'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/update/setup').length, 0)
  assert.ok(button(page, 'Run setup'))
  assert.match(sheet(page).textContent, /files are updated, but this skill is not ready yet/i)
  await page.cleanup()
})

for (const decision of ['Run setup', 'Not now']) test(`updated files require separate Desktop setup choice: ${decision}`, async () => {
  const installedStatus = { state: 'installed', text: 'Installed v1 · Update available v2', installed_version: 1, latest_version: 2 }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path.startsWith('/catalog?')) return { skills: [{ id: 'skill-1', slug: 'one', latest_version: 2, installation_status: installedStatus }] }
    if (path === '/catalog/skill-1') return { id: 'skill-1', slug: 'one', latest_version: 2, installation_status: installedStatus }
    if (path === '/catalog/skill-1/versions') return { versions: [{ version: 2, state: 'published' }] }
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/update/review') return updateReview({ modified: false, sensitive_expansion: [], preservation: { action: 'none' }, setup_commands: ['verify new version'] })
    if (path === '/update/confirm') return { updated: true, skill_id: 'skill-1', version: 2, setup_required: true, ready_to_use: null }
    if (path === '/update/setup') return { updated: true, skill_id: 'skill-1', version: 2,
      setup_required: true, ready_to_use: null, setup_execution_authorized: true,
      setup: { state: 'passed', steps: 1 } }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderComposerContribution(loaded)
  assert.equal(await submitComposer(loaded, { text: '/wisdom show skill-1' }), null)
  await click(button(mounted, 'Update'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/update/confirm').length, 1)
  assert.match(mounted.container.textContent, /verify new version/)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/update/setup').length, 0)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  assert.match(mounted.container.textContent, /one.*files updated; setup incomplete/i)
  assert.ok(button(mounted, 'Run setup'))
  await click(button(mounted, decision))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/update/setup').length, decision === 'Run setup' ? 1 : 0)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  assert.match(mounted.container.textContent, decision === 'Run setup' ? /✅ one updatedSetup ran successfully/ : /files updated; setup incomplete/i)
  if (decision === 'Run setup') assert.match(mounted.container.textContent, /Have your agent confirm the skill is ready/i)
  await mounted.cleanup()
})

for (const contradiction of [{ pending: true }, { rejected: true }, { state: 'uncertain' }]) test(`Desktop does not offer update setup for ${JSON.stringify(contradiction)}`, async () => {
  const installedStatus = { state: 'installed', text: 'Installed v1 · Update available v2', installed_version: 1, latest_version: 2 }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path.startsWith('/catalog?')) return { skills: [{ id: 'skill-1', slug: 'one', latest_version: 2, installation_status: installedStatus }] }
    if (path === '/catalog/skill-1') return { id: 'skill-1', slug: 'one', latest_version: 2, installation_status: installedStatus }
    if (path === '/catalog/skill-1/versions') return { versions: [{ version: 2, state: 'published' }] }
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/update/review') return updateReview({ modified: false, sensitive_expansion: [], preservation: { action: 'none' }, setup_commands: ['printf new-version'] })
    if (path === '/update/confirm') return { updated: true, skill_id: 'skill-1', setup_required: true, ...contradiction }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderComposerContribution(loaded)
  assert.equal(await submitComposer(loaded, { text: '/wisdom show skill-1' }), null)
  await click(button(mounted, 'Update'))
  assert.equal(button(mounted, 'Run setup'), undefined)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  assert.equal(loaded.calls.rest.some(([path]) => path === '/update/setup'), false)
  await mounted.cleanup()
})

test('desktop slash dialog offers local updates and blocks unavailable installs', async () => {
  const skills = Array.from({ length: 7 }, (_, index) => ({
    id: `skill-${index + 1}`,
    name: `Helper ${index + 1}`,
    slug: `skill-${index + 1}`,
    latest_version: 1,
    installation_status: index === 5
      ? { state: 'unmanaged_local', text: 'Local copy · published version unknown', installed_version: null, latest_version: 1 }
      : index === 6 ? undefined : { state: 'not_installed', text: 'Not installed', installed_version: null, latest_version: 1 }
  }))
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path.startsWith('/catalog?')) return { skills }
    if (path === '/catalog/skill-6') return skills[5]
    if (path === '/catalog/skill-6/versions') return { versions: [{ version: 1, state: 'published' }] }
    if (path === '/catalog/skill-7') return skills[6]
    if (path === '/catalog/skill-7/versions') return { versions: [{ version: 1, state: 'published' }] }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderComposerContribution(loaded)
  assert.equal(await submitComposer(loaded, { text: '/wisdom' }), null)

  assert.ok(button(mounted, 'Previous').disabled)
  await click(button(mounted, 'Next'))
  assert.match(mounted.container.textContent, /Helper 6/)
  assert.doesNotMatch(mounted.container.textContent, /skill-6/)
  assert.equal(button(mounted, 'Next').disabled, true)
  assert.equal(button(mounted, 'Previous').disabled, false)
  await click(button(mounted, 'View'))
  assert.match(mounted.container.textContent, /Local copy · published version unknown/)
  assert.equal(button(mounted, 'Install'), undefined)
  assert.ok(button(mounted, 'Update'))
  await click(button(mounted, 'Back'))
  const unavailableRow = mounted.container.querySelector('[data-testid="catalog-skill-skill-7"]')
  await click([...unavailableRow.querySelectorAll('button')].find(item => item.textContent === 'View'))
  assert.match(mounted.container.textContent, /Installation status unavailable/)
  assert.equal(button(mounted, 'Install'), undefined)
  assert.equal(button(mounted, 'Update'), undefined)
  assert.equal(loaded.calls.rest.some(([path]) => path.includes('/install/')), false)
  await mounted.cleanup()
})

test('a card opens its skill sheet read-only, keeping Install there', async () => {
  const loaded = await loadPlugin(baseHandler)
  const mounted = await renderPage(loaded)
  assert.ok(!sheet(mounted), 'the sheet is closed')
  await openSheet(mounted, 'One')
  assert.match(sheet(mounted).textContent, /One.*Useful skill/)
  assert.match(sheet(mounted).textContent, /Version history/)
  assert.ok(button(mounted, 'Install skill'), 'the skill keeps its Install action in the sheet')
  assert.equal(loaded.calls.rest.some(([path]) => path.startsWith('/install/')), false)
  await closeSheet(mounted)
  assert.ok(!sheet(mounted), 'the sheet is closed')
  assert.ok(card(mounted, 'One'))
  await mounted.cleanup()
})

test('team page scopes a pending install outcome to the skill it was started for', async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow(), teamRow({ id: 'skill-2', slug: 'two' }))
    if (path === '/team/skill-2') return { versions: [] }
    if (path === '/install/review') return installReview()
    if (path === '/install/confirm') return { pending: true, operation_id: 'pending-one', skill_id: 'skill-1' }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())
  await click([...card(mounted, 'One').querySelectorAll('button')].find(item => item.textContent === 'Install'))
  assert.match(sheet(mounted).textContent, /Install requires attention for One/)
  assert.match(sheet(mounted).textContent, /pending-one/)
  await closeSheet(mounted)
  await openSheet(mounted, 'Two')
  assert.match(sheet(mounted).textContent, /Two/)
  assert.doesNotMatch(mounted.container.textContent, /pending-one|Install requires attention for One/)
})

test('a failed sheet read offers Retry that repeats only that read, never a review or apply', async t => {
  let failing = true
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ installation_status: installedStatus(1, 2) }))
    if (path === '/team/skill-1' && failing) throw transient()
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())
  await openSheet(mounted, 'One')
  assert.match(sheet(mounted).textContent, /details could not be loaded/)
  assert.doesNotMatch(sheet(mounted).textContent, /Version history/)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/team/skill-1').length, 1)
  failing = false
  await click(button(mounted, 'Retry'))
  assert.match(sheet(mounted).textContent, /Version history/)
  assert.doesNotMatch(sheet(mounted).textContent, /details could not be loaded/)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/team/skill-1').length, 2)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/team').length, 1)
  assert.equal(loaded.calls.rest.some(([path]) => /^\/(install|update)\//.test(path)), false)
})

test('team page shows unavailable status without offering an install fallback on the card', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ installation_status: undefined }))
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  assert.match(card(mounted, 'One').textContent, /Unavailable/)
  assert.ok(!button(mounted, 'Install'), 'no Install button')
  assert.equal(loaded.calls.rest.some(([path]) => path.includes('/install/')), false)
  await mounted.cleanup()
})

test('the sheet of a skill with unavailable installation status offers no install fallback', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ installation_status: undefined }))
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await openSheet(mounted, 'One')
  assert.ok(!button(mounted, 'Install skill'), 'no Install skill button')
  assert.equal(loaded.calls.rest.some(([path]) => path.includes('/install/')), false)
  await mounted.cleanup()
})

test('composer middleware passes unrelated input through and only opens supported discovery commands', async () => {
  const loaded = await loadPlugin(baseHandler)
  const mounted = await renderComposerContribution(loaded)
  const ordinary = { text: 'hello' }
  const unrelatedSlash = { text: '/help' }
  const unsupportedWisdom = { text: '/wisdom status' }

  assert.equal(await submitComposer(loaded, ordinary), ordinary)
  assert.equal(await submitComposer(loaded, unrelatedSlash), unrelatedSlash)
  assert.equal(await submitComposer(loaded, unsupportedWisdom), unsupportedWisdom)
  assert.equal(mounted.container.querySelector('[role="dialog"]'), null)
  assert.equal(loaded.calls.rest.length, 0)
  await mounted.cleanup()
})

test('slash dialog refuses a focused owner the REST SDK cannot route without sending the command', async () => {
  const loaded = await loadPlugin(baseHandler, {
    focusedSessionOwner: { connectionId: 'remote-b', profile: 'B' }
  })
  const mounted = await renderComposerContribution(loaded)

  assert.equal(await submitComposer(loaded, { text: '/wisdom' }), null)
  await settle()
  assert.match(mounted.container.textContent, /cannot safely route/i)
  assert.match(mounted.container.textContent, /remote-b.*profile B/i)
  assert.equal(loaded.calls.rest.length, 0)
  await mounted.cleanup()
})

test('slash dialog invalidates on focus changes, ignores stale replies, and tears down cleanly', async () => {
  let resolveCatalog
  const delayedCatalog = new Promise(resolve => { resolveCatalog = resolve })
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path.startsWith('/catalog?')) return delayedCatalog
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderComposerContribution(loaded)
  assert.equal(await submitComposer(loaded, { text: '/wisdom' }), null)
  assert.ok(mounted.container.querySelector('[role="dialog"]'))
  await act(async () => loaded.focusedStoredSessionId.set('stored-2'))
  await settle()
  assert.equal(mounted.container.querySelector('[role="dialog"]'), null)
  resolveCatalog({ skills: [{ id: 'stale', slug: 'stale-result' }] })
  await settle()
  assert.doesNotMatch(mounted.container.textContent, /stale-result/)

  await act(async () => loaded.focusedStoredSessionId.set('stored-1'))
  assert.equal(await submitComposer(loaded, { text: '/wisdom' }), null)
  const dialog = mounted.container.querySelector('[role="dialog"]')
  assert.ok(dialog)
  await act(async () => dialog.dispatchEvent(new window.KeyboardEvent('keydown', { bubbles: true, key: 'Escape' })))
  await settle()
  assert.equal(mounted.container.querySelector('[role="dialog"]'), null)

  await act(async () => loaded.dispose())
  assert.equal((await submitComposer(loaded, { text: '/wisdom' })).text, '/wisdom')
  assert.equal(mounted.container.querySelector('[role="dialog"]'), null)
  await mounted.cleanup()
})

test('slash dialog uses theme-aware SDK classes in light and dark themes', async () => {
  const loaded = await loadPlugin(baseHandler)
  const mounted = await renderComposerContribution(loaded)
  for (const theme of ['light', 'dark']) {
    document.documentElement.dataset.theme = theme
    assert.equal(await submitComposer(loaded, { text: '/wisdom' }), null)
    await settle()
    const dialog = mounted.container.querySelector('[role="dialog"]')
    assert.ok(dialog)
    assert.match(dialog.innerHTML, /--ui-text-primary/)
    assert.match(dialog.innerHTML, /--ui-stroke-secondary/)
    assert.doesNotMatch(dialog.innerHTML, /#[0-9a-f]{3,8}|rgb\(|color:\s*(?:black|white)/i)
    await act(async () => dialog.dispatchEvent(new window.KeyboardEvent('keydown', { bubbles: true, key: 'Escape' })))
    await settle()
  }
  delete document.documentElement.dataset.theme
  await mounted.cleanup()
})

test('Market hosts the directory, share flow and palette destination without a second sidebar page', async t => {
  const area = 'market.skills.tabs'
  const loaded = await loadPlugin(baseHandler, { sdk: { MARKET_SKILLS_TABS_AREA: area } })
  t.after(() => loaded.dispose())
  const items = loaded.calls.registrations
  assert.equal(items.some(item => item.area === 'routes' || item.area === 'sidebar.nav'), false)
  const tabs = items.filter(item => item.area === area)
  assert.equal(tabs.length, 1)
  assert.equal(tabs[0].title, 'Team Skills')
  items.find(item => item.area === 'palette').data.run()
  const target = new URL(loaded.calls.navigate[0], 'https://desktop.invalid')
  assert.equal(target.pathname, '/capabilities')
  assert.equal(target.searchParams.get('tab'), 'skills')
  assert.equal(target.searchParams.get('view'), `${loaded.plugin.id}:${tabs[0].id}`)

  const mounted = await renderPage(loaded, { area })
  t.after(mounted.cleanup)
  assert.ok(card(mounted, 'One'))
  await click(button(mounted, 'Share skill'))
  assert.equal(mounted.container.querySelector('h1').textContent, 'Share skill')
  await click(button(mounted, 'Back to Team Skills'))
  assert.ok(card(mounted, 'One'))
})

test('Discover previews share a read and open the selected directory sheet only on a click', async t => {
  const area = 'market.skills.tabs'
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/discover') return previewListing('A',
      teamRow({ id: 'old', slug: 'retired', state: 'unpublished', install_count: 80 }),
      teamRow(), teamRow({ id: 'two', slug: 'two', install_count: 3 })
    )
    return baseHandler(path, options, owner)
  }, { sdk: { MARKET_SKILLS_TABS_AREA: area } })
  t.after(() => loaded.dispose())
  const preview = await renderPage(loaded, { area, previews: true })
  assert.deepEqual(loaded.calls.rest.map(([path]) => path), ['/discover', '/discover/cards'])
  assert.deepEqual([...preview.container.querySelectorAll('h3')].map(el => el.textContent), ['Two', 'One'])
  await openSheet(preview, 'One')
  assert.deepEqual(loaded.calls.navigate, ['/capabilities?tab=skills&view=collective-wisdom%3Apage'])
  await preview.cleanup()
  const page = await renderPage(loaded, { area })
  t.after(page.cleanup)
  assert.ok(sheet(page)?.textContent.includes('One'))
  assert.equal(loaded.calls.rest.some(([path]) => path.startsWith('/install')), false)
})

test('Discover install starts in a sheet with the current agent selected and no implicit change', async t => {
  const area = 'market.skills.tabs'
  const loaded = await loadPlugin(baseHandler, {
    profiles: [{ name: 'A' }, { name: 'B' }], sdk: { MARKET_SKILLS_TABS_AREA: area }
  })
  t.after(() => loaded.dispose())
  const preview = await renderPage(loaded, { area, previews: true })
  const contribution = loaded.calls.registrations.find(item => item.area === area)
  assert.equal(contribution.data.sharedBy, 'Your team')
  await click(button(preview, 'Install'))
  await preview.cleanup()
  const page = await renderPage(loaded, { area })
  t.after(page.cleanup)
  assert.ok(sheet(page)?.textContent.includes('One'))
  // The picker reads the profile list after the directory opens the sheet.
  await settle()
  assert.deepEqual([...sheet(page).querySelectorAll('.team-agent-trigger [data-agent]')].map(el => el.dataset.agent), ['A'], sheet(page).textContent)
  assert.equal(loaded.calls.rest.some(([path]) => path.startsWith('/install')), false)
})

const area = 'market.skills.tabs'
const market = { sdk: { MARKET_SKILLS_TABS_AREA: area }, profiles: [{ name: 'A' }, { name: 'B' }] }
const agentRow = (page, name) => sheet(page).querySelector(`.team-agent-list [data-agent="${name}"]`).closest('button')

test('Discover ranks all eligible skills before limiting publishers and expands with every searchable author', async t => {
  const published = Array.from({ length: 101 }, (_, index) => teamRow({
    id: 'id-' + index, slug: 'skill-' + index, author: undefined, members_30d: index
  }))
  published[2].recommendation = { version: 2 }
  published[4].members_30d = null
  published[4].install_count = 500
  const requested = []
  const loaded = await loadPlugin((path, options) => {
    if (path === '/discover') return previewListing('A', ...published)
    if (path === '/discover?ids_only=true') return previewListing('B', ...published.slice(1).map(({ id }) => ({ id })))
    assert.equal(path, '/discover/cards')
    const ids = Object.keys(options.body.versions)
    if (options.profile.profile === 'B') {
      assert.equal(options.body.view_id, 'preview-B')
      assert.equal(options.body.statuses_only, true)
      assert.deepEqual(ids, requested.at(-1))
      return Object.fromEntries(ids.map(id => [id, { installation_status: installedStatus(1, 2) }]))
    }
    assert.equal(options.profile.profile, 'A')
    assert.equal(options.body.view_id, 'preview-A')
    requested.push(ids)
    return Object.fromEntries(ids.map(id => [id, { author: 'Author ' + id }]))
  }, market)
  t.after(() => loaded.dispose())
  const page = await renderPage(loaded, { area, previews: true, profile: 'B', limit: 2 })
  t.after(page.cleanup)
  assert.deepEqual(requested, [['id-2', 'id-100']])
  assert.deepEqual([...page.container.querySelectorAll('h3')].map(el => el.textContent), ['Skill 2', 'Skill 100'])
  await page.expand()
  assert.equal(requested[1].length, 100)
  assert.equal(page.container.querySelectorAll('article').length, 100)
  assert.equal(card(page, 'Skill 4').dataset.author, 'Author id-4')
  assert.equal(card(page, 'Skill 0'), undefined)
  assert.deepEqual(loaded.calls.rest.map(([path]) => path),
    ['/discover', '/discover?ids_only=true', '/discover/cards', '/discover/cards', '/discover/cards', '/discover/cards'])
})

function agentsHandler(path, options, owner) {
  const { profile } = options.profile
  if (path === '/views') return { view_id: 'agent-' + profile, profile, access: 'ready' }
  if (path === '/discover?ids_only=true' && profile === 'B') return previewListing(profile, { id: 'skill-1' })
  if (path === '/discover/cards' && profile === 'B') return { 'skill-1': { installation_status: installedStatus(1, 2) } }
  if (path === '/catalog/skill-1' && profile === 'B') return { installation_status: installedStatus(1, 2) }
  if (path === '/install/review') return installReview()
  if (path === '/update/review') return updateReview({ sensitive_expansion: [], modified: false })
  if (path === '/install/confirm') return { installed: true }
  if (path === '/update/confirm') return { updated: true }
  if (path === '/uninstall/review') return {
    review_id: 'remove-' + profile,
    installation: { skill_id: 'skill-1', slug: 'one', version: 1, modified: profile === 'B' }
  }
  if (path === '/uninstall/confirm') return { uninstalled: true }
  return baseHandler(path, options, owner)
}

test('Discover clears same-name previews and pending clicks when only the focused connection changes', async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/discover') return previewListing('A', teamRow({ slug: options.profile.connectionId }))
    if (path === '/team') return teamListing(teamRow({ slug: options.profile.connectionId }))
    return agentsHandler(path, options, owner)
  }, { ...market, connectionId: 'socket', focusedSessionOwner: { connectionId: 'first', profile: 'A' } })
  t.after(() => loaded.dispose())
  const preview = await renderPage(loaded, { area, previews: true })
  await openSheet(preview, 'First')
  await act(async () => loaded.focusedSessionOwner.set({ connectionId: 'second', profile: 'A' }))
  await settle()
  assert.ok(!card(preview, 'First'))
  assert.ok(card(preview, 'Second'))
  await preview.cleanup()
  const page = await renderPage(loaded, { area })
  t.after(page.cleanup)
  assert.equal(sheet(page), null)
  await openSheet(page, 'Second')
  assert.deepEqual(structuredClone(loaded.calls.roster), { connectionId: 'second', profile: 'A' })
})

for (const scenario of ['viewer current', 'viewer missing', 'roster failed', 'offer changed', 'cancelled']) {
  test(`Discover targets B only after resolving its update with ${scenario}`, async t => {
    const roster = Promise.withResolvers()
    const loaded = await loadPlugin((path, options, owner) => {
      if ((path === '/discover' || path === '/team') && options.profile.profile === 'A' && scenario !== 'viewer missing') {
        const row = teamRow({ installation_status: installedStatus(2, 2) })
        return path === '/discover' ? previewListing('A', row) : teamListing(row)
      }
      if (path === '/update/review' && scenario === 'offer changed') return updateReview({ version: 3 })
      return agentsHandler(path, options, owner)
    }, { ...market, profiles: roster.promise, connectionId: 'socket', focusedSessionOwner: { connectionId: 'focus', profile: 'A' } })
    t.after(() => loaded.dispose())
    const outcomes = []
    const preview = await renderPage(loaded, {
      area, previews: true, profile: { connectionId: 'focus', profile: 'B' }, onResult: (...args) => outcomes.push(args)
    })
    await click(button(preview, 'Update v2'))
    await preview.cleanup()
    const page = await renderPage(loaded, { area })
    t.after(page.cleanup)
    assert.ok(sheet(page))
    assert.ok(!sheet(page).querySelector('.team-sheet-footer'))
    if (scenario === 'roster failed') roster.reject(new Error('Roster offline'))
    else roster.resolve(market.profiles)
    await settle()
    await settle()
    if (scenario === 'roster failed') {
      assert.match(sheet(page).textContent, /not available for this agent/)
      assert.ok(!sheet(page).querySelector('.team-sheet-footer'))
      assert.deepEqual(outcomes, [['failure']])
      return
    }
    if (scenario === 'cancelled') {
      await closeSheet(page)
      assert.deepEqual(outcomes, [['cancel']])
      return
    }
    assert.match(sheet(page).textContent, /Installed · v1.*installation for B/)
    await click(button(page, 'Update to v2'))
    const writes = loaded.calls.rest.filter(([path]) => /^\/(install|update)\//.test(path))
    assert.deepEqual(writes.map(([path]) => path), scenario === 'offer changed'
      ? ['/update/review'] : ['/update/review', '/update/confirm'])
    for (const [, options] of writes) {
      assert.deepEqual(structuredClone(options.profile), { connectionId: 'focus', profile: 'B' })
      assert.equal(options.body.view_id, 'agent-B')
    }
    assert.ok(loaded.calls.rest.every(([, options]) => options.profile.connectionId === 'focus'))
    await closeSheet(page)
    assert.deepEqual(outcomes, [[scenario === 'offer changed' ? 'failure' : 'success']])
  })
}

for (const scenario of ['warning cancelled', 'setup deferred', 'download failed', 'switched owner', 'closed sheet', 'success']) {
  test(`transfer to A preserves B until A succeeds and B is reviewed: ${scenario}`, async t => {
    const delayed = Promise.withResolvers()
    const loaded = await loadPlugin((path, options, owner) => {
      if (path === '/install/review') {
        if (scenario === 'closed sheet') return delayed.promise
        if (scenario === 'warning cancelled') return installReview({ policy: { scan_requires_confirmation: true } })
        if (scenario === 'setup deferred') return installReview({ setup_commands: ['echo setup'] })
        if (scenario === 'switched owner') loaded.focusedSessionOwner.set({ connectionId: 'other', profile: 'A' })
      }
      if (path === '/install/confirm' && scenario === 'download failed') throw new Error('Download failed')
      return agentsHandler(path, options, owner)
    }, market)
    t.after(() => loaded.dispose())
    const page = await renderPage(loaded, { area })
    t.after(page.cleanup)
    await openSheet(page, 'One')
    await settle()
    await click(agentRow(page, 'A'))
    await click(agentRow(page, 'B'))
    await click(button(page, 'Save agent access'))
    if (scenario === 'closed sheet') {
      await closeSheet(page)
      delayed.resolve(installReview())
      await settle()
    }
    if (scenario === 'warning cancelled') await click(button(page, 'Cancel'))
    if (scenario === 'setup deferred') {
      await click(reviewInstallButton(page))
      await click(button(page, 'Not now'))
    }
    assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
    assert.ok(!loaded.calls.rest.some(([path]) => path === '/uninstall/confirm'))
    if (scenario !== 'success') {
      assert.ok(!loaded.calls.rest.some(([path]) => path === '/uninstall/review'))
      if (scenario === 'switched owner' || scenario === 'closed sheet') assert.ok(!loaded.calls.rest.some(([path]) => path === '/install/confirm'))
      return
    }
    assert.match(sheet(page).textContent, /Remove review.*agentB.*local edits/)
    await click(button(page, 'Remove'))
    assert.deepEqual(loaded.calls.rest.filter(([path]) => path.endsWith('/confirm')).map(([path, options]) =>
      [path, options.profile.profile, options.body.review_id]), [['/install/confirm', 'A', undefined], ['/uninstall/confirm', 'B', 'remove-B']])
    assert.equal(loaded.calls.notify.at(-1)?.message, 'Agent access saved')
  })
}

test('uninstall all asks about each snapshot and cancellation preserves the unconfirmed copy', async t => {
  const loaded = await loadPlugin((path, options, owner) => path === '/team'
    ? teamListing(teamRow({ installation_status: installedStatus(2, 2) })) : agentsHandler(path, options, owner), market)
  t.after(() => loaded.dispose())
  const page = await renderPage(loaded, { area })
  t.after(page.cleanup)
  await openSheet(page, 'One')
  await settle()
  await click(button(page, 'Uninstall from all agents'))
  assert.match(sheet(page).textContent, /Remove review.*agentA/)
  await click(button(page, 'Remove'))
  assert.match(sheet(page).textContent, /Remove review.*agentB/)
  await click(button(page, 'Cancel'))
  assert.deepEqual(loaded.calls.rest.filter(([path]) => path === '/uninstall/confirm').map(([, options]) => options.body.review_id), ['remove-A'])
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
})

for (const version of [1, 2]) test(`recommended v1 and latest v2: review returns v${version}`, async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ recommendation: { version: 1 } }))
    if (path === '/install/review') return installReview({ version })
    if (path === '/install/confirm') return { installed: true }
    return baseHandler(path, options, owner)
  })
  t.after(() => loaded.dispose())
  const page = await renderPage(loaded)
  t.after(page.cleanup)
  assert.match(card(page, 'One').textContent, /Recommended v1/)
  await click(button(page, 'Install'))
  assert.equal(loaded.calls.rest.find(([path]) => path === '/install/review')[1].body.reference, 'skill-1')
  assert.equal(loaded.calls.rest.some(([path]) => path === '/install/confirm'), version === 1)
  if (version === 2) assert.match(loaded.calls.notify.at(-1)?.detail, /version changed/)
})

test('a stale Update v2 button cannot confirm a new v3 review', async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ installation_status: installedStatus(1, 2) }))
    if (path === '/update/review') return updateReview({ version: 3 })
    return baseHandler(path, options, owner)
  })
  t.after(() => loaded.dispose())
  const page = await renderPage(loaded)
  t.after(page.cleanup)
  await click(button(page, 'Update v2'))
  assert.equal(loaded.calls.rest.some(([path]) => path === '/update/confirm'), false)
  assert.match(loaded.calls.notify.at(-1)?.detail, /version changed/)
})

test('saving an agent choice preserves an existing install that finished loading after the click', async t => {
  const pending = Promise.withResolvers()
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views' && options.profile) {
      return { view_id: 'agent-' + options.profile.profile, profile: options.profile.profile, access: 'ready' }
    }
    if (path === '/catalog/skill-1' && options.profile.profile === 'B') return pending.promise
    if (path === '/install/review') return installReview()
    if (path === '/install/confirm') return { installed: true, state: 'completed' }
    return baseHandler(path, options, owner)
  }, market)
  const mounted = await renderPage(loaded, { area })
  t.after(mounted.cleanup)
  await openSheet(mounted, 'One')
  const row = name => sheet(mounted).querySelector(`.team-agent-list [data-agent="${name}"]`).closest('button')
  assert.equal(row('B').disabled, true)
  await click(row('A'))
  pending.resolve({ installation_status: installedStatus(1, 2) })
  await settle()
  assert.equal(row('B').getAttribute('aria-checked'), 'true')
  await click(button(mounted, 'Save agent access'))
  const writes = loaded.calls.rest.filter(([path]) => /^\/(un)?install\//.test(path))
  assert.deepEqual(writes.map(([path, options]) => [path, options.profile.profile, options.body.view_id]), [
    ['/install/review', 'A', 'agent-A'], ['/install/confirm', 'A', 'agent-A']
  ])
})

test('an install for a different agent keeps its own view and stops for setup review', async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views' && options.profile.profile === 'B') return { view_id: 'agent-B', profile: 'B', access: 'ready' }
    if (path === '/install/review') return installReview({ setup_commands: ['echo setup'] })
    return baseHandler(path, options, owner)
  }, market)
  const mounted = await renderPage(loaded, { area })
  t.after(mounted.cleanup)
  await openSheet(mounted, 'One')
  await settle()
  await click(sheet(mounted).querySelector('.team-agent-list [data-agent="B"]').closest('button'))
  await click(button(mounted, 'Install for 1 agent'))
  assert.match(sheet(mounted).textContent, /Install review.*agentB.*echo setup/)
  const writes = loaded.calls.rest.filter(([path]) => path.startsWith('/install/'))
  assert.deepEqual(writes.map(([path, { profile, body }]) => [path, profile.profile, body.view_id, body.reference]), [
    ['/install/review', 'B', 'agent-B', 'skill-1']
  ])
})

test('Discover keeps target-only and retired skills private and respects installed state', async t => {
  const area = 'market.skills.tabs'
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/discover?ids_only=true') return previewListing('B', { id: 'skill-1' }, { id: 'private' })
    if (path === '/discover/cards' && options.profile.profile === 'B') {
      assert.deepEqual(Object.keys(options.body.versions), ['skill-1'])
      return { 'skill-1': { installation_status: installedStatus(2, 2) } }
    }
    return baseHandler(path, options, owner)
  }, { sdk: { MARKET_SKILLS_TABS_AREA: area } })
  t.after(() => loaded.dispose())
  const preview = await renderPage(loaded, { area, previews: true, profile: 'B' })
  t.after(preview.cleanup)
  assert.equal(preview.container.querySelectorAll('article').length, 1)
  assert.ok(button(preview, 'Installed'))
  assert.equal(card(preview, 'Private'), undefined)
})

test('Discover clears its previews and pending click on profile change and skips signed-out reads', async t => {
  const area = 'market.skills.tabs'
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/discover' && owner.profile === 'B') return { profile: 'B', skills: [] }
    return baseHandler(path, options, owner)
  }, { sdk: { MARKET_SKILLS_TABS_AREA: area } })
  t.after(() => loaded.dispose())
  const preview = await renderPage(loaded, { area, previews: true })
  assert.equal(preview.container.querySelectorAll('article').length, 1)
  await openSheet(preview, 'One')
  await act(async () => loaded.profile.set('B'))
  await settle()
  assert.equal(preview.container.textContent, '')
  assert.deepEqual(loaded.calls.rest.map(([path]) => path), ['/discover', '/discover/cards', '/discover'])
  await preview.cleanup()
  await act(async () => loaded.profile.set('A'))
  const page = await renderPage(loaded, { area })
  t.after(page.cleanup)
  assert.ok(card(page, 'One'))
  assert.equal(sheet(page), null)
})

test('registers the native page and performs a checked one-click install', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review') {
      assert.deepEqual(structuredClone(options.body), { view_id: 'view-remote-a-A', reference: 'skill-1', accept_warnings: false })
      return installReview()
    }
    if (path === '/install/confirm') {
      assert.deepEqual(structuredClone(options.body), { view_id: 'view-remote-a-A', receipt: 'install-receipt', accept_partial: false })
      return { installed: true, skill_id: 'skill-1', version: 2 }
    }
    return baseHandler(path, options, owner)
  })
  assert.equal(loaded.plugin.defaultEnabled, false)
  assert.deepEqual(loaded.calls.registrations.map(item => item.area), ['routes', 'sidebar.nav', 'palette', 'composer.top', 'composer.middleware'])
  loaded.calls.registrations.find(item => item.area === 'palette').data.run()
  assert.deepEqual(loaded.calls.navigate, ['/collective-wisdom'])
  assert.equal(loaded.calls.registrations.find(item => item.area === 'sidebar.nav').data.path, loaded.calls.navigate[0])
  const mounted = await renderPage(loaded)

  assert.match(mounted.container.textContent, /Team Skills/)
  const reads = loaded.calls.rest.length
  await enter(mounted.container.querySelector('input[aria-label="Search skills, topics, or teammates"]'), 'useful')
  assert.ok(card(mounted, 'One'))
  await enter(mounted.container.querySelector('input[aria-label="Search skills, topics, or teammates"]'), 'no such skill')
  assert.ok(!card(mounted, 'One'), 'the search hides the card')
  assert.equal(loaded.calls.rest.length, reads, 'search filters the listing it already has')
  await enter(mounted.container.querySelector('input[aria-label="Search skills, topics, or teammates"]'), 'useful')
  await openSheet(mounted, 'One')
  assert.match(sheet(mounted).textContent, /Version history1 version/)

  await click(button(mounted, 'Install skill'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/review').length, 1)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/confirm').length, 1)
  assert.equal(button(mounted, 'Confirm install'), undefined)
  assert.equal(loaded.calls.notify.at(-1)?.kind, 'success')
  assert.equal(loaded.calls.rest.some(([path]) => path.startsWith('/views/') && path !== '/views'), false, 'must not DELETE an old view through a newly routed ctx.rest')
  await mounted.cleanup()
})

test('team page offers Reinstall for a skill removed outside Wisdom through the same review', async () => {
  const removed = { state: 'removed', text: 'Removed from this computer', installed_version: 1, latest_version: 2 }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ installation_status: removed }))
    if (path === '/install/review') {
      assert.deepEqual(structuredClone(options.body), { view_id: 'view-remote-a-A', reference: 'skill-1', accept_warnings: false })
      return installReview()
    }
    if (path === '/install/confirm') return { installed: true, skill_id: 'skill-1', version: 2 }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)

  assert.doesNotMatch(card(mounted, 'One').textContent, /Unavailable|Update v/)
  assert.ok(!button(mounted, 'Install'), 'no Install button')
  await click(button(mounted, 'Reinstall'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/review').length, 1)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/confirm').length, 1)
  assert.equal(loaded.calls.notify.at(-1)?.kind, 'success')
  await mounted.cleanup()
})

test('unknown required install review fields fail closed', async () => {
  const loaded = await loadPlugin((path, options, owner) => path === '/install/review'
    ? { receipt: 'looks-real', skill_id: 'skill-1', version: 2, allowed: true }
    : baseHandler(path, options, owner))
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Install'))
  assert.match(mounted.container.textContent, /confirmation blocked/)
  assert.match(mounted.container.textContent, /We could not check whether this skill will work here/)
  assert.equal(reviewInstallButton(mounted).disabled, true)
  await mounted.cleanup()
})

test('a review for the wrong skill stays blocked in the original sheet', async t => {
  const loaded = await loadPlugin((path, options, owner) => path === '/install/review'
    ? installReview({ skill_id: 'other-skill' })
    : baseHandler(path, options, owner))
  const mounted = await renderPage(loaded)
  t.after(mounted.cleanup)
  await click(button(mounted, 'Install'))
  assert.match(sheet(mounted).textContent, /This skill version is unavailable/)
  assert.equal(reviewInstallButton(mounted).disabled, true)
  assert.equal(loaded.calls.rest.some(([path]) => path === '/install/confirm'), false)
})

test('install collects exact warning and partial acknowledgements before confirmation', async () => {
  const finding = { severity: 'medium', category: 'network', path: 'SKILL.md', line: 7, message: 'Review host.' }
  let reviewCount = 0
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review') {
      reviewCount += 1
      assert.equal(options.body.accept_warnings, reviewCount === 2)
      return installReview({
        receipt: reviewCount === 1 ? 'install-before-acks' : 'install-after-acks',
        compatibility: { outcome: 'compatible_after_setup', satisfied: [], setup_actions: ['Run a separate setup review'], limitations: ['Requires setup before use'], blocked: [] },
        local_scan: { allowed: reviewCount === 2, available: true, verdict: 'warning_required', findings: [finding] },
        policy: {
          requested_update_mode: null, requires_explicit_confirmation: true,
          scan_requires_confirmation: true,
          warning_acceptance: { accepted: reviewCount === 2 },
          compatibility_requires_confirmation: true
        },
        allowed: reviewCount === 2,
        permitted_actions: reviewCount === 2 ? ['confirm_install', 'recheck'] : ['recheck']
      })
    }
    if (path === '/install/confirm') {
      assert.deepEqual(structuredClone(options.body), {
        view_id: 'view-remote-a-A', receipt: 'install-after-acks', accept_partial: true
      })
      return { installed: true, skill_id: 'skill-1', version: 2 }
    }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Install'))
  assert.match(mounted.container.textContent, /Requires setup before use/)
  assert.match(mounted.container.textContent, /Review host/)
  assert.equal(reviewInstallButton(mounted).disabled, true)
  await click(mounted.container.querySelector('[role="checkbox"][aria-label="Acknowledge install scanner warnings"]'))
  await click(mounted.container.querySelector('[role="checkbox"][aria-label="Accept install partial compatibility"]'))
  await click(button(mounted, 'Continue review'))
  assert.doesNotMatch(mounted.container.textContent, /install-after-acks/)
  assert.equal(reviewInstallButton(mounted).disabled, false)
  await click(reviewInstallButton(mounted))
  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ One installed')
  await mounted.cleanup()
})

test('update re-review binds warning partial sensitive and preservation acknowledgements', async () => {
  const finding = { severity: 'medium', category: 'network', path: 'SKILL.md', line: 9, message: 'Review update host.' }
  let reviews = 0
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ installation_status: installedStatus(1, 2) }))
    if (path === '/update/review') {
      reviews += 1
      assert.equal(options.body.preserve_modified, true)
      assert.equal(options.body.accept_sensitive, reviews === 2)
      assert.equal(options.body.accept_partial, reviews === 2)
      assert.equal(options.body.accept_warnings, reviews === 2)
      return updateReview({
        receipt: reviews === 1 ? 'update-before-acks' : 'update-after-acks',
        compatibility: { outcome: 'partial', satisfied: [], setup_actions: [], limitations: ['Limited platform support'], blocked: [] },
        local_scan: { allowed: reviews === 2, available: true, findings: [finding] },
        policy: {
          requested_update_mode: 'MANUAL', requires_explicit_confirmation: true,
          scan_requires_confirmation: true,
          warning_acceptance: { accepted: reviews === 2 },
          compatibility_requires_confirmation: true, manual_only: true,
          accepted_sensitive: reviews === 2, accepted_partial: reviews === 2,
          accepted_warnings: reviews === 2, accepted_modified_preservation: true
        },
        allowed: reviews === 2,
        permitted_actions: reviews === 2 ? ['confirm_update', 'recheck'] : ['recheck']
      })
    }
    if (path === '/update/confirm') {
      assert.equal(options.body.receipt, 'update-after-acks')
      return { updated: true, skill_id: 'skill-1', version: 2 }
    }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Update v2'))
  assert.equal(reviews, 1)
  assert.match(mounted.container.textContent, /new network destinations/)
  assert.match(mounted.container.textContent, /Review update host/)
  assert.match(mounted.container.textContent, /edited copy will be kept in the Hermes skill archive/)
  assert.equal(button(mounted, 'Acknowledge and update').disabled, true)
  await click(mounted.container.querySelector('[role="checkbox"][aria-label="Acknowledge update scanner warnings"]'))
  await click(mounted.container.querySelector('[role="checkbox"][aria-label="Accept update partial compatibility"]'))
  await click(mounted.container.querySelector('[role="checkbox"][aria-label="Accept update sensitive capability expansion"]'))
  await click(button(mounted, 'Continue review'))
  assert.doesNotMatch(mounted.container.textContent, /update-after-acks/)
  assert.equal(button(mounted, 'Acknowledge and update').disabled, false)
  await click(button(mounted, 'Acknowledge and update'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/update/confirm').length, 1)
  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ One updated')
  await mounted.cleanup()
})

test('uninstall requires the exact installed snapshot and confirms its review id', async () => {
  const installation = { skill_id: 'skill-1', slug: 'one', version: 1, content_hash: hash('0'), target_path: '/tmp/managed/one' }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ latest_version: 1, installation_status: installedStatus(1, 1) }))
    if (path === '/uninstall/review') {
      assert.deepEqual(structuredClone(options.body), { view_id: 'view-remote-a-A', skill_id: 'skill-1' })
      return { review_id: 'uninstall-review', installation }
    }
    if (path === '/uninstall/confirm') {
      assert.deepEqual(structuredClone(options.body), { view_id: 'view-remote-a-A', review_id: 'uninstall-review' })
      return { uninstalled: true, skill_id: 'skill-1' }
    }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Installed'))
  await click(button(mounted, 'Uninstall'))
  assert.equal(loaded.calls.rest.some(([path]) => path === '/uninstall/confirm'), false)
  assert.match(sheet(mounted).textContent, /Installed copy to remove/)
  assert.doesNotMatch(mounted.container.textContent, new RegExp(hash('0')))
  await click(button(mounted, 'Remove'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/uninstall/confirm').length, 1)
  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ One removed')
  await mounted.cleanup()
})

test('uninstall review says a skill removed outside Wisdom is already gone', async () => {
  // The listing still showed it installed; the files went away before the removal review.
  const installation = {
    skill_id: 'skill-1', slug: 'one', version: 1, state: 'removed', modified: false,
    removed_outside_wisdom: true, status_text: 'Removed from this computer outside Wisdom'
  }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ latest_version: 1, installation_status: installedStatus(1, 1) }))
    if (path === '/uninstall/review') return { review_id: 'uninstall-review', installation }
    if (path === '/uninstall/confirm') return { uninstalled: true, skill_id: 'skill-1', already_removed: true, recoverable_path: null }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Installed'))
  await click(button(mounted, 'Uninstall'))
  assert.match(sheet(mounted).textContent, /Already removed from this computer\. Remove takes it off your installed skills\./)
  await click(button(mounted, 'Remove'))
  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ One removed')
  await mounted.cleanup()
})

test('pending install outcome keeps operation identity and is never announced as installed', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review') return installReview()
    if (path === '/install/confirm') return { pending: true, operation_id: 'op-install-1', skill_id: 'skill-1', phase: 'local_ledger_committed', error: 'Gateway reconciliation is temporarily unavailable' }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Install'))
  assert.match(mounted.container.textContent, /op-install-1/)
  assert.match(mounted.container.textContent, /Check its status before trying again/)
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  await mounted.cleanup()
})

test('desktop success notifications use the reviewed human name for completed removal', async () => {
  const installation = { skill_id: 'skill-1', slug: 'friendly-helper', version: 1, content_hash: hash('0'), target_path: '/tmp/managed/friendly-helper' }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/team') return teamListing(teamRow({ slug: 'friendly-helper', latest_version: 1, installation_status: installedStatus(1, 1) }))
    if (path === '/uninstall/review') return { review_id: 'uninstall-review', installation }
    if (path === '/uninstall/confirm') return { uninstalled: true, skill_id: 'skill-1' }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)

  await click(button(mounted, 'Installed'))
  await click(button(mounted, 'Uninstall'))
  assert.match(sheet(mounted).textContent, /skillFriendly Helper/)
  await click(button(mounted, 'Remove'))

  assert.equal(loaded.calls.notify.at(-1)?.message, '✅ Friendly Helper removed')
  await mounted.cleanup()
})

for (const state of ['team_disabled', 'unavailable', 'signed_out']) test(`Wisdom access: ${state}`, async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return { ...bootstrap, status: { configured: false, state } }
    if (path === '/team') return teamListing()
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  assert.doesNotMatch(mounted.container.textContent, /enroll|disclosure/i)
  if (state === 'signed_out') {
    await click(button(mounted, 'Connect with Nous'))
    assert.deepEqual(loaded.calls.navigate, ['/settings?tab=providers&pview=accounts'])
  } else {
    assert.doesNotMatch(mounted.container.textContent, /Connect with Nous|login/)
    assert.match(mounted.container.textContent, state === 'team_disabled' ? /Your team does not have Team Skills enabled\./ : /unavailable/)
  }
  assert.ok(!loaded.calls.rest.some(([path]) => /^\/(enrollment|catalog|team)/.test(path)))
  await mounted.cleanup()
  loaded.dispose()
})

for (const [kind, diagnostic] of [
  ['packaging', 'Local package contains a blocked entry'],
  ['transport', 'The connection was interrupted']
]) {
  test(`${kind} preparation failure is accurate without a settings action or upload`, async () => {
    const loaded = await loadPlugin((path, options, owner) => {
      if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
      if (path === '/bootstrap') return bootstrap
      if (path === '/team') return teamListing()
      if (path === '/drafts/prepare') throw new Error(diagnostic)
      throw new Error(`unexpected ${path}`)
    })
    const mounted = await renderPage(loaded)
    await click(button(mounted, 'Share skill'))
    await enter(mounted.container.querySelector('input[aria-label="Local skill name"]'), 'local-skill')
    await click(button(mounted, 'Prepare draft'))
    const notification = loaded.calls.notify.at(-1)
    assert.equal(notification?.message, 'Share preparation failed — nothing was uploaded or shared')
    assert.equal(notification?.detail, diagnostic)
    assert.equal(notification?.action, undefined)
    assert.equal(loaded.calls.rest.some(([path]) => path.startsWith('/publication/')), false)
    await mounted.cleanup()
  })
}

test('publication inspects full bytes, renders checks/hashes/author copy, and reports moderated outcome accurately', async () => {
  const files = [
    { path: 'SKILL.md', content_utf8: '# Exact reviewed bytes' },
    { path: 'skill.manifest.json', content_utf8: '{"name":"local-skill"}' },
    { path: 'assets/logo.bin', content_base64: 'AAH/' }
  ]
  const hashes = { content: hash('3'), author_description: hash('4'), package_manifest: hash('5') }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return bootstrap
    if (path === '/team') return teamListing()
    if (path === '/drafts/prepare') return { draft_id: 'local:1', skill_id: 'local-skill', files: [{ path: 'SKILL.md' }] }
    if (path === '/drafts/local%3A1?view_id=view-remote-a-A') return { draft_id: 'local:1', author_description: 'Exact author copy for teammates.', files, expected_hashes: hashes }
    if (path === '/drafts/local%3A1/review') return { draft_id: 'local:1', drafted_description: 'Exact author copy for teammates.', files, hashes, local_scan: { allowed: true, findings: [] }, security_check: { upload_allowed: true, local_status: 'pass', findings: [] }, professionalism_check: { state: 'unavailable' } }
    if (path === '/publication/review') return {
      receipt: 'publication-receipt', category: 'product-design', draft_id: 'local:1', skill_id: 'local-skill', hashes,
      description: 'Exact author copy for teammates.',
      copy_provenance_line: 'Description written by Hermes from your SKILL.md.',
      security_check: { upload_allowed: true, summary: 'Exact local security gate allows upload.', findings: [] },
      professionalism_check: { state: 'unavailable', summary: 'Optional model review unavailable.', findings: [] },
      local_scan: { allowed: true, summary: 'Host scan passed.', findings: [] },
      server_checks: { security_check: { status: 'advisory', verdict: 'advisory', summary: 'Gateway advisory.', findings: [{ severity: 'advisory', category: 'secret_assignment', path: 'SKILL.md', detail: 'Review Gateway finding.' }] } },
      warning_acceptance: { accepted: true },
      publication_mode: 'moderated', policy_version: 'policy-9', notice: 'Nothing has been uploaded.'
    }
    if (path === '/publication/confirm') return { operation_id: 'publication-op', state: 'done', publication_state: 'pending_moderation', remote_draft_id: 'remote-1' }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Share skill'))
  await enter(mounted.container.querySelector('input[aria-label="Local skill name"]'), 'local-skill')
  await click(button(mounted, 'Prepare draft'))
  assert.match(mounted.container.textContent, /Nothing has been uploaded/)
  const category = mounted.container.querySelector('input[aria-label="Shared category"]')
  assert.equal(category.value, '')
  await enter(category, 'Product Design')
  await click(button(mounted, 'Continue to sharing review'))
  assert.match(mounted.container.textContent, /Shared categoryproduct-design/)
  assert.match(mounted.container.textContent, /Exact author copy for teammates/)
  assert.match(mounted.container.textContent, /copy sourceDescription written by Hermes from your SKILL\.md\./)
  assert.match(mounted.container.textContent, /# Exact reviewed bytes/)
  assert.doesNotMatch(mounted.container.textContent, new RegExp(hash('3')))
  assert.match(mounted.container.textContent, /Local security: passed/)
  assert.match(mounted.container.textContent, /Gateway security scan/)
  assert.match(mounted.container.textContent, /Gateway: advisory/)
  assert.match(mounted.container.textContent, /Review Gateway finding/)
  assert.match(mounted.container.textContent, /Assessment: unavailable/)
  assert.match(mounted.container.textContent, /Moderated: confirmation submits for team moderation/)
  assert.equal(mounted.container.querySelector('a[download="logo.bin"]').getAttribute('href'), 'data:application/octet-stream;base64,AAH/')
  assert.equal(button(mounted, 'Share this exact reviewed package').disabled, false)
  await click(button(mounted, 'Share this exact reviewed package'))
  assert.equal(loaded.calls.notify.at(-1)?.message, 'local-skill submitted for team review')
  await mounted.cleanup()
})

for (const linked of [true, false]) {
  test(`publication compares hashes semantically and shows enrollment outcome (managed=${linked})`, async () => {
    const detail = 'Published successfully, but the original source is not linked to this version locally. Recover with: hermes wisdom publication enroll local-skill'
    const expectedHashes = {
      content: hash('3'),
      author_description: hash('4'),
      package_manifest: hash('5')
    }
    const reviewedHashes = {
      package_manifest: hash('5'),
      content: hash('3'),
      author_description: hash('4')
    }
    const files = [{ path: 'SKILL.md', content_utf8: '# Exact reviewed bytes' }]
    const loaded = await loadPlugin((path, options, owner) => {
      if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
      if (path === '/bootstrap') return bootstrap
      if (path === '/team') return teamListing()
      if (path === '/drafts/prepare') return { draft_id: 'local:ordered', skill_id: 'local-skill' }
      if (path === '/drafts/local%3Aordered?view_id=view-remote-a-A') return {
        author_description: 'Exact author copy.', files, expected_hashes: expectedHashes
      }
      if (path === '/drafts/local%3Aordered/review') return { drafted_description: 'Exact author copy.', files, hashes: expectedHashes, local_scan: { allowed: true, findings: [] }, security_check: { upload_allowed: true, local_status: 'pass', findings: [] }, professionalism_check: { state: 'unavailable' } }
      if (path === '/publication/review') return {
        receipt: 'publication-receipt', draft_id: 'local:ordered', skill_id: 'local-skill',
        hashes: reviewedHashes, description: 'Exact author copy.', files,
        security_check: { upload_allowed: true, summary: 'Allowed.', findings: [] },
        professionalism_check: { state: 'unavailable', summary: 'Unavailable.', findings: [] },
        local_scan: { allowed: true, summary: 'Passed.', findings: [] },
        publication_mode: 'open', policy_version: 'policy-1'
      }
      if (path === '/publication/confirm') return {
        operation_id: 'publication-op', state: 'done', publication_state: 'published',
        managed_enrollment: { state: linked ? 'managed' : 'not_linked' },
        ...(linked ? {} : { detail })
      }
      throw new Error(`unexpected ${path}`)
    })
    const mounted = await renderPage(loaded)
    await click(button(mounted, 'Share skill'))
    await enter(mounted.container.querySelector('input[aria-label="Local skill name"]'), 'local-skill')
    await click(button(mounted, 'Prepare draft'))
    await click(button(mounted, 'Continue to sharing review'))

    assert.match(mounted.container.textContent, /ready to confirm/)
    assert.equal(button(mounted, 'Share this exact reviewed package').disabled, false)
    await click(button(mounted, 'Share this exact reviewed package'))
    if (linked) {
      assert.equal(loaded.calls.notify.at(-1)?.message, '✅ local-skill shared')
      assert.doesNotMatch(mounted.container.textContent, /Publication requires attention/)
    } else {
      assert.equal(loaded.calls.notify.length, 0)
      assert.match(mounted.container.textContent, /Publication requires attention for local-skill/)
      assert.ok(mounted.container.textContent.includes(detail))
      assert.doesNotMatch(mounted.container.textContent, /did not report a completed successful outcome/)
    }
    assert.equal(loaded.calls.rest.filter(([path]) => path === '/publication/confirm').length, 1)
    await mounted.cleanup()
  })
}

test('publication without an explicit security upload gate fails closed', async () => {
  const hashes = { content: hash('3'), author_description: hash('4'), package_manifest: hash('5') }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return bootstrap
    if (path === '/team') return teamListing()
    if (path === '/drafts/prepare') return { draft_id: 'local:1', skill_id: 'local-skill' }
    if (path === '/drafts/local%3A1?view_id=view-remote-a-A') return { author_description: 'Copy', files: [{ path: 'SKILL.md', content_utf8: '# bytes' }], expected_hashes: hashes }
    if (path === '/drafts/local%3A1/review') return { drafted_description: 'Copy', files: [{ path: 'SKILL.md', content_utf8: '# bytes' }], hashes, local_scan: { allowed: true, findings: [] }, security_check: { upload_allowed: true, local_status: 'pass', findings: [] }, professionalism_check: { state: 'unavailable' } }
    if (path === '/publication/review') return { receipt: 'publication-receipt', draft_id: 'local:1', skill_id: 'local-skill', hashes, description: 'Copy', files: [], security_check: { summary: 'Scanner unavailable.' }, professionalism_check: { state: 'unavailable' }, publication_mode: 'open', policy_version: 'p1' }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Share skill'))
  await enter(mounted.container.querySelector('input[aria-label="Local skill name"]'), 'local-skill')
  await click(button(mounted, 'Prepare draft'))
  await click(button(mounted, 'Continue to sharing review'))
  assert.match(mounted.container.textContent, /This skill is not cleared for sharing/)
  assert.equal(button(mounted, 'Share this exact reviewed package').disabled, true)
  await mounted.cleanup()
})

test('contribution review exposes complete files and warnings before a separate final Share', async () => {
  const longContent = `${'x'.repeat(20000)}LONG-FILE-END`
  const hashes = { content: hash('6'), author_description: hash('7'), package_manifest: hash('8') }
  const finding = { severity: 'medium', category: 'network', path: 'references/long.md', line: 42, message: 'Review this outbound host.' }
  const inspected = {
    draft_id: 'local:warning', skill_id: 'local-skill',
    author_description: 'Exact teammate description.', expected_hashes: hashes,
    files: [{ path: 'SKILL.md', content_utf8: '# Skill' }, { path: 'references/long.md', content_utf8: longContent }],
    local_scan: { allowed: false, verdict: 'warning_required', findings: [finding] },
    security_check: { local_status: 'warning_required', summary: 'Warnings require acknowledgement.', findings: [finding] }
  }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return bootstrap
    if (path === '/team') return teamListing()
    if (path === '/drafts/prepare') return { draft_id: 'local:warning', skill_id: 'local-skill' }
    if (path === '/drafts/local%3Awarning?view_id=view-remote-a-A') return inspected
    if (path === '/drafts/local%3Awarning/review') return { ...inspected, drafted_description: inspected.author_description, hashes, professionalism_check: { state: 'unavailable' } }
    if (path === '/publication/review') {
      assert.equal(options.body.accept_warnings, true)
      return {
        receipt: 'publication-warning-receipt', draft_id: 'local:warning', skill_id: 'local-skill', hashes,
        description: inspected.author_description,
        security_check: { upload_allowed: true, local_status: 'warning_accepted', summary: 'Exact warnings acknowledged.', findings: [finding] },
        professionalism_check: { state: 'unavailable', summary: 'Optional model review unavailable.', findings: [] },
        local_scan: inspected.local_scan, publication_mode: 'open', policy_version: 'policy-10'
      }
    }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Share skill'))
  await enter(mounted.container.querySelector('input[aria-label="Local skill name"]'), 'local-skill')
  await click(button(mounted, 'Prepare draft'))
  assert.ok(button(mounted, 'Review and edit exact files'))
  assert.ok(button(mounted, 'Continue to sharing review'))
  assert.ok(button(mounted, 'Keep draft and exit'))

  await click(button(mounted, 'Review and edit exact files'))
  assert.match(mounted.container.textContent, /Review this outbound host/)
  assert.match(mounted.container.textContent, /medium · network · references\/long\.md:42/)
  assert.match(mounted.container.textContent, /references\/long\.md/)
  assert.match(mounted.container.textContent, /LONG-FILE-END/)
  const continueButton = button(mounted, 'Continue to sharing review')
  assert.equal(continueButton.disabled, true)
  const warningAck = mounted.container.querySelector('[role="checkbox"][aria-label="Acknowledge displayed scanner warnings for this exact package"]')
  await click(warningAck)
  assert.equal(continueButton.disabled, false)
  await click(continueButton)
  assert.ok(button(mounted, 'Share this exact reviewed package'))
  assert.ok(button(mounted, 'Keep draft; do not share'))
  assert.equal(loaded.calls.rest.some(([path]) => path === '/publication/confirm'), false)
  await click(button(mounted, 'Keep draft; do not share'))
  assert.match(mounted.container.textContent, /Draft kept/)
  assert.equal(loaded.calls.rest.some(([path]) => path === '/publication/confirm'), false)
  await mounted.cleanup()
})

test('changed scanner warning provenance requires a fresh acknowledgement', async t => {
  const hashes = { content: hash('6'), author_description: hash('7'), package_manifest: hash('8') }
  const initialFinding = { severity: 'advisory', category: 'network', path: 'SKILL.md', line: 4, detail: 'Review host A.' }
  const changedFinding = { ...initialFinding, detail: 'Review host B.' }
  const inspected = {
    draft_id: 'local:changed-warning', author_description: 'Copy', expected_hashes: hashes,
    files: [{ path: 'SKILL.md', content_utf8: '# Skill' }],
    local_scan: { allowed: false, findings: [initialFinding] },
    security_check: { local_status: 'warning_required', findings: [initialFinding] }
  }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return bootstrap
    if (path === '/team') return teamListing()
    if (path === '/drafts/prepare') return { draft_id: 'local:changed-warning', skill_id: 'local-skill' }
    if (path === '/drafts/local%3Achanged-warning?view_id=view-remote-a-A') return inspected
    if (path === '/drafts/local%3Achanged-warning/review') return { ...inspected, drafted_description: inspected.author_description, hashes, professionalism_check: { state: 'unavailable' } }
    if (path === '/publication/review') return {
      receipt: 'changed-warning-receipt', draft_id: inspected.draft_id, skill_id: 'local-skill', hashes,
      description: 'Copy', local_scan: { allowed: false, findings: [changedFinding] },
      security_check: { upload_allowed: true, local_status: 'warning_accepted', findings: [changedFinding] },
      professionalism_check: { state: 'unavailable' }, publication_mode: 'open', policy_version: 'p1'
    }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())
  await click(button(mounted, 'Share skill'))
  await enter(mounted.container.querySelector('input[aria-label="Local skill name"]'), 'local-skill')
  await click(button(mounted, 'Prepare draft'))
  await click(button(mounted, 'Review and edit exact files'))
  await click(mounted.container.querySelector('[role="checkbox"][aria-label="Acknowledge displayed scanner warnings for this exact package"]'))
  await click(button(mounted, 'Continue to sharing review'))

  assert.equal(mounted.container.querySelector('aside[aria-label="Exact action review"]'), null)
  assert.match(loaded.calls.notify.at(-1)?.detail || '', /scanner findings changed/i)
})

test('prepared editor saves and re-reviews exact add remove rename text and opaque files', async t => {
  const oldHashes = { content: hash('1'), author_description: hash('2'), package_manifest: hash('3') }
  const newHashes = { content: hash('4'), author_description: hash('5'), package_manifest: hash('6') }
  const inspected = {
    draft_id: 'local:edit', author_description: 'Before', expected_hashes: oldHashes,
    files: [
      { path: 'SKILL.md', content_utf8: '# Before\n' },
      { path: 'references/remove.md', content_utf8: 'remove me\n' },
      { path: 'assets/logo.bin', content_base64: 'AAH/' }
    ]
  }
  const reviewed = {
    draft_id: 'local:edit', drafted_description: 'After', hashes: newHashes,
    files: [
      { path: 'SKILL.md', mode: 'file', content_utf8: '# After\n' },
      { path: 'assets/renamed.bin', mode: 'file', content_base64: 'AAH/' },
      { path: 'references/new.md', mode: 'file', content_utf8: 'new file\n' }
    ],
    local_scan: { allowed: true, findings: [] },
    security_check: { upload_allowed: true, local_status: 'pass', findings: [] },
    professionalism_check: { state: 'unavailable', findings: [] }
  }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return bootstrap
    if (path === '/team') return teamListing()
    if (path.startsWith('/candidates?')) return { candidates: [{ event_id: 'candidate-1', skill_name: 'another-skill' }] }
    if (path === '/drafts/prepare') return { draft_id: 'local:edit', skill_id: 'local-skill' }
    if (path === '/drafts/local%3Aedit?view_id=view-remote-a-A') return inspected
    if (path === '/drafts/local%3Aedit/review') {
      const hashes = structuredClone(options.body.reviewed_hashes)
      assert.deepEqual(hashes, hashes.content === oldHashes.content ? oldHashes : newHashes)
      return hashes.content === oldHashes.content
        ? { ...reviewed, drafted_description: 'Before', hashes: oldHashes, files: inspected.files }
        : reviewed
    }
    if (path === '/drafts/local%3Aedit') {
      assert.equal(options.method, 'PUT')
      assert.equal(options.body.author_description, 'After')
      assert.deepEqual(structuredClone(options.body.expected_hashes), oldHashes)
      assert.deepEqual(structuredClone(options.body.files), [
        { path: 'SKILL.md', content_utf8: '# After\n' },
        { path: 'assets/renamed.bin', content_base64: 'AAH/' },
        { path: 'references/new.md', content_utf8: 'new file\n' }
      ])
      return reviewed
    }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Share skill'))
  await enter(mounted.container.querySelector('input[aria-label="Local skill name"]'), 'local-skill')
  await click(button(mounted, 'Prepare draft'))
  await click(button(mounted, 'Review and edit exact files'))

  t.after(() => mounted.cleanup())
  const opaqueExport = mounted.container.querySelector('a[download="logo.bin"]')
  assert.ok(opaqueExport)
  assert.equal(opaqueExport.getAttribute('href'), 'data:application/octet-stream;base64,AAH/')
  const draftExport = mounted.container.querySelector('a[download="wisdom-local-skill.json"]')
  const exportPayload = JSON.parse(decodeURIComponent(draftExport.getAttribute('href').split(',')[1]))
  assert.deepEqual(exportPayload, inspected)

  await enter(mounted.container.querySelector('textarea[aria-label="Author description"]'), 'Unsaved draft copy')
  assert.match(mounted.container.textContent, /Unsaved changes/)
  for (const label of ['Continue to sharing review', 'Keep draft and exit', 'Review and edit exact files', 'Prepare draft', 'Share']) {
    assert.equal(button(mounted, label).disabled, true, `${label} must not bypass unsaved edits`)
    await click(button(mounted, label))
  }
  assert.equal(loaded.calls.rest.some(([path]) => path === '/publication/review'), false)
  await click(button(mounted, 'Discard unsaved edits'))
  assert.equal(mounted.container.querySelector('textarea[aria-label="Author description"]').value, 'Before')
  assert.equal(button(mounted, 'Keep draft and exit').disabled, false)
  assert.doesNotMatch(mounted.container.textContent, /Unsaved changes/)

  await enter(mounted.container.querySelector('textarea[aria-label="Author description"]'), 'After')
  await enter(mounted.container.querySelector('textarea[aria-label="Content for SKILL.md"]'), '# After\n')
  await click(button(mounted, 'Remove references/remove.md'))
  await enter(mounted.container.querySelector('input[aria-label="Path for assets/logo.bin"]'), 'assets/renamed.bin')
  await click(button(mounted, 'Add text file'))
  await enter(mounted.container.querySelector('input[aria-label="Path for new file"]'), 'references/new.md')
  await enter(mounted.container.querySelector('textarea[aria-label="Content for new file"]'), 'new file\n')
  await click(button(mounted, 'Save and re-review'))

  assert.match(mounted.container.textContent, /Draft saved and re-reviewed/)
  assert.doesNotMatch(mounted.container.textContent, /Unsaved changes/)
  assert.equal(button(mounted, 'Continue to sharing review').disabled, false)
  assert.equal(button(mounted, 'Keep draft and exit').disabled, false)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/drafts/local%3Aedit').length, 1)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/drafts/local%3Aedit/review').length, 2)
  await mounted.cleanup()
})

test('hostile markup and control-like text stays inert in exact draft review', async () => {
  const hostile = '<img src=x onerror="globalThis.pwned=1"><script>globalThis.pwned=2</script>\u001b[31m'
  const hashes = { content: hash('a'), author_description: hash('b'), package_manifest: hash('c') }
  const inspected = {
    draft_id: 'local:hostile', author_description: hostile,
    files: [{ path: 'references/<hostile>.md', content_utf8: hostile }],
    expected_hashes: hashes
  }
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return bootstrap
    if (path === '/team') return teamListing()
    if (path === '/drafts/prepare') return { draft_id: 'local:hostile', skill_id: 'local-skill' }
    if (path === '/drafts/local%3Ahostile?view_id=view-remote-a-A') return inspected
    if (path === '/drafts/local%3Ahostile/review') return {
      ...inspected, drafted_description: hostile, hashes,
      local_scan: { allowed: true, findings: [] },
      security_check: { upload_allowed: true, local_status: 'pass', findings: [] },
      professionalism_check: { state: 'unavailable' }
    }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Share skill'))
  await enter(mounted.container.querySelector('input[aria-label="Local skill name"]'), 'local-skill')
  await click(button(mounted, 'Prepare draft'))
  await click(button(mounted, 'Review and edit exact files'))

  assert.match(mounted.container.textContent, /<img src=x onerror=/)
  assert.equal(mounted.container.querySelector('img'), null)
  assert.equal(mounted.container.querySelector('script'), null)
  assert.equal(globalThis.pwned, undefined)
  await mounted.cleanup()
})

test('manual sharing release hides Settings and never requests sharing suggestions', async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return bootstrap
    if (path === '/team') return teamListing()
    if (path.startsWith('/drafts?')) return { drafts: [] }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  t.after(mounted.cleanup)
  assert.equal(button(mounted, 'Settings'), undefined)
  await click(button(mounted, 'Share skill'))
  assert.ok(button(mounted, 'Share'))
  assert.doesNotMatch(mounted.container.textContent, /Worth sharing|Sharing suggestions/)
  assert.ok(!loaded.calls.rest.some(([path]) => path.startsWith('/candidates') || path.startsWith('/settings')))
})

test('Settings keeps simple notification controls without an Activity diagnostics tab', async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return fullBootstrap
    if (path === '/team') return teamListing()
    if (path === '/settings?view_id=view-remote-a-A') return {
      delivery_mode: 'agent', mode_writable: true,
      mode_meanings: {
        agent: 'Eligible recommendations may be assessed and delivered.',
        fixed: 'Assessment and proactive delivery are off; manual review remains.'
      },
      gateway_status: 'available',
      gateway_mute: { org_id: 'org-1', muted: false, revision: 7 },
      mute_control: { org_id: 'org-1', muted: false, revision: 7 }
    }
    if (path === '/settings/mute') {
      assert.deepEqual(structuredClone(options.body), {
        view_id: 'view-remote-a-A', control_id: '7', duration: '1_week'
      })
      return { org_id: 'org-1', muted: true, duration: '1_week', muted_until: '2030-01-08T00:00:00Z', revision: 8 }
    }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  t.after(mounted.cleanup)
  assert.equal(button(mounted, 'Activity'), undefined)
  assert.doesNotMatch(mounted.container.textContent, /Assessments|Unresolved operations/)
  await click(button(mounted, 'Settings'))
  assert.match(mounted.container.textContent, /Recommendations/)
  assert.ok(button(mounted, 'On'))
  assert.ok(button(mounted, 'Off'))
  assert.match(mounted.container.textContent, /for you, not your teammates/i)
  assert.doesNotMatch(mounted.container.textContent, /everyone|organization-wide/i)
  await click(button(mounted, 'Mute for 1 week'))
  assert.ok(loaded.calls.rest.some(([path]) => path === '/settings/mute'))
})

test('Contribute lists share candidates and persists Not now through the backend', async t => {
  let candidates = [
    { event_id: 'candidate-1', skill_name: 'incident-helper', qualification: 'high_usage', local_reasons: { consecutive_business_days: 5 } },
    { event_id: 'candidate-2', skill_name: 'release-helper', qualification: 'refinement', local_reasons: { meaningful_refinements: 3, stable_days: 14 } }
  ]
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap') return fullBootstrap
    if (path === '/team') return teamListing()
    if (path === '/candidates?view_id=view-remote-a-A') return { candidates }
    if (path === '/candidates/candidate-1/prepare') {
      assert.deepEqual(structuredClone(options.body), { view_id: 'view-remote-a-A' })
      return { draft_id: 'local:candidate-1', skill_id: 'incident-helper' }
    }
    if (path === '/candidates/candidate-2/not-now') {
      assert.deepEqual(structuredClone(options.body), { view_id: 'view-remote-a-A' })
      candidates = candidates.filter(item => item.event_id !== 'candidate-2')
      return { deferred: true, event_id: 'candidate-2' }
    }
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  t.after(mounted.cleanup)
  await click(button(mounted, 'Share skill'))

  assert.match(mounted.container.textContent, /Worth sharing with your team/)
  assert.match(mounted.container.textContent, /incident-helper/)
  assert.match(mounted.container.textContent, /used on 5 consecutive business days/)
  const candidateRows = [...mounted.container.querySelectorAll('[data-testid^="share-candidate-"]')]
  await click([...candidateRows[0].querySelectorAll('button')].find(item => item.textContent === 'Share'))
  assert.match(mounted.container.textContent, /Private draft/)
  assert.match(mounted.container.textContent, /Nothing has been uploaded/)
  assert.equal(loaded.calls.rest.some(([path]) => path === '/publication/confirm'), false)

  await click([...candidateRows[1].querySelectorAll('button')].find(item => item.textContent === 'Not now'))
  assert.ok(loaded.calls.rest.some(([path]) => path === '/candidates/candidate-2/not-now'))
  assert.doesNotMatch(mounted.container.textContent, /release-helper/)
})

test('pending actions remain visible in their own view after reopening', async t => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/bootstrap') return { ...bootstrap, status: { ...bootstrap.status, pending_operations: [
      { operation_id: 'op-install', kind: 'install', stage: 'prepared', skill_id: 'opaque-install-id' },
      { operation_id: 'op-share', kind: 'publication', phase: 'draft_submission_unknown', skill_id: 'opaque-share-id' }
    ] } }
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  t.after(() => mounted.cleanup())
  assert.match(mounted.container.textContent, /Install requires attention for Name unavailable/)
  assert.doesNotMatch(mounted.container.textContent, /op-share/)
  assert.match(mounted.container.textContent, /Check its status before trying again/)
  await click(button(mounted, 'Share skill'))
  assert.match(mounted.container.textContent, /Publication requires attention for Name unavailable/)
  assert.match(mounted.container.textContent, /hermes wisdom publication reopen op-share/)
  assert.match(mounted.container.textContent, /may finish publishing/i)
  assert.doesNotMatch(mounted.container.textContent, /op-install/)
  assert.ok([...mounted.container.querySelectorAll('h3')].every(node => !node.textContent.includes('opaque-')))
  await click(button(mounted, 'Back to Team Skills'))
  assert.match(mounted.container.textContent, /Install requires attention/)
  assert.doesNotMatch(mounted.container.textContent, /op-share/)
})

test('A-B-A profile changes suppress a late review and open a fresh generation', async () => {
  let resolveOld
  const oldReview = new Promise(resolve => { resolveOld = resolve })
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review' && owner.profile === 'A') return oldReview
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Install'))
  await act(async () => loaded.profile.set('B'))
  await settle()
  await act(async () => loaded.profile.set('A'))
  await settle()
  resolveOld(installReview({ receipt: 'stale-A-review' }))
  await settle()
  assert.doesNotMatch(mounted.container.textContent, /stale-A-review/)
  assert.equal(loaded.calls.rest.some(([path]) => path === '/install/confirm'), false)
  assert.ok(!sheet(mounted), 'the sheet is closed')
  assert.deepEqual(loaded.calls.rest.filter(([path]) => path === '/views').map(([, , owner]) => owner.profile), ['A', 'B', 'A'])
  assert.deepEqual(loaded.calls.rest.filter(([path]) => path === '/team').map(([, , owner]) => owner.profile), ['A', 'B', 'A'])
  await mounted.cleanup()
})

test('profile replacement clears an already-visible exceptional review', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review') return installReview({
      receipt: `review-${owner.profile}`, allowed: false, permitted_actions: ['recheck']
    })
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Install'))
  assert.match(mounted.container.textContent, /confirmation blocked/)
  assert.doesNotMatch(mounted.container.textContent, /review-A/)

  await act(async () => loaded.profile.set('B'))
  await settle()

  assert.doesNotMatch(mounted.container.textContent, /confirmation blocked/)
  assert.ok(!sheet(mounted), 'the sheet is closed')
  assert.ok(loaded.calls.rest.some(([path, , owner]) => path === '/team' && owner.profile === 'B'))
  assert.ok(card(mounted, 'One'))
  await mounted.cleanup()
})

test('connection replacement and reconnect suppress old results and require a new view', async () => {
  let resolveOld
  const oldReview = new Promise(resolve => { resolveOld = resolve })
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review' && owner.connectionId === 'remote-a') return oldReview
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Install'))
  await act(async () => loaded.connectionId.set('remote-b'))
  await settle()
  await act(async () => loaded.gateway.set('connecting'))
  await settle()
  assert.match(mounted.container.textContent, /Reconnect before opening a new review/)
  await act(async () => loaded.gateway.set('open'))
  await settle()
  resolveOld(installReview({ receipt: 'old-connection-review' }))
  await settle()
  assert.doesNotMatch(mounted.container.textContent, /old-connection-review/)
  assert.ok(loaded.calls.rest.some(([path, , owner]) => path === '/views' && owner.connectionId === 'remote-b'))
  await mounted.cleanup()
})

test('unmount and plugin disable suppress late errors and success notifications', async () => {
  let rejectReview
  const delayed = new Promise((_resolve, reject) => { rejectReview = reject })
  const loaded = await loadPlugin((path, options, owner) => path === '/install/review' ? delayed : baseHandler(path, options, owner))
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Install'))
  await mounted.cleanup()
  loaded.dispose()
  rejectReview(new Error('late network failure'))
  await settle()
  assert.deepEqual(loaded.calls.notify, [])
})

test('401 drops the old view and offers a fresh ownership recheck', async () => {
  let rejected = true
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views') return { view_id: `view-${owner.connectionId}-${owner.profile}` }
    if (path === '/bootstrap' && rejected) throw Object.assign(new Error('401 owner changed'), { status: 401 })
    if (path === '/bootstrap') return bootstrap
    if (path === '/team') return teamListing()
    throw new Error(`unexpected ${path}`)
  })
  const mounted = await renderPage(loaded)
  assert.match(mounted.container.textContent, /Ownership must be rechecked/)
  assert.match(mounted.container.textContent, /Cached data was dropped/)
  rejected = false
  await click(button(mounted, 'Reload with a fresh review'))
  assert.match(mounted.container.textContent, /No Team Skills yet/)
  assert.ok(loaded.calls.rest.filter(([path]) => path === '/views').length >= 2)
  await mounted.cleanup()
})

test('page Retry refetches only failed bootstrap data, not a fresh view or effect', async () => {
  let failing = true
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/bootstrap' && failing) throw transient()
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  assert.match(mounted.container.textContent, /Team Skills is temporarily unavailable\./)
  assert.doesNotMatch(mounted.container.textContent, /upstream credentials|Reload with a fresh review/)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/bootstrap').length, 1)
  failing = false
  await click(button(mounted, 'Retry'))
  assert.match(mounted.container.textContent, /Useful skill/)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/bootstrap').length, 2)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/views').length, 1)
  assert.equal(loaded.calls.rest.some(([, options]) => ['PATCH', 'PUT', 'DELETE'].includes(options.method) || options.method === 'POST' && options.body), false)
  await mounted.cleanup()
})

test('slash catalog Retry refetches read-only catalog and never invokes install', async () => {
  let failing = true
  const loaded = await loadPlugin((path, options, owner) => {
    if (path.startsWith('/catalog?') && failing) throw transient()
    return baseHandler(path, options, owner)
  })
  const mounted = await renderComposerContribution(loaded)
  await submitComposer(loaded, { text: '/wisdom browse helper' })
  assert.match(mounted.container.textContent, /Team Skills is temporarily unavailable\./)
  assert.equal(button(mounted, 'Install'), undefined)
  failing = false
  await click(button(mounted, 'Retry'))
  assert.match(mounted.container.textContent, /Useful skill/)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/catalog?q=helper').length, 2)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/views').length, 1)
  assert.equal(loaded.calls.rest.some(([path]) => path.includes('/install/')), false)
  await mounted.cleanup()
})

test('failed detail read hides approval and Retry only reads detail', async () => {
  let failing = true
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/catalog/skill-1' && failing) throw transient()
    return baseHandler(path, options, owner)
  })
  const mounted = await renderComposerContribution(loaded)
  await submitComposer(loaded, { text: '/wisdom show skill-1' })
  assert.equal(button(mounted, 'Install'), undefined)
  assert.match(mounted.container.textContent, /Team Skills is temporarily unavailable\./)
  failing = false
  await click(button(mounted, 'Retry'))
  assert.ok(button(mounted, 'Install'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/catalog/skill-1').length, 2)
  assert.equal(loaded.calls.rest.some(([path]) => path.includes('/install/')), false)
  await mounted.cleanup()
})

test('transient effect failure never replays an Install confirmation or offers read Retry', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/install/review') return installReview()
    if (path === '/install/confirm') throw transient()
    return baseHandler(path, options, owner)
  })
  const mounted = await renderPage(loaded)
  await click(button(mounted, 'Install'))
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/install/confirm').length, 1)
  assert.equal(button(mounted, 'Retry'), undefined)
  assert.equal(loaded.calls.notify.at(-1)?.message, 'Team Skills is temporarily unavailable.')
  assert.equal(loaded.calls.notify.at(-1)?.detail, 'Team Skills is temporarily unavailable.')
  assert.equal(loaded.calls.notify.some(item => item.kind === 'success'), false)
  await mounted.cleanup()
})

test('slash dialog retries failed view creation only while its origin remains current', async () => {
  let failing = true
  const loaded = await loadPlugin((path, options, owner) => {
    if (path === '/views' && failing) throw transient()
    return baseHandler(path, options, owner)
  })
  const mounted = await renderComposerContribution(loaded)
  await submitComposer(loaded, { text: '/wisdom' })
  assert.match(mounted.container.textContent, /Team Skills is temporarily unavailable\./)
  failing = false
  await click(button(mounted, 'Retry'))
  assert.match(mounted.container.textContent, /Useful skill/)
  assert.equal(loaded.calls.rest.filter(([path]) => path === '/views').length, 2)
  assert.equal(loaded.calls.rest.some(([path]) => path.includes('/install/')), false)
  await mounted.cleanup()
})

test('auth failure in slash catalog is not treated as transient Retry', async () => {
  const loaded = await loadPlugin((path, options, owner) => {
    if (path.startsWith('/catalog?')) throw Object.assign(new Error('401 owner changed'), { status: 401 })
    return baseHandler(path, options, owner)
  })
  const mounted = await renderComposerContribution(loaded)
  await submitComposer(loaded, { text: '/wisdom' })
  assert.match(mounted.container.textContent, /401 owner changed/)
  assert.ok(!button(mounted, 'Retry'), 'an owner-auth failure must not offer Retry')
  assert.equal(loaded.calls.rest.filter(([path]) => path.startsWith('/catalog?')).length, 1)
  await mounted.cleanup()
})

test('v0 Desktop offers no Portal draft review path anywhere in the plugin', async () => {
  const { readFile } = await import('node:fs/promises')
  const source = await readFile(new URL('../../desktop/plugin.js', import.meta.url), 'utf8')
  for (const forbidden of [/portal\.draft/i, /submit[_-]?private/i, /portal_review/i, /review\/edit in portal/i, /open in portal/i, /\/publication\/private/i]) {
    assert.equal(forbidden.test(source), false, `desktop/plugin.js must not reference ${forbidden}`)
  }
})

// The Desktop chat share card, on the same harness.
globalThis.__wisdomHarness = { React, QueryClient, QueryClientProvider, createRoot, act, settle, click, loadPlugin, baseHandler }
await import('./share-card.cases.mjs')
await import('./install-card.cases.mjs')
