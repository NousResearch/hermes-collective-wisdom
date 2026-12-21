// A team skill as the page draws it, made from one `/team` row (a Gateway listing row plus the
// local installation status, the publisher's name, and what this viewer may change), and the
// directory's categories, filters, sorts and Popular shelf over those skills.

import { copy } from './copy'

const AREAS = {
  allOrg: { group: 'company', icon: 'globe', slugs: ['all-org', 'org', 'company', 'company-wide', 'general'] },
  engineering: { group: 'build', icon: 'code', slugs: ['engineering', 'eng', 'software-engineering', 'development'] },
  product: { group: 'build', icon: 'box', slugs: ['product', 'product-management', 'pm'] },
  design: { group: 'build', icon: 'colors-swatch', slugs: ['design', 'ux', 'ui'] },
  marketing: { group: 'market', icon: 'flag', slugs: ['marketing', 'growth'] },
  sales: { group: 'market', icon: 'chart-line', slugs: ['sales', 'gtm', 'sales-gtm', 'go-to-market'] },
  support: { group: 'market', icon: 'headphone', slugs: ['support', 'customer-support', 'cs', 'customer-success'] },
  finance: { group: 'operations', icon: 'coins', slugs: ['finance', 'finance-ops', 'accounting'] },
  people: { group: 'operations', icon: 'users', slugs: ['people', 'hr', 'people-hr', 'human-resources', 'recruiting'] },
  legal: { group: 'operations', icon: 'shield', slugs: ['legal', 'security', 'legal-security', 'compliance'] }
}
export const CATEGORY_ICON = 'icon-category'
const GROUPS = ['company', 'build', 'market', 'operations', 'other']
const AREA_BY_SLUG = new Map(Object.entries(AREAS).flatMap(([area, { slugs }]) => slugs.map(slug => [slug, area])))
const slugOf = value => value.trim().toLowerCase().replace(/&/g, ' ').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')

/** `expense-report-checker` → `Expense Report Checker`; anything else is kept as written. */
export function titleCase(value) {
  if (!/^[a-z0-9]+(?:[-_.][a-z0-9]+)*$/.test(value)) return value
  return value.split(/[-_.]/).map(word =>
    /^(pr|qa|api|sql|ui|ux|pdf|csv|seo|rss|crm|pto)$/.test(word) ? word.toUpperCase() : word.charAt(0).toUpperCase() + word.slice(1)
  ).join(' ').replace(/\bQ A\b/g, 'Q&A')
}

/** A known area keeps its own icon and group; any other category is grouped under Other. */
function teamCategory(value) {
  const slug = slugOf(value ?? '')
  if (!slug || slug === 'uncategorized') return null
  const area = AREA_BY_SLUG.get(slug)
  return area
    ? { id: area, group: AREAS[area].group, icon: AREAS[area].icon, label: copy.categories.areas[area] }
    : { id: slug, group: 'other', icon: CATEGORY_ICON, label: titleCase(slug) }
}

const STATUS = { active: 'active', archived: 'unpublished', taken_down: 'taken_down' }
const count = value => (Number.isInteger(value) && value >= 0 ? value : null)
const instant = value => {
  const ms = typeof value === 'string' ? Date.parse(value) : NaN
  return Number.isFinite(ms) ? ms : null
}

// The local copy's state, with an installed copy that is behind the latest version as `update`.
function installState(status, latest) {
  switch (status?.state) {
    case 'installed':
      return latest && status.installed_version && latest > status.installed_version ? 'update' : 'installed'
    case 'unmanaged_local': return 'local'
    case 'not_installed': return 'none'
    case 'removed': return 'removed'
    default: return 'unavailable'
  }
}

/** The Portal's requirements line from a version's `system_spec`. */
export function requirementsOf(spec, words) {
  if (!spec || typeof spec !== 'object') return []
  const minimum = spec.hermes?.minimum_version
  return [
    typeof minimum === 'string' && minimum ? words.hermes(minimum) : words.anyHermes,
    ...(spec.runtime?.sandbox === true ? [words.sandbox] : [])
  ]
}

