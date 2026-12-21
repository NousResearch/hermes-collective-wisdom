import {
  Badge,
  Button,
  Checkbox,
  COMPOSER_AREAS,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  EmptyState,
  host,
  icons,
  Input,
  PALETTE_AREA,
  ROUTES_AREA,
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
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'

import { copy as teamCopy } from './team/copy'
import { TeamDirectory, TeamGridSkeleton } from './team/directory'
import { filterTeamSkills, isInstalled, teamSkill } from './team/model'
import { actionLabel, recommendedLabel, TeamContext, teamUsage } from './team/pieces'
import { TeamSkillSheet } from './team/sheet'
import teamCss from './team/team.css'

const PLUGIN_ID = 'collective-wisdom'
const PAGE_ID = 'page'
const marketArea = typeof pluginSdk.MARKET_SKILLS_TABS_AREA === 'string' ? pluginSdk.MARKET_SKILLS_TABS_AREA : null
// Market uses the SDK's namespaced contribution id for deep links from the palette and chat.
const WISDOM_ROUTE = marketArea
  ? `/capabilities?${new URLSearchParams({ tab: 'skills', view: `${PLUGIN_ID}:${PAGE_ID}` })}`
  : '/collective-wisdom'
const pageClass = marketArea ? 'team-market-page' : 'team-page'
const ROOT_KEY = ['collective-wisdom']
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
const UNAVAILABLE_MESSAGE = 'Team Skills is temporarily unavailable.'
const failureText = error => isUnavailable(error) ? UNAVAILABLE_MESSAGE : text(error?.message || error)
// Match errors.STALE_CONTROL_MESSAGE when a native control is no longer offered.
const STALE_CONTROL_MESSAGE = 'This control is no longer available. Run /wisdom share <skill> again.'
// The install card's stale line: the suggestion is gone, the team skill is still in the catalog.
const INSTALL_STALE_MESSAGE = 'This suggestion is no longer available. Find it on the Team Skills page.'
const CHOICE_FAILED = "Couldn't complete that. Please try again."
const staleError = (message = 'This review is no longer current.') => Object.assign(new Error(message), { stale: true })

function ReadFailure({ error, onRetry, title }) {
  return jsxs('div', { className: 'space-y-3', children: [
    jsx(EmptyState, { title, description: failureText(error) }),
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

// The download and the save request must contain exactly the same file set.
function draftFields({ author_description, files, expected_hashes }) {
  return { author_description, files: files.map(saveReadyFile), expected_hashes }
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
  const exportPayload = { draft_id: draftId, ...draftFields(editor) }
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

const draftReview = (client, viewId, draftId, hashes) => client.rest(`/drafts/${encodeURIComponent(draftId)}/review`, {
  method: 'POST', body: requestBody(viewId, { reviewed_hashes: hashes })
})

async function inspectDraft(client, viewId, draftId) {
  const inspected = await client.rest(`/drafts/${encodeURIComponent(draftId)}?view_id=${encodeURIComponent(viewId)}`)
  const reviewed = await draftReview(client, viewId, draftId, inspected.expected_hashes)
  return { inspected, reviewed }
}

const confirmPublication = (client, viewId, receipt) =>
  client.rest('/publication/confirm', { method: 'POST', body: requestBody(viewId, { receipt }) })

// The exact share review of one private draft, shared by Contribute and the chat card: inspect
// its bytes, re-run the local checks, then freeze the publication review for those bytes.
// stopAtWarnings returns the exact local facts for the card's acknowledgement, without
// creating publication authority before the owner has seen those warnings.
async function sharingReview(client, viewId, draft, { warningAccepted = false, stopAtWarnings = false, category = '' } = {}) {
  const { inspected, reviewed: localReview } = await inspectDraft(client, viewId, draft.draft_id)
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
    body: requestBody(viewId, {
      draft_id: draft.draft_id, accept_warnings: warnings && warningAccepted,
      ...(category.trim() ? { category: category.trim() } : {})
    })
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
    result?.managed_enrollment?.state === 'not_linked') return null
  return result.publication_state === 'published' ? `✅ ${name} shared` : `${name} submitted for team review`
}

function reviewProblems(review, kind, acknowledgements = {}, preview = false) {
  const problems = []
  if (!isObject(review)) return ['Review response is missing.']
  if (kind === 'uninstall') {
    if (!text(review.review_id)) problems.push('This removal review has expired. Start again.')
    if (!isObject(review.installation) || !text(review.installation.skill_id) ||
        review.installation.skill_id !== review.requestedId) problems.push('Your installed copy could not be checked. Try again.')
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
  if (!text(review.skill_id) || !isPositiveInt(review.version) || (review.requestedId && review.skill_id !== review.requestedId)) {
    problems.push('This skill version is unavailable. Open it again.')
  }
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
  return ['publication', 'update', 'install'].includes(kind) ? 'the Team Skills review' : null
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
    jsx(KeyValue, { name: 'agent', value: review.request?.agent?.name }),
    jsx(KeyValue, { name: 'version', value: review?.version }),
    jsx(KeyValue, { name: 'from version', value: review?.from_version ?? (kind === 'update' && review?.local_baseline === 'unknown' ? 'Local copy (published version unknown)' : undefined) }),
    jsx(KeyValue, { name: 'files', value: Array.isArray(review?.files) ? review.files.length : null }),
    isPublication ? jsx(KeyValue, { name: 'author copy', value: review?.drafted_description || review?.description || review?.author_description }) : null,
    isPublication ? jsx(KeyValue, { name: 'copy source', value: review?.copy_provenance_line }) : null,
    isPublication ? jsx(KeyValue, { name: 'Shared category', value: review?.category || 'None' }) : null,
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
      review?.installation?.modified === true ? jsx('p', { children: 'This copy has local edits.' }) : null,
      review?.installation?.removed_outside_wisdom === true ? jsx('p', { className: 'text-xs', children: 'Already removed from this computer. Remove takes it off your installed skills.' }) : null
    ] }) : null,
    kind === 'install' || kind === 'update' ? jsx(Compatibility, { value: review?.compatibility }) : null,
    kind === 'install' || kind === 'update' ? jsx(CheckSummary, { title: 'Local scanner', check: review?.local_scan, authority: 'Local scan', compact: kind === 'install' }) : null,
    kind === 'install' || kind === 'update' ? jsx(CheckSummary, { title: 'Server security', check: review?.server_checks?.security_check || review?.server_checks?.scan, authority: 'Server', compact: kind === 'install' }) : null,
    kind === 'install' || kind === 'update' ? jsx(CheckSummary, { title: 'Server professionalism', check: review?.server_checks?.professionalism_check, authority: 'Server', compact: kind === 'install' }) : null,
    isPublication ? jsx(CheckSummary, { title: 'Local package scanner', check: review?.local_scan, authority: 'Local scan' }) : null,
    isPublication ? jsx(CheckSummary, { title: 'Local security and upload gate', check: review?.security_check, authority: 'Local security' }) : null,
    isPublication ? jsx(CheckSummary, { title: 'Professionalism review', check: review?.professionalism_check, authority: 'Assessment' }) : null,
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

function completedOperation(kind, result) {
  const key = { install: 'installed', update: 'updated', uninstall: 'uninstalled' }[kind.toLowerCase()]
  return Boolean(key) && result?.[key] === true && result.pending !== true && result.rejected !== true && !result.error &&
    [undefined, null, 'completed', 'done', 'inactive'].includes(result.state)
}

function needsSetup(result) {
  return (result.setup && result.setup.state !== 'passed') ||
    (result.setup_required === true && result.ready_to_use !== true)
}

function operationSucceeded(kind, result, name) {
  return typeof name === 'string' && name.trim().length > 0 && name !== 'Name unavailable' &&
    completedOperation(kind, result) && (kind === 'uninstall' || !needsSetup(result))
}

function pendingSetup({ operation, receipt, setup_commands, skill_id }, name, viewId) {
  if (operation === 'uninstall' || !Array.isArray(setup_commands) || !setup_commands.length) return null
  return { commands: setup_commands, name, operation, receipt, skill_id, view_id: viewId }
}

function OperationOutcome({ kind, result }) {
  if (!result) return null
  const subject = label(result)
  const setupIncomplete = (kind === 'Install' || kind === 'Update') && completedOperation(kind, result) && needsSetup(result)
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
    jsx('p', { className: 'text-xs', children: `The files are ${pending.operation === 'update' ? 'updated' : 'installed'}, but this skill is not ready yet. Hermes will run these commands ${pending.agent ? 'for ' + pending.agent.name : 'on this computer'} if you choose Run setup:` }),
    jsx('pre', { className: 'whitespace-pre-wrap break-all text-xs', children: pending.commands.join('\n') }),
    pending.interrupted && jsx('p', { className: 'text-xs', children: 'Other agent changes stopped here. After setup, review agent access again to finish them.' }),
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
    (client.owner?.connectionId ?? host.state.connectionId.get()) === token.connectionId &&
    (client.owner?.profile ?? host.state.profile.get()) === token.profile
  return useMutation({
    retry: false,
    mutationFn: async variables => {
      const token = lifecycle
      if (!isCurrent(token)) throw staleError()
      if (activeRef.current) throw staleError('This action is already in progress.')
      activeRef.current = true
      try {
        const result = await operation(variables, token, isCurrent)
        if (!isCurrent(token)) throw staleError()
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
        isUnavailable(error) ? UNAVAILABLE_MESSAGE : failureMessage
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

const EMPTY_ACK = { warnings: false, partial: false, sensitive: false }

// Bind every step to the view that issued the review, including a different agent's view.
// Acknowledgements belong to a single reviewed package. Setup always needs its own click.
function packageActions(client, viewId, profile) {
  const post = (path, fields) => client.rest(path, {
    method: 'POST', body: requestBody(viewId, fields), ...(profile ? { profile } : {})
  })
  const review = (operation, target, ack = EMPTY_ACK) => {
    if (operation === 'uninstall') return post('/uninstall/review', { skill_id: target })
    if (operation === 'update') return post('/update/review', {
      skill_id: target, preserve_modified: true, accept_sensitive: ack.sensitive,
      accept_partial: ack.partial, accept_warnings: ack.warnings
    })
    return post('/install/review', { reference: target, accept_warnings: ack.warnings })
  }
  return {
    review,
    async reReview(current, ack, reference = `${current.skill_id}@v${current.version}`) {
      const { operation, skill_id, name } = current
      const next = await review(operation, operation === 'update' ? skill_id : reference, ack)
      if (current.skill_id !== next.skill_id || current.version !== next.version ||
          current.content_hash !== next.content_hash || current.manifest_hash !== next.manifest_hash ||
          warningIdentity(current) !== warningIdentity(next)) {
        throw new Error('The exact package or scanner findings changed. Start a fresh review and acknowledge the new facts.')
      }
      return { ...next, operation, name, requestedId: current.requestedId, request: current.request, view_id: current.view_id }
    },
    confirm(operation, reviewed, ack = EMPTY_ACK) {
      if (operation === 'uninstall') return post('/uninstall/confirm', { review_id: reviewed.review_id })
      if (operation === 'update') return post('/update/confirm', { receipt: reviewed.receipt })
      return post('/install/confirm', { receipt: reviewed.receipt, accept_partial: ack.partial })
    },
    setup: pending => post(`/${pending.operation}/setup`, { receipt: pending.receipt })
  }
}

function needsReview(operation, review) {
  return reviewProblems(review, operation).length > 0 ||
    (operation === 'install' && Boolean(review.setup_commands?.length))
}

// A setup approval is single-use, even if the response is lost.
function useSetupPermission(client, lifecycle, onResult) {
  const [pending, offer] = useState(null)
  const clear = () => offer(null)
  const finish = (request, status) => {
    if (request && client.active()) client.outcome?.(request.operation, status, request.skill_id, request.agent?.id)
    clear()
  }
  useEffect(() => () => offer(null), [lifecycle.key])
  const run = useCurrentMutation(client, lifecycle, async request => ({
    request, result: await packageActions(client, request.view_id, request.agent?.scope).setup(request)
  }), ({ request, result }) => {
    finish(request, operationSucceeded(request.operation, result, request.name) ? 'success' : 'failure')
    onResult?.({ operation: request.operation, skill_id: request.skill_id, result: { ...result, name: request.name } })
  }, 'Could not confirm setup. Check its status before trying again.', (_error, request) => finish(request, 'failure'))
  return {
    pending, offer, clear,
    busy: run.isPending ? run.variables?.skill_id : null,
    controls: pending && (
      <SetupPermission pending={pending} busy={run.isPending} onDefer={() => finish(pending, 'cancel')} onRun={() => run.mutate(pending)} />
    )
  }
}

// The slash dialog and the directory share the package workflow. Each surface owns its
// navigation and refreshes only its own reads. A chat suggestion always waits for confirmation.
function usePackageReview({ client, lifecycle, viewId, refresh, open, cancelLabel }) {
  const actionsFor = review => packageActions(client, review.view_id, review.request.agent?.scope)
  const generation = useRef(0)
  const [review, setReview] = useState(null)
  const [acknowledgements, setAcknowledgements] = useState(EMPTY_ACK)
  const [outcome, setOutcome] = useState(null)
  const [failure, setFailure] = useState(null)
  const setup = useSetupPermission(client, lifecycle, setOutcome)
  const showReview = value => {
    setAcknowledgements(EMPTY_ACK)
    setOutcome(null)
    setReview(value)
  }
  const settle = async ({ reviewed, result }, token, isCurrent) => {
    const { operation, skill_id } = reviewed
    const name = reviewed.name === 'Name unavailable' ? label(result) : reviewed.name
    const { request } = reviewed
    if (request.generation !== generation.current) return refresh('attention')
    setReview(null)
    setOutcome(null)
    const pending = pendingSetup(reviewed, name, reviewed.view_id)
    if (pending && completedOperation(operation, result)) {
      setup.offer({ ...pending, agent: request.agent, interrupted: request.remaining.length > 0 })
      setOutcome({ operation, skill_id, result: { ...result, name, setup_required: true, ready_to_use: null } })
      open?.(skill_id)
      await refresh('setup')
    } else if (operationSucceeded(operation, result, name)) {
      client.outcome?.(operation, 'success', skill_id, request.agent?.id)
      await refresh('success')
      if (!isCurrent(token) || request.generation !== generation.current) return
      // Only a completed action can advance the batch. An interactive review, failed
      // download or incomplete setup must leave any dependent removals untouched.
      const [next, ...remaining] = request.remaining
      if (next) return prepare.mutate({ ...next, remaining, generation: request.generation })
      const verb = { install: 'installed', update: 'updated', uninstall: 'removed' }[operation]
      host.notify({ kind: 'success', message: request.batch ? teamCopy.agents.saved : `✅ ${name} ${verb}` })
    } else {
      client.outcome?.(operation, 'failure', skill_id, request.agent?.id)
      setOutcome({ operation, skill_id, result: { ...(result || { state: 'unknown' }), name } })
      open?.(skill_id)
      await refresh('attention')
    }
  }
  const failed = (error, value) => {
    const request = value.request ?? value
    if (error?.stale || !client.active() || request.generation !== generation.current) return
    client.outcome?.(request.operation, 'failure', request.id, request.agent?.id)
    if (request.agent) setFailure({ agent: request.agent, reason: failureText(error) })
  }
  const prepare = useCurrentMutation(client, lifecycle, async (request, token, isCurrent) => {
    const { id, name, reference, operation, agent, version } = request
    const current = () => isCurrent(token) && generation.current === request.generation
    const view = agent ? await agentView(client, agent) : viewId
    if (!current()) throw staleError()
    const actions = packageActions(client, view, agent?.scope)
    const prepared = await actions.review(operation, operation === 'install' ? reference : id)
    // Even a malformed reply belongs in the sheet that requested it.
    const reviewed = { ...prepared, name: name === 'Name unavailable' ? label(prepared) : name, operation, requestedId: id, request, view_id: view }
    if (!current()) throw staleError()
    if (operation === 'uninstall') return { review: { ...reviewed, skill_id: id } }
    if (version !== undefined && (!isPositiveInt(version) || reviewed.version !== version)) {
      await refresh('attention')
      throw new Error('The offered version changed. Check the latest listing and choose again.')
    }
    if (needsReview(operation, reviewed)) return { review: reviewed }
    return { reviewed, result: await actions.confirm(operation, reviewed) }
  }, (payload, token, isCurrent) => {
    if (!payload.review) return settle(payload, token, isCurrent)
    showReview(payload.review)
    open?.(payload.review.requestedId)
  }, 'Could not prepare the package review', failed)
  const reReview = useCurrentMutation(client, lifecycle,
    current => actionsFor(current).reReview(current, acknowledgements, current.request.reference),
    next => { if (generation.current === next.request.generation) setReview(next) }, 'Could not bind the package acknowledgements')
  const confirm = useCurrentMutation(client, lifecycle, async reviewed => ({
    reviewed, result: await actionsFor(reviewed).confirm(reviewed.operation, reviewed, acknowledgements)
  }), settle, 'The reviewed package action was not applied', failed)

  const cancelReview = () => {
    generation.current++
    if (review && !confirm.isPending) client.outcome?.(review.operation, 'cancel', review.requestedId, review.request.agent?.id)
    setReview(null)
    setOutcome(null)
  }
  const reviewControls = review && (
    <>
      {review.operation !== 'uninstall' && (
        <ReviewAcknowledgements busy={reReview.isPending} kind={review.operation} onChange={setAcknowledgements}
          onReview={() => reReview.mutate(review)} review={review} value={acknowledgements} />
      )}
      <ReviewPanel acknowledgements={acknowledgements} busy={confirm.isPending} cancelLabel={cancelLabel}
        kind={review.operation} onCancel={cancelReview} onConfirm={() => confirm.mutate(review)} review={review} />
    </>
  )
  return {
    start: (first, ...remaining) => {
      setFailure(null)
      prepare.mutate({ ...first, remaining, generation: ++generation.current })
    },
    prepare, review, reviewControls, setup, outcome, failure, cancelReview,
    close: () => {
      cancelReview()
      setup.clear()
      setFailure(null)
    },
    busy: prepare.isPending ? prepare.variables?.id
      : confirm.isPending ? confirm.variables?.skill_id : setup.busy
  }
}

function Catalog({ client, initialSearch = '', initialSelected = null, lifecycle, viewId }) {
  const queryClient = useQueryClient()
  const [search, setSearch] = useState(initialSearch)
  const [selected, setSelected] = useState(initialSelected)
  const [page, setPage] = useState(0)
  const catalog = useQuery(queryOptions(['catalog', lifecycle.key, search], () => client.rest(`/catalog?q=${encodeURIComponent(search.trim())}`)))
  const detail = useQuery(queryOptions(['detail', lifecycle.key, selected], () => client.rest(`/catalog/${encodeURIComponent(selected)}`), Boolean(selected)))
  const versions = useQuery(queryOptions(['versions', lifecycle.key, selected], () => client.rest(`/catalog/${encodeURIComponent(selected)}/versions`), Boolean(selected)))
  const { start: requestReview, prepare, review, reviewControls, setup, outcome, cancelReview } = usePackageReview({
    client, lifecycle, viewId, cancelLabel: 'Back',
    refresh: async status => {
      if (status === 'attention') return
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'catalog', lifecycle.key] })
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'detail', lifecycle.key] })
      if (status === 'success') await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'bootstrap', lifecycle.key] })
    }
  })
  const start = (item, operation, version = versionOf(item)) =>
    requestReview({ id: item.id, name: label(item), reference: version ? `${item.id}@v${version}` : item.id, operation, version: version ?? undefined })
  const skills = Array.isArray(catalog.data?.skills) ? catalog.data.skills : []
  const chosen = skills.find(item => item.id === selected)
  const detailedSkill = detail.data?.skill || detail.data
  const detailItem = selected ? {
    ...(chosen || {}), ...(isObject(detailedSkill) ? detailedSkill : {}),
    installation_status: detail.data?.installation_status || detailedSkill?.installation_status || chosen?.installation_status
  } : null
  const detailAction = catalogAction(detailItem)
  const catalogFailure = catalog.error || (selected && (detail.error || versions.error))
  const pageCount = Math.max(1, Math.ceil(skills.length / 5))
  const visibleSkills = skills.slice(page * 5, page * 5 + 5)
  useEffect(() => { setPage(0) }, [search])
  useEffect(() => { if (page >= pageCount) setPage(pageCount - 1) }, [page, pageCount])

  const back = () => {
    if (!review) setSelected(null)
    cancelReview()
  }

  return jsxs('div', { className: 'space-y-5', children: [
    !selected && !review ? jsx(Input, { 'aria-label': 'Search shared skills', onChange: event => setSearch(event.target.value), placeholder: 'Search shared skills', type: 'search', value: search }) : null,
    catalogFailure ? jsx(ReadFailure, { error: catalogFailure, title: 'Catalog unavailable', onRetry: () => {
      if (catalog.error) catalog.refetch()
      if (detail.error) detail.refetch()
      if (versions.error) versions.refetch()
    } }) : null,
    !catalog.isLoading && !catalogFailure && skills.length === 0 ? jsx(EmptyState, { title: 'No shared skills', description: 'No published skills match this search.' }) : null,
    !catalogFailure && !selected && !review ? jsx('ul', { className: 'divide-y divide-(--ui-stroke-secondary)', children: visibleSkills.map(item => {
      const status = catalogStatus(item)
      const action = catalogAction(item)
      return (
      jsxs('li', { 'data-testid': `catalog-skill-${item.id}`, className: 'gap-3 py-3', style: { alignItems: 'center', display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto' }, children: [
        jsxs('div', { className: 'min-w-0 flex-1', children: [
          jsx('div', { className: 'text-sm font-medium', children: label(item) }),
          jsx('p', { className: 'text-xs text-(--ui-text-tertiary)', style: { display: '-webkit-box', maxWidth: '100%', overflow: 'hidden', overflowWrap: 'anywhere', WebkitBoxOrient: 'vertical', WebkitLineClamp: 2 }, children: item.author_description || 'No publisher description.' }),
          jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: text(status.text || 'Installation status unavailable') }),
          jsx(OperationOutcome, { kind: outcome?.operation === 'update' ? 'Update' : 'Install', result: outcome?.result?.skill_id === item.id ? outcome.result : null })
        ] }),
        jsxs('div', { 'data-testid': `catalog-actions-${item.id}`, className: 'flex items-center justify-end gap-2', style: { flexWrap: 'wrap' }, children: [
          versionOf(item) ? jsx(Badge, { children: `v${versionOf(item)}` }) : null,
          jsx(Button, { onClick: () => setSelected(item.id), size: 'sm', type: 'button', variant: 'secondary', children: 'View' }),
          action ? jsx(Button, { disabled: prepare.isPending, onClick: () => start(item, action), size: 'sm', type: 'button', children: action === 'update' ? 'Update' : status.state === 'removed' ? 'Reinstall' : 'Install' }) : null
        ] })
      ] }, item.id)
      )
    }) }) : null,
    !catalogFailure && !selected && !review && skills.length > 5 ? jsxs('div', { className: 'flex items-center justify-between gap-2', children: [
      jsx(Button, { disabled: page === 0, onClick: () => setPage(value => value - 1), size: 'sm', type: 'button', variant: 'secondary', children: 'Previous' }),
      jsx('span', { className: 'text-xs text-(--ui-text-tertiary)', children: `${page + 1} / ${pageCount}` }),
      jsx(Button, { disabled: page + 1 >= pageCount, onClick: () => setPage(value => value + 1), size: 'sm', type: 'button', variant: 'secondary', children: 'Next' })
    ] }) : null,
    selected && !review ? jsx(Button, { onClick: back, size: 'sm', type: 'button', variant: 'secondary', children: 'Back' }) : null,
    selected && !review && !catalogFailure ? jsxs(Section, { title: label(detailItem), children: [
      jsx('p', { className: 'text-xs leading-5 text-(--ui-text-secondary)', children: detailItem?.author_description || detail.data?.latest_version_detail?.version?.author_description || 'No description supplied.' }),
      jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: text(catalogStatus(detailItem).text || 'Installation status unavailable') }),
      jsx('h3', { className: 'text-xs font-semibold', children: 'Version history' }),
      jsx('ul', { className: 'flex flex-wrap gap-2', children: (versions.data?.versions || []).map(item => jsx('li', { children: item.state && item.state !== 'published'
        ? jsx(Badge, { children: `v${item.version} · ${item.state}` })
        : detailAction === 'install'
          ? jsx(Button, { disabled: prepare.isPending, onClick: () => start(detailItem, 'install', item.version), size: 'sm', type: 'button', variant: 'secondary', children: `Install v${item.version}` })
          : jsx(Badge, { children: `v${item.version}` })
      }, `${item.version}-${item.state}`)) }),
      jsxs('div', { className: 'flex justify-between gap-2', children: [
        detailAction ? jsx(Button, { disabled: prepare.isPending, loading: prepare.isPending, onClick: () => start(detailItem, detailAction), size: 'sm', type: 'button', children: detailAction === 'update' ? 'Update' : 'Install' }) : null
      ] })
    ] }) : null,
    reviewControls,
    setup.controls,
    jsx(OperationOutcome, { kind: outcome?.operation === 'update' ? 'Update' : 'Install', result: outcome && (!selected || outcome.result?.skill_id === selected) ? outcome.result : null })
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
      ? 'Off: proactive Team Skills recommendations are paused. You can still browse and review skills here.'
      : 'On: Team Skills may show useful skill and update recommendations.', children:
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

