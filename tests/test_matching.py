# Dependencies

import unittest
from decimal import Decimal as D

from invoice_agent.matching import check_invoices
from invoice_agent.models import Invoice, Line, PurchaseOrder

# Helpers

ORDER = PurchaseOrder("PO-1", "Acme", (Line("Paper", D(10), D("5.00")),))


def invoice(number="A1", supplier="Acme", po="PO-1", item="Paper", quantity=4, price="5.00", tax="1.80", total=None):
    line = Line(item, D(quantity), D(price))
    return Invoice(number, supplier, po, (line,), D(tax), D(total) if total else line.quantity * line.unit_price + D(tax))


def issues(*invoices):
    return [r.issues for r in check_invoices(invoices, [ORDER])]


# Tests


class Matching(unittest.TestCase):
    def test_approves_a_clean_invoice_despite_case_and_spacing(self):
        [result] = check_invoices([invoice(supplier=" ACME ", po="po-1", item="paper")], [ORDER])
        self.assertEqual(result.decision, "approve")

    def test_reads_past_punctuation_but_not_past_different_sizes(self):
        cable = PurchaseOrder("PO-2026-1", "Tan & Sons Pte. Ltd.", (Line("Cable, 1.5mm", D(10), D("5.00")),))
        same = invoice(supplier="TAN & SONS PTE LTD", po="PO 2026 1", item="cable 1.5mm")
        other = invoice("A2", supplier="Tan & Sons Pte. Ltd.", po="PO-2026-1", item="Cable 15mm")
        self.assertEqual([r.decision for r in check_invoices([same, other], [cable])], ["approve", "review"])

    def test_flags_each_problem(self):
        for change, expected in [
            ({"po": None}, "No purchase order"), ({"po": "PO-9"}, "PO-9"), ({"supplier": "Other"}, "Supplier differs"),
            ({"item": "Pens"}, "Not on the order"), ({"price": "5.50"}, "Price differs"), ({"quantity": 11}, "Too many"),
            ({"total": "99.00"}, "does not add up"),
        ]:
            with self.subTest(expected):
                [found] = issues(invoice(**change))
                self.assertEqual(len(found), 1, found)
                self.assertIn(expected, found[0])

    def test_flags_a_duplicate_only_for_the_same_supplier(self):
        self.assertIn("Duplicate", issues(invoice(), invoice())[1][0])
        self.assertNotIn("Duplicate", str(issues(invoice(), invoice(supplier="Other"))[1]))

    def test_counts_what_earlier_invoices_billed(self):
        found = issues(invoice("A1", quantity=6), invoice("A2", quantity=6), invoice("A3", quantity=4))
        self.assertEqual([bool(f) for f in found], [False, True, False])

    def test_adds_up_an_item_split_over_two_lines(self):
        line = Line("Paper", D(6), D("5.00"))
        self.assertIn("billed 12", issues(Invoice("A1", "Acme", "PO-1", (line, line), D(0), D(60)))[0][0])


if __name__ == "__main__":
    unittest.main()
