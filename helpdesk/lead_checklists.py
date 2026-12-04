"""The discovery checklists a salesperson fills in at a lead's first meeting
(docs/lead-checklists.md), one per kind of work the lead may buy.

Each checklist is sections of parts; a part is one of:

- `fields`: labelled answers (`multiline` for a longer one), each answer a string;
- `checks`: items to tick, each answer `{"done": bool, "notes": str}`;
- `table`: rows of columns, the answer a list of `{"done": bool, <column>: str}`. A table with
  `rows` has those fixed rows (their label is the first column); one with `blank_rows` starts
  with that many empty rows and can take more, up to `MAX_TABLE_ROWS`.

A section may have an `intro` (under its title) and a `notice` (a warning under its parts).
Item ids are unique within their checklist and are the keys of the saved answers: rename one
and what was saved under it is dropped on the next save. A checklist without sections is
offered as "not ready yet"."""

from frappe import _

ERP_TYPE = "ERP / Software"
CONTENT_TYPE = "Content / Digital Marketing"
BOTH_TYPE = "ERP + Digital Marketing"
ERPNEXT = "ERPNext"
DIGITAL = "Digital Marketing"
# which checklists a lead of each type gets; a lead with no type (or one the hub doesn't know)
# may use any of them
FOR_LEAD_TYPE = {
    ERP_TYPE: (ERPNEXT,),
    CONTENT_TYPE: (DIGITAL,),
    BOTH_TYPE: (ERPNEXT, DIGITAL),
}
MAX_TABLE_ROWS = 30
MAX_TEXT = 5000
# the meetings a checklist is carried through (1st, 2nd, 3rd ... meeting with the lead)
MAX_MEETINGS = 10
# the lead stages that close a meeting, and which meeting that was
MEETING_STAGES = {
    "First Meeting Completed": 1,
    "Second Meeting Completed": 2,
    "Third Meeting Completed": 3,
}


def meeting_label(number: int) -> str:
    """ "1st meeting", "2nd meeting", ... as the dialog and the PDF name a round."""
    return {1: _("1st meeting"), 2: _("2nd meeting"), 3: _("3rd meeting"),}.get(
        number
    ) or _("Meeting {0}").format(number)


def fields(*items: tuple, multiline: bool = False) -> dict:
    return {
        "kind": "fields",
        "items": [
            {"id": item_id, "label": label, "multiline": multiline}
            for item_id, label in items
        ],
    }


def checks(*items: tuple) -> dict:
    return {
        "kind": "checks",
        "items": [{"id": item_id, "label": label} for item_id, label in items],
    }


def table(
    item_id: str,
    columns: tuple,
    rows: tuple = (),
    blank_rows: int = 0,
    ticks: bool = True,
) -> dict:
    """`ticks`: each row has a box to tick, as on the printed checklist."""
    return {
        "kind": "table",
        "id": item_id,
        "columns": [{"id": col_id, "label": label} for col_id, label in columns],
        "rows": list(rows),
        "blank_rows": blank_rows,
        "ticks": ticks,
    }


