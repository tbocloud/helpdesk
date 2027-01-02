# Proposals

Status: built 2026-10-19 (Phases 2 to 4 of the sales flow the owner approved on 2026-10-16; the
Universal IT Proposal, the guided chat and the module library the owner set on 2026-10-19). This
document is the source of truth for the hub's side and changes with it.

## Why it works this way

Proposals, like leads, live on the ERP site (india.teambackoffice.com): TBO Smart's
**TBO Proposal**, priced by the lead's own ERPNext **Quotation**. The hub keeps no copy. It starts,
builds, prices and sends them live through TBO Smart's hub proposals API as the signed-in person,
and the client reads and accepts them on the ERP site at `/proposal/<link>` (or as an A4 PDF), so
the price, the discount approvals, the libraries and the pipeline's won path stay in one place.
The hub never gets ERPNext installed.

A proposal is **assembled, not written**: a master structure of 23 sections, a pre-written module
library and section libraries on the ERP site fill every factual section at no AI cost; one small
AI call writes the narrative. Presales should not have to type content.

The ERP side's spec is TBO Smart's `docs/proposals.md` (v2.6) and, for the documents after an
accepted proposal, `docs/client-documents.md` (v1.6); its contract is `docs/hub-proposals-api.md`
(v3.0).

**The documents after the proposal** (the owner's chain of 2026-10-19): **Proposal → Project
Agreement / Work Order → BRD → SRS → Implementation Plan → Project → UAT sign-off** (the UAT is
the project's sign-off, [project-signoff.md](project-signoff.md) UAT). Each is a TBO Proposal of
its own type on the ERP site, made from the accepted one before it and pre-filled from it, so the
same builder, preview, Share, Send, revisions and client page serve them all. Each type has its
own switch in TBO Smart Settings, off by default.

**The proposal is the quotation** (the owner's decision of 2026-10-20; TBO Smart Settings, on by
default, TBO Smart's `docs/client-documents.md` §1.1): one document carries the solution and the
final value. The proposal's own ERPNext Quotation is the single price record (with the company's
default GST, the terms and the proposal's validity), accepting the proposal accepts it, and there
is no Quotation step: the agreement is made from the accepted proposal. Switched off on the ERP
site, the chain is as before: Proposal → **Quotation** → Project Agreement → …. The hub follows
whatever chain the ERP site sends; nothing here decides it.

**A proposal without price** (the owner's request of 2026-12-02; TBO Smart's
`docs/client-documents.md` §1.2): a template is **With price** or **Without price**
(Settings → Rates and proposals, the template's Price section; the list marks one "Without
price"), and a new proposal takes it from its template. On a draft the builder's **Price** card
switches it (`TabButtons`, saved as `with_price` with the rest; a sent one shows which it is).
Without price, the ERP site doesn't price the proposal (`can_price` false, so no Price the
proposal button and no price blocker), the client reads **"Commercials shared separately"** in
the Investment section (the preview shows the same callout and no amounts), and once they accept,
a priced **Quotation** is made from it, priced from the Price card's prices, for them to accept:
the chain shows that step even while the proposal is the quotation. The Price card stays editable
for that reason. An ERP site before this sends no `with_price`: the switch isn't shown and every
proposal is priced.

**The ERPNext Quotation is internal** (accounts, the Sales Order, approvals): the client only ever
sees the proposal, its number (`PROP-…`) and version. Staff see the Quotation's number as a small
reference with a desk link (the builder's pricing block, the lead's Quotations, each with
"for PROP-…").

## Who sees it

- Everyone who sees Leads (`can_use_leads`, [leads.md](leads.md)), while **Proposals** is on in
  TBO Smart Settings on the ERP site. Off there: the Lead page shows no Proposals section and
  Settings → Rates and proposals says so.
- What each person may do is the ERP site's call: a proposal opens when they may read its lead
  and changes when they may write it; templates, libraries, rates and the default letter head
  change only for the roles that edit quotation presets and prices there (`can_edit`,
  `can_edit_templates`). Editors also see the AI's cost on each proposal.

## Hub endpoints

`helpdesk/api/proposals.py`, thin typed proxies (writes POST), each checking `can_use_leads` and
sending `acting_user`; each maps 1:1 to `tbo_smart.api.hub_proposals.<same name>`:

| Hub method | Notes |
| --- | --- |
| `get_proposal_options`, `get_proposal(name)`, `create_proposal(lead, template, ai_draft, scoping, requirements, client_profile, chat, taxes_and_charges)`, `save_proposal(name, data)` | |
| `get_client_profile(lead)`, `read_client_website(lead, url, refresh)` | The website is read on the ERP site (guarded there) and kept on the lead |
| `get_requirements_from_lead(lead)`, `extract_requirements(lead, text)` | A blank text is refused here |
| `read_chat_answer(lead, question, text)` | An off-script chat answer; a blank text is refused here, the question capped at 300 and the text at 3,000 characters |
| `finalise_proposal(name, ready)` | 1: Mark ready, 0: Reopen |
| `change_template(name, template, scoping)` | A draft moved to another template, same number; a blank template is refused here |
| `regenerate_section(name, index, force)`, `regenerate_proposal(name, force)`, `chat_edit(name, message)` | `chat_edit` refuses a blank message and caps it at 1,000 characters |
| `get_exchange_rate(currency)` | What one unit is worth in the ERP company's currency. Needs TBO Smart's hub proposals API v3.4 |
| `get_pricing_form(name)`, `save_pricing(name, values)`, `request_approval(name, reason)` | A reason is required here too |
| `delete_proposal(name)` | A draft only (the ERP site refuses one that went out); its draft quotation goes with it |
| `share_proposal(name)`, `send_proposal(name, recipients, message, attach_pdf, cc, subject)`, `create_revision(name)` | A blank subject goes as none: the ERP site's own |
| `save_questions(name, questions)`, `share_questionnaire(name)`, `send_questionnaire(name, recipients, message)`, `apply_answers(name)` | A BRD's client questionnaire (the questions as a list; blank recipients and message trimmed) |
| `create_project_from_plan(plan)` | The hub project from an approved plan, once (see below) |
| `create_project_from_proposal(proposal)` | The hub project from an accepted strategy proposal (Content / Digital Marketing leads), once; see [leads.md](leads.md#content-and-digital-marketing-leads) |
| `create_document(source, document_type, lead)`, `get_document_chain(lead)` | A step's document (`Quotation`, `Work Order`, `BRD`, `SRS`, `Implementation Plan`; anything else refused here) from the accepted `source`, or from the `lead` when no document before it is accepted (one of the two is required here); the lead's chain. `get_lead` carries the chain too (`documents`) |
| `skip_steps(lead, document_types, reason, status)`, `bring_back_step(lead, document_type)` | Skip steps (`Skipped`) or mark earlier ones `Not used`, with a reason; bring one back. Refused here before sending: no step, steps not sent as a list, a blank reason or one over 500 characters, another status. The ERP site decides who may and what may be skipped |
| `mark_sent_outside(lead, filename, content, note)` | A proposal sent outside the system, with the file that went (below, Sent outside the system). Refused here before sending: no file, one over 10 MB, a note over 500 characters. Needs TBO Smart's hub proposals API v3.1 on the ERP site; an older one answers that TBO Smart needs updating |
| `mark_accepted(lead, note)` | The client accepted the proposal outside its page (below, Accepted outside the page). Refused here before sending: a blank note or one over 500 characters. Needs TBO Smart's hub proposals API v3.3 on the ERP site; an older one answers that TBO Smart needs updating |
| `create_project_from_lead(lead)` | The hub project straight from the lead, once, when no plan makes it (below) |
| `upload_proposal_image(name, filename, content)`, `use_library_image(name, image)` | Images over 5 MB or not base64 are refused here before anything is sent |
| `save_template(data)`, `set_default_letter_head(letter_head)` | |
| `save_email_template(subject, message)` | The team's proposal email (below, The team's proposal email); anyone who uses Leads, the ERP site checks write on Lead and the lengths. Returns the options |
| `get_proposal_library()`, `save_library_record(kind, data)`, `delete_library_record(kind, name)`, `upload_library_image(filename, content, data)`, `draft_library_module(module)` | Editors only (checked on the ERP site) |
| `get_rate_card`, `save_rate_card(rows)`, `set_segment_rate(item_code, rate, segment)` | `hub_leads.*` of the same names |

`helpdesk.integrations.crm.leads.call(method, post, api=…)` takes the API module, so the proposals
proxies share the leads call and its error mapping ([leads.md](leads.md) "Errors people see").
Every proxy that answers with a proposal sanitises its `letter_head_preview` HTML once more.
Images stay on the ERP site; the builder and the preview load them from its token-gated links,
so the API key never reaches the browser.

## The screens

### Lead page: Documents (`LeadDocuments.vue`)

Across the top of the lead, while at least one document after the proposal is switched on: each
switched-on type in the ERP site's order (Proposal → Project Agreement → BRD → SRS →
Implementation Plan → Project → UAT sign-off while the proposal is the quotation; with the
Quotation after the Proposal otherwise), each with its status in words (Draft, Sent, Viewed,
Accepted / Signed / Approved, Declined, Expired, Created, Not started, or **Skipped** / **Not
used**), a check when done, a gray minus when skipped or not used, a step number otherwise, and
for a priced one in progress its quotation's state ("Price: Pending Approval"). A skipped step
shows who skipped it, when and why ("Bina, 14 Nov: Repeat client"), in gray, never green. A step
with a document opens it.

**The one primary button** is the ERP site's next action (TBO Smart's `docs/client-documents.md`
§9): *New proposal*; **Review and send** for a draft (the next document is made as a draft as
soon as the client accepts, signs or approves the one before, so the card moves straight on;
while the proposal isn't the quotation that draft is the Quotation, made from the accepted
proposal automatically); *Open the …* while it is with the client; *Revise the …* once declined
or expired; *Create …* (from the latest accepted document before it, or from the lead when every
step before it was skipped); *Create project* (from the approved plan, below, or straight from
the lead when the plan was skipped); *Send for sign-off* (the UAT sign-off, made and sent from
here in one dialog) or *Open sign-off* once it exists. The step it points at is brand-outlined.
"Every document is accepted", or "Every step is done or skipped", when nothing is left.

**Flexible, not locked** (the ERP site decides who may: the lead's owner, a head of its department
or a manager; a BD only on their own leads). Each step has a **⋯ menu** with what the person may
do with it:

- **Create …** a step out of order or in between (the BRD after the SRS started): made on the ERP
  site, filled from whatever exists before it, and opened. The ERP site's reason shows when it
  can't ("…Make this once it is accepted, or skip that step first.").
- **Skip…** asks "Skip BRD?" with what happens in plain words ("The next step, SRS, opens. You can
  bring BRD back later.") and a reason (required, up to 500 characters), then the card moves on.
  A step with the client or decided has no Skip (only a revision changes it). The **Proposal
  step has no Skip** (2026-11-27): a lead is marked Won only once its proposal was sent
  ([leads.md](leads.md#proposal-before-won-2026-11-27)), so the ERP site refuses skipping it or
  marking it not used, and it is never shown as Not used.
- **Sent outside the system…** (the Proposal step only, for the same people and with the same
  refusals as Skip): the dialog below. It shows when the step offers `send_outside` (TBO Smart's
  hub proposals API v3.2), or, from an older ERP site, `skip`.
- **Mark accepted…** (the Proposal step only, for the same people as Skip): the dialog below. It
  shows when the step offers `mark_accepted` (TBO Smart's hub proposals API v3.3): the proposal
  is with the client (Sent or Viewed, the latest version) or was sent outside the system. While
  it does, the card's header also shows **Mark accepted** as a secondary button beside the
  primary one, so it isn't hidden in the menu.
- **Bring back** a skipped step: it is a step to do again. On a proposal sent outside it reads
  **Undo sent outside**; the file stays on the lead. A proposal accepted outside has no Bring
  back: accepted stays, as the client's own acceptance does.

A proposal **sent outside** shows a send icon, a *Sent outside* badge in the Sent colour, who,
when and the note, and a link to the file that went (it opens from the ERP site, like the lead's
Attachments); the card itself doesn't open (a draft left on it stays on the Proposals card).
Once marked accepted it shows the green check, an *Accepted outside* badge in the Accepted colour,
who marked it, when and how the client accepted, and the same file link.

A chain started further on (a repeat client straight at the plan) shows the steps before it as
**Not used**, with "…weren't used: the documents started further on." and **Mark them not used**:
one reason for all, recorded on the ERP site for the app and the reports. Skipping, marking and
bringing back read the lead again; each is a line on the lead's timeline and the owner is told.

**A lost lead** (Closed – Lost, Not Interested, Wrong Number, Small Business) shows the ERP
site's reason with a lock ("This lead is Wrong Number. Move it back to an open stage to work on
its documents.") instead of any button or menu, and the Proposals card shows it instead of
*New proposal*.

The **UAT step** shows the hub's sign-off live (Sent, Viewed, Changes Requested, Signed Off with
who signed off and a **Signed PDF** link), read every 30 seconds while the page is in view;
people who can't send it see its status in words ([project-signoff.md](project-signoff.md), From
the lead). A UAT with no project (the project skipped) waits with the ERP site's note. A Sales
Employee's card stops at the client documents (no menu on the Project and UAT). One column on a
phone; the cards and the ⋯ buttons are 44px targets there.

### Sent outside the system (`ProposalSentOutsideDialog.vue`)

The owner's request of 2026-11-27: a proposal made and sent by hand (Word, email) still counts.
**Proposal sent** in the new-proposal page's header (a secondary button beside *Generate
proposal*; its icon only on a phone, the label its accessible name), **Sent outside the
system…** on the lead's Proposal step and **Attach the proposal** in the Move stage dialog when
Proposal Sent is picked ([leads.md](leads.md#proposal-sent-needs-the-proposal-2026-12-01)) open
one dialog: **the proposal that was sent (required)**,
picked from the lead files' types (PDF, Word, Excel, PowerPoint, CSV, text, pictures or ZIP) up
to 10 MB and checked before anything is read (`leadFiles.ts`, shared with the Attachments card),
and an optional **note** (up to 500 characters). **Mark as sent** stays off until a file is
picked. The ERP site (TBO Smart's `client-documents.md` §9.1) attaches the file to the lead (it
shows in Attachments), marks the Proposal step **Sent outside**, moves the chain on, moves the
lead to **Proposal Sent** (so the sales targets and the reports count it as a send) and tells the
owner. From the new-proposal page the lead opens afterwards; on the lead the chain is read again.
A refusal (not the owner, a head or a manager; the proposal already with the client; a lost lead)
shows in the dialog in the ERP site's words.

### Accepted outside the page (`ProposalAcceptedDialog.vue`)

The owner's request of 2026-11-28: a client who says yes by email, on a call or on a signed copy
never presses Accept on the proposal's page, so the chain stopped at *Sent*. **Mark accepted** on
the lead's Documents card (the header's secondary button, or the Proposal step's ⋯ menu) and in
the proposal's own header (beside *Send again*, while the proposal says `can_mark_accepted`; its
icon only on a phone) opens one dialog: what happens in plain words, **How did the client
accept? (required)**, up to 500 characters, and **Mark accepted**, off until it is filled. The
ERP site (TBO Smart's `client-documents.md` §9.1) then:

- **sent from here**: marks the proposal **Accepted** exactly as the client's Accept does (its
  quotation Accepted or the lead Closed – Won, and the next document prepared as a draft), with
  who marked it and how; the proposal's tracking card shows "Marked accepted by Bina: The
  director confirmed by email on 27 Nov";
- **sent outside the system**: shows the step **Accepted outside** (done, the file kept), moves
  the lead to **Closed – Won** and the chain on, the next document made from the lead.

Either way it is a line on the lead's timeline and the owner is told. It can't be undone. A
refusal (not sent yet, already accepted, an older version, past its validity or its price, not
the owner, a head or a manager, a lost lead) shows in the dialog in the ERP site's words. On the
lead the chain is read again; on the proposal the proposal is.

**Several proposals on one lead** (the owner's request of 2027-01-02: a client who wants ERP and
digital marketing): the chain follows one proposal (an accepted one, else the newest), so a row
under the steps lists the latest version of each with its status and its quotation's total, and
**Add another proposal** opens the start page. Each proposal has its own ERPNext Quotation, and the
ERP site adds the latest revisions up in the lead's Billing, the pipeline and the won value; the
*proposals sent* count is of leads, so two to one lead count once. The steps after the proposal
stay one of each per lead. The button isn't shown while the first proposal is still to make, on a
lost lead, or over a proposal sent outside the system (making one clears that record).

### Lead page: Proposals (`LeadProposals.vue`)

Each proposal (the proposals only; the later documents are in the strip) with its version, views
and status (Accepted green, Declined and Expired red, Viewed blue, the rest gray, always with the
word). **New proposal** (people who may write the lead) opens the start page.

### Start: the guided chat (`/helpdesk/leads/<lead>/proposals/new`, `NewProposal.vue`)

Two columns from `lg` (stacked on a phone): the **Proposal assistant** (`ProposalChat.vue`) and the
**live summary**: the client profile (`ClientProfileForm.vue`), the requirements, the template and
the scoping form (`ProposalScopingForm.vue`), and the timeline, payment terms and AMC picks. Both
edit one state: every chat answer lands in the summary at once, and presales can click any field
to change it, or **Skip to the form** (and **Back to the assistant**) at any point.

**Implementation type** (`ProposalImplementation.vue`, top of "What the proposal covers"; the
owner's ask of 2026-11-18): **ERP** or **Digital Marketing**, a segmented control. It maps onto
what the ERP site seeds, so nothing new is stored: ERP is always ERPNext, the *ERPNext
Implementation* template; **ERPNext, with** any mix of **Mobile app** (the *ERPNext + Flutter
Mobile App* template, `mobile_app` and the *Flutter Mobile App* module; off is ERPNext without
one), **Website** (the *Website & Portal* module) and **ERPNext customisation** (the
Customisations list, which shows once picked). Digital Marketing is the *Digital Marketing –
6-month strategy* template. Switching type takes that template's default modules and clears the
add-ons; when customisations are already listed it asks first, inline (**Keep them** / **Switch**),
since they would be lost; a type whose template is off on the ERP site isn't offered. The Template select stays
for the other templates (HRMS, Helpdesk, CRM…); on one of those the control shows no type and
says so. On ERP the scoping form doesn't ask the mobile app again (`hidden`). The helpers
(`implementationOf`, `withImplementation`, `withAddon`, `erpAddons`) are in `proposals.ts`, shared
with the chat.

On **Digital Marketing** the modules are the services (Strategy and research, Paid advertising,
Social media, …, from TBO Smart's catalogue), picked with the same buttons as the ERP modules and
priced in the same Price card. The words say services, and there is no price by app, as there is
only one. At least one is needed: the ERP site puts the template's defaults back on a proposal with
none.

**Price** (`ProposalPriceEstimate.vue`, under the summary once there is a module or a
customisation): **Price by** (`TabButtons`) chooses how the modules are priced. **Module**: the
modules by app (**ERPNext** or **Digital Marketing**, **Mobile app**, **Website**), each with its
price (the catalogue's list price until one is typed; **Use the list price** undoes it, as does
emptying the box; a module taken off loses its typed price) and a subtotal. **App**: one price per
app (its modules' list prices added up until one is typed), no module prices. **Custom**: one
price for all the modules, nothing else. Each price is a `ProposalPriceRow.vue`. The basis and its
prices are scoping answers the ERP site keeps and prices the quotation by (`price_basis` Module /
App / Custom, `app_prices` {main, mobile, website}, `custom_price`; TBO Smart's `module_items`):
by App a quotation line per app, by Custom one line, each named by the modules it covers, so
nothing is split over the modules. An ERP site without TBO Smart's price basis drops them and
prices by module; the hub then says so (`warnDropped` in `proposals.ts`, after Generate, Update
and the builder's Save, also for a dropped custom timeline period or custom milestones), so a
choice never disappears silently.
Then **ERPNext customisation** (each customisation's own
price, or its days at the day rate), **Branch rollout** (the additional branches × the price per
branch, or the ERP site's branch rate, `options.branch_rate`; with neither it says to set one and
adds nothing), and the totals: any extra discount the quotation has, the total before GST (VAT for a Gulf company; `useTaxName` in `proposals.ts` names the tax from the active company's country: GST in India or with no company, VAT elsewhere), each tax line and the **Total**, or just the Total with no tax, in the proposal's
currency (below; the ERP company's, `options.currency`, until one is picked). A note says a module linked to an Item
takes the segment's rate and that the quotation has the final figures. On **Generate** the basis and its
prices go with the scoping; by Module the prices typed are set on the new proposal's modules by
hand (`save_proposal` with `rate_overridden`), so the quotation, the builder's Modules and the
preview start from them. If that save fails the proposal
is still opened, with a warning to set them in its Modules. Preview and sending by email (typing the To)
are the builder's, below.

**Currency** (`ProposalCurrencyField.vue`, top of the Price card here and in the builder; the owner's
request of 2026-12-26, for clients in other countries): any currency enabled in ERPNext
(`options.currencies`; an ERP site before TBO Smart's hub proposals API v3.4 sends none and the
field is hidden). Picking one asks the ERP site for today's rate and converts every price on the
page, typed ones too (`withCurrency`, `convertModules`, `convertPrices` in `proposals.ts`), so
₹7,80,000 never turns into $780,000. A converted price can then be typed over. Without a rate the
currency stays as it was, with the reason under the field. **Save** (or Generate) sends
`scoping.currency`; the ERP site takes the rate itself, keeps it on the proposal, and puts the
currency on the quotation, so the preview, the client's page and the PDF show its symbol. Amounts
written in sections edited by hand (the AMC fees) are converted there too, with a warning naming
the sections. The tax isn't changed; the Tax field beside it says to check it. Details: TBO Smart's
`docs/proposals.md` §4.1a.

**Tax** (beside Currency; the owner's request of 2026-12-26, for a Saudi client who isn't charged
GST): **No tax**, or one of the ERP company's tax templates (`options.tax_templates`; an ERP site
before TBO Smart's hub proposals API v3.5 sends none and the field is hidden). A new proposal starts
with the company's default (`options.default_tax`). It is the quotation's own tax, so **Change
pricing** shows the same one, and Save or Generate sends it as `taxes_and_charges` (`""` is no tax).
Tax lines that come from no template (the items' own) show as a choice of their own until another
is picked. The currency never changes it: whether an export is taxed is the salesperson's or
accounts' call. Details: TBO Smart's `docs/proposals.md` §4.1b.

**Live price** (`livePrice.ts`; the owner's request of 2026-12-26: "the right side should change when
it is typing"): in the builder, a price, basis, module, customisation, branch, currency or tax that
isn't saved yet shows at once in the preview (At a glance, the payment amounts, the Investment
table and its bar), in the Investment's pricing summary and on the AMC card. `livePrice` in
`Proposal.vue` builds the lines the ERP site will (its `pricing_values`) and works out the discount
and the tax; with nothing changed it is the saved quotation. Save puts the ERP site's own figures in
their place. The client's page, the PDF and the text of the other sections follow on Save.

**Additional branches** (the ERPNext templates ask them, `branches`): in the scoping form (here
and in the builder) the number of branches beyond the head office and the first branch, and a
**Price per branch** (blank: the ERP site's **Branch rate** in TBO Smart Settings, shown as its
placeholder). The ERP site prices them as one quotation line, "Additional branch rollout (n
branches)", and adds an Investment note on what a branch covers.

**The ERPNext + mobile template** follows the owner's model proposal of 2026-11-18 (the order,
headings, fixed Security and AMC sections, 50 / 30 / 20 milestones, assumptions and exclusions):
that is the ERP site's preset (TBO Smart's `docs/proposals.md` §3.2), so the hub shows whatever the
template says; nothing about it is fixed here.

**A customisation's price.** Each customisation in the scoping form (here and in the builder) has
a **Price** beside its days: blank charges its days at the ERP site's day rate, as before; a price
typed is sent as `price` on its row and the ERP site makes it a quotation line of its own
("Customisation: <item>"). This needs TBO Smart's priced customisations
(`customisation_rows` keeping `price`, `priced_customisation_line`); an ERP site without it drops
the price and charges the days.

The chat is **scripted**: its questions cost no tokens, and quick-reply chips are used wherever
the choices are fixed. It starts once the lead's profile is in, **greets with a recap** of what is
already known (website, what they do, industry, pain points, modules) and **skips every question
whose answer is known**; on a lead with a website and an industry the first question is the pain
points. In order:

1. The client's **website** (skipped when known). Only something typed like an address gets the
   URL check: "vasthubuiders" with a dot but no valid ending gets "That doesn't look like a
   website…" and stays **in the box** to fix (checked in the browser and again in the proxy).
   Anything else said here ("they need payroll and accounts") is an off-script answer (below) and
   the chat moves on. With the AI on, the ERP site reads a website into the profile; when it
   can't, its reason is shown in words. **No website** skips the read. Then what the client does
   and the industry, if still missing.
2. **Pain points**, asked outright with multi-select chips (Manual payroll, No real-time stock,
   GST filing is slow (VAT … in a Gulf company), Data in Excel; stored in English) plus a box for their own words or voice;
   **Send** takes the picks and the text together, one a line in the profile.
3. **What the client needs** (skipped when the requirements are filled) (typed, pasted or "Use the lead's notes"): kept as the requirements
   and, with the AI on, read into the form by the one extraction call (template, modules,
   customisations, users, hosting, AMC…); the assistant says what it filled.
4. **ERP or Digital Marketing** (chips; skipped when only one is on), then on ERP **ERPNext with
   any of these?** (Mobile app, Website, ERPNext customisation; **Done** with none is ERPNext on
   its own).
5. **Modules** (chips, the template's or the extraction's picked; **Done**).
6. **Customisations** (one short line each, split one a line, 1 day each until set; or "None").
   On ERP, asked only when the customisation add-on was picked.
7. **Mobile app / data migration / integrations / source code** (chips; on ERP without the mobile
   app, asked above), then which systems to connect when integrations is picked.
8. **Users** (chips 10 / 25 / 50 / 100 / Unlimited, or a number), **companies** (chips 1 / 2 / 3 /
   Unlimited, or a number), on ERP when the template asks it the **additional branches** (chips 0
   / 5 / 10, or a number) and **hosting** (chips). In the form each is a number with an
   **Unlimited** box.
9. **Timeline** (45 / 60 / 90 / 120 days, the suggested one marked), **payment terms**, **AMC**
   (a plan, or No AMC).
   In the summary (and the builder's scoping panel) the Timeline field
   (`ProposalTimelineField.vue`) also offers **Custom period…**: a number of days (1–1,000,
   starting from the template it was on), sent as `timeline_days`; the ERP site scales the
   nearest template's phases to it (TBO Smart's `chosen_timeline`). Picking a template again clears
   it. An ERP site without TBO Smart's custom period drops it and keeps the template.
   The Payment terms field (`ProposalPaymentTermsField.vue`) likewise offers **Custom
   milestones…**: this proposal's own milestones (a label and a share in %, starting at Advance
   50 / On go-live 50, add or remove up to 12), shown adding up to 100% or what they add up to;
   sent as `payment_milestones`, refused by the ERP site unless they make 100%. They replace the
   template in the Payment Terms section, its amounts and the quotation's payment schedule.
   Picking a template clears them; so does changing the proposal's template on the ERP site.
   (The templates themselves are edited in Settings → the proposal library.)
10. **Anything else** (added to the requirements).
11. Before offering Generate, the chat asks for whatever required profile field is still empty
    (industry, pain points).

**Industry field.** In the client profile form (`ClientProfileForm.vue`) Industry is a dropdown of
the ERP site's industries (`get_options`' `industries`, the list the lead form uses) plus
**Others**, which shows a box to type the industry. A value not on the list (typed, read from
the website, or set by the chat) shows as Others with its text, so nothing is lost.

**Off-script answers.** An answer that doesn't fit its question (an intent at the website step,
words where a number was asked) and **any answer in Malayalam script** go, with the AI on, to
`read_chat_answer`: one small structured call on the ERP site returns the English, the language,
and only the profile and scoping fields the text gives (the template, modules, customisations,
users, pain points…). The chat applies them over what it has (modules and customisations added,
profile fields filled only where empty), says what it took ("Got it. Modules: …"), and moves on.
Values are kept in English; the transcript keeps what was said and adds "Translated from
Malayalam: …" (or "…from Malayalam and English…") after it. With the AI off, or when the call
fails, the text stays in the box with a short note. An answer that fits costs nothing.

**Voice input** (`VoiceButton.vue`, in the chat and the builder's assistant): a mic beside the
input uses the browser's speech recognition (Web Speech API, `SpeechRecognition` or
`webkitSpeechRecognition`), English (en-IN) by default or Malayalam (ml-IN) with the EN / ML
toggle (locked while listening). The language, interim results and continuous mode are set
before `start()`; what is heard (interim text too) goes into the box through `v-model` to edit
before sending, and stays there if the answer is then refused. Its tooltip says what happens to
the audio, accurately: **"Uses your browser's speech service (Google in Chrome); nothing is sent
to TBO's servers or the AI."** It costs no tokens. The button is `aria-pressed` while listening,
shows "Listening…", and Esc stops it; in a browser without speech recognition (Safari, Firefox)
it stays disabled with a tooltip saying why.

Every way it can end without text says why, under the input (`role="alert"`):
`not-allowed` / `service-not-allowed` (the microphone is blocked for the site: allow it from the
lock icon), `audio-capture` (no microphone), `no-speech` (nothing heard), `network` (the
browser's speech service can't be reached), `language-not-supported` (switch to EN), any other
code in words with the code, a `start()` that throws, and an end with nothing heard ("Didn't catch
anything"). Stopping it yourself, or `aborted`, says nothing. A MediaRecorder recording sent for
server-side transcription (OpenAI) was considered as a fallback and left out: it would send audio
to an AI provider and cost per minute, against the privacy line above; the messages say to type
instead.

**Generate proposal** (in the chat's end and the header) creates the proposal with the transcript
and opens the builder. It keeps its normal look; while the profile's industry or pain points are
empty, "To generate, fill: Industry, Pain points" shows beside it (and at the chat's end), and
clicking either takes presales to the first missing field. With the
AI off the chat still works: chips and typed values go into the fields as they are, and "Write
… with AI" is hidden. The chat is calm: plain bubbles in the hub's neutrals, the brand only on the
picked chips and the primary button; `role="log"` with `aria-live`, every chip a button
(`aria-pressed` on multi-picks), Enter sends, keyboard reachable.

AI calls a typical proposal makes: **two** (the extraction and the narrative); **three** for a
lead's first proposal with a website (the summary is kept on the lead); none with the AI off.

### Edit proposal (`/helpdesk/leads/<lead>/proposals/<name>/setup`, `NewProposal.vue`)

The first page again for a draft proposal, reached by the builder's **Back** (Generate replaces the
New proposal page with the builder, so the browser's back skips it). It is filled from the
proposal (`get_proposal`): its template, client profile, requirements, scoping with its modules as
they are now, the assistant's transcript (the assistant starts shut, so it doesn't ask again;
**Back to the assistant** opens it), and on the Price card the proposal's price basis with its
prices (by Module, the modules' prices set by hand).
There is no Blank template and no AI checkbox (regenerating decides). **Update proposal** instead
of Generate: a new template or other modules go through `change_template` (the ERP site rebuilds
the modules), then `save_proposal` with the profile, requirements, scoping (the price basis with it) and, by Module, the Price card's
prices (a module the card leaves on its list price goes back to it), then `regenerate_proposal`
(sections edited by hand are kept and named in a toast); then back to the builder. A failure
shows inline and stays on the page.

### Builder (`/helpdesk/leads/<lead>/proposals/<name>`, `Proposal.vue`)

- **Delete draft** (a trash icon in the header, a draft the person can change only): asks first
  (red **Delete**; on a revision it says the version before stays), then `delete_proposal` deletes
  it on the ERP site, with its draft quotation, and goes to the lead. A proposal that went out
  isn't offered it, and the ERP site refuses it (TBO Smart's `delete_draft`).
- **Header:** a **Back** button (←: on a draft proposal the builder can edit, to its first page,
  **Edit proposal** below, asking first when there are unsaved edits; otherwise to the page
  before, or to the lead when the page was opened from a link; the New proposal page has the
  same), breadcrumb, status, **Share** (Copy link,
  Download PDF, Preview link), **Save changes** ("Saved" and off until something changes)
  or **Create revision** once sent, and **Send** as the one primary action (**Send again** once
  sent). On a draft **Mark ready** sits beside it as a secondary button; once marked, **Reopen**.
  Send is off with unsaved edits and while the ERP site gives reasons (a draft's share blockers,
  a marked one's send blockers), the first as its tooltip.
- **Send dialog:** **To** typed by hand (the lead's email, or whom it was last sent to, filled
  in; several addresses separated by commas), an optional **Cc** (comma-separated, copied on the
  email; added 2026-12-03, needs TBO Smart's `cc` on `send_proposal`, which an older ERP site
  ignores), a **Subject** (only when the options say `email_subject`, i.e. TBO Smart takes one;
  blank: the ERP site's own, "{company}: our proposal"), a message and *Attach the PDF too*. For a
  proposal (not the other documents) the subject and message start from the team's template
  with its placeholders filled in, and a line under the message says so, with **Edit the
  template** (or **Write one** while there is none) opening Settings → Rates and proposals; that
  link is left out on a phone, where Settings doesn't open. On a draft it
  says that sending marks it ready first, and Send marks it ready (`finalise_proposal`) and then
  sends; if marking fails nothing is sent and the reason shows in the dialog. If the send itself
  fails, a draft this Send marked ready is reopened, so it is a draft again; should that reopen
  fail too, the dialog says it is still marked ready.
- **Mark ready** fixes the draft's content and numbers (the form turns read-only, with "Ready to
  send. The content and the numbers are fixed; Reopen to change them."); **Reopen** makes it
  editable again. The ERP site refuses any change while it is marked.
- **Saving** sends the modules and scoping with the sections; the ERP site rebuilds the data
  sections not edited by hand, follows a suggested timeline and reprices the quotation, so a
  module's price, days or fit shows in Modules & Features, the timeline, the Investment and the
  payment amounts on save. What stops the repricing comes back as warning toasts.
- **Copy link:** a sent proposal's link at once. A draft must be marked ready first, then asks
  **"Share this draft?"**: it goes out as Send does but without an email (blocked the same way,
  e.g. pricing waiting for approval), then its link is copied. A draft's link shows the client
  nothing.
- **Download PDF** (the ERP site's A4 PDF, a draft's through its preview). Print was taken out
  of the Share menu on 2026-12-07; the PDF covers printing.
- **Can't send yet:** every reason in the ERP site's words; while a draft has no quotation (and
  the person may price it), a **Price the proposal** button there opens the pricing dialog, the
  same as the Investment section's. **With the client**
  (`ProposalTracking.vue`) once sent.
- **Template:** the Details show **Template: <name>**. The builder has no Change template
  button; to change the template or the modules, go **Back** to the edit page (Update proposal
  calls `change_template` when either changed).
- **Details:** title, valid till, **Letter head**
  (Default (<name>) or any Letter Head; editors see a warning when the ERP site has none), about
  how many pages against the template's length guide, and for editors the AI on this proposal
  (runs, tokens, estimated cost, and about how many tokens a full regenerate costs).
- **Assistant** (`ProposalAssistant.vue`): the kept transcript and "Ask for a change" ("add
  Payroll", "make it 90 days", "remove AMC"). Each message is one small call on the ERP site that
  maps to structured changes; the reply says what changed. Off with unsaved edits; a note when the
  AI is off.
- **Client, requirements and scoping** (collapsed): the profile, the requirements, the scoping
  form and the template picks, and **Regenerate proposal** (every section again; sections edited
  by hand are kept, and a dialog offers to rebuild them too).
- **Price** (`ProposalPriceEstimate.vue`, the first page's Price card): Module / App / Custom
  and the prices for the basis picked (a module's price as the proposal has it, an Item's rate
  say, until one is typed), customisations, branches and the total. Off unless the proposal is
  an editable draft the person may price. Save sends the scoping and the modules; the ERP site
  prices the quotation again when the prices or the basis changed. There is no Modules card:
  the modules and their days are changed on the first page (Back → Edit proposal → Update
  proposal), and the hub has no `price_from_modules` endpoint.
- **Sections** (`ProposalBlocks.vue`): the 23 master sections and any Image / Custom ones, each a
  collapsible card (the AI's, custom and image ones open; data ones shut) with an **On** switch,
  "AI" and "Edited" marks, **Regenerate** (AI sections) or **Reset to library** (data sections; a
  section edited by hand asks before writing over it), move up / down and remove; a heading,
  the text (paragraphs, "- " lists, "## " subheadings, "a | b" tables, "A → B" workflows) and an
  image (`ProposalImageField.vue`: upload, **From the library** (tagged images for the section
  first), replace, remove, alt text, caption, width) on every section but the Investment and
  the Acceptance. The Investment shows the pricing summary (`ProposalPricingSummary.vue`): the
  Quotation's number as a small staff-only reference linking to its desk form, its status, lines
  and discount, then the **net total, each tax line ("GST 18%") and the grand total**, the same
  figures as the client's Investment section, unsaved changes included (Live price); "No GST on this price…" (VAT for a Gulf company) when it has no taxes.
  In the pricing dialog a line's **Description** is a text area: Enter starts a new line, and the
  preview keeps the line breaks. The client's page and PDF keep them too, with a TBO Smart whose
  `client_document_style.html` does (`td .desc`, `pre-line`); an older one joins the lines.
- **Changes asked:** a revision the ERP site made because the client asked for changes shows who
  asked, when and their words at the top ("No reason given. Ask the client what to change." when
  they gave none).
- **Versions**, the **Send dialog** and **What the client sees** (`ProposalPreview.vue`: the
  cover, the contents with the parts, **At a glance** (tiles before section 1: the modules in
  scope, the timeline, the investment with taxes, the recommended AMC plan or else the valid-till
  date; shown when two or more are known), numbered sections and subsections, tables, workflow
  chains, the module cards (each with its effort days as a bar against the largest module, a
  "n modules · d days of effort" line above them, and, when the proposal spans more than one
  app, grouped and labelled by app), the timeline bar, the **investment split** (a stacked bar and legend over the
  quotation's lines, the largest four and "Other", or the project alone when consolidated, then
  the taxes; shares of the grand total, line amounts scaled for any discount), and the
  shapes TBO Smart's `draw_parts` draws (`drawParts` in `proposals.ts`, the same rules): a
  "Figure | label | detail" table as big-number tiles, two or more short subsections in a row
  as cards, Deliverables as cards, Out of Scope and Assumptions as numbered rows with the lead
  words ("Extra integrations: …") in bold, and "> " lines as a highlight ("title | tag"); the
  Implementation Plan's phases as numbered markers on a line; the payment milestones as columns
  (the amount in a band, darkest first) with the grand total under them; and, when the Warranty
  & Support text names a free period ("six months", "90 days"), a go-live → optional AMC line
  above the AMC plans. Cards, tiles and markers take the client document's accents in turn
  (`DOC_TONES`: teal, green, orange, red; `DOC_TONE_INK` for big numbers), the AMC plan cards (a card a plan: a header band with
  its name and yearly fee, brand-filled with a Recommended tag and raised for the recommended
  one, `scoping.amc_plan`, gray for the others; a Coverage bar, "n of m" features included;
  then the features with a round ✓ / – mark; the table hidden, as TBO Smart's `amc_plans` draws it), payment amounts (of
  the grand total), the price
  as the proposal's pricing mode says (the builder no longer switches it) with the net total, each tax line and the grand total, the signature
  boxes and the letter head; the ERP site's page and PDF are the
  real thing). It fits its column with no horizontal overflow at 1280, 1440 and 1920 px and at
  phone width: long words (links, emails) wrap, and a letter head's HTML with fixed widths is
  kept within it.
- **The preview follows the editor** (the owner's request of 2026-12-14). At 1280 px and wider the
  preview scrolls on its own, as tall as the page's scroll area (it used to be one sticky column
  that scrolled with the page, so a section further down was out of sight). Opening a section,
  or clicking or tabbing into one (`ProposalBlocks` emits `active` with its index and its card's
  top on screen), scrolls the preview so that section sits level with the card on the left, or
  at the preview's top when the card is above it. It never goes lower than halfway down. The section gets an
  orange marker at its left edge. Moving within the same section doesn't scroll again, so
  typing never makes the preview jump. Cover scrolls to the top. A section the client doesn't
  see (off or empty) leaves the preview where it is. Smooth scrolling, or instant with reduced
  motion. On narrower screens the preview stays below the editor and nothing scrolls.
- States: skeleton while loading, an error with Try again and Back to the lead.

#### AMC fees (`ProposalAmcFees.vue`, `amcFees.ts`)

The owner's request of 2026-12-11: the AMC section's plans are priced either as a **percentage**
of the project or by **manual pricing**, picked on a **Yearly fees** card at the top of the AMC
section (shown once its text has the plan table, "What you get | Basic | Premium | …").

- **Percentage:** each plan has its own percentage, starting at Basic 10%, Premium 12%,
  Enterprise 15% (the owner's AMC card) and 15% for a plan by any other name. The base is the
  quotation's **net total** (after discount, before tax); before the proposal is priced the card
  says to price it first and writes nothing. Each fee is rounded to the whole unit and shown with
  its amount **in words** (rupees in lakh and crore, "Rupees Twenty Eight Thousand only"; other
  currencies "AED Fifteen Thousand only").
- **Manual pricing:** a yearly fee box a plan; an emptied box writes "–".
- **Include GST** (the owner's request of 2026-12-17): a switch on the card adds GST to every
  fee, at the rate the proposal's price charges (its quotation's taxes over its net total, e.g.
  18%; `taxRate`). Off until the price has GST. With it on, the fee row holds the amount with GST
  and says so ("Yearly fee | ₹8,260 incl. GST | …", which is how the card knows it is on after a
  reload), each percentage line reads "Basic: 10% of the project price before tax, ₹7,000 a year
  + GST ₹1,260 = ₹8,260 (Rupees Eight Thousand Two Hundred Sixty only)", the words being the
  amount with GST, and the preview's plan card shows the amount with "a year, incl. GST". Manual
  boxes stay before GST (worked back from the cell at the rate) with the amount with GST beside
  them. Switching it off writes the fees before GST again.
- **They follow the price** as it is typed (`repriceAmc`, from the builder, with the section open or
  not): percentage fees move with the total before tax, fees typed by hand are converted with the
  currency, a new GST rate rewrites the fees that include it, and **No tax** takes the GST off them.
- **Where it is kept:** in the section's text, because the ERP site draws the client's page and
  PDF from it and drops scoping keys it doesn't know (a new scoping field would need TBO Smart).
  The table's last row becomes "Yearly fee | ₹28,000 | …" (added when missing), and in percentage
  mode a paragraph a plan follows the text: "Basic: 10% of the project price before tax, ₹28,000
  a year (Rupees Twenty Eight Thousand only)". Those lines are how the card knows the mode and the
  percentages again after a reload, so their wording is fixed (English, not translated).
  Switching to manual removes them and keeps the fees as they were.
- **A repriced proposal:** Save reprices the quotation; when its net total changes the card
  rewrites the percentage fees, so the text needs one more Save.
- Typing in the text box itself is never overwritten; Reset to library brings back the library's
  fees, read as manual pricing.

#### AMC points (`ProposalAmcPoints.vue`, `amcFees.ts`)

The owner's request of 2026-12-17: every point of the owner's AMC card shows on the plans, and the
salesperson can add their own. Under Yearly fees, a **What each plan includes** card (shown with
the plan table) lists the table's rows above its fee row, a point each: its name and a box a plan.

- **Edit:** rename a point, write each plan's value (a detail; "Yes" when included with nothing
  to add; an empty box is "–", not included), move it up or down, remove it (not the last one: a
  table needs a row besides its fee row). **Add point** adds "New point" with every plan "–".
  Written into the plan table as the text is typed, kept on one line with " | " made " / ", so
  the ERP site's page and PDF show the same points.
- **Standard points** (`STANDARD_POINTS`, the owner's card of 2026-12-16), by the plans' usual
  names; a plan by another name gets "–":

  | Point | Basic | Premium | Enterprise |
  | --- | --- | --- | --- |
  | Bug fixes | Yes | Yes | Yes |
  | Support | Ticketing system, business hours | Ticketing and email, business hours | Ticketing, email and a dedicated contact person, extended hours |
  | Health checks | Quarterly | Monthly | Monthly, with a report |
  | Response | Next business day | 4 business hours | 2 hours for critical issues |
  | New features | Quoted separately | 2 days a year included | 6 days a year included |
  | Version upgrades | Minor updates and patches | Minor updates, 1 major upgrade a year | All minor and major upgrades |
  | User training | – | 4 hours a year | 8 hours a year |
  | Indian compliance updates | GST rule changes | GST, e-invoicing and e-way bill | GST, e-invoicing and e-way bill, priority rollout |

  When the table misses any of them or words one differently, the card says how many and offers
  **Use standard points**: the eight in this order, as above, then the table's own other points
  as they were. The fee row and the percentage lines are kept. Nothing changes until it is
  pressed, so a proposal is never rewritten by opening it.
- New proposals take their AMC text from the ERP site's template (the AMC plans library); the
  standard points there are the ERP site's to change.

### The documents after the proposal in the builder

The same page (`Proposal.vue`) for every type, reading the type from the options
(`document_types`): a quotation or an agreement has no assistant, no client and scoping form and
no module editor (they keep what they copied); its sections are its type's (`section_types`, the
agreement's Parties, Purpose, Change Requests, Intellectual Property, Confidentiality and
Termination added to the block labels); the preview's cover shows the type ("Quotation",
"Project Agreement"), no part titles, and no contents for a quotation, with the type's default
headings. A quotation is priced here (the pricing dialog, *Request
approval*); an agreement shows the accepted quotation's (or, while the proposal is the
quotation, the accepted proposal's) price read only and has a **Project start
date** (Send says to set it; saving a new one dates the timeline and the purpose on the ERP site,
unless they were edited by hand). The status reads "Signed" for
an accepted agreement.

### The BRD's client questionnaire (`DocumentQuestionnaire.vue`)

On a BRD, above its sections: the questions for the client by section, how many are answered,
each answer with "New" (info) or "In the BRD" (success), and questions the AI asked marked so. On a
draft, presales rewords, removes or adds questions (a section and a question) and saves them;
answered questions can't be changed. **Share with the client** copies the questionnaire's own link
(it shows only the questions, never the draft) or sends it by email from the ERP site. When the
client has sent new answers, the primary **Update from n new answers** rebuilds only the sections
they belong to (the ERP site rewrites the narrative ones in one small AI call) and says which.
Closed once the BRD is approved, declined or revised.

### The project page

A project made from a plan (`custom_crm_lead`) shows the same Documents strip above its overview,
read only (no next action: the lead is where the documents are worked), for people who use Leads;
anyone else doesn't see it (`get_project_detail` returns `crm_lead`).

### The project straight from the lead (`create_project_from_lead`)

When the steps before the project were skipped (or a repeat client starts at the project), *Create
project* makes the hub's project from the lead, once: named "<client> - <lead type>", the client
when an HD Customer has its name, `custom_crm_lead` kept. The ERP site checks that the person may
make it now and keeps it on the lead's Project step (`link_project` with no plan); when it refuses,
the project just made is deleted, so nothing is left behind (it refuses while an approved plan,
or a content lead's accepted proposal, is what makes the project). Pressing it again finds the
same project. All three *Create project* paths (lead, plan, proposal) look the project up only in
the company being worked in (`proposals.this_division`: the project's `division` is the active
company, or empty for a Super Admin's "All companies"), and a new project takes that company. The UAT sign-off tests the plan's SRS, so on such a project the card shows the ERP
site's note instead of a UAT button, and the UAT step can be skipped from its menu (a UAT without
an SRS is a follow-up to TASK-2026-01777).

### The project from the plan (`create_project_from_plan`)

With the plan approved, *Create project* reads the plan from the ERP site and makes the hub's own
project once, through the existing project creation (`tasky.api.create_project`, so the creator is
its manager): named "<client> - <solution>" (numbered when the name is taken), the plan's start and
go-live, the client when an HD Customer has its name, the project type from the solution
(ERPNext → ERP Implementation, mobile → Mobile App, website → Website); then a task for each
phase's deliverable and a milestone task at each phase's end, each in its phase
(`custom_phase`) with the phase's dates. The project keeps the lead and the plan
(`custom_crm_lead`, `custom_crm_plan`, and who made it, `custom_crm_acting_user`, whom the hub
asks the ERP site as later), and the plan is told its project (`link_project`), so the
chain moves on. Pressing it again finds the same project (by the plan) and adds nothing. After
that the project is where the work is planned; changing the plan doesn't change it.

### The SRS in the builder

An SRS has a **Module Specification** section a module, headed by the module's name (and one for
the customisations), with its numbered requirements (FR-ACC-01 …) and acceptance criteria as a
table; regenerating one is one small AI call for that module on the ERP site, *Reset to library*
none. The module library editor has each module's SRS text (requirements "requirement | how the
client accepts it", roles, screens and fields, validations, notifications).

### Settings → Rates and proposals (`components/Settings/Sales/`)

For everyone who sees Leads; read only for people who may not change it on the ERP site.
Everything here lives on the one ERP site, shared by every company, and each section's
description says so ([companies.md](companies.md#the-active-company)).

- **Segment rate card**, **Service rates**, **Proposal letter head** (as before).
- **Proposal email**: the team's proposal email template (below), saved with the page's Save.
  Unlike the rest of the page anyone who sees Leads may change it, and the read-only notice
  says so. Shown once the ERP site sends `email_template`.
- **Proposal templates** (`ProposalTemplateEditor.vue`): name, solution type, description, **Price**
  (With price / Without price, above), length
  guide, the **scoping questions** it asks, its **default modules**, the default packages and the
  sections (on or off, with each one's guidance).
- **Payment terms templates** (`PaymentTermsSettings.vue`): the ERP site's Payment Terms library
  items as their own list (each with its milestones in words and a small split bar), and a
  dialog to add or edit one: its name (as the proposal's Payment terms list shows it), its
  milestones (`PaymentMilestonesEditor.vue`, the same rows as a proposal's Custom milestones:
  a label and a share each, up to 12, Save only when they add up to 100%), solution types, order
  and enabled; Delete asks once. Saved as the library item's text, "Milestone | 30" a line
  (`milestonesBody` / `parseMilestones` in `proposals.ts`, a header row skipped). Payment Terms
  is left out of the Section libraries list, so it is managed in one place.
- **Module catalogue**, **Section libraries** and **Proposal images**
  (`ProposalLibrarySettings.vue`): each record edits in a dialog. A module: name, usual fit,
  effort, default price, Item, image tag, what it covers, key features, scope ("Subsection |
  line"), deliverables, assumptions, out of scope, workflow, solution types, enabled, and **Draft
  with AI** (fills the text once for review; nothing is saved until Save). A library item: its
  library (company overview, solution components, scope, workflows, architecture, deliverables,
  phases, timeline templates, roles, investment notes, warranty, AMC
  plans, assumptions, out of scope, risks, terms, agreement clauses), title, text, subsection (an
  agreement clause: its section), days, yearly price,
  condition, order, solution types, enabled. An image: upload (PNG, JPEG, WebP up to 5 MB),
  title, alt text, the sections and modules it suits.

### The team's proposal email

The owner's request of 2026-12-08: salespeople edit the email a proposal goes out with, as a
template. One template for the whole sales team, which anyone in sales may change (not only the
preset editors): its **subject** (up to 140 characters) and **message** (up to 2,000). It lives
on the ERP site (TBO Smart Settings → Proposal email subject / message), like the proposal
templates, so every company shares the one wording. The options carry it as `email_template: {subject, message}`.

The text is stored with its placeholders and the Send dialog fills them in
(`fillEmailTemplate` in `proposals.ts`), so the salesperson sees the final words and can change
them for this one client before sending: `{client}` (the lead's company, else its name),
`{contact}` (the person on the lead), `{title}` (the proposal's title) and `{my_name}` (the
sender's full name). Anything else in braces stays as typed. The link to the proposal always
follows the message (the ERP site adds it). Blank subject or message: the ERP site's standard
wording, as before. Only proposals use it; the other documents (quotation, BRD, agreement…) keep
the ERP site's own wording, which names their type.

Needs TBO Smart with `save_email_template`, `email_template` and `subject` on `send_proposal`
(the `feat/proposal-email-subject` change). On an older ERP site the options carry neither, so
Settings shows no Proposal email section and Send no Subject box: nothing changes.

## Tests

`helpdesk/tests/test_proposals.py` with `test_utils.FakeCRM`: only people who use Leads; reads GET
and writes POST to the proposals API as the signed-in person, with the arguments trimmed and
typed (the email subject and the team's email template among them, its placeholders sent as
typed); the rate card on the leads API; a reason required for an approval request; the ERP site's
reason reaching the page; an image upload checked here and then posted on; the default letter
head; the letter head's HTML sanitised for the preview; the start flow (profile, website read,
lead notes, extraction, create with scoping, requirements, profile, chat and no tax; a blank text
refused); regenerate, chat edits, pricing from modules, share, library images and the library
methods posted with their arguments; a library image over 5 MB refused here; the documents after
the proposal (`create_document` posted with its source and type, an unknown type refused here,
`get_document_chain` read); Mark ready / Reopen and the off-script chat answer posted with their
arguments, a blank answer refused here; the BRD's questionnaire methods posted (questions as a
list, a non-list refused here, blank recipients dropped); a step made from the lead
(`create_document` with `lead`, one of `source` or `lead` required); skipping and bringing back
posted with their arguments (the reason trimmed, the steps as compact JSON) and refused here
without a step, with steps that aren't a list, a blank or over-long reason, or another status; the
ERP site's reason for a refused skip reaching the page; a proposal sent outside posted with its
file and note (the name and the note trimmed, a blank note sent as none) and refused here without
a file, with one over 10 MB or a note over 500 characters; the project straight from the lead (named
from the client and the lead type, linked with no plan, made once) and not left behind when the
ERP site refuses it.