function Contributions({ client, lifecycle, viewId, shareSuggestions = false }) {
  const queryClient = useQueryClient()
  const [skillName, setSkillName] = useState('')
  const [category, setCategory] = useState('')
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
  const resetDraft = value => {
    setDraft(value)
    setPreparedReview(null)
    setEditor(null)
    setSavedNotice(false)
    setWarningAccepted(false)
    setReview(null)
  }
  const acceptDraft = value => {
    resetDraft(value)
    setCategory('')
    setKeptDraft(null)
    setOutcome(null)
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
  const showEditor = ({ inspected, reviewed, saved = false }) => {
    const nextEditor = {
      author_description: text(inspected.author_description),
      files: (Array.isArray(inspected.files) ? inspected.files : []).map(file => ({ ...saveReadyFile(file), _label: text(file.path) })),
      expected_hashes: saved ? reviewed.hashes : inspected.expected_hashes
    }
    setEditor(nextEditor)
    setSavedEditor(nextEditor)
    setPreparedReview(reviewed)
    setSavedNotice(saved)
    setWarningAccepted(false)
    if (saved) setReview(null)
  }
  const inspect = useCurrentMutation(client, lifecycle, () => inspectDraft(client, viewId, draft.draft_id),
    showEditor, 'Could not inspect the prepared draft')
  const save = useCurrentMutation(client, lifecycle, async () => {
    const payload = draftFields(editor)
    const saved = await client.rest(`/drafts/${encodeURIComponent(draft.draft_id)}`, {
      method: 'PUT', body: requestBody(viewId, payload)
    })
    const reviewed = await draftReview(client, viewId, draft.draft_id, saved.hashes)
    return { inspected: payload, reviewed, saved: true }
  }, showEditor, 'Could not save and re-review the prepared draft')
  const publicationReview = useCurrentMutation(client, lifecycle, async () => {
    if (dirty) throw new Error('Save and re-review or discard unsaved edits before continuing.')
    return sharingReview(client, viewId, draft, { warningAccepted, category })
  }, value => { setOutcome(null); setReview(value) }, 'Could not prepare the publication review')
  const publish = useCurrentMutation(client, lifecycle, async current => ({
    result: await confirmPublication(client, viewId, current.receipt),
    name: label(current)
  }), ({ result, name }) => {
    setReview(null)
    const named = { ...(result || { state: 'unknown' }), name }
    const shared = sharedMessage(result, name)
    if (shared) {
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
    resetDraft(null)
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
      <label className="block space-y-1 text-sm">
        <span>Shared category (optional)</span>
        <Input
          aria-label="Shared category"
          disabled={busy}
          maxLength={64}
          onChange={event => { setCategory(event.target.value); setReview(null) }}
          placeholder="Visible to your team"
          value={category}
        />
      </label>,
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
  const items = Array.isArray(card?.items) ? card.items : []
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
    card?.portal_url ? jsx('a', { href: card.portal_url, target: '_blank', rel: 'noreferrer', className: 'text-xs text-(--ui-accent)', children: 'View in team catalog' }) : null,
    card?.notice ? jsx('p', { className: 'text-xs text-(--ui-text-quaternary)', children: text(card.notice) }) : null
  ] })
}

const fileCount = files => Array.isArray(files) ? `${files.length} file${files.length === 1 ? '' : 's'}` : 'Unavailable'

function CardReviewStatus({ busy, header, kind, onCancel, review }) {
  const testId = `wisdom-${kind}-card`
  if (review.isPending) {
    return <SuggestionCardView busy card={{ ...header, notice: `Preparing the ${kind} review.` }} testId={testId} />
  }
  return (
    <SuggestionCardView busy={busy} card={header} testId={testId}>
      <div className="space-y-2">
        <p className="text-xs leading-5 text-(--ui-text-secondary)">
          {isUnavailable(review.error) ? UNAVAILABLE_MESSAGE : `Couldn't prepare the ${kind} review.`}
        </p>
        <div className="flex justify-end gap-2 pt-1">
          <Button disabled={busy} onClick={onCancel} size="sm" type="button" variant="secondary">Cancel</Button>
          <Button disabled={busy} onClick={() => review.refetch()} size="sm" type="button">Try again</Button>
        </div>
      </div>
    </SuggestionCardView>
  )
}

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
    if (!isCurrent(token)) throw staleError()
    if (reviewProblems(current, 'publication').length) throw new Error('This skill is not cleared for sharing.')
    return confirmPublication(client, displayed.view_id, current.receipt)
  }, async result => {
    const shared = sharedMessage(result, name)
    try { await onDone() } finally { if (shared) host.notify({ kind: 'success', message: shared }) }
  }, 'Publication was not completed', error => {
    setAccepted(false)
    if (!error?.stale) { review.refetch(); onDone() }
  })
  const value = review.data
  const working = busy || publish.isPending || review.isFetching
  if (review.isPending || review.error) {
    return <CardReviewStatus busy={working} header={{ title: card.title, summary: card.summary }} kind="share" onCancel={onKeep} review={review} />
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
    jsx(CheckSummary, { title: 'Professionalism review', check: value?.professionalism_check, authority: 'Assessment', compact: true }),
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
    jsx('a', { href: WISDOM_ROUTE, className: 'text-xs text-(--ui-accent)', onClick: event => { event.preventDefault(); if (!working) onFindings() }, children: 'Open in Team Skills' })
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
  // Set on mount as well as on render: React's development double-mount runs the cleanup once
  // after the first render, and a card whose data is already cached does not render again, so
  // its first answer would be refused as no longer current.
  useEffect(() => { tracker.mounted = true; return () => { tracker.mounted = false } }, [tracker])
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
    if (!lifecycle.mounted() || currentKey.current !== lifecycle.key) throw staleError(STALE_CONTROL_MESSAGE)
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
  const setup = useSetupPermission(client, lifecycle)
  if (!ready) return null
  if (card.error) return jsx('p', { className: 'text-xs text-(--ui-text-secondary)', children: isUnavailable(card.error) ? UNAVAILABLE_MESSAGE : INSTALL_STALE_MESSAGE })
  if (!shown) return null
  if (shown.state === 'confirmed' && text(shown.reference)) {
    return jsx(InCardInstall, { busy: choose.isPending, card: shown, client, freshView, lifecycle,
      onCancel: () => choose.mutate('cancel'),
      onInstalled: pending => { setup.offer(pending); choose.mutate('installed') } }, `${lifecycle.key}:${session}:${id}:${shown.state}`)
  }
  return jsx(SuggestionCardView, {
    testId: 'wisdom-install-card', busy: choose.isPending, card: shown,
    children: setup.controls,
    onChoose: choice => { if (['install', 'dismiss', 'never'].includes(choice)) choose.mutate(choice) }
  })
}

