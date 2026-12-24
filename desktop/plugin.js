import {
  Badge,
  Button,
  Checkbox,
  Codicon,
  COMPOSER_AREAS,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  EmptyState,
  host,
  Input,
  PALETTE_AREA,
  ROUTES_AREA,
  ScrollArea,
  Separator,
  SIDEBAR_NAV_AREA,
  Textarea,
  useMutation,
  useQuery,
  useQueryClient,
  useValue
} from '@hermes/plugin-sdk'
// Areas newer than the oldest supported Desktop are read from the namespace: a named import of
// an export the host lacks would stop the whole plugin from loading.
import * as pluginSdk from '@hermes/plugin-sdk'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'

const WISDOM_ROUTE = '/collective-wisdom'
const ROOT_KEY = ['collective-wisdom']
// Browser Back/Forward on the page: `host.navigate` writes the hash route, and the contributed
// route matches its exact path whatever the query. The query carries only the section and an
// opaque, in-memory selection entry, never a skill id, search text, view, receipt or draft.
const WISDOM_SECTIONS = new Set(['catalog', 'installed', 'contribute', 'settings'])
const routeSelections = new Map()
// The model writes `::wisdom-share{id="..."}` when the backend knows this plugin renders it.
const SHARE_DIRECTIVE = 'wisdom-share'
// `::wisdom-install{id="..."}`: the install suggestion card (install_suggest_card.py), same routes.
const INSTALL_DIRECTIVE = 'wisdom-install'
const SUGGESTION_ID = /^[A-Za-z0-9_-]{8,64}$/
const CHECK_IN_MS = 4 * 60 * 1000

const text = value => (value == null ? '' : String(value))
const label = item => {
  const givenName = text(item?.name).trim()
  if (givenName) return givenName
  const fallback = text(item?.skill_name || item?.slug).trim()
  return fallback && ![item?.id, item?.skill_id, item?.draft_id].includes(fallback) ? fallback : 'Name unavailable'
}
const versionOf = item =>
  item?.latest_version || item?.version || item?.latest_version_detail?.version?.version ||
  item?.latest_version_detail?.version || null
const requestBody = (viewId, fields = {}) => ({ view_id: viewId, ...fields })
const isObject = value => value != null && typeof value === 'object' && !Array.isArray(value)
const isPositiveInt = value => Number.isInteger(value) && value > 0
const isAuthError = error => error?.status === 401 || error?.statusCode === 401 || /\b401\b/.test(text(error?.message))
// Electron IPC may preserve only the HTTP error message, not statusCode.
const isUnavailable = error => error?.status === 503 || error?.statusCode === 503 || /\b503\b/.test(text(error?.message))
const UNAVAILABLE_MESSAGE = 'Collective Wisdom is temporarily unavailable.'
// errors.STALE_CONTROL_MESSAGE, the line Slack and Telegram show for a control no longer offered.
const STALE_CONTROL_MESSAGE = 'This control is no longer available. Run /wisdom share <skill> again.'
// The install card's stale line: the suggestion is gone, the team skill is still in the catalog.
const INSTALL_STALE_MESSAGE = 'This suggestion is no longer available. Team skills are in Wisdom.'
const CHOICE_FAILED = "Couldn't complete that. Please try again."

function ReadFailure({ error, onRetry, title }) {
  return jsxs('div', { className: 'space-y-3', children: [
    jsx(EmptyState, { title, description: isUnavailable(error) ? UNAVAILABLE_MESSAGE : text(error?.message || error) }),
    onRetry && !isAuthError(error) ? jsx(Button, { onClick: onRetry, type: 'button', variant: 'secondary', children: 'Retry' }) : null
  ] })
}

const slashDialog = {
  hosts: [],
  listeners: new Set(),
  revision: 0,
  value: null,
  emit() {
    this.revision += 1
    for (const listener of this.listeners) listener()
  },
  open(value) { this.value = value; this.emit() },
  close(id) {
    if (id == null || this.value?.id === id) {
      this.value = null
      this.emit()
    }
  },
  subscribe(listener) { this.listeners.add(listener); return () => this.listeners.delete(listener) },
  snapshot() { return this.revision }
}

function parseWisdomDiscovery(value) {
  const match = text(value).trim().match(/^\/wisdom(?:\s+(.*))?$/i)
  if (!match) return null
  const args = text(match[1]).trim()
  if (!args) return { query: '', skillId: null }
  if (/^list$/i.test(args)) return { query: '', skillId: null }
  const browse = args.match(/^browse(?:\s+(.+))?$/i)
  if (browse && !text(browse[1]).trim().startsWith('--')) return { query: text(browse[1]).trim(), skillId: null }
  const show = args.match(/^show\s+(\S+)$/i)
  if (show) return { query: '', skillId: show[1] }
  return null
}

function captureDialogOrigin() {
  const owner = host.state.focusedSessionOwner?.get?.() || null
  const active = {
    connectionId: text(host.state.connectionId?.get?.()),
    profile: text(host.state.profile?.get?.() || 'default')
  }
  const origin = {
    connectionId: text(owner?.connectionId),
    profile: text(owner?.profile),
    runtimeSessionId: host.state.focusedSessionId?.get?.() ?? null,
    storedSessionId: host.state.focusedStoredSessionId?.get?.() ?? null
  }
  const routable = Boolean(origin.connectionId && origin.profile &&
    origin.connectionId === active.connectionId && origin.profile === active.profile)
  return { active, origin, routable }
}

function dialogOriginIsCurrent(origin) {
  const owner = host.state.focusedSessionOwner?.get?.()
  return host.state.gateway?.get?.() === 'open' &&
    text(host.state.connectionId?.get?.()) === origin.connectionId &&
    text(host.state.profile?.get?.() || 'default') === origin.profile &&
    text(owner?.connectionId) === origin.connectionId && text(owner?.profile) === origin.profile &&
    (host.state.focusedSessionId?.get?.() ?? null) === origin.runtimeSessionId &&
    (host.state.focusedStoredSessionId?.get?.() ?? null) === origin.storedSessionId
}

function Section({ children, description, title }) {
  return jsxs('section', { className: 'space-y-3', children: [
    jsxs('div', { className: 'space-y-1', children: [
      jsx('h2', { className: 'text-sm font-semibold text-(--ui-text-primary)', children: title }),
      description ? jsx('p', { className: 'text-xs leading-5 text-(--ui-text-tertiary)', children: description }) : null
    ] }),
    children
  ] })
}

function KeyValue({ mono = false, name, value }) {
  if (value == null || value === '') return null
  return jsxs('div', { className: 'grid grid-cols-[9rem_minmax(0,1fr)] gap-2 text-xs', children: [
    jsx('span', { className: 'text-(--ui-text-quaternary)', children: name }),
    jsx('span', { className: `${mono ? 'break-all font-mono ' : ''}text-(--ui-text-secondary)`, children: text(value) })
  ] })
}

function StringList({ empty = 'None', items }) {
  const values = Array.isArray(items) ? items : []
  return values.length
    ? jsx('ul', { className: 'list-disc space-y-1 pl-5 text-xs text-(--ui-text-secondary)', children: values.map((item, index) =>
        jsx('li', { children: typeof item === 'string' ? item : text(item?.summary || item?.message || item?.path || 'Unspecified finding') }, `${index}-${text(item?.path || item)}`)
      ) })
    : jsx('p', { className: 'text-xs text-(--ui-text-quaternary)', children: empty })
}

function FindingList({ empty = 'No findings reported.', items }) {
  const values = Array.isArray(items) ? items : []
  return values.length
    ? jsx('ul', { className: 'list-disc space-y-1 pl-5 text-xs text-(--ui-text-secondary)', children: values.map((item, index) => {
        if (!isObject(item)) return jsx('li', { children: text(item) }, `${index}-${text(item)}`)
        const path = item.path || item.file
        const provenance = [item.severity, item.category, path && `${path}${item.line ? `:${item.line}` : ''}`].filter(Boolean).join(' · ')
        const message = text(item.message || item.summary || item.detail || item.description || 'Unspecified finding')
        return jsx('li', { children: provenance ? `${provenance} — ${message}` : message }, `${index}-${text(item.path || message)}`)
      }) })
    : jsx('p', { className: 'text-xs text-(--ui-text-quaternary)', children: empty })
}

function BoundedFindings({ items }) {
  const findings = Array.isArray(items) ? items : []
  const counts = findings.reduce((totals, finding) => {
    const level = String(finding?.severity || 'unspecified').toLowerCase()
    totals[level] = (totals[level] || 0) + 1
    return totals
  }, {})
  return jsxs('div', { className: 'space-y-1', children: [
    jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: `${findings.length} findings: ${Object.entries(counts).map(([level, count]) => `${count} ${level}`).join(', ')}` }),
    jsx(FindingList, { items: findings.slice(0, 3) }),
    findings.length > 3 ? jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: 'Showing the first three findings.' }) : null
  ] })
}

function CheckSummary({ check, title, authority = 'Check', compact = false }) {
  const value = isObject(check) ? check : null
  const decision = value?.upload_allowed ?? value?.allowed ?? value?.passed ?? null
  const status = decision === true ? 'passed' : decision === false ? 'blocked' : text(value?.status || value?.verdict || value?.state || 'unavailable')
  const findings = Array.isArray(value?.findings) ? value.findings : []
  return jsxs('section', { className: 'space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
    jsxs('div', { className: 'flex flex-wrap items-center justify-between gap-2', children: [
      jsx('h4', { className: 'text-xs font-semibold', children: title }),
      jsx(Badge, { children: `${authority}: ${status}` })
    ] }),
    jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: value?.summary || value?.verdict || value?.state || (value ? 'No summary supplied.' : 'The service did not supply this check.') }),
    findings.length ? jsx(compact ? BoundedFindings : FindingList, { items: findings }) : null
  ] })
}

// The professionalism review is optional. An unavailable or missing one is a placeholder, not a
// finding, so reviews leave it out; validation still requires the check where it is required.
// Mirrors professionalism.is_placeholder: any decision, finding or reported row stays visible.
function professionalismShown(check) {
  if (!isObject(check)) return false
  if ((check.upload_allowed ?? check.allowed ?? check.passed ?? null) !== null) return true
  if (Array.isArray(check.findings) && check.findings.length) return true
  const rows = Array.isArray(check.checks) ? check.checks : []
  if (rows.some(row => !isObject(row) || !['', 'unavailable'].includes(text(row.status)) || row.finding_count ||
    (Array.isArray(row.details) && row.details.length) || (Array.isArray(row.findings) && row.findings.length))) return true
  const status = text(check.status || check.state || check.verdict)
  return Boolean(status) && status !== 'unavailable'
}

// Publisher-supplied copy from the verified package: shown as inert, bounded text, never as a check.
const PUBLISHER_COPY_LIMIT = 320
function publisherCopy(...values) {
  const value = values.find(item => typeof item === 'string' && item.trim())
  if (!value) return null
  const trimmed = value.trim()
  return trimmed.length > PUBLISHER_COPY_LIMIT ? `${trimmed.slice(0, PUBLISHER_COPY_LIMIT)}…` : trimmed
}

function PublisherCopy({ review }) {
  const facts = isObject(review?.verified_facts) ? review.verified_facts : {}
  const does = publisherCopy(review?.editorial_description, review?.author_description)
  const helps = publisherCopy(review?.coworker_benefit, facts.coworker_benefit, review?.version_explanation)
  if (!does && !helps) return null
  return jsxs('section', { 'data-testid': 'wisdom-publisher-copy', className: 'space-y-1 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
    jsx('h4', { className: 'text-xs font-semibold', children: 'From the publisher (not a safety check)' }),
    jsx(KeyValue, { name: 'What it does', value: does }),
    jsx(KeyValue, { name: 'Why it may help', value: helps })
  ] })
}

function ProfessionalismSummary({ check, title, authority, compact = false }) {
  return professionalismShown(check) ? jsx(CheckSummary, { title, check, authority, compact }) : null
}

function Compatibility({ value }) {
  if (!isObject(value)) {
    return jsx(CheckSummary, { title: 'Compatibility', check: null, authority: 'Local evaluation' })
  }
  return jsxs('section', { className: 'space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
    jsxs('div', { className: 'flex flex-wrap items-center justify-between gap-2', children: [
      jsx('h4', { className: 'text-xs font-semibold', children: 'Compatibility' }),
      jsx(Badge, { children: value.outcome || 'unavailable' })
    ] }),
    jsx(KeyValue, { name: 'Works with', value: Array.isArray(value.satisfied) ? value.satisfied.join(', ') || 'No checks reported' : 'Unavailable' }),
    jsxs('div', { children: [jsx('div', { className: 'text-xs text-(--ui-text-quaternary)', children: 'Limitations' }), jsx(StringList, { items: value.limitations, empty: 'No limitations reported.' })] }),
    jsxs('div', { children: [jsx('div', { className: 'text-xs text-(--ui-text-quaternary)', children: 'Setup needing your attention' }), jsx(StringList, { items: value.setup_actions, empty: 'No additional setup reported.' })] }),
    jsxs('div', { children: [jsx('div', { className: 'text-xs text-(--ui-text-quaternary)', children: 'What prevents installation' }), jsx(StringList, { items: value.blocked, empty: 'Nothing reported.' })] }),
    ...(Array.isArray(value.notes) && value.notes.length ? [jsxs('div', { children: [jsx('div', { className: 'text-xs text-(--ui-text-quaternary)', children: 'Notes' }), jsx(StringList, { items: value.notes, empty: '' })] })] : [])
  ] })
}

function FileManifest({ files, showContent }) {
  const values = Array.isArray(files) ? files : []
  return jsx('ul', { className: 'space-y-2', children: values.map((file, index) =>
    jsxs('li', { className: 'space-y-1 rounded-[4px] border border-(--ui-stroke-secondary) p-2 text-xs', children: [
      jsx('div', { className: 'break-all font-mono', children: file?.path || file?.name || `file ${index + 1}` }),

      jsx(KeyValue, { name: 'size', value: Number.isInteger(file?.size) ? `${file.size} bytes` : null }),
      showContent
        ? file?.content_utf8 != null
          ? jsx('pre', { className: 'max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-[4px] border border-(--ui-stroke-secondary) p-2 text-xs', children: file.content_utf8 })
          : typeof file?.content_base64 === 'string'
            ? jsxs('div', { className: 'space-y-1', children: [
                jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: 'Opaque exact bytes are retained as inert base64; active preview is disabled.' }),
                jsx('a', { className: 'text-xs text-(--ui-accent)', download: text(file.path).split('/').at(-1) || 'opaque.bin', href: `data:application/octet-stream;base64,${file.content_base64}`, children: 'Export exact opaque bytes' })
              ] })
            : jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: 'Full file content unavailable — confirmation is blocked.' })
        : null
    ] }, file?.path || file?.name || index)
  ) })
}

function saveReadyFile(file) {
  const value = { path: text(file?.path), ...(file?.mode === 'exec' ? { mode: 'exec' } : {}) }
  if (typeof file?.content_utf8 === 'string') return { ...value, content_utf8: file.content_utf8 }
  return { ...value, content_base64: text(file?.content_base64) }
}

function dataHref(value) {
  return `data:application/json;charset=utf-8,${encodeURIComponent(JSON.stringify(value, null, 2))}`
}

function PreparedEditor({ draftId, draftName, editor, onChange, onSave, saving }) {
  const updateFile = (index, changes) => onChange({
    ...editor,
    files: editor.files.map((file, position) => position === index ? { ...file, ...changes } : file)
  })
  const removeFile = index => onChange({ ...editor, files: editor.files.filter((_file, position) => position !== index) })
  const exportName = `wisdom-${text(draftName).replace(/[^a-zA-Z0-9._-]+/g, '-')}.json`
  const exportPayload = {
    draft_id: draftId,
    author_description: editor.author_description,
    files: editor.files.map(saveReadyFile),
    expected_hashes: editor.expected_hashes
  }
  return jsxs('section', { className: 'space-y-3', children: [
    jsx('h4', { className: 'text-xs font-semibold', children: 'Edit complete private draft' }),
    jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: 'Saving replaces the complete draft file set. Rename paths directly, remove files deliberately, and add text files below. Opaque bytes remain inert base64 and can be exported exactly.' }),
    jsxs('label', { className: 'block space-y-1 text-xs', children: [
      jsx('span', { className: 'block text-(--ui-text-quaternary)', children: 'Author description' }),
      jsx(Textarea, { 'aria-label': 'Author description', className: 'min-h-20 w-full', onChange: event => onChange({ ...editor, author_description: event.target.value }), value: editor.author_description })
    ] }),
    jsx('a', { className: 'text-xs text-(--ui-accent)', download: exportName, href: dataHref(exportPayload), children: 'Export complete save-ready draft JSON' }),
    jsx('ul', { className: 'space-y-3', children: editor.files.map((file, index) => {
      const originalPath = file._label || file.path || 'new file'
      const opaque = typeof file.content_utf8 !== 'string'
      return jsxs('li', { className: 'space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
        jsx(Input, { 'aria-label': `Path for ${originalPath}`, onChange: event => updateFile(index, { path: event.target.value }), value: file.path }),
        opaque
          ? jsxs('div', { className: 'space-y-1', children: [
              jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: `Opaque bytes (${text(file.content_base64).length} base64 characters); active preview is disabled.` }),
              jsx('a', { className: 'text-xs text-(--ui-accent)', download: text(file.path).split('/').at(-1) || 'opaque.bin', href: `data:application/octet-stream;base64,${text(file.content_base64)}`, children: 'Export exact opaque bytes' })
            ] })
          : jsx(Textarea, { 'aria-label': `Content for ${originalPath}`, className: 'min-h-32 w-full font-mono text-xs', onChange: event => updateFile(index, { content_utf8: event.target.value }), value: file.content_utf8 }),
        jsxs('div', { className: 'flex flex-wrap items-center gap-2', children: [
          jsxs('label', { className: 'flex items-center gap-2 text-xs', children: [
            jsx(Checkbox, { 'aria-label': `Executable ${originalPath}`, checked: file.mode === 'exec', onCheckedChange: value => updateFile(index, { mode: value === true ? 'exec' : 'file' }) }),
            'Executable intent'
          ] }),
          jsx(Button, { onClick: () => removeFile(index), size: 'sm', type: 'button', variant: 'secondary', children: `Remove ${originalPath}` })
        ] })
      ] }, `${index}-${originalPath}`)
    }) }),
    jsxs('div', { className: 'flex flex-wrap gap-2', children: [
      jsx(Button, { onClick: () => onChange({ ...editor, files: [...editor.files, { _label: 'new file', path: '', mode: 'file', content_utf8: '' }] }), size: 'sm', type: 'button', variant: 'secondary', children: 'Add text file' }),
      jsx(Button, { disabled: saving || !editor.author_description.trim() || editor.files.some(file => !text(file.path).trim()), loading: saving, onClick: onSave, size: 'sm', type: 'button', children: 'Save and re-review' })
    ] })
  ] })
}

function scanGuard(value) {
  const scan = isObject(value?.local_scan) ? value.local_scan : value
  return isObject(scan?.guard) ? scan.guard : scan
}

function hasReviewableWarnings(value) {
  return value?.security_check?.local_status === 'warning_required' || scanGuard(value)?.allowed === false
}

