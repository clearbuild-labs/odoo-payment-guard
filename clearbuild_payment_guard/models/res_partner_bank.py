from odoo import fields, models


class ResPartnerBank(models.Model):
    _inherit = "res.partner.bank"

    def write(self, vals):
        """Keep the day an account number changes: a payment soon after it is worth a second look."""
        if "acc_number" not in vals:
            return super().write(vals)
        before = {bank.id: bank.acc_number or "" for bank in self}
        result = super().write(vals)
        changes = [
            {
                "bank_id": bank.id,
                "partner_id": bank.partner_id.id,
                "date": fields.Date.context_today(self),
                "old_number": before.get(bank.id, ""),
                "new_number": bank.acc_number or "",
                "user_id": self.env.uid,
            }
            for bank in self
            if (bank.sanitized_acc_number or "") != _sanitize(before.get(bank.id, ""))
        ]
        if changes:
            self.env["clearbuild.bank.account.change"].sudo().create(changes)
        return result


def _sanitize(number):
    return "".join(ch for ch in (number or "") if ch.isalnum()).upper()
