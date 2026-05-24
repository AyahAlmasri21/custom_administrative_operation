frappe.ui.form.on("Admins Operation", {
	async refresh(frm) {
		await add_approval_buttons(frm);
	},
});

async function add_approval_buttons(frm) {
	if (frm.doc.docstatus !== 1) {
		return;
	}

	if (["Accepted", "Rejected"].includes(frm.doc.status)) {
		return;
	}

	const response = await frappe.call({
		method:
			"custom_administrative_operation.custom_administrative_operation.doctype.admins_operation.admins_operation.get_approval_context",
		args: {
			docname: frm.doc.name,
		},
	});

	const context = response.message || {};
	if (!context.can_act) {
		return;
	}

	frm.add_custom_button(__("Accept"), async () => {
		await takeApprovalAction(frm, "accept");
	}, __("Actions"));

	frm.add_custom_button(__("Reject"), async () => {
		const confirmed = await confirmDialog(__("Are you sure you want to reject this operation?"));
		if (!confirmed) {
			return;
		}
		await takeApprovalAction(frm, "reject");
	}, __("Actions"));
}

async function takeApprovalAction(frm, action) {
	await frappe.call({
		method:
			"custom_administrative_operation.custom_administrative_operation.doctype.admins_operation.admins_operation.take_approval_action",
		args: {
			docname: frm.doc.name,
			action,
		},
		freeze: true,
		freeze_message: __("Processing approval action..."),
	});

	await frm.reload_doc();
}

function confirmDialog(message) {
	return new Promise((resolve) => {
		frappe.confirm(
			message,
			() => resolve(true),
			() => resolve(false)
		);
	});
}