function safeWarningFindings(value) {
  const findings = scanGuard(value)?.findings
  return Array.isArray(findings) ? findings.filter(item => isObject(item) &&
    ['severity', 'category', 'path', 'file', 'line', 'message', 'summary', 'detail', 'description', 'pattern_id'].some(key => item[key] != null && item[key] !== '')) : []
}

function warningIdentity(value) {
  return JSON.stringify(safeWarningFindings(value).map(item => ({
    severity: text(item.severity), category: text(item.category), path: text(item.path),
    line: Number.isInteger(item.line) ? item.line : null,
    message: text(item.message), summary: text(item.summary), detail: text(item.detail),
    file: text(item.file), description: text(item.description), pattern_id: text(item.pattern_id)
  })))
}

const draftInspect = (client, viewId, draftId) =>
  client.rest(`/drafts/${encodeURIComponent(draftId)}?view_id=${encodeURIComponent(viewId)}`)
const draftReview = (client, viewId, draftId, hashes) => client.rest(`/drafts/${encodeURIComponent(draftId)}/review`, {
  method: 'POST', body: requestBody(viewId, { reviewed_hashes: hashes })
})

// The exact share review of one private draft, shared by Contribute and the chat card: inspect
// its bytes, re-run the local checks, then freeze the publication review for those bytes.
// stopAtWarnings returns the exact local facts for the card's acknowledgement, without
// creating publication authority before the owner has seen those warnings.
async function sharingReview(client, viewId, draft, { warningAccepted = false, stopAtWarnings = false } = {}) {
  const inspected = await draftInspect(client, viewId, draft.draft_id)
  const localReview = await draftReview(client, viewId, draft.draft_id, inspected.expected_hashes)
  const warnings = hasReviewableWarnings(localReview)
  if (warnings && stopAtWarnings) return {
    ...localReview, files: inspected.files, hashes: inspected.expected_hashes,
    author_description: inspected.author_description, name: label(draft), warnings: true
  }
  if (warnings && !safeWarningFindings(localReview).length) {
    throw new Error('Draft kept: scanner warning details are unavailable; acknowledgement is blocked.')
  }
  if (warnings && !warningAccepted) {
    throw new Error('Acknowledge the displayed scanner warnings for this exact package before continuing.')
  }
  const reviewed = await client.rest('/publication/review', {
    method: 'POST',
    body: requestBody(viewId, { draft_id: draft.draft_id, accept_warnings: warnings && warningAccepted })
  })
  if (warnings && warningIdentity(localReview) !== warningIdentity(reviewed)) {
    throw new Error('The scanner findings changed during review. Inspect and acknowledge the updated exact warnings.')
  }
  const expected = inspected?.expected_hashes
  if (!isObject(expected) || !isObject(reviewed?.hashes) || !['content', 'author_description', 'package_manifest'].every(key => expected[key] === reviewed.hashes[key])) {
    throw new Error('Prepared bytes changed between inspection and publication review.')
  }
  return {
    ...reviewed,
    name: label(draft),
    author_description: inspected.author_description,
    drafted_description: inspected.author_description,
    files: inspected.files,
    operation: 'publication'
  }
}

// The line a completed share ends on (Contribute's toast, the chat card's outcome); null when
// the service did not report a clean published or submitted result.
function sharedMessage(result, name) {
  if (name === 'Name unavailable' || result?.state !== 'done' || !['published', 'pending_moderation'].includes(result?.publication_state) ||
    result?.managed_enrollment?.state === 'not_linked' || text(result?.phase).endsWith('_unknown')) return null
  return result.publication_state === 'published' ? `✅ ${name} shared` : `${name} submitted for team review`
}

// Only a clean, confirmed publication earns the thank-you; waiting, unlinked and uncertain
// outcomes keep their own copy.
function shareConfirmed(result, name) {
  return Boolean(sharedMessage(result, name)) && result.publication_state === 'published'
}

const THANKS_LEAD = "Thank you for contributing to your team's "

// One short thank-you. The words collective wisdom link to a trusted in-app destination when the
// surface has one; otherwise they stay plain text.
function SharedThanks({ onOpen }) {
  return jsxs('p', { 'aria-live': 'polite', 'data-testid': 'wisdom-shared-thanks', className: 'text-sm text-(--ui-text-primary)', children: [
    THANKS_LEAD,
    typeof onOpen === 'function'
      ? jsx('a', { href: WISDOM_ROUTE, className: 'text-(--ui-accent)', onClick: event => { event.preventDefault(); onOpen() }, children: 'collective wisdom' })
      : 'collective wisdom',
    '.'
  ] })
}

function reviewProblems(review, kind, acknowledgements = {}, preview = false) {
  const problems = []
  if (!isObject(review)) return ['Review response is missing.']
  if (kind === 'uninstall') {
    if (!text(review.review_id)) problems.push('This removal review has expired. Start again.')
    if (!isObject(review.installation) || !text(review.installation.skill_id)) problems.push('Your installed copy could not be checked. Try again.')
    return problems
  }
  if (!preview && !text(review.receipt)) problems.push('This review has expired. Start again.')
  if (kind === 'publication') {
    if (!text(review.draft_id)) problems.push('This draft is unavailable. Open it again.')
    if (!isObject(review.hashes) || !['content', 'author_description', 'package_manifest'].every(key => text(review.hashes[key]))) {
      problems.push('The skill changed or could not be checked. Review it again.')
    }
    if (!text(review.drafted_description || review.description || review.author_description)) problems.push('Add a description before sharing.')
    if (!Array.isArray(review.files) || !review.files.length || review.files.some(file => !text(file?.path) || (typeof file?.content_utf8 !== 'string' && typeof file?.content_base64 !== 'string'))) {
      problems.push('Some files could not be reviewed. Open the draft again.')
    }
    if (!isObject(review.local_scan)) problems.push('Safety check is unavailable. Try again.')
    if (!isObject(review.professionalism_check)) problems.push('Sharing check is unavailable. Try again.')
    const uploadAllowed = review.security_check?.upload_allowed === true
    const warningAllowed = review.security_check?.local_status === 'warning_required' && (preview || review.warning_acceptance?.accepted === true)
    if (!uploadAllowed && !warningAllowed) problems.push('This skill is not cleared for sharing.')
    if (!preview && (!['open', 'moderated', 'managed'].includes(review.publication_mode) || !text(review.policy_version))) problems.push('Sharing is unavailable right now. Try again later.')
    return problems
  }
  if (!text(review.skill_id) || !isPositiveInt(review.version)) problems.push('This skill version is unavailable. Open it again.')
  if (!text(review.content_hash || review.hashes?.content) || !text(review.manifest_hash || review.hashes?.manifest)) problems.push('The skill could not be checked. Review it again.')
  if (!Array.isArray(review.files) || !review.files.length || review.files.some(file => !text(file?.path) || !text(file?.hash))) problems.push('Some files could not be reviewed. Try again.')
  if (!isObject(review.compatibility) || !text(review.compatibility.outcome)) problems.push('We could not check whether this skill will work here.')
  if (!isObject(review.local_scan) || !Object.hasOwn(review.local_scan, 'allowed')) problems.push('Safety check is unavailable. Try again.')
  if (!isObject(review.server_checks)) problems.push('Team checks are unavailable. Try again.')
  if (!isObject(review.policy)) problems.push('This review is unavailable. Try again.')
  const warningAccepted = review.policy?.warning_acceptance?.accepted === true || review.policy?.accepted_warnings === true
  const partialAccepted = review.policy?.accepted_partial === true || acknowledgements.partial === true
  if (review.policy?.scan_requires_confirmation === true && !warningAccepted) problems.push('Review and acknowledge the warnings to continue.')
  if (review.policy?.compatibility_requires_confirmation === true && !partialAccepted) problems.push('Review what may not work or need setup to continue.')
  if (review.allowed !== true) problems.push('This action cannot continue right now.')
  const action = kind === 'update' ? 'confirm_update' : 'confirm_install'
  if (!Array.isArray(review.permitted_actions) || !review.permitted_actions.includes(action)) problems.push('This action is not available for this review.')
  if (kind === 'update') {
    const unknownLocal = review.from_version === null && review.local_baseline === 'unknown'
      && review.previous_installation?.version === null
      && review.previous_installation?.target_provenance?.kind === 'local_source'
      && review.authorization?.kind === 'manual_receipt'
      && review.preservation?.action === 'preserve_unmanaged_copy'
      && review.policy?.accepted_modified_preservation === true
    if ((!isPositiveInt(review.from_version) && !unknownLocal) || !isObject(review.previous_installation)) problems.push('Your installed copy could not be checked. Try again.')
    if (!Array.isArray(review.sensitive_expansion) || !isObject(review.preservation) || !isObject(review.authorization)) problems.push('We could not check how your local changes will be protected.')
    if (review.sensitive_expansion?.length && review.policy?.accepted_sensitive !== true) problems.push('Review and acknowledge the new access this update needs.')
  }
  return problems
}

function reviewContinuation(kind) {
  return ['publication', 'update', 'install'].includes(kind) ? 'the Wisdom review' : null
}

function ReviewAcknowledgements({ busy, kind, onChange, onReview, review, value }) {
  const scanRequired = review?.policy?.scan_requires_confirmation === true && review?.policy?.warning_acceptance?.accepted !== true && review?.policy?.accepted_warnings !== true
  const partialRequired = review?.policy?.compatibility_requires_confirmation === true && review?.policy?.accepted_partial !== true
  const sensitiveRequired = kind === 'update' && review?.sensitive_expansion?.length > 0 && review?.policy?.accepted_sensitive !== true
  if (!scanRequired && !partialRequired && !sensitiveRequired) return null
  const findings = safeWarningFindings(review)
  const requiresReReview = scanRequired || sensitiveRequired || (kind === 'update' && partialRequired)
  const ready = (!scanRequired || (findings.length > 0 && value.warnings)) && (!partialRequired || value.partial) && (!sensitiveRequired || value.sensitive)
  return jsxs('section', { className: 'space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
    jsx('h4', { className: 'text-xs font-semibold', children: 'Before you continue' }),
    scanRequired ? jsxs('div', { className: 'space-y-2', children: [
      findings.length ? jsx(FindingList, { items: findings }) : jsx('p', { children: 'Warnings are unavailable. Try again later.' }),
      jsxs('label', { className: 'flex items-start gap-2 text-xs', children: [
        jsx(Checkbox, { 'aria-label': `Acknowledge ${kind} scanner warnings`, checked: value.warnings, disabled: findings.length === 0, onCheckedChange: checked => onChange({ ...value, warnings: checked === true }) }),
        'I have read these warnings.'
      ] })
    ] }) : null,
    partialRequired ? jsxs('label', { className: 'flex items-start gap-2 text-xs', children: [
      jsx(Checkbox, { 'aria-label': `Accept ${kind} partial compatibility`, checked: value.partial, onCheckedChange: checked => onChange({ ...value, partial: checked === true }) }),
      review?.setup_commands?.length ? 'I understand what may not work; setup will ask separately.' : 'I understand what may not work or need more setup.'
    ] }) : null,
    sensitiveRequired ? jsxs('label', { className: 'flex items-start gap-2 text-xs', children: [
      jsx(Checkbox, { 'aria-label': 'Accept update sensitive capability expansion', checked: value.sensitive, onCheckedChange: checked => onChange({ ...value, sensitive: checked === true }) }),
      'I understand the new access this update needs.'
    ] }) : null,
    requiresReReview ? jsx(Button, { disabled: busy || !ready, loading: busy, onClick: onReview, size: 'sm', type: 'button', children: 'Continue review' }) : null
  ] })
}

function ReviewPanel({ acknowledgements, busy, cancelLabel, kind, onCancel, onConfirm, review }) {
  const problems = reviewProblems(review, kind, acknowledgements)
  const continuation = reviewContinuation(kind)

  const warnings = [
    ...(Array.isArray(review?.compatibility?.limitations) ? review.compatibility.limitations : []),
    ...(Array.isArray(review?.compatibility?.blocked) ? review.compatibility.blocked : []),
    ...(Array.isArray(review?.compatibility?.setup_actions) ? review.compatibility.setup_actions : []),
    ...(Array.isArray(review?.sensitive_expansion) ? review.sensitive_expansion : [])
  ]
  const isPublication = kind === 'publication'
  return jsxs('aside', { 'aria-label': 'Exact action review', className: 'space-y-4 rounded-[4px] border border-(--ui-stroke-secondary) p-4', children: [
    jsxs('div', { className: 'flex flex-wrap items-center justify-between gap-2', children: [
      jsx('h3', { className: 'text-sm font-semibold', children: `${{ install: 'Install', update: 'Update', uninstall: 'Remove', publication: 'Share' }[kind]} review` }),
      jsx(Badge, { children: problems.length ? 'confirmation blocked' : 'ready to confirm' })
    ] }),
    jsx(KeyValue, { name: 'skill', value: label(review) }),
    jsx(KeyValue, { name: 'version', value: review?.version }),
    jsx(KeyValue, { name: 'from version', value: review?.from_version ?? (kind === 'update' && review?.local_baseline === 'unknown' ? 'Local copy (published version unknown)' : undefined) }),
    jsx(KeyValue, { name: 'files', value: Array.isArray(review?.files) ? review.files.length : null }),
    kind === 'install' || kind === 'update' ? jsx(PublisherCopy, { review }) : null,
    isPublication ? jsx(KeyValue, { name: 'author copy', value: review?.drafted_description || review?.description || review?.author_description }) : null,
    isPublication ? jsx(KeyValue, { name: 'copy source', value: review?.copy_provenance_line }) : null,
    isPublication ? jsx(KeyValue, { name: 'Gateway outcome', value: review?.publication_mode === 'moderated' ? 'Moderated: confirmation submits for team moderation' : review?.publication_mode === 'open' ? 'Open: confirmation may publish directly' : review?.publication_mode === 'managed' ? 'Managed: confirmation follows organization-managed Gateway handling' : 'Unavailable' }) : null,

    warnings.length ? jsxs('section', { className: 'space-y-1 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
      jsx('h4', { className: 'text-xs font-semibold', children: 'Material warnings and required follow-up' }),
      jsx(StringList, { items: kind === 'install' ? warnings.slice(0, 3) : warnings }),
      kind === 'install' && warnings.length > 3 ? jsx('p', { className: 'text-xs', children: `Showing three of ${warnings.length} notes.` }) : null
    ] }) : null,
    ['install', 'update'].includes(kind) && review?.setup_commands?.length ? jsxs('section', { className: 'space-y-1', children: [
      jsx('h4', { className: 'text-xs font-semibold', children: 'Setup commands (run only after separate permission)' }),
      jsx('pre', { className: 'whitespace-pre-wrap break-all text-xs', children: review.setup_commands.map(command => JSON.stringify(command)).join('\n') })
    ] }) : null,
    kind === 'uninstall' ? jsxs('section', { className: 'space-y-1', children: [
      jsx('h4', { className: 'text-xs font-semibold', children: 'Installed copy to remove' }),
      jsx(KeyValue, { name: 'skill', value: label(review?.installation) }),
      jsx(KeyValue, { name: 'version', value: review?.installation?.version }),
      review?.installation?.removed_outside_wisdom === true ? jsx('p', { className: 'text-xs', children: 'Already removed from this computer. Remove takes it off your installed skills.' }) : null
    ] }) : null,
    kind === 'install' || kind === 'update' ? jsx(Compatibility, { value: review?.compatibility }) : null,
    kind === 'install' || kind === 'update' ? jsx(CheckSummary, { title: 'Local scanner', check: review?.local_scan, authority: 'Local scan', compact: kind === 'install' }) : null,
    kind === 'install' || kind === 'update' ? jsx(CheckSummary, { title: 'Server security', check: review?.server_checks?.security_check || review?.server_checks?.scan, authority: 'Server', compact: kind === 'install' }) : null,
    kind === 'install' || kind === 'update' ? jsx(ProfessionalismSummary, { title: 'Server professionalism', check: review?.server_checks?.professionalism_check, authority: 'Server', compact: kind === 'install' }) : null,
    isPublication ? jsx(CheckSummary, { title: 'Local package scanner', check: review?.local_scan, authority: 'Local scan' }) : null,
    isPublication ? jsx(CheckSummary, { title: 'Local security and upload gate', check: review?.security_check, authority: 'Local security' }) : null,
    isPublication ? jsx(ProfessionalismSummary, { title: 'Professionalism review', check: review?.professionalism_check, authority: 'Assessment' }) : null,
    isPublication && isObject(review?.server_checks) ? jsx(CheckSummary, { title: 'Gateway security scan', check: review.server_checks.security_check || review.server_checks.scan, authority: 'Gateway' }) : null,
    kind === 'update' ? jsxs('section', { className: 'space-y-2', children: [
      jsx('h4', { className: 'text-xs font-semibold', children: 'Local changes' }),
      jsx('p', { className: 'text-xs', children: review?.modified ? review?.preservation?.action === 'preserve_unmanaged_copy' ? 'Your edited copy will be kept in the Hermes skill archive before updating.' : 'Local edits detected. Check how they will be protected before updating.' : 'No local edits reported.' }),
      review?.preservation?.destination ? jsx(KeyValue, { name: 'saved copy', value: review.preservation.destination }) : null,
      jsx(StringList, { items: review?.sensitive_expansion, empty: 'No sensitive expansion reported.' })
    ] }) : null,
    kind === 'install' || kind === 'uninstall' ? null : jsxs('details', { children: [
      jsx('summary', { className: 'cursor-pointer text-xs font-semibold', children: 'Reviewed files' }),
      jsxs('div', { className: 'mt-3 space-y-3', children: [
        jsx(FileManifest, { files: review?.files, showContent: isPublication })
      ] })
    ] }),
    review?.notice ? jsx('p', { className: 'text-xs leading-5 text-(--ui-text-tertiary)', children: review.notice }) : null,
    problems.length ? jsxs('section', { className: 'space-y-1', children: [
      jsx('h4', { className: 'text-xs font-semibold', children: 'Cannot confirm this review' }),
      jsx(StringList, { items: problems }),
      continuation ? jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: `Keep this review unconfirmed. Continue with ${continuation} to inspect what needs attention.` }) : null
    ] }) : null,
    jsxs('div', { className: 'flex justify-end gap-2', children: [
      jsx(Button, { disabled: busy, onClick: onCancel, size: 'sm', type: 'button', variant: 'secondary', children: cancelLabel || (isPublication ? 'Keep draft; do not share' : 'Cancel') }),
      jsx(Button, { disabled: busy || problems.length > 0, loading: busy, onClick: onConfirm, size: 'sm', type: 'button', children: { publication: 'Share', uninstall: 'Remove', install: 'Install', update: 'Update' }[kind] })
    ] })
  ] })
}

function completedFileChange(kind, result) {
  const key = { install: 'installed', update: 'updated' }[kind.toLowerCase()]
  return !!key && result?.[key] === true && result.pending !== true && result.rejected !== true && !result.error &&
    [undefined, null, 'completed', 'done', 'inactive'].includes(result.state)
}

function setupIncompleteResult(kind, result) {
  return completedFileChange(kind, result) &&
    ((result.setup && result.setup.state !== 'passed') || (result.setup_required === true && result.ready_to_use !== true))
}

