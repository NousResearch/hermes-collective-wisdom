# Collective Wisdom features

This document describes the current plugin-only implementation. Historical milestone
inventories and superseded reliable-delivery designs are intentionally omitted.

## Release scope

The current release is skill sharing with automatic share suggestions: Hermes may propose
one of a person's own skills, that person chooses whether to share it, and teammates choose
to install it. `hermes_wisdom_plugin/release_scope.py` names the surfaces the plugin
registers (`ACTIVE = AUTO_SUGGEST`: manual sharing plus automatic share suggestions).
Candidate-based recommendations and proactive notices stay dormant.

Registered: `hermes wisdom` setup, status, catalog, `top`, `share-suggest`,
`share` and its preparation, publication and recovery commands, installation,
updates, setup approval and uninstall; private `/wisdom` help, status, catalog,
`top`, `share-suggest`, `share`, install, update and uninstall reviews with terminal handoffs; the private `/wisdom` dispatch hook; and the Desktop
catalog, installed and contribute pages. On a host with `ctx.fork_session` or
`ctx.side_question`, also
`hermes wisdom suggestions`, private `/wisdom suggestions`, the `on_skill_lifecycle`,
`post_tool_call` and `post_llm_call` hooks and the `wisdom_share_suggestion` tool;
on a host with `ctx.fork_session`, also the auxiliary task
`hermes_collective_wisdom_share_suggest`.

Implemented but not registered in this release: qualification capture and the
candidate-based proactive sharing suggestions, proactive notices and recommendations, notification settings
and mute, automatic update maintenance, the three model tools, the refinement
auxiliary task, and model-written editorial copy. Preparation uses the skill's own
name and description. Widening `ACTIVE` to `FULL` restores these surfaces; their
tests run under the `full_release_scope` fixture.

## Optional Team skill-catalog provider

With `ctx.register_skill_catalog` and an explicit `skills.catalog` grant, the plugin registers
one `team` provider for Desktop Capabilities → Skills and authenticated HTTP. No registrar or no
grant means no new source or changed legacy behavior. No `hermes skills` CLI leaves are added.

Discovery, exact preview and local installed state use existing Wisdom services. Generic review,
confirm, reviewed and operation status retain the same native receipt and full finding binding.
Uninstall also has a durable owner-bound review. Local commit uses the core mutation facade;
Gateway reconciliation runs after the writer hold is released. Pending outcomes carry a local
revision and no terminal outcome, and completed operations replay without touching reused paths.
Native Wisdom effects enter the same facade when available.

Known ineligibility hides the source; Gateway failure reports unavailable. Disable makes installs
ordinary local skills. Re-enable keeps every owned tree with an active record managed, edited or
not, as Hermes does for bundled and hub skills; a missing tree reports removed and an unsafe one
unavailable. Author-source enrollment is metadata-only, not a catalog claim. A catalog update or
uninstall of an edited skill adds one `local_edits` finding that must be acknowledged: the update
keeps the edited copy in the Hermes skill archive (`.archive/collective-wisdom/<id>/<slug>`, the
folder uninstalled trees use, excluded from skill discovery and restorable by Hermes) before the
team version replaces it, the uninstall moves the skill including the edits to that archive. A
restore lands at `<skills>/<slug>` beside the team skill and must be renamed before either
resolves by name again, and with several archived copies of one slug the restore takes the first
it finds, so the folder to take is the one the review named.
Setup approval remains independent of installation.

Each account and team keeps its own installation identity. Returning to the original
account restores its own records. A foreign record shows **Installation status unavailable**
with no catalog actions, even if its files are still on disk. The plugin does not adopt
those records or rotate a device automatically after a conflict or revocation.

## Supported workflows

