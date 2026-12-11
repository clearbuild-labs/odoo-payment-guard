import logging
from datetime import timedelta

from odoo import api, fields, models

from .. import rules
from .compat import ODOO, OPEN_PAYMENT_STATES

_logger = logging.getLogger(__name__)

RULE_SELECTION = [
    ("duplicate_bill", "Duplicate bill"),
    ("unusual_amount", "Unusual amount"),
    ("bank_change", "Bank account change"),
    ("non_working_day", "Weekend or holiday"),
]
# Highest first, for the order of the list.
SEVERITY = {"bank_change": 0, "duplicate_bill": 1, "unusual_amount": 2, "non_working_day": 3}


class PaymentCheck(models.Model):
    _name = "clearbuild.payment.check"
    _description = "Payment check"
    _order = "state, severity, date desc, id desc"
    _rec_name = "name"

    name = fields.Char(compute="_compute_name")
    key = fields.Char(required=True, index=True, readonly=True)
    rule = fields.Selection(RULE_SELECTION, required=True, readonly=True)
    severity = fields.Integer(readonly=True)
    state = fields.Selection(
        [("open", "To review"), ("reviewed", "Reviewed")], default="open", required=True, readonly=True
    )
    company_id = fields.Many2one("res.company", required=True, readonly=True, index=True)
    partner_id = fields.Many2one("res.partner", string="Vendor", readonly=True, index=True)
    move_id = fields.Many2one("account.move", string="Bill", readonly=True, index=True, ondelete="cascade")
    payment_id = fields.Many2one("account.payment", string="Payment", readonly=True, index=True, ondelete="cascade")
    related_move_ids = fields.Many2many("account.move", string="Related bills", readonly=True)
    date = fields.Date(readonly=True)
    amount = fields.Monetary(string="At stake", readonly=True, currency_field="currency_id")
    currency_id = fields.Many2one("res.currency", related="company_id.currency_id")
    facts = fields.Json(readonly=True)
    reason = fields.Text(compute="_compute_reason")
    reviewed_by_id = fields.Many2one("res.users", string="Reviewed by", readonly=True)
    reviewed_on = fields.Datetime(readonly=True)
    note = fields.Text(help="What the person who reviewed it found.")

    if ODOO >= 19:
        _key_company_unique = models.Constraint("unique(key, company_id)", "This check already exists.")
    else:
        _sql_constraints = [
            ("key_company_unique", "unique(key, company_id)", "This check already exists."),
        ]

    @api.depends("rule", "move_id", "payment_id")
    def _compute_name(self):
        labels = dict(self._fields["rule"]._description_selection(self.env))
        for check in self:
            record = check.move_id or check.payment_id
            check.name = f"{labels.get(check.rule, check.rule)}: {record.display_name}" if record else check.rule

    @api.depends("rule", "facts", "partner_id")
    @api.depends_context("lang")
    def _compute_reason(self):
        lang = self.env.context.get("lang") or self.env.user.lang or "en_US"
        for check in self:
            if not check.facts:
                check.reason = False
                continue
            check.reason = rules.reason(
                check.rule,
                check.facts,
                lang,
                check.currency_id.name or "EUR",
                check.partner_id.display_name or "",
            )

    # Actions ----------------------------------------------------------------------------------------------------

    def action_mark_reviewed(self):
        self.write({"state": "reviewed", "reviewed_by_id": self.env.uid, "reviewed_on": fields.Datetime.now()})

    def action_reopen(self):
        self.write({"state": "open", "reviewed_by_id": False, "reviewed_on": False})

    def action_open_record(self):
        self.ensure_one()
        record = self.move_id or self.payment_id
        return {
            "type": "ir.actions.act_window",
            "res_model": record._name,
            "res_id": record.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_run_recent(self):
        """List button: check the bills and payments of the last 90 days again."""
        self.env["clearbuild.payment.check"]._run_recent(days=90)
        return {"type": "ir.actions.client", "tag": "soft_reload"}

    # Engine -----------------------------------------------------------------------------------------------------

    @api.model
    def _settings(self, company):
        return {
            "duplicate_days": company.cb_duplicate_days,
            "unusual_ratio": company.cb_unusual_ratio,
            "unusual_min_history": company.cb_unusual_min_history,
            "bank_change_days": company.cb_bank_change_days,
            "new_vendor_days": company.cb_new_vendor_days,
        }

    @api.model
    def _as_bill(self, move):
        return rules.Bill(
            id=move.id,
            vendor=move.commercial_partner_id.id,
            ref=move.ref or "",
            date=move.invoice_date or move.date,
            amount=abs(move.amount_total_signed),
            state=move.state,
            name=move.name if move.name and move.name != "/" else (move.ref or str(move.id)),
        )

    @api.model
    def _store(self, company, key, finding, values, found_keys):
        """Create or refresh one check; a reviewed check keeps its review."""
        found_keys.add(key)
        vals = {
            "rule": finding.rule,
            "severity": SEVERITY[finding.rule],
            "facts": finding.facts,
            "amount": finding.amount,
            **values,
        }
        existing = self.sudo().search([("key", "=", key), ("company_id", "=", company.id)], limit=1)
        if existing:
            existing.write(vals)
            return existing
        return self.sudo().create({"key": key, "company_id": company.id, **vals})

    @api.model
    def _forget(self, domain, found_keys):
        """Open checks of the records just checked that no longer hold (the duplicate was cancelled, ...)."""
        stale = self.sudo().search(domain + [("state", "=", "open"), ("key", "not in", list(found_keys))])
        stale.unlink()

    @api.model
    def _check_bills(self, moves):
        moves = moves.filtered(lambda m: m.move_type == "in_invoice" and m.state == "posted")
        Move = self.env["account.move"].sudo()
        for move in moves:
            company = move.company_id
            settings = self._settings(company)
            found = set()
            vendor_bills = Move.search(
                [
                    ("company_id", "=", company.id),
                    ("move_type", "=", "in_invoice"),
                    ("commercial_partner_id", "=", move.commercial_partner_id.id),
                    ("state", "!=", "cancel"),
                    ("id", "!=", move.id),
                ]
            )
            bill = self._as_bill(move)
            others = [self._as_bill(m) for m in vendor_bills]
            common = {"partner_id": move.commercial_partner_id.id, "date": bill.date}
            states = {m.id: m.state for m in vendor_bills}
            for finding in rules.duplicate_bills(bill, others, settings["duplicate_days"]):
                other_id = finding.related[0]
                first, second = sorted((move.id, other_id))
                if states.get(other_id) == "posted" and other_id > move.id:
                    # One check per pair, on the later bill: that one carries it.
                    found.add(f"duplicate_bill:{first}:{second}")
                    continue
                self._store(
                    company,
                    f"duplicate_bill:{first}:{second}",
                    finding,
                    {**common, "move_id": move.id, "related_move_ids": [(6, 0, [other_id])]},
                    found,
                )
            finding = rules.unusual_amount(bill, others, settings["unusual_ratio"], settings["unusual_min_history"])
            if finding:
                self._store(
                    company,
                    f"unusual_amount:{move.id}",
                    finding,
                    {**common, "move_id": move.id, "related_move_ids": [(6, 0, list(finding.related))]},
                    found,
                )
            self._forget([("move_id", "=", move.id)], found)

    @api.model
    def _holidays(self, company, start, end):
        calendar = company.resource_calendar_id
        days = {}
        for leave in calendar.global_leave_ids if calendar else []:
            first, last = leave.date_from.date(), leave.date_to.date()
            if last < start or first > end:
                continue
            day = first
            while day <= last:
                days.setdefault(day, leave.name or "")
                day += timedelta(days=1)
        return days

    @api.model
    def _account_history(self, bank):
        """When the account got its current number, whether the vendor had another one before, and which."""
        Change = self.env["clearbuild.bank.account.change"].sudo()
        last_change = Change.search([("bank_id", "=", bank.id)], order="date desc, id desc", limit=1)
        since = last_change.date if last_change else bank.create_date.date()
        previous = (
            self.env["res.partner.bank"]
            .sudo()
            .with_context(active_test=False)
            .search(
                [
                    ("partner_id.commercial_partner_id", "=", bank.partner_id.commercial_partner_id.id),
                    ("id", "<", bank.id),
                ],
                order="id desc",
                limit=1,
            )
        )
        if last_change:
            return since, True, last_change.old_number
        return since, bool(previous), previous.acc_number or ""

    @api.model
    def _check_payments(self, payments):
        payments = payments.filtered(
            lambda p: p.payment_type == "outbound" and p.partner_type == "supplier" and p.state in OPEN_PAYMENT_STATES
        )
        for payment in payments:
            company = payment.company_id
            settings = self._settings(company)
            found = set()
            amount = abs(payment.amount_company_currency_signed) or payment.amount
            vendor = payment.partner_id.commercial_partner_id
            common = {"partner_id": vendor.id, "date": payment.date, "payment_id": payment.id}
            holidays = self._holidays(company, payment.date, payment.date)
            finding = rules.non_working_day(payment.date, amount, holidays)
            if finding:
                self._store(company, f"non_working_day:{payment.id}", finding, common, found)
            bank = payment.partner_bank_id
            if bank:
                since, had_previous, previous = self._account_history(bank)
                finding = rules.bank_change(
                    payment.date,
                    amount,
                    bank.acc_number,
                    since,
                    had_previous,
                    previous,
                    vendor.create_date.date() if vendor.create_date else None,
                    settings["bank_change_days"],
                    settings["new_vendor_days"],
                )
                if finding:
                    self._store(company, f"bank_change:{payment.id}:{bank.id}", finding, common, found)
            self._forget([("payment_id", "=", payment.id)], found)

    @api.model
    def _run_safely(self, method, records):
        """Run a check without ever stopping the posting that triggered it."""
        if not records:
            return
        try:
            with self.env.cr.savepoint():
                method(records)
        except Exception:
            _logger.exception("Payment Guard: the checks could not run for %s", records)

    @api.model
    def _run_recent(self, days=90):
        since = fields.Date.context_today(self) - timedelta(days=days)
        companies = self.env.companies
        bills = (
            self.env["account.move"]
            .sudo()
            .search(
                [
                    ("company_id", "in", companies.ids),
                    ("move_type", "=", "in_invoice"),
                    ("state", "=", "posted"),
                    ("invoice_date", ">=", since),
                ]
            )
        )
        payments = (
            self.env["account.payment"]
            .sudo()
            .search(
                [
                    ("company_id", "in", companies.ids),
                    ("payment_type", "=", "outbound"),
                    ("partner_type", "=", "supplier"),
                    ("state", "in", OPEN_PAYMENT_STATES),
                    ("date", ">=", since),
                ]
            )
        )
        self._run_safely(self._check_bills, bills)
        self._run_safely(self._check_payments, payments)

    @api.model
    def _cron_run_recent(self):
        for company in self.env["res.company"].search([]):
            self.with_company(company).with_context(allowed_company_ids=company.ids)._run_recent(days=90)


class BankAccountChange(models.Model):
    _name = "clearbuild.bank.account.change"
    _description = "Vendor bank account change"
    _order = "date desc, id desc"

    bank_id = fields.Many2one("res.partner.bank", required=True, ondelete="cascade", index=True, readonly=True)
    partner_id = fields.Many2one("res.partner", readonly=True, index=True)
    date = fields.Date(required=True, readonly=True)
    old_number = fields.Char(readonly=True)
    new_number = fields.Char(readonly=True)
    user_id = fields.Many2one("res.users", readonly=True)