// Install on the suggestion card uses the catalog's exact review and confirm routes and panels, so
// the facts shown, the acknowledgements and the refusals are the catalog's.
function InCardInstall({ busy, card, client, freshView, lifecycle, onCancel, onInstalled }) {
  const name = text(card.skill) || 'this skill'
  const [acknowledgements, setAcknowledgements] = useState(EMPTY_ACK)
  const [bound, setBound] = useState(null)
  const [outcome, setOutcome] = useState(null)
  const review = useQuery(queryOptions(['install-card-review', lifecycle.key, card.reference], async () => {
    const viewId = await freshView()
    const value = await packageActions(client, viewId).review('install', card.reference)
    return { ...value, name: label(value) !== 'Name unavailable' ? label(value) : name, operation: 'install', view_id: viewId }
  }))
  const reReview = useCurrentMutation(client, lifecycle,
    current => packageActions(client, current.view_id).reReview(current, acknowledgements, card.reference),
    setBound, 'Could not bind the package acknowledgements', () => {
      setBound(null)
      setAcknowledgements(EMPTY_ACK)
    })
  const confirm = useCurrentMutation(client, lifecycle, async reviewed => ({
    reviewed, result: await packageActions(client, reviewed.view_id).confirm('install', reviewed, acknowledgements)
  }), async ({ reviewed, result }, token, isCurrent) => {
    if (!completedOperation('install', result)) {
      setOutcome({ ...(result || { state: 'unknown' }), name: reviewed.name })
      return
    }
    const pending = pendingSetup(reviewed, reviewed.name, reviewed.view_id)
    onInstalled(pending)
    if (!pending && isCurrent(token)) host.notify({ kind: 'success', message: `✅ ${reviewed.name} installed` })
  }, 'The reviewed package action was not applied')
  const value = bound || review.data
  const working = busy || confirm.isPending || reReview.isPending || review.isFetching
  const header = { title: `📥 Install ${name}`, summary: 'The exact package your team recommends. Nothing is installed until you confirm it.' }
  if (review.isPending || review.error) {
    return <CardReviewStatus busy={working} header={header} kind="install" onCancel={onCancel} review={review} />
  }
  return jsx(SuggestionCardView, { testId: 'wisdom-install-card', busy: working, card: header, children: jsxs('div', { className: 'space-y-2', children: [
    jsx(ReviewAcknowledgements, { busy: reReview.isPending, kind: 'install', onChange: setAcknowledgements, onReview: () => reReview.mutate(value), review: value, value: acknowledgements }),
    jsx(ReviewPanel, { acknowledgements, busy: working, kind: 'install', onCancel, onConfirm: () => confirm.mutate(value), review: value }),
    jsx(OperationOutcome, { kind: 'Install', result: outcome })
  ] }) })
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

function AccountAccess({ client, lifecycle, state, onCancel }) {
  if (state !== 'signed_out') return jsx(EmptyState, { title: state === 'team_disabled'
    ? 'Your team does not have Team Skills enabled.' : 'Team Skills is temporarily unavailable.' })
  const connect = () => {
    if (client.active() && lifecycle.mounted() && host.state.gateway.get() === 'open' &&
        (client.owner || (host.state.connectionId.get() === lifecycle.connectionId && host.state.profile.get() === lifecycle.profile))) {
      host.navigate('/settings?tab=providers&pview=accounts')
    }
  }
  return jsx(Section, { title: 'Sign in to Nous in Accounts, then return here.',
    description: 'Nothing is shared with your team or installed without your approval.',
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
  if (view.error) return jsx(ReadFailure, { error: view.error, onRetry: () => { if (current) view.refetch() }, title: 'Shared skills unavailable' })
  if (!view.data) return jsx('p', { className: 'text-sm text-(--ui-text-tertiary)', children: 'Loading Shared skills…' })
  if (view.data.access && view.data.access !== 'ready') return jsx(AccountAccess, { client: boundClient, lifecycle, state: view.data.access })
  return jsx(Catalog, {
    client: boundClient,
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
    children: jsxs(DialogContent, { className: 'max-w-[48rem] text-(--ui-text-primary)', children: [
      jsxs(DialogHeader, { children: [
        jsx(DialogTitle, { children: 'Shared skills' }),
        jsx(DialogDescription, { className: 'text-(--ui-text-tertiary)', children: 'Browse shared skills and check what Install or Update will do. Setup commands require a separate choice.' })
      ] }),
      jsx('div', { className: 'max-h-[min(70vh,44rem)] overflow-y-auto border-t border-(--ui-stroke-secondary) pt-4', children: request.error
        ? jsx(EmptyState, { title: 'Shared skills unavailable', description: request.error })
        : jsx(WisdomDialogCatalog, { client, request }) })
    ] })
  })
}

/** The page's title row: the H1, one line under it, controls at its end. */
function TeamPageHeader({ actions, description, title }) {
  return (
    <header className="team-page-header">
      <h1>{title}</h1>
      {description && <p className="team-page-description">{description}</p>}
      {actions && <div className="team-page-actions">{actions}</div>}
    </header>
  )
}

// The active socket and the focused agent may be on different connections. Keep every
// request in this page generation on the focused agent's connection, including retries.
function usePageClient(backend) {
  const epoch = useSyncExternalStore(backend.listen, backend.epoch, backend.epoch)
  const focused = host.state.focusedSessionOwner
  const owner = focused ? focused.get() : { connectionId: host.state.connectionId.get(), profile: host.state.profile.get() }
  const connectionId = owner?.connectionId
  const profile = owner?.profile
  return useMemo(() => {
    const scope = marketArea && focused ? { connectionId, profile } : null
    const active = () => Boolean(connectionId && profile && backend.active() && backend.epoch() === epoch)
    return {
      active, epoch, owner: { connectionId, profile }, scope,
      outcome: (operation, result, id, agent = profile) => backend.outcome(operation, result, id, agent),
      rest: (path, options = {}) => {
        if (!active()) throw staleError('This agent changed.')
        return backend.rest(path, scope ? { profile: scope, ...options } : options)
      },
      select: (selection, onResult) => {
        if (!active()) return
        backend.previewSelection = selection
        backend.previewResult = typeof onResult === 'function' ? { ...selection, onResult } : null
      },
      takeSelection: () => {
        if (!active()) return null
        const selection = backend.previewSelection
        delete backend.previewSelection
        return selection
      }
    }
  }, [backend, connectionId, epoch, focused, profile])
}

async function agentView(client, agent) {
  const view = await client.rest('/views', { method: 'POST', profile: agent.scope })
  if (view?.profile !== agent.id || view.access !== 'ready') throw new Error(teamCopy.agents.unavailable)
  return view.view_id
}

function packageRequest(skill, operation, agent) {
  // Ask the service for its current default (recommended, else newest) and verify
  // the resulting version against the one advertised before confirming anything.
  const version = operation === 'install' ? skill.installVersion : skill.version
  return { id: skill.id, name: skill.name, reference: skill.id, operation, version, agent }
}

// Give Discover only the display fields needed for local filtering. All account
// checks, card actions and any later install review belong to this plugin.
function TeamDiscovery({ client: backend, profile: scope, limit, publish }) {
  const client = usePageClient(backend)
  const { owner: { connectionId, profile }, epoch } = client
  const gateway = useValue(host.state.gateway)
  const target = (typeof scope === 'string' ? scope : scope?.profile) || profile
  const available = client.active() && Boolean(client.scope) && gateway === 'open' &&
    (!scope?.connectionId || scope.connectionId === connectionId)
  const preview = useQuery({
    ...queryOptions(['preview', connectionId, profile, target, epoch], async () => {
      const listing = await client.rest('/discover')
      if (!client.active() || listing.profile !== profile || !listing.view_id || !Array.isArray(listing.skills)) return null
      let rows = listing.skills.filter(row => row.id && (row.state ?? 'active') === 'active')
      let targetView
      if (target !== profile) {
        // An agent picker can narrow the viewer's list, never add another account's skills.
        const other = await client.rest('/discover?ids_only=true', { profile: { connectionId, profile: target } })
        if (!client.active() || other.profile !== target || !other.view_id || !Array.isArray(other.skills)) return null
        const eligible = new Set(other.skills.map(row => row.id))
        rows = rows.filter(row => eligible.has(row.id))
        targetView = other.view_id
      }
      return { skills: filterTeamSkills(rows.map(teamSkill)), viewId: listing.view_id, targetView }
    }, available),
    refetchOnWindowFocus: 'always'
  })
  // Rank across every active page before limiting the shelf. The host never sends a query.
  const { viewId, targetView } = preview.data ?? {}
  const cards = useQuery(queryOptions(['preview-cards', viewId, targetView, limit], async () => {
    const selected = preview.data.skills.slice(0, limit)
    if (!selected.length) return []
    const versions = Object.fromEntries(selected.map(skill => [skill.id, skill.version]))
    const [details, statuses] = await Promise.all([
      client.rest('/discover/cards', { method: 'POST', body: requestBody(viewId, { versions }) }),
      targetView && client.rest('/discover/cards', {
        method: 'POST', profile: { connectionId, profile: target },
        body: requestBody(targetView, { versions, statuses_only: true })
      })
    ])
    return selected.flatMap(({ id, row }) => {
      if (!Object.hasOwn(details, id) || (targetView && !Object.hasOwn(statuses, id))) return []
      const status = targetView ? statuses[id] : details[id]
      return [teamSkill({ ...row, ...details[id], installation_status: status.installation_status })]
    })
  }, available && Boolean(viewId) && !preview.isFetching && !preview.error))
  useLayoutEffect(() => {
    let mounted = true
    const current = () => mounted && available && client.active()
    if (!current() || !cards.data || cards.error || preview.isFetching || preview.error) return
    publish(cards.data.map(skill => {
      const action = { update: 'update', none: 'install', removed: 'install' }[skill.install]
      const open = (requested, onResult) => {
        if (!current()) return
        const version = action === 'install' ? skill.installVersion : skill.version
        client.select({ id: skill.id, target: requested ? { connectionId, profile: target, action, version } : null }, onResult)
        host.navigate(WISDOM_ROUTE)
      }
      return {
        id: skill.id, name: skill.name, description: skill.description, author: skill.byline,
        category: skill.category?.label,
        icon: skill.category?.icon, badge: recommendedLabel(skill), usageLabel: teamUsage(skill),
        installed: skill.install === 'unavailable' ? undefined : isInstalled(skill),
        open: () => open(false), action: action ? { kind: action, label: actionLabel(skill), run: onResult => open(true, onResult) } : undefined
      }
    }))
    return () => { mounted = false; publish([]) }
  }, [available, client, connectionId, target, cards.data, cards.error, preview.error, preview.isFetching, publish])
}

/** The directory, skill sheet and reviewed install, update and removal flows. */
function TeamSkills({ client, lifecycle, notices, onSettings, onShare, viewId }) {
  const queryClient = useQueryClient()
  const listing = useQuery(queryOptions(['team', lifecycle.key], () => client.rest('/team')))
  const skills = useMemo(() => (Array.isArray(listing.data?.skills) ? listing.data.skills.map(teamSkill) : null), [listing.data])
  const [openId, setOpenId] = useState(null)
  const [initialAgent, setInitialAgent] = useState(null)
  // Consume a click once, only after the directory verifies access again for this viewer.
  useEffect(() => {
    if (!skills && !listing.error) return
    const selected = client.takeSelection()
    if (!selected) return
    if (!listing.error && skills.some(skill => skill.id === selected.id && skill.status === 'active')) {
      setInitialAgent(selected.target)
      setOpenId(selected.id)
    } else if (selected.target) {
      client.outcome(selected.target.action, 'failure', selected.id, selected.target.profile)
    }
  }, [client, skills, listing.error])
  const refresh = useCallback(() => Promise.all([
    queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'team', lifecycle.key] }),
    queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'agent-states', lifecycle.key] }),
    queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, 'preview', lifecycle.connectionId, lifecycle.profile] }),
    queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, 'bootstrap', lifecycle.key] })
  ]), [queryClient, lifecycle.connectionId, lifecycle.profile, lifecycle.key])
  const flow = usePackageReview({ client, lifecycle, viewId, refresh, open: setOpenId })
  const { review, setup, outcome } = flow
  const close = () => {
    if (initialAgent) client.outcome(initialAgent.action, 'cancel', openId, initialAgent.profile)
    setOpenId(null)
    setInitialAgent(null)
    flow.close()
  }
  const team = {
    act: (skill, agent) => flow.start(packageRequest(skill, skill.install === 'update' ? 'update' : 'install', agent)),
    agentFailure: flow.failure,
    admin: listing.data?.admin === true,
    agentState: async (agent, skill) => {
      await agentView(client, agent)
      const detail = await client.rest(`/catalog/${encodeURIComponent(skill.id)}`, { profile: agent.scope })
      return detail?.installation_status
    },
    applyAgents: (skill, add, remove) => {
      const requests = [
        ...add.map(agent => packageRequest(skill, 'install', agent)),
        ...remove.map(agent => packageRequest(skill, 'uninstall', agent))
      ]
      if (requests.length) flow.start(...requests.map(request => ({ ...request, batch: true })))
    },
    busy: flow.busy ?? null,
    scope: client.scope,
    key: lifecycle.key,
    initialAgent,
    unavailable: () => client.outcome(initialAgent.action, 'failure', openId, initialAgent.profile),
    open: skill => setOpenId(skill.id),
    organization: listing.data?.organization || null,
    refresh,
    remove: skill => flow.start(packageRequest(skill, 'uninstall')),
    rest: (path, options) => client.rest(path, options),
    viewId
  }
  const open = openId && skills ? skills.find(skill => skill.id === openId) ?? null : null
  const ours = value => value && (value.requestedId ?? value.skill_id) === openId
  const step = ours(review) || ours(setup.pending) || ours(outcome) ? (
    <div className="team-review">
      {ours(review) && flow.reviewControls}
      {ours(setup.pending) && setup.controls}
      {ours(outcome) && !ours(setup.pending) ? (
        <>
          {jsx(OperationOutcome, { kind: { install: 'Install', update: 'Update', uninstall: 'Uninstall' }[outcome.operation], result: outcome.result })}
          <Button onClick={flow.cancelReview} size="sm" type="button" variant="secondary">{teamCopy.manage.back}</Button>
        </>
      ) : null}
    </div>
  ) : null

  return (
    <TeamContext.Provider value={team}>
      <TeamPageHeader
        actions={(
          <>
            {onSettings ? <Button onClick={onSettings} type="button" variant="ghost">{teamCopy.page.settings}</Button> : null}
            <Button onClick={onShare} type="button">
              <icons.Plus />
              {teamCopy.page.share}
            </Button>
          </>
        )}
        description={teamCopy.page.subtitle(team.organization)}
        title={teamCopy.page.title}
      />
      {notices}
      <TeamDirectory
        failure={listing.error ? failureText(listing.error) : null}
        onRetry={() => void listing.refetch()}
        skills={listing.error ? [] : skills}
      />
      <TeamSkillSheet onClose={close} skill={open} step={step} />
    </TeamContext.Provider>
  )
}