- Use the Hermes Nous account and inspect access. `setup` is an alias for `status`.
  `hermes wisdom status --json` also carries a read-only `device_summary`: counts of the
  suggestions and install, update and uninstall operations this profile already recorded
  locally. It sends nothing, writes nothing and names no skill (see
  [Local device summary](#local-device-summary)).
- Browse and inspect the organization catalog.
- Install a checked exact version with one explicit Install action; inspect details
  optionally, choose whether to run separately disclosed setup commands when present,
  and remove managed installs.
- Check, review, and apply updates while protecting local edits and sensitive
  capability changes. Explicit bounded maintenance may apply only policy-authorized
  automatic updates.
- Record deterministic local usage/refinement signals and qualify contribution
  candidates using fixed thresholds (not registered in this release).
- Prepare owner-private contribution drafts, edit and re-review their exact files and
  hashes, submit them according to server policy, inspect status, reopen conflicts,
  and decline private drafts.
- Terminal `share <skill>` composes preparation, exact-hash review and submission
  behind one Share choice, with separate scanner-warning acknowledgement and
  prompt-free `--yes --json` automation. Retained unfinished operations are not resent.
- Private Slack/Telegram `/wisdom share <local-skill>` opens the same owner-bound
  preparation and review flow for non-CLI operators. It never publishes from the
  command itself. The explicit native **Share** action remains required.
- `hermes wisdom top` and private `/wisdom top [page]` rank the owner's own local
  skills by Hermes-recorded usage (uses, edits, last used, name) and label skills
  already shared. Only the CLI, TUI, Desktop and private messaging chats are
  answered; groups, channels and webhook/API routes are refused without naming
  skills. Usage and candidate skills are read lazily from Hermes core
  `tools.skill_usage` behind a capability probe, and every listed skill resolves
  through the same profile-fenced resolver `share` uses.
- Private `/wisdom share-suggest`, only when the user runs it, starts one normal
  Hermes turn in the same conversation through `PluginContext.inject_message`,
  listing up to 30 top skills and asking for up to 10 ranked suggestions with the
  exact share command for that surface (`/wisdom share <skill>` in admitted
  Telegram/Slack private chats, otherwise `hermes wisdom share <skill>`). The model
  may read skill files and is told not to run share or publish commands.
  Without injection (no `allow_gateway_injection`, or no identifiable session) it
  replies with the ranked list and a ready-to-send prompt. The terminal command
  prints the first `top` page and points to the chat command.
- After exact successful publication proof, register the unchanged author source in
  place for managed teammate updates. Failed local registration remains separately
  recoverable and never changes the remote publication result.
- Use Desktop management pages and private Slack/Telegram `/wisdom` commands for
  explicit catalog, install, update, setup, and publication reviews. Settings
  reviews are not registered in this release.

Every effect rechecks profile/account/organization ownership, entitlement, and the
reviewed content. A notification, model message, button opening a review, or prior
setup approval cannot authorize a later effect.

## Best-effort proactive notices

Not registered in this release. On supported private Desktop and messaging surfaces, an end-of-turn hook may perform
a bounded feed poll on each eligible turn and emit one deterministic human-facing notice.
CLI/TUI instead append one candidate-only suggestion to the current answer after
a verified skill load qualifies. This transform precedes final turn outcome: a
subsequently failed recovered answer may still contain the suggestion. It does not
claim whole-turn success or grant publication consent. Other unsupported clients
receive no proactive notice; their explicit commands remain available.

The notice path:

1. returns early when no renderer is available;
2. uses an owner-local cursor, bounded deduplication, and last-offered markers;
3. reads Gateway policy, mute, and suppression before rendering;
4. preserves the cursor on feed failure and never advances past unconsumed pagination;
5. calls the surface directly, without model assessment or history injection; and
6. treats renderer failure as a missed notice, never as a failed agent turn.

There is no delivery claim, settlement, outcome report, delivery/operation outbox,
advisory lease, liveness registry, rescue queue, retry worker, synthetic continuation,
or exact cross-device delivery cap. Opening a notice starts the ordinary explicit
review. It never grants consent.

## Install suggestions from the org-recommended pool

The same background fork may judge whether a team skill the organization marked
Recommended, and the profile has not installed, would have helped the session's work.
`hermes_wisdom_plugin/install_suggest.py` builds the pool from one owner-checked
discovery read: the Gateway listing's `recommendation` per skill (the org recommended
tier: `version`, `source` `admin_approval` or `open_policy`, `set_at`), filtered to
active skills whose local status is `not_installed` (installed, removed on purpose, a
local skill of the same name and an unreadable status stay out), not chosen Never, this
recommended version not yet judged, and not declared for another platform in the
recorded manifest (a hint; the install review gates). Most recently recommended first,
then most installed. Each check carries at most eight of them to the fork, after the
entries this session already judged are removed, so a skill ranked past the cap is
reached on a later check. Empty without team read access or on any Wisdom failure.

The pool reaches the fork as one prompt section (slug, recommended version, clipped
description; never ids, hashes or session content) and the fork may call
`wisdom_install_suggestion` once for one listed skill. Entries the fork did not pick are
judged for that session only, in memory: durable memory holds what was shown and what the
owner decided, so another session of the profile is asked about the same recommended
version again. The install daily limit (`install_suggest_daily_limit`, default 1, its own
counter beside the share limit) is checked before the fork; a closed day means the pool is
neither read nor judged. The Gateway rows come through the shared listing cache with a 15
minute bound for this reader (one walk per quarter hour per owner binding); local
installation status is read every time.

The fork's pick becomes one card (`hermes_wisdom_plugin/install_suggest_card.py`,
`AutoSuggest._deliver_install`), after the recommended row is reread by Gateway skill id
(still active, still recommended at exactly that version, still `not_installed` here;
anything else drops the pick with no card) and the install day is reserved. "Your team
recommends <slug>", the author description, Hermes's reason, and three choices: Not now
(this recommended version is not suggested again), Install, Don't suggest this skill again
(the team skill is suppressed until `/wisdom suggestions allow install:<slug>`). Desktop
renders it from the `::wisdom-install{id=...}` transcript directive through the same
`GET/POST /suggestions/<id>` routes as the share card; Slack and Telegram get the
`install_suggest` OperationCard in the private chat; CLI and TUI get the text card with
`hermes wisdom install <id>@v<N>` and `/wisdom suggestions dismiss|never install:<slug>`;
a host without cards is asked with one injected turn, whose live `wisdom_install_suggestion`
call shows the pending card and never proposes. Install rereads the row again, then turns
the card into the normal install review in place: files, compatibility, scanner verdict and
findings, the acknowledgement bound to the exact findings, and the executor behind the
reviewed receipt (`POST /install/review` and `/install/confirm` on Desktop,
`request_install` natively). A recommendation that changed since the card was shown closes
it with "Nothing was installed". No path installs without the review. Only a shown card
marks `(skill id, version)` asked; a card that could not be sent blocks the install day
and marks nothing. Every step is recorded in the install suggestion log
(`wisdom-install-suggest`, keyed by Gateway skill id and version, separate from the share
log), read by `hermes wisdom suggestions` beside the share log.

