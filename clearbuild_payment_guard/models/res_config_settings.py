from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    cb_duplicate_days = fields.Integer(related="company_id.cb_duplicate_days", readonly=False)
    cb_unusual_ratio = fields.Float(related="company_id.cb_unusual_ratio", readonly=False)
    cb_unusual_min_history = fields.Integer(related="company_id.cb_unusual_min_history", readonly=False)
    cb_bank_change_days = fields.Integer(related="company_id.cb_bank_change_days", readonly=False)
    cb_new_vendor_days = fields.Integer(related="company_id.cb_new_vendor_days", readonly=False)