function WisdomPage({ client: backend }) {
  const client = usePageClient(backend)
  const { connectionId, profile } = client.owner
  const gateway = useValue(host.state.gateway) || 'unknown'
  const [manualGeneration, setManualGeneration] = useState(0)
  const tracker = useRef({ generation: 0, gateway: null, manualGeneration: -1, mounted: true, signature: null }).current
  tracker.mounted = true
  const lifecycle = { ...lifecycleFor({ connectionId, profile }, gateway, manualGeneration, tracker), mounted: () => tracker.mounted && client.active() }
  lifecycle.key = JSON.stringify([connectionId, profile, client.epoch, lifecycle.generation])
  const [tab, setTab] = useState('team')
  useShareHandoff({ connectionId, profile }, () => setTab('contribute'))
  const available = client.active() && Boolean(connectionId) && gateway === 'open'
  const view = useQuery(queryOptions(['view', lifecycle.key], async () => {
    const current = await client.rest('/views', { method: 'POST' })
    if (current.profile && current.profile !== profile) throw new Error(teamCopy.agents.unavailable)
    return current
  }, available))
  const bootstrap = useQuery(queryOptions(['bootstrap', lifecycle.key], () => client.rest('/bootstrap'), available))
  useAccountReturn(available && bootstrap.data?.status?.state === 'signed_out', () => setManualGeneration(value => value + 1))
  const surfaces = bootstrap.data?.surfaces || {}
  useEffect(() => () => { tracker.mounted = false; tracker.generation += 1 }, [tracker])

  let content
  if (!available) {
    content = jsxs('div', { className: 'space-y-3', children: [
      jsx(EmptyState, { title: 'Team Skills unavailable', description: connectionId ? `Gateway is ${gateway}. Reconnect before opening a new review.` : 'Desktop did not provide a connection identity. This SDK/backend combination cannot safely route Wisdom operations.' }),
      jsx(Button, { onClick: () => setManualGeneration(value => value + 1), type: 'button', variant: 'secondary', children: 'Recheck connection' })
    ] })
  } else if (bootstrap.error || view.error) {
    const error = [bootstrap.error, view.error].find(isAuthError) || bootstrap.error || view.error
    content = jsxs('div', { className: 'space-y-3', children: [
      jsx(EmptyState, { title: isAuthError(error) ? 'Ownership must be rechecked' : 'Team Skills unavailable', description: isAuthError(error) ? 'The backend rejected this owner/view. Cached data was dropped; create a fresh view for the current connection and profile.' : failureText(error) }),
      jsx(Button, { onClick: isUnavailable(error) ? () => {
        if (bootstrap.error) bootstrap.refetch()
        if (view.error) view.refetch()
      } : () => setManualGeneration(value => value + 1), type: 'button', variant: 'secondary', children: isUnavailable(error) ? 'Retry' : 'Reload with a fresh review' })
    ] })
  } else if (!bootstrap.data || !view.data) {
    content = jsx(TeamGridSkeleton, {})
  } else if (bootstrap.data.status?.configured !== true || (view.data.access && view.data.access !== 'ready')) {
    const access = view.data.access && view.data.access !== 'ready' ? view.data.access : bootstrap.data.status?.state
    content = jsx(AccountAccess, { client, lifecycle, state: access })
  } else {
    // An earlier action that has not finished shows where it was started.
    const pending = (bootstrap.data.status.pending_operations || []).filter(row =>
      tab === 'contribute' ? row.kind === 'publication' : row.kind !== 'publication')
    const notices = pending.length ? jsx('div', { className: 'team-page-section', children: pending.map(row => jsx(OperationOutcome, {
      kind: ({ publication: 'Publication', install: 'Install', update: 'Update', wisdom_setup: 'Setup' })[row.kind] || 'Action',
      result: { ...row, phase: row.phase || row.stage,
        detail: 'An earlier action has not finished. Open a terminal and run hermes wisdom status --json to check its current state before trying again.' }
    }, row.operation_id)) }) : null
    const settings = surfaces.notification_settings === true
    if (tab === 'team' || (tab === 'settings' && !settings)) {
      return jsx('div', { className: pageClass, 'data-page-surface': '', children: jsx(TeamSkills, {
        client, lifecycle, notices, viewId: view.data.view_id,
        onSettings: settings ? () => setTab('settings') : null,
        onShare: () => setTab('contribute')
      }, lifecycle.key) })
    }
    content = jsxs(Fragment, { children: [notices, tab === 'settings'
      ? jsx(Settings, { bootstrap: bootstrap.data, client, lifecycle, viewId: view.data.view_id })
      : jsx(Contributions, { client, lifecycle, viewId: view.data.view_id, shareSuggestions: surfaces.share_suggestions === true })] })
  }

  const sub = { contribute: teamCopy.page.share, settings: teamCopy.page.settings }[tab]
  return jsxs('div', { className: pageClass, 'data-page-surface': '', children: [
    jsx(TeamPageHeader, {
      title: sub || teamCopy.page.title,
      actions: sub ? jsx(Button, { onClick: () => setTab('team'), type: 'button', variant: 'ghost', children: teamCopy.page.back }) : null
    }),
    jsx('main', { className: 'team-page-section', children: content })
  ] })
}

