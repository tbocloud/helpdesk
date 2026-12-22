# Meta lead ads into TBO Smart

When someone fills in a lead form on an ad (or a Page's form) of a connected Facebook Page,
the lead becomes a lead on the ERP site (TBO Smart), the same as one made on the Leads page.
It uses the Meta app of Settings → Meta (one App ID and secret for publishing, reports and
leads) and the Page connection each project already has ([meta-publishing.md](meta-publishing.md)).

## The flow

1. A System Manager turns on **Settings → Lead ads** and adds the webhook in the Meta app
   (below).
2. A client connects (or connects again) from their project's Meta page. The sign-in also asks
   for `leads_retrieval`, `pages_manage_metadata` and `pages_manage_ads` (`connect.LEAD_SCOPES`).
   When they allow all three, the connection is `leads_allowed`, and picking the Page asks Meta
   to send that Page's leads to the hub (`POST /{page}/subscribed_apps`,
   `subscribed_fields=leadgen`). A client who declines still connects; a refused subscription
   is kept as `leads_error` and shown on the project's Meta page, and posting works either way.
3. Meta posts each new lead to `helpdesk.api.meta.lead_webhook`: only its id, Page, form and ad.
   The body must carry `X-Hub-Signature-256` made with the app secret over the exact bytes, or
   it gets 403. Each lead is kept as an **HD Meta Lead** (named by Meta's lead id, so a lead
   Meta sends again is kept once) and a job is queued; Meta gets its 200 at once.
4. The job (`lead_ads.process`) finds the Page's connection, reads the lead with the Page's
   token (`GET /{lead id}?fields=created_time,field_data,form_id,ad_id,ad_name,adset_name,campaign_name,platform`)
   and calls the ERP site's `create_lead` as the person in **Create leads as**:

   | ERP field | From the form |
   | --- | --- |
   | `lead_name` | `full_name`, else `first_name` + `last_name`, else the email or number |
   | `email_id` | `email`, else `work_email` |
   | `mobile_no` | `phone_number`, else `work_phone_number`, else `mobile_number` |
   | `company_name` | `company_name` |
   | `source` | the setting **Lead source** (default *Meta Lead Ads*) |
   | `tbo_department` | the project's **Lead department**, else the setting **Default lead department** (blank: none) |

   Then `add_note` puts on the lead where it came from ("Meta lead ad on <Page>, campaign …,
   ad …") and every answer, custom questions included.
5. **One lead per number** ([leads.md](leads.md#one-lead-per-number)): when the ERP site refuses
   the lead because its number or email is on a lead ("Possible duplicate of …"), the hub asks
   `find_duplicate_leads` and adds the note to the lead with that number (else the email's). The
   HD Meta Lead is *Duplicate* and names that lead. When the person the leads are made as can't
   see it, the ERP site's refusal (which names the lead) is kept instead.

**Which department:** each client's leads go to their own department on the ERP site (a
StayVeX client's to *StayVeX*). The project's Meta page has a **Lead department** select once
the client allowed lead ads: *Default (…)* plus the active departments of the ERP
site (`get_lead_departments` as the Create leads as person, `lead_departments`); a pick is
checked against that list and saved on the connection (`set_lead_department`, the people who
may connect Meta for the project). A department since closed still shows as picked.
*Default* uses Settings → Lead ads' **Default lead department**.

**Which ERP site:** the CRM connection (Settings → CRM), for every project and company. The
lead is made as the person in Create leads as, who needs a sales role there. Its company is the
project's company's ERP company (`project_company`, sent as `erp_company`); a project with no
company leaves it to the site, that person's default company there
([companies.md](companies.md#known-limits)).

**Statuses** (HD Meta Lead): *Queued*, *Created*, *Duplicate* (a note on an existing lead),
*Failed* (Meta or the ERP site refused; the reason is kept), *Ignored* (the Page isn't connected
on a project with lead ads allowed, so its token can't read the lead). Failed leads are tried
again every hour (`lead_ads.retry_failed`), at most 5 tries and within 89 days, since Meta keeps
a lead's answers for 90. A System Manager can **Retry** a Failed or Ignored lead from
Settings → Lead ads (for an Ignored one, after the client connects).

## Settings → Lead ads

Its own page (System Managers), saved apart from Settings → Meta
(`get_lead_settings` / `save_lead_settings`, only `leads_enabled`, `lead_user`,
`lead_department`, `lead_source`); the fields live on HD Meta Settings. It shows:

- the switch, **Create leads as** (required while on; not Administrator, whom the ERP site
  refuses), **Default lead department** (for projects that pick none), **Lead source**;
- the **callback URL** and **verify token** to paste in the Meta app, each with Copy. The
  token is derived from the site's encryption key (`lead_ads.verify_token`), so it is never
  stored; Meta's check (`hub.mode=subscribe`) gets its `hub.challenge` back only with that
  token, and only digits are sent back;
- what the app needs from Meta, and the 20 most recent leads with their status, the ERP lead,
  the reason when one failed, and Retry.

A note shows while Meta itself is off in Settings → Meta.

## Owner setup

1. Meta app → **Webhooks** → *Page* → *Subscribe to this object*: the callback URL and verify
   token from Settings → Lead ads; then subscribe to the **leadgen** field.
2. **App Review** for `leads_retrieval`, `pages_manage_metadata` and `pages_manage_ads`.
   Until it passes, only the app's testers and developers can connect for lead ads.
3. Clients already connected connect again to allow the new permissions.
4. A client who limits lead access (Meta Business Settings → *Integrations → Leads Access*)
   must allow this app there.
5. Test with Meta's **Lead Ads Testing Tool**: pick the Page and form, *Create lead*; it shows up
   in Recent leads within seconds.

**One Page webhook per app.** A Meta app has one callback URL for Page events. The support
inbox's Messenger channel ([messages.md](messages.md)) also takes Page events; if it uses this
same Meta app, its webhook and this one can't both be set. Use a separate Meta app for the
Messenger channel in that case.

## Data

- **HD Meta Lead**: `leadgen_id` (name), `status`, `erp_lead`, `error`, `attempts`, `project`,
  `page_id`, `page_name`, `submitted_on`, `person_name`, `email`, `phone`, `answers` (one
  "question: answer" a line), `form_id`, `ad_id`, `ad_name`, `campaign_name`. System Managers
  only: it holds people's contact details.
- **HD Meta Settings**: `leads_enabled`, `lead_user`, `lead_department`, `lead_source`.
- **HD Meta Connection**: `leads_allowed`, `leads_error`, `lead_department`.

## Code

- `helpdesk/integrations/meta/lead_ads.py`: the signature and Meta's check, keeping and
  queueing leads, reading them, making the ERP lead, retries.
- `helpdesk/integrations/meta/connect.py`: `LEAD_SCOPES`, `leads_enabled`, `subscribe_to_leads`.
- `helpdesk/api/meta.py`: `lead_webhook` (guest), `get_lead_settings`, `save_lead_settings`,
  `recent_leads`, `retry_lead`, `lead_departments`, `set_lead_department`.
- `desk/src/components/Settings/Meta/MetaLeadAdsSettings.vue`, `MetaRecentLeads.vue`; the
  project's Meta page (`ProjectMeta.vue`) shows the Page's lead ads state.

## Tests

`helpdesk/tests/test_meta_lead_ads.py` (helpers `enable_meta_lead_ads`, `leadgen_payload`,
`call_lead_webhook` in `test_utils.py`): Meta's check, the signature, a lead kept once, the
field mapping and note, a duplicate's note on the existing lead, failures
and retries, Ignored Pages, the project's lead department, the permissions and the Page subscription, and the settings page.
