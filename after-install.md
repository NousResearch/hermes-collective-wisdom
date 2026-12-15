# Collective Wisdom

Open **Wisdom** to browse the skills your team shares. Hermes uses the Nous account for this profile.
Nothing is shared with your team or installed without your approval.

- **Signed out?** Choose **Connect with Nous** and sign in under Settings → Providers → Accounts.
  Return to your original chat to continue a share review. If you manage this profile, you can also
  send `/login` in an authorized private Slack or Telegram chat and choose **Back from sign-in**
  on the original card. Never paste a login code into chat.
- **Your team does not have Collective Wisdom enabled.** Check which team you belong to or ask
  your administrator about access. Signing in again doesn't enable it.
- **Ready to share or install?** Check the exact files and warnings in the card before confirming.
  A skill's setup commands need separate approval.

Share and install suggestions are on by default with the relevant Hermes permissions. The session
model can use your conversation, memory, personal skill names, descriptions and usage counts. This
uses model tokens. While signed out, only personal skills are eligible. With team access, Wisdom
reads your team's catalog in the background and can include recommended skill descriptions.
Preparing a share can send `SKILL.md` to your model to propose missing or unsuitable copy.
The service registers this installation when needed and records managed installs.

Use **Not now** to skip this version or stop suggestions for a skill on its card. The plugin
settings `auto_suggest` and `install_suggest` control the background check and its team suggestions.
See the README for privacy details and the optional model setting.
