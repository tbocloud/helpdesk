// Copyright (c) 2026, Frappe Technologies and contributors
// For license information, please see license.txt

frappe.ui.form.on("HD Meeting Settings", {
  refresh(frm) {
    frm.add_custom_button(__("Test connection"), () => {
      frappe.call({
        method: "helpdesk.api.meetings.test_connection",
        freeze: true,
        callback(r) {
          if (!r.message) return;
          const missing = r.message.missing_ai_permissions || [];
          let text = __("Connected. Teams meetings will be created in {0}.", [
            r.message.mailbox,
          ]);
          // recording and the AI MOM need more (docs/meeting-ai-minutes.md)
          if (missing.length)
            text +=
              "<br><br>" +
              __(
                "Recording and the AI MOM won't work yet: the Microsoft app still needs {0} (application permissions, with admin consent).",
                [missing.join(", ")]
              );
          else if (r.message.missing_ai_permissions)
            text +=
              "<br><br>" +
              __(
                "The app has the permissions for recording and the AI MOM. The Teams application access policy can only be proved by scheduling a Teams meeting."
              );
          frappe.msgprint(text);
        },
      });
    });
  },
});
