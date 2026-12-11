// Copyright (c) 2026, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.ui.form.on("HD Messaging Account", {
  // Connect Mailbox (phase 44): Microsoft's sign-in for the mailbox, which comes back to this form
  async connect_mailbox(frm) {
    if (frm.is_dirty()) {
      await frm.save();
    }
    const url = await frappe.xcall(
      "helpdesk.channels.mail_signin.connect",
      { account: frm.doc.name },
      "POST"
    );
    if (url) {
      window.location.href = url;
    }
  },
});
