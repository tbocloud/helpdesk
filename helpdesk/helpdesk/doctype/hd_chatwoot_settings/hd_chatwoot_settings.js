// Copyright (c) 2026, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.ui.form.on("HD Chatwoot Settings", {
  refresh(frm) {
    // Channels: the account's inboxes from TBO Chat; ticks already set are kept (docs/messages.md)
    frm.add_custom_button(__("Load inboxes"), () => {
      if (frm.is_dirty()) {
        frappe.msgprint(__("Save the settings first."));
        return;
      }
      frappe.call({
        method: "helpdesk.api.messages.load_inboxes",
        freeze: true,
        freeze_message: __("Reading the inboxes from TBO Chat…"),
        callback: (r) => {
          frappe.show_alert({
            message: r.message?.message || __("Inboxes loaded"),
            indicator: "green",
          });
          frm.reload_doc();
        },
      });
    });
  },
});
