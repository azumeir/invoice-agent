# Dependencies

import re
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal

from .models import Invoice, PurchaseOrder, Result

# Settings

CENT = Decimal("0.01")

# Core Functions


def normalise(text: str) -> str:
    return re.sub(r"[^\w.]|_|(?<!\d)\.|\.(?!\d)", "", re.sub(r"(?<=\d)[^\w]+(?=\d)", ".", text.casefold()))


def check_invoices(invoices: Iterable[Invoice], orders: Iterable[PurchaseOrder]) -> list[Result]:
    by_number = {normalise(order.number): order for order in orders}
    billed: defaultdict[tuple[str, str], Decimal] = defaultdict(Decimal)
    seen: set[tuple[str, str]] = set()
    results = []
    for invoice in invoices:
        identity = (normalise(invoice.supplier), normalise(invoice.number))
        issues = ["Duplicate: this invoice number was already received"] if identity in seen else []
        seen.add(identity)
        issues += total_issues(invoice)
        quantities: defaultdict[tuple[str, str], Decimal] = defaultdict(Decimal)
        order = by_number.get(normalise(invoice.po_number or ""))
        if order is None:
            issues.append(f"No purchase order found for {invoice.po_number or 'this invoice'}")
        else:
            issues += order_issues(invoice, order, billed, quantities)
        if not issues:
            for item, quantity in quantities.items():
                billed[item] += quantity
        results.append(Result(invoice, tuple(issues)))
    return results


def total_issues(invoice: Invoice) -> list[str]:
    expected = sum((line.quantity * line.unit_price for line in invoice.lines), invoice.tax)
    if abs(expected - invoice.total) <= CENT:
        return []
    return [f"Total does not add up: stated {invoice.total:.2f}, lines and tax give {expected:.2f}"]


def order_issues(
    invoice: Invoice,
    order: PurchaseOrder,
    billed: dict[tuple[str, str], Decimal],
    quantities: defaultdict[tuple[str, str], Decimal],
) -> list[str]:
    issues = []
    if normalise(invoice.supplier) != normalise(order.supplier):
        issues.append(f"Supplier differs: order {order.number} is with {order.supplier}")
    ordered: defaultdict[str, Decimal] = defaultdict(Decimal)
    prices: defaultdict[str, set[Decimal]] = defaultdict(set)
    for line in order.lines:
        ordered[normalise(line.item)] += line.quantity
        prices[normalise(line.item)].add(line.unit_price)
    names = {}
    for line in invoice.lines:
        item = normalise(line.item)
        if item not in ordered:
            issues.append(f"Not on the order: {line.item}")
            continue
        names[item] = line.item
        quantities[(normalise(order.number), item)] += line.quantity
        if line.unit_price not in prices[item]:
            agreed = " or ".join(f"{price:.2f}" for price in sorted(prices[item]))
            issues.append(f"Price differs for {line.item}: invoiced {line.unit_price:.2f}, ordered {agreed}")
    for (order_key, item), quantity in quantities.items():
        already = billed[(order_key, item)]
        if already + quantity > ordered[item]:
            issues.append(f"Too many {names[item]}: ordered {ordered[item]}, billed {already + quantity}")
    return issues
