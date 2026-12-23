# Dependencies

import csv
import io
import random
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from invoice_agent import app as web
from invoice_agent.models import Invoice, Line, PurchaseOrder
from invoice_agent.pipeline import process, to_csv
from invoice_agent.reader import UnreadableDocument, open_pages, read_document
from scripts.evaluate import build_cases, load_cases, save_cases
from scripts.samples import UNSEEN, render

# Helpers

LINES = (Line("Paper", D(2), D("5.00")),)
INVOICE = Invoice("A1", "Acme", "PO-1", LINES, D("0.90"), D("10.90"))
ORDER = PurchaseOrder("PO-1", "Acme", LINES)
PDF = render(INVOICE, UNSEEN[0], random.Random(1), False)
ANSWER = '{"kind":"invoice","number":"A1","supplier":"Acme","po_number":"PO-1","lines":[{"item":"Paper","quantity":2,"unit_price":5.10,"amount":%s}],"tax":0.9,"total":%s}'


def model(*answers):
    remaining = list(answers)
    reply = lambda: remaining.pop(0) if len(remaining) > 1 else remaining[0]
    return SimpleNamespace(chat=lambda **request: SimpleNamespace(message=SimpleNamespace(content=reply())))


def fake_read(pdf):
    if pdf == b"bad":
        raise UnreadableDocument("Not a readable PDF")
    return {b"invoice": INVOICE, b"order": ORDER}[pdf]


# Tests


class Reader(unittest.TestCase):
    def test_keeps_exact_decimals(self):
        document = read_document(PDF, client=model(ANSWER % ("10.2", "11.10")))
        self.assertEqual((document.lines[0].unit_price, document.total), (D("5.1"), D("11.1")))

    def test_reads_again_when_the_numbers_do_not_add_up(self):
        document = read_document(PDF, client=model(ANSWER % ("99", "99"), ANSWER % ("10.2", "11.10")))
        self.assertEqual(document.total, D("11.1"))

    def test_rejects_incomplete_or_broken_answers(self):
        for content in (ANSWER % ("10.2", "null"), ANSWER % ("10.2", "-5"), "{", "", None):
            with self.subTest(content), self.assertRaises(UnreadableDocument):
                read_document(PDF, client=model(content))

    def test_rejects_a_file_that_is_not_a_pdf(self):
        with self.assertRaises(UnreadableDocument):
            open_pages(b"hello", 1)


class Pipeline(unittest.TestCase):
    def test_matches_in_any_order_and_sends_unreadable_files_to_review(self):
        rows = process([("i.pdf", b"invoice"), ("x.pdf", b"bad"), ("o.pdf", b"order")], fake_read)
        self.assertEqual([(row.file, row.decision) for row in rows], [("i.pdf", "approve"), ("x.pdf", "review")])

    def test_supplier_text_cannot_run_as_a_formula(self):
        invoice = Invoice("A1", "=HYPERLINK(1)", None, LINES, D(0), D(10))
        text = to_csv(process([("i.pdf", b"")], lambda pdf: invoice))
        self.assertEqual(list(csv.DictReader(io.StringIO(text)))[0]["Supplier"], "'=HYPERLINK(1)")


class SavedTestSet(unittest.TestCase):
    def test_loads_exactly_what_was_saved(self):
        cases = build_cases(6, 20, UNSEEN)
        with tempfile.TemporaryDirectory() as folder:
            save_cases(cases, Path(folder))
            self.assertEqual(load_cases(Path(folder)), cases)


class Web(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(web.app)

    def test_rejects_too_many_files(self):
        files = [("files", ("a.pdf", b"x"))] * (web.MAX_FILES + 1)
        self.assertEqual(self.client.post("/check", files=files).status_code, 413)

    def test_reports_a_file_that_is_not_a_pdf(self):
        answer = self.client.post("/check", files=[("files", ("a.pdf", b"x"))]).json()
        self.assertEqual(answer["rows"][0]["reasons"], "Not a readable PDF")


if __name__ == "__main__":
    unittest.main()
