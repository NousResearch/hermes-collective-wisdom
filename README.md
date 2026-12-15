# Collective Wisdom for Hermes Agent

> Official [Hermes Agent](https://github.com/NousResearch/hermes-agent) plugin from Nous Research.

Collective Wisdom lets a team share the Hermes skills that work for them. An author shares a local
skill after one exact review, and it appears in the team's skill library in Nous Portal. Teammates
find it in the Portal or in Hermes and install that exact version. Hermes suggests sharing on its
own: with the host capabilities granted, it notices a skill you created or use often and asks in
your private chat whether your team would benefit from it. You can also rank your own most-used
skills and ask for suggestions. Publishing always needs your explicit Share.

You stay in control at every step:

- Installing the plugin uploads nothing and enrolls nothing.
- Every share is one review of the exact files that will be published.
- Every install is one exact version, and declared setup commands never run without a separate approval.
- Nothing leaves your machine in the background: a share suggestion is a local review you can decline, and sharing, installing and enrolling each wait for your explicit approval.

## Requirements

- Hermes Agent 0.21.5 or newer. This is the base compatibility floor. How much of the flow runs
  without a terminal depends on the host build, see [Host compatibility](#host-compatibility).
- A Nous account in a team that has Collective Wisdom enabled. Personal accounts do not have access.
- Linux or macOS for installing skills. Windows is not supported for managed skill installation.
- Native Slack and Telegram cards need the Hermes process. Under `plugins.isolation: host`,
  supported host surfaces may still load, but the optional Slack/Telegram registrations are skipped.
  The Team Skills catalog also requires a host that provides the skill-catalog registrar.

## Install

In Hermes Desktop on a host with install-dialog capability approval, open **Capabilities → Plugins**
and install `NousResearch/hermes-collective-wisdom` from Git. The confirmation lists the plugin's
declared capabilities, and **Install** grants all the ones the host knows together. There are no
per-capability checkboxes, and Cancel installs nothing.

From a terminal, on any supported host:

```bash
hermes plugins install NousResearch/hermes-collective-wisdom --enable
```

Install clones the repository's default branch, prepares the plugin's Python dependencies, enables
the plugin and then shows the next step, `hermes wisdom setup`. Installing or enabling the plugin
never runs setup. Plugins are installed per profile: add `-p <profile>` after `hermes` for another
profile. Start a new Hermes session afterwards. If you use the messaging gateway, also run
`hermes gateway restart`.

On a host without install-dialog capability approval, including Hermes v1.0.0, a Desktop install
grants no capabilities. Approve them in a terminal before expecting suggestions from Hermes:

```bash
hermes plugins enable collective-wisdom
```

Until then the plugin works through its manual commands and suggests nothing.

## Update

```bash
hermes plugins update collective-wisdom
```

Update pulls the latest commit of the branch you installed and asks you to approve any new
capabilities the plugin declares. Then start a new Hermes session, and run `hermes gateway restart`
if you use the messaging gateway.

## Host compatibility

The `0.21.5` floor is the base requirement. Three host integrations decide how much of the flow
runs without a terminal. Existing grants are kept across updates. The rows below describe a fresh
profile.

| Host build | Fresh Desktop install and suggestions | Team skills |
|---|---|---|
| Install-dialog capability approval | The install confirmation lists the declared capabilities and Install grants the known ones together. Suggestions from Hermes can run at once. | Unchanged by this integration. |
| Without it, including Hermes v1.0.0 | A fresh Desktop install grants no capabilities. Run `hermes plugins enable collective-wisdom` in a terminal and approve them there. | Unchanged by this integration. |
| Plugin Skills API and Desktop source integration | Unchanged by this integration. | After the `skills.catalog` grant and enrollment, **Team skills** appears in Capabilities → Skills with exact reviews for install, update and uninstall. |
| Without it, including Hermes v1.0.0 | Unchanged by this integration. | `skills.catalog` is unknown to the host, which ignores it with a warning. Use the Wisdom page and `hermes wisdom browse`. |
| Without plugin session forks or side questions | Hermes ignores `llm.session_fork`, the plugin registers no suggestion check and suggests nothing. Manual commands work. | Unchanged by this integration. |

Hermes v1.0.0, the current stable release, has direct conversation cards. It does not have
install-dialog capability approval or the plugin Skills catalog API. On that release, approve
capabilities in a terminal and browse team skills on the Wisdom page.

The plugin declares `llm.session_fork`, `llm.side_question`, `conversation.cards` and
`skills.catalog`. A granted session fork is preferred, a granted side question is the fallback, and
without either there are no suggestions. Direct cards need `conversation.cards`, otherwise a short
injected turn shows the card.

## Sign in and enable

Collective Wisdom uses the Nous sign-in Hermes already has. Check it, and sign in if needed:

```bash
hermes auth status nous
hermes auth add nous          # only if you are not signed in
```

Then enable Collective Wisdom for this profile:

```bash
hermes wisdom setup
```

Setup shows what data leaves your machine (see [Privacy and data use](#privacy-and-data-use)) and
registers the profile with your team after you accept. You can wait until you choose **Share** on
a suggestion: a current team sign-in with read entitlement can receive local suggestions before
enrollment. Share opens the versioned disclosure in the same Desktop card or private Slack/Telegram
chat, then resumes the exact-package review after acceptance. Cancel leaves the skill unshared.
No installation identity or skill upload is created by a background suggestion.

Changing account or team needs fresh enrollment. Other `hermes wisdom` and `/wisdom` commands
(except `status`, `help`, `top` and `share-suggest`, which work without setup) retain the setup
handoff, apart from private-chat `share`/`suggest` and the suggestion card's local controls.
Catalog and installation commands still require enrollment.

## Verify

```bash
hermes wisdom status          # "active" when the profile is enrolled
hermes wisdom browse          # your team's shared skills; empty until someone shares
```

## Team skills in Capabilities → Skills

On a Hermes host with the experimental skill-catalog API, granting `skills.catalog` adds
**Team skills** to the existing Skills catalog in Desktop and its authenticated HTTP API.
Search and preview read the same team library as `hermes wisdom browse`. Install, update and
uninstall use Wisdom's exact-version reviews, scanner acknowledgements and durable receipts,
not the Skills Hub installer. Setup commands remain a separate approval.

A signed-out account, personal account or team without access has no Team source. A Gateway
outage is shown as unavailable, not an empty library. Older hosts, or hosts where the capability
is not granted, retain the existing Wisdom commands and management pages unchanged. This
integration does not change `hermes skills` CLI commands.

Disabling the plugin leaves its files as ordinary local skills. Re-enabling reclaims the trees
still recorded as installed, edited or not, the way Hermes keeps edited bundled and hub skills
tracked; it never deletes or overwrites anything. An author's published source stays an ordinary
local row. A catalog update of an edited skill shows a `local_edits` finding you must acknowledge:
your edited copy is kept in the Hermes skill archive (`.archive/collective-wisdom/<id>/<skill>`
under your skills folder, where uninstalled team skills go too) and the team version replaces the
installed copy. Hermes skill discovery never reads the archive, so the team skill keeps its name,
and Hermes can restore the archived copy (`hermes curator restore <skill>`). A restore lands at
`<skills>/<skill>` beside the team skill, so both carry the same name and neither resolves by
name until you rename the restored copy (its folder and the `name:` in its `SKILL.md`). Each
acknowledged update of an edited skill adds another archived copy, and the restore takes the
first copy it finds, not the newest: with several archived copies, move the folder the review
named yourself. A catalog uninstall of an edited skill asks for the same acknowledgement before
moving the skill, including your edits, to that archive. Native updates keep the edited copy in
the same place: `hermes wisdom update --preserve-modified` and the Desktop "Preserve locally
modified files" option.

Each installed team skill holds a small `.hermes-catalog.json` marker, so Hermes refuses a new local
skill with the same name even while the team library is offline. Local edits to installed team
skills are allowed unless `catalog.local_edits` (see Configuration) is `refuse`.

## What you can do

### Find what is worth sharing

`hermes wisdom top` ranks your own local skills by how often Hermes used them, then by edits, then by
last use. Skills that came with Hermes, from the Skills Hub or from your team are left out, and skills
you already shared are labelled **Shared**.

`/wisdom share-suggest` starts a normal Hermes turn in the current conversation with up to 30 of your
top skills. Hermes answers with up to 10 ranked suggestions, each with a short reason and the exact
command to share it. It never shares anything itself.

### Suggestions from Hermes

When Hermes creates or improves one of your own skills in a session, or uses one that ranks among
your top skills, it may later ask itself whether your team would benefit from it. If the answer is
yes, a short card appears in the same private chat (Slack DM, Telegram private chat, or your CLI,
TUI or Desktop session) that asks "Share it with your team?" with three choices:

- **Share** opens the normal share review for that skill, in the same chat.
- **Not now** skips this version. A later edit may be suggested again.
- **Don't ask again for this skill** (a link below the buttons) stops suggestions for it. Undo
  with `/wisdom suggestions allow <skill>`.

In Hermes Desktop the review runs inside the same card. It expands the exact files and the local
check results, collects the acknowledgement a finding requires, and ends with **Shared** and a link
to the team catalog. The service checks run before publication, and the card does not list every
individual service check. If this profile is not enrolled yet, Share first shows the data-use
disclosure in the card and resumes the review after you accept.

Hermes suggests at most one skill a day and asks about each version once. It never suggests skills
that came with Hermes, from the Skills Hub or from your team, never in group chats, and never from
scheduled jobs or subagents. Nothing is shared until you approve the share review.
`/wisdom suggestions` (or `hermes wisdom suggestions`) lists what Hermes suggested and what you
chose.

Hermes checks at the same moments as its own background skill review, once enough of the session's
work has accumulated (`skills.creation_nudge_interval`). On a Hermes release with plugin session
forks, the check runs like that review: a background copy of your session's agent looks at the
skills from the session and suggests at most one. It can call only the Collective Wisdom
suggestion tool, and it stops when you send your next message. On a Hermes release with plugin side
questions only, Hermes asks your session's agent about one skill instead.

This needs your approval of the `llm.session_fork` or `llm.side_question` capability (see
[Configuration](#configuration)), and Hermes self-learning on (`skills.creation_nudge_interval`
above 0 and `auxiliary.background_review.enabled` not false). Hermes uses the session fork when you
approved `llm.session_fork`, otherwise the side question when you approved `llm.side_question`.
If Hermes refuses the session fork, Collective Wisdom asks by side question instead until the
gateway restarts.
Without either, Collective Wisdom works exactly as before and suggests nothing.
On a Hermes release with plugin conversation cards, approve `conversation.cards` too: the
suggestion card then appears in the chat directly, with no extra model turn. Without it, Hermes
starts one short turn that shows the card.

### Share a skill

```bash
hermes wisdom share <skill>
```

Sharing searches your profile's skills folder, `skills.create_dir` and
`skills.external_dirs` in Hermes's precedence order, finding the same skill
folders Hermes loads: nested at any depth, with dependency, cache and
package-support folders left out. Symlinked skill folders and `SKILL.md` files
are refused. Overlapping search roots count each skill once, under its most
specific containing root. Identical copies under one root share the shallower
copy. Two different skills with one name in one tier must be resolved before sharing.
Installing a teammate's skill still writes only to this profile's skills folder.

Share builds the exact package and shows one review: the team, who will see it, the version, the
description, every file, and the local security checks. You can open a file, edit the description or
the files, then choose **Share** or cancel. In a private Telegram chat or Slack DM, `/wisdom share
<skill>` opens the same review as a card with **Share**, **Cancel** and **View details**, and only
**Share** publishes.

The shared name and description come from the skill's `SKILL.md` frontmatter. Shared copy needs a
name of up to 100 characters and a description of up to 320. If either one is missing or too long,
Hermes sends the `SKILL.md` to your configured model, which proposes only that field, and the review
says "Description written by Hermes from your SKILL.md". View details shows your original, you can
edit the proposal in `hermes wisdom share`, and **Share** publishes exactly what the review shows.
When Hermes cannot propose copy (no model, the setting below is off, the skill may contain a secret,
or the model fails), the review names the exact problem, for example "Description is 839
characters; the limit is 320.", and nothing is uploaded.

The shared requirements come only from what the skill declares (`platforms`, `architectures` and
`metadata.hermes` in `SKILL.md`), never from the machine that shares it.

The result is one of: shared (with the version, a Portal link and the install command for teammates),
already shared, blocked by a security check, name already owned by another author, not entitled,
invalid package, or uncertain. An uncertain result names a status command to check; do not share
again until you have checked it.

### Publish a new version

Edit the skill and run the same share command. The review shows the version change, for example v1 to
v2. Only the author of a skill can publish new versions under its name.

### Discover skills

In the Portal, the team library lists every shared skill with search by name, author and keywords,
and highlights skills published or updated since you last looked. A skill's page shows its
description, security checks, version history, requirements and the exact install commands.

In Hermes:

```bash
hermes wisdom browse [query]      # search the team library
hermes wisdom show <skill>        # one skill
hermes wisdom versions <skill>    # its published versions
```

The same reads work as `/wisdom browse`, `/wisdom show` and `/wisdom versions` in any Hermes chat.

### Install a skill

```bash
hermes wisdom install <skill>             # the latest version
hermes wisdom install <skill>@v2          # an exact version
hermes wisdom install <skill> --plan      # review without installing
```

`<skill>` is the skill's name or its ID, both shown in the Portal. A clean package installs straight
away into your profile's skills. If the Hermes skills scanner reports warnings, the install shows them
and waits for your acknowledgement. A skill is blocked only by what its own `SKILL.md` declares
(`platforms`, or a minimum Hermes version); a recorded CPU architecture is informational and shows as
a note. Commands a skill declares for setup never run during install;
review and approve them separately with `hermes wisdom installed-setup`. In Slack and Telegram,
setup commands too long for one card are paged, and Run setup appears once you have seen every
page. A skill can declare any
number of setup commands, up to 256 characters each and 5,120 bytes in total; sharing refuses a
setup document over that limit and names the field and its size.

In a private Telegram chat or Slack DM, `/wisdom install <skill>` installs from the chat. In Hermes
Desktop, install from the Collective Wisdom page or from the dialog that `/wisdom browse` opens.

### Keep installed skills current

```bash
hermes wisdom installed           # skills installed through Collective Wisdom
hermes wisdom check <skill>       # is a newer version available?
hermes wisdom update <skill>      # review and apply one update
hermes wisdom uninstall <skill>   # move an installed skill to recoverable trash
```

Updates are always reviewed and applied by you. If you edited an installed skill locally, the update
stops rather than overwrite your changes.

### Unpublish, take down and restore

These actions live on the skill's page in the Portal, under **Manage skill**. Each one asks for a
reason.

- **Unpublish** hides a skill from the library. Its author can unpublish their own skill and publish
  it again later.
- **Take down** is the security removal for team owners and admins: only admins can still see the
  skill. Admins can also restore it, and find retired skills with the library's status filter.

Both stop new installs and updates. Copies already installed keep working, and `hermes wisdom check`
shows the skill's new state.

## Where it works

| Surface | What you get |
|---|---|
| Terminal | Every `hermes wisdom` command. |
| Hermes CLI chat and TUI | Reads (`browse`, `show`, `versions`, `status`, `help`), `top` and `share-suggest` answer in place. Commands that change something reply with the terminal command to run. |
| Hermes Desktop | A Collective Wisdom page with **Catalog**, **Installed** and **Contribute** tabs. In chat, `/wisdom browse` and `/wisdom show` open the catalog in a dialog with Install, and suggestion cards walk the share review in place. On hosts with the plugin Skills API, **Team skills** also appears in Capabilities → Skills. |
| Telegram private chat, Slack DM | Review and confirmation cards for share, install, update and uninstall, catalog cards, `top` and `share-suggest`. Every card is bound to the person who started it. |
| Group chats and channels | Private actions are refused with a pointer to a private chat. No skill names or files are shown. |
| Other platforms | Use the terminal. |

## Commands

| Command | What it does |
|---|---|
| `setup` | Accept the data-use disclosure and enroll this profile with your team. |
| `status` | Show local and service readiness. |
| `list`, `browse [query]` | Read the team library. |
| `show <skill>`, `versions <skill>` | One skill and its published versions. |
| `top` | Rank your own skills by usage (`--page`, `--per-page`, `--json`). |
| `share-suggest` | Ask Hermes which of your skills are worth sharing (chat command). |
| `suggestions [list\|dismiss\|never\|allow] [skill]` | Review Hermes's suggestions, or record Not now, Don't ask again or allow for a skill. |
| `share <skill>` | Review and share a skill or a new version. |
| `install <skill>[@vN]` | Install an exact version; `--plan` reviews without installing. |
| `installed`, `check <skill>` | Installed skills and update availability. |
| `update <skill>` | Review and apply one update. |
| `installed-setup` | Review and approve a skill's declared setup commands. |
| `uninstall <skill>` | Move an installed skill to recoverable trash. |
| `suggest`, `prepared`, `publication` | The individual draft and publication steps behind `share`. |
| `help` | Command help. |

Every command takes `--help`, and most take `--json` for scripts. In chat, use `/wisdom <command>`.
In scripts, `--yes` confirms a share; scanner warnings additionally need `--accept-warnings`.

## Configuration

| Setting | Default | Purpose |
|---|---|---|
| `HERMES_SYNC_BASE_URL` or `sync.base_url` in `config.yaml` | `https://gateway-gateway.nousresearch.com` | The Collective Wisdom service. Change it only when your team runs its own. A team-run Gateway must match catalog searches (`GET /v1/sync/wisdom/skills?q=`), which Gateway release v1.0.1 and earlier do not (use a Gateway built from `main` on or after 2026-09-27): catalog searches send `q` and rely on the Gateway to match it; an older Gateway would answer every search with the whole listing. |
| `plugins.entries.collective-wisdom.allow_gateway_injection` | `true` after `setup` | Lets Collective Wisdom start a Hermes turn in your TUI, Desktop and messaging chats (`/wisdom share-suggest`). The classic CLI chat does not need it. `setup` sets it only when it is unset; a value you wrote, `false` included, is kept. |
| `plugins.entries.collective-wisdom.granted_capabilities` | asked on install, enable and update | The plugin declares `llm.session_fork` (a background copy of your session's agent, which sees the whole session including memory and spends tokens on your model), `llm.side_question` (one question to that agent), `conversation.cards` (post cards into your conversations, no model call) and `skills.catalog` (Team skills in Capabilities → Skills). On a host with install-dialog capability approval, the Desktop install confirmation lists them and Install grants the ones the host knows. On other hosts Hermes asks only in an interactive terminal: run `hermes plugins enable collective-wisdom` there. The session fork is used when both it and the side question are approved. Without either there are no suggestions. Hermes releases without session forks ignore `llm.session_fork`, releases without conversation cards ignore `conversation.cards` and show the suggestion in one short turn instead, and releases without the plugin Skills API ignore `skills.catalog`. |
| `auxiliary.hermes_collective_wisdom_share_suggest` | the session's model | The model the session-fork check runs on. Collective Wisdom registers it to inherit `auxiliary.background_review`; set `provider` and `model` here to route the check yourself. |
| `plugins.entries.collective-wisdom.settings.auto_suggest` | `true` | Set to `false` to stop suggestions from Hermes. |
| `plugins.entries.collective-wisdom.settings.auto_suggest_daily_limit` | `1` | Suggestions shown per profile per day; `0` stops them. |
| `plugins.entries.collective-wisdom.settings.install_suggest` | `true` | Set to `false` to stop Hermes from suggesting team skills your organization marked Recommended. On, the same background check that weighs your own skills for sharing also judges, from name and description only, whether one recommended skill you have not installed fits the work in your session, and shows at most one card a day: Not now, Install, Don't suggest this skill again. Install opens the normal install review in the card (files, compatibility, scanner verdict and findings, your acknowledgement); nothing is installed until you confirm it there. Needs an enrolled profile and the session fork; reads your team's skill listing at most once per quarter hour. Read when the plugin loads; `false`, nothing about the share check changes. |
| `plugins.entries.collective-wisdom.settings.install_suggest_daily_limit` | `1` | Install suggestions shown per profile per day, separate from the share limit; `0` stops them. |
| `plugins.entries.collective-wisdom.settings.catalog.local_edits` | `allow` | `refuse` makes installed Team skills read-only to local edits; use the catalog's update or uninstall. Applies to new installs and updates, and to existing installs the next time the plugin loads. |
| `plugins.entries.collective-wisdom.settings.qualification.allow_model_review` | unset | Set to `false` to stop share from sending a skill's `SKILL.md` to your model to propose a missing or too-long name or description. Unset allows it. |

```bash
hermes config set plugins.entries.collective-wisdom.allow_gateway_injection false   # opt out
hermes config set plugins.entries.collective-wisdom.settings.qualification.allow_model_review false
hermes config set plugins.entries.collective-wisdom.settings.auto_suggest false
```

`hermes wisdom status` shows whether chat turns are allowed and the command that changes it. Use
`hermes -p <profile> config set ...` for a profile other than the default. With injection off,
`/wisdom share-suggest` replies with your ranked list and a ready-to-send prompt instead, and
suggestions from Hermes are not shown in TUI, Desktop or messaging chats.

## Access and roles

Collective Wisdom is enabled per team. Every member of an enabled team can browse, install and share.
Team owners and admins can also take down and restore skills. Access is checked each time Hermes
refreshes your Nous sign-in, so a change to the team's access applies without reinstalling anything.

## Security checks

Every share is checked twice before anything is published:

- **On your machine, before upload:** private keys, live credentials and secret-like assignments
  block the share. Warnings from the Hermes skills scanner need your acknowledgement, and editing the
  package resets it. In Slack and Telegram, a list too long for one card is paged: View details
  lists every finding, and Acknowledge appears once you have reached the last page.
- **On the service, before publishing:** the package and its description are scanned against the
  built-in checks and your team's content rules, and scanned again at publish time against the
  current rules. A blocked package is not published.

Packages can contain the skill's `SKILL.md`, supporting files, `references/`, `scripts/`,
`templates/` and `assets/`, up to 10 MiB in total. Compiled executables, symlinks, hard links,
credentials and private keys are refused. Directories Hermes does not treat as skill content
(`.git`, `node_modules`, `.venv`, `venv`, `__pycache__`, `site-packages`, tool caches and the like,
spelled exactly as Hermes skill discovery matches them) and Python bytecode files (`.pyc`) are left
out of the package; the share's details list everything left out. A symlink or special file with
one of those names is refused like any other, and a differently cased `.git`, `.github`,
`node_modules`, `.venv`, `venv`, `.tox` or `__pycache__` is refused by name. The Collective Wisdom
service also refuses folders named `hooks`, `.hooks`, `.gitlab` or `.circleci` in any spelling,
Windows device names (`CON`, `aux.md`, `com1.txt` and the like), names with `< > : " | ? *` or
ending in a dot or space, and two paths that differ only by letter case, so sharing refuses those
first and names the file. A downloaded package that breaks these rules is refused at install.
Scripts in a package are never run during sharing, review or install.

## Privacy and data use

- **Network calls:** Collective Wisdom talks to the Collective Wisdom service (see
  [Configuration](#configuration)) and uses your existing Nous sign-in. It asks for no other
  credentials.
- **What leaves your machine:** only what you approve: the package files and description of a skill
  you share, its compatibility metadata, and the record of which skills you installed through
  Collective Wisdom.
- **What stays local:** usage signals for your skills, read from Hermes's own skill usage records,
  stay on your profile. `top` reads them locally.
- **Models:** `/wisdom share-suggest` sends the names, descriptions and usage counts of up to 30 of
  your skills to the model of the conversation you run it in, and that model may read those skills'
  files. When a skill you share has a name or description that cannot be shared as written, share
  sends that skill's `SKILL.md` to your configured model provider to propose them. It does not when
  the copy is valid or the local checks find something that looks like a secret. Turn it off with
  `hermes config set plugins.entries.collective-wisdom.settings.qualification.allow_model_review false`.
  Suggestions from Hermes run on the model of the session the skills were learned in: a background
  copy of that session's agent (which sees the whole session, including memory) gets the names,
  descriptions and usage counts of up to three of your skills and can call only the suggestion tool;
  on Hermes releases without session forks, one skill's name, description and usage counts go to
  that model as a side question. No other command calls a model.
- **No background activity:** there is no telemetry, no polling and no background process. The plugin
  acts when you run a Collective Wisdom command, and, for suggestions from Hermes, after a turn of
  your own attended session.

## Troubleshooting

- **"Collective Wisdom credentials are unavailable":** run `hermes auth status nous` and sign in again
  if your session expired.
- **The service does not offer Collective Wisdom:** your team does not have it enabled yet. Signing in
  alone does not enable it.
- **Setup asks for `--accept-disclosure`:** run `hermes wisdom setup` in an interactive terminal to
  read and accept the disclosure. Use the flag in automation only after it has been accepted.
- **A share is blocked:** remove the flagged content, then run the same share command again.
  Credential and private-key findings always block; never disable the scanner.
- **An uncertain result:** run the status command it names. Do not repeat the share or install until
  you know whether the first one completed.
- **A share command is refused in a group chat:** sharing happens in a private chat or the terminal.
- **Team skills in Capabilities → Skills says "Catalog provider is busy" or waits several seconds:**
  earlier versions walked the profile's skills folder on every catalog read, and the Skills page
  showed provider timeouts while several catalog routes were in flight. This version indexes local
  skills once per discovery page on hosts with the matching reader APIs. If the source still reports
  busy, choose **Try again** once nothing else on the page is loading. An unavailable source means
  the service or the sign-in could not be reached, not an empty library.
- **A named profile shows the default profile's Collective Wisdom Desktop page:** Hermes Desktop loads
  a plugin's Desktop half from the app-level `desktop-plugins/` folder, so profiles under one Hermes
  home share it ([hermes-agent issue 162941](https://github.com/NousResearch/hermes-agent/issues/162941)).
- **The first `/wisdom` command in a blank Desktop chat loses its draft:** a Hermes Desktop issue
  ([hermes-agent issue 159855](https://github.com/NousResearch/hermes-agent/issues/159855)). Send a
  message first, or type the command again.

## Disable or remove

```bash
hermes plugins disable collective-wisdom    # keep it installed, stop it loading
hermes plugins remove collective-wisdom     # uninstall the plugin
```

Removing the plugin does not delete the skills it installed. They stay in your profile's skills
directory as ordinary skills.

## Development

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest
.venv/bin/python -m pylint hermes_wisdom_plugin tests
npm ci --ignore-scripts && npm test
```

Tests run without live credentials. [Testing](docs/TESTING.md) covers the host-compatibility checks
against Hermes releases. [Architecture](docs/ARCHITECTURE.md), [host APIs](docs/HOST-API.md),
[workflows](docs/WORKFLOWS.md) and [features](docs/FEATURES.md) document the implementation, and
[Contributing](CONTRIBUTING.md) the development expectations. See [Security](SECURITY.md) to report a
vulnerability.

## License

MIT. See [LICENSE](LICENSE).
