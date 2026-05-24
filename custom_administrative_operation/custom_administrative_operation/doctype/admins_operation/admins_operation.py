import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint
from frappe.utils import get_url_to_form
from frappe.utils import now_datetime


PENDING = "Pending"


class AdminsOperation(Document):
    def validate(self):
        self._ensure_status_default()
        self._ensure_current_approval_order_default()

    def on_submit(self):
        approvers = self._get_ordered_approvers_from_type()
        if not approvers:
            frappe.throw(_("The selected Operation Type has no approvers."))

        self.current_approval_order = 1
        self.status = PENDING
        self._notify_operation_submitted(approvers)

    def _ensure_status_default(self):
        if not self.status:
            self.status = PENDING

    def _ensure_current_approval_order_default(self):
        if cint(self.current_approval_order) < 1:
            self.current_approval_order = 1

    def _get_ordered_approvers_from_type(self):
        if not self.type:
            frappe.throw(_("Please select Operation Type first."))

        operation_type = frappe.get_doc("Operation Type", self.type)
        approvers = sorted(
            operation_type.approvers or [],
            key=lambda row: (row.user_order or row.idx or 0, row.idx or 0),
        )

        seen_users = set()
        for row in approvers:
            if row.user in seen_users:
                frappe.throw(_("Approver {0} is duplicated in Operation Type.").format(frappe.bold(row.user)))
            seen_users.add(row.user)

        return approvers

    def _notify_operation_submitted(self, approvers):
        recipients = [row.user for row in approvers]
        operation_link = get_url_to_form("Admins Operation", self.name)
        subject = f"Approval Required: Admins Operation {self.name}"
        message = (
            f"An Admins Operation has been submitted and is awaiting approvals.<br><br>"
            f"<b>Operation:</b> {self.name}<br>"
            f"<b>Title:</b> {self.title or '-'}<br>"
            f"<b>Type:</b> {self.type}<br>"
            f"<b>Status:</b> {self.status}<br><br>"
            f"Open it here: <a href='{operation_link}'>{operation_link}</a>"
        )
        _notify_users(recipients, subject, message, self)


@frappe.whitelist()
def take_approval_action(docname, action):
    action = (action or "").strip().lower()
    if action not in ("accept", "reject"):
        frappe.throw(_("Action must be either accept or reject."))

    doc = frappe.get_doc("Admins Operation", docname)
    doc.check_permission("read")

    if doc.docstatus != 1:
        frappe.throw(_("Action is only allowed on submitted operations."))

    if doc.status in ("Accepted", "Rejected") or doc.docstatus == 2:
        frappe.throw(_("This operation has already been finalized."))

    approvers = doc._get_ordered_approvers_from_type()
    total_approvers = len(approvers)
    if total_approvers == 0:
        frappe.throw(_("The selected Operation Type has no approvers."))

    current_order = max(cint(doc.current_approval_order), 1)
    if current_order > total_approvers:
        frappe.throw(_("This operation has already been finalized."))

    current_approver = approvers[current_order - 1]
    current_user = frappe.session.user
    if current_approver.user != current_user:
        frappe.throw(
            _("You cannot take action now. Current approver is {0}.").format(
                frappe.bold(current_approver.user_full_name or current_approver.user)
            )
        )

    if action == "accept":
        if current_order >= total_approvers:
            doc.status = "Accepted"
            doc.current_approval_order = total_approvers + 1
        else:
            doc.status = f"Accepted by {current_approver.user_full_name or current_approver.user}"
            doc.current_approval_order = current_order + 1
        doc.save(ignore_permissions=True)

        remaining_users = [row.user for row in approvers[current_order:]]
        operation_link = get_url_to_form("Admins Operation", doc.name)
        subject = f"Approval Update: Admins Operation {doc.name}"
        message = (
            f"Approval progress update for Admins Operation {doc.name}.<br><br>"
            f"{frappe.bold(current_approver.user_full_name or current_approver.user)} has approved this operation.<br>"
            f"<b>Current Status:</b> {doc.status}<br><br>"
            f"Open it here: <a href='{operation_link}'>{operation_link}</a>"
        )
        _notify_users(remaining_users, subject, message, doc)
    else:
        rejector_name = current_approver.user_full_name or current_approver.user
        doc.status = f"Rejected by {rejector_name}"
        doc.current_approval_order = current_order
        doc.save(ignore_permissions=True)
        doc.flags.ignore_permissions = True
        doc.cancel()
        doc.db_set("status", "Rejected", update_modified=True)

        all_users = [row.user for row in approvers]
        operation_link = get_url_to_form("Admins Operation", doc.name)
        subject = f"Operation Rejected and Cancelled: {doc.name}"
        message = (
            f"Admins Operation {doc.name} has been rejected by {frappe.bold(rejector_name)} and cancelled.<br><br>"
            f"<b>Current Status:</b> Rejected<br><br>"
            f"Open it here: <a href='{operation_link}'>{operation_link}</a>"
        )
        _notify_users(all_users, subject, message, doc)

    frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Comment",
            "reference_doctype": "Admins Operation",
            "reference_name": doc.name,
            "content": f"{action.title()} by {current_approver.user_full_name or current_approver.user} at {now_datetime()}",
        }
    ).insert(ignore_permissions=True)

    doc.reload()

    return {
        "name": doc.name,
        "status": doc.status,
        "docstatus": doc.docstatus,
    }


