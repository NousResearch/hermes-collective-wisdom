# Collective Wisdom

Share the Hermes skills that work for your team, and install the ones your teammates share.

**Start a normal private Hermes conversation.** Automatic share suggestions are on by default when
the host capabilities are granted and the signed-in account belongs to a team with Collective
Wisdom enabled. Suggestions follow Hermes's attended-session skill-review cadence, not a timer, so a
short conversation may not produce one.

Choosing **Share** on a suggestion opens the data-use disclosure if this profile is not enrolled.
Accepting enrolls this profile and resumes the exact-package review in the same card. Expand the
files and check results, complete any required acknowledgement, then choose **Share** to publish.
The card ends with **Shared** and a link to the team catalog. Cancel leaves the skill unshared.

Installing or enabling the plugin uploads nothing and enrolls nothing. Enrollment does not publish a
skill, and publication always needs its own explicit Share.

On a host with install-dialog capability approval, **Install** has already granted the capabilities
listed in the confirmation. On a host without that integration, including Hermes v1.0.0, a fresh
Desktop install grants none. Approve them in a terminal before expecting suggestions:

```bash
hermes plugins enable collective-wisdom
```

On a host with the plugin Skills API and Desktop source integration, open **Capabilities → Skills**
to browse Team skills after enrollment. Otherwise use the **Wisdom** page. Older hosts ignore the
unknown `skills.catalog` capability with a warning and keep those Wisdom views.

The terminal remains available, and you can enroll first from there:

```bash
hermes wisdom setup
hermes wisdom browse
```

Catalog and installation commands require enrollment. Other commands (except `status`, `help`, `top`
and `share-suggest`) retain the setup handoff, apart from private-chat `share`/`suggest` and
suggestion-card controls. Check the backend profile's team sign-in with `hermes auth status nous`.
Personal accounts and teams without Collective Wisdom enabled do not have access.