function operationSucceeded(kind, result, name) {
  const key = { install: 'installed', update: 'updated', uninstall: 'uninstalled' }[kind]
  return typeof name === 'string' && name.trim().length > 0 && name !== 'Name unavailable' && result?.[key] === true &&
    !setupIncompleteResult(kind, result) &&
    result.pending !== true && result.rejected !== true && !result.error &&
    [undefined, null, 'completed', 'done', 'inactive'].includes(result.state)
}

function OperationOutcome({ kind, result }) {
  if (!result) return null
  const subject = label(result)
  const setupIncomplete = setupIncompleteResult(kind, result)
  const setupRan = setupIncomplete && result.setup?.state === 'passed' && result.setup_execution_authorized === true
  const setupStopped = result.setup?.state && result.setup.state !== 'passed'
  let setupDetail = 'Setup is required; readiness has not been verified. Check setup status before use.'
  if (kind === 'Update') setupDetail = 'This version needs setup; readiness has not been verified. Check setup status before use.'
  if (setupStopped) setupDetail = `Setup ${text(result.setup.state)}${result.setup.step ? ` at step ${result.setup.step}` : ''}. Check its status before trying again.`
  const shareUnlinked = kind === 'Publication' && result.state === 'done' &&
    result.publication_state === 'published' && result.managed_enrollment?.state === 'not_linked'
  return jsxs('section', { 'aria-live': 'polite', className: 'mt-3 space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
    jsx('h3', { className: 'text-xs font-semibold', children: setupRan ? `✅ ${subject} ${kind === 'Update' ? 'updated' : 'installed'}` : setupIncomplete ? `${subject}: files ${kind === 'Update' ? 'updated' : 'installed'}; setup incomplete` : `${kind} requires attention for ${subject}` }),
    jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: setupRan ? 'Setup ran successfully. Have your agent confirm the skill is ready before using it.' : setupIncomplete ? setupDetail : shareUnlinked ? 'Shared successfully, but local updates are not linked yet. See details for recovery.' : 'The service did not report a completed result. Check current status before deciding what to do next.' }),
    setupRan ? null : jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: 'Check its status before trying again. This action will not retry automatically.' }),
    kind === 'Publication' && result.phase?.endsWith('_unknown') && /^[a-zA-Z0-9][a-zA-Z0-9_-]+$/.test(result.operation_id || '')
      ? jsxs('p', { className: 'text-xs', children: [
          'Reopening may finish publishing the original version. In the same profile, run: ',
          jsx('code', { children: `hermes wisdom publication reopen ${result.operation_id}` })
        ] }) : null,
    jsxs('details', { children: [
      jsx('summary', { className: 'cursor-pointer text-xs text-(--ui-text-tertiary)', children: 'Technical details' }),
      jsxs('div', { className: 'mt-2 space-y-1', children: [
        jsx(KeyValue, { name: 'operation', value: result.operation_id, mono: true }),
        jsx(KeyValue, { name: 'state', value: result.state || (result.pending ? 'pending' : result.rejected ? 'rejected' : 'unknown') }),
        jsx(KeyValue, { name: 'phase', value: result.phase }),
        jsx(KeyValue, { name: 'detail', value: result.detail || result.error }),
        jsx(KeyValue, { name: 'retry safe', value: result.retry_safe })
      ] })
    ] })
  ] })
}

function SetupPermission({ pending, busy, onDefer, onRun }) {
  if (!pending) return null
  return jsxs('section', { 'aria-label': 'Setup permission', className: 'space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-4', children: [
    jsx('h3', { className: 'text-sm font-semibold', children: `Setup needed for ${pending.name}` }),
    jsx('p', { className: 'text-xs', children: `The files are ${pending.operation === 'update' ? 'updated' : 'installed'}, but this skill is not ready yet. Hermes will run these commands on this computer if you choose Run setup:` }),
    jsx('pre', { className: 'whitespace-pre-wrap break-all text-xs', children: pending.commands.join('\n') }),
    jsx('p', { className: 'text-xs', children: `Run setup now? Not now leaves the files ${pending.operation === 'update' ? 'updated' : 'installed'} without running the commands.` }),
    jsxs('div', { className: 'flex justify-end gap-2', children: [
      jsx(Button, { disabled: busy, onClick: onDefer, size: 'sm', type: 'button', variant: 'secondary', children: 'Not now' }),
      jsx(Button, { disabled: busy, loading: busy, onClick: onRun, size: 'sm', type: 'button', children: 'Run setup' })
    ] })
  ] })
}

function lifecycleFor(identity, gateway, manualGeneration, tracker) {
  const signature = `${identity.connectionId}\u0000${identity.profile}`
  if (tracker.signature !== signature || tracker.gateway !== gateway || tracker.manualGeneration !== manualGeneration) {
    tracker.signature = signature
    tracker.gateway = gateway
    tracker.manualGeneration = manualGeneration
    tracker.generation += 1
  }
  return {
    ...identity,
    generation: tracker.generation,
    key: `${identity.connectionId}:${identity.profile}:${tracker.generation}`
  }
}

function useCurrentMutation(client, lifecycle, operation, onSuccess, failureMessage, onFailure) {
  const currentRef = useRef(lifecycle)
  const activeRef = useRef(false)
  const mountedRef = useRef(true)
  currentRef.current = lifecycle
  useEffect(() => {
    mountedRef.current = true
    return () => { mountedRef.current = false }
  }, [])
  const isCurrent = token => mountedRef.current && client.active() && token.mounted() && currentRef.current.key === token.key &&
    host.state.connectionId.get() === token.connectionId && host.state.profile.get() === token.profile
  return useMutation({
    retry: false,
    mutationFn: async variables => {
      const token = lifecycle
      if (!isCurrent(token)) throw Object.assign(new Error('This review is no longer current.'), { stale: true })
      if (activeRef.current) throw Object.assign(new Error('This action is already in progress.'), { stale: true })
      activeRef.current = true
      try {
        const result = await operation(variables, token, isCurrent)
        if (!isCurrent(token)) throw Object.assign(new Error('This review is no longer current.'), { stale: true })
        return { result, token }
      } finally {
        activeRef.current = false
      }
    },
    onSuccess: async payload => {
      if (isCurrent(payload.token)) await onSuccess(payload.result, payload.token, isCurrent)
    },
    onError: (error, variables) => {
      onFailure?.(error, variables)
      if (!error?.stale && isCurrent(lifecycle)) host.notifyError(
        isUnavailable(error) ? new Error(UNAVAILABLE_MESSAGE) : error,
        isUnavailable(error) ? UNAVAILABLE_MESSAGE : typeof failureMessage === 'function' ? failureMessage(error) : failureMessage
      )
    }
  })
}

function queryOptions(key, queryFn, enabled = true) {
  return {
    enabled,
    gcTime: 0,
    queryFn,
    queryKey: [...ROOT_KEY, ...key],
    refetchOnMount: false,
    refetchOnReconnect: false,
    refetchOnWindowFocus: false,
    retry: false,
    staleTime: Infinity
  }
}

function catalogStatus(item) {
  const status = item?.installation_status
  if (isObject(status) && ['installed', 'not_installed', 'unmanaged_local', 'removed', 'unavailable'].includes(status.state)) return status
  return { state: 'unavailable', text: 'Installation status unavailable', installed_version: null, latest_version: versionOf(item) }
}

function catalogAction(item) {
  const status = catalogStatus(item)
  // Removed outside Wisdom: the same reviewed install replaces the stale record.
  if (status.state === 'not_installed' || status.state === 'removed') return 'install'
  if (status.state === 'unmanaged_local' && isPositiveInt(status.latest_version)) return 'update'
  if (status.state === 'installed' && isPositiveInt(status.latest_version) && isPositiveInt(status.installed_version) && status.latest_version > status.installed_version) return 'update'
  return null
}

// People facts on catalog rows. Author names are display-only and come from the
// backend's Portal lookup (catalog_people.py); an unresolved author shows nothing.
const readableName = item => {
  const name = label(item)
  if (name === 'Name unavailable' || text(item?.name).trim()) return name
  return name.split(/[\s_-]+/).filter(Boolean).map(part => part.charAt(0).toUpperCase() + part.slice(1)).join(' ') || name
}
function authorName(item, viewer = 'You') {
  if (item?.created_by_viewer === true) return viewer
  const name = text(item?.created_by_display_name).trim()
  return name.toLowerCase() === 'you' ? `${name} (teammate)` : name || null
}
// Keyed by user ID, so two people with the same display name stay two people.
const authorKey = item => item?.created_by_viewer === true
  ? 'you'
  : text(item?.created_by_user_id) ? `person:${text(item.created_by_user_id)}` : null
const PEOPLE_PAGE_SIZE = 16 // Two Portal batches of eight, even on a cold cache.
const PEOPLE_SKILL_ID = /^[A-Za-z0-9_-]{1,128}$/
const PEOPLE_CREATOR_ID = /^[!-~]{1,128}$/

// One exact version per creator on screen (not the viewer), for the optional names read.
function peopleRequest(rows, previous) {
  const creators = new Set()
  const refs = []
  for (const item of rows) {
    const creator = text(item?.created_by_user_id)
    if (item?.created_by_viewer === true || previous?.has(creator) || creators.has(creator) || !PEOPLE_CREATOR_ID.test(creator) ||
      !PEOPLE_SKILL_ID.test(text(item?.id)) || !isPositiveInt(item?.latest_version)) continue
    if (refs.length === PEOPLE_PAGE_SIZE) return { creators, refs, more: true }
    creators.add(creator)
    refs.push(`${item.id}@${item.latest_version}@${creator}`)
  }
  return { creators, refs, more: false }
}

function usePeoplePage(client, key, scope, ask) {
  const refs = ask.refs.map(ref => `ref=${encodeURIComponent(ref)}`).join('&')
  return useQuery(queryOptions(['people', key, scope, refs],
    () => client.rest(`/catalog/people?${refs}&scope=${encodeURIComponent(scope)}`), Boolean(scope && refs)))
}

// Names apply only under the account scope the rows were read with, and only to the
// creators this read asked about.
function boundNames(data, scope, ask) {
  const names = new Map()
  if (!scope || !isObject(data) || text(data.scope) !== scope || !Array.isArray(data.people)) return names
  for (const entry of data.people) {
    const creator = text(entry?.created_by_user_id)
    const name = text(entry?.display_name).trim().slice(0, 200)
    if (name && ask.creators.has(creator)) names.set(creator, name)
  }
  return names
}

// Keep earlier pages only for this exact list. Advance past unanswered references
// too: a creator without a display name must not block later authors.
function useListPeople(client, key, scope, rows) {
  const [saved, setSaved] = useState(null)
  const previous = saved?.rows === rows && saved.key === key && saved.scope === scope ? saved : null
  useEffect(() => {
    if (saved && !previous) setSaved(null)
  }, [saved, previous])
  const ask = peopleRequest(rows, previous?.asked)
  const page = usePeoplePage(client, key, scope, ask)
  // The transport error may contain the request URL, including creator IDs.
  const authError = isAuthError(page.error) ? { status: 401, message: 'Reopen Wisdom to check the current account.' } : null
  const stale = Boolean(authError || (page.data && page.data.scope !== scope))
  const names = stale ? new Map() : new Map([...(previous?.names || []), ...boundNames(page.data, scope, ask)])
  const asked = new Set([...(previous?.asked || []), ...ask.creators])
  const loadMore = scope && ask.more && !stale ? () => setSaved({ key, scope, rows, names, asked }) : null
  return { names, asked, loadMore, loading: page.isFetching, stale, authError }
}

// Rows carry only names from the bound names read, never one the list itself supplied.
const withNames = (rows, names) => rows.map(item => {
  if (!isObject(item)) return item
  const row = { ...item }
  delete row.created_by_display_name
  const name = item.created_by_viewer === true ? null : names.get(text(item.created_by_user_id))
  return name ? { ...row, created_by_display_name: name } : row
})
const HOUR_MS = 60 * 60 * 1000
const DAY_MS = 24 * HOUR_MS

function shortDate(iso) {
  return new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' })
}

// The Portal library's Updated readout, so both surfaces say the same thing.
function updatedAgo(iso, now = Date.now()) {
  const at = Date.parse(text(iso))
  if (!text(iso) || Number.isNaN(at)) return null
  const elapsed = Math.max(0, now - at)
  if (elapsed < 60 * 1000) return 'just now'
  if (elapsed < HOUR_MS) return `${Math.floor(elapsed / 60000)} min ago`
  if (elapsed < DAY_MS) return Math.floor(elapsed / HOUR_MS) === 1 ? '1 hour ago' : `${Math.floor(elapsed / HOUR_MS)} hours ago`
  if (elapsed < 2 * DAY_MS) return 'yesterday'
  if (elapsed < 7 * DAY_MS) return `${Math.floor(elapsed / DAY_MS)} days ago`
  if (elapsed < 28 * DAY_MS) return Math.floor(elapsed / (7 * DAY_MS)) === 1 ? '1 week ago' : `${Math.floor(elapsed / (7 * DAY_MS))} weeks ago`
  return shortDate(iso)
}

const installCount = item => Number.isInteger(item?.install_count) && item.install_count >= 0 ? item.install_count : null
const plural = (count, word) => `${count} ${count === 1 ? word : `${word}s`}`

function latestPublished(item, versions) {
  if (text(item?.latest_published_at)) return item.latest_published_at
  const dates = (Array.isArray(versions) ? versions : [])
    .filter(version => (!version?.state || version.state === 'published') && !Number.isNaN(Date.parse(text(version?.published_at))))
    .map(version => version.published_at)
  return dates.sort().at(-1) || null
}

function PeopleLine({ item, onAuthor }) {
  const author = authorName(item)
  const updated = updatedAgo(item?.latest_published_at)
  const installs = installCount(item)
  const facts = [updated ? `Updated ${updated}` : null, installs === null ? null : plural(installs, 'install')].filter(Boolean)
  if (!author && !facts.length) return null
  return jsxs('div', { 'data-testid': `catalog-people-${item.id}`, className: 'text-xs text-(--ui-text-secondary)', children: [
    author ? jsx('button', { className: 'font-medium text-(--ui-text-primary) hover:underline', onClick: () => onAuthor(item), title: `Show skills from ${authorName(item, 'you')}`, type: 'button', children: author }) : null,
    `${author && facts.length ? ' · ' : ''}${facts.join(' · ')}`
  ] })
}

function DetailPeople({ item, versions }) {
  const author = authorName(item, 'you')
  const latest = latestPublished(item, versions)
  const first = text(item?.first_published_at)
  const installs = installCount(item)
  const facts = [
    author ? `Shared by ${author}` : null,
    updatedAgo(latest) ? `Updated ${updatedAgo(latest)}` : null,
    first && first !== latest && !Number.isNaN(Date.parse(first)) ? `First shared ${shortDate(first)}` : null,
    installs === null ? null : `${plural(installs, 'active install')}. This counts installed copies, not how often the skill is used.`
  ].filter(Boolean)
  if (!facts.length) return null
  return jsx('div', { 'data-testid': 'catalog-detail-people', className: 'space-y-1 text-xs text-(--ui-text-secondary)', children: facts.map(fact => jsx('p', { children: fact }, fact)) })
}

// Everyone with a resolved name in the current results, You first, then by name.
function catalogAuthors(skills, chosen) {
  const authors = new Map()
  for (const item of skills) {
    const key = authorKey(item)
    const name = authorName(item) || (key === chosen?.key ? chosen.name : null)
    if (!key || !name) continue
    const entry = authors.get(key) || { key, name, count: 0 }
    entry.count += 1
    authors.set(key, entry)
  }
  if (chosen && !authors.has(chosen.key)) authors.set(chosen.key, { ...chosen, count: 0 })
  return [...authors.values()].sort((a, b) => (a.key === 'you' ? -1 : b.key === 'you' ? 1 : a.name.localeCompare(b.name)))
}

function AuthorFilter({ authors, value, onChange }) {
  return jsxs('select', {
    'aria-label': 'Filter by author',
    className: 'h-8 rounded border border-(--ui-stroke-secondary) bg-transparent px-2 text-xs',
    onChange: event => onChange(authors.find(entry => entry.key === event.target.value) || null),
    value: value?.key || '',
    children: [
      jsx('option', { value: '', children: 'Everyone' }),
      ...authors.map(entry => jsx('option', { value: entry.key, children: `${entry.name} (${entry.count})` }, entry.key))
    ]
  })
}

function describeCandidate(item) {
  const reasons = isObject(item?.local_reasons) ? item.local_reasons : {}
  if (item?.qualification === 'high_usage' && Number.isInteger(reasons.consecutive_business_days)) {
    return `used on ${reasons.consecutive_business_days} consecutive business days`
  }
  const refinements = reasons.meaningful_refinements ?? reasons.edits
  if (item?.qualification === 'refinement' && Number.isInteger(refinements) && Number.isInteger(reasons.stable_days)) {
    return `refined ${refinements} times and stable for ${reasons.stable_days} days`
  }
  return 'qualified from local use and refinement signals'
}

// Fixed lines for a failed catalog request, chosen by HTTP status only. The thrown message, which
// can carry service text, HTML or local paths, is never shown.
const CATALOG_FAILURE_LINES = {
  400: 'The service did not accept this request.',
  401: 'Your Collective Wisdom sign-in needs renewing.',
  403: 'Your account does not have access to this skill.',
  404: 'This skill or version is no longer in the catalog.',
  409: 'This skill changed since it was listed.',
  422: 'The service did not accept this request.',
  429: 'The service is busy right now.'
}
const CATALOG_FAILURE_FALLBACK = 'The service could not complete this request.'

function failureStatus(error) {
  const direct = Number(error?.status || error?.statusCode)
  if (Number.isInteger(direct) && direct >= 100 && direct < 600) return direct
  const match = /(?:^|Error:\s*)(\d{3}):/.exec(text(error?.message))
  return match ? Number(match[1]) : null
}

function actionFailureDetail(error) {
  if (isUnavailable(error)) return UNAVAILABLE_MESSAGE
  return CATALOG_FAILURE_LINES[failureStatus(error)] || CATALOG_FAILURE_FALLBACK
}

// Progress, a confirmed result, or a failed request for one catalog Install or Update.
function CatalogActionFeedback({ entry }) {
  if (!entry) return null
  const updating = entry.operation === 'update'
  const name = entry.name && entry.name !== 'Name unavailable' ? entry.name : 'this skill'
  if (entry.kind === 'progress') {
    const line = entry.stage === 'apply'
      ? `${updating ? 'Updating' : 'Installing'} ${name}…`
      : `Checking ${name} before ${updating ? 'updating' : 'installing'}…`
    return jsx('p', { 'aria-live': 'polite', className: 'mt-2 text-xs text-(--ui-text-secondary)', role: 'status', children: line })
  }
  const subject = name === 'this skill' ? 'This skill' : name
  const title = entry.kind === 'done' ? `✅ ${name} ${updating ? 'updated' : 'installed'}`
    : entry.kind === 'failed' ? `${subject} was not ${updating ? 'updated' : 'installed'}`
      : `${updating ? 'Update' : 'Install'} result unknown for ${name}`
  const guidance = entry.kind === 'done' ? 'To update or remove it, open Installed in Collective Wisdom.'
    : entry.kind === 'failed' ? `Nothing was ${updating ? 'updated' : 'installed'}. You can try again.`
      : 'It may have finished. Check Installed before trying again. This action will not retry automatically.'
  return jsxs('section', { 'aria-live': 'polite', className: 'mt-3 space-y-1 rounded-[4px] border border-(--ui-stroke-secondary) p-3', role: entry.kind === 'done' ? 'status' : 'alert', children: [
    jsx('h3', { className: 'text-xs font-semibold', children: title }),
    entry.detail ? jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: entry.detail }) : null,
    jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: guidance })
  ] })
}