export function teamSkill(row) {
  const name = titleCase(String(row.slug ?? '')) || 'Name unavailable'
  const category = teamCategory(row.category)
  const version = count(row.latest_version)
  const recommended = count(row.recommendation?.version) || null
  const install = installState(row.installation_status, version)
  const author = typeof row.author === 'string' && row.author ? row.author : null
  return {
    author,
    byline: row.mine === true ? copy.card.you : author,
    category,
    description: row.author_description ?? '',
    id: row.id,
    install,
    installedVersion: install === 'installed' || install === 'update' ? row.installation_status.installed_version ?? null : null,
    installs: count(row.install_count),
    manage: Array.isArray(row.manage) ? row.manage : [],
    mine: row.mine === true,
    name,
    publishedAt: instant(row.latest_published_at),
    recommended: recommended !== null,
    installVersion: recommended ?? version,
    row,
    search: [name, row.slug, row.author_description, row.category, row.author].join('\n').toLowerCase(),
    status: STATUS[row.state] ?? 'active',
    statusAt: instant(row.status_changed_at),
    statusBy: row.retired_by === 'admin' || row.retired_by === 'author' ? row.retired_by : null,
    statusReason: typeof row.status_reason === 'string' && row.status_reason ? row.status_reason : null,
    used: count(row.members_30d),
    version
  }
}

export const isInstalled = skill => skill.install === 'installed' || skill.install === 'update'
const live = skill => skill.status === 'active'

const byInstalls = (a, b) => (b.installs ?? -1) - (a.installs ?? -1) || a.name.localeCompare(b.name)
const byUsed = (a, b) => (b.used ?? -1) - (a.used ?? -1) || byInstalls(a, b)
const BY = { installed: byInstalls, used: byUsed }
const byMost = measure => (a, b) =>
  Number(live(b)) - Number(live(a)) || Number(b.recommended) - Number(a.recommended) || BY[measure](a, b)
const byNewest = (a, b) => Number(live(b)) - Number(live(a)) || (b.publishedAt ?? 0) - (a.publishedAt ?? 0) || byUsed(a, b)

/** Usage by teammates when the Gateway counts it for any skill, else installs. */
export const teamMeasure = skills => (skills.some(skill => skill.used !== null) ? 'used' : 'installed')
export const teamSorts = skills => (teamMeasure(skills) === 'used' ? ['used', 'installed', 'newest'] : ['installed', 'newest'])
export const teamSort = (chosen, skills) => (chosen && teamSorts(skills).includes(chosen) ? chosen : teamMeasure(skills))
export const sortMeasure = (sort, skills) => (sort === 'newest' ? teamMeasure(skills) : sort)

const FILTERS = {
  all: () => true,
  installed: isInstalled,
  local: skill => live(skill) && skill.install === 'local',
  notInstalled: skill => !isInstalled(skill),
  retired: skill => !live(skill),
  update: skill => live(skill) && skill.install === 'update'
}
export const initialFilters = { categories: [], query: '', sort: null, status: 'all' }
export const filtersActive = filters =>
  filters.status !== 'all' || filters.categories.length > 0 || filters.query.trim().length > 0

export function filterTeamSkills(skills, filters = initialFilters, sort = teamSort(filters.sort, skills)) {
  const query = filters.query.trim().toLowerCase()
  const chosen = new Set(filters.categories)
  return skills
    .filter(skill => FILTERS[filters.status](skill) &&
      (chosen.size === 0 || (skill.category !== null && chosen.has(skill.category.id))) &&
      (!query || skill.search.includes(query)))
    .sort(sort === 'newest' ? byNewest : byMost(sort))
}

export const statusCounts = skills =>
  Object.fromEntries(Object.entries(FILTERS).map(([status, test]) => [status, skills.filter(test).length]))

/** The categories in use, by group, each with its skill count. */
export function categoryGroups(skills) {
  const options = new Map()
  for (const { category } of skills) {
    if (category) {
      const option = options.get(category.id) ?? { ...category, count: 0 }
      option.count += 1
      options.set(category.id, option)
    }
  }
  return GROUPS
    .map(group => ({ group, options: [...options.values()].filter(option => option.group === group) }))
    .filter(({ options: rows }) => rows.length)
}

// Popular: the most installed live skills with at least 15 installs, shown once three qualify.
const POPULAR_THRESHOLD = 15
const POPULAR_LIMIT = 10
const POPULAR_MINIMUM = 3

export function popularSkills(skills) {
  const popular = skills
    .filter(skill => live(skill) && (skill.installs ?? 0) >= POPULAR_THRESHOLD)
    .sort(byInstalls)
    .slice(0, POPULAR_LIMIT)
  return popular.length >= POPULAR_MINIMUM ? { skills: popular, threshold: POPULAR_THRESHOLD } : null
}
