# Dependencies

import random
import sys
import time
from collections import Counter
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal

from invoice_agent.matching import check_invoices
from invoice_agent.models import Invoice, Line, PurchaseOrder

# Settings

CENT = Decimal("0.01")
GST = Decimal("0.09")
ITEMS = ["A4 paper, box", "Toner cartridge, black", "Toner cartridge, blue", "Hex bolt M8 x 40", "Hex bolt M10 x 40", "Cable 1.5mm", "Cable 15mm",
         "Safety gloves (L)", "Safety gloves (XL)", "LED panel 60/60", "Air filter AF-200", "Air filter AF-220", "Relay 24V", "Relay 12V"]
SUPPLIERS = ["Lion City Supplies Pte. Ltd.", "Merlion Tools", "Tan & Sons Trading", "East-West Electric", "Jurong Parts Co."]
MISTAKES = ["price", "quantity", "wrong item", "supplier", "total", "no order", "duplicate"]

# Core Functions


def restyle(text: str, rng: random.Random) -> str:
    without_marks = text.lower() if any(c.isdigit() for c in text) else text.replace(",", "").replace(".", "")
    return rng.choice([text, text, text.upper(), text.replace("-", " "), without_marks])


def bill(number, supplier, po, lines) -> Invoice:
    subtotal = sum(line.quantity * line.unit_price for line in lines)
    tax = (subtotal * GST).quantize(CENT, ROUND_HALF_UP)
    return Invoice(number, supplier, po, tuple(lines), tax, subtotal + tax)


def generate(count: int, seed: int):
    rng = random.Random(seed)
    orders, invoices, truth = [], [], []
    while len(invoices) < count:
        n = len(orders) + 1
        supplier = rng.choice(SUPPLIERS)
        ordered = [Line(item, Decimal(rng.randint(2, 60)), Decimal(rng.randint(150, 90000)) / 100) for item in rng.sample(ITEMS, rng.randint(1, 5))]
        order = PurchaseOrder(f"PO-2026-{n:05}", supplier, tuple(ordered))
        orders.append(order)
        lines = [replace(line, item=restyle(line.item, rng), quantity=Decimal(rng.randint(1, int(line.quantity)))) for line in ordered]
        clean = bill(f"INV-{n:05}", restyle(supplier, rng), restyle(order.number, rng), lines)
        mistake = rng.choice(MISTAKES) if rng.random() < 0.35 else None
        at = rng.randrange(len(lines))
        if mistake == "price":
            lines[at] = replace(lines[at], unit_price=(lines[at].unit_price * Decimal(rng.choice(["1.02", "1.1", "1.25"]))).quantize(CENT) + CENT)
        elif mistake == "quantity":
            lines[at] = replace(lines[at], quantity=ordered[at].quantity + rng.randint(1, 10))
        elif mistake == "wrong item":
            lines[at] = replace(lines[at], item=rng.choice([i for i in ITEMS if i not in {line.item for line in ordered}]))
        invoice = bill(clean.number, clean.supplier, clean.po_number, lines)
        if mistake == "supplier":
            invoice = replace(invoice, supplier=rng.choice([s for s in SUPPLIERS if s != supplier]))
        elif mistake == "total":
            invoice = replace(invoice, total=invoice.total + Decimal(rng.randint(2, 5000)) / 100)
        elif mistake == "no order":
            invoice = replace(invoice, po_number=rng.choice([None, f"PO-2025-{n:05}"]))
        if mistake == "duplicate":
            invoices.append(clean)
            truth.append(None)
            invoice = replace(clean, number=restyle(clean.number, rng))
        invoices.append(invoice)
        truth.append(mistake)
    return orders, invoices, truth


# Command

if __name__ == "__main__":
    count, seed = int(sys.argv[1]) if len(sys.argv) > 1 else 2000, int(sys.argv[2]) if len(sys.argv) > 2 else 1
    orders, invoices, truth = generate(count, seed)
    start = time.perf_counter()
    results = check_invoices(invoices, orders)
    seconds = time.perf_counter() - start
    wrong = [m for m in truth if m]
    caught = Counter(m for m, r in zip(truth, results) if m and r.issues)
    clean = [r for m, r in zip(truth, results) if not m]
    approved = sum(not r.issues for r in clean)
    print(f"{len(invoices)} invoices, seed {seed}, {seconds:.3f}s")
    print(f"Mistakes caught: {sum(caught.values())}/{len(wrong)} ({sum(caught.values()) / len(wrong):.1%})")
    print(f"Correct invoices approved: {approved}/{len(clean)} ({approved / len(clean):.1%})")
    print("Missed by type:", {m: c - caught[m] for m, c in Counter(wrong).items() if c > caught[m]} or "none")