ERPNEXT_SECTIONS = [
    {
        "id": "meeting",
        "title": "Meeting details",
        "parts": [
            fields(
                ("meeting_when", "Meeting date and time"),
                ("meeting_mode", "Meeting mode / location"),
                ("sales_rep", "Sales representative"),
                ("client_attendees", "Client attendees and designations"),
                ("other_participants", "Other participants"),
            )
        ],
    },
    {
        "id": "company",
        "title": "Company / business profile",
        "parts": [
            checks(
                ("company_name", "Registered company name"),
                ("brand_name", "Brand / trade name (if different)"),
                ("industry", "Industry / business type"),
                ("year_established", "Year established"),
                ("head_office", "Head office address"),
                ("primary_location", "Primary business location"),
                ("employees", "Approximate number of employees"),
                ("products_services", "Main products / services"),
                ("operations", "Brief description of business operations"),
            )
        ],
    },
    {
        "id": "branches",
        "title": "Branches / offices / warehouses",
        "intro": "Every branch, office, warehouse, factory or other operating location.",
        "parts": [
            table(
                "branches",
                (
                    ("location", "Branch / location name"),
                    ("address", "Address / city"),
                    ("location_type", "Location type"),
                    ("contact", "Contact person & phone"),
                ),
                blank_rows=4,
            ),
            fields(("branch_notes", "Branch-related notes"), multiline=True),
        ],
    },
    {
        "id": "online",
        "title": "Website, online presence & company materials",
        "parts": [
            checks(
                ("has_website", "Does the company have an official website?"),
                ("website_url_check", "Website URL (if available)"),
                ("website_active", "Is the website currently active and updated?"),
                ("linkedin", "LinkedIn company page available?"),
                (
                    "social_media",
                    "Facebook / Instagram / other social media pages available?",
                ),
                ("brochure", "Company brochure / company profile available?"),
                ("catalogue", "Product or service catalogue available?"),
                ("presentation", "Company presentation / portfolio available?"),
                (
                    "other_materials",
                    "Other marketing or reference materials available?",
                ),
            ),
            fields(
                ("website_url", "Website URL"),
                ("social_links", "Social media links"),
                ("documents_received", "Documents / links received"),
                ("documents_pending", "Documents / links pending"),
            ),
        ],
    },
    {
        "id": "contacts",
        "title": "Primary contact & key stakeholders",
        "parts": [
            table(
                "stakeholders",
                (
                    ("role", "Contact role"),
                    ("name", "Name"),
                    ("designation", "Designation"),
                    ("phone", "Phone / WhatsApp"),
                    ("email", "Email"),
                ),
                rows=(
                    "Primary contact",
                    "Decision maker",
                    "Accounts / Finance",
                    "Operations / Department lead",
                    "IT / Technical contact",
                    "Other key contact",
                ),
            ),
            fields(("preferred_contact", "Preferred communication method / time")),
        ],
    },
    {
        "id": "challenges",
        "title": "Existing system & business challenges",
        "parts": [
            checks(
                (
                    "manual_excel",
                    "Currently managing operations manually / using Excel",
                ),
                (
                    "existing_system",
                    "Using an existing ERP / CRM / accounting software",
                ),
                ("lead_follow_up", "Lead and customer follow-up challenges"),
                ("sales_quotation", "Sales and quotation management challenges"),
                ("purchase_supplier", "Purchase and supplier management challenges"),
                ("stock_tracking", "Inventory / warehouse / stock tracking challenges"),
                (
                    "project_tracking",
                    "Project / production / service tracking challenges",
                ),
                ("billing", "Billing, accounting, payment or collection challenges"),
                ("reporting", "Reporting and management visibility challenges"),
                ("other_challenges", "Other business challenges"),
            ),
            fields(
                ("existing_software", "Existing software name(s)"),
                ("reason_erpnext", "Reason for considering ERPNext"),
            ),
        ],
    },
    {
        "id": "modules",
        "title": "ERP modules required",
        "intro": "Tick the modules the client has said they may need.",
        "parts": [
            checks(
                ("module_sales", "Sales and CRM"),
                ("module_purchase", "Purchase and Vendors"),
                ("module_inventory", "Inventory and Warehouse"),
                ("module_accounts", "Finance and Accounting"),
                ("module_hr", "HR and Payroll"),
                ("module_projects", "Project Management"),
                ("module_manufacturing", "Manufacturing / Production"),
                ("module_service", "Service / After-Sales / AMC"),
                ("module_assets", "Asset Management"),
                ("module_quality", "Quality Control"),
                ("module_documents", "Document Management"),
                ("module_reports", "Reports and Dashboards"),
                ("module_approvals", "Approval Workflows"),
                ("module_mobile", "Mobile Application"),
                ("module_portal", "Customer / Vendor Portal"),
                ("module_integrations", "Third-party Integrations"),
                ("module_other", "Other modules"),
            )
        ],
    },
    {
        "id": "departments",
        "title": "Department-wise requirements",
        "parts": [
            table(
                "departments",
                (
                    ("department", "Department"),
                    ("current", "Current process / activities"),
                    ("improve", "What should ERP improve or automate?"),
                    ("notes", "Notes"),
                ),
                rows=(
                    "Sales / CRM",
                    "Purchase",
                    "Inventory / Warehouse",
                    "Accounts / Finance",
                    "HR / Payroll",
                    "Operations / Projects",
                    "Production / Manufacturing",
                    "Service / Support",
                    "Other",
                ),
            ),
            fields(
                ("department_notes", "Department-wise additional notes"), multiline=True
            ),
        ],
    },
    {
        "id": "customization",
        "title": "Customization & integration requirements",
        "parts": [
            checks(
                ("custom_fields", "Custom fields, forms or data entry screens"),
                ("custom_reports", "Custom reports / dashboards"),
                ("approval_levels", "Approval levels and workflows"),
                ("whatsapp", "WhatsApp integration"),
                ("email_sms", "Email / SMS integration"),
                ("payment_gateway", "Payment gateway / banking integration"),
                ("ecommerce", "Website / e-commerce integration"),
                ("existing_integration", "Integration with existing software"),
                ("other_integrations", "Other third-party integrations"),
            )
        ],
    },
    {
        "id": "technical",
        "title": "Users, data & technical requirements",
        "parts": [
            checks(
                ("user_count", "Approximate number of ERP users"),
                ("user_roles", "Departments and user roles to be created"),
                ("permissions", "Role-based access / permission requirements"),
                ("hosting", "Cloud-based or on-premise preference"),
                ("migration", "Existing data to be migrated"),
                ("data_source", "Data source / format (Excel, existing ERP, etc.)"),
                ("mobile_access", "Mobile access required?"),
                ("training", "User training required?"),
                ("support", "Support and maintenance expectations"),
            )
        ],
    },
    {
        "id": "documents",
        "title": "Documents / information to request",
        "parts": [
            checks(
                ("doc_profile", "Company profile / brochure"),
                ("doc_branches", "Branch and location list"),
                ("doc_products", "Product / service list or catalogue"),
                ("doc_quotation", "Existing quotation / proposal sample"),
                ("doc_invoices", "Sample sales and purchase invoices"),
                ("doc_parties", "Customer and supplier data (sample, if available)"),
                ("doc_stock", "Inventory / stock report"),
                ("doc_workflow", "Current workflow / process documents"),
                ("doc_software", "Existing software details"),
                ("doc_reports", "Sample reports / formats"),
                ("doc_other", "Other relevant documents"),
            )
        ],
    },
    {
        "id": "expectations",
        "title": "Project expectations & commercial discussion",
        "parts": [
            checks(
                ("top_problems", "Top business problems the client wants ERP to solve"),
                ("timeline", "Expected implementation timeline"),
                ("start_date", "Preferred project start date"),
                ("budget_range", "Budget range (if discussed)"),
                ("urgency", "Project priority / urgency"),
                ("decision_process", "Decision-making process and stakeholders"),
                ("other_expectations", "Other expectations"),
            ),
            fields(
                ("priority_1", "Top priority 1"),
                ("priority_2", "Top priority 2"),
                ("priority_3", "Top priority 3"),
                ("budget_discussed", "Budget discussed"),
                ("expected_timeline", "Expected timeline"),
            ),
        ],
    },
    {
        "id": "summary",
        "title": "Sales team summary & follow-up",
        "parts": [
            fields(
                ("key_requirements", "Key requirements discussed"),
                ("modules_identified", "Modules identified"),
                ("main_challenges", "Main challenges"),
                ("to_review", "Customizations / integrations to review"),
                ("needs_clarification", "Requirements needing clarification"),
                ("pending_from_client", "Information / documents pending from client"),
                (
                    "internal_clarification",
                    "Internal clarification needed from ERP / technical team",
                ),
                ("next_action", "Next action agreed"),
                ("responsible", "Responsible person"),
                ("follow_up_date", "Follow-up date"),
            ),
            fields(("additional_notes", "Additional sales team notes"), multiline=True),
        ],
    },
    {
        "id": "actions",
        "title": "Follow-up action tracker",
        "parts": [
            table(
                "action_tracker",
                (
                    ("action", "Action item"),
                    ("responsible", "Responsible person"),
                    ("due", "Due date"),
                    ("status", "Status / notes"),
                ),
                blank_rows=4,
            )
        ],
    },
]

