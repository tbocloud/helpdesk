# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

SETTINGS = "HD HR Letter Settings"
IMAGES = ("signature", "seal")


class HDHRLetterSettings(Document):
    pass


def sign_images() -> dict:
    """{signature, seal}: each a data URI, or empty while none is set."""
    doc = frappe.get_cached_doc(SETTINGS)
    return {image: doc.get(image) or "" for image in IMAGES}
