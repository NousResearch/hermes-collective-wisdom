// desktop/src/plugin.jsx
import {
  Badge as Badge4,
  Button as Button6,
  Checkbox,
  COMPOSER_AREAS,
  Dialog as Dialog2,
  DialogContent as DialogContent2,
  DialogDescription as DialogDescription3,
  DialogHeader,
  DialogTitle as DialogTitle3,
  EmptyState as EmptyState2,
  host as host3,
  icons as icons6,
  Input,
  PALETTE_AREA,
  ROUTES_AREA,
  SIDEBAR_NAV_AREA,
  Textarea as Textarea2,
  useMutation,
  useQuery as useQuery3,
  useQueryClient,
  useValue
} from "@hermes/plugin-sdk";
import * as pluginSdk from "@hermes/plugin-sdk";
import { Fragment as Fragment4, useCallback as useCallback2, useEffect as useEffect4, useLayoutEffect as useLayoutEffect3, useMemo as useMemo2, useRef as useRef4, useState as useState5, useSyncExternalStore } from "react";
import { jsx as jsx7, jsxs as jsxs7 } from "react/jsx-runtime";

// desktop/src/team/copy.js
var plural = (count2, one, many) => `${count2} ${count2 === 1 ? one : many}`;
var copy = {
  usage: {
    members: (count2) => plural(count2, "teammate", "teammates"),
    installs: (count2) => plural(count2, "install", "installs"),
    installsAtLeast: (count2) => `${count2}+ installs`
  },
  page: {
    title: "Team Skills",
    subtitle: (organization) => organization ? `Ready-to-use skills shared by teammates at ${organization}.` : "Ready-to-use skills shared by your teammates.",
    share: "Share skill",
    settings: "Settings",
    back: "Back to Team Skills"
  },
  directory: {
    search: "Search skills, topics, or teammates",
    installFilterLabel: "Filter by installed",
    filters: {
      all: "All",
      installed: "Installed",
      notInstalled: "Not installed",
      update: "Update available",
      local: "Local copy",
      retired: "Retired"
    },
    allStatuses: "All statuses",
    allCategories: "All categories",
    statusChip: (status) => `Status: ${status}`,
    removeFilter: (filter) => `Remove filter: ${filter}`,
    clearAll: "Clear all",
    attention: "Needs your attention",
    updates: (count2) => plural(count2, "update available", "updates available"),
    popular: (organization) => organization ? `Popular at ${organization}` : "Popular with your team",
    popularNote: (limit, threshold) => `Top ${limit} most installed (${threshold})`,
    previous: "Previous",
    next: "Next",
    allSkills: "All skills",
    matchingSkills: "Matching skills",
    skillCount: (count2) => plural(count2, "skill", "skills"),
    sort: (label2) => `Sort: ${label2}`,
    sorts: { used: "Most used", installed: "Most installed", newest: "Newest" },
    noMatches: "No skills match those filters.",
    empty: "No Team Skills yet",
    emptyHint: "Skills your teammates share will show up here.",
    loadFailed: "Team Skills could not be loaded.",
    retry: "Retry"
  },
  categories: {
    title: "Categories",
    find: "Find a category\u2026",
    noMatches: "No matching categories",
    selected: (count2) => `${count2} selected`,
    selectSome: "Select one or more",
    show: (count2) => `Show ${plural(count2, "skill", "skills")}`,
    clear: "Clear",
    more: (first, more) => `${first} +${more}`,
    groups: {
      company: "Company-wide",
      build: "Build & ship",
      market: "Go-to-market",
      operations: "Operations & governance",
      other: "Other"
    },
    areas: {
      allOrg: "All Org",
      engineering: "Engineering",
      product: "Product",
      design: "Design",
      marketing: "Marketing",
      sales: "Sales & GTM",
      support: "Customer Support",
      finance: "Finance & Ops",
      people: "People & HR",
      legal: "Legal & Security"
    }
  },
  card: {
    team: "Team",
    yourTeam: "Your team",
    open: (name) => `Open ${name}`,
    rank: (rank) => `#${rank}`,
    you: "You",
    recommended: "Recommended",
    install: "Install",
    installed: "Installed",
    update: (version) => `Update v${version}`,
    reinstall: "Reinstall",
    status: {
      published: "Published",
      unpublished: "Unpublished",
      takenDown: "Taken down",
      localCopy: "Local copy",
      unavailable: "Unavailable"
    },
    installedVersion: (version) => `Installed \xB7 v${version}`,
    version: (version) => `v${version}`
  },
  sheet: {
    sharedBy: "Shared by",
    hidden: "This skill is hidden and blocked from new installs.",
    hiddenBy: {
      you: "Unpublished by you.",
      author: "Unpublished by the author.",
      admin: "Unpublished by an admin.",
      takenDown: "Taken down by an admin."
    },
    reason: (reason) => `Reason: \u201C${reason}\u201D`,
    quote: (text2) => `\u201C${text2}\u201D`,
    about: "About",
    showMore: "Show more",
    showLess: "Show less",
    meta: { version: "Version", published: "Published", requirements: "Requirements", team: "Team" },
    latest: (version) => `v${version} (latest)`,
    securityChecks: "Security checks",
    passed: (count2) => `${count2} passed`,
    passedOf: (passed, total) => `${passed} of ${total} passed`,
    checkStatus: { passed: "Passed", failed: "Failed", unknown: "Not checked" },
    versionHistory: "Version history",
    versionCount: (count2) => plural(count2, "version", "versions"),
    viewing: "Viewing",
    advanced: "Advanced",
    advancedNote: "Technical details",
    contentHash: "Content hash",
    copyHash: "Copy content hash",
    activity: "Activity",
    activityCount: (count2) => plural(count2, "activity", "activities"),
    activityKinds: { published: "Published", unpublished: "Unpublished", taken_down: "Taken down" },
    by: (name) => `by ${name}`,
    byYou: "by you",
    byRole: { author: "by the author", admin: "by an admin" },
    install: "Install skill",
    installFor: (count2) => `Install for ${plural(count2, "agent", "agents")}`,
    installForAll: "Install for all agents",
    updateTo: (version) => `Update to v${version}`,
    reinstall: "Reinstall skill",
    saveAccess: "Save agent access",
    uninstall: "Uninstall",
    uninstallAll: "Uninstall from all agents",
    blocked: (status) => `Installation blocked: Skill is currently ${status}`,
    unavailableTitle: "Skill not available",
    unavailableBody: "This skill is no longer available in your organization\u2019s directory. Members cannot view taken-down skills or takedown reasons.",
    close: "Close",
    loadFailed: "This skill\u2019s details could not be loaded.",
    retry: "Retry"
  },
  requirements: {
    hermes: (version) => `Hermes ${version}+`,
    anyHermes: "Any Hermes version",
    sandbox: "Sandbox only"
  },
  agents: {
    title: "Agents",
    canUse: (skill) => `Agents that can use ${skill}`,
    none: "No agents selected yet",
    choose: "Choose agents",
    scopedTo: (names) => `Scoped to: ${names}`,
    count: (count2) => plural(count2, "agent", "agents"),
    all: "All agents",
    applyAll: "Apply to all agents",
    applyAllHint: "Every agent you have now",
    selectToInstall: "Select at least one agent before installing.",
    selectToSave: "Select at least one agent before saving.",
    unavailable: "Team Skills is not available for this agent.",
    checking: "Checking\u2026",
    local: "Has its own copy of a skill with this name.",
    target: (name) => `Showing the installation for ${name}.`,
    changed: "The offered version changed. Check the current version before continuing.",
    failed: (name) => `Could not finish the change for ${name}.`,
    saved: "Agent access saved"
  },
  manage: {
    menu: "Manage skill",
    back: "Back to skill",
    roles: { author: "Author action", admin: "Admin action" },
    by: "by",
    willBe: "This skill will be:",
    recorded: "Recorded in Activity log",
    cancel: "Cancel",
    steps: {
      unpublish: {
        title: "Unpublish skill",
        effects: ["Removed from the main directory.", "Blocked from new installations."],
        note: "Existing installations and version history are preserved. You can restore availability at any time.",
        reasonLabel: "Reason for unpublishing",
        reasonPlaceholder: "e.g., Updating template for Q4 rubric...",
        reasonRequired: "Reason is required to unpublish this skill",
        confirm: "Unpublish",
        done: "Skill unpublished"
      },
      takedown: {
        title: "Take down skill",
        effects: ["Removed from the main directory.", "Blocked from new installations."],
        note: "Version history is preserved for auditing. You can restore the skill once the issue is resolved.",
        reasonLabel: "Reason for takedown",
        reasonPlaceholder: "e.g., Exposes credentials or private data...",
        reasonRequired: "Reason is required to take down this skill",
        confirm: "Take down",
        done: "Skill taken down"
      },
      restore: {
        title: "Restore skill",
        effects: ["Restored to the main directory.", "Unblocked for new installations."],
        reasonLabel: "Reason for restoring",
        reasonPlaceholder: "e.g., Developer removed hardcoded credentials",
        reasonRequired: "Reason is required to restore this skill",
        confirm: "Restore",
        done: "Skill restored"
      },
      publish: {
        title: "Publish skill",
        body: "This skill will be added back to the main directory and available for all users to install.",
        effects: [],
        note: "The Activity log records that it was published again.",
        confirm: "Publish",
        done: "Skill published"
      }
    },
    reasonTooLong: "This reason is too long. Shorten it and try again.",
    changed: "This skill changed while you were looking at it. Here is its latest state.",
    denied: "You are not allowed to do that to this skill.",
    gone: "This skill is no longer available.",
    failed: "That did not go through. Try again."
  }
};

// desktop/src/team/directory.jsx
import {
  Button as Button2,
  Codicon as Codicon2,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  EmptyState,
  icons as icons2,
  Kbd,
  Popover,
  PopoverContent,
  PopoverTrigger,
  RowButton,
  SearchField,
  SegmentedControl,
  Skeleton
} from "@hermes/plugin-sdk";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

// desktop/src/team/model.js
var AREAS = {
  allOrg: { group: "company", icon: "globe", slugs: ["all-org", "org", "company", "company-wide", "general"] },
  engineering: { group: "build", icon: "code", slugs: ["engineering", "eng", "software-engineering", "development"] },
  product: { group: "build", icon: "box", slugs: ["product", "product-management", "pm"] },
  design: { group: "build", icon: "colors-swatch", slugs: ["design", "ux", "ui"] },
  marketing: { group: "market", icon: "flag", slugs: ["marketing", "growth"] },
  sales: { group: "market", icon: "chart-line", slugs: ["sales", "gtm", "sales-gtm", "go-to-market"] },
  support: { group: "market", icon: "headphone", slugs: ["support", "customer-support", "cs", "customer-success"] },
  finance: { group: "operations", icon: "coins", slugs: ["finance", "finance-ops", "accounting"] },
  people: { group: "operations", icon: "users", slugs: ["people", "hr", "people-hr", "human-resources", "recruiting"] },
  legal: { group: "operations", icon: "shield", slugs: ["legal", "security", "legal-security", "compliance"] }
};
var CATEGORY_ICON = "icon-category";
var GROUPS = ["company", "build", "market", "operations", "other"];
var AREA_BY_SLUG = new Map(Object.entries(AREAS).flatMap(([area, { slugs }]) => slugs.map((slug) => [slug, area])));
var slugOf = (value) => value.trim().toLowerCase().replace(/&/g, " ").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
function titleCase(value) {
  if (!/^[a-z0-9]+(?:[-_.][a-z0-9]+)*$/.test(value)) return value;
  return value.split(/[-_.]/).map(
    (word) => /^(pr|qa|api|sql|ui|ux|pdf|csv|seo|rss|crm|pto)$/.test(word) ? word.toUpperCase() : word.charAt(0).toUpperCase() + word.slice(1)
  ).join(" ").replace(/\bQ A\b/g, "Q&A");
}
function teamCategory(value) {
  const slug = slugOf(value ?? "");
  if (!slug || slug === "uncategorized") return null;
  const area = AREA_BY_SLUG.get(slug);
  return area ? { id: area, group: AREAS[area].group, icon: AREAS[area].icon, label: copy.categories.areas[area] } : { id: slug, group: "other", icon: CATEGORY_ICON, label: titleCase(slug) };
}
var STATUS = { active: "active", archived: "unpublished", taken_down: "taken_down" };
var count = (value) => Number.isInteger(value) && value >= 0 ? value : null;
var instant = (value) => {
  const ms = typeof value === "string" ? Date.parse(value) : NaN;
  return Number.isFinite(ms) ? ms : null;
};
function installState(status, latest) {
  switch (status?.state) {
    case "installed":
      return latest && status.installed_version && latest > status.installed_version ? "update" : "installed";
    case "unmanaged_local":
      return "local";
    case "not_installed":
      return "none";
    case "removed":
      return "removed";
    default:
      return "unavailable";
  }
}
function requirementsOf(spec, words4) {
  if (!spec || typeof spec !== "object") return [];
  const minimum = spec.hermes?.minimum_version;
  return [
    typeof minimum === "string" && minimum ? words4.hermes(minimum) : words4.anyHermes,
    ...spec.runtime?.sandbox === true ? [words4.sandbox] : []
  ];
}
function teamSkill(row) {
  const name = titleCase(String(row.slug ?? "")) || "Name unavailable";
  const category = teamCategory(row.category);
  const version = count(row.latest_version);
  const recommended = count(row.recommendation?.version) || null;
  const install = installState(row.installation_status, version);
  const author = typeof row.author === "string" && row.author ? row.author : null;
  return {
    author,
    byline: row.mine === true ? copy.card.you : author,
    category,
    description: row.author_description ?? "",
    id: row.id,
    install,
    installedVersion: install === "installed" || install === "update" ? row.installation_status.installed_version ?? null : null,
    installs: count(row.install_count),
    manage: Array.isArray(row.manage) ? row.manage : [],
    mine: row.mine === true,
    name,
    publishedAt: instant(row.latest_published_at),
    recommended: recommended !== null,
    installVersion: recommended ?? version,
    row,
    search: [name, row.slug, row.author_description, row.category, row.author].join("\n").toLowerCase(),
    status: STATUS[row.state] ?? "active",
    statusAt: instant(row.status_changed_at),
    statusBy: row.retired_by === "admin" || row.retired_by === "author" ? row.retired_by : null,
    statusReason: typeof row.status_reason === "string" && row.status_reason ? row.status_reason : null,
    used: count(row.members_30d),
    version
  };
}
var isInstalled = (skill) => skill.install === "installed" || skill.install === "update";
var live = (skill) => skill.status === "active";
var byInstalls = (a, b) => (b.installs ?? -1) - (a.installs ?? -1) || a.name.localeCompare(b.name);
var byUsed = (a, b) => (b.used ?? -1) - (a.used ?? -1) || byInstalls(a, b);
var BY = { installed: byInstalls, used: byUsed };
var byMost = (measure) => (a, b) => Number(live(b)) - Number(live(a)) || Number(b.recommended) - Number(a.recommended) || BY[measure](a, b);
var byNewest = (a, b) => Number(live(b)) - Number(live(a)) || (b.publishedAt ?? 0) - (a.publishedAt ?? 0) || byUsed(a, b);
var teamMeasure = (skills) => skills.some((skill) => skill.used !== null) ? "used" : "installed";
var teamSorts = (skills) => teamMeasure(skills) === "used" ? ["used", "installed", "newest"] : ["installed", "newest"];
var teamSort = (chosen, skills) => chosen && teamSorts(skills).includes(chosen) ? chosen : teamMeasure(skills);
var sortMeasure = (sort, skills) => sort === "newest" ? teamMeasure(skills) : sort;
var FILTERS = {
  all: () => true,
  installed: isInstalled,
  local: (skill) => live(skill) && skill.install === "local",
  notInstalled: (skill) => !isInstalled(skill),
  retired: (skill) => !live(skill),
  update: (skill) => live(skill) && skill.install === "update"
};
var initialFilters = { categories: [], query: "", sort: null, status: "all" };
var filtersActive = (filters) => filters.status !== "all" || filters.categories.length > 0 || filters.query.trim().length > 0;
function filterTeamSkills(skills, filters = initialFilters, sort = teamSort(filters.sort, skills)) {
  const query = filters.query.trim().toLowerCase();
  const chosen = new Set(filters.categories);
  return skills.filter((skill) => FILTERS[filters.status](skill) && (chosen.size === 0 || skill.category !== null && chosen.has(skill.category.id)) && (!query || skill.search.includes(query))).sort(sort === "newest" ? byNewest : byMost(sort));
}
var statusCounts = (skills) => Object.fromEntries(Object.entries(FILTERS).map(([status, test]) => [status, skills.filter(test).length]));
function categoryGroups(skills) {
  const options = /* @__PURE__ */ new Map();
  for (const { category } of skills) {
    if (category) {
      const option = options.get(category.id) ?? { ...category, count: 0 };
      option.count += 1;
      options.set(category.id, option);
    }
  }
  return GROUPS.map((group) => ({ group, options: [...options.values()].filter((option) => option.group === group) })).filter(({ options: rows }) => rows.length);
}
var POPULAR_THRESHOLD = 15;
var POPULAR_LIMIT = 10;
var POPULAR_MINIMUM = 3;
function popularSkills(skills) {
  const popular = skills.filter((skill) => live(skill) && (skill.installs ?? 0) >= POPULAR_THRESHOLD).sort(byInstalls).slice(0, POPULAR_LIMIT);
  return popular.length >= POPULAR_MINIMUM ? { skills: popular, threshold: POPULAR_THRESHOLD } : null;
}

// desktop/src/team/pieces.jsx
import { Badge, Button, icons, PixelIcon } from "@hermes/plugin-sdk";
import { createContext, useContext } from "react";

// desktop/src/team/ui.jsx
import { Codicon, DropdownMenuItem } from "@hermes/plugin-sdk";
import { jsx, jsxs } from "react/jsx-runtime";
var initials = (name) => name.split(/[\s/_-]+/).filter(Boolean).slice(0, 2).map((word) => word.charAt(0).toUpperCase()).join("");
function Avatar({ className = "", name }) {
  return /* @__PURE__ */ jsx("span", { "aria-hidden": true, className: `team-avatar ${className}`, children: initials(name) });
}
function Alert({ children, icon = "warning", title, tone = "warn" }) {
  return /* @__PURE__ */ jsxs("div", { className: "team-alert", "data-tone": tone, role: tone === "danger" ? "alert" : "status", children: [
    /* @__PURE__ */ jsx(Codicon, { name: icon }),
    /* @__PURE__ */ jsxs("div", { children: [
      title && /* @__PURE__ */ jsx("p", { className: "team-alert-title", children: title }),
      children && /* @__PURE__ */ jsx("div", { className: "team-alert-body", children })
    ] })
  ] });
}
function CheckMark({ checked }) {
  return /* @__PURE__ */ jsx("span", { "aria-hidden": true, className: "team-check", "data-checked": checked || void 0, children: checked && /* @__PURE__ */ jsx(Codicon, { name: "check" }) });
}
function ChoiceItem({ children, chosen, onSelect }) {
  return /* @__PURE__ */ jsxs(DropdownMenuItem, { "aria-checked": chosen, onSelect, role: "menuitemradio", children: [
    /* @__PURE__ */ jsx("span", { "aria-hidden": true, className: "team-choice-mark", children: chosen && /* @__PURE__ */ jsx(Codicon, { name: "check" }) }),
    children
  ] });
}

// desktop/src/team/pieces.jsx
import { jsx as jsx2, jsxs as jsxs2 } from "react/jsx-runtime";
var TeamContext = createContext(null);
var useTeam = () => useContext(TeamContext);
function teamUsage(skill, measure = "used") {
  if (measure === "used" && skill.used !== null) return copy.usage.members(skill.used);
  return skill.installs === null ? null : copy.usage.installs(skill.installs);
}
function TeamAuthor({ lead, skill }) {
  if (!skill.byline) return null;
  return /* @__PURE__ */ jsxs2("span", { className: "team-sheet-author", children: [
    lead,
    /* @__PURE__ */ jsx2(Avatar, { className: "team-sheet-avatar", name: skill.author ?? skill.byline }),
    skill.byline
  ] });
}
function recommendedLabel(skill) {
  return skill.recommended ? `${copy.card.recommended} v${skill.installVersion}` : void 0;
}
function RecommendedBadge({ skill }) {
  return skill.recommended ? /* @__PURE__ */ jsx2(Badge, { className: "shrink-0", size: "xs", variant: "success", children: recommendedLabel(skill) }) : null;
}
function TeamCardCategory({ category, children }) {
  return /* @__PURE__ */ jsxs2("header", { className: "team-card-category", children: [
    /* @__PURE__ */ jsx2("span", { "aria-hidden": true, className: "team-icon-badge", children: /* @__PURE__ */ jsx2(PixelIcon, { name: category?.icon ?? CATEGORY_ICON }) }),
    category && /* @__PURE__ */ jsx2("span", { className: "team-card-category-label", children: category.label }),
    /* @__PURE__ */ jsx2("span", { className: "team-card-marks", children })
  ] });
}
function StatusPill({ skill, card = false }) {
  const { status, installed, installedVersion } = copy.card;
  const pill = (label2, variant = "muted") => /* @__PURE__ */ jsxs2(Badge, { variant, children: [
    /* @__PURE__ */ jsx2("span", { "aria-hidden": true, className: "team-status-dot" }),
    label2
  ] });
  if (skill.status === "taken_down") return pill(status.takenDown, "destructive");
  if (skill.status === "unpublished") return pill(status.unpublished);
  if (skill.install === "local") return pill(status.localCopy);
  if (card && skill.install === "unavailable") return pill(status.unavailable);
  if (isInstalled(skill)) return pill(skill.installedVersion ? installedVersion(skill.installedVersion) : installed, "success");
  return pill(status.published, "success");
}
function actionLabel(skill) {
  if (skill.install === "update") return copy.card.update(skill.version);
  return skill.install === "removed" ? copy.card.reinstall : copy.card.install;
}
function TeamSkillAction({ skill, team }) {
  if (skill.status !== "active" || skill.install === "local" || skill.install === "unavailable") {
    return /* @__PURE__ */ jsx2(StatusPill, { card: true, skill });
  }
  const press = (run) => (event) => {
    event.stopPropagation();
    run(skill);
  };
  if (skill.install === "installed") {
    return /* @__PURE__ */ jsxs2(Button, { onClick: press(team.open), size: "xs", variant: "outline", children: [
      /* @__PURE__ */ jsx2(icons.Check, {}),
      copy.card.installed
    ] });
  }
  return /* @__PURE__ */ jsx2(
    Button,
    {
      disabled: team.busy !== null,
      loading: team.busy === skill.id,
      onClick: press(team.act),
      size: "xs",
      variant: skill.install === "update" ? void 0 : "secondary",
      children: actionLabel(skill)
    }
  );
}