DIGITAL_SECTIONS = [
    {
        "id": "client",
        "title": "Client & business information",
        "parts": [
            fields(
                ("brand_name", "Business / brand name"),
                ("category", "Business category / industry"),
                ("contact_person", "Primary contact person"),
                ("designation", "Designation"),
                ("phone", "Official phone number"),
                ("whatsapp", "WhatsApp number (if different)"),
                ("email", "Official email address"),
                ("address", "Business address"),
                ("website", "Website URL (if available)"),
            )
        ],
    },
    {
        "id": "accounts",
        "title": "Digital accounts & access status",
        "intro": "Account links, usernames / handles, ownership and access status. "
        "Don't enter passwords here.",
        "parts": [
            table(
                "accounts",
                (
                    ("platform", "Platform / asset"),
                    ("existing", "Existing? (Y/N)"),
                    ("account", "Account name / URL / handle"),
                    ("access", "Access / admin status"),
                ),
                rows=(
                    "Instagram",
                    "Facebook Page",
                    "YouTube Channel",
                    "Google Business Profile",
                    "Meta Business Suite",
                    "Meta Business Portfolio / Business Manager",
                    "Meta Advertising Account",
                    "Official business email",
                    "Website / domain access (if applicable)",
                ),
            ),
            fields(
                ("missing_access", "Missing accounts / access required"), multiline=True
            ),
        ],
    },
    {
        "id": "new_accounts",
        "title": "New account creation & naming approval",
        "parts": [
            checks(
                (
                    "new_email",
                    "Official business email ID to be created (if not already available)",
                ),
                (
                    "instagram_handle",
                    "Instagram username / handle suggestions approved",
                ),
                ("facebook_name", "Facebook Page name approved"),
                ("youtube_name", "YouTube channel name approved"),
                ("gbp_name", "Google Business Profile name confirmed"),
                (
                    "meta_portfolio",
                    "Meta Business Suite / Business Portfolio setup required",
                ),
                ("meta_ad_account", "Meta advertising account setup required"),
            ),
            table(
                "names",
                (
                    ("platform", "Platform"),
                    ("preferred", "Client's preferred name / suggestion"),
                    ("approved", "Final approved name / handle"),
                ),
                rows=(
                    "Official email ID",
                    "Instagram",
                    "Facebook Page",
                    "YouTube",
                    "Google Business Profile",
                ),
                ticks=False,
            ),
            fields(
                ("creation_notes", "Account creation instructions / approval notes"),
                multiline=True,
            ),
        ],
    },
    {
        "id": "brand",
        "title": "Brand identity & creative assets",
        "parts": [
            checks(
                (
                    "logo",
                    "Official logo received (preferably high-resolution / vector format)",
                ),
                ("logo_source", "Logo source file available (if any)"),
                ("brand_colours", "Brand colours / colour codes shared"),
                (
                    "logo_direction",
                    "Preferred logo theme or design direction discussed",
                ),
                ("brand_guidelines", "Brand guidelines available (if any)"),
                ("photos_videos", "Existing photos and videos received"),
                (
                    "team_photos",
                    "Team / owner / workplace photos received (if relevant)",
                ),
                ("product_images", "Product / service images received"),
                (
                    "brochures",
                    "Existing brochures, catalogues or company profile received",
                ),
            ),
            table(
                "assets",
                (
                    ("asset", "Asset"),
                    ("received", "Received? (Y/N)"),
                    ("remarks", "File / link / remarks"),
                ),
                rows=(
                    "Logo",
                    "Brand guidelines / colours",
                    "Photos",
                    "Videos",
                    "Brochure / company profile",
                    "Product / service catalogue",
                ),
                ticks=False,
            ),
            fields(
                ("design_preferences", "Brand and design preferences"), multiline=True
            ),
        ],
    },
    {
        "id": "offers",
        "title": "Business services, products & offers",
        "parts": [
            checks(
                ("service_list", "Complete list of services / products received"),
                (
                    "service_benefits",
                    "Description and key benefits of each service / product received",
                ),
                (
                    "menu",
                    "Menu list received (for restaurant / food businesses, if applicable)",
                ),
                ("current_offers", "Current offers, discounts and promotions shared"),
                ("packages", "Special packages / seasonal offers shared"),
                (
                    "pricing",
                    "Pricing details confirmed (where relevant and approved for marketing)",
                ),
                ("usps", "Unique selling points (USPs) identified"),
                (
                    "faqs",
                    "Frequently asked customer questions / key selling points collected",
                ),
            ),
            table(
                "services",
                (
                    ("item", "Service / product / menu item"),
                    ("description", "Description / price (if applicable)"),
                    ("priority", "Priority / notes"),
                ),
                blank_rows=4,
                ticks=False,
            ),
            fields(
                ("offer_terms", "Offers, validity dates, terms and conditions"),
                multiline=True,
            ),
        ],
    },
    {
        "id": "locations",
        "title": "Business locations & service coverage",
        "parts": [
            checks(
                ("head_office", "Head office / main business location confirmed"),
                ("branches", "All branch locations collected"),
                ("service_areas", "Service-providing locations / areas confirmed"),
                (
                    "coverage",
                    "Delivery or service coverage areas confirmed (if applicable)",
                ),
                ("gbp_locations", "Google Business Profile location(s) verified"),
            ),
            table(
                "location_list",
                (
                    ("location", "Location / branch"),
                    ("address", "Full address"),
                    ("coverage", "Services available / coverage area"),
                ),
                blank_rows=4,
                ticks=False,
            ),
            fields(
                ("location_details", "Location-specific details / Google Maps links"),
                multiline=True,
            ),
        ],
    },
    {
        "id": "gbp",
        "title": "Google Business Profile information",
        "parts": [
            checks(
                (
                    "gbp_display_name",
                    "Business name as it should appear on Google confirmed",
                ),
                ("gbp_category", "Primary business category confirmed"),
                (
                    "gbp_more_categories",
                    "Additional business categories identified (if relevant)",
                ),
                ("gbp_description", "Business description provided"),
                ("gbp_phone", "Official phone number confirmed"),
                ("gbp_website", "Website URL confirmed (if available)"),
                ("gbp_address", "Business address or service area confirmed"),
                ("gbp_hours", "Business hours and holiday hours collected"),
                ("gbp_services", "Services / products to list on profile collected"),
                ("gbp_photos", "Business photos / logo / cover image received"),
                (
                    "gbp_keywords",
                    "Keywords / search phrases the client wants to target discussed",
                ),
                (
                    "gbp_ownership",
                    "Existing profile ownership and manager access verified",
                ),
            ),
            fields(
                ("search_terms", "Primary Google search terms / keywords"),
                ("more_keywords", "Additional keywords / phrases"),
                ("business_hours", "Business hours"),
                ("gbp_link", "Google Business Profile link"),
                ("gbp_owner", "Current profile owner / admin"),
            ),
            fields(("gbp_notes", "Google Business Profile notes"), multiline=True),
        ],
    },
    {
        "id": "goals",
        "title": "Digital marketing goals & target audience",
        "parts": [
            checks(
                (
                    "objective",
                    "Main marketing objective identified (awareness / leads / enquiries / sales / visits)",
                ),
                ("customer_groups", "Target customer groups identified"),
                (
                    "age_profile",
                    "Target age group / customer profile discussed (if relevant)",
                ),
                (
                    "target_locations",
                    "Target locations / geographic audience confirmed",
                ),
                ("languages", "Preferred language(s) for content confirmed"),
                ("competitors", "Competitors / reference pages shared"),
                ("tone", "Preferred content style / tone discussed"),
                ("platforms", "Platforms to focus on confirmed"),
            ),
            fields(
                ("goal_answer", "What is the primary goal of digital marketing?"),
                ("customers_answer", "Who are the target customers?"),
                ("locations_answer", "Which locations should be targeted?"),
                ("languages_answer", "Which languages should be used?"),
                ("references_answer", "Any competitor / reference links?"),
                ("preferences_answer", "Any content or design preferences?"),
            ),
        ],
    },
    {
        "id": "approvals",
        "title": "Content, offers & approval process",
        "parts": [
            checks(
                (
                    "content_owner",
                    "Person responsible for sharing content / updates identified",
                ),
                (
                    "approver",
                    "Person responsible for approving posts and creatives identified",
                ),
                (
                    "approval_method",
                    "Approval method and expected response time agreed",
                ),
                ("restrictions", "Content restrictions / topics to avoid communicated"),
                (
                    "offer_validity",
                    "Offer validity dates and conditions confirmed before promotion",
                ),
                (
                    "media_permission",
                    "Permission to use client-provided photos / videos confirmed",
                ),
                (
                    "testimonials",
                    "Customer testimonials / reviews available and approved for use (if any)",
                ),
            ),
            table(
                "approval_contacts",
                (
                    ("role", "Approval contact"),
                    ("name", "Name / designation"),
                    ("contact", "Phone / email"),
                ),
                rows=("Content provider", "Final approver"),
                ticks=False,
            ),
            fields(
                ("approval_instructions", "Content and approval instructions"),
                multiline=True,
            ),
        ],
    },
    {
        "id": "ads",
        "title": "Advertising & campaign requirements",
        "parts": [
            checks(
                ("paid_ads", "Paid advertising required? (Yes / No / To be discussed)"),
                ("ad_account_access", "Meta ad account ownership and access confirmed"),
                (
                    "ad_history",
                    "Existing ad campaigns / history to be reviewed (if available)",
                ),
                ("campaign_objective", "Campaign objective identified"),
                ("ad_audience", "Target locations and audience discussed"),
                ("ad_budget", "Approximate advertising budget discussed"),
                ("ad_billing", "Payment method / billing responsibility clarified"),
                (
                    "ad_approval",
                    "Client approval required before launching ads confirmed",
                ),
            ),
            fields(
                ("ad_platforms", "Advertising platforms"),
                ("ad_objective", "Campaign objective"),
                ("ad_targeting", "Target locations / audience"),
                ("monthly_budget", "Proposed monthly ad budget"),
                ("ad_payer", "Who will pay the ad platform?"),
                ("campaign_dates", "Campaign start / end dates (if known)"),
            ),
            fields(
                ("ad_notes", "Advertising notes / pending approvals"), multiline=True
            ),
        ],
    },
    {
        "id": "access",
        "title": "Access, security & ownership confirmation",
        "notice": "Don't write passwords, OTPs, recovery codes or payment card details in this "
        "checklist. Use the company's approved password manager or secure credential-sharing "
        "process, and prefer role-based access and partner invitations to sharing personal "
        "account passwords.",
        "parts": [
            checks(
                (
                    "ownership",
                    "Client confirmed ownership of all existing business accounts",
                ),
                (
                    "team_invited",
                    "Digital Marketing Team access invited using official team email(s)",
                ),
                ("permissions", "Required admin / partner permissions granted"),
                ("two_factor", "Two-factor authentication / recovery method discussed"),
                (
                    "recovery",
                    "Account recovery email and phone details verified with client",
                ),
                (
                    "site_access",
                    "Access to website / domain / analytics provided if included in scope",
                ),
                ("access_tested", "Access tested by the responsible team member"),
            )
        ],
    },
    {
        "id": "handover",
        "title": "Final handover to the Digital Marketing Team",
        "parts": [
            fields(
                ("handover_onboarding", "Client onboarding information completed"),
                (
                    "handover_accounts",
                    "Existing account links and access status recorded",
                ),
                ("handover_new_accounts", "New accounts to be created"),
                ("handover_assets", "Brand assets received / pending"),
                ("handover_offers", "Services, products and offers received"),
                ("handover_locations", "Locations and target areas confirmed"),
                ("handover_gbp", "Google Business Profile details received"),
                ("handover_goals", "Marketing goals and target audience confirmed"),
                ("handover_ads", "Advertising requirements / budget clarified"),
                ("handover_pending", "Pending information from client"),
                ("handover_instructions", "Special instructions / important notes"),
            )
        ],
    },
    {
        "id": "actions",
        "title": "Pending items & action tracker",
        "parts": [
            table(
                "action_tracker",
                (
                    ("action", "Pending item / action"),
                    ("responsible", "Responsible person"),
                    ("due", "Due date"),
                    ("status", "Status / notes"),
                ),
                blank_rows=5,
            )
        ],
    },
    {
        "id": "confirmation",
        "title": "Client confirmation",
        "intro": "The information and materials above have been provided or marked as pending "
        "to the best of the client's knowledge. Account access will be granted through the "
        "agreed secure method.",
        "parts": [
            table(
                "client_confirmation",
                (
                    ("name", "Client representative name"),
                    ("confirmation", "Signature / confirmation"),
                    ("date", "Date"),
                ),
                blank_rows=1,
                ticks=False,
            ),
            table(
                "team_confirmation",
                (
                    ("collected_by", "Collected by (Sales / Account Manager)"),
                    ("received_by", "Received by (Digital Marketing Team)"),
                    ("date", "Date"),
                ),
                blank_rows=1,
                ticks=False,
            ),
        ],
    },
]

