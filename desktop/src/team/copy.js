// The Team Skills page's English copy. Counted phrases take the count first.
const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`

export const copy = {
  usage: {
    members: count => plural(count, 'teammate', 'teammates'),
    installs: count => plural(count, 'install', 'installs'),
    installsAtLeast: count => `${count}+ installs`
  },
  page: {
    title: 'Team Skills',
    subtitle: organization => organization
      ? `Ready-to-use skills shared by teammates at ${organization}.`
      : 'Ready-to-use skills shared by your teammates.',
    share: 'Share skill',
    settings: 'Settings',
    back: 'Back to Team Skills'
  },
  directory: {
    search: 'Search skills, topics, or teammates',
    installFilterLabel: 'Filter by installed',
    filters: {
      all: 'All',
      installed: 'Installed',
      notInstalled: 'Not installed',
      update: 'Update available',
      local: 'Local copy',
      retired: 'Retired'
    },
    allStatuses: 'All statuses',
    allCategories: 'All categories',
    statusChip: status => `Status: ${status}`,
    removeFilter: filter => `Remove filter: ${filter}`,
    clearAll: 'Clear all',
    attention: 'Needs your attention',
    updates: count => plural(count, 'update available', 'updates available'),
    popular: organization => organization ? `Popular at ${organization}` : 'Popular with your team',
    popularNote: (limit, threshold) => `Top ${limit} most installed (${threshold})`,
    previous: 'Previous',
    next: 'Next',
    allSkills: 'All skills',
    matchingSkills: 'Matching skills',
    skillCount: count => plural(count, 'skill', 'skills'),
    sort: label => `Sort: ${label}`,
    sorts: { used: 'Most used', installed: 'Most installed', newest: 'Newest' },
    noMatches: 'No skills match those filters.',
    empty: 'No Team Skills yet',
    emptyHint: 'Skills your teammates share will show up here.',
    loadFailed: 'Team Skills could not be loaded.',
    retry: 'Retry'
  },
  categories: {
    title: 'Categories',
    find: 'Find a category…',
    noMatches: 'No matching categories',
    selected: count => `${count} selected`,
    selectSome: 'Select one or more',
    show: count => `Show ${plural(count, 'skill', 'skills')}`,
    clear: 'Clear',
    more: (first, more) => `${first} +${more}`,
    groups: {
      company: 'Company-wide',
      build: 'Build & ship',
      market: 'Go-to-market',
      operations: 'Operations & governance',
      other: 'Other'
    },
    areas: {
      allOrg: 'All Org',
      engineering: 'Engineering',
      product: 'Product',
      design: 'Design',
      marketing: 'Marketing',
      sales: 'Sales & GTM',
      support: 'Customer Support',
      finance: 'Finance & Ops',
      people: 'People & HR',
      legal: 'Legal & Security'
    }
  },
  card: {
    team: 'Team',
    yourTeam: 'Your team',
    open: name => `Open ${name}`,
    rank: rank => `#${rank}`,
    you: 'You',
    recommended: 'Recommended',
    install: 'Install',
    installed: 'Installed',
    update: version => `Update v${version}`,
    reinstall: 'Reinstall',
    status: {
      published: 'Published',
      unpublished: 'Unpublished',
      takenDown: 'Taken down',
      localCopy: 'Local copy',
      unavailable: 'Unavailable'
    },
    installedVersion: version => `Installed · v${version}`,
    version: version => `v${version}`
  },
  sheet: {
    sharedBy: 'Shared by',
    hidden: 'This skill is hidden and blocked from new installs.',
    hiddenBy: {
      you: 'Unpublished by you.',
      author: 'Unpublished by the author.',
      admin: 'Unpublished by an admin.',
      takenDown: 'Taken down by an admin.'
    },
    reason: reason => `Reason: “${reason}”`,
    quote: text => `“${text}”`,
    about: 'About',
    showMore: 'Show more',
    showLess: 'Show less',
    meta: { version: 'Version', published: 'Published', requirements: 'Requirements', team: 'Team' },
    latest: version => `v${version} (latest)`,
    securityChecks: 'Security checks',
    passed: count => `${count} passed`,
    passedOf: (passed, total) => `${passed} of ${total} passed`,
    checkStatus: { passed: 'Passed', failed: 'Failed', unknown: 'Not checked' },
    versionHistory: 'Version history',
    versionCount: count => plural(count, 'version', 'versions'),
    viewing: 'Viewing',
    advanced: 'Advanced',
    advancedNote: 'Technical details',
    contentHash: 'Content hash',
    copyHash: 'Copy content hash',
    activity: 'Activity',
    activityCount: count => plural(count, 'activity', 'activities'),
    activityKinds: { published: 'Published', unpublished: 'Unpublished', taken_down: 'Taken down' },
    by: name => `by ${name}`,
    byYou: 'by you',
    byRole: { author: 'by the author', admin: 'by an admin' },
    install: 'Install skill',
    installFor: count => `Install for ${plural(count, 'agent', 'agents')}`,
    installForAll: 'Install for all agents',
    updateTo: version => `Update to v${version}`,
    reinstall: 'Reinstall skill',
    saveAccess: 'Save agent access',
    uninstall: 'Uninstall',
    uninstallAll: 'Uninstall from all agents',
    blocked: status => `Installation blocked: Skill is currently ${status}`,
    unavailableTitle: 'Skill not available',
    unavailableBody: 'This skill is no longer available in your organization’s directory. Members cannot view taken-down skills or takedown reasons.',
    close: 'Close',
    loadFailed: 'This skill’s details could not be loaded.',
    retry: 'Retry'
  },
  requirements: {
    hermes: version => `Hermes ${version}+`,
    anyHermes: 'Any Hermes version',
    sandbox: 'Sandbox only'
  },
  agents: {
    title: 'Agents',
    canUse: skill => `Agents that can use ${skill}`,
    none: 'No agents selected yet',
    choose: 'Choose agents',
    scopedTo: names => `Scoped to: ${names}`,
    count: count => plural(count, 'agent', 'agents'),
    all: 'All agents',
    applyAll: 'Apply to all agents',
    applyAllHint: 'Every agent you have now',
    selectToInstall: 'Select at least one agent before installing.',
    selectToSave: 'Select at least one agent before saving.',
    unavailable: 'Team Skills is not available for this agent.',
    checking: 'Checking…',
    local: 'Has its own copy of a skill with this name.',
    target: name => `Showing the installation for ${name}.`,
    changed: 'The offered version changed. Check the current version before continuing.',
    failed: name => `Could not finish the change for ${name}.`,
    saved: 'Agent access saved'
  },
  manage: {
    menu: 'Manage skill',
    back: 'Back to skill',
    roles: { author: 'Author action', admin: 'Admin action' },
    by: 'by',
    willBe: 'This skill will be:',
    recorded: 'Recorded in Activity log',
    cancel: 'Cancel',
    steps: {
      unpublish: {
        title: 'Unpublish skill',
        effects: ['Removed from the main directory.', 'Blocked from new installations.'],
        note: 'Existing installations and version history are preserved. You can restore availability at any time.',
        reasonLabel: 'Reason for unpublishing',
        reasonPlaceholder: 'e.g., Updating template for Q4 rubric...',
        reasonRequired: 'Reason is required to unpublish this skill',
        confirm: 'Unpublish',
        done: 'Skill unpublished'
      },
      takedown: {
        title: 'Take down skill',
        effects: ['Removed from the main directory.', 'Blocked from new installations.'],
        note: 'Version history is preserved for auditing. You can restore the skill once the issue is resolved.',
        reasonLabel: 'Reason for takedown',
        reasonPlaceholder: 'e.g., Exposes credentials or private data...',
        reasonRequired: 'Reason is required to take down this skill',
        confirm: 'Take down',
        done: 'Skill taken down'
      },
      restore: {
        title: 'Restore skill',
        effects: ['Restored to the main directory.', 'Unblocked for new installations.'],
        reasonLabel: 'Reason for restoring',
        reasonPlaceholder: 'e.g., Developer removed hardcoded credentials',
        reasonRequired: 'Reason is required to restore this skill',
        confirm: 'Restore',
        done: 'Skill restored'
      },
      publish: {
        title: 'Publish skill',
        body: 'This skill will be added back to the main directory and available for all users to install.',
        effects: [],
        note: 'The Activity log records that it was published again.',
        confirm: 'Publish',
        done: 'Skill published'
      }
    },
    reasonTooLong: 'This reason is too long. Shorten it and try again.',
    changed: 'This skill changed while you were looking at it. Here is its latest state.',
    denied: 'You are not allowed to do that to this skill.',
    gone: 'This skill is no longer available.',
    failed: 'That did not go through. Try again.'
  }
}
