# Dependencies

import argparse
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path

from invoice_agent.matching import check_invoices, normalise
from invoice_agent.models import Invoice, PurchaseOrder
from invoice_agent.reader import BASELINE, TUNED, UnreadableDocument, read_document

from .benchmark import generate
from .samples import TUNING, UNSEEN, render

# Types


@dataclass
class Score:
    right: int = 0
    total: int = 0
    perfect: int = 0
    documents: int = 0


# Core Functions


def fields(document: Invoice | PurchaseOrder | None) -> dict[str, object]:
    if document is None:
        return {}
    found = {"kind": type(document).__name__, "number": normalise(document.number), "supplier": normalise(document.supplier)}
    if isinstance(document, Invoice):
        found |= {"po_number": normalise(document.po_number or ""), "tax": document.tax, "total": document.total}
    for index, line in enumerate(document.lines):
        found |= {f"item {index}": normalise(line.item), f"quantity {index}": line.quantity, f"unit_price {index}": line.unit_price}
    return found


def compare(expected, actual) -> list[str]:
    want, got = fields(expected), fields(actual)
    return [name for name in want | got if want.get(name) != got.get(name)]


def evaluate(count: int, seed: int, layouts, settings) -> dict:
    rng = random.Random(seed)
    orders, invoices, mistakes = generate(count, seed)
    scores = {"digital": Score(), "scanned": Score()}
    errors, read = [], {}
    start = time.perf_counter()
    for group in (orders, invoices):
        read[id(group)] = []
        for index, document in enumerate(group):
            scanned = index % 2 == 1
            pdf = render(document, layouts[index % len(layouts)], rng, scanned)
            try:
                actual = read_document(pdf, settings)
            except UnreadableDocument as error:
                actual = None
                errors.append(f"{document.number}: {error}")
            wrong = compare(document, actual)
            score = scores["scanned" if scanned else "digital"]
            score.total += len(fields(document))
            score.right += len(fields(document)) - min(len(wrong), len(fields(document)))
            score.documents += 1
            score.perfect += not wrong
            if wrong and actual:
                expected, found = fields(document), fields(actual)
                errors.append(f"{document.number}: " + ", ".join(f"{name} {expected.get(name)} -> {found.get(name)}" for name in wrong[:4]))
            read[id(group)].append(actual)
    seconds = (time.perf_counter() - start) / (len(orders) + len(invoices))
    found_orders = [document for document in read[id(orders)] if isinstance(document, PurchaseOrder)]
    pairs = [(mistake, document) for mistake, document in zip(mistakes, read[id(invoices)])]
    results = iter(check_invoices([document for _, document in pairs if isinstance(document, Invoice)], found_orders))
    approved = [isinstance(document, Invoice) and next(results).decision == "approve" for _, document in pairs]
    return {
        "scores": {name: vars(score) for name, score in scores.items()},
        "mistakes": sum(bool(mistake) for mistake, _ in pairs),
        "caught": sum(bool(mistake) and not ok for (mistake, _), ok in zip(pairs, approved)),
        "correct": sum(not mistake for mistake, _ in pairs),
        "approved": sum(not mistake and ok for (mistake, _), ok in zip(pairs, approved)),
        "seconds_per_document": round(seconds, 1),
        "errors": errors,
    }


# Command

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Score PDF reading on generated documents with known answers.")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--layouts", choices=["tuning", "unseen"], default="tuning")
    parser.add_argument("--settings", choices=["baseline", "tuned"], default="tuned")
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    report = evaluate(args.count, args.seed, {"tuning": TUNING, "unseen": UNSEEN}[args.layouts], {"baseline": BASELINE, "tuned": TUNED}[args.settings])
    if args.save:
        args.save.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name, score in report["scores"].items():
        print(f"{name}: fields {score['right']}/{score['total']}, perfect documents {score['perfect']}/{score['documents']}")
    print(f"mistakes caught {report['caught']}/{report['mistakes']}, correct approved {report['approved']}/{report['correct']}, {report['seconds_per_document']}s each")
    print("\n".join(report["errors"]))
