from datetime import date, datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestPaymentGuard(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Check = cls.env["clearbuild.payment.check"]
        cls.vendor = cls.env["res.partner"].create({"name": "Papelería Norte Ejemplo SL", "supplier_rank": 1})
        cls.bank_journal = cls.company_data["default_journal_bank"]

    def _bill(self, amount, day, ref=None, partner=None, post=True):
        bill = self.init_invoice(
            "in_invoice", partner=partner or self.vendor, invoice_date=day, amounts=[amount], taxes=[]
        )
        if ref:
            bill.ref = ref
        if post:
            bill.action_post()
        return bill

    def _pay(self, amount, day, bank=None, partner=None):
        payment = self.env["account.payment"].create(
            {
                "payment_type": "outbound",
                "partner_type": "supplier",
                "partner_id": (partner or self.vendor).id,
                "amount": amount,
                "date": day,
                "journal_id": self.bank_journal.id,
                "partner_bank_id": bank.id if bank else False,
            }
        )
        payment.action_post()
        return payment

    def _checks(self, record, rule=None):
        field = "move_id" if record._name == "account.move" else "payment_id"
        domain = [(field, "=", record.id)] + ([("rule", "=", rule)] if rule else [])
        return self.Check.search(domain)

    # Duplicate bills ------------------------------------------------------------------------------------------------

    def test_same_reference_written_differently(self):
        first = self._bill(1210.0, date(2026, 11, 3), ref="F-2026/0042")
        second = self._bill(1150.0, date(2026, 11, 20), ref="f2026 42")
        self.assertFalse(self._checks(first))
        check = self._checks(second, "duplicate_bill")
        self.assertEqual(len(check), 1)
        self.assertEqual(check.related_move_ids, first)
        self.assertEqual(check.facts["kind"], "same_ref")
        self.assertIn("F-2026/0042", check.with_context(lang="en_US").reason)
        self.assertEqual(second.cb_open_check_count, 1)
        self.assertIn("may be the same bill", second.cb_check_summary)

    def test_same_amount_close_dates(self):
        self._bill(860.0, date(2026, 11, 3), ref="A-1")
        second = self._bill(860.0, date(2026, 11, 9), ref="B-7")
        check = self._checks(second, "duplicate_bill")
        self.assertEqual(check.facts["kind"], "same_amount")
        self.assertEqual(check.facts["days"], 6)

    def test_same_amount_far_apart_is_not_a_duplicate(self):
        self._bill(860.0, date(2026, 9, 3), ref="A-1")
        second = self._bill(860.0, date(2026, 11, 9), ref="B-7")
        self.assertFalse(self._checks(second, "duplicate_bill"))

    def test_other_vendor_is_not_a_duplicate(self):
        other = self.env["res.partner"].create({"name": "Embalajes Este Ejemplo SL"})
        self._bill(500.0, date(2026, 11, 3), ref="F-1", partner=other)
        second = self._bill(500.0, date(2026, 11, 3), ref="F-1")
        self.assertFalse(self._checks(second, "duplicate_bill"))

    def test_one_check_per_pair_and_cancelling_removes_it(self):
        first = self._bill(300.0, date(2026, 11, 3), ref="X-1")
        second = self._bill(300.0, date(2026, 11, 4), ref="X-1")
        self.Check._run_recent(days=3650)
        self.assertEqual(len(self.Check.search([("rule", "=", "duplicate_bill")])), 1)
        self.assertFalse(self._checks(first))
        second.button_cancel()
        self.assertFalse(self.Check.search([("rule", "=", "duplicate_bill")]))

    # Unusual amount -------------------------------------------------------------------------------------------------

    def test_unusual_amount_against_the_vendor_history(self):
        for month in (6, 7, 8, 9):
            self._bill(100.0 + month, date(2026, month, 10))
        usual = self._bill(200.0, date(2026, 10, 10))
        self.assertFalse(self._checks(usual, "unusual_amount"))
        unusual = self._bill(900.0, date(2026, 11, 10))
        check = self._checks(unusual, "unusual_amount")
        self.assertEqual(len(check), 1)
        self.assertEqual(check.facts["n"], 5)
        self.assertIn("times the median", check.with_context(lang="en_US").reason)

    def test_not_enough_history(self):
        for month in (8, 9):
            self._bill(100.0, date(2026, month, 10))
        self.assertFalse(self._checks(self._bill(900.0, date(2026, 11, 10)), "unusual_amount"))

    # Bank account changes -------------------------------------------------------------------------------------------

    def _account(self, number, partner=None, trusted=True):
        return self.env["res.partner.bank"].create(
            {"acc_number": number, "partner_id": (partner or self.vendor).id, "allow_out_payment": trusted}
        )

    def test_payment_to_a_new_second_account(self):
        self._account("ES7521000001010000000001")
        new = self._account("ES8114650001180000000018")
        payment = self._pay(4800.0, fields.Date.context_today(self.Check), new)
        check = self._checks(payment, "bank_change")
        self.assertEqual(len(check), 1)
        self.assertEqual(check.facts["account"], "•••• 0018")
        self.assertEqual(check.facts["previous"], "•••• 0001")
        self.assertIn("confirming by phone", check.with_context(lang="en_US").reason)

    def test_first_account_is_not_a_change(self):
        first = self._account("ES7521000001010000000001")
        payment = self._pay(4800.0, fields.Date.context_today(self.Check), first)
        self.assertFalse(self._checks(payment, "bank_change"))

    def test_changed_number_is_logged_and_checked(self):
        # Odoo does not let anyone change the number of a trusted account, so the change happens before trusting it.
        account = self._account("ES7521000001010000000001", trusted=False)
        account.write({"acc_number": "ES5701820001190000000019"})
        change = self.env["clearbuild.bank.account.change"].search([("bank_id", "=", account.id)])
        self.assertEqual(change.old_number, "ES7521000001010000000001")
        payment = self._pay(1200.0, fields.Date.context_today(self.Check), account)
        check = self._checks(payment, "bank_change")
        self.assertEqual(check.facts["previous"], "•••• 0001")

    def test_change_long_before_the_payment(self):
        self._account("ES7521000001010000000001")
        new = self._account("ES8114650001180000000018")
        later = fields.Date.context_today(self.Check) + timedelta(days=45)
        self.assertFalse(self._checks(self._pay(4800.0, later, new), "bank_change"))

    # Weekends and holidays ------------------------------------------------------------------------------------------

    def test_weekend_and_holiday_payments(self):
        calendar = self.env.company.resource_calendar_id
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Inmaculada Concepción",
                "calendar_id": calendar.id,
                "date_from": datetime(2026, 12, 8, 0, 0),
                "date_to": datetime(2026, 12, 8, 23, 59),
            }
        )
        saturday = self._pay(300.0, date(2026, 12, 5))
        holiday = self._pay(300.0, date(2026, 12, 8))
        weekday = self._pay(300.0, date(2026, 12, 9))
        self.assertEqual(self._checks(saturday, "non_working_day").facts["weekday"], 5)
        self.assertEqual(self._checks(holiday, "non_working_day").facts["holiday"], "Inmaculada Concepción")
        self.assertFalse(self._checks(weekday))
        reason = self._checks(holiday).with_context(lang="en_US").reason
        self.assertIn("a holiday: Inmaculada Concepción", reason)

    # Never blocks ---------------------------------------------------------------------------------------------------

    def test_a_failing_check_never_blocks_posting(self):
        model = type(self.Check)
        with (
            patch.object(model, "_check_bills", side_effect=RuntimeError("boom")),
            self.assertLogs("odoo.addons.clearbuild_payment_guard.models.payment_check", level="ERROR"),
        ):
            bill = self._bill(100.0, date(2026, 11, 3), ref="Z-1")
        self.assertEqual(bill.state, "posted")

    def test_reviewing(self):
        self._bill(860.0, date(2026, 11, 3), ref="A-1")
        second = self._bill(860.0, date(2026, 11, 9), ref="B-7")
        check = self._checks(second)
        check.action_mark_reviewed()
        self.assertEqual(check.state, "reviewed")
        self.assertEqual(second.cb_open_check_count, 0)
        self.Check._run_recent(days=3650)
        self.assertEqual(check.state, "reviewed", "running the checks again keeps the review")
        check.action_reopen()
        self.assertEqual(second.cb_open_check_count, 1)

    def test_spanish_reason(self):
        self.env["res.lang"]._activate_lang("es_ES")
        self._bill(860.0, date(2026, 11, 3), ref="A-1")
        second = self._bill(860.0, date(2026, 11, 9), ref="B-7")
        reason = self._checks(second).with_context(lang="es_ES").reason
        self.assertIn("Mismo importe (860,00", reason)
