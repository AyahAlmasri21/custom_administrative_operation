import frappe
from frappe import _
from frappe.model.document import Document


class OperationType(Document):
    def validate(self):
        self._validate_and_prepare_approvers()

    def _validate_and_prepare_approvers(self):
        if not self.approvers:
            frappe.throw(_("Please add at least one approver."))

        seen_users = set()
        for idx, row in enumerate(self.approvers, start=1):
            if row.user in seen_users:
                frappe.throw(_("Approver {0} is duplicated.").format(frappe.bold(row.user)))

            seen_users.add(row.user)
            row.user_order = idx
            row.user_approval_status = "Pending"
            row.user_approval_date = None
