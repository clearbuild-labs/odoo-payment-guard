from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    cb_duplicate_days = fields.Integer(
        "Duplicate bills: days apart",
        default=10,
        help="Two bills of the same vendor with the same total and bill dates up to this many days apart are "
        "shown as a possible duplicate.",
    )
    cb_unusual_ratio = fields.Float(
        "Unusual amount: times the usual",
        default=2.5,
        help="A bill above this many times the median of the vendor's previous bills is shown as unusual.",
    )
    cb_unusual_min_history = fields.Integer(
        "Unusual amount: previous bills needed",
        default=4,
        help="The unusual amount check needs at least this many previous bills of the vendor.",
    )
    cb_bank_change_days = fields.Integer(
        "Bank account change: days before the payment",
        default=30,
        help="A payment to a vendor bank account added or changed up to this many days before is shown.",
    )
    cb_new_vendor_days = fields.Integer(
        "New vendor: days since creation",
        default=60,
        help="The reason of a bank account change also says the vendor is new when it was created this many "
        "days before the change or less.",
    )