On unless `install_suggest` is explicitly `false` when the plugin loads (read as
`auto_suggest` is); `false`, the install tool is not registered, so every session's tool
list and the share fork are byte for byte what they were. Fork only: the tool registers
only on a host with `ctx.fork_session` that accepted the auxiliary task, and the pool is
wired on exactly that condition; the side question has no install path. Design and slices:
`SPEC.md` of the install-suggestions lane.

## Automatic share suggestions

A current team account with `wisdom:read` can receive local suggestions without an
installation identity. Candidate inspection rechecks the account binding before and
after reading local skill facts, then again after the model verdict. It creates no
installation identity and uploads no skill bytes. Existing capability grants,
attended-session cadence, daily limit, opt-outs and Never suppression still apply.

Signed-out suggestions consider only personal skills. Share opens **Connect with Nous**.
Returning after Hermes sign-in opens the original card's exact-package review if the
skill, session and authority are still current. Cancel leaves the skill unshared.
Scanner acknowledgements and publication remain separate explicit approvals. A valid
account without team access receives no suggestions or login prompts.

`hermes_wisdom_plugin/auto_suggest.py` and `auto_suggest_card.py`. Registered only
when the release scope has `auto_suggest` and the host offers `ctx.fork_session`
(Hermes with plugin session forks) or `ctx.side_question` (plugin side questions);
otherwise nothing is registered and manual sharing is unchanged. Both methods are
detected at register time. `plugin.yaml` declares four capabilities:
`llm.session_fork`, `llm.side_question`, `conversation.cards` and `skills.catalog`, so one
consent covers every path. Hermes releases that do not know an id ignore it with a warning.
How the grants are collected depends on the host. A host with install-dialog capability
approval lists the declarations in the Desktop install confirmation and grants the known ones
together on Install, through the same writer the CLI uses, without per-capability choice. Other
hosts ask on install, enable and update (only when the declared set changed), on an interactive
terminal only, so a fresh Desktop install there grants nothing until
`hermes plugins enable collective-wisdom` runs in a terminal. Grants are stored as
`plugins.entries.<id>.granted_capabilities`. Core issues the `post_llm_call`
`side_question_token` (it backs one side question or one fork) only to a loaded
plugin that declares and was granted one of them, and never on unattended turns.