export default {
  id: PLUGIN_ID,
  name: 'Team Skills',
  description: 'Share, browse, install, and update team skills with exact review.',
  defaultEnabled: false,
  register(ctx) {
    let active = true
    let warmed = false
    let warming = null
    // Serialize startup requests until the first succeeds so they cannot race mounting the plugin.
    const client = { active: () => active, rest: async (...args) => {
      const started = epoch
      const send = () => {
        if (!active || started !== epoch) throw staleError('This agent changed.')
        return ctx.rest(...args)
      }
      while (!warmed) {
        if (warming) {
          await warming
          if (!active || started !== epoch) throw staleError('This agent changed.')
        } else {
          const first = Promise.resolve().then(send)
          warming = first.then(() => { warmed = true; warming = null }, () => { warming = null })
          return first
        }
      }
      return send()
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
    client.outcome = (operation, result, id, profile) => {
      const pending = client.previewResult
      if (!active || !pending || pending.id !== id || pending.target?.action !== operation || pending.target.profile !== profile) return
      delete client.previewResult
      pending.onResult(result)
    }
    const invalidate = () => {
      epoch += 1
      delete client.previewSelection
      delete client.previewResult
      listeners.forEach(listener => listener())
    }
    const stop = [host.state.profile, host.state.connectionId, host.state.gateway].map(atom => atom.listen(invalidate))
    const focused = host.state.focusedSessionOwner
    if (focused) {
      // The host recomputes the owner on session-list updates, even for an unchanged pair.
      let previous = focused.get()
      stop.push(focused.listen(() => {
        const owner = focused.get()
        if (previous?.connectionId !== owner?.connectionId || previous?.profile !== owner?.profile) invalidate()
        previous = owner
      }))
    }
    ctx.onDispose(() => { active = false; epoch += 1; stop.forEach(dispose => dispose()); slashDialog.close() })
    // The page's stylesheet lives while the plugin is enabled. It is unlayered, so it wins over the
    // app's utility classes on the few shared components it restyles (the side sheet).
    if (globalThis.document) {
      const style = document.createElement('style')
      style.dataset.plugin = 'collective-wisdom'
      style.textContent = teamCss
      document.head.append(style)
      ctx.onDispose(() => style.remove())
    }
    const page = { id: PAGE_ID, title: teamCopy.page.title, render: () => jsx(WisdomPage, { client }) }
    const location = marketArea
      ? [{ ...page, area: marketArea, data: {
          label: teamCopy.card.team, sharedBy: teamCopy.card.yourTeam,
          discover: props => <TeamDiscovery {...props} client={client} />
        } }]
      : [
          { ...page, area: ROUTES_AREA, data: { path: WISDOM_ROUTE } },
          { id: 'nav', area: SIDEBAR_NAV_AREA, order: 60, data: { codicon: 'library', label: page.title, path: WISDOM_ROUTE } }
        ]
    const contributions = [
      ...location,
      { id: 'open', area: PALETTE_AREA, data: { id: 'collective-wisdom.open', label: 'Team Skills: Open', keywords: ['team', 'skills', 'wisdom', 'catalog', 'install', 'share'], run: () => host.navigate(WISDOM_ROUTE) } },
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
      // Plugin REST follows the active profile: declare the card to a newly selected one at once,
      // and again when its backend connects, since a check-in sent before that is lost.
      const unlisten = host.state.profile?.subscribe?.(checkIn)
      const unlistenGateway = host.state.gateway?.subscribe?.(() => { if (host.state.gateway.get?.() === 'open') checkIn() })
      ctx.onDispose(() => {
        clearTimeout(timers.handle)
        for (const stop of [unlisten, unlistenGateway]) if (typeof stop === 'function') stop()
      })
    }
    ctx.registerMany(contributions)
  }
}
