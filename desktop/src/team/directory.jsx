// The Team Skills directory: search and filters, what needs attention, the Popular shelf and the
// grid of every skill.
import {
  Button,
  Codicon,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  EmptyState,
  icons,
  Kbd,
  Popover,
  PopoverContent,
  PopoverTrigger,
  RowButton,
  SearchField,
  SegmentedControl,
  Skeleton
} from '@hermes/plugin-sdk'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'

import { copy } from './copy'
import {
  categoryGroups,
  filtersActive,
  filterTeamSkills,
  initialFilters,
  popularSkills,
  sortMeasure,
  statusCounts,
  teamSort,
  teamSorts
} from './model'
import { RecommendedBadge, TeamCardCategory, TeamSkillAction, teamUsage, useTeam } from './pieces'
import { Alert, CheckMark, ChoiceItem } from './ui'

const d = copy.directory
// Statuses that need a decision; each shows as a chip once chosen.
const ATTENTION = [
  { id: 'update', tone: 'info' },
  { id: 'local', tone: 'warn' },
  { id: 'retired', tone: 'danger' }
]
const isChip = status => ATTENTION.some(item => item.id === status)
const OVERLAY = '[role="menu"], [role="dialog"], [role="alertdialog"], [role="listbox"], [aria-modal="true"]'
const editable = target =>
  target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))