// A Portal team name when the view carries a safe one, never an ID or a guess.
function teamLibraryTitle(value) {
  const name = typeof value === 'string' ? value.trim() : ''
  return name && name.length <= 200 && !/[\u0000-\u001f\u007f]/.test(name) ? `${name} skills` : 'Team library'
}

// Discovery returns latest_version_detail beside skill. Never fill gaps in a resolved
// detail from the older listing, or coerce malformed metadata to a version number.
function publishedVersion(detail, listing) {
  const source = detail === undefined ? listing : detail
  if (!isObject(source)) return null
  const skill = source.skill || source
  const meta = source.latest_version_detail?.version
  const version = 'latest_version_detail' in source || 'versions' in source
    ? meta?.version : skill.latest_version ?? skill.version
  if (meta?.state !== undefined && meta.state !== 'published') return null
  return Number.isSafeInteger(version) && version > 0 ? version : null
}

// Keyed by scope, skill and version so even an in-flight preview closes on change.
function SkillPreview({ client, scope, skillId, version }) {
  const [open, setOpen] = useState(false)
  const query = useQuery(queryOptions(['preview', scope, skillId, version], async () => {
    const result = await client.rest(`/catalog/${encodeURIComponent(skillId)}/preview?version=${version}`)
    if (!isObject(result) || result.skill_id !== skillId || result.version !== version) {
      throw new Error('The preview no longer matches this skill version. Try again.')
    }
    return result
  }, open && version !== null))
  // Disabled queries can still have cached data.
  const preview = open && version !== null ? query : null
  const data = preview?.error ? null : preview?.data
  const files = !data?.unavailable && Array.isArray(data?.files) ? data.files : []
  return jsxs('section', { 'aria-label': 'Skill file preview', className: 'space-y-2', children: [
    version === null
      ? jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: 'The latest published version is unavailable.' })
      : jsx('h3', { className: 'text-xs font-semibold', children: `Files in v${version}` }),
    !preview ? jsx(Button, { disabled: version === null, onClick: () => setOpen(true), size: 'sm', type: 'button', variant: 'secondary', children: 'Preview files' }) : null,
    preview?.isLoading ? jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: 'Loading files...' }) : null,
    preview?.error ? jsx(ReadFailure, { error: preview.error, title: 'Preview unavailable', onRetry: () => preview.refetch() }) : null,
    data?.unavailable ? jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: 'File preview needs install access and a registered device.' }) : null,
    data && !data.unavailable && data.preview_complete === true
      ? jsx('pre', { 'data-testid': 'skill-preview-skill-md', className: 'max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-[4px] border border-(--ui-stroke-secondary) p-2 text-xs', children: text(data.skill_md) })
      : null,
    data && !data.unavailable && data.preview_complete !== true
      ? jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: 'SKILL.md is too large to preview here. The limit is 256 KiB.' })
      : null,
    files.length ? jsx('ul', { 'data-testid': 'skill-preview-files', className: 'max-h-48 overflow-auto space-y-1 text-xs', children: files.map((file, index) =>
      jsxs('li', { className: 'flex justify-between gap-2', children: [
        jsx('span', { className: 'break-all font-mono', children: text(file?.path) }),
        jsx('span', { className: 'text-(--ui-text-tertiary)', children: Number.isInteger(file?.size) ? `${file.size} bytes` : '' })
      ] }, `${text(file?.path)}-${index}`)) }) : null
  ] })
}

function Catalog({ client, dialog = false, heading = 'Team library', initialSearch = '', initialSelected = null, lifecycle, routed = null, viewId }) {
  const queryClient = useQueryClient()
  const [search, setSearch] = useState(initialSearch)
  const [localSelected, setLocalSelected] = useState(initialSelected)
  const selected = routed ? routed.selected : localSelected
  const setSelected = routed ? routed.select : setLocalSelected
  const [page, setPage] = useState(0)
  const [review, setReview] = useState(null)
  const [setupPermission, setSetupPermission] = useState(null)
  const [acknowledgements, setAcknowledgements] = useState({ warnings: false, partial: false, sensitive: false })
  const [outcome, setOutcome] = useState(null)
  // One Install or Update's visible progress and result, bound to the lifecycle that started it.
  const [feedback, setFeedback] = useState(null)
  const inFlight = useRef(null)
  const confirming = useRef(null)
  const reviewRef = useRef(null)
  const catalog = useQuery(queryOptions(['catalog', lifecycle.key, search], () => client.rest(`/catalog?q=${encodeURIComponent(search.trim())}`)))
  const detail = useQuery(queryOptions(['detail', lifecycle.key, selected], () => client.rest(`/catalog/${encodeURIComponent(selected)}`), Boolean(selected)))
  const versions = useQuery(queryOptions(['versions', lifecycle.key, selected], () => client.rest(`/catalog/${encodeURIComponent(selected)}/versions`), Boolean(selected)))
  const refreshStatus = async () => {
    await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'catalog', lifecycle.key] })
    await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'detail', lifecycle.key] })
    await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'bootstrap', lifecycle.key] })
  }
  // A request that failed after confirmation was sent has an unknown result: say so and reread status.
  const showFailure = (error, entry) => {
    if (error?.stale || !entry) return
    const unknown = entry.stage === 'apply'
    setFeedback({ ...entry, kind: unknown ? 'unknown' : 'failed', detail: actionFailureDetail(error) })
    if (unknown) refreshStatus().catch(() => undefined)
  }
  const prepare = useCurrentMutation(client, lifecycle, async (selection, token, isCurrent) => {
    const item = selection.item || selection
    const version = selection.version || versionOf(item)
    const action = selection.action || catalogAction(item)
    const progress = { key: token.key, skillId: item.id, name: label(item), operation: action, kind: 'progress', stage: 'review' }
    inFlight.current = progress
    // A new attempt replaces the previous attempt's result before anything is requested.
    if (isCurrent(token)) {
      setFeedback(progress)
      setOutcome(null)
    }
    const prepared = await (action === 'update'
      ? client.rest('/update/review', { method: 'POST', body: requestBody(viewId, { skill_id: item.id, preserve_modified: true, accept_sensitive: false, accept_partial: false, accept_warnings: false }) })
      : client.rest('/install/review', { method: 'POST', body: requestBody(viewId, { reference: version ? `${item.id}@v${version}` : item.id, accept_warnings: false }) }))
    const review = { ...prepared, name: label(item) !== 'Name unavailable' ? label(item) : label(prepared), operation: action }
    if (!isCurrent(token)) throw Object.assign(new Error('This review is no longer current.'), { stale: true })
    if (reviewProblems(review, action).length ||
        (action === 'install' && Array.isArray(review.setup_commands) && review.setup_commands.length)) {
      return { review }
    }
    const applying = { ...progress, stage: 'apply' }
    inFlight.current = applying
    setFeedback(applying)
    let result
    try {
      result = await client.rest(action === 'update' ? '/update/confirm' : '/install/confirm', {
        method: 'POST', body: action === 'update'
          ? requestBody(viewId, { receipt: review.receipt })
          : requestBody(viewId, { receipt: review.receipt, accept_partial: false })
      })
    } catch (error) {
      throw Object.assign(isObject(error) ? error : new Error(text(error)), { catalogStage: 'apply' })
    }
    // Keep the outcome on this skill's row and details even when the service omits its identity.
    const scoped = { ...result, name: label(review) }
    if (!text(scoped.skill_id)) scoped.skill_id = item.id
    return { operation: action, result: scoped, reviewed: review }
  }, async (payload, token, isCurrent) => {
    const entry = inFlight.current
    inFlight.current = null
    setFeedback(null)
    setOutcome(null)
    setAcknowledgements({ warnings: false, partial: false, sensitive: false })
    if (payload.review) {
      setReview(payload.review)
      return
    }
    const { operation, result, reviewed } = payload
    setReview(null)
    if (operation === 'update' && Array.isArray(reviewed.setup_commands) && reviewed.setup_commands.length &&
        completedFileChange(operation, result)) {
      setSetupPermission({ receipt: reviewed.receipt, commands: reviewed.setup_commands,
        name: result.name, operation })
      setOutcome({ operation, result: { ...result, setup_required: true, ready_to_use: null } })
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'catalog', lifecycle.key] })
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'detail', lifecycle.key] })
      return
    }
    if (operationSucceeded(operation, result, result?.name)) {
      setFeedback({ key: token.key, skillId: entry?.skillId ?? result.skill_id, name: result.name, operation, kind: 'done' })
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'catalog', lifecycle.key] })
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'detail', lifecycle.key] })
      await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'bootstrap', lifecycle.key] })
      if (isCurrent(token)) host.notify({ kind: 'success', message: operation === 'update' ? `✅ ${result.name} updated` : `✅ ${result.name} installed` })
    } else {
      setOutcome({ operation, result: result || { state: 'unknown' } })
    }
  }, error => error?.catalogStage === 'apply'
    ? 'The reviewed package action may not have finished. Check Installed before trying again.'
    : 'Could not prepare the package review', error => {
    if (error?.stale) return
    const entry = inFlight.current
    inFlight.current = null
    showFailure(error, entry)
  })
  const reReview = useCurrentMutation(client, lifecycle, async current => {
    const updating = current.operation === 'update'
    const next = await client.rest(updating ? '/update/review' : '/install/review', {
      method: 'POST', body: updating
        ? requestBody(viewId, { skill_id: current.skill_id, preserve_modified: true, accept_sensitive: acknowledgements.sensitive, accept_partial: acknowledgements.partial, accept_warnings: acknowledgements.warnings })
        : requestBody(viewId, { reference: `${current.skill_id}@v${current.version}`, accept_warnings: acknowledgements.warnings })
    })
    if (current.content_hash !== next.content_hash || current.manifest_hash !== next.manifest_hash || warningIdentity(current) !== warningIdentity(next)) {
      throw new Error('The exact package or scanner findings changed. Start a fresh review and acknowledge the new facts.')
    }
    return { ...next, name: label(current), operation: updating ? 'update' : 'install' }
  }, setReview, 'Could not bind the package acknowledgements')
  const confirm = useCurrentMutation(client, lifecycle, async (current, token, isCurrent) => {
    confirming.current = { key: token.key, skillId: current.skill_id, name: label(current), operation: current.operation, stage: 'apply' }
    if (isCurrent(token)) {
      setFeedback({ ...confirming.current, kind: 'progress' })
      setOutcome(null)
    }
    return {
      operation: current.operation,
      reviewed: current,
      skillName: label(current),
      result: await client.rest(current.operation === 'update' ? '/update/confirm' : '/install/confirm', {
        method: 'POST', body: current.operation === 'update'
          ? requestBody(viewId, { receipt: current.receipt })
          : requestBody(viewId, { receipt: current.receipt, accept_partial: acknowledgements.partial })
      })
    }
  }, async (payload, token, isCurrent) => {
    confirming.current = null
    const { operation, reviewed } = payload
    const result = isObject(payload.result) && text(payload.result.skill_id) ? payload.result : { ...payload.result, skill_id: reviewed.skill_id }
    const name = payload.skillName !== 'Name unavailable' ? payload.skillName : label(result)
    setReview(null)
    setFeedback(null)
    if (['install', 'update'].includes(operation) && Array.isArray(reviewed.setup_commands) && reviewed.setup_commands.length &&
        completedFileChange(operation, result)) {
      setSetupPermission({ receipt: reviewed.receipt, commands: reviewed.setup_commands, name, operation })
      setOutcome({ operation, result: { ...result, name, setup_required: true, ready_to_use: null } })
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'catalog', lifecycle.key] })
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'detail', lifecycle.key] })
      return
    }
    if (operationSucceeded(operation, result, name)) {
      setFeedback({ key: token.key, skillId: reviewed.skill_id, name, operation, kind: 'done' })
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'catalog', lifecycle.key] })
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'detail', lifecycle.key] })
      await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'bootstrap', lifecycle.key] })
      if (isCurrent(token)) {
        host.notify({ kind: 'success', message: operation === 'update' ? `✅ ${name} updated` : `✅ ${name} installed` })
      }
    } else {
      setOutcome({ operation, result: { ...(payload.result || { state: 'unknown' }), skill_id: result.skill_id, name } })
    }
  }, 'The reviewed package action may not have finished. Check Installed before trying again.', error => {
    if (error?.stale) return
    const entry = confirming.current
    confirming.current = null
    // The receipt was sent, so the review cannot be submitted again: a retry starts a fresh review.
    if (entry) {
      setReview(null)
      setAcknowledgements({ warnings: false, partial: false, sensitive: false })
    }
    showFailure(error, entry)
  })
  const runSetup = useCurrentMutation(client, lifecycle, async pending => ({
    pending,
    result: await client.rest(pending.operation === 'update' ? '/update/setup' : '/install/setup', {
      method: 'POST', body: requestBody(viewId, { receipt: pending.receipt })
    })
  }), ({ pending, result }) => {
    setSetupPermission(null)
    setOutcome({ operation: pending.operation, result: { ...result, name: pending.name } })
  }, 'Could not confirm setup. Check its status before trying again.', () => {
    setSetupPermission(null) // A lost acknowledgement cannot authorize another click.
  })
  const rawSkills = Array.isArray(catalog.data?.skills) ? catalog.data.skills : []
  // Author names are a separate optional read once the list is shown: a slow or failed
  // Portal leaves rows unnamed and never holds or fails the catalog.
  const listScope = text(catalog.data?.people_scope)
  const people = useListPeople(client, lifecycle.key, listScope, rawSkills)
  const skills = withNames(rawSkills, people.names)
  const [selection, setSelection] = useState(null)
  const author = listScope && !people.stale && selection?.scope === listScope && selection.lifecycle === lifecycle.key ? selection : null
  const setAuthor = entry => setSelection(entry && { key: entry.key, name: entry.name, scope: listScope, lifecycle: lifecycle.key })
  useEffect(() => {
    // Hide immediately, but wait for the next search to settle before forgetting a same-account choice.
    if (selection && !author && !catalog.isLoading) setSelection(null)
  }, [selection, author, catalog.isLoading])
  const authors = catalogAuthors(skills, author)
  const shown = author ? skills.filter(item => authorKey(item) === author.key) : skills
  const chosen = skills.find(item => item.id === selected)
  const detailedSkill = detail.data?.skill || detail.data
  const version = publishedVersion(detail.data, chosen)
  const detailScope = text(detail.data?.people_scope)
  const detailAsk = peopleRequest(selected && isObject(detailedSkill) && !people.asked.has(text(detailedSkill.created_by_user_id))
    ? [{ ...detailedSkill, latest_version: detail.data?.people_version }] : [])
  const detailPeople = usePeoplePage(client, lifecycle.key, detailScope, detailAsk)
  const detailNames = new Map([...(!detailScope || detailScope === listScope ? people.names : []), ...boundNames(detailPeople.data, detailScope, detailAsk)])
  const detailItem = selected ? withNames([{
    ...(chosen || {}), ...(isObject(detailedSkill) ? detailedSkill : {}),
    ...(version !== null ? { latest_version: version } : {}),
    installation_status: detail.data?.installation_status || detailedSkill?.installation_status || chosen?.installation_status
  }], detailNames)[0] : null
  const detailAction = catalogAction(detailItem)
  // Missing names are optional, but a rejected account binding invalidates the rows too.
  const catalogFailure = catalog.error || people.authError || (selected && (detail.error || versions.error))
  const pageCount = Math.max(1, Math.ceil(shown.length / 5))
  const visibleSkills = dialog ? shown.slice(page * 5, page * 5 + 5) : shown
  const rowsShown = !catalogFailure && !selected && (!dialog || !review)
  // While a review or a confirmation is in flight no other Install or Update can start.
  const actionBusy = prepare.isPending || confirm.isPending
  const currentFeedback = feedback?.key === lifecycle.key && (feedback.kind !== 'progress' || actionBusy) ? feedback : null
  const reviewOpen = Boolean(review)
  useEffect(() => { setPage(0) }, [search, author?.key])
  // History travel leaves any open review behind; a receipt is never reopened from the URL.
  useEffect(() => {
    if (!routed) return
    setReview(null)
    setAcknowledgements({ warnings: false, partial: false, sensitive: false })
  }, [Boolean(routed), selected])
  useEffect(() => { if (page >= pageCount) setPage(pageCount - 1) }, [page, pageCount])
  // An opened review takes focus, which also brings it into view below a long list.
  useEffect(() => { if (reviewOpen) reviewRef.current?.focus?.() }, [reviewOpen])

  const back = () => {
    if (review) setReview(null)
    else setSelected(null)
    setOutcome(null)
  }

  return jsxs('div', { className: 'space-y-5', children: [
    !selected && (!dialog || !review) ? jsxs('div', { className: 'space-y-1', children: [
      jsx(dialog ? 'h3' : 'h2', { className: 'text-sm font-semibold text-(--ui-text-primary)', children: heading }),
      dialog ? null : jsx('p', { className: 'text-xs leading-5 text-(--ui-text-tertiary)', children: 'Skills your team shares. Open one to see what it does before you install it.' }),
      catalog.isLoading ? jsx('p', { 'aria-live': 'polite', className: 'text-xs text-(--ui-text-tertiary)', role: 'status', children: 'Loading skills…' }) : null
    ] }) : null,
    !selected && (!dialog || !review) ? jsx(Input, { 'aria-label': 'Search shared skills', onChange: event => setSearch(event.target.value), placeholder: 'Search shared skills', type: 'search', value: search }) : null,
    !selected && (!dialog || !review) && !catalogFailure && authors.length > 0 ? jsx(AuthorFilter, { authors, onChange: setAuthor, value: author }) : null,
    !selected && (!dialog || !review) && !catalogFailure && people.loadMore ? jsx(Button, { disabled: people.loading, onClick: people.loadMore, size: 'sm', type: 'button', variant: 'secondary', children: 'Load more authors' }) : null,
    catalogFailure ? jsx(ReadFailure, { error: catalogFailure, title: 'Team library unavailable', onRetry: () => {
      if (catalog.error) catalog.refetch()
      if (detail.error) detail.refetch()
      if (versions.error) versions.refetch()
    } }) : null,
    !catalog.isLoading && !catalogFailure && skills.length === 0 ? jsx(EmptyState, { title: 'No shared skills', description: 'No published skills match this search.' }) : null,
    !catalogFailure && !selected && (!dialog || !review) && skills.length > 0 && shown.length === 0 ? jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: 'No skills from this person match this search.' }) : null,
    !catalogFailure && !selected && (!dialog || !review) ? jsx('ul', { className: 'divide-y divide-(--ui-stroke-secondary)', children: visibleSkills.map(item => {
      const status = catalogStatus(item)
      const action = catalogAction(item)
      return (
      jsxs('li', { 'data-testid': `catalog-skill-${item.id}`, className: 'gap-3 py-3', style: { alignItems: 'center', display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto' }, children: [
        jsxs('div', { className: 'min-w-0 flex-1', children: [
          jsx('div', { className: 'text-sm font-medium', title: text(item.slug) || undefined, children: readableName(item) }),
          jsx(PeopleLine, { item, onAuthor: picked => setAuthor({ key: authorKey(picked), name: authorName(picked) }) }),
          jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', style: { display: '-webkit-box', maxWidth: '100%', overflow: 'hidden', overflowWrap: 'anywhere', WebkitBoxOrient: 'vertical', WebkitLineClamp: 2 }, children: item.author_description || 'No publisher description.' }),
          jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: text(status.text || 'Installation status unavailable') }),
          jsx(OperationOutcome, { kind: outcome?.operation === 'update' ? 'Update' : 'Install', result: outcome?.result?.skill_id === item.id ? outcome.result : null }),
          jsx(CatalogActionFeedback, { entry: !review && currentFeedback?.skillId === item.id ? currentFeedback : null })
        ] }),
        jsxs('div', { 'data-testid': `catalog-actions-${item.id}`, className: 'flex items-center justify-end gap-2', style: { flexWrap: 'wrap' }, children: [
          versionOf(item) ? jsx(Badge, { children: `v${versionOf(item)}` }) : null,
          jsx(Button, { onClick: () => setSelected(item.id), size: 'sm', type: 'button', variant: 'secondary', children: 'View' }),
          action ? jsx(Button, { disabled: actionBusy, loading: actionBusy && currentFeedback?.skillId === item.id, onClick: () => prepare.mutate({ item, action }), size: 'sm', type: 'button', children: action === 'update' ? 'Update' : status.state === 'removed' ? 'Reinstall' : 'Install' }) : null
        ] })
      ] }, item.id)
      )
    }) }) : null,
    dialog && !catalogFailure && !selected && !review && shown.length > 5 ? jsxs('div', { className: 'flex items-center justify-between gap-2', children: [
      jsx(Button, { disabled: page === 0, onClick: () => setPage(value => value - 1), size: 'sm', type: 'button', variant: 'secondary', children: 'Previous' }),
      jsx('span', { className: 'text-xs text-(--ui-text-tertiary)', children: `${page + 1} / ${pageCount}` }),
      jsx(Button, { disabled: page + 1 >= pageCount, onClick: () => setPage(value => value + 1), size: 'sm', type: 'button', variant: 'secondary', children: 'Next' })
    ] }) : null,
    selected && !review ? jsx(Button, { onClick: back, size: 'sm', type: 'button', variant: 'secondary', children: 'Back' }) : null,
    selected && !review && !catalogFailure ? jsxs(Section, { title: `${dialog ? '' : 'Details — '}${readableName(detailItem)}`, children: [
      jsx('p', { className: 'text-xs leading-5 text-(--ui-text-secondary)', children: detailItem?.author_description || detail.data?.latest_version_detail?.version?.author_description || 'No description supplied.' }),
      jsx(DetailPeople, { item: detailItem, versions: versions.data?.versions }),
      jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: text(catalogStatus(detailItem).text || 'Installation status unavailable') }),
      jsx('h3', { className: 'text-xs font-semibold', children: 'Version history' }),
      jsx('ul', { className: 'flex flex-wrap gap-2', children: (versions.data?.versions || []).map(item => jsx('li', { children: item.state && item.state !== 'published'
        ? jsx(Badge, { children: `v${item.version} · ${item.state}` })
        : detailAction === 'install'
          ? jsx(Button, { disabled: actionBusy, onClick: () => prepare.mutate({ item: detailItem, version: item.version, action: 'install' }), size: 'sm', type: 'button', variant: 'secondary', children: `Install v${item.version}` })
          : jsx(Badge, { children: `v${item.version}` })
      }, `${item.version}-${item.state}`)) }),
      jsxs('div', { className: 'flex justify-between gap-2', children: [
        detailAction ? jsx(Button, { disabled: actionBusy, loading: prepare.isPending, onClick: () => prepare.mutate({ item: detailItem, action: detailAction }), size: 'sm', type: 'button', children: detailAction === 'update' ? 'Update' : 'Install' }) : null
      ] }),
      jsx(SkillPreview, { client, scope: lifecycle.key, skillId: selected, version }, JSON.stringify([lifecycle.key, selected, version]))
    ] }) : null,
    review ? jsxs('div', { 'aria-label': `${review.operation === 'update' ? 'Update' : 'Install'} review for ${label(review)}`, className: 'space-y-5 outline-none', ref: reviewRef, role: 'region', tabIndex: -1, children: [
      jsx(ReviewAcknowledgements, { busy: reReview.isPending, kind: review.operation, onChange: setAcknowledgements, onReview: () => reReview.mutate(review), review, value: acknowledgements }),
      jsx(ReviewPanel, { acknowledgements, busy: confirm.isPending, cancelLabel: dialog ? 'Back' : undefined, kind: review.operation, onCancel: back, onConfirm: () => confirm.mutate(review), review }),
      jsx(CatalogActionFeedback, { entry: currentFeedback })
    ] }) : null,
    jsx(SetupPermission, { pending: setupPermission, busy: runSetup.isPending, onDefer: () => setSetupPermission(null), onRun: () => runSetup.mutate(setupPermission) }),
    jsx(OperationOutcome, { kind: outcome?.operation === 'update' ? 'Update' : 'Install', result: outcome && (selected ? outcome.result?.skill_id === selected : dialog || !skills.some(item => item.id === outcome.result?.skill_id)) ? outcome.result : null }),
    jsx(CatalogActionFeedback, { entry: !review && currentFeedback && (selected ? currentFeedback.skillId === selected : !(rowsShown && visibleSkills.some(item => item.id === currentFeedback.skillId))) ? currentFeedback : null })
  ] })
}