Which path runs is decided per turn, from the grants:

| `ctx.fork_session` + `llm.session_fork` | `ctx.side_question` + `llm.side_question` | Path |
|---|---|---|
| yes | any | session fork |
| no | yes | side question |
| no | no | off |

When the host refuses a fork (`fork_session` returns None or raises), the same turn asks by side
question when `llm.side_question` is granted, with the same token. A refused fork may already
have spent that token: no answer then leaves the skill pending, not declined. The process uses
the side question from then on. A restart tries the fork again. The isolated plugin host
(`plugins.isolation: host`) cannot provide native messaging or session forks. The plugin
skips unavailable native registrations so supported surfaces can still load.

Cadence:

1. Off when `skills.creation_nudge_interval <= 0`,
   `auxiliary.background_review.enabled` is false, the plugin setting
   `auto_suggest` is false, or neither path above is available.
2. Candidates come only from `on_skill_lifecycle` facts with provenance `local` or
   `agent_created` (never team-installed `org:skill` names, bundled or Hub skills):
   created or patched in the session, or loaded and among the owner's top 30 by
   usage. `InvocationService.share_candidate` must resolve the skill as the owner's
   own and fingerprint it under the share path rules; skills already shared are
   skipped (update suggestions are a separate policy layer).
3. Fire point: `post_llm_call` of a later attended turn of the same session that
   carries `side_question_token`. When the hook also carries `review_signals`,
   the check fires only on a turn where `skill_review_due` is true,
   `background_review_enabled` is true and `skill_nudge_interval` is positive: the
   exact decision core uses for its own skill review. Without `review_signals`
   (older hosts) it fires after at least `creation_nudge_interval` tool calls
   (counted with `post_tool_call`) since the last check in that session. At most
   `auto_suggest_daily_limit` (default 1) per profile per day; a skill revision
   (content hash) is asked about once; a suppressed skill is never asked about.
4. Session fork: on a daemon thread, `ctx.fork_session(token, prompt,
   tools=("wisdom_share_suggestion",), max_iterations=4, timeout=300,
   task="hermes_collective_wisdom_share_suggest")`. The prompt lists up to three
   viable candidates (name, why, description, usage counts) and asks the fork to
   call the tool for at most one. The auxiliary task is registered with
   `inherit_from="background_review"`; `auxiliary.hermes_collective_wisdom_share_suggest.*`
   overrides it. Inside the fork the tool receives `turn_origin="plugin_fork:<id>"`
   and only then may propose: only a skill the running fork was offered, and only
   once per fork; any other origin, a second call or an unoffered skill is refused.
   The proposal records a yes verdict with the fork's reason and goes to step 5. A
   fork that ends `ok` without a proposal records no for every offered revision; a
   `cancelled`, `timeout`, `budget_exhausted`, `refused:*`, `None` or still-`deferred`
   fork (waited 330 s, then cancelled) records `not_asked` and leaves the skills for
   a later due turn. Core cancels the fork when the session's next live turn starts.
   Side question: the token is redeemed on a daemon thread with a 20 s timeout. The
   question carries only the first candidate's name, description and usage counts
   and asks for JSON `{"share": bool, "reason": str}`; anything but the boolean
   `true` is no.
