# TBO Chat sign-in with Microsoft (removed)

**Removed in phase 36.6b**, with the rest of Chatwoot (`docs/messages.md`, "36.6b"). Staff work in TBO Support's
Messages section, so there is no Chatwoot to sign in to.

Until then, TBO Support signed staff in to TBO Chat (self-hosted Chatwoot at `https://chat.teambackoffice.com`)
with Microsoft, through Chatwoot's Platform API, and removed leavers from the Chatwoot account. The full description
of how it worked is in this file's history: `git log -- docs/chatwoot-sso.md`.

## What went

- `helpdesk/chatwoot_sso.py`, `helpdesk/api/chatwoot_sso.py` and their tests;
- **Open TBO Chat** in the profile menu (`useTboChat.ts`) and `can_open_chat` in the session;
- the User and HD Agent hooks that removed people from the Chatwoot account;
- the sign-in fields of HD Chatwoot Settings (the Platform App token, adding agents, their role), whose saved
  values the patch `v16_0_3.chatwoot_settings_removed` deletes.

Offboarding itself is unchanged: `helpdesk.offboarding` still disables leavers and revokes their tokens. HD
Offboarding Log rows with the action **Removed from TBO Chat** are from before 36.6b and stay.

## Deploy 36.6b together with switching Chatwoot off

The Caddy rule on chat.teambackoffice.com sends Chatwoot's `/app/login` to
`helpdesk.api.chatwoot_sso.login`, which 36.6b removes. While Chatwoot still runs after that deploy:
- staff can't sign in to it;
- someone who leaves is no longer removed from its account.

So stop Chatwoot (or at least close it to everyone) in the same window as the deploy, and remove the TBO Chat
sign-in lines from its Caddyfile block (the backup made at setup is `/etc/caddy/Caddyfile.pre-sso`). That is
DevOps's step, by hand, as at setup.