function Installed({ bootstrap, client, lifecycle, viewId }) {
  const queryClient = useQueryClient()
  const [preserve, setPreserve] = useState(true)
  const [review, setReview] = useState(null)
  const [setupPermission, setSetupPermission] = useState(null)
  const [acknowledgements, setAcknowledgements] = useState({ warnings: false, partial: false, sensitive: false })
  const [outcome, setOutcome] = useState(null)
  const [checks, setChecks] = useState({})
  const check = useCurrentMutation(
    client,
    lifecycle,
    item => client.rest(`/updates/${encodeURIComponent(item.skill_id)}?view_id=${encodeURIComponent(viewId)}`),
    result => setChecks(current => ({ ...current, [result.skill_id]: { result } })),
    'Could not check for updates',
    (error, item) => setChecks(current => ({ ...current, [item.skill_id]: { error: isUnavailable(error) ? UNAVAILABLE_MESSAGE : text(error?.message || error), transient: isUnavailable(error) } }))
  )
  const update = useCurrentMutation(client, lifecycle, item => client.rest('/update/review', {
    method: 'POST', body: requestBody(viewId, { skill_id: item.skill_id, preserve_modified: preserve, accept_sensitive: false, accept_partial: false, accept_warnings: false })
  }), value => { setOutcome(null); setAcknowledgements({ warnings: false, partial: false, sensitive: false }); setReview({ ...value, name: label(installations.find(item => item.skill_id === value.skill_id)), operation: 'update' }) }, 'Could not prepare the update review')
  const reReview = useCurrentMutation(client, lifecycle, async current => {
    const next = await client.rest('/update/review', {
      method: 'POST', body: requestBody(viewId, {
        skill_id: current.skill_id,
        preserve_modified: preserve,
        accept_sensitive: acknowledgements.sensitive,
        accept_partial: acknowledgements.partial,
        accept_warnings: acknowledgements.warnings
      })
    })
    if (current.content_hash !== next.content_hash || current.manifest_hash !== next.manifest_hash || warningIdentity(current) !== warningIdentity(next)) {
      throw new Error('The exact update package or scanner findings changed. Start a fresh review and acknowledge the new facts.')
    }
    return { ...next, name: label(current), operation: 'update' }
  }, setReview, 'Could not bind the update acknowledgements')
  const uninstall = useCurrentMutation(client, lifecycle, item => client.rest('/uninstall/review', {
    method: 'POST', body: requestBody(viewId, { skill_id: item.skill_id })
  }), value => { setOutcome(null); setReview({ ...value, name: label(value.installation), operation: 'uninstall' }) }, 'Could not prepare the uninstall review')
  const confirm = useCurrentMutation(client, lifecycle, async current => ({
    operation: current.operation,
    reviewed: current,
    skillName: label(current),
    result: await client.rest(current.operation === 'uninstall' ? '/uninstall/confirm' : '/update/confirm', {
      method: 'POST', body: current.operation === 'uninstall'
        ? requestBody(viewId, { review_id: current.review_id })
        : requestBody(viewId, { receipt: current.receipt })
    })
  }), async (payload, token, isCurrent) => {
    const { operation, result, skillName, reviewed } = payload
    setReview(null)
    const name = skillName !== 'Name unavailable' ? skillName : label(result)
    if (operation === 'update' && Array.isArray(reviewed.setup_commands) && reviewed.setup_commands.length &&
        completedFileChange(operation, result)) {
      setSetupPermission({ receipt: reviewed.receipt, commands: reviewed.setup_commands, name, operation })
      setOutcome({ ...result, name, kind: operation, setup_required: true, ready_to_use: null })
      await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'bootstrap', lifecycle.key] })
      return
    }
    if (operationSucceeded(operation, result, name)) {
      await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'bootstrap', lifecycle.key] })
      if (isCurrent(token)) host.notify({
        kind: 'success',
        message: operation === 'uninstall' ? `✅ ${name} removed` : `✅ ${name} updated`
      })
    } else {
      setOutcome({ ...(result || { state: 'unknown' }), name, kind: operation })
    }
  }, 'The reviewed action was not completed')
  const runSetup = useCurrentMutation(client, lifecycle, async pending => ({
    pending,
    result: await client.rest('/update/setup', {
      method: 'POST', body: requestBody(viewId, { receipt: pending.receipt })
    })
  }), ({ pending, result }) => {
    setSetupPermission(null)
    setOutcome({ ...result, name: pending.name, kind: 'update' })
  }, 'Could not confirm setup. Check its status before trying again.', () => {
    setSetupPermission(null)
  })
  const installations = Array.isArray(bootstrap?.installations) ? bootstrap.installations : []
  const decisions = installations.filter(item => checks[item.skill_id]?.result?.state === 'update_available')
  return jsxs('div', { className: 'space-y-4', children: [
    jsxs('label', { className: 'flex items-center gap-2 text-xs', children: [
      jsx(Checkbox, { 'aria-label': 'Preserve locally modified files', checked: preserve, onCheckedChange: value => setPreserve(value === true) }),
      'Preserve locally modified files when preparing updates (kept in the Hermes skill archive)'
    ] }),
    decisions.length ? jsx(Section, { title: 'Updates needing your decision', description: 'Review the exact new version before choosing to update. Local edits are kept in the Hermes skill archive when enabled above.', children:
      jsx('ul', { className: 'space-y-2', children: decisions.map(item => {
        const result = checks[item.skill_id].result
        return jsxs('li', { className: 'flex flex-wrap items-center justify-between gap-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
          jsx('span', { className: 'text-xs text-(--ui-text-secondary)', children: `${label(item)} v${item.version || '?'} → v${result.latest_version || '?'}` }),
          jsx(Button, { disabled: update.isPending || (item.modified && !preserve), onClick: () => update.mutate(item), size: 'sm', type: 'button', children: 'Review update' })
        ] }, item.skill_id)
      }) })
    }) : null,
    installations.length === 0 ? jsx(EmptyState, { title: 'Nothing installed', description: 'Install a shared skill from the team library.' }) : null,
    jsx('ul', { className: 'divide-y divide-(--ui-stroke-secondary)', children: installations.map(item => {
      const checked = checks[item.skill_id]
      const updateAvailable = checked?.result?.state === 'update_available'
      const checkStatus = checked?.error
        ? `Update check unavailable: ${checked.error}`
        : updateAvailable
          ? `v${checked.result.latest_version || '?'} is available. Review is a separate exact-version step.`
          : checked?.result?.state === 'current'
            ? 'This installation is current.'
            : checked?.result
              ? `Update unavailable: ${checked.result.reason || checked.result.state || 'the service did not return a reviewable update.'}`
              : 'Update review unavailable until you check for updates.'
      const preservationBlocked = item.modified && !preserve
      const removed = item.state === 'removed'
      return jsxs('li', { className: 'gap-3 py-3', style: { alignItems: 'center', display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto' }, children: [
        jsxs('div', { className: 'min-w-0 flex-1', children: [
          jsx('div', { className: 'text-sm font-medium', children: label(item) }),
          jsx('div', { className: 'text-xs text-(--ui-text-tertiary)', children: removed
            ? `${text(item.status_text || 'Removed from this computer outside Wisdom')} · v${item.version || '?'} was installed`
            : `Installed v${item.version || '?'}${item.modified ? ' · local edits detected · preservation required' : ''}` }),
          jsx('p', { 'aria-live': 'polite', className: 'text-xs text-(--ui-text-tertiary)', style: { overflowWrap: 'anywhere' }, children: removed ? 'Install it again from the team library.' : preservationBlocked ? 'Update review unavailable: enable preservation to protect local edits.' : checkStatus }),
          jsx(OperationOutcome, { kind: outcome?.kind === 'uninstall' ? 'Uninstall' : 'Update', result: outcome?.skill_id === item.skill_id ? outcome : null })
        ] }),
        jsxs('div', { className: 'flex items-center justify-end gap-2', style: { flexWrap: 'wrap' }, children: [
          removed ? null : jsx(Button, { disabled: check.isPending, loading: check.isPending, onClick: () => check.mutate(item), size: 'sm', type: 'button', variant: 'secondary', children: checked?.transient ? 'Retry' : 'Check for updates' }),
          jsx(Button, { disabled: uninstall.isPending, onClick: () => uninstall.mutate(item), size: 'sm', type: 'button', variant: 'secondary', children: 'Remove' })
        ] })
      ] }, item.skill_id)
    }) }),
    review?.operation === 'update' ? jsx(ReviewAcknowledgements, { busy: reReview.isPending, kind: 'update', onChange: setAcknowledgements, onReview: () => reReview.mutate(review), review, value: acknowledgements }) : null,
    review ? jsx(ReviewPanel, { acknowledgements, busy: confirm.isPending, kind: review.operation, onCancel: () => setReview(null), onConfirm: () => confirm.mutate(review), review }) : null,
    jsx(SetupPermission, { pending: setupPermission, busy: runSetup.isPending, onDefer: () => setSetupPermission(null), onRun: () => runSetup.mutate(setupPermission) }),
    jsx(OperationOutcome, { kind: outcome?.kind === 'uninstall' ? 'Uninstall' : 'Update', result: outcome && !installations.some(item => item.skill_id === outcome.skill_id) ? outcome : null })
  ] })
}

function Settings({ bootstrap, client, lifecycle, viewId }) {
  const queryClient = useQueryClient()
  const settings = useQuery(queryOptions(
    ['settings', lifecycle.key],
    () => client.rest(`/settings?view_id=${encodeURIComponent(viewId)}`)
  ))
  const current = settings.data || {}
  const mode = current.delivery_mode || bootstrap?.settings?.notifications?.delivery_mode || 'agent'
  const setMode = useCurrentMutation(client, lifecycle, next => client.rest('/settings/mode', {
    method: 'PATCH', body: requestBody(viewId, { mode: next, expected_mode: mode })
  }), async (_result, token, isCurrent) => {
    await Promise.all([
      queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'bootstrap', lifecycle.key] }),
      queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'settings', lifecycle.key] })
    ])
    if (isCurrent(token)) host.notify({ kind: 'success', message: 'Recommendation setting updated' })
  }, 'Recommendation setting was not changed')
  const mute = useCurrentMutation(client, lifecycle, duration => client.rest('/settings/mute', {
    method: 'PATCH',
    body: requestBody(viewId, { control_id: String(current.mute_control.revision), duration })
  }), async (_result, token, isCurrent) => {
    await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'settings', lifecycle.key] })
    if (isCurrent(token)) host.notify({ kind: 'success', message: 'Your notification mute was updated' })
  }, 'Your notification mute was not changed')
  const muteState = current.gateway_mute
  const muteControl = current.mute_control
  if (settings.error && isUnavailable(settings.error)) return jsx(ReadFailure, { error: settings.error, title: 'Settings unavailable', onRetry: () => settings.refetch() })
  return jsxs('div', { className: 'space-y-6', children: [
    jsx(Section, { title: 'Recommendations', description: mode === 'fixed'
      ? 'Off: proactive Wisdom recommendations are paused. You can still browse and review skills here.'
      : 'On: Wisdom may show useful skill and update recommendations.', children:
      jsxs('div', { className: 'flex gap-2', children: [
        jsx(Button, { disabled: current.mode_writable === false || mode === 'agent' || setMode.isPending, onClick: () => setMode.mutate('agent'), size: 'sm', type: 'button', variant: mode === 'agent' ? 'secondary' : 'ghost', children: 'On' }),
        jsx(Button, { disabled: current.mode_writable === false || mode === 'fixed' || setMode.isPending, onClick: () => setMode.mutate('fixed'), size: 'sm', type: 'button', variant: mode === 'fixed' ? 'secondary' : 'ghost', children: 'Off' })
      ] })
    }),
    jsx(Section, { title: 'Mute recommendations for you', description: 'Pause sharing suggestions and skill recommendations for you, not your teammates. You can still browse and install skills.', children: settings.error
      ? jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: `Mute unavailable: ${text(settings.error?.message || settings.error)}` })
      : !settings.data
        ? jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: 'Loading current mute setting…' })
        : jsxs('div', { className: 'space-y-3', children: [
            jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: muteState?.muted
              ? `Recommendations are muted${muteState?.muted_until ? ` until ${muteState.muted_until}` : ''}.`
              : 'Recommendations are on for you.' }),
            muteControl ? jsxs('div', { className: 'flex flex-wrap gap-2', children: [
              jsx(Button, { disabled: mute.isPending, onClick: () => mute.mutate('1_day'), size: 'sm', type: 'button', variant: 'secondary', children: 'Mute for 1 day' }),
              jsx(Button, { disabled: mute.isPending, onClick: () => mute.mutate('1_week'), size: 'sm', type: 'button', variant: 'secondary', children: 'Mute for 1 week' }),
              jsx(Button, { disabled: mute.isPending, onClick: () => mute.mutate('30_days'), size: 'sm', type: 'button', variant: 'secondary', children: 'Mute for 30 days' }),
              jsx(Button, { disabled: mute.isPending, onClick: () => mute.mutate('forever'), size: 'sm', type: 'button', variant: 'secondary', children: 'Mute indefinitely' }),
              jsx(Button, { disabled: mute.isPending || muteState?.muted !== true, onClick: () => mute.mutate(null), size: 'sm', type: 'button', variant: 'secondary', children: 'Unmute' })
            ] }) : jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: 'Mute controls are unavailable here.' })
          ] })
    })
  ] })
}