@frappe.whitelist()
def get_approval_context(docname):
    doc = frappe.get_doc("Admins Operation", docname)
    doc.check_permission("read")

    if doc.docstatus != 1 or doc.status in ("Accepted", "Rejected"):
        return {"can_act": False}

    approvers = doc._get_ordered_approvers_from_type()
    total_approvers = len(approvers)
    if total_approvers == 0:
        return {"can_act": False}

    current_order = max(cint(doc.current_approval_order), 1)
    if current_order > total_approvers:
        return {"can_act": False}

    current_approver = approvers[current_order - 1]
    current_user = frappe.session.user

    return {
        "can_act": current_user == current_approver.user,
        "current_order": current_order,
        "total_approvers": total_approvers,
        "current_approver": current_approver.user,
        "current_approver_full_name": current_approver.user_full_name,
    }


def _notify_users(users, subject, message, doc):
    unique_users = [user for user in dict.fromkeys(users or []) if user and user != "Guest"]
    if not unique_users:
        return

    _create_internal_notifications(unique_users, subject, message, doc)
    _send_email_notifications(unique_users, subject, message)


def _create_internal_notifications(users, subject, message, doc):
    for user in users:
        try:
            frappe.get_doc(
                {
                    "doctype": "Notification Log",
                    "for_user": user,
                    "subject": subject,
                    "type": "Alert",
                    "from_user": frappe.session.user or "Administrator",
                    "email_content": message,
                    "document_type": "Admins Operation",
                    "document_name": doc.name,
                }
            ).insert(ignore_permissions=True)
        except Exception:
            frappe.log_error(
                frappe.get_traceback(),
                f"Admins Operation notification insert failed for {doc.name} -> {user}",
            )


def _send_email_notifications(users, subject, message):
    if not users:
        return

    user_rows = frappe.get_all("User", filters={"name": ["in", users]}, fields=["name", "email", "enabled"])
    email_by_user = {row.name: row.email for row in user_rows if row.enabled and row.email}

    recipients = []
    for user in users:
        email = email_by_user.get(user)
        if email:
            recipients.append(email)
        elif "@" in user:
            recipients.append(user)

    recipients = list(dict.fromkeys(recipients))
    if not recipients:
        return

    try:
        frappe.sendmail(
            recipients=recipients,
            subject=subject,
            message=message,
            delayed=False,
        )
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Admins Operation email notification failed")