5. Yes delivers the suggestion. On a Hermes with plugin conversation cards
   (`ctx.post_card`, feature-detected at register time) whose user granted
   `conversation.cards`, the suggestion is posted as a card and no model turn runs
   (see "Posted cards" below). Otherwise it injects one user turn (origin for
   messaging, `session_key` for TUI/Desktop, the REPL queue for the CLI) asking the
   model to call `wisdom_share_suggestion`.
   Called by the live agent (no `turn_origin`), the tool never proposes anything.
   That tool claims the one pending suggestion of the same conversation exactly
   once and shows the card: a native Slack/Telegram card in private chats, or a
   text card in the CLI, TUI and Desktop. On Desktop, while the Desktop plugin has checked
   in for the profile (`POST /suggestions/desktop-card`, every 4 minutes, valid 10), the tool
   instead returns the transcript directive `::wisdom-share{id="<id>"}`; the plugin renders it
   as the same three-choice card, with the messaging card's copy, bound to the chat the
   suggestion was made in (`GET /suggestions/{id}`, `POST /suggestions/{id}/choice`, route
   group `suggestions`; the candidates tab stays off). Share prepares the private draft and
   the card walks its share review in place, through the Contribute page's own review routes:
   skill, description, files and checks with Cancel and **Share**; Share publishes and the card
   settles to **Shared** with a catalog link, or to the retained outcome. Cancel keeps the draft
   (choice `keep`). Each file expands to its exact inert contents. Local scanner warnings and
   Gateway advisories render their findings and only their required acknowledgement inline;
   clean checks add no checkbox. One **Share** binds the displayed package and findings to the
   existing publication receipt before confirming. **Open in Wisdom** is optional. Cancel after a
   Gateway advisory retains the private upload and offers **Resume review** in the same card.
   A skill that cannot be
   shared as written says why in the card, with Retry. A reloaded chat shows the same state
   (review, kept, or the retained publication outcome). When injection is denied or unavailable,
   nothing is recorded as dismissed and no further attempt is made that day.

The card asks "Share it with your team?" and offers exactly **Not now** and **Share**
(primary, rightmost) in one right-aligned row, with **Don't ask again for this skill** as a
text link below. Telegram rich messages render that link as a borderless `style="link"`
button and right-align both rows; the plain Telegram keyboard and Slack, which have neither,
show it as a normal button on its own row. Share turns the card into the normal
`/wisdom share` review in place; Not now dismisses that content hash; Don't ask again
suppresses the skill until `/wisdom suggestions allow <skill>`. Choices are owner-bound and applied once
through the native review record; stale or forged controls are refused. Group chats
never get a suggestion.

### Posted cards (no model turn)

`hermes_wisdom_plugin/card_delivery.py` (`CardPoster`) wraps the host's
`ctx.post_card(card, *, session_key)` and is ready only when the host has the method and
`has_capability("conversation.cards")` is true; `plugin.yaml` declares that capability, and
Hermes releases without it ignore the id. When ready and the route has a `session_key`,
`AutoSuggest._deliver` stores the suggestion already `presented` (the Desktop card stays open
24 hours, others 30 minutes) and, inside the same unload fence and after the same daily-limit
reservation:

