// Copyright (c) 2026, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.ui.form.on("Business Health Check", {
  refresh(frm) {
    // one button per report the client has (Stage 1, Stage 2, the ERP check)
    for (const [field, label] of [
      ["report_link", __("Open Report")],
      ["stage2_report_link", __("Open Stage 2 Report")],
      ["erp_report_link", __("Open ERP Check Report")],
    ]) {
      if (!isHealthCheckWebLink(frm.doc[field])) {
        continue;
      }
      frm.add_custom_button(label, () => {
        // read the link when clicked, so an edited (unsaved) link is the one opened
        const link = frm.doc[field];
        if (isHealthCheckWebLink(link)) {
          window.open(link, "_blank", "noopener");
        }
      });
    }
    if (frm.is_new()) {
      return;
    }
    if (frm.doc.lead && !frm.is_dirty()) {
      frm.add_custom_button(__("Open Lead"), () => {
        const lead = encodeURIComponent(frm.doc.lead);
        window.open(`/helpdesk/leads/${lead}`, "_blank", "noopener");
      });
    } else if (!frm.doc.lead) {
      frm.add_custom_button(__("Create Lead"), () => openNewLeadForm(frm));
    }
  },

  lead(frm) {
    // a lead ID typed by hand: its name is read from the ERP site when the record is saved
    frm.set_value("lead_name", "");
  },
});

// only real web links (the website always sends https://…/results/#id=…&k=…)
function isHealthCheckWebLink(link) {
  return /^https?:\/\//i.test(link || "");
}

// the New Lead form, filled in from the saved record; Create Lead makes the lead on the
// ERP site (Leads), as the signed-in person, and fills Lead ID and Lead Name here
function openNewLeadForm(frm) {
  if (frm.is_dirty()) {
    frappe.msgprint(__("Save the record first, then create the lead."));
    return;
  }
  frm
    .call({
      doc: frm.doc,
      method: "get_lead_form",
      freeze: true,
      freeze_message: __("Opening the lead form…"),
    })
    .then((r) => {
      const { values = {}, options, options_error } = r.message || {};
      const dialog = new frappe.ui.Dialog({
        title: __("New Lead"),
        size: "large",
        fields: newLeadFields(values, options || {}, options_error),
        primary_action_label: __("Create Lead"),
        primary_action(data) {
          createHealthCheckLead(frm, dialog, data);
        },
      });
      dialog.show();
    });
}

// the Leads page's New lead fields, with this record's details already in them
function newLeadFields(values, options, optionsError) {
  const departments = pickList(options.departments);
  return [
    ...(optionsError
      ? [
          {
            fieldtype: "HTML",
            fieldname: "options_note",
            options: `<p class="text-muted small">${frappe.utils.escape_html(
              __(
                "Source, segment and the other lists couldn't be loaded: {0}",
                [optionsError]
              )
            )}</p>`,
          },
        ]
      : []),
    {
      fieldtype: "Data",
      fieldname: "lead_name",
      label: __("Contact name"),
      reqd: 1,
      default: values.lead_name,
    },
    {
      fieldtype: "Data",
      fieldname: "company_name",
      label: __("Company"),
      default: values.company_name,
    },
    { fieldtype: "Column Break" },
    {
      fieldtype: "Data",
      fieldname: "email_id",
      options: "Email",
      label: __("Email"),
      default: values.email_id,
    },
    {
      fieldtype: "Data",
      fieldname: "mobile_no",
      label: __("Mobile"),
      default: values.mobile_no,
    },
    { fieldtype: "Section Break" },
    selectField("source", __("Source"), options.sources),
    selectField("segment", __("Segment"), options.segments),
    selectField("territory", __("Territory"), options.territories),
    { fieldtype: "Column Break" },
    selectField("industry", __("Industry"), options.industries),
    ...(departments.length
      ? [selectField("tbo_department", __("Department"), options.departments)]
      : []),
    {
      fieldtype: "Select",
      fieldname: "lead_owner",
      label: __("Owner"),
      // the ERP site's sales users; empty is "you" (or the department's turn, below)
      options: [
        { label: "", value: "" },
        ...(options.owners || [])
          .filter((owner) => owner?.email)
          .map((owner) => ({
            label: owner.full_name
              ? `${owner.full_name} (${owner.email})`
              : owner.email,
            value: owner.email,
          })),
      ],
      read_only: !(options.owners || []).length,
      description: __(
        "Leave empty and the lead is yours; in a round-robin department, its next member gets it. Only managers can give a lead to someone else."
      ),
    },
    {
      fieldtype: "Date",
      fieldname: "next_follow_up",
      label: __("Next follow-up"),
    },
    { fieldtype: "Section Break" },
    {
      fieldtype: "Small Text",
      fieldname: "remarks",
      label: __("Remarks"),
      description: __("Added to the lead as its first note."),
      default: values.remarks,
    },
  ];
}

function selectField(fieldname, label, list) {
  return {
    fieldtype: "Select",
    fieldname,
    label,
    options: ["", ...pickList(list)],
    read_only: !pickList(list).length,
  };
}

// the ERP site's pick lists are names, or rows with a name
function pickList(list) {
  return (list || [])
    .map((item) =>
      typeof item === "string" ? item : item?.name || item?.value
    )
    .filter(Boolean);
}

function createHealthCheckLead(frm, dialog, data, allowDuplicate = 0) {
  frm
    .call({
      doc: frm.doc,
      method: "create_lead",
      args: { data, allow_duplicate: allowDuplicate },
      freeze: true,
      freeze_message: __("Creating the lead…"),
    })
    .then((r) => {
      const result = r.message || {};
      if (result.duplicate) {
        // another lead has this email or phone: make one only when the person says so
        frappe.confirm(
          `${frappe.utils.escape_html(result.duplicate)}<br><br>${__(
            "Create a new lead anyway? Or close this form and type the existing lead's ID in Lead ID."
          )}`,
          () => createHealthCheckLead(frm, dialog, data, 1)
        );
        return;
      }
      dialog.hide();
      frm.reload_doc();
      if (result.noted) {
        frappe.show_alert({
          message: __("Lead {0} created", [result.lead]),
          indicator: "green",
        });
      } else {
        frappe.msgprint(
          __(
            "Lead {0} was created, but the remarks couldn't be added to it. Add them as a note on the lead.",
            [result.lead]
          )
        );
      }
    });
}