CHECKLISTS = {
    ERPNEXT: {
        "title": "ERPNext – client requirement checklist",
        "purpose": "Collect company information, understand business processes, identify ERP "
        "requirements and record follow-up points. Tick each item that applies and write the "
        "client's answer in its notes.",
        "reminder": "Record the client's answers accurately. Don't confirm customizations, "
        "integrations, pricing or implementation timelines before the ERP / implementation "
        "team has validated them.",
        "sections": ERPNEXT_SECTIONS,
    },
    DIGITAL: {
        "title": "Digital marketing – client requirement checklist",
        "purpose": "Collect accurate business information, existing digital account details, "
        "brand assets, marketing requirements and access arrangements before the Digital "
        "Marketing Team starts. Tick each item once the information or asset has been received "
        "and verified, and record the details in its notes. Never write passwords here.",
        "reminder": "Internal use: the Digital Marketing Team verifies received assets and "
        "access before starting work, and confirms scope, responsibilities and campaign "
        "approvals before publishing content or launching ads.",
        "sections": DIGITAL_SECTIONS,
    },
}


def checklists_for(lead_type: str | None) -> tuple:
    """The checklists for a lead of `lead_type`: every one for a lead with no type."""
    return FOR_LEAD_TYPE.get(lead_type or "", tuple(CHECKLISTS))


def parts_of(checklist: str):
    """Every part of the checklist, in order."""
    for section in CHECKLISTS[checklist]["sections"]:
        yield from section["parts"]


def translated(checklist: str) -> dict:
    """The checklist as the dialog and the PDF show it, in the person's language."""
    spec = CHECKLISTS[checklist]
    return {
        "name": checklist,
        "title": _(spec["title"]),
        "purpose": _(spec["purpose"]) if spec["purpose"] else "",
        "reminder": _(spec["reminder"]) if spec["reminder"] else "",
        "ready": bool(spec["sections"]),
        "sections": [
            {
                "id": section["id"],
                "title": _(section["title"]),
                "intro": _(section["intro"]) if section.get("intro") else "",
                "notice": _(section["notice"]) if section.get("notice") else "",
                "parts": [translated_part(part) for part in section["parts"]],
            }
            for section in spec["sections"]
        ],
    }


def translated_part(part: dict) -> dict:
    if part["kind"] == "table":
        return {
            **part,
            "columns": [{**c, "label": _(c["label"])} for c in part["columns"]],
            "rows": [_(row) for row in part["rows"]],
        }
    return {
        **part,
        "items": [{**item, "label": _(item["label"])} for item in part["items"]],
    }