| Surface | What is posted |
|---|---|
| Desktop / Webapp | `{id, text: local_card, directive: {name: "wisdom-share", attrs: {id}}}`; the Desktop plugin renders the same three-choice card it renders for the tool's directive (`GET /suggestions/{id}`, `POST /suggestions/{id}/choice`) |
| TUI / classic CLI with a session key | `{id, text: local_card}` (core prints it) |
| Slack / Telegram private chat | the native card through `present_auto_suggest` (this plugin's adapters), then `{id, text: "Hermes thinks <skill> could help your team. Share it with your team?"}` so core records the card in the session history; core sends nothing to the platform |

The decision is recorded as `shown` with the surface and `via: "card"`. A card core refused
(`ok: false`, any error but `timeout`, or a raise) was not written: the row goes back to
`pending` and today's injected turn runs instead. A `timeout` may have been written, so it is
recorded `shown` with `uncertain: true` and not delivered a second way. A native card that
could not be sent records `not_shown` (`card_unavailable`) and blocks retries that day, as a
denied injection does. Hosts without `ctx.post_card`, without the grant, or a classic CLI
session with no session key keep the injected turn and the tool path unchanged. A card is
display-only: the model is told only that Collective Wisdom posted a card with that id
(`[collective-wisdom posted a card <id>]`) and never reads its text or attrs; no model call
remains on this path.
Ordering is core's: the card waits at the session's turn boundary and does not stop the
background review.

`CardPoster` is the seam for every card raised by background work, not only share
suggestions. Install suggestions raised from the background skill review are session-bound
and post through it the same way (their own directive and record). Promotion suggestions from
the curator run outside any conversation and need owner targeting, which core does not offer
yet; until it does they have no delivery, and `CardPoster.post` refuses a call with no
`session_key`.

Every step (candidate, asked, verdict, injected, shown, not shown, check stopped,
choice) is recorded with a timestamp in the plugin state key `wisdom-auto-suggest`, read by
`hermes wisdom suggestions` and private `/wisdom suggestions`.

## Local state

The plugin uses the host-injected PluginState namespace. Each retained domain owns a
small JSON record:

- device, setup and publication records;
- qualification counters and candidates;
- notice cursor and bounded offer markers;
- explicit native review records;
- automatic share suggestion choices and decisions (`wisdom-auto-suggest`);
- install suggestion candidates, verdicts and recorded picks (`wisdom-install-suggest`); and
- managed install/update records owned by the install subsystem.

Shared timestamps use one short aggregate read-modify-write lock. No network call,
rendering wait, or package operation occurs while that lock is held. The plugin has no
SQLite schema, migration, importer, compatibility store, or dual-write path.

## Local device summary

`hermes wisdom status --json` adds `device_summary`, read from the three records above
without a lock, a write, a sign-in or a network call. The human `status` text is
unchanged. It is scoped to this profile on this device (`scope`, `sent: false`) and holds
counts only: no skill names, IDs, sessions, accounts or operation IDs.

- `share_suggestions` and `install_suggestions` split each log into `delivery` (`shown`,
  of which `shown_uncertain`; `chat_turns_started`, a request for a model turn, whose card
  is counted under `shown` only if it appears; `not_shown` by reason), the owner's
  `choices` (`share`/`install`, `dismiss`, `never`, `allow`) and `outcomes` (install only:
  `installed`, `not_installed` by reason; `null` for shares, whose result lives with the
  publication). Every record is counted once, so the groups add up to `window.records`.
- `window` gives the record count, the retention `limit` (200 per suggestion log), the
  first and last timestamps, and `complete: false` once the log is full and older records
  may have been dropped. Counts are recorded events, not distinct suggestions or people.
- `operations` counts the install, update and uninstall journal per kind as `pending`,
  `succeeded`, `refused` (a terminal Gateway refusal) or `other`, plus `other_kinds`. A
  `pending` row may be in progress or abandoned; the recovery command is in
  `pending_operations`. The journal is not pruned (`limit: null`). It includes records of
  every account that used this profile.
- `checks` counts Hermes's own steps before a suggestion (`candidate`, `asked`,
  `not_asked`, `verdict`); unrecognized records go under `other_events`.
- A record that cannot be parsed is reported as `{"state": "unknown"}` rather than guessed.

Nothing here detects anything remotely. Team-wide adoption, failure or uninstall counts need
Gateway, Portal or Hermes changes.

## Surface boundaries

- Terminal commands are the complete explicit workflow and recovery surface.
- Slack and Telegram support private `/wisdom` commands and actor/route-bound review
  callbacks. Group-sensitive effects are rejected.
- Desktop uses its supported turn event, plugin REST namespace, notification API,
  and Collective Wisdom page. Discovery slash commands open an SDK dialog through
  composer middleware, reusing the same catalog and exact package review components.
- CLI/TUI chat offers newly qualified local candidates in answer text, with a
  terminal-only private draft review handoff. Unsupported/non-gateway clients do
  not receive proactive notices.
- Dashboard/full embedded parity, Agent/Gateway core changes, and a separate daemon
  are out of scope.

## Reviewed native flow

Private Slack/Telegram notices now open the existing actionable review flow. Sharing
and install/update invitations separate read-only details from exact-content consent;
complete review pages stay within provider limits without trimming approved objects.

## Verification boundary

Automated tests are offline and disposable. Live Gateway publication, installation,
or credentialed messaging journeys require separate authorization and evidence.
See `docs/TESTING.md` for current commands and recorded acceptance boundaries.
