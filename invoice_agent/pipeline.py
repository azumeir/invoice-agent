# Dependencies

import csv
import io
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .matching import check_invoices
from .models import Invoice, PurchaseOrder, Result
from .reader import UnreadableDocument, read_document

# Types


@dataclass(frozen=True)
class Row:
    file: str
    invoice: str
    supplier: str
    po_number: str
    total: str
    decision: str
    reasons: str


# Core Functions


def process(files: Iterable[tuple[str, bytes]], read: Callable[[bytes], Invoice | PurchaseOrder] = read_document) -> list[Row]:
    invoices, orders, unreadable = [], [], []
    for name, pdf in files:
        try:
            document = read(pdf)
        except UnreadableDocument as error:
            unreadable.append(Row(name, "", "", "", "", "review", str(error)))
            continue
        if isinstance(document, Invoice):
            invoices.append((name, document))
        else:
            orders.append(document)
    results = check_invoices([invoice for _, invoice in invoices], orders)
    return [to_row(name, result) for (name, _), result in zip(invoices, results)] + unreadable


def to_row(name: str, result: Result) -> Row:
    invoice = result.invoice
    return Row(name, invoice.number, invoice.supplier, invoice.po_number or "", f"{invoice.total:.2f}", result.decision, "; ".join(result.issues))


def to_csv(rows: Iterable[Row]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["File", "Invoice", "Supplier", "Purchase order", "Total", "Decision", "Reasons"])
    for row in rows:
        writer.writerow([safe_cell(value) for value in vars(row).values()])
    return buffer.getvalue()


def safe_cell(text: str) -> str:
    return f"'{text}" if text.lstrip().startswith(("=", "+", "-", "@")) else text
