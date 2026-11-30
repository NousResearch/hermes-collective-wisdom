# Collective Wisdom

Share the Hermes skills that work for your team, and install the ones your teammates share.

**Start a normal private Hermes conversation.** With a team Nous sign-in and the host's
suggestion capabilities approved, Hermes can suggest a useful local skill before this profile
is enrolled. Suggestions follow Hermes's attended-session skill-review cadence, not a timer.

**Share** on a suggestion opens the versioned data-use disclosure in the same Desktop card or
private Slack/Telegram chat. Accepting enrolls this profile, then opens the exact-package share
review. Cancel leaves the skill unshared. Enrollment never uploads skill files, and publication
still needs its own explicit Share approval.

You can also enroll first from the Wisdom page or the terminal:

```bash
hermes wisdom setup
```

Installing or enabling the plugin uploads nothing and enrolls nothing. Catalog and installation
commands require enrollment. Other commands (except `status`, `help`, `top` and `share-suggest`)
retain the setup handoff, apart from private-chat `share`/`suggest` and suggestion-card controls. If the plugin is disabled, run
`hermes plugins enable collective-wisdom`. Check the backend profile's Nous sign-in with
`hermes auth status nous`; the account must belong to a team with Collective Wisdom enabled.
