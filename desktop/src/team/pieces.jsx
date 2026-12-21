// What a card and the skill sheet share: the page's context, a skill's category header, usage,
// author, status pill and its one action.
import { Badge, Button, icons, PixelIcon } from '@hermes/plugin-sdk'
import { createContext, useContext } from 'react'

import { copy } from './copy'
import { CATEGORY_ICON, isInstalled } from './model'
import { Avatar } from './ui'

/** The page's own handles: `open` a skill's sheet, `act` (install or update it), the skill an
 *  action is running for (`busy`), the team's name and whether the viewer is an admin. */
export const TeamContext = createContext(null)
export const useTeam = () => useContext(TeamContext)

export function teamUsage(skill, measure = 'used') {
  if (measure === 'used' && skill.used !== null) return copy.usage.members(skill.used)
  return skill.installs === null ? null : copy.usage.installs(skill.installs)
}

export function TeamAuthor({ lead, skill }) {
  if (!skill.byline) return null
  return (
    <span className="team-sheet-author">
      {lead}
      <Avatar className="team-sheet-avatar" name={skill.author ?? skill.byline} />
      {skill.byline}
    </span>
  )
}

export function recommendedLabel(skill) {
  return skill.recommended ? `${copy.card.recommended} v${skill.installVersion}` : undefined
}

export function RecommendedBadge({ skill }) {
  return skill.recommended ? <Badge className="shrink-0" size="xs" variant="success">{recommendedLabel(skill)}</Badge> : null
}

export function TeamCardCategory({ category, children }) {
  return (
    <header className="team-card-category">
      <span aria-hidden className="team-icon-badge">
        <PixelIcon name={category?.icon ?? CATEGORY_ICON} />
      </span>
      {category && <span className="team-card-category-label">{category.label}</span>}
      <span className="team-card-marks">{children}</span>
    </header>
  )
}

/** The sheet always shows a status. Cards with an action show the button instead. */
export function StatusPill({ skill, card = false }) {
  const { status, installed, installedVersion } = copy.card
  const pill = (label, variant = 'muted') => (
    <Badge variant={variant}>
      <span aria-hidden className="team-status-dot" />
      {label}
    </Badge>
  )
  if (skill.status === 'taken_down') return pill(status.takenDown, 'destructive')
  if (skill.status === 'unpublished') return pill(status.unpublished)
  if (skill.install === 'local') return pill(status.localCopy)
  if (card && skill.install === 'unavailable') return pill(status.unavailable)
  if (isInstalled(skill)) return pill(skill.installedVersion ? installedVersion(skill.installedVersion) : installed, 'success')
  return pill(status.published, 'success')
}

export function actionLabel(skill) {
  if (skill.install === 'update') return copy.card.update(skill.version)
  return skill.install === 'removed' ? copy.card.reinstall : copy.card.install
}

export function TeamSkillAction({ skill, team }) {
  if (skill.status !== 'active' || skill.install === 'local' || skill.install === 'unavailable') {
    return <StatusPill card skill={skill} />
  }
  const press = run => event => {
    event.stopPropagation()
    run(skill)
  }
  if (skill.install === 'installed') {
    return (
      <Button onClick={press(team.open)} size="xs" variant="outline">
        <icons.Check />
        {copy.card.installed}
      </Button>
    )
  }
  return (
    <Button disabled={team.busy !== null} loading={team.busy === skill.id} onClick={press(team.act)}
      size="xs" variant={skill.install === 'update' ? undefined : 'secondary'}>
      {actionLabel(skill)}
    </Button>
  )
}
