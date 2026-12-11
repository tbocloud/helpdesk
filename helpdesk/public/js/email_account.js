// Connect with Microsoft 365 (phase 44): the mailbox signed in as TBO Chat's email inbox was
// (helpdesk/channels/mail_signin.py), e.g. support@, whose mail stays in Tickets. Microsoft's
// sign-in comes back to this form.
frappe.ui.form.on("Email Account", {
  refresh(frm) {
    if (frm.is_new() || !frm.has_perm("write")) return;
    frm.add_custom_button(__("Connect with Microsoft 365"), async () => {
      if (frm.is_dirty()) {
        await frm.save();
      }
      const url = await frappe.xcall(
        "helpdesk.channels.mail_signin.connect_email_account",
        { email_account: frm.doc.name },
        "POST"
      );
      if (url) {
        window.location.href = url;
      }
    });
  },
});