function Contributions({ client, lifecycle, viewId, shareSuggestions = false, onOpenCatalog }) {
  const queryClient = useQueryClient()
  const [skillName, setSkillName] = useState('')
  const [draft, setDraft] = useState(null)
  const [preparedReview, setPreparedReview] = useState(null)
  const [editor, setEditor] = useState(null)
  const [savedEditor, setSavedEditor] = useState(null)
  const dirty = editor !== null && JSON.stringify(editor) !== JSON.stringify(savedEditor)
  const [savedNotice, setSavedNotice] = useState(false)
  const [warningAccepted, setWarningAccepted] = useState(false)
  const [keptDraft, setKeptDraft] = useState(null)
  const [review, setReview] = useState(null)
  const [outcome, setOutcome] = useState(null)
  const [thanked, setThanked] = useState(false)
  // Sharing suggestions ship only in a release whose backend exposes them.
  const candidates = useQuery(queryOptions(
    ['candidates', lifecycle.key],
    () => client.rest(`/candidates?view_id=${encodeURIComponent(viewId)}`),
    shareSuggestions
  ))
  const savedDrafts = useQuery(queryOptions(
    ['drafts', lifecycle.key],
    () => client.rest(`/drafts?view_id=${encodeURIComponent(viewId)}`)
  ))
  const acceptDraft = value => {
    setDraft(value)
    setPreparedReview(null)
    setEditor(null)
    setSavedNotice(false)
    setWarningAccepted(false)
    setKeptDraft(null)
    setReview(null)
    setOutcome(null)
    setThanked(false)
  }
  // A chat card's Confirm share prepared this draft: open it like Resume.
  useShareHandoff(lifecycle, () => {
    const offered = shareHandoff.take(lifecycle)
    if (offered?.draft_id) acceptDraft({ draft_id: offered.draft_id, name: offered.name })
  })
  const prepareCandidate = useCurrentMutation(client, lifecycle, async item => ({
    ...await client.rest(`/candidates/${encodeURIComponent(item.event_id)}/prepare`, {
      method: 'POST', body: requestBody(viewId)
    }), name: label(item)
  }), acceptDraft, 'Could not prepare a private draft — nothing was uploaded or shared')
  const notNow = useCurrentMutation(client, lifecycle, item => client.rest(`/candidates/${encodeURIComponent(item.event_id)}/not-now`, {
    method: 'POST', body: requestBody(viewId)
  }), async () => {
    await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'candidates', lifecycle.key] })
  }, 'Could not save Not now')
  const prepare = useCurrentMutation(client, lifecycle, async () => ({
    ...await client.rest('/drafts/prepare', {
      method: 'POST', body: requestBody(viewId, { skill_name: skillName.trim() })
    }), name: skillName.trim()
  }), acceptDraft, 'Share preparation failed — nothing was uploaded or shared')
  const inspectDraft = () => draftInspect(client, viewId, draft.draft_id)
  const reviewPrepared = (draftId, hashes) => draftReview(client, viewId, draftId, hashes)
  const inspect = useCurrentMutation(client, lifecycle, async () => {
    const inspected = await inspectDraft()
    const reviewed = await reviewPrepared(draft.draft_id, inspected.expected_hashes)
    return { inspected, reviewed }
  }, ({ inspected, reviewed }) => {
    const nextEditor = {
      author_description: text(inspected.author_description),
      files: (Array.isArray(inspected.files) ? inspected.files : []).map(file => ({ ...saveReadyFile(file), _label: text(file.path) })),
      expected_hashes: inspected.expected_hashes
    }
    setEditor(nextEditor)
    setSavedEditor(nextEditor)
    setPreparedReview(reviewed)
    setSavedNotice(false)
    setWarningAccepted(false)
  }, 'Could not inspect the prepared draft')
  const save = useCurrentMutation(client, lifecycle, async () => {
    const payload = {
      author_description: editor.author_description,
      files: editor.files.map(saveReadyFile),
      expected_hashes: editor.expected_hashes
    }
    const saved = await client.rest(`/drafts/${encodeURIComponent(draft.draft_id)}`, {
      method: 'PUT', body: requestBody(viewId, payload)
    })
    const reviewed = await reviewPrepared(draft.draft_id, saved.hashes)
    return { payload, reviewed }
  }, ({ payload, reviewed }) => {
    const nextEditor = { ...payload, files: payload.files.map(file => ({ ...file, _label: text(file.path) })), expected_hashes: reviewed.hashes }
    setEditor(nextEditor)
    setSavedEditor(nextEditor)
    setPreparedReview(reviewed)
    setSavedNotice(true)
    setWarningAccepted(false)
    setReview(null)
  }, 'Could not save and re-review the prepared draft')
  const publicationReview = useCurrentMutation(client, lifecycle, async () => {
    if (dirty) throw new Error('Save and re-review or discard unsaved edits before continuing.')
    return sharingReview(client, viewId, draft, { warningAccepted })
  }, value => { setOutcome(null); setThanked(false); setReview(value) }, 'Could not prepare the publication review')
  const publish = useCurrentMutation(client, lifecycle, async current => ({
    result: await client.rest('/publication/confirm', {
      method: 'POST', body: requestBody(viewId, { receipt: current.receipt })
    }),
    name: label(current)
  }), ({ result, name }) => {
    setReview(null)
    const named = { ...(result || { state: 'unknown' }), name }
    const shared = sharedMessage(result, name)
    if (shareConfirmed(result, name)) {
      setThanked(true)
    } else if (shared) {
      host.notify({ kind: 'success', message: shared })
    } else {
      setOutcome(named)
    }
  }, 'Publication was not completed')
  const warningRequired = hasReviewableWarnings(preparedReview)
  const warningFindings = safeWarningFindings(preparedReview)
  const busy = prepare.isPending || prepareCandidate.isPending || notNow.isPending || inspect.isPending || save.isPending || publicationReview.isPending || publish.isPending
  const shareCandidates = Array.isArray(candidates.data?.candidates) ? candidates.data.candidates : []
  const localDrafts = Array.isArray(savedDrafts.data?.drafts) ? savedDrafts.data.drafts : []
  const keepDraft = () => {
    if (dirty || busy) return
    setKeptDraft(label(draft))
    setReview(null)
    setDraft(null)
    setPreparedReview(null)
    setEditor(null)
    setSavedNotice(false)
    setWarningAccepted(false)
    queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'drafts', lifecycle.key] })
  }
  const transientRead = [candidates.error, savedDrafts.error].find(isUnavailable)
  if (transientRead) return jsx(ReadFailure, { error: transientRead, title: 'Sharing data unavailable', onRetry: () => {
    if (candidates.error) candidates.refetch()
    if (savedDrafts.error) savedDrafts.refetch()
  } })
  return jsxs('div', { className: 'space-y-5', children: [
    shareCandidates.length ? jsx(Section, { title: 'Worth sharing with your team', description: 'These suggestions come from local use and refinement signals. Share only prepares a private draft for your review.', children:
      jsx('ul', { className: 'divide-y divide-(--ui-stroke-secondary)', children: shareCandidates.map(item =>
        jsxs('li', { 'data-testid': `share-candidate-${item.event_id}`, className: 'gap-3 py-3', style: { alignItems: 'center', display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto' }, children: [
          jsxs('div', { className: 'min-w-0', children: [
            jsx('div', { className: 'text-sm font-medium', children: label(item) }),
            jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: describeCandidate(item) })
          ] }),
          jsxs('div', { className: 'flex flex-wrap justify-end gap-2', children: [
            jsx(Button, { disabled: busy || dirty, onClick: () => { if (!dirty) prepareCandidate.mutate(item) }, size: 'sm', type: 'button', children: 'Share' }),
            jsx(Button, { disabled: busy, onClick: () => notNow.mutate(item), size: 'sm', type: 'button', variant: 'ghost', children: 'Not now' })
          ] })
        ] }, item.event_id)
      ) })
    }) : null,
    candidates.error ? jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: `Sharing suggestions unavailable: ${text(candidates.error?.message || candidates.error)}` }) : null,
    jsx('p', { className: 'text-xs leading-5 text-(--ui-text-tertiary)', children: 'Preparing a skill stays local and private. Review its files and warnings before choosing Share.' }),
    jsxs('div', { className: 'flex gap-2', children: [
      jsx(Input, { 'aria-label': 'Local skill name', onChange: event => setSkillName(event.target.value), placeholder: 'Local skill name', value: skillName }),
      jsx(Button, { disabled: !skillName.trim() || dirty || busy, loading: prepare.isPending, onClick: () => prepare.mutate(), type: 'button', children: 'Share' })
    ] }),
    localDrafts.length ? jsx(Section, { title: 'Saved local drafts', children:
      jsx('ul', { className: 'divide-y divide-(--ui-stroke-secondary)', children: localDrafts.map(item =>
        jsxs('li', { className: 'flex items-center justify-between gap-3 py-2', children: [
          jsxs('div', { className: 'min-w-0', children: [
            jsx('span', { className: 'text-sm font-medium', children: label(item) }),
            item.updated_at && !Number.isNaN(Date.parse(item.updated_at))
              ? jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: `Saved ${new Date(item.updated_at).toLocaleString()}` }) : null
          ] }),
          jsx(Button, { disabled: busy || dirty || !item.draft_id || label(item) === 'Name unavailable',
            onClick: () => acceptDraft({ draft_id: item.draft_id, name: label(item) }),
            size: 'sm', type: 'button', variant: 'secondary', children: 'Resume' })
        ] }, item.draft_id)
      ) }) }) : null,
    savedDrafts.error ? jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: 'Saved drafts are unavailable right now.' }) : null,
    keptDraft ? jsxs(Section, { title: 'Draft kept', children: [
      jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: `${keptDraft} was kept locally. Nothing was shared. Select Resume to continue later.` })
    ] }) : null,
    draft ? jsxs(Section, { title: 'Private draft', children: [
      jsx(KeyValue, { name: 'skill', value: label(draft) }),
      jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', children: 'Nothing has been uploaded. The original skill is unchanged.' }),
      jsxs('div', { className: 'flex flex-wrap gap-2', children: [
        jsx(Button, { disabled: dirty || busy, onClick: () => inspect.mutate(), size: 'sm', type: 'button', variant: 'secondary', children: 'Review and edit exact files' }),
        jsx(Button, { disabled: dirty || busy || (warningRequired && (!warningFindings.length || !warningAccepted)), onClick: () => publicationReview.mutate(), size: 'sm', type: 'button', children: 'Continue to sharing review' }),
        jsx(Button, { disabled: dirty || busy, onClick: keepDraft, size: 'sm', type: 'button', variant: 'secondary', children: 'Keep draft and exit' })
      ] })
    ] }) : null,
    preparedReview ? jsxs(Section, { title: 'Exact local package review', children: [
      jsx(KeyValue, { name: 'author copy', value: preparedReview.author_description }),
      jsx(KeyValue, { name: 'copy source', value: preparedReview.copy_provenance_line }),

      jsx(CheckSummary, { title: 'Local package scanner', check: preparedReview.local_scan, authority: 'Local scan' }),
      jsx(CheckSummary, { title: 'Local security and upload gate', check: preparedReview.security_check, authority: 'Local security' }),
      warningRequired ? jsxs('section', { className: 'space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
        jsx('h4', { className: 'text-xs font-semibold', children: 'Material scanner warnings' }),
        jsx(FindingList, { items: warningFindings, empty: 'Warning details are unavailable; acknowledgement is blocked.' }),
        warningFindings.length ? jsxs('label', { className: 'flex items-start gap-2 text-xs', children: [
          jsx(Checkbox, { 'aria-label': 'Acknowledge displayed scanner warnings for this exact package', checked: warningAccepted, onCheckedChange: value => setWarningAccepted(value === true) }),
          'Acknowledge the displayed scanner warnings for this exact package.'
        ] }) : null
      ] }) : null,
      jsx(FileManifest, { files: preparedReview.files, showContent: true }),
      dirty ? jsxs('div', { className: 'space-y-2', children: [
        jsx('p', { 'aria-live': 'polite', className: 'text-xs text-(--ui-text-secondary)', children: 'Unsaved changes stay only in this page. Save and re-review or discard them before continuing or keeping the draft.' }),
        jsx(Button, { disabled: busy, onClick: () => setEditor(savedEditor), size: 'sm', type: 'button', variant: 'secondary', children: 'Discard unsaved edits' })
      ] }) : null,
      editor ? jsx('fieldset', { disabled: busy, className: 'min-w-0 border-0 p-0', children: jsx(PreparedEditor, { draftId: draft?.draft_id, draftName: label(draft), editor, onChange: value => { setEditor(value); setSavedNotice(false); setReview(null); setWarningAccepted(false) }, onSave: () => save.mutate(), saving: save.isPending }) }) : null,
      savedNotice ? jsx('p', { 'aria-live': 'polite', className: 'text-xs text-(--ui-text-secondary)', children: 'Draft saved and re-reviewed. Nothing was uploaded.' }) : null
    ] }) : null,
    review ? jsx(ReviewPanel, { busy: publish.isPending, kind: 'publication', onCancel: keepDraft, onConfirm: () => publish.mutate(review), review }) : null,
    thanked ? jsx(SharedThanks, { onOpen: onOpenCatalog }) : null,
    jsx(OperationOutcome, { kind: 'Publication', result: outcome })
  ] })
}

// Confirm share on a chat card prepares the private draft; the page opens its review the same
// way Resume opens a saved draft. Bound to the connection and profile that prepared it.
const shareHandoff = {
  value: null,
  listeners: new Set(),
  offer(value) { this.value = value; for (const listener of this.listeners) listener() },
  matches(identity) {
    return Boolean(this.value && this.value.connectionId === identity.connectionId && this.value.profile === identity.profile)
  },
  take(identity) {
    if (!this.matches(identity)) return null
    const value = this.value
    this.value = null
    return value
  },
  subscribe(listener) { this.listeners.add(listener); return () => this.listeners.delete(listener) }
}

function useShareHandoff(identity, onOffer) {
  const latest = useRef(onOffer)
  latest.current = onOffer
  useEffect(() => {
    const check = () => { if (shareHandoff.matches(identity)) latest.current() }
    check()
    return shareHandoff.subscribe(check)
  }, [identity.connectionId, identity.profile])
}

function SuggestionCardView({ busy, card, children, onChoose, testId = 'wisdom-share-card' }) {
  const rawItems = Array.isArray(card?.items) ? card.items : []
  // The confirmation replaces only the legacy success line, never a warning.
  const items = card?.thanks === true ? rawItems.filter(item => item?.title !== 'Shared' || item?.detail !== 'Available to your team.') : rawItems
  const actions = Array.isArray(card?.actions) ? card.actions : []
  const control = action => jsx(Button, { disabled: busy, onClick: () => onChoose(action.choice), size: action.link ? 'inline' : 'sm', type: 'button', variant: action.link ? 'link' : action.primary ? 'default' : 'secondary', children: text(action.label) }, action.choice)
  const buttons = actions.filter(action => !action.link)
  const links = actions.filter(action => action.link)
  return jsxs('section', { 'data-testid': testId, className: 'my-2 max-w-xl space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3', children: [
    jsx('h3', { className: 'text-sm font-semibold text-(--ui-text-primary)', children: text(card?.title) }),
    card?.summary ? jsx('p', { className: 'text-xs leading-5 text-(--ui-text-secondary)', children: text(card.summary) }) : null,
    ...items.map((item, index) => jsxs('div', { className: 'space-y-1', children: [
      jsx('div', { className: 'text-sm font-medium', children: text(item?.title) }),
      ...text(item?.detail).split('\n').filter(Boolean).map((line, at) =>
        jsx('p', { className: 'text-xs leading-5 text-(--ui-text-tertiary)', children: line }, at))
    ] }, index)),
    children,
    card?.prompt ? jsx('p', { className: 'text-sm text-(--ui-text-primary)', children: text(card.prompt) }) : null,
    buttons.length ? jsx('div', { className: 'flex flex-wrap justify-end gap-2 pt-1', children: buttons.map(control) }) : null,
    links.length ? jsx('div', { className: 'flex justify-end', children: links.map(control) }) : null,
    card?.thanks === true ? jsx(SharedThanks, { onOpen: () => host.navigate(WISDOM_ROUTE) }) : null,
    card?.notice ? jsx('p', { className: 'text-xs text-(--ui-text-quaternary)', children: text(card.notice) }) : null
  ] })
}

const fileCount = files => Array.isArray(files) ? `${files.length} file${files.length === 1 ? '' : 's'}` : 'Unavailable'

