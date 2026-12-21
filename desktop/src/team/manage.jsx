// The sheet's Manage step: unpublish, take down, restore or publish one skill, with the reason
// the Activity log records. The Gateway decides; a refusal that changes nothing stays here.
import { Badge, Button, DialogDescription, DialogTitle, host, icons, Textarea } from '@hermes/plugin-sdk'
import { useEffect, useId, useRef, useState } from 'react'

import { copy } from './copy'
import { TeamAuthor, useTeam } from './pieces'
import { Alert } from './ui'

const words = copy.manage
const REASON_BYTES = 1024
const reasonBytes = text => new TextEncoder().encode(text).length
export const REMOVES = ['unpublish', 'takedown']

const statusOf = error => error?.status ?? error?.statusCode ?? Number(/\b(403|404|409)\b/.exec(String(error?.message))?.[1])

export function TeamManageStep({ action, onBack, onDone, skill }) {
  const team = useTeam()
  const step = words.steps[action]
  const field = useId()
  const reasonField = useRef(null)
  const back = useRef(null)
  const [reason, setReason] = useState('')
  const [problem, setProblem] = useState(null)
  const [failure, setFailure] = useState(null)
  const [busy, setBusy] = useState(false)
  const takesReason = action !== 'publish'
  const removes = REMOVES.includes(action)
  const role = (action === 'unpublish' || action === 'publish') && skill.mine ? 'author' : 'admin'
  const tooLong = reasonBytes(reason.trim()) > REASON_BYTES

  useEffect(() => {
    (reasonField.current ?? back.current)?.focus({ preventScroll: true })
  }, [])

  const submit = async () => {
    const given = reason.trim()
    if (takesReason && (!given || tooLong)) {
      setProblem(given ? words.reasonTooLong : step.reasonRequired)
      reasonField.current?.focus()
      return
    }
    setBusy(true)
    setFailure(null)
    try {
      await team.rest(`/team/${encodeURIComponent(skill.id)}/manage`, {
        body: { action, reason: takesReason ? given : null, takedown_generation: skill.row.takedown_generation, view_id: team.viewId },
        method: 'POST'
      })
      await team.refresh()
      host.notify({ kind: 'success', message: step.done })
      onDone(null)
    } catch (error) {
      const status = statusOf(error)
      if (status === 409 || status === 404) {
        await team.refresh()
        onDone(status === 409 ? words.changed : words.gone)
      } else {
        setFailure(status === 403 ? words.denied : words.failed)
        setBusy(false)
      }
    }
  }

  return (
    <>
      <div className="team-sheet-scroll">
        <Button className="team-manage-back" disabled={busy} onClick={onBack} ref={back} size="sm" variant="outline">
          <icons.ChevronLeft />
          {words.back}
        </Button>
        <header className="team-sheet-header">
          <div className="team-sheet-heading">
            <div className="team-sheet-title-row">
              <DialogTitle>{step.title}</DialogTitle>
              <Badge variant={removes ? 'destructive' : 'default'}>{words.roles[role]}</Badge>
            </div>
            <DialogDescription className="team-sheet-byline">
              <span>{skill.name}</span>
              <TeamAuthor lead={words.by} skill={skill} />
            </DialogDescription>
          </div>
        </header>
        <div className="team-sheet-card team-manage-effects">
          {step.effects.length > 0 ? (
            <>
              <p className="team-manage-lead">{words.willBe}</p>
              <ul>{step.effects.map(effect => <li key={effect}>{effect}</li>)}</ul>
            </>
          ) : <p>{step.body}</p>}
          {step.note && <p className="team-manage-note">{step.note}</p>}
        </div>
        {takesReason && (
          <div className="team-manage-reason">
            <label className="team-manage-label" htmlFor={field}>
              <span>{step.reasonLabel} <span aria-hidden>*</span></span>
              <span className="team-manage-recorded">{words.recorded}</span>
            </label>
            <Textarea
              aria-describedby={problem ? `${field}-error` : undefined}
              aria-invalid={Boolean(problem) || undefined}
              aria-required
              disabled={busy}
              id={field}
              onChange={event => {
                const next = event.target.value
                setReason(next)
                setProblem(reasonBytes(next.trim()) > REASON_BYTES ? words.reasonTooLong : null)
              }}
              placeholder={step.reasonPlaceholder}
              ref={reasonField}
              rows={3}
              spellCheck
              value={reason}
            />
            {problem && <p className="team-sheet-error" id={`${field}-error`} role="alert">{problem}</p>}
          </div>
        )}
        {failure && <Alert tone="danger">{failure}</Alert>}
      </div>
      <footer className="team-sheet-footer">
        <Button disabled={busy} onClick={onBack} variant="ghost">{words.cancel}</Button>
        <span className="team-sheet-footer-end">
          <Button disabled={busy || tooLong} loading={busy} onClick={() => void submit()} variant={removes ? 'destructive' : 'default'}>
            {step.confirm}
          </Button>
        </span>
      </footer>
    </>
  )
}
