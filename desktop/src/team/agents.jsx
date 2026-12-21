// Which of the user's agents have a team skill, and the picker that changes it. Another agent is
// read and changed through its own copy of this plugin, using the same reviews as this page.
import {
  AgentOrb,
  Button,
  Codicon,
  host,
  icons,
  Popover,
  PopoverContent,
  PopoverTrigger,
  RowButton,
  useQuery
} from '@hermes/plugin-sdk'
import { useState } from 'react'

import { copy } from './copy'
import { useTeam } from './pieces'
import { Alert, CheckMark } from './ui'

const words = copy.agents
const ORBS_SHOWN = 3
const STATES = { installed: 'installed', not_installed: 'available', removed: 'available', unmanaged_local: 'local' }
const canChoose = state => state === 'installed' || state === 'available'

/** The agents on this connection, the page's own marked `current`. */
export function useTeamAgents() {
  const team = useTeam()
  const { data, isLoading, error } = useQuery({
    enabled: Boolean(team.scope && host.profiles?.list),
    queryFn: () => host.profiles.list(team.scope),
    queryKey: ['collective-wisdom', 'team-agents', team.key],
    retry: false,
    gcTime: 0,
    staleTime: 60_000
  })
  const agents = (error ? [] : data?.profiles ?? []).map(profile => ({
    current: profile.name === team.scope.profile,
    scope: { connectionId: team.scope.connectionId, profile: profile.name },
    detail: profile.model ?? null,
    id: profile.name,
    name: profile.display_name || profile.name
  }))
  return { agents, isLoading }
}

// The page's own agent from the listing; every other from its own plugin, all read at once and
// `checking` until they answer.
function useAgentStates(agents, skill, enabled) {
  const team = useTeam()
  const others = agents.filter(agent => !agent.current)
  const { data } = useQuery({
    enabled: enabled && others.length > 0,
    queryFn: () => Promise.allSettled(others.map(agent => team.agentState(agent, skill))),
    queryKey: ['collective-wisdom', 'agent-states', team.key, skill.id, skill.version, others.map(agent => agent.id)],
    retry: false,
    gcTime: 0,
    staleTime: 30_000
  })
  const statuses = new Map()
  const own = agents.find(agent => agent.current)
  if (own) statuses.set(own.id, skill.row.installation_status)
  others.forEach((agent, index) => {
    const result = data?.[index]
    if (result) statuses.set(agent.id, result.value)
  })
  return statuses
}

/** The picker's draft over the agents that have the skill, and saving it. */
export function useAgentAccess(agents, skill, enabled) {
  const team = useTeam()
  const statuses = useAgentStates(agents, skill, enabled)
  const states = new Map(agents.map(({ id }) => [id, statuses.has(id) ? STATES[statuses.get(id)?.state] ?? 'unavailable' : 'checking']))
  const target = agents.find(agent => agent.id === team.initialAgent?.profile && agent.scope.connectionId === team.initialAgent.connectionId)
  // Store only explicit choices. A late status must never turn an existing grant into a removal.
  const [choices, setChoices] = useState(() => new Map())
  const [invalid, setInvalid] = useState(false)
  const installed = agents.filter(agent => states.get(agent.id) === 'installed')
  const selectable = agents.filter(agent => canChoose(states.get(agent.id)))
  const chosen = selectable.filter(agent =>
    choices.get(agent.id) ?? ((agent === target && team.initialAgent.action === 'install') || states.get(agent.id) === 'installed'))
  const add = chosen.filter(agent => states.get(agent.id) === 'available')
  const remove = installed.filter(agent => !chosen.includes(agent))
  const change = next => {
    setChoices(next)
    setInvalid(false)
  }
  const run = (toAdd, toRemove) => {
    setChoices(new Map())
    team.applyAgents(skill, toAdd, toRemove)
  }
  return {
    agents,
    busy: team.busy !== null,
    checking: agents.some(agent => states.get(agent.id) === 'checking'),
    chosen,
    dirty: add.length > 0 || remove.length > 0,
    installed,
    invalid,
    target,
    targetStatus: statuses.get(target?.id),
    removeAll: () => run([], installed),
    save: () => {
      if (chosen.length === 0) {
        setInvalid(true)
        return
      }
      run(add, remove)
    },
    selectable,
    states,
    toggle: agent => change(new Map(choices).set(agent.id, !chosen.includes(agent))),
    toggleAll: () => change(new Map(selectable.map(agent => [agent.id, chosen.length !== selectable.length])))
  }
}

function AgentRow({ access, agent }) {
  const { busy, chosen, selectable } = access
  const state = agent && access.states.get(agent.id)
  const checked = agent ? chosen.includes(agent) : selectable.length > 0 && chosen.length === selectable.length
  const disabled = agent ? !canChoose(state) : selectable.length === 0 || access.checking
  const detail = !agent ? words.applyAllHint : canChoose(state) ? agent.detail : words[state]
  return (
    <RowButton aria-checked={checked} className="team-agent-row" disabled={busy || disabled}
      onClick={agent ? () => access.toggle(agent) : access.toggleAll} role="checkbox">
      {agent ? <AgentOrb className="team-agent-orb" profile={agent.id} />
        : <span aria-hidden className="team-agent-all"><Codicon name="star-full" /></span>}
      <span className="team-agent-copy">
        <span className="team-agent-name">{agent ? agent.name : words.applyAll}</span>
        {detail && <span className="team-agent-detail">{detail}</span>}
      </span>
      <CheckMark checked={checked} />
    </RowButton>
  )
}

function PickerLabel({ access: { chosen, selectable } }) {
  if (chosen.length === 0) return words.choose
  return (
    <>
      <span aria-hidden className="team-agent-orbs">
        {chosen.slice(0, ORBS_SHOWN).map(agent => <AgentOrb className="team-agent-orb" key={agent.id} profile={agent.id} />)}
      </span>
      {chosen.length === selectable.length && selectable.length > 1 ? words.all : words.count(chosen.length)}
    </>
  )
}

export function TeamSheetAgents({ access, skill }) {
  const { agentFailure } = useTeam()
  const { chosen } = access
  return (
    <section className="team-sheet-block">
      <h3>{words.title}</h3>
      <div className="team-sheet-card team-sheet-agents" data-invalid={access.invalid || undefined}>
        <div className="team-sheet-agents-copy">
          <span className="team-sheet-agents-title">{words.canUse(skill.name)}</span>
          <span className="team-sheet-agents-note">
            {chosen.length ? words.scopedTo(chosen.map(agent => agent.name).join(', ')) : words.none}
          </span>
        </div>
        <Popover>
          <PopoverTrigger asChild>
            <Button
              aria-invalid={access.invalid || undefined}
              className="team-agent-trigger"
              disabled={access.busy}
              variant={access.invalid ? 'destructiveOutline' : 'outline'}
            >
              <PickerLabel access={access} />
              <icons.ChevronDown />
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="team-agent-popover" variant="menu">
            <AgentRow access={access} />
            <div className="team-agent-list" role="group">
              {access.agents.map(agent => <AgentRow access={access} agent={agent} key={agent.id} />)}
            </div>
          </PopoverContent>
        </Popover>
      </div>
      {access.invalid && (
        <p className="team-sheet-error" role="alert">{access.installed.length ? words.selectToSave : words.selectToInstall}</p>
      )}
      {agentFailure && (
        <Alert title={words.failed(agentFailure.agent.name)} tone="danger">
          <p className="team-sheet-failures">{agentFailure.reason}</p>
        </Alert>
      )}
    </section>
  )
}
