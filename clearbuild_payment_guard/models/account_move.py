from odoo import api, fields, models

from .compat import LIST_VIEW


class AccountMove(models.Model):
    _inherit = "account.move"

    cb_check_ids = fields.One2many("clearbuild.payment.check", "move_id", string="Payment checks")
    cb_open_check_count = fields.Integer("Open payment checks", compute="_compute_cb_checks")
    cb_check_summary = fields.Text("Payment check reasons", compute="_compute_cb_checks")

    @api.depends("cb_check_ids.state", "cb_check_ids.facts")
    @api.depends_context("lang")
    def _compute_cb_checks(self):
        for move in self:
            open_checks = move.cb_check_ids.filtered(lambda c: c.state == "open")
            move.cb_open_check_count = len(open_checks)
            move.cb_check_summary = "\n".join(open_checks.mapped("reason")) or False

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        bills = posted.filtered(lambda m: m.move_type == "in_invoice")
        self.env["clearbuild.payment.check"]._run_safely(self.env["clearbuild.payment.check"]._check_bills, bills)
        return posted

    def button_cancel(self):
        result = super().button_cancel()
        self.env["clearbuild.payment.check"].sudo().search(
            [("move_id", "in", self.ids), ("state", "=", "open")]
        ).unlink()
        return result

    def action_cb_open_checks(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Payment checks",
            "res_model": "clearbuild.payment.check",
            "view_mode": f"{LIST_VIEW},form",
            "domain": [("move_id", "=", self.id)],
            "context": {"create": False},
        }
