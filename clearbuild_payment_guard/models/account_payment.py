from odoo import api, fields, models

from .compat import LIST_VIEW


class AccountPayment(models.Model):
    _inherit = "account.payment"

    cb_check_ids = fields.One2many("clearbuild.payment.check", "payment_id", string="Payment checks")
    cb_open_check_count = fields.Integer("Open payment checks", compute="_compute_cb_checks")
    cb_check_summary = fields.Text("Payment check reasons", compute="_compute_cb_checks")

    @api.depends("cb_check_ids.state", "cb_check_ids.facts")
    @api.depends_context("lang")
    def _compute_cb_checks(self):
        for payment in self:
            open_checks = payment.cb_check_ids.filtered(lambda c: c.state == "open")
            payment.cb_open_check_count = len(open_checks)
            payment.cb_check_summary = "\n".join(open_checks.mapped("reason")) or False

    def action_post(self):
        result = super().action_post()
        checks = self.env["clearbuild.payment.check"]
        checks._run_safely(checks._check_payments, self)
        return result

    def action_cancel(self):
        result = super().action_cancel()
        self.env["clearbuild.payment.check"].sudo().search(
            [("payment_id", "in", self.ids), ("state", "=", "open")]
        ).unlink()
        return result

    def action_cb_open_checks(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Payment checks",
            "res_model": "clearbuild.payment.check",
            "view_mode": f"{LIST_VIEW},form",
            "domain": [("payment_id", "=", self.id)],
            "context": {"create": False},
        }
