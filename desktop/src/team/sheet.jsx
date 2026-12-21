// A team skill's side sheet: who shared it, what it is, the agents that have it, its checks and
// versions, and installing, updating, removing or managing it.
import {
  Badge,
  Button,
  Codicon,
  CopyButton,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DisclosureCaret,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  icons,
  RowButton,
  Skeleton,
  useQuery
} from '@hermes/plugin-sdk'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'

import { TeamSheetAgents, useAgentAccess, useTeamAgents } from './agents'
import { copy } from './copy'
import { REMOVES, TeamManageStep } from './manage'
import { isInstalled, requirementsOf, teamSkill } from './model'
import { RecommendedBadge, StatusPill, TeamAuthor, teamUsage, useTeam } from './pieces'
import { Alert, Avatar } from './ui'

const words = copy.sheet
const MANAGE_ORDER = ['restore', 'publish', 'unpublish', 'takedown']
const VIEWER = 'You'
const day = ms => (ms === null || ms === undefined ? null : new Date(ms).toLocaleDateString(undefined, { dateStyle: 'medium' }))
const byline = name => (name === VIEWER ? words.byYou : words.by(name))
const isGone = error => error?.status === 404 || error?.statusCode === 404 || /\b404\b/.test(String(error?.message))

function SheetHeader({ skill }) {
  const facts = [
    skill.category?.label,
    skill.version && copy.card.version(skill.version),
    teamUsage(skill)
  ].filter(Boolean)
  return (
    <header className="team-sheet-header">
      <Avatar className="team-sheet-tile" name={skill.name} />
      <div className="team-sheet-heading">
        <div className="team-sheet-title-row">
          <DialogTitle>{skill.name}</DialogTitle>
          <StatusPill skill={skill} />
          <RecommendedBadge skill={skill} />
        </div>
        <DialogDescription className="team-sheet-byline">
          <TeamAuthor lead={words.sharedBy} skill={skill} />
          {facts.map(fact => <span key={fact}>{fact}</span>)}
        </DialogDescription>
      </div>
    </header>
  )
}

function HiddenBanner({ skill }) {
  if (skill.status === 'active') return null
  const by = skill.status === 'taken_down' ? words.hiddenBy.takenDown
    : skill.statusBy === 'admin' ? words.hiddenBy.admin
      : skill.mine ? words.hiddenBy.you : words.hiddenBy.author
  return <Alert title={words.hidden} tone="danger">{[by, skill.statusReason && words.reason(skill.statusReason)].filter(Boolean).join(' ')}</Alert>
}

/** A row that opens: its title, a short note, the caret. */
function SheetRow({ children, note, title }) {
  const [open, setOpen] = useState(false)
  return (
    <section className="team-sheet-row" data-open={open || undefined}>
      <RowButton aria-expanded={open} className="team-sheet-row-head" onClick={() => setOpen(value => !value)}>
        <span className="team-sheet-row-title">{title}</span>
        <span className="team-sheet-row-note">{note}</span>
        <DisclosureCaret open={open} />
      </RowButton>
      {open && <div className="team-sheet-row-body">{children}</div>}
    </section>
  )
}