// Share on the suggestion card uses Contribute's exact review and publication routes.
// Local and Gateway warnings are acknowledged against the facts displayed in this card.
function InCardShare({ busy, card, client, freshView, lifecycle, onDone, onFindings, onKeep }) {
  const name = text(card.skill)
  const [accepted, setAccepted] = useState(false)
  const gateway = card.state === 'review_required'
  const review = useQuery(queryOptions(['share-card-review', lifecycle.key, card.draft_id, card.operation_id], async () => {
    const viewId = await freshView()
    const value = gateway
      ? await client.rest(`/publication/${encodeURIComponent(card.operation_id)}/gateway-review?view_id=${encodeURIComponent(viewId)}`)
      : await sharingReview(client, viewId, { draft_id: card.draft_id, name }, { stopAtWarnings: true })
    return { ...value, name, view_id: viewId }
  }))
  const publish = useCurrentMutation(client, lifecycle, async (displayed, token, isCurrent) => {
    const requiresAcknowledgement = gateway || displayed.warnings
    let current = displayed
    if (requiresAcknowledgement) {
      if (!accepted) throw new Error('Acknowledge the displayed warnings before sharing.')
      current = gateway
        ? await client.rest('/publication/review', { method: 'POST', body: requestBody(displayed.view_id, { draft_id: card.operation_id, accept_warnings: true }) })
        : await sharingReview(client, displayed.view_id, { draft_id: card.draft_id, name }, { warningAccepted: true })
      assertSameShareReview(displayed, current, gateway)
    }
    if (!isCurrent(token)) throw Object.assign(new Error('This review is no longer current.'), { stale: true })
    if (reviewProblems(current, 'publication').length) throw new Error('This skill is not cleared for sharing.')
    return client.rest('/publication/confirm', {
      method: 'POST', body: requestBody(displayed.view_id, { receipt: current.receipt })
    })
  }, async result => {
    // The reread card reports the outcome; the toast is only a fallback when it could not settle.
    const shared = sharedMessage(result, name)
    let settled = false
    try { settled = (await onDone()) === 'settled' } finally { if (shared && !settled) host.notify({ kind: 'success', message: shared }) }
  }, 'Publication was not completed', error => {
    setAccepted(false)
    if (!error?.stale) { review.refetch(); onDone() }
  })
  const value = review.data
  const working = busy || publish.isPending || review.isFetching
  const header = { title: card.title, summary: card.summary }
  if (review.isPending) return jsx(SuggestionCardView, { busy: true, card: { ...header, notice: 'Preparing the share review.' } })
  if (review.error) {
    return jsx(SuggestionCardView, { busy: working, card: header, children: jsxs('div', { className: 'space-y-2', children: [
      jsx('p', { className: 'text-xs leading-5 text-(--ui-text-secondary)', children: isUnavailable(review.error) ? UNAVAILABLE_MESSAGE : "Couldn't prepare the share review." }),
      jsxs('div', { className: 'flex justify-end gap-2 pt-1', children: [
        jsx(Button, { disabled: working, onClick: onKeep, size: 'sm', type: 'button', variant: 'secondary', children: 'Cancel' }),
        jsx(Button, { disabled: working, onClick: () => review.refetch(), size: 'sm', type: 'button', children: 'Try again' })
      ] })
    ] }) })
  }
  const warningRequired = gateway || value?.warnings === true
  const findings = gateway ? value?.server_checks?.security_check?.findings : safeWarningFindings(value)
  const warningComplete = Array.isArray(findings) && findings.length > 0
  const problems = warningRequired ? sharePreviewProblems(value, gateway) : reviewProblems(value, 'publication')
  const handling = card.handling?.[value?.publication_mode] || 'Your team policy controls publication.'
  return jsx(SuggestionCardView, { busy: working, card: { title: '📤 Share skill', summary: text(value?.drafted_description || value?.description || value?.author_description) || 'Description unavailable' }, children: jsxs('div', { className: 'space-y-2', children: [
    jsx(KeyValue, { name: 'Skill', value: name }),
    jsx(KeyValue, { name: 'Files', value: fileCount(value?.files) }),
    jsx(InlineShareFiles, { files: value?.files }),
    jsx(CheckSummary, { title: 'Local package scanner', check: scanGuard(value), authority: 'Local scan', compact: true }),
    jsx(CheckSummary, { title: 'Local security and upload gate', check: value?.security_check, authority: 'Local security', compact: true }),
    jsx(ProfessionalismSummary, { title: 'Professionalism review', check: value?.professionalism_check, authority: 'Assessment', compact: true }),
    gateway ? jsx(CheckSummary, { title: 'Gateway security scan', check: value?.server_checks?.security_check, authority: 'Gateway' }) : null,
    warningRequired ? jsxs('div', { className: 'space-y-2', children: [
      jsx(FindingList, { items: findings, empty: 'Warning details are unavailable; sharing is blocked.' }),
      warningComplete ? jsxs('label', { className: 'flex items-start gap-2 text-xs', children: [
        jsx(Checkbox, { 'aria-label': `Acknowledge displayed ${gateway ? 'Gateway' : 'scanner'} warnings for this exact package`, checked: accepted, disabled: working, onCheckedChange: next => setAccepted(next === true) }),
        'I have read these warnings for this exact package.'
      ] }) : null
    ] }) : null,
    problems.length ? jsx(StringList, { items: problems }) : null,
    jsx('p', { className: 'text-xs leading-5 text-(--ui-text-tertiary)', children: gateway ? 'Uploaded privately. Nothing has been shared with your team.' : handling }),
    jsxs('div', { className: 'flex justify-end gap-2 pt-1', children: [
      jsx(Button, { disabled: working, onClick: onKeep, size: 'sm', type: 'button', variant: 'secondary', children: 'Cancel' }),
      jsx(Button, { disabled: working || problems.length > 0 || (warningRequired && (!warningComplete || !accepted)), loading: publish.isPending, onClick: () => publish.mutate(value), size: 'sm', type: 'button', children: 'Share' })
    ] }),
    jsx('a', { href: WISDOM_ROUTE, className: 'text-xs text-(--ui-accent)', onClick: event => { event.preventDefault(); if (!working) onFindings() }, children: 'Open in Wisdom' })
  ] }) })
}

function InlineShareFiles({ files }) {
  return jsx('div', { className: 'space-y-1', children: (Array.isArray(files) ? files : []).map(file =>
    jsxs('details', { children: [
      jsx('summary', { className: 'cursor-pointer break-all font-mono text-xs', children: file.path }),
      jsx(FileManifest, { files: [file], showContent: true })
    ] }, file.path)) })
}

function sharePreviewProblems(value, gateway) {
  const problems = reviewProblems(value, 'publication', {}, true)
  if (gateway && !text(value?.gateway_evidence_hash)) problems.push('Gateway evidence is unavailable.')
  return problems
}

function assertSameShareReview(displayed, current, gateway) {
  if (!['content', 'author_description', 'package_manifest'].every(key => text(displayed?.hashes?.[key]) && displayed.hashes[key] === current?.hashes?.[key])) {
    throw new Error('The exact package changed. Review it again before sharing.')
  }
  if (gateway ? displayed.gateway_evidence_hash !== current.gateway_evidence_hash : warningIdentity(displayed) !== warningIdentity(current)) {
    throw new Error('The scanner findings changed. Review them again before sharing.')
  }
}

// One suggestion card's wiring, shared by the share and install cards: the owning chat, the
// owner-bound read, the choice route and the answered state that clears with the lifecycle.
function useSuggestionCard({ attrs, client, kind, sessionId, streaming }) {
  const connectionId = useValue(host.state.connectionId) || ''
  const profile = useValue(host.state.profile) || 'default'
  const gateway = useValue(host.state.gateway) || 'unknown'
  const tracker = useRef({ generation: 0, gateway: null, manualGeneration: -1, mounted: true, signature: null }).current
  tracker.mounted = true
  const epoch = useSyncExternalStore(client.listen, client.epoch, client.epoch)
  const lifecycle = { ...lifecycleFor({ connectionId, profile }, gateway, epoch, tracker), mounted: () => tracker.mounted && epoch === client.epoch() }
  useEffect(() => () => { tracker.mounted = false }, [tracker])
  const queryClient = useQueryClient()
  const [answered, setAnswered] = useState(null)
  // Attributes are model output: only an id of the shape the backend issues is used. Hosts before
  // the owning-chat prop omit sessionId; the focused chat is used and the backend still refuses
  // any chat other than the one the suggestion was made in.
  const id = typeof attrs?.id === 'string' && SUGGESTION_ID.test(attrs.id) ? attrs.id : null
  const owner = sessionId === undefined
    ? host.state.focusedStoredSessionId?.get?.() || host.state.focusedSessionId?.get?.()
    : sessionId
  const session = typeof owner === 'string' && owner ? owner : null
  lifecycle.key = JSON.stringify([lifecycle.key, epoch, session, id])
  const currentKey = useRef(null)
  currentKey.current = lifecycle.key
  const ready = !streaming && Boolean(id && session && connectionId) && gateway === 'open' && client.active()
  const key = [kind, lifecycle.key, session, id]
  // A fresh owner-bound view for each read and each answer: the card can sit in the transcript
  // longer than a view lives.
  const freshView = async () => {
    const view = await client.rest('/views', { method: 'POST' })
    if (!lifecycle.mounted() || currentKey.current !== lifecycle.key) throw Object.assign(new Error(STALE_CONTROL_MESSAGE), { stale: true })
    return view.view_id
  }
  // Carry the login-bound view into the review. Opening another one at that
  // boundary could register an installation under a different account.
  const card = useQuery(queryOptions(key, async () => {
    const view = await freshView()
    const value = await client.rest(`/suggestions/${encodeURIComponent(id)}?view_id=${encodeURIComponent(view)}&session_id=${encodeURIComponent(session)}`)
    return { ...value, reviewView: view }
  }, ready))
  const [failed, setFailed] = useState(false)
  const choose = useCurrentMutation(client, lifecycle, async choice => {
    const view = await freshView()
    const value = await client.rest(`/suggestions/${encodeURIComponent(id)}/choice`, {
      method: 'POST', body: requestBody(view, { session_id: session, choice })
    })
    return { ...value, reviewView: view }
  }, value => {
    setFailed(false)
    queryClient.setQueryData([...ROOT_KEY, ...key], value)
    setAnswered({ key: lifecycle.key, value })
  }, CHOICE_FAILED, error => { if (!error?.stale && lifecycle.mounted()) { setFailed(true); card.refetch() } })
  // After an action, or a failed one, the server's card says how it ended (reloads see the same).
  // Keep the current in-card state mounted until refetch resolves so it never flashes back to pending.
  const reread = async () => {
    const readKey = lifecycle.key
    const next = await card.refetch()
    if (next?.data) setAnswered({ key: readKey, value: next.data })
    else setAnswered(null)
    return next?.isSuccess ? next.data?.state : undefined
  }
  const loaded = (answered?.key === lifecycle.key ? answered.value : null) || card.data
  // A failed answer says so in the card, which stays answerable.
  const shown = loaded ? (failed ? { ...loaded, notice: CHOICE_FAILED } : loaded) : null
  return { card, choose, connectionId, freshView: () => shown.reviewView, id, lifecycle, profile, ready, reread, session, shown }
}

function ShareSuggestionCard({ attrs, client, sessionId, streaming }) {
  const { card, choose, connectionId, freshView, id, lifecycle, profile, ready, reread, session, shown } =
    useSuggestionCard({ attrs, client, kind: 'share-card', sessionId, streaming })
  const focused = useValue(host.state.focusedSessionId)
  const stored = useValue(host.state.focusedStoredSessionId)
  const resumed = useRef(null)
  const here = ready && (session === focused || session === stored)
  const intent = JSON.stringify([connectionId, profile, session, id])
  const stale = client.intents.has(intent) && client.intents.get(intent) !== client.epoch()
  useEffect(() => {
    if (shown?.state === 'connect' && lifecycle.mounted() && !stale) client.intents.set(intent, client.epoch())
  }, [client, intent, lifecycle, shown, stale])
  useAccountReturn(here && shown?.state === 'connect', reread)
  useEffect(() => {
    if (!here || stale || !lifecycle.mounted() || card.error || shown?.state !== 'resume_ready' ||
        choose.isPending || resumed.current === lifecycle.key || inSettings()) return
    resumed.current = lifecycle.key
    choose.mutate('continue')
  }, [here, stale, lifecycle, card.error, shown, choose])
  const openReview = value => {
    shareHandoff.offer({ connectionId, profile, draft_id: value.draft_id, name: text(value.skill) })
    host.navigate(WISDOM_ROUTE)
  }
  if (!ready) return null
  // Unknown here, another chat's or no longer current: the messaging cards' stale-control line.
  if (card.error) return jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: isUnavailable(card.error) ? UNAVAILABLE_MESSAGE : STALE_CONTROL_MESSAGE })
  if (!shown) return null
  if (stale && ['connect', 'resume_ready'].includes(shown.state)) return jsx('p', { children: STALE_CONTROL_MESSAGE })
  if (shown.state === 'connect') {
    return jsx(AccountAccess, { client, lifecycle, state: 'signed_out', onCancel: () => choose.mutate('dismiss') }, lifecycle.key)
  }
  if (shown.state === 'resume_ready') {
    return jsx('p', { children: shown.notice || 'Checking the original skill for review…' })
  }
  if (['confirmed', 'review_required'].includes(shown.state) && shown.draft_id) {
    return jsx(InCardShare, { busy: choose.isPending, card: shown, client, freshView, lifecycle, onFindings: () => openReview(shown), onKeep: () => choose.mutate('keep'), onDone: reread }, `${lifecycle.key}:${session}:${id}:${shown.state}`)
  }
  return jsx(SuggestionCardView, {
    busy: choose.isPending, card: shown,
    onChoose: choice => { if (['share', 'dismiss', 'never', 'resume'].includes(choice)) choose.mutate(choice) }
  })
}

// The install suggestion card. Install posts `install` (the backend rereads the recommended row;
// a changed one settles the card as stale), and a `confirmed` row hosts the catalog's exact
// install review in the card: `POST /install/review` against the row's reference, the same
// acknowledgements, `POST /install/confirm` through the view that froze the receipt, then
// `installed` settles the row. Setup commands stay a separate consent, also in the card.
function InstallSuggestionCard({ attrs, client, sessionId, streaming }) {
  const { card, choose, freshView, id, lifecycle, ready, session, shown } =
    useSuggestionCard({ attrs, client, kind: 'install-card', sessionId, streaming })
  const [setup, setSetup] = useState(null)
  useEffect(() => () => setSetup(null), [lifecycle.key])
  const runSetup = useCurrentMutation(client, lifecycle, pending => client.rest('/install/setup', {
    method: 'POST', body: requestBody(pending.view_id, { receipt: pending.receipt })
  }), () => setSetup(null), 'Could not confirm setup. Check its status before trying again.', () => {
    setSetup(null) // A lost acknowledgement cannot authorize another click.
  })
  if (!ready) return null
  if (card.error) return jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: isUnavailable(card.error) ? UNAVAILABLE_MESSAGE : INSTALL_STALE_MESSAGE })
  if (!shown) return null
  if (shown.state === 'confirmed' && text(shown.reference)) {
    return jsx(InCardInstall, { busy: choose.isPending, card: shown, client, freshView, lifecycle,
      onCancel: () => choose.mutate('cancel'),
      onInstalled: pending => { setSetup(pending); choose.mutate('installed') } }, `${lifecycle.key}:${session}:${id}:${shown.state}`)
  }
  return jsx(SuggestionCardView, {
    testId: 'wisdom-install-card', busy: choose.isPending, card: shown,
    children: jsx(SetupPermission, { pending: setup, busy: runSetup.isPending, onDefer: () => setSetup(null), onRun: () => runSetup.mutate(setup) }),
    onChoose: choice => { if (['install', 'dismiss', 'never'].includes(choice)) choose.mutate(choice) }
  })
}

// Install on the suggestion card uses the catalog's exact review and confirm routes and panels, so
// the facts shown, the acknowledgements and the refusals are the catalog's.
function InCardInstall({ busy, card, client, freshView, lifecycle, onCancel, onInstalled }) {
  const name = text(card.skill) || 'this skill'
  const [acknowledgements, setAcknowledgements] = useState({ warnings: false, partial: false, sensitive: false })
  const [bound, setBound] = useState(null)
  const [outcome, setOutcome] = useState(null)
  const review = useQuery(queryOptions(['install-card-review', lifecycle.key, card.reference], async () => {
    const viewId = await freshView()
    const value = await client.rest('/install/review', { method: 'POST', body: requestBody(viewId, { reference: card.reference, accept_warnings: false }) })
    return { ...value, name: label(value) !== 'Name unavailable' ? label(value) : name, operation: 'install', view_id: viewId }
  }))
  const reReview = useCurrentMutation(client, lifecycle, async current => {
    const next = await client.rest('/install/review', {
      method: 'POST', body: requestBody(current.view_id, { reference: card.reference, accept_warnings: acknowledgements.warnings })
    })
    if (current.content_hash !== next.content_hash || current.manifest_hash !== next.manifest_hash || warningIdentity(current) !== warningIdentity(next)) {
      throw new Error('The exact package or scanner findings changed. Start a fresh review and acknowledge the new facts.')
    }
    return { ...next, name: current.name, operation: 'install', view_id: current.view_id }
  }, setBound, 'Could not bind the package acknowledgements', () => {
    setBound(null)
    setAcknowledgements({ warnings: false, partial: false, sensitive: false })
  })
  const confirm = useCurrentMutation(client, lifecycle, async current => ({
    reviewed: current,
    result: await client.rest('/install/confirm', {
      method: 'POST', body: requestBody(current.view_id, { receipt: current.receipt, accept_partial: acknowledgements.partial })
    })
  }), async ({ reviewed, result }, token, isCurrent) => {
    if (!completedFileChange('install', result)) {
      setOutcome({ ...(result || { state: 'unknown' }), name: reviewed.name })
      return
    }
    const pending = Array.isArray(reviewed.setup_commands) && reviewed.setup_commands.length
      ? { receipt: reviewed.receipt, commands: reviewed.setup_commands, name: reviewed.name, operation: 'install', view_id: reviewed.view_id }
      : null
    onInstalled(pending)
    if (!pending && isCurrent(token)) host.notify({ kind: 'success', message: `✅ ${reviewed.name} installed` })
  }, 'The reviewed package action was not applied')
  const value = bound || review.data
  const working = busy || confirm.isPending || reReview.isPending || review.isFetching
  const header = { title: `📥 Install ${name}`, summary: 'The exact package your team recommends. Nothing is installed until you confirm it.' }
  if (review.isPending) return jsx(SuggestionCardView, { testId: 'wisdom-install-card', busy: true, card: { ...header, notice: 'Preparing the install review.' } })
  if (review.error) {
    return jsx(SuggestionCardView, { testId: 'wisdom-install-card', busy: working, card: header, children: jsxs('div', { className: 'space-y-2', children: [
      jsx('p', { className: 'text-xs leading-5 text-(--ui-text-secondary)', children: isUnavailable(review.error) ? UNAVAILABLE_MESSAGE : "Couldn't prepare the install review." }),
      jsxs('div', { className: 'flex justify-end gap-2 pt-1', children: [
        jsx(Button, { disabled: working, onClick: onCancel, size: 'sm', type: 'button', variant: 'secondary', children: 'Cancel' }),
        jsx(Button, { disabled: working, onClick: () => review.refetch(), size: 'sm', type: 'button', children: 'Try again' })
      ] })
    ] }) })
  }
  return jsx(SuggestionCardView, { testId: 'wisdom-install-card', busy: working, card: header, children: jsxs('div', { className: 'space-y-2', children: [
    jsx(ReviewAcknowledgements, { busy: reReview.isPending, kind: 'install', onChange: setAcknowledgements, onReview: () => reReview.mutate(value), review: value, value: acknowledgements }),
    jsx(ReviewPanel, { acknowledgements, busy: working, kind: 'install', onCancel, onConfirm: () => confirm.mutate(value), review: value }),
    jsx(OperationOutcome, { kind: 'Install', result: outcome })
  ] }) })
}

