# ruff: noqa: B018 (an Odoo manifest is a bare dict)
{
    "name": "Payment Guard: Duplicate Invoice and Supplier Bank Account Change Checks",
    "summary": "Payment checks before you pay: duplicate vendor bills, supplier bank account changes shortly "
    "before a payment, payments on weekends or holidays and unusual bill amounts. Warns only, no AI, "
    "nothing leaves Odoo.",
    "description": """
Payment Guard checks vendor bills and outgoing payments and shows a warning, with its reason, on the bill or
payment and in a "Payment checks" list:

* Duplicate invoice: same vendor and same reference (ignoring spaces, punctuation, case and leading zeros),
  or same total with a bill date a few days apart.
* Supplier bank account change: a payment to an account added or changed shortly before the payment.
* Payment on a weekend or on a public holiday of the company calendar.
* Unusual amount: a bill well above the median of the vendor's previous bills.

It never blocks a bill or a payment, calls no external service and needs no key.
""",
    "version": "19.0.1.0.1",
    "category": "Accounting",
    "author": "Clearbuild Labs",
    "maintainer": "Clearbuild Labs",
    "website": "https://clearbuildlabs.com",
    "support": "federico@clearbuildlabs.com",
    "license": "LGPL-3",
    "price": 0.0,
    "currency": "EUR",
    "depends": ["account", "resource"],
    "data": [
        "security/ir.model.access.csv",
        "security/payment_guard_security.xml",
        "views/payment_check_views.xml",
        "views/account_move_views.xml",
        "views/account_payment_views.xml",
        "views/res_config_settings_views.xml",
        "data/ir_cron.xml",
    ],
    "images": ["static/description/banner.png"],
    "installable": True,
    "application": False,
}