/** `/` focuses the search field unless something else is being typed in or is open over the page. */
function useSearchHotkey() {
  const input = useRef(null)
  useEffect(() => {
    const onKeyDown = event => {
      if (event.key !== '/' || event.defaultPrevented || event.repeat || event.metaKey || event.ctrlKey ||
          event.altKey || editable(event.target)) return
      if (document.querySelector(OVERLAY) === null && input.current) {
        event.preventDefault()
        input.current.focus()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])
  return input
}

function TeamCard({ measure, rank, skill }) {
  const team = useTeam()
  const usage = teamUsage(skill, measure)
  return (
    <article className="team-card" data-skill-id={skill.id} data-status={skill.status}>
      <TeamCardCategory category={skill.category}>
        <RecommendedBadge skill={skill} />
        {rank !== undefined && <span className="team-card-rank">{copy.card.rank(rank)}</span>}
      </TeamCardCategory>
      <RowButton aria-haspopup="dialog" aria-label={copy.card.open(skill.name)} className="team-card-open" onClick={() => team.open(skill)}>
        <h3>{skill.name}</h3>
      </RowButton>
      <p className="team-card-description">{skill.description}</p>
      <footer className="team-card-footer">
        <span className="team-byline">{[skill.byline, usage].filter(Boolean).join(' · ')}</span>
        <span className="team-card-action">
          <TeamSkillAction skill={skill} team={team} />
        </span>
      </footer>
    </article>
  )
}

export function TeamGridSkeleton() {
  return (
    <div aria-busy className="team-grid">
      {Array.from({ length: 6 }, (_, index) => <Skeleton className="team-card-skeleton" key={index} />)}
    </div>
  )
}

function TeamGrid({ filtered, measure, skills }) {
  if (skills.length === 0) {
    return filtered ? <EmptyState title={d.noMatches} /> : <EmptyState description={d.emptyHint} title={d.empty} />
  }
  return (
    <div className="team-grid">
      {skills.map(skill => <TeamCard key={skill.id} measure={measure} skill={skill} />)}
    </div>
  )
}

/** The Popular shelf: one row of cards that scrolls sideways, faded where cards are hidden. */
function TeamPopular({ note, skills, title }) {
  const track = useRef(null)
  const [edges, setEdges] = useState({ end: false, start: false })
  const measure = useCallback(() => {
    const node = track.current
    if (!node) return
    const offset = Math.abs(node.scrollLeft)
    const next = { end: offset + node.clientWidth < node.scrollWidth - 1, start: offset > 1 }
    setEdges(current => (current.end === next.end && current.start === next.start ? current : next))
  }, [])
  useLayoutEffect(() => {
    const node = track.current
    measure()
    if (!node || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [measure, skills.length])
  const page = direction => {
    const node = track.current
    if (!node) return
    const rtl = getComputedStyle(node).direction === 'rtl'
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    node.scrollBy({ behavior: still ? 'auto' : 'smooth', left: direction * (rtl ? -1 : 1) * node.clientWidth * 0.75 })
  }
  return (
    <section className="team-shelf" data-team-shelf="popular">
      <header className="team-shelf-head">
        <h2>{title}</h2>
        <span className="team-shelf-note">{note}</span>
        <span className="team-shelf-end">
          <Button aria-label={d.previous} disabled={!edges.start} onClick={() => page(-1)} size="icon-xs" variant="ghost">
            <icons.ChevronLeft />
          </Button>
          <Button aria-label={d.next} disabled={!edges.end} onClick={() => page(1)} size="icon-xs" variant="ghost">
            <icons.ChevronRight />
          </Button>
        </span>
      </header>
      {/* A new ranking is a new row, so a snapped row never opens part-way along. */}
      <div
        className="team-popular-track"
        data-fade-end={edges.end || undefined}
        data-fade-start={edges.start || undefined}
        key={skills.map(skill => skill.id).join('\n')}
        onScroll={measure}
        ref={track}
      >
        {skills.map((skill, index) => <TeamCard key={skill.id} measure="installed" rank={index + 1} skill={skill} />)}
      </div>
    </section>
  )
}

function TeamSortMenu({ offered, onChange, value }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="sm" variant="ghost">
          {d.sort(d.sorts[value])}
          <icons.ChevronDown />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {offered.map(sort => (
          <ChoiceItem chosen={sort === value} key={sort} onSelect={() => onChange(sort)}>{d.sorts[sort]}</ChoiceItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** A member's filter: everything, or what is (not) installed here. */
function TeamInstallFilter({ counts, onChange, value }) {
  return (
    <div aria-label={d.installFilterLabel} role="group">
      <SegmentedControl
        onChange={onChange}
        options={[
          { id: 'all', label: d.filters.all },
          { id: 'installed', label: `${d.filters.installed} ${counts.installed}` },
          { id: 'notInstalled', label: `${d.filters.notInstalled} ${counts.notInstalled}` }
        ]}
        sizing="content"
        value={value}
      />
    </div>
  )
}

/** An admin's filter: install state, plus the statuses that need a decision. */
function TeamStatusMenu({ counts, onChange, value }) {
  const item = (status, label, tone) => (
    <ChoiceItem chosen={status === value} key={status} onSelect={() => onChange(status)}>
      {tone && <span aria-hidden className="team-status-dot" data-tone={tone} />}
      {label}
      <span className="team-filter-count">({counts[status]})</span>
    </ChoiceItem>
  )
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button className="team-filter-trigger" data-active={value !== 'all' || undefined} variant="outline">
          {value === 'all' ? d.allStatuses : d.filters[value]}
          <icons.ChevronDown />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {item('all', d.allStatuses)}
        {item('installed', d.filters.installed)}
        {item('notInstalled', d.filters.notInstalled)}
        <DropdownMenuSeparator />
        {ATTENTION.map(({ id, tone }) => item(id, d.filters[id], tone))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function TeamCategoryFilter({ chosen, groups, onChange, resultCount, selected }) {
  const words = copy.categories
  const [open, setOpen] = useState(false)
  const [find, setFind] = useState('')
  const needle = find.trim().toLowerCase()
  const shown = groups
    .map(group => ({ ...group, options: group.options.filter(option => option.label.toLowerCase().includes(needle)) }))
    .filter(group => group.options.length)
  const title = selected[0]?.label ?? d.allCategories
  const toggle = id => onChange(chosen.includes(id) ? chosen.filter(item => item !== id) : [...chosen, id])
  return (
    <Popover onOpenChange={next => { setOpen(next); setFind('') }} open={open}>
      <PopoverTrigger asChild>
        <Button className="team-filter-trigger" data-active={chosen.length > 0 || undefined} variant="outline">
          {selected.length > 1 ? words.more(title, selected.length - 1) : title}
          <icons.ChevronDown />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="team-category-popover" data-page-surface="" variant="menu">
        <header className="team-category-head">
          <span className="team-category-title">{words.title}</span>
          {chosen.length > 0 && <Button onClick={() => onChange([])} size="inline" variant="link">{words.clear}</Button>}
        </header>
        <SearchField aria-label={words.find} onChange={setFind} placeholder={words.find} value={find} variant="box" />
        <div className="team-category-list">
          {shown.length === 0 && <p className="team-category-empty">{words.noMatches}</p>}
          {shown.map(({ group, options }) => (
            <div aria-label={words.groups[group]} key={group} role="group">
              <div aria-hidden className="team-category-group">{words.groups[group]}</div>
              {options.map(({ id, label, count }) => {
                const checked = chosen.includes(id)
                return (
                  <RowButton aria-checked={checked} className="team-category-row" key={id} onClick={() => toggle(id)} role="checkbox">
                    <CheckMark checked={checked} />
                    <span>{label}</span>
                    <span className="team-filter-count">({count})</span>
                  </RowButton>
                )
              })}
            </div>
          ))}
        </div>
        <footer className="team-category-foot">
          <span className="team-category-hint">{chosen.length ? words.selected(chosen.length) : words.selectSome}</span>
          <Button onClick={() => setOpen(false)} size="sm">{words.show(resultCount)}</Button>
        </footer>
      </PopoverContent>
    </Popover>
  )
}

function TeamAppliedFilters({ categories, onClear, onRemoveCategory, onRemoveStatus, status }) {
  if (!status && categories.length === 0) return null
  const chip = (key, label, onRemove) => (
    <Button aria-label={d.removeFilter(label)} key={key} onClick={onRemove} size="xs" variant="chip">
      {label}
      <Codicon name="close" />
    </Button>
  )
  return (
    <div className="team-applied-filters">
      {status && chip('status', d.statusChip(status), onRemoveStatus)}
      {categories.map(({ id, label }) => chip(id, label, () => onRemoveCategory(id)))}
      <Button onClick={onClear} size="inline" variant="link">{d.clearAll}</Button>
    </div>
  )
}

function TeamAttention({ onShow, updates }) {
  if (updates === 0) return null
  return (
    <div className="team-attention">
      <span className="team-attention-label">{d.attention}</span>
      <Button onClick={onShow} size="xs" variant="ghost">
        <span aria-hidden className="team-status-dot" data-tone="info" />
        {d.updates(updates)}
      </Button>
    </div>
  )
}

/** The directory over `skills` (null while they load); `failure` is the listing's load error. */
export function TeamDirectory({ failure, onRetry, skills }) {
  const team = useTeam()
  const [filters, setFilters] = useState(initialFilters)
  const set = patch => setFilters(current => ({ ...current, ...patch }))
  const search = useSearchHotkey()
  const all = skills ?? []
  const sort = teamSort(filters.sort, all)
  const counts = useMemo(() => statusCounts(all), [all])
  const groups = useMemo(() => categoryGroups(all), [all])
  const listed = useMemo(() => filterTeamSkills(all, filters, sort), [all, filters, sort])
  const active = filtersActive(filters)
  const popular = active ? null : popularSkills(all)
  const chip = isChip(filters.status) ? d.filters[filters.status] : null
  const chosen = groups.flatMap(group => group.options).filter(option => filters.categories.includes(option.id))
  const StatusFilter = team.admin ? TeamStatusMenu : TeamInstallFilter
  return (
    <div className="team-directory">
      <div className="team-toolbar">
        <SearchField
          aria-label={d.search}
          containerClassName="team-search"
          escapeClears
          inputRef={search}
          onChange={query => set({ query })}
          placeholder={d.search}
          trailingAction={filters.query ? undefined : <Kbd>/</Kbd>}
          value={filters.query}
          variant="box"
        />
        <StatusFilter counts={counts} onChange={status => set({ status })} value={filters.status} />
        {groups.length > 0 && (
          <TeamCategoryFilter chosen={filters.categories} groups={groups} onChange={categories => set({ categories })} resultCount={listed.length} selected={chosen} />
        )}
      </div>
      <TeamAppliedFilters
        categories={chosen}
        onClear={() => set({ categories: [], status: 'all' })}
        onRemoveCategory={id => set({ categories: filters.categories.filter(item => item !== id) })}
        onRemoveStatus={() => set({ status: 'all' })}
        status={chip}
      />
      {failure && (
        <Alert title={d.loadFailed}>
          <p>{failure}</p>
          <Button onClick={onRetry} size="xs" variant="text">{d.retry}</Button>
        </Alert>
      )}
      {!team.admin && !active && <TeamAttention onShow={() => set({ status: 'update' })} updates={counts.update} />}
      {popular && (
        <TeamPopular
          note={d.popularNote(popular.skills.length, copy.usage.installsAtLeast(popular.threshold))}
          skills={popular.skills}
          title={d.popular(team.organization)}
        />
      )}
      <section className="team-shelf" data-team-shelf="all">
        <header className="team-shelf-head">
          <h2>{chip ?? (active ? d.matchingSkills : d.allSkills)}</h2>
          {skills && <span className="team-shelf-note">{d.skillCount(listed.length)}</span>}
          <span className="team-shelf-end">
            <TeamSortMenu offered={teamSorts(all)} onChange={next => set({ sort: next })} value={sort} />
          </span>
        </header>
        {skills ? <TeamGrid filtered={active} measure={sortMeasure(sort, all)} skills={listed} /> : <TeamGridSkeleton />}
      </section>
    </div>
  )
}