// desktop/src/team/directory.jsx
import { jsx as jsx3, jsxs as jsxs3 } from "react/jsx-runtime";
var d = copy.directory;
var ATTENTION = [
  { id: "update", tone: "info" },
  { id: "local", tone: "warn" },
  { id: "retired", tone: "danger" }
];
var isChip = (status) => ATTENTION.some((item) => item.id === status);
var OVERLAY = '[role="menu"], [role="dialog"], [role="alertdialog"], [role="listbox"], [aria-modal="true"]';
var editable = (target) => target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
function useSearchHotkey() {
  const input = useRef(null);
  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key !== "/" || event.defaultPrevented || event.repeat || event.metaKey || event.ctrlKey || event.altKey || editable(event.target)) return;
      if (document.querySelector(OVERLAY) === null && input.current) {
        event.preventDefault();
        input.current.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
  return input;
}
function TeamCard({ measure, rank, skill }) {
  const team = useTeam();
  const usage = teamUsage(skill, measure);
  return /* @__PURE__ */ jsxs3("article", { className: "team-card", "data-skill-id": skill.id, "data-status": skill.status, children: [
    /* @__PURE__ */ jsxs3(TeamCardCategory, { category: skill.category, children: [
      /* @__PURE__ */ jsx3(RecommendedBadge, { skill }),
      rank !== void 0 && /* @__PURE__ */ jsx3("span", { className: "team-card-rank", children: copy.card.rank(rank) })
    ] }),
    /* @__PURE__ */ jsx3(RowButton, { "aria-haspopup": "dialog", "aria-label": copy.card.open(skill.name), className: "team-card-open", onClick: () => team.open(skill), children: /* @__PURE__ */ jsx3("h3", { children: skill.name }) }),
    /* @__PURE__ */ jsx3("p", { className: "team-card-description", children: skill.description }),
    /* @__PURE__ */ jsxs3("footer", { className: "team-card-footer", children: [
      /* @__PURE__ */ jsx3("span", { className: "team-byline", children: [skill.byline, usage].filter(Boolean).join(" \xB7 ") }),
      /* @__PURE__ */ jsx3("span", { className: "team-card-action", children: /* @__PURE__ */ jsx3(TeamSkillAction, { skill, team }) })
    ] })
  ] });
}
function TeamGridSkeleton() {
  return /* @__PURE__ */ jsx3("div", { "aria-busy": true, className: "team-grid", children: Array.from({ length: 6 }, (_, index) => /* @__PURE__ */ jsx3(Skeleton, { className: "team-card-skeleton" }, index)) });
}
function TeamGrid({ filtered, measure, skills }) {
  if (skills.length === 0) {
    return filtered ? /* @__PURE__ */ jsx3(EmptyState, { title: d.noMatches }) : /* @__PURE__ */ jsx3(EmptyState, { description: d.emptyHint, title: d.empty });
  }
  return /* @__PURE__ */ jsx3("div", { className: "team-grid", children: skills.map((skill) => /* @__PURE__ */ jsx3(TeamCard, { measure, skill }, skill.id)) });
}
function TeamPopular({ note, skills, title }) {
  const track = useRef(null);
  const [edges, setEdges] = useState({ end: false, start: false });
  const measure = useCallback(() => {
    const node = track.current;
    if (!node) return;
    const offset = Math.abs(node.scrollLeft);
    const next = { end: offset + node.clientWidth < node.scrollWidth - 1, start: offset > 1 };
    setEdges((current) => current.end === next.end && current.start === next.start ? current : next);
  }, []);
  useLayoutEffect(() => {
    const node = track.current;
    measure();
    if (!node || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [measure, skills.length]);
  const page = (direction) => {
    const node = track.current;
    if (!node) return;
    const rtl = getComputedStyle(node).direction === "rtl";
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    node.scrollBy({ behavior: still ? "auto" : "smooth", left: direction * (rtl ? -1 : 1) * node.clientWidth * 0.75 });
  };
  return /* @__PURE__ */ jsxs3("section", { className: "team-shelf", "data-team-shelf": "popular", children: [
    /* @__PURE__ */ jsxs3("header", { className: "team-shelf-head", children: [
      /* @__PURE__ */ jsx3("h2", { children: title }),
      /* @__PURE__ */ jsx3("span", { className: "team-shelf-note", children: note }),
      /* @__PURE__ */ jsxs3("span", { className: "team-shelf-end", children: [
        /* @__PURE__ */ jsx3(Button2, { "aria-label": d.previous, disabled: !edges.start, onClick: () => page(-1), size: "icon-xs", variant: "ghost", children: /* @__PURE__ */ jsx3(icons2.ChevronLeft, {}) }),
        /* @__PURE__ */ jsx3(Button2, { "aria-label": d.next, disabled: !edges.end, onClick: () => page(1), size: "icon-xs", variant: "ghost", children: /* @__PURE__ */ jsx3(icons2.ChevronRight, {}) })
      ] })
    ] }),
    /* @__PURE__ */ jsx3(
      "div",
      {
        className: "team-popular-track",
        "data-fade-end": edges.end || void 0,
        "data-fade-start": edges.start || void 0,
        onScroll: measure,
        ref: track,
        children: skills.map((skill, index) => /* @__PURE__ */ jsx3(TeamCard, { measure: "installed", rank: index + 1, skill }, skill.id))
      },
      skills.map((skill) => skill.id).join("\n")
    )
  ] });
}
function TeamSortMenu({ offered, onChange, value }) {
  return /* @__PURE__ */ jsxs3(DropdownMenu, { children: [
    /* @__PURE__ */ jsx3(DropdownMenuTrigger, { asChild: true, children: /* @__PURE__ */ jsxs3(Button2, { size: "sm", variant: "ghost", children: [
      d.sort(d.sorts[value]),
      /* @__PURE__ */ jsx3(icons2.ChevronDown, {})
    ] }) }),
    /* @__PURE__ */ jsx3(DropdownMenuContent, { align: "end", children: offered.map((sort) => /* @__PURE__ */ jsx3(ChoiceItem, { chosen: sort === value, onSelect: () => onChange(sort), children: d.sorts[sort] }, sort)) })
  ] });
}
function TeamInstallFilter({ counts, onChange, value }) {
  return /* @__PURE__ */ jsx3("div", { "aria-label": d.installFilterLabel, role: "group", children: /* @__PURE__ */ jsx3(
    SegmentedControl,
    {
      onChange,
      options: [
        { id: "all", label: d.filters.all },
        { id: "installed", label: `${d.filters.installed} ${counts.installed}` },
        { id: "notInstalled", label: `${d.filters.notInstalled} ${counts.notInstalled}` }
      ],
      sizing: "content",
      value
    }
  ) });
}
function TeamStatusMenu({ counts, onChange, value }) {
  const item = (status, label2, tone) => /* @__PURE__ */ jsxs3(ChoiceItem, { chosen: status === value, onSelect: () => onChange(status), children: [
    tone && /* @__PURE__ */ jsx3("span", { "aria-hidden": true, className: "team-status-dot", "data-tone": tone }),
    label2,
    /* @__PURE__ */ jsxs3("span", { className: "team-filter-count", children: [
      "(",
      counts[status],
      ")"
    ] })
  ] }, status);
  return /* @__PURE__ */ jsxs3(DropdownMenu, { children: [
    /* @__PURE__ */ jsx3(DropdownMenuTrigger, { asChild: true, children: /* @__PURE__ */ jsxs3(Button2, { className: "team-filter-trigger", "data-active": value !== "all" || void 0, variant: "outline", children: [
      value === "all" ? d.allStatuses : d.filters[value],
      /* @__PURE__ */ jsx3(icons2.ChevronDown, {})
    ] }) }),
    /* @__PURE__ */ jsxs3(DropdownMenuContent, { align: "end", children: [
      item("all", d.allStatuses),
      item("installed", d.filters.installed),
      item("notInstalled", d.filters.notInstalled),
      /* @__PURE__ */ jsx3(DropdownMenuSeparator, {}),
      ATTENTION.map(({ id, tone }) => item(id, d.filters[id], tone))
    ] })
  ] });
}
function TeamCategoryFilter({ chosen, groups, onChange, resultCount, selected }) {
  const words4 = copy.categories;
  const [open, setOpen] = useState(false);
  const [find, setFind] = useState("");
  const needle = find.trim().toLowerCase();
  const shown = groups.map((group) => ({ ...group, options: group.options.filter((option) => option.label.toLowerCase().includes(needle)) })).filter((group) => group.options.length);
  const title = selected[0]?.label ?? d.allCategories;
  const toggle = (id) => onChange(chosen.includes(id) ? chosen.filter((item) => item !== id) : [...chosen, id]);
  return /* @__PURE__ */ jsxs3(Popover, { onOpenChange: (next) => {
    setOpen(next);
    setFind("");
  }, open, children: [
    /* @__PURE__ */ jsx3(PopoverTrigger, { asChild: true, children: /* @__PURE__ */ jsxs3(Button2, { className: "team-filter-trigger", "data-active": chosen.length > 0 || void 0, variant: "outline", children: [
      selected.length > 1 ? words4.more(title, selected.length - 1) : title,
      /* @__PURE__ */ jsx3(icons2.ChevronDown, {})
    ] }) }),
    /* @__PURE__ */ jsxs3(PopoverContent, { align: "end", className: "team-category-popover", "data-page-surface": "", variant: "menu", children: [
      /* @__PURE__ */ jsxs3("header", { className: "team-category-head", children: [
        /* @__PURE__ */ jsx3("span", { className: "team-category-title", children: words4.title }),
        chosen.length > 0 && /* @__PURE__ */ jsx3(Button2, { onClick: () => onChange([]), size: "inline", variant: "link", children: words4.clear })
      ] }),
      /* @__PURE__ */ jsx3(SearchField, { "aria-label": words4.find, onChange: setFind, placeholder: words4.find, value: find, variant: "box" }),
      /* @__PURE__ */ jsxs3("div", { className: "team-category-list", children: [
        shown.length === 0 && /* @__PURE__ */ jsx3("p", { className: "team-category-empty", children: words4.noMatches }),
        shown.map(({ group, options }) => /* @__PURE__ */ jsxs3("div", { "aria-label": words4.groups[group], role: "group", children: [
          /* @__PURE__ */ jsx3("div", { "aria-hidden": true, className: "team-category-group", children: words4.groups[group] }),
          options.map(({ id, label: label2, count: count2 }) => {
            const checked = chosen.includes(id);
            return /* @__PURE__ */ jsxs3(RowButton, { "aria-checked": checked, className: "team-category-row", onClick: () => toggle(id), role: "checkbox", children: [
              /* @__PURE__ */ jsx3(CheckMark, { checked }),
              /* @__PURE__ */ jsx3("span", { children: label2 }),
              /* @__PURE__ */ jsxs3("span", { className: "team-filter-count", children: [
                "(",
                count2,
                ")"
              ] })
            ] }, id);
          })
        ] }, group))
      ] }),
      /* @__PURE__ */ jsxs3("footer", { className: "team-category-foot", children: [
        /* @__PURE__ */ jsx3("span", { className: "team-category-hint", children: chosen.length ? words4.selected(chosen.length) : words4.selectSome }),
        /* @__PURE__ */ jsx3(Button2, { onClick: () => setOpen(false), size: "sm", children: words4.show(resultCount) })
      ] })
    ] })
  ] });
}
function TeamAppliedFilters({ categories, onClear, onRemoveCategory, onRemoveStatus, status }) {
  if (!status && categories.length === 0) return null;
  const chip = (key, label2, onRemove) => /* @__PURE__ */ jsxs3(Button2, { "aria-label": d.removeFilter(label2), onClick: onRemove, size: "xs", variant: "chip", children: [
    label2,
    /* @__PURE__ */ jsx3(Codicon2, { name: "close" })
  ] }, key);
  return /* @__PURE__ */ jsxs3("div", { className: "team-applied-filters", children: [
    status && chip("status", d.statusChip(status), onRemoveStatus),
    categories.map(({ id, label: label2 }) => chip(id, label2, () => onRemoveCategory(id))),
    /* @__PURE__ */ jsx3(Button2, { onClick: onClear, size: "inline", variant: "link", children: d.clearAll })
  ] });
}
function TeamAttention({ onShow, updates }) {
  if (updates === 0) return null;
  return /* @__PURE__ */ jsxs3("div", { className: "team-attention", children: [
    /* @__PURE__ */ jsx3("span", { className: "team-attention-label", children: d.attention }),
    /* @__PURE__ */ jsxs3(Button2, { onClick: onShow, size: "xs", variant: "ghost", children: [
      /* @__PURE__ */ jsx3("span", { "aria-hidden": true, className: "team-status-dot", "data-tone": "info" }),
      d.updates(updates)
    ] })
  ] });
}
function TeamDirectory({ failure, onRetry, skills }) {
  const team = useTeam();
  const [filters, setFilters] = useState(initialFilters);
  const set = (patch) => setFilters((current) => ({ ...current, ...patch }));
  const search = useSearchHotkey();
  const all = skills ?? [];
  const sort = teamSort(filters.sort, all);
  const counts = useMemo(() => statusCounts(all), [all]);
  const groups = useMemo(() => categoryGroups(all), [all]);
  const listed = useMemo(() => filterTeamSkills(all, filters, sort), [all, filters, sort]);
  const active = filtersActive(filters);
  const popular = active ? null : popularSkills(all);
  const chip = isChip(filters.status) ? d.filters[filters.status] : null;
  const chosen = groups.flatMap((group) => group.options).filter((option) => filters.categories.includes(option.id));
  const StatusFilter = team.admin ? TeamStatusMenu : TeamInstallFilter;
  return /* @__PURE__ */ jsxs3("div", { className: "team-directory", children: [
    /* @__PURE__ */ jsxs3("div", { className: "team-toolbar", children: [
      /* @__PURE__ */ jsx3(
        SearchField,
        {
          "aria-label": d.search,
          containerClassName: "team-search",
          escapeClears: true,
          inputRef: search,
          onChange: (query) => set({ query }),
          placeholder: d.search,
          trailingAction: filters.query ? void 0 : /* @__PURE__ */ jsx3(Kbd, { children: "/" }),
          value: filters.query,
          variant: "box"
        }
      ),
      /* @__PURE__ */ jsx3(StatusFilter, { counts, onChange: (status) => set({ status }), value: filters.status }),
      groups.length > 0 && /* @__PURE__ */ jsx3(TeamCategoryFilter, { chosen: filters.categories, groups, onChange: (categories) => set({ categories }), resultCount: listed.length, selected: chosen })
    ] }),
    /* @__PURE__ */ jsx3(
      TeamAppliedFilters,
      {
        categories: chosen,
        onClear: () => set({ categories: [], status: "all" }),
        onRemoveCategory: (id) => set({ categories: filters.categories.filter((item) => item !== id) }),
        onRemoveStatus: () => set({ status: "all" }),
        status: chip
      }
    ),
    failure && /* @__PURE__ */ jsxs3(Alert, { title: d.loadFailed, children: [
      /* @__PURE__ */ jsx3("p", { children: failure }),
      /* @__PURE__ */ jsx3(Button2, { onClick: onRetry, size: "xs", variant: "text", children: d.retry })
    ] }),
    !team.admin && !active && /* @__PURE__ */ jsx3(TeamAttention, { onShow: () => set({ status: "update" }), updates: counts.update }),
    popular && /* @__PURE__ */ jsx3(
      TeamPopular,
      {
        note: d.popularNote(popular.skills.length, copy.usage.installsAtLeast(popular.threshold)),
        skills: popular.skills,
        title: d.popular(team.organization)
      }
    ),
    /* @__PURE__ */ jsxs3("section", { className: "team-shelf", "data-team-shelf": "all", children: [
      /* @__PURE__ */ jsxs3("header", { className: "team-shelf-head", children: [
        /* @__PURE__ */ jsx3("h2", { children: chip ?? (active ? d.matchingSkills : d.allSkills) }),
        skills && /* @__PURE__ */ jsx3("span", { className: "team-shelf-note", children: d.skillCount(listed.length) }),
        /* @__PURE__ */ jsx3("span", { className: "team-shelf-end", children: /* @__PURE__ */ jsx3(TeamSortMenu, { offered: teamSorts(all), onChange: (next) => set({ sort: next }), value: sort }) })
      ] }),
      skills ? /* @__PURE__ */ jsx3(TeamGrid, { filtered: active, measure: sortMeasure(sort, all), skills: listed }) : /* @__PURE__ */ jsx3(TeamGridSkeleton, {})
    ] })
  ] });
}

// desktop/src/team/sheet.jsx
import {
  Badge as Badge3,
  Button as Button5,
  Codicon as Codicon4,
  CopyButton,
  Dialog,
  DialogContent,
  DialogDescription as DialogDescription2,
  DialogTitle as DialogTitle2,
  DisclosureCaret,
  DropdownMenu as DropdownMenu2,
  DropdownMenuContent as DropdownMenuContent2,
  DropdownMenuItem as DropdownMenuItem2,
  DropdownMenuTrigger as DropdownMenuTrigger2,
  icons as icons5,
  RowButton as RowButton3,
  Skeleton as Skeleton2,
  useQuery as useQuery2
} from "@hermes/plugin-sdk";
import { useEffect as useEffect3, useLayoutEffect as useLayoutEffect2, useRef as useRef3, useState as useState4 } from "react";

// desktop/src/team/agents.jsx
import {
  AgentOrb,
  Button as Button3,
  Codicon as Codicon3,
  host,
  icons as icons3,
  Popover as Popover2,
  PopoverContent as PopoverContent2,
  PopoverTrigger as PopoverTrigger2,
  RowButton as RowButton2,
  useQuery
} from "@hermes/plugin-sdk";
import { useState as useState2 } from "react";
import { Fragment, jsx as jsx4, jsxs as jsxs4 } from "react/jsx-runtime";
var words = copy.agents;
var ORBS_SHOWN = 3;
var STATES = { installed: "installed", not_installed: "available", removed: "available", unmanaged_local: "local" };
var canChoose = (state) => state === "installed" || state === "available";
function useTeamAgents() {
  const team = useTeam();
  const { data, isLoading, error } = useQuery({
    enabled: Boolean(team.scope && host.profiles?.list),
    queryFn: () => host.profiles.list(team.scope),
    queryKey: ["collective-wisdom", "team-agents", team.key],
    retry: false,
    gcTime: 0,
    staleTime: 6e4
  });
  const agents = (error ? [] : data?.profiles ?? []).map((profile) => ({
    current: profile.name === team.scope.profile,
    scope: { connectionId: team.scope.connectionId, profile: profile.name },
    detail: profile.model ?? null,
    id: profile.name,
    name: profile.display_name || profile.name
  }));
  return { agents, isLoading };
}
function useAgentStates(agents, skill, enabled) {
  const team = useTeam();
  const others = agents.filter((agent) => !agent.current);
  const { data } = useQuery({
    enabled: enabled && others.length > 0,
    queryFn: () => Promise.allSettled(others.map((agent) => team.agentState(agent, skill))),
    queryKey: ["collective-wisdom", "agent-states", team.key, skill.id, skill.version, others.map((agent) => agent.id)],
    retry: false,
    gcTime: 0,
    staleTime: 3e4
  });
  const statuses = /* @__PURE__ */ new Map();
  const own = agents.find((agent) => agent.current);
  if (own) statuses.set(own.id, skill.row.installation_status);
  others.forEach((agent, index) => {
    const result = data?.[index];
    if (result) statuses.set(agent.id, result.value);
  });
  return statuses;
}
function useAgentAccess(agents, skill, enabled) {
  const team = useTeam();
  const statuses = useAgentStates(agents, skill, enabled);
  const states = new Map(agents.map(({ id }) => [id, statuses.has(id) ? STATES[statuses.get(id)?.state] ?? "unavailable" : "checking"]));
  const target = agents.find((agent) => agent.id === team.initialAgent?.profile && agent.scope.connectionId === team.initialAgent.connectionId);
  const [choices, setChoices] = useState2(() => /* @__PURE__ */ new Map());
  const [invalid, setInvalid] = useState2(false);
  const installed = agents.filter((agent) => states.get(agent.id) === "installed");
  const selectable = agents.filter((agent) => canChoose(states.get(agent.id)));
  const chosen = selectable.filter((agent) => choices.get(agent.id) ?? (agent === target && team.initialAgent.action === "install" || states.get(agent.id) === "installed"));
  const add = chosen.filter((agent) => states.get(agent.id) === "available");
  const remove = installed.filter((agent) => !chosen.includes(agent));
  const change = (next) => {
    setChoices(next);
    setInvalid(false);
  };
  const run = (toAdd, toRemove) => {
    setChoices(/* @__PURE__ */ new Map());
    team.applyAgents(skill, toAdd, toRemove);
  };
  return {
    agents,
    busy: team.busy !== null,
    checking: agents.some((agent) => states.get(agent.id) === "checking"),
    chosen,
    dirty: add.length > 0 || remove.length > 0,
    installed,
    invalid,
    target,
    targetStatus: statuses.get(target?.id),
    removeAll: () => run([], installed),
    save: () => {
      if (chosen.length === 0) {
        setInvalid(true);
        return;
      }
      run(add, remove);
    },
    selectable,
    states,
    toggle: (agent) => change(new Map(choices).set(agent.id, !chosen.includes(agent))),
    toggleAll: () => change(new Map(selectable.map((agent) => [agent.id, chosen.length !== selectable.length])))
  };
}
function AgentRow({ access, agent }) {
  const { busy, chosen, selectable } = access;
  const state = agent && access.states.get(agent.id);
  const checked = agent ? chosen.includes(agent) : selectable.length > 0 && chosen.length === selectable.length;
  const disabled = agent ? !canChoose(state) : selectable.length === 0 || access.checking;
  const detail = !agent ? words.applyAllHint : canChoose(state) ? agent.detail : words[state];
  return /* @__PURE__ */ jsxs4(
    RowButton2,
    {
      "aria-checked": checked,
      className: "team-agent-row",
      disabled: busy || disabled,
      onClick: agent ? () => access.toggle(agent) : access.toggleAll,
      role: "checkbox",
      children: [
        agent ? /* @__PURE__ */ jsx4(AgentOrb, { className: "team-agent-orb", profile: agent.id }) : /* @__PURE__ */ jsx4("span", { "aria-hidden": true, className: "team-agent-all", children: /* @__PURE__ */ jsx4(Codicon3, { name: "star-full" }) }),
        /* @__PURE__ */ jsxs4("span", { className: "team-agent-copy", children: [
          /* @__PURE__ */ jsx4("span", { className: "team-agent-name", children: agent ? agent.name : words.applyAll }),
          detail && /* @__PURE__ */ jsx4("span", { className: "team-agent-detail", children: detail })
        ] }),
        /* @__PURE__ */ jsx4(CheckMark, { checked })
      ]
    }
  );
}
function PickerLabel({ access: { chosen, selectable } }) {
  if (chosen.length === 0) return words.choose;
  return /* @__PURE__ */ jsxs4(Fragment, { children: [
    /* @__PURE__ */ jsx4("span", { "aria-hidden": true, className: "team-agent-orbs", children: chosen.slice(0, ORBS_SHOWN).map((agent) => /* @__PURE__ */ jsx4(AgentOrb, { className: "team-agent-orb", profile: agent.id }, agent.id)) }),
    chosen.length === selectable.length && selectable.length > 1 ? words.all : words.count(chosen.length)
  ] });
}
function TeamSheetAgents({ access, skill }) {
  const { agentFailure } = useTeam();
  const { chosen } = access;
  return /* @__PURE__ */ jsxs4("section", { className: "team-sheet-block", children: [
    /* @__PURE__ */ jsx4("h3", { children: words.title }),
    /* @__PURE__ */ jsxs4("div", { className: "team-sheet-card team-sheet-agents", "data-invalid": access.invalid || void 0, children: [
      /* @__PURE__ */ jsxs4("div", { className: "team-sheet-agents-copy", children: [
        /* @__PURE__ */ jsx4("span", { className: "team-sheet-agents-title", children: words.canUse(skill.name) }),
        /* @__PURE__ */ jsx4("span", { className: "team-sheet-agents-note", children: chosen.length ? words.scopedTo(chosen.map((agent) => agent.name).join(", ")) : words.none })
      ] }),
      /* @__PURE__ */ jsxs4(Popover2, { children: [
        /* @__PURE__ */ jsx4(PopoverTrigger2, { asChild: true, children: /* @__PURE__ */ jsxs4(
          Button3,
          {
            "aria-invalid": access.invalid || void 0,
            className: "team-agent-trigger",
            disabled: access.busy,
            variant: access.invalid ? "destructiveOutline" : "outline",
            children: [
              /* @__PURE__ */ jsx4(PickerLabel, { access }),
              /* @__PURE__ */ jsx4(icons3.ChevronDown, {})
            ]
          }
        ) }),
        /* @__PURE__ */ jsxs4(PopoverContent2, { align: "end", className: "team-agent-popover", variant: "menu", children: [
          /* @__PURE__ */ jsx4(AgentRow, { access }),
          /* @__PURE__ */ jsx4("div", { className: "team-agent-list", role: "group", children: access.agents.map((agent) => /* @__PURE__ */ jsx4(AgentRow, { access, agent }, agent.id)) })
        ] })
      ] })
    ] }),
    access.invalid && /* @__PURE__ */ jsx4("p", { className: "team-sheet-error", role: "alert", children: access.installed.length ? words.selectToSave : words.selectToInstall }),
    agentFailure && /* @__PURE__ */ jsx4(Alert, { title: words.failed(agentFailure.agent.name), tone: "danger", children: /* @__PURE__ */ jsx4("p", { className: "team-sheet-failures", children: agentFailure.reason }) })
  ] });
}

// desktop/src/team/manage.jsx
import { Badge as Badge2, Button as Button4, DialogDescription, DialogTitle, host as host2, icons as icons4, Textarea } from "@hermes/plugin-sdk";
import { useEffect as useEffect2, useId, useRef as useRef2, useState as useState3 } from "react";
import { Fragment as Fragment2, jsx as jsx5, jsxs as jsxs5 } from "react/jsx-runtime";
var words2 = copy.manage;
var REASON_BYTES = 1024;
var reasonBytes = (text2) => new TextEncoder().encode(text2).length;
var REMOVES = ["unpublish", "takedown"];
var statusOf = (error) => error?.status ?? error?.statusCode ?? Number(/\b(403|404|409)\b/.exec(String(error?.message))?.[1]);
function TeamManageStep({ action, onBack, onDone, skill }) {
  const team = useTeam();
  const step = words2.steps[action];
  const field = useId();
  const reasonField = useRef2(null);
  const back = useRef2(null);
  const [reason, setReason] = useState3("");
  const [problem, setProblem] = useState3(null);
  const [failure, setFailure] = useState3(null);
  const [busy, setBusy] = useState3(false);
  const takesReason = action !== "publish";
  const removes = REMOVES.includes(action);
  const role = (action === "unpublish" || action === "publish") && skill.mine ? "author" : "admin";
  const tooLong = reasonBytes(reason.trim()) > REASON_BYTES;
  useEffect2(() => {
    (reasonField.current ?? back.current)?.focus({ preventScroll: true });
  }, []);
  const submit = async () => {
    const given = reason.trim();
    if (takesReason && (!given || tooLong)) {
      setProblem(given ? words2.reasonTooLong : step.reasonRequired);
      reasonField.current?.focus();
      return;
    }
    setBusy(true);
    setFailure(null);
    try {
      await team.rest(`/team/${encodeURIComponent(skill.id)}/manage`, {
        body: { action, reason: takesReason ? given : null, takedown_generation: skill.row.takedown_generation, view_id: team.viewId },
        method: "POST"
      });
      await team.refresh();
      host2.notify({ kind: "success", message: step.done });
      onDone(null);
    } catch (error) {
      const status = statusOf(error);
      if (status === 409 || status === 404) {
        await team.refresh();
        onDone(status === 409 ? words2.changed : words2.gone);
      } else {
        setFailure(status === 403 ? words2.denied : words2.failed);
        setBusy(false);
      }
    }
  };
  return /* @__PURE__ */ jsxs5(Fragment2, { children: [
    /* @__PURE__ */ jsxs5("div", { className: "team-sheet-scroll", children: [
      /* @__PURE__ */ jsxs5(Button4, { className: "team-manage-back", disabled: busy, onClick: onBack, ref: back, size: "sm", variant: "outline", children: [
        /* @__PURE__ */ jsx5(icons4.ChevronLeft, {}),
        words2.back
      ] }),
      /* @__PURE__ */ jsx5("header", { className: "team-sheet-header", children: /* @__PURE__ */ jsxs5("div", { className: "team-sheet-heading", children: [
        /* @__PURE__ */ jsxs5("div", { className: "team-sheet-title-row", children: [
          /* @__PURE__ */ jsx5(DialogTitle, { children: step.title }),
          /* @__PURE__ */ jsx5(Badge2, { variant: removes ? "destructive" : "default", children: words2.roles[role] })
        ] }),
        /* @__PURE__ */ jsxs5(DialogDescription, { className: "team-sheet-byline", children: [
          /* @__PURE__ */ jsx5("span", { children: skill.name }),
          /* @__PURE__ */ jsx5(TeamAuthor, { lead: words2.by, skill })
        ] })
      ] }) }),
      /* @__PURE__ */ jsxs5("div", { className: "team-sheet-card team-manage-effects", children: [
        step.effects.length > 0 ? /* @__PURE__ */ jsxs5(Fragment2, { children: [
          /* @__PURE__ */ jsx5("p", { className: "team-manage-lead", children: words2.willBe }),
          /* @__PURE__ */ jsx5("ul", { children: step.effects.map((effect) => /* @__PURE__ */ jsx5("li", { children: effect }, effect)) })
        ] }) : /* @__PURE__ */ jsx5("p", { children: step.body }),
        step.note && /* @__PURE__ */ jsx5("p", { className: "team-manage-note", children: step.note })
      ] }),
      takesReason && /* @__PURE__ */ jsxs5("div", { className: "team-manage-reason", children: [
        /* @__PURE__ */ jsxs5("label", { className: "team-manage-label", htmlFor: field, children: [
          /* @__PURE__ */ jsxs5("span", { children: [
            step.reasonLabel,
            " ",
            /* @__PURE__ */ jsx5("span", { "aria-hidden": true, children: "*" })
          ] }),
          /* @__PURE__ */ jsx5("span", { className: "team-manage-recorded", children: words2.recorded })
        ] }),
        /* @__PURE__ */ jsx5(
          Textarea,
          {
            "aria-describedby": problem ? `${field}-error` : void 0,
            "aria-invalid": Boolean(problem) || void 0,
            "aria-required": true,
            disabled: busy,
            id: field,
            onChange: (event) => {
              const next = event.target.value;
              setReason(next);
              setProblem(reasonBytes(next.trim()) > REASON_BYTES ? words2.reasonTooLong : null);
            },
            placeholder: step.reasonPlaceholder,
            ref: reasonField,
            rows: 3,
            spellCheck: true,
            value: reason
          }
        ),
        problem && /* @__PURE__ */ jsx5("p", { className: "team-sheet-error", id: `${field}-error`, role: "alert", children: problem })
      ] }),
      failure && /* @__PURE__ */ jsx5(Alert, { tone: "danger", children: failure })
    ] }),
    /* @__PURE__ */ jsxs5("footer", { className: "team-sheet-footer", children: [
      /* @__PURE__ */ jsx5(Button4, { disabled: busy, onClick: onBack, variant: "ghost", children: words2.cancel }),
      /* @__PURE__ */ jsx5("span", { className: "team-sheet-footer-end", children: /* @__PURE__ */ jsx5(Button4, { disabled: busy || tooLong, loading: busy, onClick: () => void submit(), variant: removes ? "destructive" : "default", children: step.confirm }) })
    ] })
  ] });
}

// desktop/src/team/sheet.jsx
import { Fragment as Fragment3, jsx as jsx6, jsxs as jsxs6 } from "react/jsx-runtime";
var words3 = copy.sheet;
var MANAGE_ORDER = ["restore", "publish", "unpublish", "takedown"];
var VIEWER = "You";
var day = (ms) => ms === null || ms === void 0 ? null : new Date(ms).toLocaleDateString(void 0, { dateStyle: "medium" });
var byline = (name) => name === VIEWER ? words3.byYou : words3.by(name);
var isGone = (error) => error?.status === 404 || error?.statusCode === 404 || /\b404\b/.test(String(error?.message));
function SheetHeader({ skill }) {
  const facts = [
    skill.category?.label,
    skill.version && copy.card.version(skill.version),
    teamUsage(skill)
  ].filter(Boolean);
  return /* @__PURE__ */ jsxs6("header", { className: "team-sheet-header", children: [
    /* @__PURE__ */ jsx6(Avatar, { className: "team-sheet-tile", name: skill.name }),
    /* @__PURE__ */ jsxs6("div", { className: "team-sheet-heading", children: [
      /* @__PURE__ */ jsxs6("div", { className: "team-sheet-title-row", children: [
        /* @__PURE__ */ jsx6(DialogTitle2, { children: skill.name }),
        /* @__PURE__ */ jsx6(StatusPill, { skill }),
        /* @__PURE__ */ jsx6(RecommendedBadge, { skill })
      ] }),
      /* @__PURE__ */ jsxs6(DialogDescription2, { className: "team-sheet-byline", children: [
        /* @__PURE__ */ jsx6(TeamAuthor, { lead: words3.sharedBy, skill }),
        facts.map((fact) => /* @__PURE__ */ jsx6("span", { children: fact }, fact))
      ] })
    ] })
  ] });
}
function HiddenBanner({ skill }) {
  if (skill.status === "active") return null;
  const by = skill.status === "taken_down" ? words3.hiddenBy.takenDown : skill.statusBy === "admin" ? words3.hiddenBy.admin : skill.mine ? words3.hiddenBy.you : words3.hiddenBy.author;
  return /* @__PURE__ */ jsx6(Alert, { title: words3.hidden, tone: "danger", children: [by, skill.statusReason && words3.reason(skill.statusReason)].filter(Boolean).join(" ") });
}
function SheetRow({ children, note, title }) {
  const [open, setOpen] = useState4(false);
  return /* @__PURE__ */ jsxs6("section", { className: "team-sheet-row", "data-open": open || void 0, children: [
    /* @__PURE__ */ jsxs6(RowButton3, { "aria-expanded": open, className: "team-sheet-row-head", onClick: () => setOpen((value) => !value), children: [
      /* @__PURE__ */ jsx6("span", { className: "team-sheet-row-title", children: title }),
      /* @__PURE__ */ jsx6("span", { className: "team-sheet-row-note", children: note }),
      /* @__PURE__ */ jsx6(DisclosureCaret, { open })
    ] }),
    open && /* @__PURE__ */ jsx6("div", { className: "team-sheet-row-body", children })
  ] });
}
function About({ organization, skill, versions }) {
  const text2 = useRef3(null);
  const [expanded, setExpanded] = useState4(false);
  const [overflows, setOverflows] = useState4(false);
  useLayoutEffect2(() => {
    const node = text2.current;
    if (node && !expanded) setOverflows(node.scrollHeight > node.clientHeight + 1);
  }, [expanded, skill.description]);
  const version = skill.version && (versions?.[0]?.version === skill.version ? words3.latest : copy.card.version)(skill.version);
  const cells = [
    [words3.meta.version, version],
    [words3.meta.published, day(skill.publishedAt)],
    [words3.meta.requirements, requirementsOf(skill.row.system_spec, copy.requirements).join(" \xB7 ")],
    [words3.meta.team, organization]
  ].filter((cell) => Boolean(cell[1]));
  return /* @__PURE__ */ jsxs6("section", { className: "team-sheet-block", children: [
    /* @__PURE__ */ jsx6("h3", { children: words3.about }),
    /* @__PURE__ */ jsxs6("div", { className: "team-sheet-card", children: [
      /* @__PURE__ */ jsx6("p", { className: "team-sheet-about", "data-clamped": !expanded || void 0, ref: text2, children: skill.description }),
      (overflows || expanded) && /* @__PURE__ */ jsx6(Button5, { className: "team-sheet-more", onClick: () => setExpanded((value) => !value), size: "inline", variant: "link", children: expanded ? words3.showLess : words3.showMore }),
      cells.length > 0 && /* @__PURE__ */ jsx6("dl", { className: "team-sheet-meta", children: cells.map(([label2, value]) => /* @__PURE__ */ jsxs6("div", { children: [
        /* @__PURE__ */ jsx6("dt", { children: label2 }),
        /* @__PURE__ */ jsx6("dd", { children: value })
      ] }, label2)) })
    ] })
  ] });
}
var PASSING = {
  private_keys: "No detected credentials or private keys",
  live_credentials: "No detected credentials or private keys",
  organization_policy: "No organization policy violations",
  personal_information: "No personal information detected",
  secret_like_assignments: "No secret-like assignments detected"
};
var CHECK_ICON = { failed: "warning", passed: "check", unknown: "circle-outline" };
function securityChecks(check) {
  const rows = [];
  for (const item of Array.isArray(check?.checks) ? check.checks : []) {
    if (typeof item?.key !== "string") continue;
    const status = item.status === "pass" ? "passed" : item.status === "unavailable" || typeof item.status !== "string" ? "unknown" : "failed";
    const label2 = status === "passed" && PASSING[item.key] || item.label || item.key;
    if (status === "passed" && rows.some((row) => row.status === "passed" && row.label === label2)) continue;
    const detail = status === "failed" && Array.isArray(item.details) ? item.details.filter((line) => typeof line === "string").join(" ") : "";
    rows.push({ detail, id: item.key, label: label2, status });
  }
  return rows;
}
function Checks({ skill }) {
  const checks = securityChecks(skill.row.security_check);
  if (checks.length === 0) return null;
  const passed = checks.filter((check) => check.status === "passed").length;
  return /* @__PURE__ */ jsx6(SheetRow, { note: passed === checks.length ? words3.passed(passed) : words3.passedOf(passed, checks.length), title: words3.securityChecks, children: /* @__PURE__ */ jsx6("ul", { className: "team-sheet-checks", children: checks.map((check) => /* @__PURE__ */ jsxs6("li", { "data-status": check.status, children: [
    /* @__PURE__ */ jsx6(Codicon4, { name: CHECK_ICON[check.status] }),
    /* @__PURE__ */ jsxs6("div", { children: [
      /* @__PURE__ */ jsx6("span", { className: "team-sheet-check-label", children: check.label }),
      check.status !== "passed" && /* @__PURE__ */ jsx6("span", { className: "team-sheet-check-status", children: words3.checkStatus[check.status] }),
      check.detail && /* @__PURE__ */ jsx6("p", { children: check.detail })
    ] })
  ] }, check.id)) }) });
}
function Versions({ shown, versions }) {
  if (versions.length === 0) return null;
  return /* @__PURE__ */ jsx6(SheetRow, { note: words3.versionCount(versions.length), title: words3.versionHistory, children: /* @__PURE__ */ jsx6("ol", { className: "team-sheet-timeline", children: versions.map((row) => /* @__PURE__ */ jsxs6("li", { "data-current": row.version === shown || void 0, children: [
    /* @__PURE__ */ jsxs6("div", { className: "team-sheet-timeline-head", children: [
      /* @__PURE__ */ jsx6("span", { className: "team-sheet-timeline-title", children: copy.card.version(row.version) }),
      row.version === shown && /* @__PURE__ */ jsx6(Badge3, { size: "xs", variant: "default", children: words3.viewing }),
      /* @__PURE__ */ jsx6("span", { className: "team-sheet-timeline-note", children: [row.author && byline(row.author), day(Date.parse(row.published_at) || null)].filter(Boolean).join(" | ") })
    ] }),
    row.summary && /* @__PURE__ */ jsx6("p", { children: row.summary })
  ] }, row.version)) }) });
}
function Advanced({ hash }) {
  if (!hash) return null;
  return /* @__PURE__ */ jsx6(SheetRow, { note: words3.advancedNote, title: words3.advanced, children: /* @__PURE__ */ jsxs6("div", { className: "team-sheet-hash", children: [
    /* @__PURE__ */ jsx6("span", { className: "team-sheet-hash-label", children: words3.contentHash }),
    /* @__PURE__ */ jsx6("code", { "data-selectable-text": "true", children: hash }),
    /* @__PURE__ */ jsx6(CopyButton, { appearance: "icon", buttonSize: "icon-xs", label: words3.copyHash, text: hash })
  ] }) });
}
function Activity({ skill, versions }) {
  const events = [
    { actor: skill.statusBy ? words3.byRole[skill.statusBy] : null, at: skill.statusAt, kind: skill.status, reason: skill.statusReason },
    ...versions[0] ? [{ actor: versions[0].author && byline(versions[0].author), at: Date.parse(versions[0].published_at) || null, kind: "published" }] : []
  ].sort((a, b) => (b.at ?? 0) - (a.at ?? 0));
  return /* @__PURE__ */ jsxs6("section", { className: "team-sheet-block", children: [
    /* @__PURE__ */ jsxs6("header", { className: "team-sheet-block-head", children: [
      /* @__PURE__ */ jsx6("h3", { children: words3.activity }),
      /* @__PURE__ */ jsx6("span", { children: words3.activityCount(events.length) })
    ] }),
    /* @__PURE__ */ jsx6("ol", { className: "team-sheet-card team-sheet-timeline", "data-activity": "", children: events.map((event, index) => /* @__PURE__ */ jsxs6("li", { "data-current": index === 0 || void 0, children: [
      /* @__PURE__ */ jsxs6("div", { className: "team-sheet-timeline-head", children: [
        /* @__PURE__ */ jsx6("span", { className: "team-sheet-timeline-title", children: words3.activityKinds[event.kind] }),
        /* @__PURE__ */ jsx6("span", { className: "team-sheet-timeline-note", children: [event.actor, day(event.at)].filter(Boolean).join(" | ") })
      ] }),
      event.reason && /* @__PURE__ */ jsx6("p", { children: words3.quote(event.reason) })
    ] }, event.kind)) })
  ] });
}
function ManageMenu({ onPick, skill, trigger }) {
  const offered = MANAGE_ORDER.filter((action) => skill.manage.includes(action));
  if (offered.length === 0) return null;
  return /* @__PURE__ */ jsxs6(DropdownMenu2, { children: [
    /* @__PURE__ */ jsx6(DropdownMenuTrigger2, { asChild: true, children: /* @__PURE__ */ jsxs6(Button5, { ref: trigger, variant: "outline", children: [
      copy.manage.menu,
      /* @__PURE__ */ jsx6(icons5.ChevronDown, {})
    ] }) }),
    /* @__PURE__ */ jsx6(DropdownMenuContent2, { align: "start", side: "top", children: offered.map((action) => /* @__PURE__ */ jsx6(DropdownMenuItem2, { onSelect: () => onPick(action), variant: REMOVES.includes(action) ? "destructive" : "default", children: copy.manage.steps[action].title }, action)) })
  ] });
}
function primaryLabel(access, picking, skill, updating) {
  if (updating) return words3.updateTo(skill.version ?? "");
  if (picking && access.installed.length > 0) return words3.saveAccess;
  if (!picking || access.chosen.length === 0) return skill.install === "removed" ? words3.reinstall : words3.install;
  return access.chosen.length === access.selectable.length ? words3.installForAll : words3.installFor(access.chosen.length);
}
function SheetFooter({ access, manageTrigger, onManage, picking, skill, target }) {
  const team = useTeam();
  const waiting = access.busy;
  const updating = skill.install === "update" && !(picking && access.dirty);
  const settled = !picking && (skill.install === "installed" || skill.install === "unavailable");
  const blocked = skill.status !== "active" ? words3.blocked(skill.status === "taken_down" ? copy.card.status.takenDown : copy.card.status.unpublished) : !picking && skill.install === "local" ? copy.agents.local : null;
  const removal = picking ? access.installed.length > 0 && /* @__PURE__ */ jsx6(Button5, { disabled: waiting || access.checking, onClick: access.removeAll, variant: "ghost", children: access.installed.length > 1 ? words3.uninstallAll : words3.uninstall }) : isInstalled(skill) && /* @__PURE__ */ jsx6(Button5, { disabled: waiting, onClick: () => team.remove(skill), variant: skill.install === "installed" ? "outline" : "ghost", children: words3.uninstall });
  return /* @__PURE__ */ jsxs6("footer", { className: "team-sheet-footer", children: [
    blocked && /* @__PURE__ */ jsx6("p", { className: "team-sheet-blocked", children: blocked }),
    /* @__PURE__ */ jsx6(ManageMenu, { onPick: onManage, skill, trigger: manageTrigger }),
    /* @__PURE__ */ jsxs6("span", { className: "team-sheet-footer-end", children: [
      removal,
      !settled && /* @__PURE__ */ jsx6(
        Button5,
        {
          disabled: Boolean(blocked) || waiting || picking && !updating && access.installed.length > 0 && !access.dirty,
          loading: waiting,
          onClick: () => updating || !picking ? team.act(skill, target) : access.save(),
          children: primaryLabel(access, picking, skill, updating)
        }
      )
    ] })
  ] });
}
function Unavailable({ onClose }) {
  const close = useRef3(null);
  useEffect3(() => close.current?.focus({ preventScroll: true }), []);
  return /* @__PURE__ */ jsxs6(Fragment3, { children: [
    /* @__PURE__ */ jsx6("div", { className: "team-sheet-scroll", children: /* @__PURE__ */ jsxs6("div", { className: "team-sheet-card team-sheet-unavailable", children: [
      /* @__PURE__ */ jsx6(Badge3, { variant: "muted", children: copy.card.status.unavailable }),
      /* @__PURE__ */ jsx6(DialogTitle2, { children: words3.unavailableTitle }),
      /* @__PURE__ */ jsx6(DialogDescription2, { children: words3.unavailableBody })
    ] }) }),
    /* @__PURE__ */ jsx6("footer", { className: "team-sheet-footer", children: /* @__PURE__ */ jsx6("span", { className: "team-sheet-footer-end", children: /* @__PURE__ */ jsx6(Button5, { onClick: onClose, ref: close, variant: "outline", children: words3.close }) }) })
  ] });
}
function SheetBody({ onClose, skill, step }) {
  const team = useTeam();
  const [manage, setManage] = useState4(null);
  const [notice, setNotice] = useState4(null);
  const [returns, setReturns] = useState4(0);
  const manageTrigger = useRef3(null);
  const { agents, isLoading } = useTeamAgents();
  const live2 = skill.status === "active";
  const intent = team.initialAgent;
  const other = intent && intent.profile !== team.scope?.profile;
  const picking = live2 && (agents.length > 1 || Boolean(other));
  const access = useAgentAccess(agents, skill, picking);
  const shown = other && access.targetStatus ? teamSkill({ ...skill.row, installation_status: access.targetStatus }) : skill;
  const checking = other && (isLoading || access.states.get(intent.profile) === "checking");
  const unavailable = other && !checking && (!access.targetStatus || shown.install === "unavailable");
  const changed = intent && intent.version !== (intent.action === "install" ? shown.installVersion : shown.version);
  useEffect3(() => {
    if (unavailable) team.unavailable();
  }, [unavailable, team]);
  const detail = useQuery2({
    queryFn: () => team.rest(`/team/${encodeURIComponent(skill.id)}`),
    queryKey: ["collective-wisdom", "team-skill", team.key, skill.id, skill.version],
    gcTime: 0,
    retry: false
  });
  useEffect3(() => {
    if (returns > 0) manageTrigger.current?.focus({ preventScroll: true });
  }, [returns]);
  const missing = isGone(detail.error);
  const gone = missing && live2;
  const { refresh } = team;
  useEffect3(() => {
    if (gone) void refresh();
  }, [gone, refresh]);
  if (gone) return /* @__PURE__ */ jsx6(Unavailable, { onClose });
  if (step) return /* @__PURE__ */ jsxs6("div", { className: "team-sheet-scroll", children: [
    /* @__PURE__ */ jsx6(SheetHeader, { skill: shown }),
    step
  ] });
  if (checking) {
    return /* @__PURE__ */ jsxs6("div", { className: "team-sheet-scroll", children: [
      /* @__PURE__ */ jsx6(SheetHeader, { skill }),
      /* @__PURE__ */ jsx6("p", { children: copy.agents.checking })
    ] });
  }
  if (unavailable) {
    return /* @__PURE__ */ jsxs6("div", { className: "team-sheet-scroll", children: [
      /* @__PURE__ */ jsx6(SheetHeader, { skill }),
      /* @__PURE__ */ jsx6(Alert, { children: copy.agents.unavailable })
    ] });
  }
  if (manage) {
    const leave = (said) => {
      setNotice(said);
      setManage(null);
      setReturns((count2) => count2 + 1);
    };
    return /* @__PURE__ */ jsx6(TeamManageStep, { action: manage, onBack: () => leave(notice), onDone: leave, skill });
  }
  const versions = detail.data?.versions ?? [];
  return /* @__PURE__ */ jsxs6(Fragment3, { children: [
    /* @__PURE__ */ jsxs6("div", { className: "team-sheet-scroll", children: [
      /* @__PURE__ */ jsx6(SheetHeader, { skill: shown }),
      other && /* @__PURE__ */ jsx6(Alert, { children: copy.agents.target(access.target.name) }),
      changed && /* @__PURE__ */ jsx6(Alert, { children: copy.agents.changed }),
      /* @__PURE__ */ jsx6(HiddenBanner, { skill }),
      notice && /* @__PURE__ */ jsx6(Alert, { icon: "info", children: notice }),
      picking && /* @__PURE__ */ jsx6(TeamSheetAgents, { access, skill }),
      team.admin && !live2 && /* @__PURE__ */ jsx6(Activity, { skill, versions }),
      /* @__PURE__ */ jsx6(About, { organization: team.organization, skill, versions }),
      /* @__PURE__ */ jsx6(Checks, { skill }),
      detail.isPending ? /* @__PURE__ */ jsx6(Skeleton2, { className: "team-sheet-row-skeleton" }) : detail.error && !missing ? /* @__PURE__ */ jsx6(Alert, { title: words3.loadFailed, children: /* @__PURE__ */ jsx6(Button5, { onClick: () => void detail.refetch(), size: "xs", variant: "text", children: words3.retry }) }) : /* @__PURE__ */ jsxs6(Fragment3, { children: [
        /* @__PURE__ */ jsx6(Versions, { shown: skill.version, versions }),
        /* @__PURE__ */ jsx6(Advanced, { hash: versions.find((row) => row.version === skill.version)?.content_hash })
      ] })
    ] }),
    /* @__PURE__ */ jsx6(
      SheetFooter,
      {
        access,
        manageTrigger,
        onManage: (action) => {
          setNotice(null);
          setManage(action);
        },
        picking,
        skill: shown,
        target: other ? access.target : null
      }
    )
  ] });
}
function TeamSkillSheet({ onClose, skill, step }) {
  const last = useRef3(null);
  if (skill) last.current = skill;
  const shown = skill ?? last.current;
  return /* @__PURE__ */ jsx6(Dialog, { onOpenChange: (open) => {
    if (!open) onClose();
  }, open: skill !== null, children: /* @__PURE__ */ jsx6(DialogContent, { bodyClassName: "team-sheet-body", className: "team-sheet", "data-page-surface": "", children: shown && /* @__PURE__ */ jsx6(SheetBody, { onClose, skill: shown, step }, shown.id) }) });
}

// desktop/src/team/team.css
var team_default = `/* Team Skills: the page, the directory's toolbar, shelves and cards, and the skill sheet. Every
   value is a Hermes Desktop design token, so the page follows the app's theme. Cards are a flat
   fill with no border and a soft lift under the pointer. The plugin adds this sheet while it is
   enabled (plugin.js). */

/* Classic's Skills tab has no Portal tokens. Keep the spacing local to this page and its
   portalled surfaces, and the detail sheet opaque over the catalog. */
:root:not([data-shell='portal']) :is(.team-market-page, .team-page, .team-sheet, .team-category-popover, .team-agent-popover) {
  --page-content-inset: 1rem;
  --page-content-max-width: 75rem;
  --portal-page-rhythm: 1.25rem;
  --portal-page-top: 1rem;
  --portal-page-end-space: 2rem;
  --portal-safe-bottom: 0px;
  --portal-space-tight: 0.5rem;
  --portal-space-compact: 0.75rem;
  --portal-settings-card-pad: 1rem;
  --portal-radius-settings-card: 0.5rem;
  --portal-radius-round: 50%;
  --portal-surface-elevated: var(--ui-bg-elevated);
  --portal-surface-card: var(--ui-bg-tertiary);
  --portal-surface-row-hover: var(--ui-bg-secondary);
  --portal-page-description-ink: var(--ui-text-secondary);
  --portal-text-secondary: var(--ui-text-secondary);
  --portal-text-tertiary: var(--ui-text-tertiary);
  --portal-text-brand: var(--ui-accent);
  --portal-weight-medium: 500;
  --portal-type-section-size: 0.9375rem;
  --portal-type-meta-size: 0.8125rem;
}

:root:not([data-shell='portal']) .team-page-header > h1 {
  font-size: 1.25rem;
  font-weight: 600;
}

/* \u2500\u2500 Page \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

.team-page {
  height: 100%;
  overflow-y: auto;
}

/* Market owns the scroller and the space above the title, including on Share and Settings. */
.team-market-page .team-page-header {
  padding-top: 0;
}

.team-page-header {
  display: grid;
  width: 100%;
  max-width: var(--page-content-max-width);
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-areas:
    'title actions'
    'description description';
  align-items: center;
  column-gap: 1rem;
  margin: 0 auto var(--portal-page-rhythm);
  padding: var(--portal-page-top) var(--page-content-inset) 0;
}

.team-page-header > h1 {
  grid-area: title;
  min-width: 0;
  overflow-x: clip;
  color: var(--ui-text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.team-page-description {
  grid-area: description;
  margin-top: 0.375rem;
  color: var(--portal-page-description-ink);
  font-size: var(--portal-type-ui-size);
  line-height: var(--portal-settings-section-line);
}

.team-page-actions {
  display: flex;
  grid-area: actions;
  align-items: center;
  justify-content: flex-end;
  gap: 0.5rem;
}

/* The page's other sections (sharing, settings, access) keep the directory's column. */
.team-page-section,
.team-directory {
  display: grid;
  width: 100%;
  max-width: var(--page-content-max-width);
  gap: var(--portal-page-rhythm);
  margin-inline: auto;
}

.team-page-section {
  padding: 0 var(--page-content-inset) var(--portal-page-end-space);
}

/* \u2500\u2500 Directory \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

/* The directory is its own size container: its grid and the Popular shelf fold by the width they
   are given (a narrow window, a split tile), not the window's. */
.team-directory {
  grid-template-columns: minmax(0, 1fr);
  padding-inline: var(--page-content-inset);
  padding-bottom: var(--portal-page-end-space);
  container-type: inline-size;
}

/* Keep wrapped action rows aligned across the directory and sheet. */
.team-toolbar,
.team-applied-filters,
.team-attention,
.team-shelf-head,
.team-sheet-title-row,
.team-sheet-timeline-head,
.team-sheet-footer,
.team-sheet-footer-end {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--portal-space-tight);
}

.team-toolbar,
.team-sheet-title-row,
.team-sheet-timeline-head,
.team-shelf-head,
.team-sheet-footer-end {
  min-width: 0;
}

.team-toolbar > .team-search {
  min-width: 14rem;
  flex: 1;
}

.team-filter-trigger[data-active] {
  color: var(--portal-text-brand);
}

.team-filter-count {
  color: var(--portal-text-tertiary);
}

/* The filters in force sit close under the toolbar they belong to. */
.team-applied-filters {
  margin-top: calc(var(--portal-space-tight) - var(--portal-page-rhythm));
}

.team-attention {
  padding: var(--portal-space-tight) var(--portal-space-compact);
  border-radius: var(--portal-radius-card);
  background: var(--portal-surface-card);
}

/* Secondary metadata and counts. */
.team-attention-label,
.team-category-empty,
.team-category-hint,
.team-byline,
.team-sheet-byline,
.team-sheet-meta dt,
.team-sheet-row-note,
.team-sheet-block-head,
.team-sheet-agents-note,
.team-agent-detail,
.team-sheet-blocked,
.team-manage-note,
.team-manage-recorded {
  color: var(--portal-text-tertiary);
  font-size: var(--portal-type-meta-size);
}

.team-attention-label {
  font-weight: var(--portal-weight-medium);
}

/* A status's dot: on a pill it takes the pill's ink; on its own it names the status by tone. */
.team-status-dot {
  width: 0.375rem;
  height: 0.375rem;
  flex-shrink: 0;
  border-radius: var(--portal-radius-round);
  background: currentColor;
}

.team-status-dot[data-tone='info'] {
  background: var(--portal-text-brand);
}

.team-status-dot[data-tone='warn'] {
  background: var(--portal-status-pending);
}

.team-status-dot[data-tone='danger'] {
  background: var(--portal-text-danger);
}

/* \u2500\u2500 Category popover \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

.team-category-popover,
.team-agent-popover {
  display: grid;
  width: 18rem;
}

.team-category-popover {
  gap: var(--portal-space-tight);
  padding: var(--portal-space-compact);
}

.team-category-head,
.team-category-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--portal-space-tight);
}

.team-category-title,
.team-agent-name {
  color: var(--ui-text-primary);
  font-size: var(--portal-type-ui-size);
  font-weight: var(--portal-weight-medium);
}

.team-category-list,
.team-agent-list {
  display: grid;
  gap: 0.125rem;
  overflow-y: auto;
}

.team-category-list {
  max-height: 17rem;
}

.team-category-group {
  padding: var(--portal-space-tight) var(--portal-space-tight) 0.25rem;
  color: var(--portal-text-tertiary);
  font-family: var(--portal-font-signal);
  font-size: var(--portal-type-caption-size);
  letter-spacing: var(--portal-tracking-caption);
  text-transform: uppercase;
}

.team-category-row,
.team-agent-row,
.team-sheet-row-head {
  display: flex;
  width: 100%;
  align-items: center;
  text-align: start;
}

.team-category-row {
  gap: var(--portal-space-tight);
  padding: 0.375rem var(--portal-space-tight);
  border-radius: var(--portal-radius-control);
  color: var(--ui-text-primary);
  font-size: var(--portal-type-ui-size);
}

.team-category-row:is(:hover, :focus-visible),
.team-agent-row:is(:hover, :focus-visible):not(:disabled),
.team-sheet-row-head:is(:hover, :focus-visible) {
  background: var(--portal-surface-row-hover);
  outline: none;
}

/* A chosen category holds the selected surface, hovered or not. */
.team-category-row[aria-checked='true'] {
  background: var(--portal-surface-brand-selected);
}

.team-category-empty {
  padding: var(--portal-space-compact);
  text-align: center;
}

.team-category-foot {
  padding-top: var(--portal-space-tight);
  border-top: 1px solid var(--portal-stroke-hairline);
}

/* \u2500\u2500 Shelves \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

.team-shelf,
.team-sheet-block {
  display: grid;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
}

.team-shelf {
  gap: var(--portal-space-compact);
}

.team-shelf-head {
  min-height: 2rem;
}

.team-shelf-head > h2,
.team-card-open > h3,
.team-sheet-block > h3,
.team-sheet-block-head > h3 {
  color: var(--ui-text-primary);
  font-size: var(--portal-type-section-size);
  font-weight: var(--portal-weight-medium);
  line-height: var(--portal-settings-section-line);
}

.team-shelf-note {
  color: var(--portal-text-tertiary);
  font-size: var(--portal-type-ui-size);
  line-height: var(--portal-settings-section-line);
}

.team-shelf-note::before {
  margin-inline-end: var(--portal-space-tight);
  content: '\xB7';
}

.team-shelf-end {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  margin-inline-start: auto;
}

.team-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--portal-settings-card-pad);
}

/* The Popular shelf shows three cards and a third of the next: the clipped card says there is more.
   The row fades at an edge only while cards are hidden behind it. */
.team-popular-track {
  --team-popular-gap: var(--portal-settings-card-pad);
  --team-fade: calc(var(--portal-scroll-edge-fade) * 3);
  display: flex;
  gap: var(--team-popular-gap);
  overflow-x: auto;
  overscroll-behavior-x: contain;
  scroll-snap-type: x mandatory;
  scrollbar-width: none;
}

.team-popular-track > * {
  flex: none;
  scroll-snap-align: start;
}

.team-popular-track::-webkit-scrollbar {
  display: none;
}

.team-popular-track > .team-card {
  /* token-exempt: the design's 3.28-card basis */
  width: calc((100% - 3 * var(--team-popular-gap)) / 3.28);
}

:dir(rtl) .team-popular-track {
  --team-direction: to left;
}

.team-popular-track[data-fade-end] {
  mask-image: linear-gradient(var(--team-direction, to right), var(--portal-raw-black) calc(100% - var(--team-fade)), transparent);
}

.team-popular-track[data-fade-start] {
  mask-image: linear-gradient(var(--team-direction, to right), transparent, var(--portal-raw-black) var(--team-fade));
}

.team-popular-track[data-fade-start][data-fade-end] {
  mask-image: linear-gradient(
    to right,
    transparent,
    var(--portal-raw-black) var(--team-fade),
    var(--portal-raw-black) calc(100% - var(--team-fade)),
    transparent
  );
}

/* \u2500\u2500 Card \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

.team-card {
  position: relative;
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: var(--portal-space-tight);
  padding: 1.125rem;
  border-radius: var(--portal-radius-settings-card);
  background: var(--portal-surface-card);
}

.team-card:is(:hover, :focus-within) {
  background:
    linear-gradient(var(--portal-surface-row-hover), var(--portal-surface-row-hover)), var(--portal-surface-card);
}

.team-card-skeleton {
  height: 8.75rem;
  border-radius: var(--portal-radius-settings-card);
}

/* Keep the category name from displacing the recommendation and rank. */
.team-card-category {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: var(--portal-space-compact);
  margin-bottom: 0.25rem;
  color: var(--portal-text-secondary);
  font-size: var(--portal-type-meta-size);
}

.team-card-category-label,
.team-card-open > h3,
.team-byline,
.team-sheet-agents-note,
.team-sheet-hash > code,
.team-agent-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.team-card-category-label {
  min-width: 0;
}

.team-card-marks {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: var(--portal-space-tight);
  margin-inline-start: auto;
}

.team-card-rank {
  flex-shrink: 0;
  color: var(--portal-text-brand);
  font-size: var(--portal-type-meta-size);
  font-weight: var(--portal-weight-medium);
}

.team-icon-badge,
.team-sheet-tile {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  border-radius: var(--portal-radius-floating);
  background: var(--portal-surface-brand-card);
  color: var(--portal-text-brand);
}

.team-icon-badge {
  width: 2.25rem;
  height: 2.25rem;
}

.team-icon-badge > svg {
  width: 1.125rem;
  height: 1.125rem;
}

/* The name is the card's one focus stop, stretched over the whole card; its button sits above. */
.team-card-open {
  display: block;
  min-width: 0;
  flex: 1;
  text-align: start;
}

.team-card-open::after {
  position: absolute;
  inset: 0;
  border-radius: inherit;
  content: '';
}

.team-card-open:focus-visible {
  outline: none;
}

.team-card-open:focus-visible::after {
  outline: var(--portal-focus-ring-width) solid var(--portal-focus-ring-color);
  outline-offset: calc(var(--portal-focus-ring-width) * -1);
}

/* Two-line descriptions keep card footers aligned and agent details readable. */
.team-card-description,
.team-agent-detail {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.team-card-description {
  min-height: 3em;
  color: var(--portal-text-secondary);
  font-size: var(--portal-type-meta-size);
  line-height: 1.5;
}

.team-card-footer {
  display: flex;
  min-width: 0;
  min-height: 2rem;
  align-items: center;
  gap: var(--portal-space-tight);
  margin-top: auto;
  padding-top: var(--portal-space-compact);
  border-top: 1px solid var(--portal-stroke-hairline);
}

.team-byline {
  min-width: 0;
}

.team-card-action {
  position: relative;
  display: inline-flex;
  flex-shrink: 0;
  margin-inline-start: auto;
}

/* A narrow directory drops to two columns, then one. */
@container (max-width: 820px) {
  .team-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .team-popular-track > .team-card {
    /* token-exempt: the same clipped-card cue, at two cards */
    width: calc((100% - 2 * var(--team-popular-gap)) / 2.28);
  }
}

@container (max-width: 520px) {
  .team-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .team-popular-track > .team-card {
    width: 85%;
  }
}

/* \u2500\u2500 Skill sheet \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

/* A dialog laid out as a side sheet: the window's end, 640 wide, full width on compact. It slides
   in from the end instead of zooming in the middle. */
.team-sheet[data-slot='dialog-content'] {
  inset: 0 0 0 auto;
  width: min(40rem, 100vw);
  max-width: none;
  height: 100vh;
  max-height: none;
  translate: none;
  border-width: 0 0 0 1px;
  border-color: var(--portal-stroke-floating);
  border-radius: 0;
  background: var(--portal-surface-elevated);
  box-shadow: var(--portal-shadow-floating);
  font-size: var(--portal-type-body-size);
}

.team-sheet[data-slot='dialog-content'][data-state='open'] {
  animation: team-sheet-in 200ms ease-out;
}

.team-sheet[data-slot='dialog-content'][data-state='closed'] {
  animation: team-sheet-out 160ms ease-in forwards;
}

@keyframes team-sheet-in {
  from { transform: translateX(100%); }
}

@keyframes team-sheet-out {
  to { transform: translateX(100%); }
}

@media (prefers-reduced-motion: reduce) {
  .team-sheet[data-slot='dialog-content'][data-state] {
    animation-duration: 1ms;
  }
}

/* The dialog's body is the sheet's column: a scroller over a fixed footer. */
.team-sheet-body {
  display: flex;
  height: 100%;
  flex-direction: column;
  gap: 0;
  overflow: hidden;
  padding: 0;
}

.team-sheet-scroll {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: var(--portal-settings-card-pad);
  overflow-y: auto;
  padding: 3.5rem 2.5rem 2rem;
}

.team-sheet-header {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  gap: var(--portal-space-compact);
  padding: 0;
  margin-bottom: var(--portal-space-tight);
}

.team-sheet-tile {
  width: 2.75rem;
  height: 2.75rem;
  font-size: var(--portal-type-section-size);
  font-weight: var(--portal-weight-medium);
}

.team-sheet-heading,
.team-sheet-agents-copy,
.team-agent-copy {
  display: grid;
  min-width: 0;
  flex: 1;
}

.team-sheet-heading {
  gap: 0.25rem;
}

.team-sheet [data-slot='dialog-title'] {
  min-width: 0;
  color: var(--ui-text-primary);
  font-family: var(--portal-font-display);
  font-size: var(--portal-type-display-lg-size);
  font-weight: var(--portal-weight-display);
  letter-spacing: var(--portal-tracking-display);
  line-height: 1.2;
  overflow-wrap: anywhere;
}

.team-sheet-byline {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 0.375rem;
  line-height: var(--portal-settings-section-line);
}

.team-sheet-author {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
}

/* The facts read as one line: a middle dot before each one but the first. */
.team-sheet-byline > * + *::before {
  margin-inline-end: 0.375rem;
  content: '\xB7';
}

/* Inside the author's own row the dot is one more spaced item. */
.team-sheet-byline > .team-sheet-author::before {
  margin-inline-end: 0;
}

.team-sheet-avatar {
  display: inline-grid;
  width: 1.125rem;
  height: 1.125rem;
  place-items: center;
  border-radius: var(--portal-radius-round);
  font-size: var(--portal-type-keycap-size);
}

.team-sheet-block {
  gap: var(--portal-space-tight);
}

.team-sheet-block > h3,
.team-sheet-block-head > h3 {
  padding-inline: var(--portal-settings-card-pad);
}

.team-sheet-block-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding-inline-end: var(--portal-settings-card-pad);
}

.team-sheet-card,
.team-sheet-row {
  min-width: 0;
  border-radius: var(--portal-radius-settings-card);
  background: var(--portal-surface-card);
}

.team-sheet-card {
  padding: var(--portal-settings-card-pad);
}

.team-sheet-about {
  color: var(--portal-text-secondary);
  line-height: 1.6;
  white-space: pre-line;
}

.team-sheet-about[data-clamped] {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
}

.team-sheet-more {
  margin-top: var(--portal-space-tight);
}

.team-sheet-meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--portal-space-compact) 2rem;
  margin-top: var(--portal-space-compact);
  padding-top: var(--portal-space-compact);
  border-top: 1px solid var(--portal-stroke-hairline);
}

.team-sheet-meta dt {
  line-height: var(--portal-settings-section-line);
}

.team-sheet-meta dd,
.team-sheet-agents-title {
  color: var(--ui-text-primary);
  font-size: var(--portal-type-meta-size);
  font-weight: var(--portal-weight-medium);
  line-height: var(--portal-settings-section-line);
}

/* A row that opens: its title, a short note, the caret. */
.team-sheet-row-head {
  gap: var(--portal-space-tight);
  padding: var(--portal-space-compact) var(--portal-settings-card-pad);
  border-radius: inherit;
}

.team-sheet-row-title {
  flex: 1;
  color: var(--ui-text-primary);
  font-size: var(--portal-type-section-size);
  font-weight: var(--portal-weight-medium);
}

.team-sheet-row-body {
  padding: 0 var(--portal-settings-card-pad) var(--portal-settings-card-pad);
}

.team-sheet-row-skeleton {
  height: 2.75rem;
  border-radius: var(--portal-radius-settings-card);
}

.team-sheet-checks {
  display: grid;
  gap: var(--portal-space-tight);
}

.team-sheet-checks > li,
.team-sheet-timeline > li,
.team-alert {
  color: var(--portal-text-secondary);
  font-size: var(--portal-type-meta-size);
  line-height: var(--portal-settings-section-line);
}

.team-sheet-checks > li {
  display: flex;
  align-items: flex-start;
  gap: var(--portal-space-tight);
}

.team-sheet-checks > li > .codicon {
  margin-top: 0.1875rem;
  color: var(--portal-status-online);
}

.team-sheet-checks > li[data-status='failed'] > .codicon,
.team-sheet-checks > li[data-status='failed'] .team-sheet-check-status {
  color: var(--portal-text-danger);
}

.team-sheet-checks > li[data-status='unknown'] > .codicon {
  color: var(--portal-text-tertiary);
}

.team-sheet-check-label {
  color: var(--ui-text-primary);
}

.team-sheet-check-status {
  margin-inline-start: var(--portal-space-tight);
  color: var(--portal-text-tertiary);
}

/* Versions and activity share one timeline: a rail of dots, the newest (or shown) one lit. */
.team-sheet-timeline {
  display: grid;
  gap: var(--portal-space-compact);
}

.team-sheet-timeline > li {
  position: relative;
  padding-inline-start: 1.25rem;
}

.team-sheet-timeline > li::before {
  position: absolute;
  top: 0.4375rem;
  inset-inline-start: 0.125rem;
  width: 0.375rem;
  height: 0.375rem;
  background: var(--portal-text-quaternary);
  content: '';
  transform: rotate(45deg);
}

.team-sheet-timeline > li[data-current]::before {
  background: var(--ui-text-primary);
}

.team-sheet-timeline[data-activity] > li + li {
  padding-top: var(--portal-space-compact);
  border-top: 1px solid var(--portal-stroke-hairline);
}

.team-sheet-timeline[data-activity] > li + li::before {
  top: calc(var(--portal-space-compact) + 0.4375rem);
}

.team-sheet-timeline-title,
.team-manage-lead,
.team-alert-title {
  color: var(--ui-text-primary);
  font-weight: var(--portal-weight-medium);
}

.team-sheet-timeline-note {
  margin-inline-start: auto;
  color: var(--portal-text-tertiary);
}

.team-sheet-hash {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: var(--portal-space-tight);
  font-size: var(--portal-type-meta-size);
}

.team-sheet-hash-label {
  flex-shrink: 0;
  color: var(--portal-text-tertiary);
}

.team-sheet-hash > code {
  min-width: 0;
  flex: 1;
  color: var(--portal-text-secondary);
  font-family: var(--portal-font-mono);
}

/* \u2500\u2500 Agents \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

.team-sheet-agents {
  display: flex;
  align-items: center;
  gap: var(--portal-space-compact);
}

.team-sheet-agents[data-invalid],
.team-alert[data-tone='danger'] {
  background: var(--portal-surface-danger);
  box-shadow: inset 0 0 0 1px var(--portal-stroke-danger);
}

.team-sheet-agents-copy {
  gap: 0.125rem;
}

.team-sheet-error {
  padding-inline: var(--portal-settings-card-pad);
  color: var(--portal-text-danger);
  font-size: var(--portal-type-meta-size);
  font-weight: var(--portal-weight-medium);
}

.team-sheet-failures {
  display: grid;
  gap: 0.125rem;
}

.team-agent-trigger {
  flex-shrink: 0;
}

.team-agent-orbs {
  display: inline-flex;
}

.team-agent-orbs > .team-agent-orb + .team-agent-orb {
  margin-inline-start: -0.375rem;
}

.team-agent-orb,
.team-agent-all {
  width: 1.5rem;
  height: 1.5rem;
  flex-shrink: 0;
}

.team-agent-trigger .team-agent-orb {
  width: 1.125rem;
  height: 1.125rem;
}

.team-agent-all {
  display: grid;
  place-items: center;
  border-radius: var(--portal-radius-control);
  background: var(--portal-surface-brand);
  color: var(--portal-text-on-brand);
}

.team-agent-popover {
  gap: 0.25rem;
  padding: var(--portal-space-tight);
}

.team-agent-list {
  max-height: 16rem;
  padding-top: 0.25rem;
  border-top: 1px solid var(--portal-stroke-hairline);
}

.team-agent-row {
  gap: var(--portal-space-compact);
  padding: var(--portal-space-tight);
  border-radius: var(--portal-radius-control);
}

.team-agent-row:disabled {
  cursor: not-allowed;
}

.team-agent-row:disabled :is(.team-agent-orb, .team-agent-name, .team-check) {
  opacity: var(--portal-opacity-disabled);
}

.team-agent-detail {
  line-height: 1.35;
}

/* \u2500\u2500 Footer \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

/* The footer starts on the sheet's own opaque fill, so a scrolled section never shows through it. */
.team-sheet-footer {
  flex-shrink: 0;
  padding: 1rem 2.5rem calc(1rem + var(--portal-safe-bottom));
  border-top: 1px solid var(--portal-stroke-hairline);
  background: var(--portal-surface-elevated);
}

.team-sheet-footer-end {
  flex: 1;
  justify-content: flex-end;
}

/* Why the primary action is off: its own line over the buttons, at their end. */
.team-sheet-blocked {
  flex-basis: 100%;
  text-align: end;
}

/* \u2500\u2500 Manage step and the "not available" state \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

.team-manage-back {
  align-self: flex-start;
  margin-top: -2.375rem;
}

.team-manage-effects {
  display: grid;
  gap: var(--portal-space-tight);
  color: var(--portal-text-secondary);
}

.team-manage-effects > ul {
  display: grid;
  gap: 0.25rem;
  padding-inline-start: 1.125rem;
  list-style: disc;
}

.team-manage-note {
  padding-top: var(--portal-space-compact);
  border-top: 1px solid var(--portal-stroke-hairline);
  line-height: 1.5;
}

.team-manage-reason {
  display: grid;
  gap: 0.375rem;
}

.team-manage-label {
  display: flex;
  justify-content: space-between;
  padding-inline: var(--portal-settings-card-pad);
  color: var(--ui-text-primary);
  font-size: var(--portal-type-body-size);
  line-height: 1.4;
}

.team-manage-recorded {
  font-weight: var(--portal-weight-regular);
}

.team-sheet-unavailable {
  display: grid;
  justify-items: start;
  gap: var(--portal-space-tight);
  padding: 1.5rem;
}

.team-sheet-unavailable [data-slot='dialog-description'] {
  color: var(--portal-text-secondary);
  font-size: var(--portal-type-meta-size);
  line-height: 1.6;
}

/* \u2500\u2500 Small pieces \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500 */

.team-avatar {
  display: inline-grid;
  flex-shrink: 0;
  place-items: center;
  background: var(--ui-bg-tertiary);
  color: var(--ui-text-tertiary);
  font-weight: var(--portal-weight-medium);
  line-height: 1;
}

.team-alert {
  display: flex;
  align-items: flex-start;
  gap: var(--portal-space-tight);
  padding: var(--portal-space-compact) var(--portal-settings-card-pad);
  border-radius: var(--portal-radius-settings-card);
  background: var(--portal-surface-card);
}

.team-alert > .codicon {
  margin-top: 0.1875rem;
  color: var(--portal-status-pending);
}

.team-alert[data-tone='danger'] > .codicon {
  color: var(--portal-text-danger);
}

.team-check {
  display: grid;
  width: 1rem;
  height: 1rem;
  flex-shrink: 0;
  place-items: center;
  margin-inline-start: auto;
  border: 1px solid var(--portal-stroke-floating);
  border-radius: 0.25rem;
  font-size: 0.75rem;
}

.team-check[data-checked] {
  border-color: transparent;
  background: var(--portal-surface-brand);
  color: var(--portal-text-on-brand);
}

.team-category-row > .team-check {
  margin-inline-start: 0;
}

.team-choice-mark {
  display: inline-grid;
  width: 1rem;
  place-items: center;
}
`;

// desktop/src/plugin.jsx
import { Fragment as Fragment5, jsx as jsx8, jsxs as jsxs8 } from "react/jsx-runtime";
var PLUGIN_ID = "collective-wisdom";
var PAGE_ID = "page";
var marketArea = typeof pluginSdk.MARKET_SKILLS_TABS_AREA === "string" ? pluginSdk.MARKET_SKILLS_TABS_AREA : null;
var WISDOM_ROUTE = marketArea ? `/capabilities?${new URLSearchParams({ tab: "skills", view: `${PLUGIN_ID}:${PAGE_ID}` })}` : "/collective-wisdom";
var pageClass = marketArea ? "team-market-page" : "team-page";
var ROOT_KEY = ["collective-wisdom"];
var SHARE_DIRECTIVE = "wisdom-share";
var INSTALL_DIRECTIVE = "wisdom-install";
var SUGGESTION_ID = /^[A-Za-z0-9_-]{8,64}$/;
var CHECK_IN_MS = 4 * 60 * 1e3;
var text = (value) => value == null ? "" : String(value);
var label = (item) => {
  const givenName = text(item?.name).trim();
  if (givenName) return givenName;
  const fallback = text(item?.skill_name || item?.slug).trim();
  return fallback && ![item?.id, item?.skill_id, item?.draft_id].includes(fallback) ? fallback : "Name unavailable";
};
var versionOf = (item) => item?.latest_version || item?.version || item?.latest_version_detail?.version?.version || item?.latest_version_detail?.version || null;
var requestBody = (viewId, fields = {}) => ({ view_id: viewId, ...fields });
var isObject = (value) => value != null && typeof value === "object" && !Array.isArray(value);
var isPositiveInt = (value) => Number.isInteger(value) && value > 0;
var isAuthError = (error) => error?.status === 401 || error?.statusCode === 401 || /\b401\b/.test(text(error?.message));
var isUnavailable = (error) => error?.status === 503 || error?.statusCode === 503 || /\b503\b/.test(text(error?.message));
var UNAVAILABLE_MESSAGE = "Team Skills is temporarily unavailable.";
var failureText = (error) => isUnavailable(error) ? UNAVAILABLE_MESSAGE : text(error?.message || error);
var STALE_CONTROL_MESSAGE = "This control is no longer available. Run /wisdom share <skill> again.";
var INSTALL_STALE_MESSAGE = "This suggestion is no longer available. Find it on the Team Skills page.";
var CHOICE_FAILED = "Couldn't complete that. Please try again.";
var staleError = (message = "This review is no longer current.") => Object.assign(new Error(message), { stale: true });
function ReadFailure({ error, onRetry, title }) {
  return jsxs7("div", { className: "space-y-3", children: [
    jsx7(EmptyState2, { title, description: failureText(error) }),
    onRetry && !isAuthError(error) ? jsx7(Button6, { onClick: onRetry, type: "button", variant: "secondary", children: "Retry" }) : null
  ] });
}
var slashDialog = {
  hosts: [],
  listeners: /* @__PURE__ */ new Set(),
  revision: 0,
  value: null,
  emit() {
    this.revision += 1;
    for (const listener of this.listeners) listener();
  },
  open(value) {
    this.value = value;
    this.emit();
  },
  close(id) {
    if (id == null || this.value?.id === id) {
      this.value = null;
      this.emit();
    }
  },
  subscribe(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  },
  snapshot() {
    return this.revision;
  }
};
function parseWisdomDiscovery(value) {
  const match = text(value).trim().match(/^\/wisdom(?:\s+(.*))?$/i);
  if (!match) return null;
  const args = text(match[1]).trim();
  if (!args) return { query: "", skillId: null };
  if (/^list$/i.test(args)) return { query: "", skillId: null };
  const browse = args.match(/^browse(?:\s+(.+))?$/i);
  if (browse && !text(browse[1]).trim().startsWith("--")) return { query: text(browse[1]).trim(), skillId: null };
  const show = args.match(/^show\s+(\S+)$/i);
  if (show) return { query: "", skillId: show[1] };
  return null;
}
function captureDialogOrigin() {
  const owner = host3.state.focusedSessionOwner?.get?.() || null;
  const active = {
    connectionId: text(host3.state.connectionId?.get?.()),
    profile: text(host3.state.profile?.get?.() || "default")
  };
  const origin = {
    connectionId: text(owner?.connectionId),
    profile: text(owner?.profile),
    runtimeSessionId: host3.state.focusedSessionId?.get?.() ?? null,
    storedSessionId: host3.state.focusedStoredSessionId?.get?.() ?? null
  };
  const routable = Boolean(origin.connectionId && origin.profile && origin.connectionId === active.connectionId && origin.profile === active.profile);
  return { active, origin, routable };
}
function dialogOriginIsCurrent(origin) {
  const owner = host3.state.focusedSessionOwner?.get?.();
  return host3.state.gateway?.get?.() === "open" && text(host3.state.connectionId?.get?.()) === origin.connectionId && text(host3.state.profile?.get?.() || "default") === origin.profile && text(owner?.connectionId) === origin.connectionId && text(owner?.profile) === origin.profile && (host3.state.focusedSessionId?.get?.() ?? null) === origin.runtimeSessionId && (host3.state.focusedStoredSessionId?.get?.() ?? null) === origin.storedSessionId;
}
function Section({ children, description, title }) {
  return jsxs7("section", { className: "space-y-3", children: [
    jsxs7("div", { className: "space-y-1", children: [
      jsx7("h2", { className: "text-sm font-semibold text-(--ui-text-primary)", children: title }),
      description ? jsx7("p", { className: "text-xs leading-5 text-(--ui-text-tertiary)", children: description }) : null
    ] }),
    children
  ] });
}
function KeyValue({ mono = false, name, value }) {
  if (value == null || value === "") return null;
  return jsxs7("div", { className: "grid grid-cols-[9rem_minmax(0,1fr)] gap-2 text-xs", children: [
    jsx7("span", { className: "text-(--ui-text-quaternary)", children: name }),
    jsx7("span", { className: `${mono ? "break-all font-mono " : ""}text-(--ui-text-secondary)`, children: text(value) })
  ] });
}
function StringList({ empty = "None", items }) {
  const values = Array.isArray(items) ? items : [];
  return values.length ? jsx7("ul", { className: "list-disc space-y-1 pl-5 text-xs text-(--ui-text-secondary)", children: values.map(
    (item, index) => jsx7("li", { children: typeof item === "string" ? item : text(item?.summary || item?.message || item?.path || "Unspecified finding") }, `${index}-${text(item?.path || item)}`)
  ) }) : jsx7("p", { className: "text-xs text-(--ui-text-quaternary)", children: empty });
}
function FindingList({ empty = "No findings reported.", items }) {
  const values = Array.isArray(items) ? items : [];
  return values.length ? jsx7("ul", { className: "list-disc space-y-1 pl-5 text-xs text-(--ui-text-secondary)", children: values.map((item, index) => {
    if (!isObject(item)) return jsx7("li", { children: text(item) }, `${index}-${text(item)}`);
    const path = item.path || item.file;
    const provenance = [item.severity, item.category, path && `${path}${item.line ? `:${item.line}` : ""}`].filter(Boolean).join(" \xB7 ");
    const message = text(item.message || item.summary || item.detail || item.description || "Unspecified finding");
    return jsx7("li", { children: provenance ? `${provenance} \u2014 ${message}` : message }, `${index}-${text(item.path || message)}`);
  }) }) : jsx7("p", { className: "text-xs text-(--ui-text-quaternary)", children: empty });
}
function BoundedFindings({ items }) {
  const findings = Array.isArray(items) ? items : [];
  const counts = findings.reduce((totals, finding) => {
    const level = String(finding?.severity || "unspecified").toLowerCase();
    totals[level] = (totals[level] || 0) + 1;
    return totals;
  }, {});
  return jsxs7("div", { className: "space-y-1", children: [
    jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: `${findings.length} findings: ${Object.entries(counts).map(([level, count2]) => `${count2} ${level}`).join(", ")}` }),
    jsx7(FindingList, { items: findings.slice(0, 3) }),
    findings.length > 3 ? jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", children: "Showing the first three findings." }) : null
  ] });
}
function CheckSummary({ check, title, authority = "Check", compact = false }) {
  const value = isObject(check) ? check : null;
  const decision = value?.upload_allowed ?? value?.allowed ?? value?.passed ?? null;
  const status = decision === true ? "passed" : decision === false ? "blocked" : text(value?.status || value?.verdict || value?.state || "unavailable");
  const findings = Array.isArray(value?.findings) ? value.findings : [];
  return jsxs7("section", { className: "space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3", children: [
    jsxs7("div", { className: "flex flex-wrap items-center justify-between gap-2", children: [
      jsx7("h4", { className: "text-xs font-semibold", children: title }),
      jsx7(Badge4, { children: `${authority}: ${status}` })
    ] }),
    jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: value?.summary || value?.verdict || value?.state || (value ? "No summary supplied." : "The service did not supply this check.") }),
    findings.length ? jsx7(compact ? BoundedFindings : FindingList, { items: findings }) : null
  ] });
}
function Compatibility({ value }) {
  if (!isObject(value)) {
    return jsx7(CheckSummary, { title: "Compatibility", check: null, authority: "Local evaluation" });
  }
  return jsxs7("section", { className: "space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3", children: [
    jsxs7("div", { className: "flex flex-wrap items-center justify-between gap-2", children: [
      jsx7("h4", { className: "text-xs font-semibold", children: "Compatibility" }),
      jsx7(Badge4, { children: value.outcome || "unavailable" })
    ] }),
    jsx7(KeyValue, { name: "Works with", value: Array.isArray(value.satisfied) ? value.satisfied.join(", ") || "No checks reported" : "Unavailable" }),
    jsxs7("div", { children: [jsx7("div", { className: "text-xs text-(--ui-text-quaternary)", children: "Limitations" }), jsx7(StringList, { items: value.limitations, empty: "No limitations reported." })] }),
    jsxs7("div", { children: [jsx7("div", { className: "text-xs text-(--ui-text-quaternary)", children: "Setup needing your attention" }), jsx7(StringList, { items: value.setup_actions, empty: "No additional setup reported." })] }),
    jsxs7("div", { children: [jsx7("div", { className: "text-xs text-(--ui-text-quaternary)", children: "What prevents installation" }), jsx7(StringList, { items: value.blocked, empty: "Nothing reported." })] }),
    ...Array.isArray(value.notes) && value.notes.length ? [jsxs7("div", { children: [jsx7("div", { className: "text-xs text-(--ui-text-quaternary)", children: "Notes" }), jsx7(StringList, { items: value.notes, empty: "" })] })] : []
  ] });
}
function FileManifest({ files, showContent }) {
  const values = Array.isArray(files) ? files : [];
  return jsx7("ul", { className: "space-y-2", children: values.map(
    (file, index) => jsxs7("li", { className: "space-y-1 rounded-[4px] border border-(--ui-stroke-secondary) p-2 text-xs", children: [
      jsx7("div", { className: "break-all font-mono", children: file?.path || file?.name || `file ${index + 1}` }),
      jsx7(KeyValue, { name: "size", value: Number.isInteger(file?.size) ? `${file.size} bytes` : null }),
      showContent ? file?.content_utf8 != null ? jsx7("pre", { className: "max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-[4px] border border-(--ui-stroke-secondary) p-2 text-xs", children: file.content_utf8 }) : typeof file?.content_base64 === "string" ? jsxs7("div", { className: "space-y-1", children: [
        jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: "Opaque exact bytes are retained as inert base64; active preview is disabled." }),
        jsx7("a", { className: "text-xs text-(--ui-accent)", download: text(file.path).split("/").at(-1) || "opaque.bin", href: `data:application/octet-stream;base64,${file.content_base64}`, children: "Export exact opaque bytes" })
      ] }) : jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: "Full file content unavailable \u2014 confirmation is blocked." }) : null
    ] }, file?.path || file?.name || index)
  ) });
}
function saveReadyFile(file) {
  const value = { path: text(file?.path), ...file?.mode === "exec" ? { mode: "exec" } : {} };
  if (typeof file?.content_utf8 === "string") return { ...value, content_utf8: file.content_utf8 };
  return { ...value, content_base64: text(file?.content_base64) };
}
function draftFields({ author_description, files, expected_hashes }) {
  return { author_description, files: files.map(saveReadyFile), expected_hashes };
}
function dataHref(value) {
  return `data:application/json;charset=utf-8,${encodeURIComponent(JSON.stringify(value, null, 2))}`;
}
function PreparedEditor({ draftId, draftName, editor, onChange, onSave, saving }) {
  const updateFile = (index, changes) => onChange({
    ...editor,
    files: editor.files.map((file, position) => position === index ? { ...file, ...changes } : file)
  });
  const removeFile = (index) => onChange({ ...editor, files: editor.files.filter((_file, position) => position !== index) });
  const exportName = `wisdom-${text(draftName).replace(/[^a-zA-Z0-9._-]+/g, "-")}.json`;
  const exportPayload = { draft_id: draftId, ...draftFields(editor) };
  return jsxs7("section", { className: "space-y-3", children: [
    jsx7("h4", { className: "text-xs font-semibold", children: "Edit complete private draft" }),
    jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", children: "Saving replaces the complete draft file set. Rename paths directly, remove files deliberately, and add text files below. Opaque bytes remain inert base64 and can be exported exactly." }),
    jsxs7("label", { className: "block space-y-1 text-xs", children: [
      jsx7("span", { className: "block text-(--ui-text-quaternary)", children: "Author description" }),
      jsx7(Textarea2, { "aria-label": "Author description", className: "min-h-20 w-full", onChange: (event) => onChange({ ...editor, author_description: event.target.value }), value: editor.author_description })
    ] }),
    jsx7("a", { className: "text-xs text-(--ui-accent)", download: exportName, href: dataHref(exportPayload), children: "Export complete save-ready draft JSON" }),
    jsx7("ul", { className: "space-y-3", children: editor.files.map((file, index) => {
      const originalPath = file._label || file.path || "new file";
      const opaque = typeof file.content_utf8 !== "string";
      return jsxs7("li", { className: "space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3", children: [
        jsx7(Input, { "aria-label": `Path for ${originalPath}`, onChange: (event) => updateFile(index, { path: event.target.value }), value: file.path }),
        opaque ? jsxs7("div", { className: "space-y-1", children: [
          jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: `Opaque bytes (${text(file.content_base64).length} base64 characters); active preview is disabled.` }),
          jsx7("a", { className: "text-xs text-(--ui-accent)", download: text(file.path).split("/").at(-1) || "opaque.bin", href: `data:application/octet-stream;base64,${text(file.content_base64)}`, children: "Export exact opaque bytes" })
        ] }) : jsx7(Textarea2, { "aria-label": `Content for ${originalPath}`, className: "min-h-32 w-full font-mono text-xs", onChange: (event) => updateFile(index, { content_utf8: event.target.value }), value: file.content_utf8 }),
        jsxs7("div", { className: "flex flex-wrap items-center gap-2", children: [
          jsxs7("label", { className: "flex items-center gap-2 text-xs", children: [
            jsx7(Checkbox, { "aria-label": `Executable ${originalPath}`, checked: file.mode === "exec", onCheckedChange: (value) => updateFile(index, { mode: value === true ? "exec" : "file" }) }),
            "Executable intent"
          ] }),
          jsx7(Button6, { onClick: () => removeFile(index), size: "sm", type: "button", variant: "secondary", children: `Remove ${originalPath}` })
        ] })
      ] }, `${index}-${originalPath}`);
    }) }),
    jsxs7("div", { className: "flex flex-wrap gap-2", children: [
      jsx7(Button6, { onClick: () => onChange({ ...editor, files: [...editor.files, { _label: "new file", path: "", mode: "file", content_utf8: "" }] }), size: "sm", type: "button", variant: "secondary", children: "Add text file" }),
      jsx7(Button6, { disabled: saving || !editor.author_description.trim() || editor.files.some((file) => !text(file.path).trim()), loading: saving, onClick: onSave, size: "sm", type: "button", children: "Save and re-review" })
    ] })
  ] });
}
function scanGuard(value) {
  const scan = isObject(value?.local_scan) ? value.local_scan : value;
  return isObject(scan?.guard) ? scan.guard : scan;
}
function hasReviewableWarnings(value) {
  return value?.security_check?.local_status === "warning_required" || scanGuard(value)?.allowed === false;
}
function safeWarningFindings(value) {
  const findings = scanGuard(value)?.findings;
  return Array.isArray(findings) ? findings.filter((item) => isObject(item) && ["severity", "category", "path", "file", "line", "message", "summary", "detail", "description", "pattern_id"].some((key) => item[key] != null && item[key] !== "")) : [];
}
function warningIdentity(value) {
  return JSON.stringify(safeWarningFindings(value).map((item) => ({
    severity: text(item.severity),
    category: text(item.category),
    path: text(item.path),
    line: Number.isInteger(item.line) ? item.line : null,
    message: text(item.message),
    summary: text(item.summary),
    detail: text(item.detail),
    file: text(item.file),
    description: text(item.description),
    pattern_id: text(item.pattern_id)
  })));
}
var draftReview = (client, viewId, draftId, hashes) => client.rest(`/drafts/${encodeURIComponent(draftId)}/review`, {
  method: "POST",
  body: requestBody(viewId, { reviewed_hashes: hashes })
});
async function inspectDraft(client, viewId, draftId) {
  const inspected = await client.rest(`/drafts/${encodeURIComponent(draftId)}?view_id=${encodeURIComponent(viewId)}`);
  const reviewed = await draftReview(client, viewId, draftId, inspected.expected_hashes);
  return { inspected, reviewed };
}
var confirmPublication = (client, viewId, receipt) => client.rest("/publication/confirm", { method: "POST", body: requestBody(viewId, { receipt }) });
async function sharingReview(client, viewId, draft, { warningAccepted = false, stopAtWarnings = false, category = "" } = {}) {
  const { inspected, reviewed: localReview } = await inspectDraft(client, viewId, draft.draft_id);
  const warnings = hasReviewableWarnings(localReview);
  if (warnings && stopAtWarnings) return {
    ...localReview,
    files: inspected.files,
    hashes: inspected.expected_hashes,
    author_description: inspected.author_description,
    name: label(draft),
    warnings: true
  };
  if (warnings && !safeWarningFindings(localReview).length) {
    throw new Error("Draft kept: scanner warning details are unavailable; acknowledgement is blocked.");
  }
  if (warnings && !warningAccepted) {
    throw new Error("Acknowledge the displayed scanner warnings for this exact package before continuing.");
  }
  const reviewed = await client.rest("/publication/review", {
    method: "POST",
    body: requestBody(viewId, {
      draft_id: draft.draft_id,
      accept_warnings: warnings && warningAccepted,
      ...category.trim() ? { category: category.trim() } : {}
    })
  });
  if (warnings && warningIdentity(localReview) !== warningIdentity(reviewed)) {
    throw new Error("The scanner findings changed during review. Inspect and acknowledge the updated exact warnings.");
  }
  const expected = inspected?.expected_hashes;
  if (!isObject(expected) || !isObject(reviewed?.hashes) || !["content", "author_description", "package_manifest"].every((key) => expected[key] === reviewed.hashes[key])) {
    throw new Error("Prepared bytes changed between inspection and publication review.");
  }
  return {
    ...reviewed,
    name: label(draft),
    author_description: inspected.author_description,
    drafted_description: inspected.author_description,
    files: inspected.files,
    operation: "publication"
  };
}
function sharedMessage(result, name) {
  if (name === "Name unavailable" || result?.state !== "done" || !["published", "pending_moderation"].includes(result?.publication_state) || result?.managed_enrollment?.state === "not_linked") return null;
  return result.publication_state === "published" ? `\u2705 ${name} shared` : `${name} submitted for team review`;
}
function reviewProblems(review, kind, acknowledgements = {}, preview = false) {
  const problems = [];
  if (!isObject(review)) return ["Review response is missing."];
  if (kind === "uninstall") {
    if (!text(review.review_id)) problems.push("This removal review has expired. Start again.");
    if (!isObject(review.installation) || !text(review.installation.skill_id) || review.installation.skill_id !== review.requestedId) problems.push("Your installed copy could not be checked. Try again.");
    return problems;
  }
  if (!preview && !text(review.receipt)) problems.push("This review has expired. Start again.");
  if (kind === "publication") {
    if (!text(review.draft_id)) problems.push("This draft is unavailable. Open it again.");
    if (!isObject(review.hashes) || !["content", "author_description", "package_manifest"].every((key) => text(review.hashes[key]))) {
      problems.push("The skill changed or could not be checked. Review it again.");
    }
    if (!text(review.drafted_description || review.description || review.author_description)) problems.push("Add a description before sharing.");
    if (!Array.isArray(review.files) || !review.files.length || review.files.some((file) => !text(file?.path) || typeof file?.content_utf8 !== "string" && typeof file?.content_base64 !== "string")) {
      problems.push("Some files could not be reviewed. Open the draft again.");
    }
    if (!isObject(review.local_scan)) problems.push("Safety check is unavailable. Try again.");
    if (!isObject(review.professionalism_check)) problems.push("Sharing check is unavailable. Try again.");
    const uploadAllowed = review.security_check?.upload_allowed === true;
    const warningAllowed = review.security_check?.local_status === "warning_required" && (preview || review.warning_acceptance?.accepted === true);
    if (!uploadAllowed && !warningAllowed) problems.push("This skill is not cleared for sharing.");
    if (!preview && (!["open", "moderated", "managed"].includes(review.publication_mode) || !text(review.policy_version))) problems.push("Sharing is unavailable right now. Try again later.");
    return problems;
  }
  if (!text(review.skill_id) || !isPositiveInt(review.version) || review.requestedId && review.skill_id !== review.requestedId) {
    problems.push("This skill version is unavailable. Open it again.");
  }
  if (!text(review.content_hash || review.hashes?.content) || !text(review.manifest_hash || review.hashes?.manifest)) problems.push("The skill could not be checked. Review it again.");
  if (!Array.isArray(review.files) || !review.files.length || review.files.some((file) => !text(file?.path) || !text(file?.hash))) problems.push("Some files could not be reviewed. Try again.");
  if (!isObject(review.compatibility) || !text(review.compatibility.outcome)) problems.push("We could not check whether this skill will work here.");
  if (!isObject(review.local_scan) || !Object.hasOwn(review.local_scan, "allowed")) problems.push("Safety check is unavailable. Try again.");
  if (!isObject(review.server_checks)) problems.push("Team checks are unavailable. Try again.");
  if (!isObject(review.policy)) problems.push("This review is unavailable. Try again.");
  const warningAccepted = review.policy?.warning_acceptance?.accepted === true || review.policy?.accepted_warnings === true;
  const partialAccepted = review.policy?.accepted_partial === true || acknowledgements.partial === true;
  if (review.policy?.scan_requires_confirmation === true && !warningAccepted) problems.push("Review and acknowledge the warnings to continue.");
  if (review.policy?.compatibility_requires_confirmation === true && !partialAccepted) problems.push("Review what may not work or need setup to continue.");
  if (review.allowed !== true) problems.push("This action cannot continue right now.");
  const action = kind === "update" ? "confirm_update" : "confirm_install";
  if (!Array.isArray(review.permitted_actions) || !review.permitted_actions.includes(action)) problems.push("This action is not available for this review.");
  if (kind === "update") {
    const unknownLocal = review.from_version === null && review.local_baseline === "unknown" && review.previous_installation?.version === null && review.previous_installation?.target_provenance?.kind === "local_source" && review.authorization?.kind === "manual_receipt" && review.preservation?.action === "preserve_unmanaged_copy" && review.policy?.accepted_modified_preservation === true;
    if (!isPositiveInt(review.from_version) && !unknownLocal || !isObject(review.previous_installation)) problems.push("Your installed copy could not be checked. Try again.");
    if (!Array.isArray(review.sensitive_expansion) || !isObject(review.preservation) || !isObject(review.authorization)) problems.push("We could not check how your local changes will be protected.");
    if (review.sensitive_expansion?.length && review.policy?.accepted_sensitive !== true) problems.push("Review and acknowledge the new access this update needs.");
  }
  return problems;
}
function reviewContinuation(kind) {
  return ["publication", "update", "install"].includes(kind) ? "the Team Skills review" : null;
}
function ReviewAcknowledgements({ busy, kind, onChange, onReview, review, value }) {
  const scanRequired = review?.policy?.scan_requires_confirmation === true && review?.policy?.warning_acceptance?.accepted !== true && review?.policy?.accepted_warnings !== true;
  const partialRequired = review?.policy?.compatibility_requires_confirmation === true && review?.policy?.accepted_partial !== true;
  const sensitiveRequired = kind === "update" && review?.sensitive_expansion?.length > 0 && review?.policy?.accepted_sensitive !== true;
  if (!scanRequired && !partialRequired && !sensitiveRequired) return null;
  const findings = safeWarningFindings(review);
  const requiresReReview = scanRequired || sensitiveRequired || kind === "update" && partialRequired;
  const ready = (!scanRequired || findings.length > 0 && value.warnings) && (!partialRequired || value.partial) && (!sensitiveRequired || value.sensitive);
  return jsxs7("section", { className: "space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3", children: [
    jsx7("h4", { className: "text-xs font-semibold", children: "Before you continue" }),
    scanRequired ? jsxs7("div", { className: "space-y-2", children: [
      findings.length ? jsx7(FindingList, { items: findings }) : jsx7("p", { children: "Warnings are unavailable. Try again later." }),
      jsxs7("label", { className: "flex items-start gap-2 text-xs", children: [
        jsx7(Checkbox, { "aria-label": `Acknowledge ${kind} scanner warnings`, checked: value.warnings, disabled: findings.length === 0, onCheckedChange: (checked) => onChange({ ...value, warnings: checked === true }) }),
        "I have read these warnings."
      ] })
    ] }) : null,
    partialRequired ? jsxs7("label", { className: "flex items-start gap-2 text-xs", children: [
      jsx7(Checkbox, { "aria-label": `Accept ${kind} partial compatibility`, checked: value.partial, onCheckedChange: (checked) => onChange({ ...value, partial: checked === true }) }),
      review?.setup_commands?.length ? "I understand what may not work; setup will ask separately." : "I understand what may not work or need more setup."
    ] }) : null,
    sensitiveRequired ? jsxs7("label", { className: "flex items-start gap-2 text-xs", children: [
      jsx7(Checkbox, { "aria-label": "Accept update sensitive capability expansion", checked: value.sensitive, onCheckedChange: (checked) => onChange({ ...value, sensitive: checked === true }) }),
      "I understand the new access this update needs."
    ] }) : null,
    requiresReReview ? jsx7(Button6, { disabled: busy || !ready, loading: busy, onClick: onReview, size: "sm", type: "button", children: "Continue review" }) : null
  ] });
}
function ReviewPanel({ acknowledgements, busy, cancelLabel, kind, onCancel, onConfirm, review }) {
  const problems = reviewProblems(review, kind, acknowledgements);
  const continuation = reviewContinuation(kind);
  const warnings = [
    ...Array.isArray(review?.compatibility?.limitations) ? review.compatibility.limitations : [],
    ...Array.isArray(review?.compatibility?.blocked) ? review.compatibility.blocked : [],
    ...Array.isArray(review?.compatibility?.setup_actions) ? review.compatibility.setup_actions : [],
    ...Array.isArray(review?.sensitive_expansion) ? review.sensitive_expansion : []
  ];
  const isPublication = kind === "publication";
  return jsxs7("aside", { "aria-label": "Exact action review", className: "space-y-4 rounded-[4px] border border-(--ui-stroke-secondary) p-4", children: [
    jsxs7("div", { className: "flex flex-wrap items-center justify-between gap-2", children: [
      jsx7("h3", { className: "text-sm font-semibold", children: `${{ install: "Install", update: "Update", uninstall: "Remove", publication: "Share" }[kind]} review` }),
      jsx7(Badge4, { children: problems.length ? "confirmation blocked" : "ready to confirm" })
    ] }),
    jsx7(KeyValue, { name: "skill", value: label(review) }),
    jsx7(KeyValue, { name: "agent", value: review.request?.agent?.name }),
    jsx7(KeyValue, { name: "version", value: review?.version }),
    jsx7(KeyValue, { name: "from version", value: review?.from_version ?? (kind === "update" && review?.local_baseline === "unknown" ? "Local copy (published version unknown)" : void 0) }),
    jsx7(KeyValue, { name: "files", value: Array.isArray(review?.files) ? review.files.length : null }),
    isPublication ? jsx7(KeyValue, { name: "author copy", value: review?.drafted_description || review?.description || review?.author_description }) : null,
    isPublication ? jsx7(KeyValue, { name: "copy source", value: review?.copy_provenance_line }) : null,
    isPublication ? jsx7(KeyValue, { name: "Shared category", value: review?.category || "None" }) : null,
    isPublication ? jsx7(KeyValue, { name: "Gateway outcome", value: review?.publication_mode === "moderated" ? "Moderated: confirmation submits for team moderation" : review?.publication_mode === "open" ? "Open: confirmation may publish directly" : review?.publication_mode === "managed" ? "Managed: confirmation follows organization-managed Gateway handling" : "Unavailable" }) : null,
    warnings.length ? jsxs7("section", { className: "space-y-1 rounded-[4px] border border-(--ui-stroke-secondary) p-3", children: [
      jsx7("h4", { className: "text-xs font-semibold", children: "Material warnings and required follow-up" }),
      jsx7(StringList, { items: kind === "install" ? warnings.slice(0, 3) : warnings }),
      kind === "install" && warnings.length > 3 ? jsx7("p", { className: "text-xs", children: `Showing three of ${warnings.length} notes.` }) : null
    ] }) : null,
    ["install", "update"].includes(kind) && review?.setup_commands?.length ? jsxs7("section", { className: "space-y-1", children: [
      jsx7("h4", { className: "text-xs font-semibold", children: "Setup commands (run only after separate permission)" }),
      jsx7("pre", { className: "whitespace-pre-wrap break-all text-xs", children: review.setup_commands.map((command) => JSON.stringify(command)).join("\n") })
    ] }) : null,
    kind === "uninstall" ? jsxs7("section", { className: "space-y-1", children: [
      jsx7("h4", { className: "text-xs font-semibold", children: "Installed copy to remove" }),
      jsx7(KeyValue, { name: "skill", value: label(review?.installation) }),
      jsx7(KeyValue, { name: "version", value: review?.installation?.version }),
      review?.installation?.modified === true ? jsx7("p", { children: "This copy has local edits." }) : null,
      review?.installation?.removed_outside_wisdom === true ? jsx7("p", { className: "text-xs", children: "Already removed from this computer. Remove takes it off your installed skills." }) : null
    ] }) : null,
    kind === "install" || kind === "update" ? jsx7(Compatibility, { value: review?.compatibility }) : null,
    kind === "install" || kind === "update" ? jsx7(CheckSummary, { title: "Local scanner", check: review?.local_scan, authority: "Local scan", compact: kind === "install" }) : null,
    kind === "install" || kind === "update" ? jsx7(CheckSummary, { title: "Server security", check: review?.server_checks?.security_check || review?.server_checks?.scan, authority: "Server", compact: kind === "install" }) : null,
    kind === "install" || kind === "update" ? jsx7(CheckSummary, { title: "Server professionalism", check: review?.server_checks?.professionalism_check, authority: "Server", compact: kind === "install" }) : null,
    isPublication ? jsx7(CheckSummary, { title: "Local package scanner", check: review?.local_scan, authority: "Local scan" }) : null,
    isPublication ? jsx7(CheckSummary, { title: "Local security and upload gate", check: review?.security_check, authority: "Local security" }) : null,
    isPublication ? jsx7(CheckSummary, { title: "Professionalism review", check: review?.professionalism_check, authority: "Assessment" }) : null,
    isPublication && isObject(review?.server_checks) ? jsx7(CheckSummary, { title: "Gateway security scan", check: review.server_checks.security_check || review.server_checks.scan, authority: "Gateway" }) : null,
    kind === "update" ? jsxs7("section", { className: "space-y-2", children: [
      jsx7("h4", { className: "text-xs font-semibold", children: "Local changes" }),
      jsx7("p", { className: "text-xs", children: review?.modified ? review?.preservation?.action === "preserve_unmanaged_copy" ? "Your edited copy will be kept in the Hermes skill archive before updating." : "Local edits detected. Check how they will be protected before updating." : "No local edits reported." }),
      review?.preservation?.destination ? jsx7(KeyValue, { name: "saved copy", value: review.preservation.destination }) : null,
      jsx7(StringList, { items: review?.sensitive_expansion, empty: "No sensitive expansion reported." })
    ] }) : null,
    kind === "install" || kind === "uninstall" ? null : jsxs7("details", { children: [
      jsx7("summary", { className: "cursor-pointer text-xs font-semibold", children: "Reviewed files" }),
      jsxs7("div", { className: "mt-3 space-y-3", children: [
        jsx7(FileManifest, { files: review?.files, showContent: isPublication })
      ] })
    ] }),
    review?.notice ? jsx7("p", { className: "text-xs leading-5 text-(--ui-text-tertiary)", children: review.notice }) : null,
    problems.length ? jsxs7("section", { className: "space-y-1", children: [
      jsx7("h4", { className: "text-xs font-semibold", children: "Cannot confirm this review" }),
      jsx7(StringList, { items: problems }),
      continuation ? jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", children: `Keep this review unconfirmed. Continue with ${continuation} to inspect what needs attention.` }) : null
    ] }) : null,
    jsxs7("div", { className: "flex justify-end gap-2", children: [
      jsx7(Button6, { disabled: busy, onClick: onCancel, size: "sm", type: "button", variant: "secondary", children: cancelLabel || (isPublication ? "Keep draft; do not share" : "Cancel") }),
      jsx7(Button6, { disabled: busy || problems.length > 0, loading: busy, onClick: onConfirm, size: "sm", type: "button", children: { publication: "Share", uninstall: "Remove", install: "Install", update: "Update" }[kind] })
    ] })
  ] });
}
function completedOperation(kind, result) {
  const key = { install: "installed", update: "updated", uninstall: "uninstalled" }[kind.toLowerCase()];
  return Boolean(key) && result?.[key] === true && result.pending !== true && result.rejected !== true && !result.error && [void 0, null, "completed", "done", "inactive"].includes(result.state);
}
function needsSetup(result) {
  return result.setup && result.setup.state !== "passed" || result.setup_required === true && result.ready_to_use !== true;
}
function operationSucceeded(kind, result, name) {
  return typeof name === "string" && name.trim().length > 0 && name !== "Name unavailable" && completedOperation(kind, result) && (kind === "uninstall" || !needsSetup(result));
}
function pendingSetup({ operation, receipt, setup_commands, skill_id }, name, viewId) {
  if (operation === "uninstall" || !Array.isArray(setup_commands) || !setup_commands.length) return null;
  return { commands: setup_commands, name, operation, receipt, skill_id, view_id: viewId };
}
function OperationOutcome({ kind, result }) {
  if (!result) return null;
  const subject = label(result);
  const setupIncomplete = (kind === "Install" || kind === "Update") && completedOperation(kind, result) && needsSetup(result);
  const setupRan = setupIncomplete && result.setup?.state === "passed" && result.setup_execution_authorized === true;
  const setupStopped = result.setup?.state && result.setup.state !== "passed";
  let setupDetail = "Setup is required; readiness has not been verified. Check setup status before use.";
  if (kind === "Update") setupDetail = "This version needs setup; readiness has not been verified. Check setup status before use.";
  if (setupStopped) setupDetail = `Setup ${text(result.setup.state)}${result.setup.step ? ` at step ${result.setup.step}` : ""}. Check its status before trying again.`;
  const shareUnlinked = kind === "Publication" && result.state === "done" && result.publication_state === "published" && result.managed_enrollment?.state === "not_linked";
  return jsxs7("section", { "aria-live": "polite", className: "mt-3 space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3", children: [
    jsx7("h3", { className: "text-xs font-semibold", children: setupRan ? `\u2705 ${subject} ${kind === "Update" ? "updated" : "installed"}` : setupIncomplete ? `${subject}: files ${kind === "Update" ? "updated" : "installed"}; setup incomplete` : `${kind} requires attention for ${subject}` }),
    jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: setupRan ? "Setup ran successfully. Have your agent confirm the skill is ready before using it." : setupIncomplete ? setupDetail : shareUnlinked ? "Shared successfully, but local updates are not linked yet. See details for recovery." : "The service did not report a completed result. Check current status before deciding what to do next." }),
    setupRan ? null : jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", children: "Check its status before trying again. This action will not retry automatically." }),
    kind === "Publication" && result.phase?.endsWith("_unknown") && /^[a-zA-Z0-9][a-zA-Z0-9_-]+$/.test(result.operation_id || "") ? jsxs7("p", { className: "text-xs", children: [
      "Reopening may finish publishing the original version. In the same profile, run: ",
      jsx7("code", { children: `hermes wisdom publication reopen ${result.operation_id}` })
    ] }) : null,
    jsxs7("details", { children: [
      jsx7("summary", { className: "cursor-pointer text-xs text-(--ui-text-tertiary)", children: "Technical details" }),
      jsxs7("div", { className: "mt-2 space-y-1", children: [
        jsx7(KeyValue, { name: "operation", value: result.operation_id, mono: true }),
        jsx7(KeyValue, { name: "state", value: result.state || (result.pending ? "pending" : result.rejected ? "rejected" : "unknown") }),
        jsx7(KeyValue, { name: "phase", value: result.phase }),
        jsx7(KeyValue, { name: "detail", value: result.detail || result.error }),
        jsx7(KeyValue, { name: "retry safe", value: result.retry_safe })
      ] })
    ] })
  ] });
}
function SetupPermission({ pending, busy, onDefer, onRun }) {
  if (!pending) return null;
  return jsxs7("section", { "aria-label": "Setup permission", className: "space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-4", children: [
    jsx7("h3", { className: "text-sm font-semibold", children: `Setup needed for ${pending.name}` }),
    jsx7("p", { className: "text-xs", children: `The files are ${pending.operation === "update" ? "updated" : "installed"}, but this skill is not ready yet. Hermes will run these commands ${pending.agent ? "for " + pending.agent.name : "on this computer"} if you choose Run setup:` }),
    jsx7("pre", { className: "whitespace-pre-wrap break-all text-xs", children: pending.commands.join("\n") }),
    pending.interrupted && jsx7("p", { className: "text-xs", children: "Other agent changes stopped here. After setup, review agent access again to finish them." }),
    jsx7("p", { className: "text-xs", children: `Run setup now? Not now leaves the files ${pending.operation === "update" ? "updated" : "installed"} without running the commands.` }),
    jsxs7("div", { className: "flex justify-end gap-2", children: [
      jsx7(Button6, { disabled: busy, onClick: onDefer, size: "sm", type: "button", variant: "secondary", children: "Not now" }),
      jsx7(Button6, { disabled: busy, loading: busy, onClick: onRun, size: "sm", type: "button", children: "Run setup" })
    ] })
  ] });
}
function lifecycleFor(identity, gateway, manualGeneration, tracker) {
  const signature = `${identity.connectionId}\0${identity.profile}`;
  if (tracker.signature !== signature || tracker.gateway !== gateway || tracker.manualGeneration !== manualGeneration) {
    tracker.signature = signature;
    tracker.gateway = gateway;
    tracker.manualGeneration = manualGeneration;
    tracker.generation += 1;
  }
  return {
    ...identity,
    generation: tracker.generation,
    key: `${identity.connectionId}:${identity.profile}:${tracker.generation}`
  };
}
function useCurrentMutation(client, lifecycle, operation, onSuccess, failureMessage, onFailure) {
  const currentRef = useRef4(lifecycle);
  const activeRef = useRef4(false);
  const mountedRef = useRef4(true);
  currentRef.current = lifecycle;
  useEffect4(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  const isCurrent = (token) => mountedRef.current && client.active() && token.mounted() && currentRef.current.key === token.key && (client.owner?.connectionId ?? host3.state.connectionId.get()) === token.connectionId && (client.owner?.profile ?? host3.state.profile.get()) === token.profile;
  return useMutation({
    retry: false,
    mutationFn: async (variables) => {
      const token = lifecycle;
      if (!isCurrent(token)) throw staleError();
      if (activeRef.current) throw staleError("This action is already in progress.");
      activeRef.current = true;
      try {
        const result = await operation(variables, token, isCurrent);
        if (!isCurrent(token)) throw staleError();
        return { result, token };
      } finally {
        activeRef.current = false;
      }
    },
    onSuccess: async (payload) => {
      if (isCurrent(payload.token)) await onSuccess(payload.result, payload.token, isCurrent);
    },
    onError: (error, variables) => {
      onFailure?.(error, variables);
      if (!error?.stale && isCurrent(lifecycle)) host3.notifyError(
        isUnavailable(error) ? new Error(UNAVAILABLE_MESSAGE) : error,
        isUnavailable(error) ? UNAVAILABLE_MESSAGE : failureMessage
      );
    }
  });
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
  };
}
function catalogStatus(item) {
  const status = item?.installation_status;
  if (isObject(status) && ["installed", "not_installed", "unmanaged_local", "removed", "unavailable"].includes(status.state)) return status;
  return { state: "unavailable", text: "Installation status unavailable", installed_version: null, latest_version: versionOf(item) };
}
function catalogAction(item) {
  const status = catalogStatus(item);
  if (status.state === "not_installed" || status.state === "removed") return "install";
  if (status.state === "unmanaged_local" && isPositiveInt(status.latest_version)) return "update";
  if (status.state === "installed" && isPositiveInt(status.latest_version) && isPositiveInt(status.installed_version) && status.latest_version > status.installed_version) return "update";
  return null;
}
function describeCandidate(item) {
  const reasons = isObject(item?.local_reasons) ? item.local_reasons : {};
  if (item?.qualification === "high_usage" && Number.isInteger(reasons.consecutive_business_days)) {
    return `used on ${reasons.consecutive_business_days} consecutive business days`;
  }
  const refinements = reasons.meaningful_refinements ?? reasons.edits;
  if (item?.qualification === "refinement" && Number.isInteger(refinements) && Number.isInteger(reasons.stable_days)) {
    return `refined ${refinements} times and stable for ${reasons.stable_days} days`;
  }
  return "qualified from local use and refinement signals";
}
var EMPTY_ACK = { warnings: false, partial: false, sensitive: false };
function packageActions(client, viewId, profile) {
  const post = (path, fields) => client.rest(path, {
    method: "POST",
    body: requestBody(viewId, fields),
    ...profile ? { profile } : {}
  });
  const review = (operation, target, ack = EMPTY_ACK) => {
    if (operation === "uninstall") return post("/uninstall/review", { skill_id: target });
    if (operation === "update") return post("/update/review", {
      skill_id: target,
      preserve_modified: true,
      accept_sensitive: ack.sensitive,
      accept_partial: ack.partial,
      accept_warnings: ack.warnings
    });
    return post("/install/review", { reference: target, accept_warnings: ack.warnings });
  };
  return {
    review,
    async reReview(current, ack, reference = `${current.skill_id}@v${current.version}`) {
      const { operation, skill_id, name } = current;
      const next = await review(operation, operation === "update" ? skill_id : reference, ack);
      if (current.skill_id !== next.skill_id || current.version !== next.version || current.content_hash !== next.content_hash || current.manifest_hash !== next.manifest_hash || warningIdentity(current) !== warningIdentity(next)) {
        throw new Error("The exact package or scanner findings changed. Start a fresh review and acknowledge the new facts.");
      }
      return { ...next, operation, name, requestedId: current.requestedId, request: current.request, view_id: current.view_id };
    },
    confirm(operation, reviewed, ack = EMPTY_ACK) {
      if (operation === "uninstall") return post("/uninstall/confirm", { review_id: reviewed.review_id });
      if (operation === "update") return post("/update/confirm", { receipt: reviewed.receipt });
      return post("/install/confirm", { receipt: reviewed.receipt, accept_partial: ack.partial });
    },
    setup: (pending) => post(`/${pending.operation}/setup`, { receipt: pending.receipt })
  };
}
function needsReview(operation, review) {
  return reviewProblems(review, operation).length > 0 || operation === "install" && Boolean(review.setup_commands?.length);
}
function useSetupPermission(client, lifecycle, onResult) {
  const [pending, offer] = useState5(null);
  const clear = () => offer(null);
  const finish = (request, status) => {
    if (request && client.active()) client.outcome?.(request.operation, status, request.skill_id, request.agent?.id);
    clear();
  };
  useEffect4(() => () => offer(null), [lifecycle.key]);
  const run = useCurrentMutation(client, lifecycle, async (request) => ({
    request,
    result: await packageActions(client, request.view_id, request.agent?.scope).setup(request)
  }), ({ request, result }) => {
    finish(request, operationSucceeded(request.operation, result, request.name) ? "success" : "failure");
    onResult?.({ operation: request.operation, skill_id: request.skill_id, result: { ...result, name: request.name } });
  }, "Could not confirm setup. Check its status before trying again.", (_error, request) => finish(request, "failure"));
  return {
    pending,
    offer,
    clear,
    busy: run.isPending ? run.variables?.skill_id : null,
    controls: pending && /* @__PURE__ */ jsx8(SetupPermission, { pending, busy: run.isPending, onDefer: () => finish(pending, "cancel"), onRun: () => run.mutate(pending) })
  };
}
function usePackageReview({ client, lifecycle, viewId, refresh, open, cancelLabel }) {
  const actionsFor = (review2) => packageActions(client, review2.view_id, review2.request.agent?.scope);
  const generation = useRef4(0);
  const [review, setReview] = useState5(null);
  const [acknowledgements, setAcknowledgements] = useState5(EMPTY_ACK);
  const [outcome, setOutcome] = useState5(null);
  const [failure, setFailure] = useState5(null);
  const setup = useSetupPermission(client, lifecycle, setOutcome);
  const showReview = (value) => {
    setAcknowledgements(EMPTY_ACK);
    setOutcome(null);
    setReview(value);
  };
  const settle = async ({ reviewed, result }, token, isCurrent) => {
    const { operation, skill_id } = reviewed;
    const name = reviewed.name === "Name unavailable" ? label(result) : reviewed.name;
    const { request } = reviewed;
    if (request.generation !== generation.current) return refresh("attention");
    setReview(null);
    setOutcome(null);
    const pending = pendingSetup(reviewed, name, reviewed.view_id);
    if (pending && completedOperation(operation, result)) {
      setup.offer({ ...pending, agent: request.agent, interrupted: request.remaining.length > 0 });
      setOutcome({ operation, skill_id, result: { ...result, name, setup_required: true, ready_to_use: null } });
      open?.(skill_id);
      await refresh("setup");
    } else if (operationSucceeded(operation, result, name)) {
      client.outcome?.(operation, "success", skill_id, request.agent?.id);
      await refresh("success");
      if (!isCurrent(token) || request.generation !== generation.current) return;
      const [next, ...remaining] = request.remaining;
      if (next) return prepare.mutate({ ...next, remaining, generation: request.generation });
      const verb = { install: "installed", update: "updated", uninstall: "removed" }[operation];
      host3.notify({ kind: "success", message: request.batch ? copy.agents.saved : `\u2705 ${name} ${verb}` });
    } else {
      client.outcome?.(operation, "failure", skill_id, request.agent?.id);
      setOutcome({ operation, skill_id, result: { ...result || { state: "unknown" }, name } });
      open?.(skill_id);
      await refresh("attention");
    }
  };
  const failed = (error, value) => {
    const request = value.request ?? value;
    if (error?.stale || !client.active() || request.generation !== generation.current) return;
    client.outcome?.(request.operation, "failure", request.id, request.agent?.id);
    if (request.agent) setFailure({ agent: request.agent, reason: failureText(error) });
  };
  const prepare = useCurrentMutation(client, lifecycle, async (request, token, isCurrent) => {
    const { id, name, reference, operation, agent, version } = request;
    const current = () => isCurrent(token) && generation.current === request.generation;
    const view = agent ? await agentView(client, agent) : viewId;
    if (!current()) throw staleError();
    const actions = packageActions(client, view, agent?.scope);
    const prepared = await actions.review(operation, operation === "install" ? reference : id);
    const reviewed = { ...prepared, name: name === "Name unavailable" ? label(prepared) : name, operation, requestedId: id, request, view_id: view };
    if (!current()) throw staleError();
    if (operation === "uninstall") return { review: { ...reviewed, skill_id: id } };
    if (version !== void 0 && (!isPositiveInt(version) || reviewed.version !== version)) {
      await refresh("attention");
      throw new Error("The offered version changed. Check the latest listing and choose again.");
    }
    if (needsReview(operation, reviewed)) return { review: reviewed };
    return { reviewed, result: await actions.confirm(operation, reviewed) };
  }, (payload, token, isCurrent) => {
    if (!payload.review) return settle(payload, token, isCurrent);
    showReview(payload.review);
    open?.(payload.review.requestedId);
  }, "Could not prepare the package review", failed);
  const reReview = useCurrentMutation(
    client,
    lifecycle,
    (current) => actionsFor(current).reReview(current, acknowledgements, current.request.reference),
    (next) => {
      if (generation.current === next.request.generation) setReview(next);
    },
    "Could not bind the package acknowledgements"
  );
  const confirm = useCurrentMutation(client, lifecycle, async (reviewed) => ({
    reviewed,
    result: await actionsFor(reviewed).confirm(reviewed.operation, reviewed, acknowledgements)
  }), settle, "The reviewed package action was not applied", failed);
  const cancelReview = () => {
    generation.current++;
    if (review && !confirm.isPending) client.outcome?.(review.operation, "cancel", review.requestedId, review.request.agent?.id);
    setReview(null);
    setOutcome(null);
  };
  const reviewControls = review && /* @__PURE__ */ jsxs8(Fragment5, { children: [
    review.operation !== "uninstall" && /* @__PURE__ */ jsx8(
      ReviewAcknowledgements,
      {
        busy: reReview.isPending,
        kind: review.operation,
        onChange: setAcknowledgements,
        onReview: () => reReview.mutate(review),
        review,
        value: acknowledgements
      }
    ),
    /* @__PURE__ */ jsx8(
      ReviewPanel,
      {
        acknowledgements,
        busy: confirm.isPending,
        cancelLabel,
        kind: review.operation,
        onCancel: cancelReview,
        onConfirm: () => confirm.mutate(review),
        review
      }
    )
  ] });
  return {
    start: (first, ...remaining) => {
      setFailure(null);
      prepare.mutate({ ...first, remaining, generation: ++generation.current });
    },
    prepare,
    review,
    reviewControls,
    setup,
    outcome,
    failure,
    cancelReview,
    close: () => {
      cancelReview();
      setup.clear();
      setFailure(null);
    },
    busy: prepare.isPending ? prepare.variables?.id : confirm.isPending ? confirm.variables?.skill_id : setup.busy
  };
}
function Catalog({ client, initialSearch = "", initialSelected = null, lifecycle, viewId }) {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState5(initialSearch);
  const [selected, setSelected] = useState5(initialSelected);
  const [page, setPage] = useState5(0);
  const catalog = useQuery3(queryOptions(["catalog", lifecycle.key, search], () => client.rest(`/catalog?q=${encodeURIComponent(search.trim())}`)));
  const detail = useQuery3(queryOptions(["detail", lifecycle.key, selected], () => client.rest(`/catalog/${encodeURIComponent(selected)}`), Boolean(selected)));
  const versions = useQuery3(queryOptions(["versions", lifecycle.key, selected], () => client.rest(`/catalog/${encodeURIComponent(selected)}/versions`), Boolean(selected)));
  const { start: requestReview, prepare, review, reviewControls, setup, outcome, cancelReview } = usePackageReview({
    client,
    lifecycle,
    viewId,
    cancelLabel: "Back",
    refresh: async (status) => {
      if (status === "attention") return;
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, "catalog", lifecycle.key] });
      await queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, "detail", lifecycle.key] });
      if (status === "success") await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, "bootstrap", lifecycle.key] });
    }
  });
  const start = (item, operation, version = versionOf(item)) => requestReview({ id: item.id, name: label(item), reference: version ? `${item.id}@v${version}` : item.id, operation, version: version ?? void 0 });
  const skills = Array.isArray(catalog.data?.skills) ? catalog.data.skills : [];
  const chosen = skills.find((item) => item.id === selected);
  const detailedSkill = detail.data?.skill || detail.data;
  const detailItem = selected ? {
    ...chosen || {},
    ...isObject(detailedSkill) ? detailedSkill : {},
    installation_status: detail.data?.installation_status || detailedSkill?.installation_status || chosen?.installation_status
  } : null;
  const detailAction = catalogAction(detailItem);
  const catalogFailure = catalog.error || selected && (detail.error || versions.error);
  const pageCount = Math.max(1, Math.ceil(skills.length / 5));
  const visibleSkills = skills.slice(page * 5, page * 5 + 5);
  useEffect4(() => {
    setPage(0);
  }, [search]);
  useEffect4(() => {
    if (page >= pageCount) setPage(pageCount - 1);
  }, [page, pageCount]);
  const back = () => {
    if (!review) setSelected(null);
    cancelReview();
  };
  return jsxs7("div", { className: "space-y-5", children: [
    !selected && !review ? jsx7(Input, { "aria-label": "Search shared skills", onChange: (event) => setSearch(event.target.value), placeholder: "Search shared skills", type: "search", value: search }) : null,
    catalogFailure ? jsx7(ReadFailure, { error: catalogFailure, title: "Catalog unavailable", onRetry: () => {
      if (catalog.error) catalog.refetch();
      if (detail.error) detail.refetch();
      if (versions.error) versions.refetch();
    } }) : null,
    !catalog.isLoading && !catalogFailure && skills.length === 0 ? jsx7(EmptyState2, { title: "No shared skills", description: "No published skills match this search." }) : null,
    !catalogFailure && !selected && !review ? jsx7("ul", { className: "divide-y divide-(--ui-stroke-secondary)", children: visibleSkills.map((item) => {
      const status = catalogStatus(item);
      const action = catalogAction(item);
      return jsxs7("li", { "data-testid": `catalog-skill-${item.id}`, className: "gap-3 py-3", style: { alignItems: "center", display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto" }, children: [
        jsxs7("div", { className: "min-w-0 flex-1", children: [
          jsx7("div", { className: "text-sm font-medium", children: label(item) }),
          jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", style: { display: "-webkit-box", maxWidth: "100%", overflow: "hidden", overflowWrap: "anywhere", WebkitBoxOrient: "vertical", WebkitLineClamp: 2 }, children: item.author_description || "No publisher description." }),
          jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: text(status.text || "Installation status unavailable") }),
          jsx7(OperationOutcome, { kind: outcome?.operation === "update" ? "Update" : "Install", result: outcome?.result?.skill_id === item.id ? outcome.result : null })
        ] }),
        jsxs7("div", { "data-testid": `catalog-actions-${item.id}`, className: "flex items-center justify-end gap-2", style: { flexWrap: "wrap" }, children: [
          versionOf(item) ? jsx7(Badge4, { children: `v${versionOf(item)}` }) : null,
          jsx7(Button6, { onClick: () => setSelected(item.id), size: "sm", type: "button", variant: "secondary", children: "View" }),
          action ? jsx7(Button6, { disabled: prepare.isPending, onClick: () => start(item, action), size: "sm", type: "button", children: action === "update" ? "Update" : status.state === "removed" ? "Reinstall" : "Install" }) : null
        ] })
      ] }, item.id);
    }) }) : null,
    !catalogFailure && !selected && !review && skills.length > 5 ? jsxs7("div", { className: "flex items-center justify-between gap-2", children: [
      jsx7(Button6, { disabled: page === 0, onClick: () => setPage((value) => value - 1), size: "sm", type: "button", variant: "secondary", children: "Previous" }),
      jsx7("span", { className: "text-xs text-(--ui-text-tertiary)", children: `${page + 1} / ${pageCount}` }),
      jsx7(Button6, { disabled: page + 1 >= pageCount, onClick: () => setPage((value) => value + 1), size: "sm", type: "button", variant: "secondary", children: "Next" })
    ] }) : null,
    selected && !review ? jsx7(Button6, { onClick: back, size: "sm", type: "button", variant: "secondary", children: "Back" }) : null,
    selected && !review && !catalogFailure ? jsxs7(Section, { title: label(detailItem), children: [
      jsx7("p", { className: "text-xs leading-5 text-(--ui-text-secondary)", children: detailItem?.author_description || detail.data?.latest_version_detail?.version?.author_description || "No description supplied." }),
      jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: text(catalogStatus(detailItem).text || "Installation status unavailable") }),
      jsx7("h3", { className: "text-xs font-semibold", children: "Version history" }),
      jsx7("ul", { className: "flex flex-wrap gap-2", children: (versions.data?.versions || []).map((item) => jsx7("li", {
        children: item.state && item.state !== "published" ? jsx7(Badge4, { children: `v${item.version} \xB7 ${item.state}` }) : detailAction === "install" ? jsx7(Button6, { disabled: prepare.isPending, onClick: () => start(detailItem, "install", item.version), size: "sm", type: "button", variant: "secondary", children: `Install v${item.version}` }) : jsx7(Badge4, { children: `v${item.version}` })
      }, `${item.version}-${item.state}`)) }),
      jsxs7("div", { className: "flex justify-between gap-2", children: [
        detailAction ? jsx7(Button6, { disabled: prepare.isPending, loading: prepare.isPending, onClick: () => start(detailItem, detailAction), size: "sm", type: "button", children: detailAction === "update" ? "Update" : "Install" }) : null
      ] })
    ] }) : null,
    reviewControls,
    setup.controls,
    jsx7(OperationOutcome, { kind: outcome?.operation === "update" ? "Update" : "Install", result: outcome && (!selected || outcome.result?.skill_id === selected) ? outcome.result : null })
  ] });
}
function Settings({ bootstrap, client, lifecycle, viewId }) {
  const queryClient = useQueryClient();
  const settings = useQuery3(queryOptions(
    ["settings", lifecycle.key],
    () => client.rest(`/settings?view_id=${encodeURIComponent(viewId)}`)
  ));
  const current = settings.data || {};
  const mode = current.delivery_mode || bootstrap?.settings?.notifications?.delivery_mode || "agent";
  const setMode = useCurrentMutation(client, lifecycle, (next) => client.rest("/settings/mode", {
    method: "PATCH",
    body: requestBody(viewId, { mode: next, expected_mode: mode })
  }), async (_result, token, isCurrent) => {
    await Promise.all([
      queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, "bootstrap", lifecycle.key] }),
      queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, "settings", lifecycle.key] })
    ]);
    if (isCurrent(token)) host3.notify({ kind: "success", message: "Recommendation setting updated" });
  }, "Recommendation setting was not changed");
  const mute = useCurrentMutation(client, lifecycle, (duration) => client.rest("/settings/mute", {
    method: "PATCH",
    body: requestBody(viewId, { control_id: String(current.mute_control.revision), duration })
  }), async (_result, token, isCurrent) => {
    await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, "settings", lifecycle.key] });
    if (isCurrent(token)) host3.notify({ kind: "success", message: "Your notification mute was updated" });
  }, "Your notification mute was not changed");
  const muteState = current.gateway_mute;
  const muteControl = current.mute_control;
  if (settings.error && isUnavailable(settings.error)) return jsx7(ReadFailure, { error: settings.error, title: "Settings unavailable", onRetry: () => settings.refetch() });
  return jsxs7("div", { className: "space-y-6", children: [
    jsx7(Section, {
      title: "Recommendations",
      description: mode === "fixed" ? "Off: proactive Team Skills recommendations are paused. You can still browse and review skills here." : "On: Team Skills may show useful skill and update recommendations.",
      children: jsxs7("div", { className: "flex gap-2", children: [
        jsx7(Button6, { disabled: current.mode_writable === false || mode === "agent" || setMode.isPending, onClick: () => setMode.mutate("agent"), size: "sm", type: "button", variant: mode === "agent" ? "secondary" : "ghost", children: "On" }),
        jsx7(Button6, { disabled: current.mode_writable === false || mode === "fixed" || setMode.isPending, onClick: () => setMode.mutate("fixed"), size: "sm", type: "button", variant: mode === "fixed" ? "secondary" : "ghost", children: "Off" })
      ] })
    }),
    jsx7(Section, {
      title: "Mute recommendations for you",
      description: "Pause sharing suggestions and skill recommendations for you, not your teammates. You can still browse and install skills.",
      children: settings.error ? jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: `Mute unavailable: ${text(settings.error?.message || settings.error)}` }) : !settings.data ? jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", children: "Loading current mute setting\u2026" }) : jsxs7("div", { className: "space-y-3", children: [
        jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: muteState?.muted ? `Recommendations are muted${muteState?.muted_until ? ` until ${muteState.muted_until}` : ""}.` : "Recommendations are on for you." }),
        muteControl ? jsxs7("div", { className: "flex flex-wrap gap-2", children: [
          jsx7(Button6, { disabled: mute.isPending, onClick: () => mute.mutate("1_day"), size: "sm", type: "button", variant: "secondary", children: "Mute for 1 day" }),
          jsx7(Button6, { disabled: mute.isPending, onClick: () => mute.mutate("1_week"), size: "sm", type: "button", variant: "secondary", children: "Mute for 1 week" }),
          jsx7(Button6, { disabled: mute.isPending, onClick: () => mute.mutate("30_days"), size: "sm", type: "button", variant: "secondary", children: "Mute for 30 days" }),
          jsx7(Button6, { disabled: mute.isPending, onClick: () => mute.mutate("forever"), size: "sm", type: "button", variant: "secondary", children: "Mute indefinitely" }),
          jsx7(Button6, { disabled: mute.isPending || muteState?.muted !== true, onClick: () => mute.mutate(null), size: "sm", type: "button", variant: "secondary", children: "Unmute" })
        ] }) : jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: "Mute controls are unavailable here." })
      ] })
    })
  ] });
}
function Contributions({ client, lifecycle, viewId, shareSuggestions = false }) {
  const queryClient = useQueryClient();
  const [skillName, setSkillName] = useState5("");
  const [category, setCategory] = useState5("");
  const [draft, setDraft] = useState5(null);
  const [preparedReview, setPreparedReview] = useState5(null);
  const [editor, setEditor] = useState5(null);
  const [savedEditor, setSavedEditor] = useState5(null);
  const dirty = editor !== null && JSON.stringify(editor) !== JSON.stringify(savedEditor);
  const [savedNotice, setSavedNotice] = useState5(false);
  const [warningAccepted, setWarningAccepted] = useState5(false);
  const [keptDraft, setKeptDraft] = useState5(null);
  const [review, setReview] = useState5(null);
  const [outcome, setOutcome] = useState5(null);
  const candidates = useQuery3(queryOptions(
    ["candidates", lifecycle.key],
    () => client.rest(`/candidates?view_id=${encodeURIComponent(viewId)}`),
    shareSuggestions
  ));
  const savedDrafts = useQuery3(queryOptions(
    ["drafts", lifecycle.key],
    () => client.rest(`/drafts?view_id=${encodeURIComponent(viewId)}`)
  ));
  const resetDraft = (value) => {
    setDraft(value);
    setPreparedReview(null);
    setEditor(null);
    setSavedNotice(false);
    setWarningAccepted(false);
    setReview(null);
  };
  const acceptDraft = (value) => {
    resetDraft(value);
    setCategory("");
    setKeptDraft(null);
    setOutcome(null);
  };
  useShareHandoff(lifecycle, () => {
    const offered = shareHandoff.take(lifecycle);
    if (offered?.draft_id) acceptDraft({ draft_id: offered.draft_id, name: offered.name });
  });
  const prepareCandidate = useCurrentMutation(client, lifecycle, async (item) => ({
    ...await client.rest(`/candidates/${encodeURIComponent(item.event_id)}/prepare`, {
      method: "POST",
      body: requestBody(viewId)
    }),
    name: label(item)
  }), acceptDraft, "Could not prepare a private draft \u2014 nothing was uploaded or shared");
  const notNow = useCurrentMutation(client, lifecycle, (item) => client.rest(`/candidates/${encodeURIComponent(item.event_id)}/not-now`, {
    method: "POST",
    body: requestBody(viewId)
  }), async () => {
    await queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, "candidates", lifecycle.key] });
  }, "Could not save Not now");
  const prepare = useCurrentMutation(client, lifecycle, async () => ({
    ...await client.rest("/drafts/prepare", {
      method: "POST",
      body: requestBody(viewId, { skill_name: skillName.trim() })
    }),
    name: skillName.trim()
  }), acceptDraft, "Share preparation failed \u2014 nothing was uploaded or shared");
  const showEditor = ({ inspected, reviewed, saved = false }) => {
    const nextEditor = {
      author_description: text(inspected.author_description),
      files: (Array.isArray(inspected.files) ? inspected.files : []).map((file) => ({ ...saveReadyFile(file), _label: text(file.path) })),
      expected_hashes: saved ? reviewed.hashes : inspected.expected_hashes
    };
    setEditor(nextEditor);
    setSavedEditor(nextEditor);
    setPreparedReview(reviewed);
    setSavedNotice(saved);
    setWarningAccepted(false);
    if (saved) setReview(null);
  };
  const inspect = useCurrentMutation(
    client,
    lifecycle,
    () => inspectDraft(client, viewId, draft.draft_id),
    showEditor,
    "Could not inspect the prepared draft"
  );
  const save = useCurrentMutation(client, lifecycle, async () => {
    const payload = draftFields(editor);
    const saved = await client.rest(`/drafts/${encodeURIComponent(draft.draft_id)}`, {
      method: "PUT",
      body: requestBody(viewId, payload)
    });
    const reviewed = await draftReview(client, viewId, draft.draft_id, saved.hashes);
    return { inspected: payload, reviewed, saved: true };
  }, showEditor, "Could not save and re-review the prepared draft");
  const publicationReview = useCurrentMutation(client, lifecycle, async () => {
    if (dirty) throw new Error("Save and re-review or discard unsaved edits before continuing.");
    return sharingReview(client, viewId, draft, { warningAccepted, category });
  }, (value) => {
    setOutcome(null);
    setReview(value);
  }, "Could not prepare the publication review");
  const publish = useCurrentMutation(client, lifecycle, async (current) => ({
    result: await confirmPublication(client, viewId, current.receipt),
    name: label(current)
  }), ({ result, name }) => {
    setReview(null);
    const named = { ...result || { state: "unknown" }, name };
    const shared = sharedMessage(result, name);
    if (shared) {
      host3.notify({ kind: "success", message: shared });
    } else {
      setOutcome(named);
    }
  }, "Publication was not completed");
  const warningRequired = hasReviewableWarnings(preparedReview);
  const warningFindings = safeWarningFindings(preparedReview);
  const busy = prepare.isPending || prepareCandidate.isPending || notNow.isPending || inspect.isPending || save.isPending || publicationReview.isPending || publish.isPending;
  const shareCandidates = Array.isArray(candidates.data?.candidates) ? candidates.data.candidates : [];
  const localDrafts = Array.isArray(savedDrafts.data?.drafts) ? savedDrafts.data.drafts : [];
  const keepDraft = () => {
    if (dirty || busy) return;
    setKeptDraft(label(draft));
    resetDraft(null);
    queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, "drafts", lifecycle.key] });
  };
  const transientRead = [candidates.error, savedDrafts.error].find(isUnavailable);
  if (transientRead) return jsx7(ReadFailure, { error: transientRead, title: "Sharing data unavailable", onRetry: () => {
    if (candidates.error) candidates.refetch();
    if (savedDrafts.error) savedDrafts.refetch();
  } });
  return jsxs7("div", { className: "space-y-5", children: [
    shareCandidates.length ? jsx7(Section, {
      title: "Worth sharing with your team",
      description: "These suggestions come from local use and refinement signals. Share only prepares a private draft for your review.",
      children: jsx7("ul", { className: "divide-y divide-(--ui-stroke-secondary)", children: shareCandidates.map(
        (item) => jsxs7("li", { "data-testid": `share-candidate-${item.event_id}`, className: "gap-3 py-3", style: { alignItems: "center", display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto" }, children: [
          jsxs7("div", { className: "min-w-0", children: [
            jsx7("div", { className: "text-sm font-medium", children: label(item) }),
            jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", children: describeCandidate(item) })
          ] }),
          jsxs7("div", { className: "flex flex-wrap justify-end gap-2", children: [
            jsx7(Button6, { disabled: busy || dirty, onClick: () => {
              if (!dirty) prepareCandidate.mutate(item);
            }, size: "sm", type: "button", children: "Share" }),
            jsx7(Button6, { disabled: busy, onClick: () => notNow.mutate(item), size: "sm", type: "button", variant: "ghost", children: "Not now" })
          ] })
        ] }, item.event_id)
      ) })
    }) : null,
    candidates.error ? jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: `Sharing suggestions unavailable: ${text(candidates.error?.message || candidates.error)}` }) : null,
    jsx7("p", { className: "text-xs leading-5 text-(--ui-text-tertiary)", children: "Preparing a skill stays local and private. Review its files and warnings before choosing Share." }),
    jsxs7("div", { className: "flex gap-2", children: [
      jsx7(Input, { "aria-label": "Local skill name", onChange: (event) => setSkillName(event.target.value), placeholder: "Local skill name", value: skillName }),
      jsx7(Button6, { disabled: !skillName.trim() || dirty || busy, loading: prepare.isPending, onClick: () => prepare.mutate(), type: "button", children: "Share" })
    ] }),
    localDrafts.length ? jsx7(Section, { title: "Saved local drafts", children: jsx7("ul", { className: "divide-y divide-(--ui-stroke-secondary)", children: localDrafts.map(
      (item) => jsxs7("li", { className: "flex items-center justify-between gap-3 py-2", children: [
        jsxs7("div", { className: "min-w-0", children: [
          jsx7("span", { className: "text-sm font-medium", children: label(item) }),
          item.updated_at && !Number.isNaN(Date.parse(item.updated_at)) ? jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", children: `Saved ${new Date(item.updated_at).toLocaleString()}` }) : null
        ] }),
        jsx7(Button6, {
          disabled: busy || dirty || !item.draft_id || label(item) === "Name unavailable",
          onClick: () => acceptDraft({ draft_id: item.draft_id, name: label(item) }),
          size: "sm",
          type: "button",
          variant: "secondary",
          children: "Resume"
        })
      ] }, item.draft_id)
    ) }) }) : null,
    savedDrafts.error ? jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: "Saved drafts are unavailable right now." }) : null,
    keptDraft ? jsxs7(Section, { title: "Draft kept", children: [
      jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", children: `${keptDraft} was kept locally. Nothing was shared. Select Resume to continue later.` })
    ] }) : null,
    draft ? jsxs7(Section, { title: "Private draft", children: [
      jsx7(KeyValue, { name: "skill", value: label(draft) }),
      jsx7("p", { className: "text-xs text-(--ui-text-tertiary)", children: "Nothing has been uploaded. The original skill is unchanged." }),
      /* @__PURE__ */ jsxs8("label", { className: "block space-y-1 text-sm", children: [
        /* @__PURE__ */ jsx8("span", { children: "Shared category (optional)" }),
        /* @__PURE__ */ jsx8(
          Input,
          {
            "aria-label": "Shared category",
            disabled: busy,
            maxLength: 64,
            onChange: (event) => {
              setCategory(event.target.value);
              setReview(null);
            },
            placeholder: "Visible to your team",
            value: category
          }
        )
      ] }),
      jsxs7("div", { className: "flex flex-wrap gap-2", children: [
        jsx7(Button6, { disabled: dirty || busy, onClick: () => inspect.mutate(), size: "sm", type: "button", variant: "secondary", children: "Review and edit exact files" }),
        jsx7(Button6, { disabled: dirty || busy || warningRequired && (!warningFindings.length || !warningAccepted), onClick: () => publicationReview.mutate(), size: "sm", type: "button", children: "Continue to sharing review" }),
        jsx7(Button6, { disabled: dirty || busy, onClick: keepDraft, size: "sm", type: "button", variant: "secondary", children: "Keep draft and exit" })
      ] })
    ] }) : null,
    preparedReview ? jsxs7(Section, { title: "Exact local package review", children: [
      jsx7(KeyValue, { name: "author copy", value: preparedReview.author_description }),
      jsx7(KeyValue, { name: "copy source", value: preparedReview.copy_provenance_line }),
      jsx7(CheckSummary, { title: "Local package scanner", check: preparedReview.local_scan, authority: "Local scan" }),
      jsx7(CheckSummary, { title: "Local security and upload gate", check: preparedReview.security_check, authority: "Local security" }),
      warningRequired ? jsxs7("section", { className: "space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3", children: [
        jsx7("h4", { className: "text-xs font-semibold", children: "Material scanner warnings" }),
        jsx7(FindingList, { items: warningFindings, empty: "Warning details are unavailable; acknowledgement is blocked." }),
        warningFindings.length ? jsxs7("label", { className: "flex items-start gap-2 text-xs", children: [
          jsx7(Checkbox, { "aria-label": "Acknowledge displayed scanner warnings for this exact package", checked: warningAccepted, onCheckedChange: (value) => setWarningAccepted(value === true) }),
          "Acknowledge the displayed scanner warnings for this exact package."
        ] }) : null
      ] }) : null,
      jsx7(FileManifest, { files: preparedReview.files, showContent: true }),
      dirty ? jsxs7("div", { className: "space-y-2", children: [
        jsx7("p", { "aria-live": "polite", className: "text-xs text-(--ui-text-secondary)", children: "Unsaved changes stay only in this page. Save and re-review or discard them before continuing or keeping the draft." }),
        jsx7(Button6, { disabled: busy, onClick: () => setEditor(savedEditor), size: "sm", type: "button", variant: "secondary", children: "Discard unsaved edits" })
      ] }) : null,
      editor ? jsx7("fieldset", { disabled: busy, className: "min-w-0 border-0 p-0", children: jsx7(PreparedEditor, { draftId: draft?.draft_id, draftName: label(draft), editor, onChange: (value) => {
        setEditor(value);
        setSavedNotice(false);
        setReview(null);
        setWarningAccepted(false);
      }, onSave: () => save.mutate(), saving: save.isPending }) }) : null,
      savedNotice ? jsx7("p", { "aria-live": "polite", className: "text-xs text-(--ui-text-secondary)", children: "Draft saved and re-reviewed. Nothing was uploaded." }) : null
    ] }) : null,
    review ? jsx7(ReviewPanel, { busy: publish.isPending, kind: "publication", onCancel: keepDraft, onConfirm: () => publish.mutate(review), review }) : null,
    jsx7(OperationOutcome, { kind: "Publication", result: outcome })
  ] });
}
var shareHandoff = {
  value: null,
  listeners: /* @__PURE__ */ new Set(),
  offer(value) {
    this.value = value;
    for (const listener of this.listeners) listener();
  },
  matches(identity) {
    return Boolean(this.value && this.value.connectionId === identity.connectionId && this.value.profile === identity.profile);
  },
  take(identity) {
    if (!this.matches(identity)) return null;
    const value = this.value;
    this.value = null;
    return value;
  },
  subscribe(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
};
function useShareHandoff(identity, onOffer) {
  const latest = useRef4(onOffer);
  latest.current = onOffer;
  useEffect4(() => {
    const check = () => {
      if (shareHandoff.matches(identity)) latest.current();
    };
    check();
    return shareHandoff.subscribe(check);
  }, [identity.connectionId, identity.profile]);
}
function SuggestionCardView({ busy, card, children, onChoose, testId = "wisdom-share-card" }) {
  const items = Array.isArray(card?.items) ? card.items : [];
  const actions = Array.isArray(card?.actions) ? card.actions : [];
  const control = (action) => jsx7(Button6, { disabled: busy, onClick: () => onChoose(action.choice), size: action.link ? "inline" : "sm", type: "button", variant: action.link ? "link" : action.primary ? "default" : "secondary", children: text(action.label) }, action.choice);
  const buttons = actions.filter((action) => !action.link);
  const links = actions.filter((action) => action.link);
  return jsxs7("section", { "data-testid": testId, className: "my-2 max-w-xl space-y-2 rounded-[4px] border border-(--ui-stroke-secondary) p-3", children: [
    jsx7("h3", { className: "text-sm font-semibold text-(--ui-text-primary)", children: text(card?.title) }),
    card?.summary ? jsx7("p", { className: "text-xs leading-5 text-(--ui-text-secondary)", children: text(card.summary) }) : null,
    ...items.map((item, index) => jsxs7("div", { className: "space-y-1", children: [
      jsx7("div", { className: "text-sm font-medium", children: text(item?.title) }),
      ...text(item?.detail).split("\n").filter(Boolean).map((line, at) => jsx7("p", { className: "text-xs leading-5 text-(--ui-text-tertiary)", children: line }, at))
    ] }, index)),
    children,
    card?.prompt ? jsx7("p", { className: "text-sm text-(--ui-text-primary)", children: text(card.prompt) }) : null,
    buttons.length ? jsx7("div", { className: "flex flex-wrap justify-end gap-2 pt-1", children: buttons.map(control) }) : null,
    links.length ? jsx7("div", { className: "flex justify-end", children: links.map(control) }) : null,
    card?.portal_url ? jsx7("a", { href: card.portal_url, target: "_blank", rel: "noreferrer", className: "text-xs text-(--ui-accent)", children: "View in team catalog" }) : null,
    card?.notice ? jsx7("p", { className: "text-xs text-(--ui-text-quaternary)", children: text(card.notice) }) : null
  ] });
}
var fileCount = (files) => Array.isArray(files) ? `${files.length} file${files.length === 1 ? "" : "s"}` : "Unavailable";
function CardReviewStatus({ busy, header, kind, onCancel, review }) {
  const testId = `wisdom-${kind}-card`;
  if (review.isPending) {
    return /* @__PURE__ */ jsx8(SuggestionCardView, { busy: true, card: { ...header, notice: `Preparing the ${kind} review.` }, testId });
  }
  return /* @__PURE__ */ jsx8(SuggestionCardView, { busy, card: header, testId, children: /* @__PURE__ */ jsxs8("div", { className: "space-y-2", children: [
    /* @__PURE__ */ jsx8("p", { className: "text-xs leading-5 text-(--ui-text-secondary)", children: isUnavailable(review.error) ? UNAVAILABLE_MESSAGE : `Couldn't prepare the ${kind} review.` }),
    /* @__PURE__ */ jsxs8("div", { className: "flex justify-end gap-2 pt-1", children: [
      /* @__PURE__ */ jsx8(Button6, { disabled: busy, onClick: onCancel, size: "sm", type: "button", variant: "secondary", children: "Cancel" }),
      /* @__PURE__ */ jsx8(Button6, { disabled: busy, onClick: () => review.refetch(), size: "sm", type: "button", children: "Try again" })
    ] })
  ] }) });
}
function InCardShare({ busy, card, client, freshView, lifecycle, onDone, onFindings, onKeep }) {
  const name = text(card.skill);
  const [accepted, setAccepted] = useState5(false);
  const gateway = card.state === "review_required";
  const review = useQuery3(queryOptions(["share-card-review", lifecycle.key, card.draft_id, card.operation_id], async () => {
    const viewId = await freshView();
    const value2 = gateway ? await client.rest(`/publication/${encodeURIComponent(card.operation_id)}/gateway-review?view_id=${encodeURIComponent(viewId)}`) : await sharingReview(client, viewId, { draft_id: card.draft_id, name }, { stopAtWarnings: true });
    return { ...value2, name, view_id: viewId };
  }));
  const publish = useCurrentMutation(client, lifecycle, async (displayed, token, isCurrent) => {
    const requiresAcknowledgement = gateway || displayed.warnings;
    let current = displayed;
    if (requiresAcknowledgement) {
      if (!accepted) throw new Error("Acknowledge the displayed warnings before sharing.");
      current = gateway ? await client.rest("/publication/review", { method: "POST", body: requestBody(displayed.view_id, { draft_id: card.operation_id, accept_warnings: true }) }) : await sharingReview(client, displayed.view_id, { draft_id: card.draft_id, name }, { warningAccepted: true });
      assertSameShareReview(displayed, current, gateway);
    }
    if (!isCurrent(token)) throw staleError();
    if (reviewProblems(current, "publication").length) throw new Error("This skill is not cleared for sharing.");
    return confirmPublication(client, displayed.view_id, current.receipt);
  }, async (result) => {
    const shared = sharedMessage(result, name);
    try {
      await onDone();
    } finally {
      if (shared) host3.notify({ kind: "success", message: shared });
    }
  }, "Publication was not completed", (error) => {
    setAccepted(false);
    if (!error?.stale) {
      review.refetch();
      onDone();
    }
  });
  const value = review.data;
  const working = busy || publish.isPending || review.isFetching;
  if (review.isPending || review.error) {
    return /* @__PURE__ */ jsx8(CardReviewStatus, { busy: working, header: { title: card.title, summary: card.summary }, kind: "share", onCancel: onKeep, review });
  }
  const warningRequired = gateway || value?.warnings === true;
  const findings = gateway ? value?.server_checks?.security_check?.findings : safeWarningFindings(value);
  const warningComplete = Array.isArray(findings) && findings.length > 0;
  const problems = warningRequired ? sharePreviewProblems(value, gateway) : reviewProblems(value, "publication");
  const handling = card.handling?.[value?.publication_mode] || "Your team policy controls publication.";
  return jsx7(SuggestionCardView, { busy: working, card: { title: "\u{1F4E4} Share skill", summary: text(value?.drafted_description || value?.description || value?.author_description) || "Description unavailable" }, children: jsxs7("div", { className: "space-y-2", children: [
    jsx7(KeyValue, { name: "Skill", value: name }),
    jsx7(KeyValue, { name: "Files", value: fileCount(value?.files) }),
    jsx7(InlineShareFiles, { files: value?.files }),
    jsx7(CheckSummary, { title: "Local package scanner", check: scanGuard(value), authority: "Local scan", compact: true }),
    jsx7(CheckSummary, { title: "Local security and upload gate", check: value?.security_check, authority: "Local security", compact: true }),
    jsx7(CheckSummary, { title: "Professionalism review", check: value?.professionalism_check, authority: "Assessment", compact: true }),
    gateway ? jsx7(CheckSummary, { title: "Gateway security scan", check: value?.server_checks?.security_check, authority: "Gateway" }) : null,
    warningRequired ? jsxs7("div", { className: "space-y-2", children: [
      jsx7(FindingList, { items: findings, empty: "Warning details are unavailable; sharing is blocked." }),
      warningComplete ? jsxs7("label", { className: "flex items-start gap-2 text-xs", children: [
        jsx7(Checkbox, { "aria-label": `Acknowledge displayed ${gateway ? "Gateway" : "scanner"} warnings for this exact package`, checked: accepted, disabled: working, onCheckedChange: (next) => setAccepted(next === true) }),
        "I have read these warnings for this exact package."
      ] }) : null
    ] }) : null,
    problems.length ? jsx7(StringList, { items: problems }) : null,
    jsx7("p", { className: "text-xs leading-5 text-(--ui-text-tertiary)", children: gateway ? "Uploaded privately. Nothing has been shared with your team." : handling }),
    jsxs7("div", { className: "flex justify-end gap-2 pt-1", children: [
      jsx7(Button6, { disabled: working, onClick: onKeep, size: "sm", type: "button", variant: "secondary", children: "Cancel" }),
      jsx7(Button6, { disabled: working || problems.length > 0 || warningRequired && (!warningComplete || !accepted), loading: publish.isPending, onClick: () => publish.mutate(value), size: "sm", type: "button", children: "Share" })
    ] }),
    jsx7("a", { href: WISDOM_ROUTE, className: "text-xs text-(--ui-accent)", onClick: (event) => {
      event.preventDefault();
      if (!working) onFindings();
    }, children: "Open in Team Skills" })
  ] }) });
}
function InlineShareFiles({ files }) {
  return jsx7("div", { className: "space-y-1", children: (Array.isArray(files) ? files : []).map((file) => jsxs7("details", { children: [
    jsx7("summary", { className: "cursor-pointer break-all font-mono text-xs", children: file.path }),
    jsx7(FileManifest, { files: [file], showContent: true })
  ] }, file.path)) });
}
function sharePreviewProblems(value, gateway) {
  const problems = reviewProblems(value, "publication", {}, true);
  if (gateway && !text(value?.gateway_evidence_hash)) problems.push("Gateway evidence is unavailable.");
  return problems;
}
function assertSameShareReview(displayed, current, gateway) {
  if (!["content", "author_description", "package_manifest"].every((key) => text(displayed?.hashes?.[key]) && displayed.hashes[key] === current?.hashes?.[key])) {
    throw new Error("The exact package changed. Review it again before sharing.");
  }
  if (gateway ? displayed.gateway_evidence_hash !== current.gateway_evidence_hash : warningIdentity(displayed) !== warningIdentity(current)) {
    throw new Error("The scanner findings changed. Review them again before sharing.");
  }
}
function useSuggestionCard({ attrs, client, kind, sessionId, streaming }) {
  const connectionId = useValue(host3.state.connectionId) || "";
  const profile = useValue(host3.state.profile) || "default";
  const gateway = useValue(host3.state.gateway) || "unknown";
  const tracker = useRef4({ generation: 0, gateway: null, manualGeneration: -1, mounted: true, signature: null }).current;
  tracker.mounted = true;
  const epoch = useSyncExternalStore(client.listen, client.epoch, client.epoch);
  const lifecycle = { ...lifecycleFor({ connectionId, profile }, gateway, epoch, tracker), mounted: () => tracker.mounted && epoch === client.epoch() };
  useEffect4(() => {
    tracker.mounted = true;
    return () => {
      tracker.mounted = false;
    };
  }, [tracker]);
  const queryClient = useQueryClient();
  const [answered, setAnswered] = useState5(null);
  const id = typeof attrs?.id === "string" && SUGGESTION_ID.test(attrs.id) ? attrs.id : null;
  const owner = sessionId === void 0 ? host3.state.focusedStoredSessionId?.get?.() || host3.state.focusedSessionId?.get?.() : sessionId;
  const session = typeof owner === "string" && owner ? owner : null;
  lifecycle.key = JSON.stringify([lifecycle.key, epoch, session, id]);
  const currentKey = useRef4(null);
  currentKey.current = lifecycle.key;
  const ready = !streaming && Boolean(id && session && connectionId) && gateway === "open" && client.active();
  const key = [kind, lifecycle.key, session, id];
  const freshView = async () => {
    const view = await client.rest("/views", { method: "POST" });
    if (!lifecycle.mounted() || currentKey.current !== lifecycle.key) throw staleError(STALE_CONTROL_MESSAGE);
    return view.view_id;
  };
  const card = useQuery3(queryOptions(key, async () => {
    const view = await freshView();
    const value = await client.rest(`/suggestions/${encodeURIComponent(id)}?view_id=${encodeURIComponent(view)}&session_id=${encodeURIComponent(session)}`);
    return { ...value, reviewView: view };
  }, ready));
  const [failed, setFailed] = useState5(false);
  const choose = useCurrentMutation(client, lifecycle, async (choice) => {
    const view = await freshView();
    const value = await client.rest(`/suggestions/${encodeURIComponent(id)}/choice`, {
      method: "POST",
      body: requestBody(view, { session_id: session, choice })
    });
    return { ...value, reviewView: view };
  }, (value) => {
    setFailed(false);
    queryClient.setQueryData([...ROOT_KEY, ...key], value);
    setAnswered({ key: lifecycle.key, value });
  }, CHOICE_FAILED, (error) => {
    if (!error?.stale && lifecycle.mounted()) {
      setFailed(true);
      card.refetch();
    }
  });
  const reread = async () => {
    const readKey = lifecycle.key;
    const next = await card.refetch();
    if (next?.data) setAnswered({ key: readKey, value: next.data });
    else setAnswered(null);
  };
  const loaded = (answered?.key === lifecycle.key ? answered.value : null) || card.data;
  const shown = loaded ? failed ? { ...loaded, notice: CHOICE_FAILED } : loaded : null;
  return { card, choose, connectionId, freshView: () => shown.reviewView, id, lifecycle, profile, ready, reread, session, shown };
}
function ShareSuggestionCard({ attrs, client, sessionId, streaming }) {
  const { card, choose, connectionId, freshView, id, lifecycle, profile, ready, reread, session, shown } = useSuggestionCard({ attrs, client, kind: "share-card", sessionId, streaming });
  const focused = useValue(host3.state.focusedSessionId);
  const stored = useValue(host3.state.focusedStoredSessionId);
  const resumed = useRef4(null);
  const here = ready && (session === focused || session === stored);
  const intent = JSON.stringify([connectionId, profile, session, id]);
  const stale = client.intents.has(intent) && client.intents.get(intent) !== client.epoch();
  useEffect4(() => {
    if (shown?.state === "connect" && lifecycle.mounted() && !stale) client.intents.set(intent, client.epoch());
  }, [client, intent, lifecycle, shown, stale]);
  useAccountReturn(here && shown?.state === "connect", reread);
  useEffect4(() => {
    if (!here || stale || !lifecycle.mounted() || card.error || shown?.state !== "resume_ready" || choose.isPending || resumed.current === lifecycle.key || inSettings()) return;
    resumed.current = lifecycle.key;
    choose.mutate("continue");
  }, [here, stale, lifecycle, card.error, shown, choose]);
  const openReview = (value) => {
    shareHandoff.offer({ connectionId, profile, draft_id: value.draft_id, name: text(value.skill) });
    host3.navigate(WISDOM_ROUTE);
  };
  if (!ready) return null;
  if (card.error) return jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: isUnavailable(card.error) ? UNAVAILABLE_MESSAGE : STALE_CONTROL_MESSAGE });
  if (!shown) return null;
  if (stale && ["connect", "resume_ready"].includes(shown.state)) return jsx7("p", { children: STALE_CONTROL_MESSAGE });
  if (shown.state === "connect") {
    return jsx7(AccountAccess, { client, lifecycle, state: "signed_out", onCancel: () => choose.mutate("dismiss") }, lifecycle.key);
  }
  if (shown.state === "resume_ready") {
    return jsx7("p", { children: shown.notice || "Checking the original skill for review\u2026" });
  }
  if (["confirmed", "review_required"].includes(shown.state) && shown.draft_id) {
    return jsx7(InCardShare, { busy: choose.isPending, card: shown, client, freshView, lifecycle, onFindings: () => openReview(shown), onKeep: () => choose.mutate("keep"), onDone: reread }, `${lifecycle.key}:${session}:${id}:${shown.state}`);
  }
  return jsx7(SuggestionCardView, {
    busy: choose.isPending,
    card: shown,
    onChoose: (choice) => {
      if (["share", "dismiss", "never", "resume"].includes(choice)) choose.mutate(choice);
    }
  });
}
function InstallSuggestionCard({ attrs, client, sessionId, streaming }) {
  const { card, choose, freshView, id, lifecycle, ready, session, shown } = useSuggestionCard({ attrs, client, kind: "install-card", sessionId, streaming });
  const setup = useSetupPermission(client, lifecycle);
  if (!ready) return null;
  if (card.error) return jsx7("p", { className: "text-xs text-(--ui-text-secondary)", children: isUnavailable(card.error) ? UNAVAILABLE_MESSAGE : INSTALL_STALE_MESSAGE });
  if (!shown) return null;
  if (shown.state === "confirmed" && text(shown.reference)) {
    return jsx7(InCardInstall, {
      busy: choose.isPending,
      card: shown,
      client,
      freshView,
      lifecycle,
      onCancel: () => choose.mutate("cancel"),
      onInstalled: (pending) => {
        setup.offer(pending);
        choose.mutate("installed");
      }
    }, `${lifecycle.key}:${session}:${id}:${shown.state}`);
  }
  return jsx7(SuggestionCardView, {
    testId: "wisdom-install-card",
    busy: choose.isPending,
    card: shown,
    children: setup.controls,
    onChoose: (choice) => {
      if (["install", "dismiss", "never"].includes(choice)) choose.mutate(choice);
    }
  });
}
function InCardInstall({ busy, card, client, freshView, lifecycle, onCancel, onInstalled }) {
  const name = text(card.skill) || "this skill";
  const [acknowledgements, setAcknowledgements] = useState5(EMPTY_ACK);
  const [bound, setBound] = useState5(null);
  const [outcome, setOutcome] = useState5(null);
  const review = useQuery3(queryOptions(["install-card-review", lifecycle.key, card.reference], async () => {
    const viewId = await freshView();
    const value2 = await packageActions(client, viewId).review("install", card.reference);
    return { ...value2, name: label(value2) !== "Name unavailable" ? label(value2) : name, operation: "install", view_id: viewId };
  }));
  const reReview = useCurrentMutation(
    client,
    lifecycle,
    (current) => packageActions(client, current.view_id).reReview(current, acknowledgements, card.reference),
    setBound,
    "Could not bind the package acknowledgements",
    () => {
      setBound(null);
      setAcknowledgements(EMPTY_ACK);
    }
  );
  const confirm = useCurrentMutation(client, lifecycle, async (reviewed) => ({
    reviewed,
    result: await packageActions(client, reviewed.view_id).confirm("install", reviewed, acknowledgements)
  }), async ({ reviewed, result }, token, isCurrent) => {
    if (!completedOperation("install", result)) {
      setOutcome({ ...result || { state: "unknown" }, name: reviewed.name });
      return;
    }
    const pending = pendingSetup(reviewed, reviewed.name, reviewed.view_id);
    onInstalled(pending);
    if (!pending && isCurrent(token)) host3.notify({ kind: "success", message: `\u2705 ${reviewed.name} installed` });
  }, "The reviewed package action was not applied");
  const value = bound || review.data;
  const working = busy || confirm.isPending || reReview.isPending || review.isFetching;
  const header = { title: `\u{1F4E5} Install ${name}`, summary: "The exact package your team recommends. Nothing is installed until you confirm it." };
  if (review.isPending || review.error) {
    return /* @__PURE__ */ jsx8(CardReviewStatus, { busy: working, header, kind: "install", onCancel, review });
  }
  return jsx7(SuggestionCardView, { testId: "wisdom-install-card", busy: working, card: header, children: jsxs7("div", { className: "space-y-2", children: [
    jsx7(ReviewAcknowledgements, { busy: reReview.isPending, kind: "install", onChange: setAcknowledgements, onReview: () => reReview.mutate(value), review: value, value: acknowledgements }),
    jsx7(ReviewPanel, { acknowledgements, busy: working, kind: "install", onCancel, onConfirm: () => confirm.mutate(value), review: value }),
    jsx7(OperationOutcome, { kind: "Install", result: outcome })
  ] }) });
}
function inSettings() {
  return globalThis.window?.location?.hash?.startsWith("#/settings");
}
function useAccountReturn(waiting, refresh) {
  useEffect4(() => {
    if (!waiting || !globalThis.window) return;
    const back = () => {
      if (!inSettings()) refresh();
    };
    window.addEventListener("hashchange", back);
    window.addEventListener("focus", back);
    return () => {
      window.removeEventListener("hashchange", back);
      window.removeEventListener("focus", back);
    };
  }, [waiting, refresh]);
}
function AccountAccess({ client, lifecycle, state, onCancel }) {
  if (state !== "signed_out") return jsx7(EmptyState2, { title: state === "team_disabled" ? "Your team does not have Team Skills enabled." : "Team Skills is temporarily unavailable." });
  const connect = () => {
    if (client.active() && lifecycle.mounted() && host3.state.gateway.get() === "open" && (client.owner || host3.state.connectionId.get() === lifecycle.connectionId && host3.state.profile.get() === lifecycle.profile)) {
      host3.navigate("/settings?tab=providers&pview=accounts");
    }
  };
  return jsx7(Section, {
    title: "Sign in to Nous in Accounts, then return here.",
    description: "Nothing is shared with your team or installed without your approval.",
    children: jsxs7("div", { className: "flex gap-2", children: [
      onCancel ? jsx7(Button6, { onClick: onCancel, type: "button", variant: "secondary", children: "Cancel" }) : null,
      jsx7(Button6, { onClick: connect, type: "button", children: "Connect with Nous" })
    ] })
  });
}
function WisdomDialogCatalog({ client, request }) {
  const activeConnectionId = useValue(host3.state.connectionId) || "";
  const activeProfile = useValue(host3.state.profile) || "default";
  const focusedOwner = useValue(host3.state.focusedSessionOwner);
  const focusedSessionId = useValue(host3.state.focusedSessionId);
  const focusedStoredSessionId = useValue(host3.state.focusedStoredSessionId);
  const gateway = useValue(host3.state.gateway) || "unknown";
  const tracker = useRef4({ generation: request.id, mounted: true }).current;
  tracker.mounted = true;
  const current = client.active() && slashDialog.value?.id === request.id && gateway === "open" && activeConnectionId === request.origin.connectionId && activeProfile === request.origin.profile && focusedOwner?.connectionId === request.origin.connectionId && focusedOwner?.profile === request.origin.profile && focusedSessionId === request.origin.runtimeSessionId && focusedStoredSessionId === request.origin.storedSessionId;
  const lifecycle = {
    connectionId: request.origin.connectionId,
    profile: request.origin.profile,
    generation: request.id,
    key: `dialog:${request.id}`,
    mounted: () => tracker.mounted && slashDialog.value?.id === request.id
  };
  const boundClient = {
    active: () => client.active() && slashDialog.value?.id === request.id && dialogOriginIsCurrent(request.origin),
    rest: (...args) => client.rest(...args)
  };
  const view = useQuery3(queryOptions(["dialog-view", lifecycle.key], () => boundClient.rest("/views", { method: "POST" }), current));
  useAccountReturn(current && view.data?.access === "signed_out", view.refetch);
  useEffect4(() => () => {
    tracker.mounted = false;
  }, [tracker]);
  useEffect4(() => {
    if (!current) {
      tracker.mounted = false;
      slashDialog.close(request.id);
    }
  }, [current, request.id, tracker]);
  if (!current) return null;
  if (view.error) return jsx7(ReadFailure, { error: view.error, onRetry: () => {
    if (current) view.refetch();
  }, title: "Shared skills unavailable" });
  if (!view.data) return jsx7("p", { className: "text-sm text-(--ui-text-tertiary)", children: "Loading Shared skills\u2026" });
  if (view.data.access && view.data.access !== "ready") return jsx7(AccountAccess, { client: boundClient, lifecycle, state: view.data.access });
  return jsx7(Catalog, {
    client: boundClient,
    initialSearch: request.query,
    initialSelected: request.skillId,
    lifecycle,
    viewId: view.data.view_id
  });
}
function WisdomDialogHost({ client }) {
  useSyncExternalStore((listener) => slashDialog.subscribe(listener), () => slashDialog.snapshot(), () => slashDialog.snapshot());
  const token = useRef4(/* @__PURE__ */ Symbol("wisdom-dialog-host")).current;
  useEffect4(() => {
    slashDialog.hosts.push(token);
    slashDialog.emit();
    return () => {
      slashDialog.hosts = slashDialog.hosts.filter((item) => item !== token);
      slashDialog.emit();
    };
  }, [token]);
  const request = slashDialog.value;
  if (slashDialog.hosts[0] !== token || !request) return null;
  return jsx7(Dialog2, {
    open: true,
    onOpenChange: (open) => {
      if (!open) slashDialog.close(request.id);
    },
    children: jsxs7(DialogContent2, { className: "max-w-[48rem] text-(--ui-text-primary)", children: [
      jsxs7(DialogHeader, { children: [
        jsx7(DialogTitle3, { children: "Shared skills" }),
        jsx7(DialogDescription3, { className: "text-(--ui-text-tertiary)", children: "Browse shared skills and check what Install or Update will do. Setup commands require a separate choice." })
      ] }),
      jsx7("div", { className: "max-h-[min(70vh,44rem)] overflow-y-auto border-t border-(--ui-stroke-secondary) pt-4", children: request.error ? jsx7(EmptyState2, { title: "Shared skills unavailable", description: request.error }) : jsx7(WisdomDialogCatalog, { client, request }) })
    ] })
  });
}
function TeamPageHeader({ actions, description, title }) {
  return /* @__PURE__ */ jsxs8("header", { className: "team-page-header", children: [
    /* @__PURE__ */ jsx8("h1", { children: title }),
    description && /* @__PURE__ */ jsx8("p", { className: "team-page-description", children: description }),
    actions && /* @__PURE__ */ jsx8("div", { className: "team-page-actions", children: actions })
  ] });
}
function usePageClient(backend) {
  const epoch = useSyncExternalStore(backend.listen, backend.epoch, backend.epoch);
  const focused = host3.state.focusedSessionOwner;
  const owner = focused ? focused.get() : { connectionId: host3.state.connectionId.get(), profile: host3.state.profile.get() };
  const connectionId = owner?.connectionId;
  const profile = owner?.profile;
  return useMemo2(() => {
    const scope = marketArea && focused ? { connectionId, profile } : null;
    const active = () => Boolean(connectionId && profile && backend.active() && backend.epoch() === epoch);
    return {
      active,
      epoch,
      owner: { connectionId, profile },
      scope,
      outcome: (operation, result, id, agent = profile) => backend.outcome(operation, result, id, agent),
      rest: (path, options = {}) => {
        if (!active()) throw staleError("This agent changed.");
        return backend.rest(path, scope ? { profile: scope, ...options } : options);
      },
      select: (selection, onResult) => {
        if (!active()) return;
        backend.previewSelection = selection;
        backend.previewResult = typeof onResult === "function" ? { ...selection, onResult } : null;
      },
      takeSelection: () => {
        if (!active()) return null;
        const selection = backend.previewSelection;
        delete backend.previewSelection;
        return selection;
      }
    };
  }, [backend, connectionId, epoch, focused, profile]);
}
async function agentView(client, agent) {
  const view = await client.rest("/views", { method: "POST", profile: agent.scope });
  if (view?.profile !== agent.id || view.access !== "ready") throw new Error(copy.agents.unavailable);
  return view.view_id;
}
function packageRequest(skill, operation, agent) {
  const version = operation === "install" ? skill.installVersion : skill.version;
  return { id: skill.id, name: skill.name, reference: skill.id, operation, version, agent };
}
function TeamDiscovery({ client: backend, profile: scope, limit, publish }) {
  const client = usePageClient(backend);
  const { owner: { connectionId, profile }, epoch } = client;
  const gateway = useValue(host3.state.gateway);
  const target = (typeof scope === "string" ? scope : scope?.profile) || profile;
  const available = client.active() && Boolean(client.scope) && gateway === "open" && (!scope?.connectionId || scope.connectionId === connectionId);
  const preview = useQuery3({
    ...queryOptions(["preview", connectionId, profile, target, epoch], async () => {
      const listing = await client.rest("/discover");
      if (!client.active() || listing.profile !== profile || !listing.view_id || !Array.isArray(listing.skills)) return null;
      let rows = listing.skills.filter((row) => row.id && (row.state ?? "active") === "active");
      let targetView2;
      if (target !== profile) {
        const other = await client.rest("/discover?ids_only=true", { profile: { connectionId, profile: target } });
        if (!client.active() || other.profile !== target || !other.view_id || !Array.isArray(other.skills)) return null;
        const eligible = new Set(other.skills.map((row) => row.id));
        rows = rows.filter((row) => eligible.has(row.id));
        targetView2 = other.view_id;
      }
      return { skills: filterTeamSkills(rows.map(teamSkill)), viewId: listing.view_id, targetView: targetView2 };
    }, available),
    refetchOnWindowFocus: "always"
  });
  const { viewId, targetView } = preview.data ?? {};
  const cards = useQuery3(queryOptions(["preview-cards", viewId, targetView, limit], async () => {
    const selected = preview.data.skills.slice(0, limit);
    if (!selected.length) return [];
    const versions = Object.fromEntries(selected.map((skill) => [skill.id, skill.version]));
    const [details, statuses] = await Promise.all([
      client.rest("/discover/cards", { method: "POST", body: requestBody(viewId, { versions }) }),
      targetView && client.rest("/discover/cards", {
        method: "POST",
        profile: { connectionId, profile: target },
        body: requestBody(targetView, { versions, statuses_only: true })
      })
    ]);
    return selected.flatMap(({ id, row }) => {
      if (!Object.hasOwn(details, id) || targetView && !Object.hasOwn(statuses, id)) return [];
      const status = targetView ? statuses[id] : details[id];
      return [teamSkill({ ...row, ...details[id], installation_status: status.installation_status })];
    });
  }, available && Boolean(viewId) && !preview.isFetching && !preview.error));
  useLayoutEffect3(() => {
    let mounted = true;
    const current = () => mounted && available && client.active();
    if (!current() || !cards.data || cards.error || preview.isFetching || preview.error) return;
    publish(cards.data.map((skill) => {
      const action = { update: "update", none: "install", removed: "install" }[skill.install];
      const open = (requested, onResult) => {
        if (!current()) return;
        const version = action === "install" ? skill.installVersion : skill.version;
        client.select({ id: skill.id, target: requested ? { connectionId, profile: target, action, version } : null }, onResult);
        host3.navigate(WISDOM_ROUTE);
      };
      return {
        id: skill.id,
        name: skill.name,
        description: skill.description,
        author: skill.byline,
        category: skill.category?.label,
        icon: skill.category?.icon,
        badge: recommendedLabel(skill),
        usageLabel: teamUsage(skill),
        installed: skill.install === "unavailable" ? void 0 : isInstalled(skill),
        open: () => open(false),
        action: action ? { kind: action, label: actionLabel(skill), run: (onResult) => open(true, onResult) } : void 0
      };
    }));
    return () => {
      mounted = false;
      publish([]);
    };
  }, [available, client, connectionId, target, cards.data, cards.error, preview.error, preview.isFetching, publish]);
}
function TeamSkills({ client, lifecycle, notices, onSettings, onShare, viewId }) {
  const queryClient = useQueryClient();
  const listing = useQuery3(queryOptions(["team", lifecycle.key], () => client.rest("/team")));
  const skills = useMemo2(() => Array.isArray(listing.data?.skills) ? listing.data.skills.map(teamSkill) : null, [listing.data]);
  const [openId, setOpenId] = useState5(null);
  const [initialAgent, setInitialAgent] = useState5(null);
  useEffect4(() => {
    if (!skills && !listing.error) return;
    const selected = client.takeSelection();
    if (!selected) return;
    if (!listing.error && skills.some((skill) => skill.id === selected.id && skill.status === "active")) {
      setInitialAgent(selected.target);
      setOpenId(selected.id);
    } else if (selected.target) {
      client.outcome(selected.target.action, "failure", selected.id, selected.target.profile);
    }
  }, [client, skills, listing.error]);
  const refresh = useCallback2(() => Promise.all([
    queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, "team", lifecycle.key] }),
    queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, "agent-states", lifecycle.key] }),
    queryClient.invalidateQueries({ queryKey: [...ROOT_KEY, "preview", lifecycle.connectionId, lifecycle.profile] }),
    queryClient.invalidateQueries({ exact: true, queryKey: [...ROOT_KEY, "bootstrap", lifecycle.key] })
  ]), [queryClient, lifecycle.connectionId, lifecycle.profile, lifecycle.key]);
  const flow = usePackageReview({ client, lifecycle, viewId, refresh, open: setOpenId });
  const { review, setup, outcome } = flow;
  const close = () => {
    if (initialAgent) client.outcome(initialAgent.action, "cancel", openId, initialAgent.profile);
    setOpenId(null);
    setInitialAgent(null);
    flow.close();
  };
  const team = {
    act: (skill, agent) => flow.start(packageRequest(skill, skill.install === "update" ? "update" : "install", agent)),
    agentFailure: flow.failure,
    admin: listing.data?.admin === true,
    agentState: async (agent, skill) => {
      await agentView(client, agent);
      const detail = await client.rest(`/catalog/${encodeURIComponent(skill.id)}`, { profile: agent.scope });
      return detail?.installation_status;
    },
    applyAgents: (skill, add, remove) => {
      const requests = [
        ...add.map((agent) => packageRequest(skill, "install", agent)),
        ...remove.map((agent) => packageRequest(skill, "uninstall", agent))
      ];
      if (requests.length) flow.start(...requests.map((request) => ({ ...request, batch: true })));
    },
    busy: flow.busy ?? null,
    scope: client.scope,
    key: lifecycle.key,
    initialAgent,
    unavailable: () => client.outcome(initialAgent.action, "failure", openId, initialAgent.profile),
    open: (skill) => setOpenId(skill.id),
    organization: listing.data?.organization || null,
    refresh,
    remove: (skill) => flow.start(packageRequest(skill, "uninstall")),
    rest: (path, options) => client.rest(path, options),
    viewId
  };
  const open = openId && skills ? skills.find((skill) => skill.id === openId) ?? null : null;
  const ours = (value) => value && (value.requestedId ?? value.skill_id) === openId;
  const step = ours(review) || ours(setup.pending) || ours(outcome) ? /* @__PURE__ */ jsxs8("div", { className: "team-review", children: [
    ours(review) && flow.reviewControls,
    ours(setup.pending) && setup.controls,
    ours(outcome) && !ours(setup.pending) ? /* @__PURE__ */ jsxs8(Fragment5, { children: [
      jsx7(OperationOutcome, { kind: { install: "Install", update: "Update", uninstall: "Uninstall" }[outcome.operation], result: outcome.result }),
      /* @__PURE__ */ jsx8(Button6, { onClick: flow.cancelReview, size: "sm", type: "button", variant: "secondary", children: copy.manage.back })
    ] }) : null
  ] }) : null;
  return /* @__PURE__ */ jsxs8(TeamContext.Provider, { value: team, children: [
    /* @__PURE__ */ jsx8(
      TeamPageHeader,
      {
        actions: /* @__PURE__ */ jsxs8(Fragment5, { children: [
          onSettings ? /* @__PURE__ */ jsx8(Button6, { onClick: onSettings, type: "button", variant: "ghost", children: copy.page.settings }) : null,
          /* @__PURE__ */ jsxs8(Button6, { onClick: onShare, type: "button", children: [
            /* @__PURE__ */ jsx8(icons6.Plus, {}),
            copy.page.share
          ] })
        ] }),
        description: copy.page.subtitle(team.organization),
        title: copy.page.title
      }
    ),
    notices,
    /* @__PURE__ */ jsx8(
      TeamDirectory,
      {
        failure: listing.error ? failureText(listing.error) : null,
        onRetry: () => void listing.refetch(),
        skills: listing.error ? [] : skills
      }
    ),
    /* @__PURE__ */ jsx8(TeamSkillSheet, { onClose: close, skill: open, step })
  ] });
}
function WisdomPage({ client: backend }) {
  const client = usePageClient(backend);
  const { connectionId, profile } = client.owner;
  const gateway = useValue(host3.state.gateway) || "unknown";
  const [manualGeneration, setManualGeneration] = useState5(0);
  const tracker = useRef4({ generation: 0, gateway: null, manualGeneration: -1, mounted: true, signature: null }).current;
  tracker.mounted = true;
  const lifecycle = { ...lifecycleFor({ connectionId, profile }, gateway, manualGeneration, tracker), mounted: () => tracker.mounted && client.active() };
  lifecycle.key = JSON.stringify([connectionId, profile, client.epoch, lifecycle.generation]);
  const [tab, setTab] = useState5("team");
  useShareHandoff({ connectionId, profile }, () => setTab("contribute"));
  const available = client.active() && Boolean(connectionId) && gateway === "open";
  const view = useQuery3(queryOptions(["view", lifecycle.key], async () => {
    const current = await client.rest("/views", { method: "POST" });
    if (current.profile && current.profile !== profile) throw new Error(copy.agents.unavailable);
    return current;
  }, available));
  const bootstrap = useQuery3(queryOptions(["bootstrap", lifecycle.key], () => client.rest("/bootstrap"), available));
  useAccountReturn(available && bootstrap.data?.status?.state === "signed_out", () => setManualGeneration((value) => value + 1));
  const surfaces = bootstrap.data?.surfaces || {};
  useEffect4(() => () => {
    tracker.mounted = false;
    tracker.generation += 1;
  }, [tracker]);
  let content;
  if (!available) {
    content = jsxs7("div", { className: "space-y-3", children: [
      jsx7(EmptyState2, { title: "Team Skills unavailable", description: connectionId ? `Gateway is ${gateway}. Reconnect before opening a new review.` : "Desktop did not provide a connection identity. This SDK/backend combination cannot safely route Wisdom operations." }),
      jsx7(Button6, { onClick: () => setManualGeneration((value) => value + 1), type: "button", variant: "secondary", children: "Recheck connection" })
    ] });
  } else if (bootstrap.error || view.error) {
    const error = [bootstrap.error, view.error].find(isAuthError) || bootstrap.error || view.error;
    content = jsxs7("div", { className: "space-y-3", children: [
      jsx7(EmptyState2, { title: isAuthError(error) ? "Ownership must be rechecked" : "Team Skills unavailable", description: isAuthError(error) ? "The backend rejected this owner/view. Cached data was dropped; create a fresh view for the current connection and profile." : failureText(error) }),
      jsx7(Button6, { onClick: isUnavailable(error) ? () => {
        if (bootstrap.error) bootstrap.refetch();
        if (view.error) view.refetch();
      } : () => setManualGeneration((value) => value + 1), type: "button", variant: "secondary", children: isUnavailable(error) ? "Retry" : "Reload with a fresh review" })
    ] });
  } else if (!bootstrap.data || !view.data) {
    content = jsx7(TeamGridSkeleton, {});
  } else if (bootstrap.data.status?.configured !== true || view.data.access && view.data.access !== "ready") {
    const access = view.data.access && view.data.access !== "ready" ? view.data.access : bootstrap.data.status?.state;
    content = jsx7(AccountAccess, { client, lifecycle, state: access });
  } else {
    const pending = (bootstrap.data.status.pending_operations || []).filter((row) => tab === "contribute" ? row.kind === "publication" : row.kind !== "publication");
    const notices = pending.length ? jsx7("div", { className: "team-page-section", children: pending.map((row) => jsx7(OperationOutcome, {
      kind: { publication: "Publication", install: "Install", update: "Update", wisdom_setup: "Setup" }[row.kind] || "Action",
      result: {
        ...row,
        phase: row.phase || row.stage,
        detail: "An earlier action has not finished. Open a terminal and run hermes wisdom status --json to check its current state before trying again."
      }
    }, row.operation_id)) }) : null;
    const settings = surfaces.notification_settings === true;
    if (tab === "team" || tab === "settings" && !settings) {
      return jsx7("div", { className: pageClass, "data-page-surface": "", children: jsx7(TeamSkills, {
        client,
        lifecycle,
        notices,
        viewId: view.data.view_id,
        onSettings: settings ? () => setTab("settings") : null,
        onShare: () => setTab("contribute")
      }, lifecycle.key) });
    }
    content = jsxs7(Fragment4, { children: [notices, tab === "settings" ? jsx7(Settings, { bootstrap: bootstrap.data, client, lifecycle, viewId: view.data.view_id }) : jsx7(Contributions, { client, lifecycle, viewId: view.data.view_id, shareSuggestions: surfaces.share_suggestions === true })] });
  }
  const sub = { contribute: copy.page.share, settings: copy.page.settings }[tab];
  return jsxs7("div", { className: pageClass, "data-page-surface": "", children: [
    jsx7(TeamPageHeader, {
      title: sub || copy.page.title,
      actions: sub ? jsx7(Button6, { onClick: () => setTab("team"), type: "button", variant: "ghost", children: copy.page.back }) : null
    }),
    jsx7("main", { className: "team-page-section", children: content })
  ] });
}
var plugin_default = {
  id: PLUGIN_ID,
  name: "Team Skills",
  description: "Share, browse, install, and update team skills with exact review.",
  defaultEnabled: false,
  register(ctx) {
    let active = true;
    let warmed = false;
    let warming = null;
    const client = { active: () => active, rest: async (...args) => {
      const started = epoch;
      const send = () => {
        if (!active || started !== epoch) throw staleError("This agent changed.");
        return ctx.rest(...args);
      };
      while (!warmed) {
        if (warming) {
          await warming;
          if (!active || started !== epoch) throw staleError("This agent changed.");
        } else {
          const first = Promise.resolve().then(send);
          warming = first.then(() => {
            warmed = true;
            warming = null;
          }, () => {
            warming = null;
          });
          return first;
        }
      }
      return send();
    } };
    const openDiscovery = (draft) => {
      if (!active) return draft;
      const parsed = parseWisdomDiscovery(draft?.text);
      if (!parsed) return draft;
      const captured = captureDialogOrigin();
      const id = slashDialog.revision + 1;
      const route = captured.origin.connectionId && captured.origin.profile ? `connection ${captured.origin.connectionId}, profile ${captured.origin.profile}` : "the focused chat owner";
      slashDialog.open({
        ...parsed,
        id,
        origin: captured.origin,
        error: captured.routable ? null : `Hermes Desktop cannot safely route this dialog to ${route} because plugin REST currently follows connection ${captured.active.connectionId || "unavailable"}, profile ${captured.active.profile}. No request was made. Switch the active profile to the focused chat or use the normal command outside this dialog.`
      });
      return null;
    };
    let epoch = 0;
    client.intents = /* @__PURE__ */ new Map();
    const listeners = /* @__PURE__ */ new Set();
    client.epoch = () => epoch;
    client.listen = (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    };
    client.outcome = (operation, result, id, profile) => {
      const pending = client.previewResult;
      if (!active || !pending || pending.id !== id || pending.target?.action !== operation || pending.target.profile !== profile) return;
      delete client.previewResult;
      pending.onResult(result);
    };
    const invalidate = () => {
      epoch += 1;
      delete client.previewSelection;
      delete client.previewResult;
      listeners.forEach((listener) => listener());
    };
    const stop = [host3.state.profile, host3.state.connectionId, host3.state.gateway].map((atom) => atom.listen(invalidate));
    const focused = host3.state.focusedSessionOwner;
    if (focused) {
      let previous = focused.get();
      stop.push(focused.listen(() => {
        const owner = focused.get();
        if (previous?.connectionId !== owner?.connectionId || previous?.profile !== owner?.profile) invalidate();
        previous = owner;
      }));
    }
    ctx.onDispose(() => {
      active = false;
      epoch += 1;
      stop.forEach((dispose) => dispose());
      slashDialog.close();
    });
    if (globalThis.document) {
      const style = document.createElement("style");
      style.dataset.plugin = "collective-wisdom";
      style.textContent = team_default;
      document.head.append(style);
      ctx.onDispose(() => style.remove());
    }
    const page = { id: PAGE_ID, title: copy.page.title, render: () => jsx7(WisdomPage, { client }) };
    const location = marketArea ? [{ ...page, area: marketArea, data: {
      label: copy.card.team,
      sharedBy: copy.card.yourTeam,
      discover: (props) => /* @__PURE__ */ jsx8(TeamDiscovery, { ...props, client })
    } }] : [
      { ...page, area: ROUTES_AREA, data: { path: WISDOM_ROUTE } },
      { id: "nav", area: SIDEBAR_NAV_AREA, order: 60, data: { codicon: "library", label: page.title, path: WISDOM_ROUTE } }
    ];
    const contributions = [
      ...location,
      { id: "open", area: PALETTE_AREA, data: { id: "collective-wisdom.open", label: "Team Skills: Open", keywords: ["team", "skills", "wisdom", "catalog", "install", "share"], run: () => host3.navigate(WISDOM_ROUTE) } },
      { id: "slash-dialog", area: COMPOSER_AREAS.top, render: () => jsx7(WisdomDialogHost, { client }) },
      { id: "slash-middleware", area: COMPOSER_AREAS.middleware, order: 40, data: { handler: openDiscovery } }
    ];
    const directiveArea = typeof pluginSdk.TRANSCRIPT_DIRECTIVE_AREA === "string" ? pluginSdk.TRANSCRIPT_DIRECTIVE_AREA : null;
    if (directiveArea) {
      contributions.push({ id: "share-card", area: directiveArea, data: {
        name: SHARE_DIRECTIVE,
        render: (props) => jsx7(ShareSuggestionCard, { attrs: props?.attrs, client, sessionId: props?.sessionId, streaming: props?.streaming === true })
      } });
      contributions.push({ id: "install-card", area: directiveArea, data: {
        name: INSTALL_DIRECTIVE,
        render: (props) => jsx7(InstallSuggestionCard, { attrs: props?.attrs, client, sessionId: props?.sessionId, streaming: props?.streaming === true })
      } });
      const timers = { handle: null };
      const checkIn = () => {
        if (active) client.rest("/suggestions/desktop-card", { method: "POST" }).catch(() => void 0);
      };
      const renew = () => {
        checkIn();
        timers.handle = active ? setTimeout(renew, CHECK_IN_MS) : null;
      };
      renew();
      const unlisten = host3.state.profile?.subscribe?.(checkIn);
      const unlistenGateway = host3.state.gateway?.subscribe?.(() => {
        if (host3.state.gateway.get?.() === "open") checkIn();
      });
      ctx.onDispose(() => {
        clearTimeout(timers.handle);
        for (const stop2 of [unlisten, unlistenGateway]) if (typeof stop2 === "function") stop2();
      });
    }
    ctx.registerMany(contributions);
  }
};
export {
  plugin_default as default
};