function About({ organization, skill, versions }) {
  const text = useRef(null)
  const [expanded, setExpanded] = useState(false)
  const [overflows, setOverflows] = useState(false)
  useLayoutEffect(() => {
    const node = text.current
    if (node && !expanded) setOverflows(node.scrollHeight > node.clientHeight + 1)
  }, [expanded, skill.description])
  const version = skill.version && (versions?.[0]?.version === skill.version ? words.latest : copy.card.version)(skill.version)
  const cells = [
    [words.meta.version, version],
    [words.meta.published, day(skill.publishedAt)],
    [words.meta.requirements, requirementsOf(skill.row.system_spec, copy.requirements).join(' · ')],
    [words.meta.team, organization]
  ].filter(cell => Boolean(cell[1]))
  return (
    <section className="team-sheet-block">
      <h3>{words.about}</h3>
      <div className="team-sheet-card">
        <p className="team-sheet-about" data-clamped={!expanded || undefined} ref={text}>{skill.description}</p>
        {(overflows || expanded) && (
          <Button className="team-sheet-more" onClick={() => setExpanded(value => !value)} size="inline" variant="link">
            {expanded ? words.showLess : words.showMore}
          </Button>
        )}
        {cells.length > 0 && (
          <dl className="team-sheet-meta">
            {cells.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        )}
      </div>
    </section>
  )
}

// The Portal's sentence for each Gateway check that passed; a check that did not pass keeps the
// Gateway's own label and its finding lines.
const PASSING = {
  private_keys: 'No detected credentials or private keys',
  live_credentials: 'No detected credentials or private keys',
  organization_policy: 'No organization policy violations',
  personal_information: 'No personal information detected',
  secret_like_assignments: 'No secret-like assignments detected'
}
const CHECK_ICON = { failed: 'warning', passed: 'check', unknown: 'circle-outline' }

function securityChecks(check) {
  const rows = []
  for (const item of Array.isArray(check?.checks) ? check.checks : []) {
    if (typeof item?.key !== 'string') continue
    const status = item.status === 'pass' ? 'passed' : item.status === 'unavailable' || typeof item.status !== 'string' ? 'unknown' : 'failed'
    const label = (status === 'passed' && PASSING[item.key]) || item.label || item.key
    if (status === 'passed' && rows.some(row => row.status === 'passed' && row.label === label)) continue
    const detail = status === 'failed' && Array.isArray(item.details) ? item.details.filter(line => typeof line === 'string').join(' ') : ''
    rows.push({ detail, id: item.key, label, status })
  }
  return rows
}

function Checks({ skill }) {
  const checks = securityChecks(skill.row.security_check)
  if (checks.length === 0) return null
  const passed = checks.filter(check => check.status === 'passed').length
  return (
    <SheetRow note={passed === checks.length ? words.passed(passed) : words.passedOf(passed, checks.length)} title={words.securityChecks}>
      <ul className="team-sheet-checks">
        {checks.map(check => (
          <li data-status={check.status} key={check.id}>
            <Codicon name={CHECK_ICON[check.status]} />
            <div>
              <span className="team-sheet-check-label">{check.label}</span>
              {check.status !== 'passed' && <span className="team-sheet-check-status">{words.checkStatus[check.status]}</span>}
              {check.detail && <p>{check.detail}</p>}
            </div>
          </li>
        ))}
      </ul>
    </SheetRow>
  )
}

function Versions({ shown, versions }) {
  if (versions.length === 0) return null
  return (
    <SheetRow note={words.versionCount(versions.length)} title={words.versionHistory}>
      <ol className="team-sheet-timeline">
        {versions.map(row => (
          <li data-current={row.version === shown || undefined} key={row.version}>
            <div className="team-sheet-timeline-head">
              <span className="team-sheet-timeline-title">{copy.card.version(row.version)}</span>
              {row.version === shown && <Badge size="xs" variant="default">{words.viewing}</Badge>}
              <span className="team-sheet-timeline-note">
                {[row.author && byline(row.author), day(Date.parse(row.published_at) || null)].filter(Boolean).join(' | ')}
              </span>
            </div>
            {row.summary && <p>{row.summary}</p>}
          </li>
        ))}
      </ol>
    </SheetRow>
  )
}

function Advanced({ hash }) {
  if (!hash) return null
  return (
    <SheetRow note={words.advancedNote} title={words.advanced}>
      <div className="team-sheet-hash">
        <span className="team-sheet-hash-label">{words.contentHash}</span>
        <code data-selectable-text="true">{hash}</code>
        <CopyButton appearance="icon" buttonSize="icon-xs" label={words.copyHash} text={hash} />
      </div>
    </SheetRow>
  )
}

/** What happened to a skill that is not live: its latest change and its latest publication. */
function Activity({ skill, versions }) {
  const events = [
    { actor: skill.statusBy ? words.byRole[skill.statusBy] : null, at: skill.statusAt, kind: skill.status, reason: skill.statusReason },
    ...(versions[0] ? [{ actor: versions[0].author && byline(versions[0].author), at: Date.parse(versions[0].published_at) || null, kind: 'published' }] : [])
  ].sort((a, b) => (b.at ?? 0) - (a.at ?? 0))
  return (
    <section className="team-sheet-block">
      <header className="team-sheet-block-head">
        <h3>{words.activity}</h3>
        <span>{words.activityCount(events.length)}</span>
      </header>
      <ol className="team-sheet-card team-sheet-timeline" data-activity="">
        {events.map((event, index) => (
          <li data-current={index === 0 || undefined} key={event.kind}>
            <div className="team-sheet-timeline-head">
              <span className="team-sheet-timeline-title">{words.activityKinds[event.kind]}</span>
              <span className="team-sheet-timeline-note">{[event.actor, day(event.at)].filter(Boolean).join(' | ')}</span>
            </div>
            {event.reason && <p>{words.quote(event.reason)}</p>}
          </li>
        ))}
      </ol>
    </section>
  )
}

function ManageMenu({ onPick, skill, trigger }) {
  const offered = MANAGE_ORDER.filter(action => skill.manage.includes(action))
  if (offered.length === 0) return null
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button ref={trigger} variant="outline">
          {copy.manage.menu}
          <icons.ChevronDown />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" side="top">
        {offered.map(action => (
          <DropdownMenuItem key={action} onSelect={() => onPick(action)} variant={REMOVES.includes(action) ? 'destructive' : 'default'}>
            {copy.manage.steps[action].title}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function primaryLabel(access, picking, skill, updating) {
  if (updating) return words.updateTo(skill.version ?? '')
  if (picking && access.installed.length > 0) return words.saveAccess
  if (!picking || access.chosen.length === 0) return skill.install === 'removed' ? words.reinstall : words.install
  return access.chosen.length === access.selectable.length ? words.installForAll : words.installFor(access.chosen.length)
}

function SheetFooter({ access, manageTrigger, onManage, picking, skill, target }) {
  const team = useTeam()
  const waiting = access.busy
  const updating = skill.install === 'update' && !(picking && access.dirty)
  const settled = !picking && (skill.install === 'installed' || skill.install === 'unavailable')
  const blocked = skill.status !== 'active'
    ? words.blocked(skill.status === 'taken_down' ? copy.card.status.takenDown : copy.card.status.unpublished)
    : !picking && skill.install === 'local' ? copy.agents.local : null
  const removal = picking
    ? access.installed.length > 0 && (
        <Button disabled={waiting || access.checking} onClick={access.removeAll} variant="ghost">
          {access.installed.length > 1 ? words.uninstallAll : words.uninstall}
        </Button>
      )
    : isInstalled(skill) && (
        <Button disabled={waiting} onClick={() => team.remove(skill)} variant={skill.install === 'installed' ? 'outline' : 'ghost'}>
          {words.uninstall}
        </Button>
      )
  return (
    <footer className="team-sheet-footer">
      {blocked && <p className="team-sheet-blocked">{blocked}</p>}
      <ManageMenu onPick={onManage} skill={skill} trigger={manageTrigger} />
      <span className="team-sheet-footer-end">
        {removal}
        {!settled && (
          <Button
            disabled={Boolean(blocked) || waiting || (picking && !updating && access.installed.length > 0 && !access.dirty)}
            loading={waiting}
            onClick={() => (updating || !picking ? team.act(skill, target) : access.save())}
          >
            {primaryLabel(access, picking, skill, updating)}
          </Button>
        )}
      </span>
    </footer>
  )
}

function Unavailable({ onClose }) {
  const close = useRef(null)
  useEffect(() => close.current?.focus({ preventScroll: true }), [])
  return (
    <>
      <div className="team-sheet-scroll">
        <div className="team-sheet-card team-sheet-unavailable">
          <Badge variant="muted">{copy.card.status.unavailable}</Badge>
          <DialogTitle>{words.unavailableTitle}</DialogTitle>
          <DialogDescription>{words.unavailableBody}</DialogDescription>
        </div>
      </div>
      <footer className="team-sheet-footer">
        <span className="team-sheet-footer-end">
          <Button onClick={onClose} ref={close} variant="outline">{words.close}</Button>
        </span>
      </footer>
    </>
  )
}

function SheetBody({ onClose, skill, step }) {
  const team = useTeam()
  const [manage, setManage] = useState(null)
  const [notice, setNotice] = useState(null)
  const [returns, setReturns] = useState(0)
  const manageTrigger = useRef(null)
  const { agents, isLoading } = useTeamAgents()
  const live = skill.status === 'active'
  const intent = team.initialAgent
  const other = intent && intent.profile !== team.scope?.profile
  const picking = live && (agents.length > 1 || Boolean(other))
  const access = useAgentAccess(agents, skill, picking)
  const shown = other && access.targetStatus
    ? teamSkill({ ...skill.row, installation_status: access.targetStatus }) : skill
  const checking = other && (isLoading || access.states.get(intent.profile) === 'checking')
  const unavailable = other && !checking && (!access.targetStatus || shown.install === 'unavailable')
  const changed = intent && intent.version !== (intent.action === 'install' ? shown.installVersion : shown.version)
  useEffect(() => {
    if (unavailable) team.unavailable()
  }, [unavailable, team])
  const detail = useQuery({
    queryFn: () => team.rest(`/team/${encodeURIComponent(skill.id)}`),
    queryKey: ['collective-wisdom', 'team-skill', team.key, skill.id, skill.version],
    gcTime: 0,
    retry: false
  })
  useEffect(() => {
    if (returns > 0) manageTrigger.current?.focus({ preventScroll: true })
  }, [returns])
  // A skill that is not live may have no version history to read; a live one that is missing
  // is gone from the team.
  const missing = isGone(detail.error)
  const gone = missing && live
  const { refresh } = team
  useEffect(() => {
    if (gone) void refresh()
  }, [gone, refresh])

  if (gone) return <Unavailable onClose={onClose} />
  if (step) return <div className="team-sheet-scroll"><SheetHeader skill={shown} />{step}</div>
  if (checking) {
    return <div className="team-sheet-scroll"><SheetHeader skill={skill} /><p>{copy.agents.checking}</p></div>
  }
  if (unavailable) {
    return <div className="team-sheet-scroll"><SheetHeader skill={skill} /><Alert>{copy.agents.unavailable}</Alert></div>
  }
  if (manage) {
    const leave = said => {
      setNotice(said)
      setManage(null)
      setReturns(count => count + 1)
    }
    return <TeamManageStep action={manage} onBack={() => leave(notice)} onDone={leave} skill={skill} />
  }
  const versions = detail.data?.versions ?? []
  return (
    <>
      <div className="team-sheet-scroll">
        <SheetHeader skill={shown} />
        {other && <Alert>{copy.agents.target(access.target.name)}</Alert>}
        {changed && <Alert>{copy.agents.changed}</Alert>}
        <HiddenBanner skill={skill} />
        {notice && <Alert icon="info">{notice}</Alert>}
        {picking && <TeamSheetAgents access={access} skill={skill} />}
        {team.admin && !live && <Activity skill={skill} versions={versions} />}
        <About organization={team.organization} skill={skill} versions={versions} />
        <Checks skill={skill} />
        {detail.isPending ? <Skeleton className="team-sheet-row-skeleton" />
          : detail.error && !missing ? (
            <Alert title={words.loadFailed}>
              <Button onClick={() => void detail.refetch()} size="xs" variant="text">{words.retry}</Button>
            </Alert>
          ) : (
            <>
              <Versions shown={skill.version} versions={versions} />
              <Advanced hash={versions.find(row => row.version === skill.version)?.content_hash} />
            </>
          )}
      </div>
      <SheetFooter
        access={access}
        manageTrigger={manageTrigger}
        onManage={action => { setNotice(null); setManage(action) }}
        picking={picking}
        skill={shown}
        target={other ? access.target : null}
      />
    </>
  )
}

/** The sheet for `skill` (null when closed); `step` is an install, update or removal review that
 *  stands in for the sheet's body while it is open. The last skill stays drawn while it closes. */
export function TeamSkillSheet({ onClose, skill, step }) {
  const last = useRef(null)
  if (skill) last.current = skill
  const shown = skill ?? last.current
  return (
    <Dialog onOpenChange={open => { if (!open) onClose() }} open={skill !== null}>
      <DialogContent bodyClassName="team-sheet-body" className="team-sheet" data-page-surface="">
        {shown && <SheetBody key={shown.id} onClose={onClose} skill={shown} step={step} />}
      </DialogContent>
    </Dialog>
  )
}
