"""What changes between Odoo 17.0, 18.0 and 19.0, so the Python code is the same in every branch."""

from odoo.release import version_info

ODOO = version_info[0]

# Odoo 17 calls list views "tree".
LIST_VIEW = "list" if ODOO >= 18 else "tree"

# Since 18.0 a posted payment is "in_process" until reconciled, then "paid"; before, it is "posted".
OPEN_PAYMENT_STATES = ("in_process", "paid") if ODOO >= 18 else ("posted",)