function wisdomLocation() {
  const route = text(globalThis.window?.location?.hash).replace(/^#/, '')
  const at = route.indexOf('?')
  if ((at < 0 ? route : route.slice(0, at)) !== WISDOM_ROUTE) return null
  const params = new URLSearchParams(at < 0 ? '' : route.slice(at + 1))
  const section = params.get('tab')
  return { entry: params.get('skill') || null, tab: WISDOM_SECTIONS.has(section) ? section : 'catalog' }
}

function wisdomHref(tab, entry = null) {
  if (tab === 'catalog' && !entry) return WISDOM_ROUTE
  return `${WISDOM_ROUTE}?tab=${tab}${entry ? `&skill=${entry}` : ''}`
}

// An entry resolves only for the connection and profile that created it, in this app session.
function rememberRouteSelection(skillId, scope) {
  // Browser history survives a reload. Never reuse an earlier page's first entry.
  const entry = window.crypto.getRandomValues(new Uint32Array(3)).join('')
  routeSelections.set(entry, { scope, skillId })
  if (routeSelections.size > 50) routeSelections.delete(routeSelections.keys().next().value)
  return entry
}

function routeSelection(entry, scope) {
  const row = entry ? routeSelections.get(entry) : null
  return row && row.scope === scope ? row.skillId : null
}

// Null when the page is not the routed one (a split route tile, for example): it then keeps
// local state and never navigates.
function useWisdomLocation() {
  const [location, setLocation] = useState(wisdomLocation)
  useEffect(() => {
    if (!globalThis.window) return
    const read = () => setLocation(current => {
      const next = wisdomLocation()
      return current?.tab === next?.tab && current?.entry === next?.entry ? current : next
    })
    read()
    window.addEventListener('hashchange', read)
    window.addEventListener('popstate', read)
    return () => {
      window.removeEventListener('hashchange', read)
      window.removeEventListener('popstate', read)
    }
  }, [])
  return location
}

function inSettings() {
  return globalThis.window?.location?.hash?.startsWith('#/settings')
}

function useAccountReturn(waiting, refresh) {
  useEffect(() => {
    if (!waiting || !globalThis.window) return
    const back = () => { if (!inSettings()) refresh() }
    window.addEventListener('hashchange', back)
    window.addEventListener('focus', back)
    return () => {
      window.removeEventListener('hashchange', back)
      window.removeEventListener('focus', back)
    }
  }, [waiting, refresh])
}

// The library (Wisdom page and /wisdom popup) explains each access state; the share card keeps its copy.
function AccountAccess({ client, library = false, lifecycle, state, onCancel, onRetry }) {
  if (state !== 'signed_out' && !library) return jsx(EmptyState, { title: state === 'team_disabled'
    ? 'Your team does not have Collective Wisdom enabled.' : 'Collective Wisdom is temporarily unavailable.' })
  if (state === 'team_disabled') return jsx(EmptyState, { title: 'Your team does not have Collective Wisdom enabled.',
    description: "You're signed in to Nous, but the team library is not turned on for this account." })
  if (state !== 'signed_out') return jsxs('div', { className: 'space-y-3', children: [
    jsx(EmptyState, { title: UNAVAILABLE_MESSAGE, description: "Hermes couldn't check your Nous account just now. This is usually temporary." }),
    onRetry ? jsx(Button, { onClick: onRetry, type: 'button', variant: 'secondary', children: 'Try again' }) : null
  ] })
  const connect = () => {
    if (client.active() && lifecycle.mounted() && host.state.connectionId.get() === lifecycle.connectionId &&
        host.state.profile.get() === lifecycle.profile && host.state.gateway.get() === 'open') {
      host.navigate('/settings?tab=providers&pview=accounts')
    }
  }
  return jsx(Section, { title: library ? 'Sign in to see your team library' : 'Sign in to Nous in Accounts, then return here.',
    description: library
      ? "You're not signed in to Nous on this profile. Connect your Nous account in Settings, then return here. Nothing is shared with your team or installed without your approval."
      : 'Nothing is shared with your team or installed without your approval.',
    children: jsxs('div', { className: 'flex gap-2', children: [
      onCancel ? jsx(Button, { onClick: onCancel, type: 'button', variant: 'secondary', children: 'Cancel' }) : null,
      jsx(Button, { onClick: connect, type: 'button', children: 'Connect with Nous' })
    ] }) })
}

function WisdomDialogCatalog({ client, request }) {
  const activeConnectionId = useValue(host.state.connectionId) || ''
  const activeProfile = useValue(host.state.profile) || 'default'
  const focusedOwner = useValue(host.state.focusedSessionOwner)
  const focusedSessionId = useValue(host.state.focusedSessionId)
  const focusedStoredSessionId = useValue(host.state.focusedStoredSessionId)
  const gateway = useValue(host.state.gateway) || 'unknown'
  const tracker = useRef({ generation: request.id, mounted: true }).current
  tracker.mounted = true
  const current = client.active() && slashDialog.value?.id === request.id && gateway === 'open' &&
    activeConnectionId === request.origin.connectionId && activeProfile === request.origin.profile &&
    focusedOwner?.connectionId === request.origin.connectionId && focusedOwner?.profile === request.origin.profile &&
    focusedSessionId === request.origin.runtimeSessionId && focusedStoredSessionId === request.origin.storedSessionId
  const lifecycle = {
    connectionId: request.origin.connectionId,
    profile: request.origin.profile,
    generation: request.id,
    key: `dialog:${request.id}`,
    mounted: () => tracker.mounted && slashDialog.value?.id === request.id
  }
  const boundClient = {
    active: () => client.active() && slashDialog.value?.id === request.id && dialogOriginIsCurrent(request.origin),
    rest: (...args) => client.rest(...args)
  }
  const view = useQuery(queryOptions(['dialog-view', lifecycle.key], () => boundClient.rest('/views', { method: 'POST' }), current))
  useAccountReturn(current && view.data?.access === 'signed_out', view.refetch)

  useEffect(() => () => { tracker.mounted = false }, [tracker])
  useEffect(() => {
    if (!current) {
      tracker.mounted = false
      slashDialog.close(request.id)
    }
  }, [current, request.id, tracker])

  if (!current) return null
  if (view.error) return jsx(ReadFailure, { error: view.error, onRetry: () => { if (current) view.refetch() }, title: 'Team library unavailable' })
  if (!view.data) return jsx('p', { 'aria-live': 'polite', className: 'text-sm text-(--ui-text-tertiary)', role: 'status', children: 'Loading your team library…' })
  if (view.data.access && view.data.access !== 'ready') {
    return jsx(AccountAccess, { client: boundClient, library: true, lifecycle, onRetry: () => { if (current) view.refetch() }, state: view.data.access })
  }
  return jsx(Catalog, {
    client: boundClient,
    dialog: true,
    heading: teamLibraryTitle(view.data.team_name),
    initialSearch: request.query,
    initialSelected: request.skillId,
    lifecycle,
    viewId: view.data.view_id
  })
}

function WisdomDialogHost({ client }) {
  useSyncExternalStore(listener => slashDialog.subscribe(listener), () => slashDialog.snapshot(), () => slashDialog.snapshot())
  const token = useRef(Symbol('wisdom-dialog-host')).current
  useEffect(() => {
    slashDialog.hosts.push(token)
    slashDialog.emit()
    return () => {
      slashDialog.hosts = slashDialog.hosts.filter(item => item !== token)
      slashDialog.emit()
    }
  }, [token])
  const request = slashDialog.value
  if (slashDialog.hosts[0] !== token || !request) return null
  return jsx(Dialog, {
    open: true,
    onOpenChange: open => { if (!open) slashDialog.close(request.id) },
    // Plugin-owned inset: about 100px on each side of wide windows, 1rem on narrow ones.
    children: jsxs(DialogContent, { className: 'text-(--ui-text-primary)', style: { maxWidth: '48rem', minWidth: 'min(28rem, calc(100vw - 2rem))', width: 'calc(100vw - 200px)' }, children: [
      jsxs(DialogHeader, { children: [
        jsx(DialogTitle, { children: 'Collective Wisdom' }),
        jsx(DialogDescription, { className: 'text-(--ui-text-tertiary)', children: 'View the skills your team shares and install the ones that help you.' })
      ] }),
      jsx('div', { className: 'max-h-[min(70vh,44rem)] overflow-y-auto border-t border-(--ui-stroke-secondary) pt-4', children: request.error
        ? jsx(EmptyState, { title: 'Team library unavailable', description: request.error })
        : jsx(WisdomDialogCatalog, { client, request }) })
    ] })
  })
}

function WisdomPage({ client }) {
  const connectionId = useValue(host.state.connectionId) || ''
  const profile = useValue(host.state.profile) || 'default'
  const gateway = useValue(host.state.gateway) || 'unknown'
  const [manualGeneration, setManualGeneration] = useState(0)
  const tracker = useRef({ generation: 0, gateway: null, manualGeneration: -1, mounted: true, signature: null }).current
  tracker.mounted = true
  const lifecycle = { ...lifecycleFor({ connectionId, profile }, gateway, manualGeneration, tracker), mounted: () => tracker.mounted }
  const location = useWisdomLocation()
  const [localTab, setLocalTab] = useState('catalog')
  const tab = location ? location.tab : localTab
  const scope = `${connectionId}\n${profile}`
  const setTab = value => {
    const current = wisdomLocation()
    if (!current) setLocalTab(value)
    else if (current.tab !== value) host.navigate(wisdomHref(value))
  }
  const routed = location ? {
    selected: location.tab === 'catalog' ? routeSelection(location.entry, scope) : null,
    select: skillId => {
      if (!wisdomLocation()) return
      host.navigate(wisdomHref('catalog', skillId ? rememberRouteSelection(skillId, scope) : null))
    }
  } : null
  useShareHandoff({ connectionId, profile }, () => setTab('contribute'))
  const available = client.active() && Boolean(connectionId) && gateway === 'open'
  const view = useQuery(queryOptions(['view', lifecycle.key], () => client.rest('/views', { method: 'POST' }), available))
  const bootstrap = useQuery(queryOptions(['bootstrap', lifecycle.key], () => client.rest('/bootstrap'), available))
  useAccountReturn(available && bootstrap.data?.status?.state === 'signed_out', () => setManualGeneration(value => value + 1))
  const surfaces = bootstrap.data?.surfaces || {}
  useEffect(() => () => { tracker.mounted = false; tracker.generation += 1 }, [tracker])

  let content
  if (!available) {
    content = jsxs('div', { className: 'space-y-3', children: [
      jsx(EmptyState, { title: 'Collective Wisdom unavailable', description: connectionId ? `Gateway is ${gateway}. Reconnect before opening a new review.` : 'Desktop did not provide a connection identity. This SDK/backend combination cannot safely route Wisdom operations.' }),
      jsx(Button, { onClick: () => setManualGeneration(value => value + 1), type: 'button', variant: 'secondary', children: 'Recheck connection' })
    ] })
  } else if (bootstrap.error || view.error) {
    const error = [bootstrap.error, view.error].find(isAuthError) || bootstrap.error || view.error
    content = jsxs('div', { className: 'space-y-3', children: [
      jsx(EmptyState, { title: isAuthError(error) ? 'Ownership must be rechecked' : 'Collective Wisdom unavailable', description: isAuthError(error) ? 'The backend rejected this owner/view. Cached data was dropped; create a fresh view for the current connection and profile.' : isUnavailable(error) ? UNAVAILABLE_MESSAGE : text(error?.message || error) }),
      jsx(Button, { onClick: isUnavailable(error) ? () => {
        if (bootstrap.error) bootstrap.refetch()
        if (view.error) view.refetch()
      } : () => setManualGeneration(value => value + 1), type: 'button', variant: 'secondary', children: isUnavailable(error) ? 'Retry' : 'Reload with a fresh review' })
    ] })
  } else if (!bootstrap.data || !view.data) {
    content = jsx('p', { 'aria-live': 'polite', className: 'p-5 text-sm text-(--ui-text-tertiary)', role: 'status', children: 'Loading Collective Wisdom…' })
  } else if (bootstrap.data.status?.configured !== true) {
    content = jsx(AccountAccess, { client, library: true, lifecycle, onRetry: () => setManualGeneration(value => value + 1), state: bootstrap.data.status?.state })
  } else if (tab === 'installed' && bootstrap.data.inventory_unavailable) {
    content = jsx(EmptyState, { title: 'Installation status unavailable' })
  } else if (tab === 'installed') {
    content = jsx(Installed, { bootstrap: bootstrap.data, client, lifecycle, viewId: view.data.view_id })
  } else if (tab === 'settings' && surfaces.notification_settings === true) {
    content = jsx(Settings, { bootstrap: bootstrap.data, client, lifecycle, viewId: view.data.view_id })
  } else if (tab === 'contribute') {
    content = jsx(Contributions, { client, lifecycle, viewId: view.data.view_id, shareSuggestions: surfaces.share_suggestions === true, onOpenCatalog: () => setTab('catalog') })
  } else {
    content = jsx(Catalog, { client, heading: teamLibraryTitle(view.data.team_name), lifecycle, routed, viewId: view.data.view_id })
  }

  if (available && !bootstrap.error && !view.error && view.data && bootstrap.data?.status?.configured === true && ['installed', 'contribute'].includes(tab)) {
    const pending = (bootstrap.data.status.pending_operations || []).filter(row =>
      tab === 'contribute' ? row.kind === 'publication' : row.kind !== 'publication')
    content = jsxs('div', { className: 'space-y-4', children: [
      ...pending.map(row => jsx(OperationOutcome, {
        kind: ({ publication: 'Publication', install: 'Install', update: 'Update', wisdom_setup: 'Setup' })[row.kind] || 'Action',
        result: { ...row, phase: row.phase || row.stage,
          detail: 'An earlier action has not finished. Open a terminal and run hermes wisdom status --json to check its current state before trying again.' }
      }, row.operation_id)),
      content
    ] })
  }

  const tabs = [['catalog', 'Team library'], ['installed', 'Installed'], ['contribute', 'Contribute']]
  return jsxs('div', { className: 'flex h-full min-h-0 flex-col', children: [
    jsxs('header', { className: 'shrink-0 space-y-3 border-b border-(--ui-stroke-secondary) px-5 py-4', children: [
      jsxs('div', { className: 'flex flex-wrap items-center justify-between gap-2', children: [
        jsxs('div', { className: 'flex items-center gap-2', children: [jsx(Codicon, { name: 'library', size: '1rem' }), jsx('h1', { className: 'text-base font-semibold', children: 'Collective Wisdom' })] }),
        surfaces.notification_settings === true
          ? jsx(Button, { onClick: () => setTab('settings'), size: 'sm', type: 'button', variant: tab === 'settings' ? 'secondary' : 'ghost', children: 'Settings' })
          : null
      ] }),
      jsx('nav', { 'aria-label': 'Collective Wisdom sections', className: 'flex flex-wrap gap-1', children: tabs.map(([value, title]) =>
        jsx(Button, { onClick: () => setTab(value), size: 'sm', type: 'button', variant: tab === value ? 'secondary' : 'ghost', children: title }, value)
      ) })
    ] }),
    jsx(ScrollArea, { className: 'min-h-0 flex-1', children: jsxs('main', { className: 'mx-auto w-full max-w-4xl space-y-5 p-5', children: [
      jsxs('details', { children: [
        jsx('summary', { className: 'cursor-pointer text-xs text-(--ui-text-quaternary)', children: 'Connection details' }),
        jsx('p', { className: 'mt-2 text-xs text-(--ui-text-tertiary)', children: `connection ${connectionId || 'unavailable'} · profile ${profile} · generation ${lifecycle.generation} · gateway ${gateway}` })
      ] }),
      jsx(Separator, {}), content
    ] }) })
  ] })
}

export default {
  id: 'collective-wisdom',
  name: 'Collective Wisdom',
  description: 'Share, browse, install, and update team skills with exact review.',
  defaultEnabled: false,
  register(ctx) {
    ctx.onDispose(() => routeSelections.clear())
    let active = true
    let warmed = false
    let warming = null
    // Serialize only until the first REST call succeeds so concurrent startup calls
    // (/suggestions/desktop-card, /views, /bootstrap) cannot race core's cold hot-mount
    // (NousResearch/hermes-agent issue 163818). Remove once the host re-routes the losing request.
    const client = { active: () => active, rest: async (...args) => {
      if (!active) throw Object.assign(new Error('Collective Wisdom plugin is disabled.'), { stale: true })
      while (!warmed) {
        if (warming) {
          await warming
          if (!active) throw Object.assign(new Error('Collective Wisdom plugin is disabled.'), { stale: true })
        } else {
          const first = Promise.resolve().then(() => ctx.rest(...args))
          warming = first.then(() => { warmed = true; warming = null }, () => { warming = null })
          return first
        }
      }
      return ctx.rest(...args)
    } }
    // /notices/end-turn consumes a human offer without session/message binding.
    // Do not poll it from an unbound gateway event or from historical footer mounts.
    const openDiscovery = draft => {
      if (!active) return draft
      const parsed = parseWisdomDiscovery(draft?.text)
      if (!parsed) return draft
      const captured = captureDialogOrigin()
      const id = slashDialog.revision + 1
      const route = captured.origin.connectionId && captured.origin.profile
        ? `connection ${captured.origin.connectionId}, profile ${captured.origin.profile}`
        : 'the focused chat owner'
      slashDialog.open({
        ...parsed,
        id,
        origin: captured.origin,
        error: captured.routable
          ? null
          : `Hermes Desktop cannot safely route this dialog to ${route} because plugin REST currently follows connection ${captured.active.connectionId || 'unavailable'}, profile ${captured.active.profile}. No request was made. Switch the active profile to the focused chat or use the normal command outside this dialog.`
      })
      // Composer middleware cancellation preserves/restores this command in the
      // draft on the current Desktop host. Opening is idempotent and starts no turn.
      return null
    }
    let epoch = 0
    client.intents = new Map()
    const listeners = new Set()
    client.epoch = () => epoch
    client.listen = listener => { listeners.add(listener); return () => listeners.delete(listener) }
    const invalidate = () => { epoch += 1; listeners.forEach(listener => listener()) }
    const stop = [host.state.profile, host.state.connectionId, host.state.gateway].map(atom => atom.listen(invalidate))
    ctx.onDispose(() => { active = false; epoch += 1; stop.forEach(dispose => dispose()); slashDialog.close() })
    const contributions = [
      { id: 'page', area: ROUTES_AREA, data: { path: WISDOM_ROUTE }, render: () => jsx(WisdomPage, { client }) },
      { id: 'nav', area: SIDEBAR_NAV_AREA, order: 60, data: { codicon: 'library', label: 'Wisdom', path: WISDOM_ROUTE } },
      { id: 'open', area: PALETTE_AREA, data: { id: 'collective-wisdom.open', label: 'Collective Wisdom: Open', keywords: ['wisdom', 'skills', 'catalog', 'install', 'contribute'], run: () => host.navigate(WISDOM_ROUTE) } },
      { id: 'slash-dialog', area: COMPOSER_AREAS.top, render: () => jsx(WisdomDialogHost, { client }) },
      { id: 'slash-middleware', area: COMPOSER_AREAS.middleware, order: 40, data: { handler: openDiscovery } }
    ]
    // Hosts with transcript directives render the share and install suggestion cards in the chat.
    // The backend sends a directive only while this check-in is fresh; elsewhere it sends the
    // text card. One check-in covers both cards.
    const directiveArea = typeof pluginSdk.TRANSCRIPT_DIRECTIVE_AREA === 'string' ? pluginSdk.TRANSCRIPT_DIRECTIVE_AREA : null
    if (directiveArea) {
      contributions.push({ id: 'share-card', area: directiveArea, data: {
        name: SHARE_DIRECTIVE,
        render: props => jsx(ShareSuggestionCard, { attrs: props?.attrs, client, sessionId: props?.sessionId, streaming: props?.streaming === true })
      } })
      contributions.push({ id: 'install-card', area: directiveArea, data: {
        name: INSTALL_DIRECTIVE,
        render: props => jsx(InstallSuggestionCard, { attrs: props?.attrs, client, sessionId: props?.sessionId, streaming: props?.streaming === true })
      } })
      const timers = { handle: null }
      const checkIn = () => { if (active) client.rest('/suggestions/desktop-card', { method: 'POST' }).catch(() => undefined) }
      const renew = () => { checkIn(); timers.handle = active ? setTimeout(renew, CHECK_IN_MS) : null }
      renew()
      // Plugin REST follows the active profile: declare the card to a newly selected one at once.
      const unlisten = host.state.profile?.subscribe?.(checkIn)
      ctx.onDispose(() => { clearTimeout(timers.handle); if (typeof unlisten === 'function') unlisten() })
    }
    ctx.registerMany(contributions)
  }
}
