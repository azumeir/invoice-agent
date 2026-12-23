# Dependencies

import argparse
import json
import random
import time
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

from invoice_agent.matching import check_invoices, normalise
from invoice_agent.models import Invoice, Line, PurchaseOrder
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


@dataclass(frozen=True)
class Case:
    file: str
    document: Invoice | PurchaseOrder
    mistake: str | None
    scanned: bool
    pdf: bytes


# Core Functions


def build_cases(count: int, seed: int, layouts) -> list[Case]:
    rng = random.Random(seed)
    orders, invoices, mistakes = generate(count, seed)
    cases = []
    for name, group, notes in (("order", orders, [None] * len(orders)), ("invoice", invoices, mistakes)):
        for index, (document, mistake) in enumerate(zip(group, notes)):
            scanned = index % 2 == 1
            pdf = render(document, layouts[index % len(layouts)], rng, scanned)
            cases.append(Case(f"{name}-{index + 1:03}.pdf", document, mistake, scanned, pdf))
    return cases


def save_cases(cases: list[Case], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    answers = []
    for case in cases:
        (folder / case.file).write_bytes(case.pdf)
        answers.append({"file": case.file, "scanned": case.scanned, "mistake": case.mistake, "document": asdict(case.document)})
    (folder / "answers.json").write_text(json.dumps(answers, indent=2, default=str) + "\n", encoding="utf-8")


def load_cases(folder: Path) -> list[Case]:
    cases = []
    for answer in json.loads((folder / "answers.json").read_text(encoding="utf-8")):
        found = answer["document"]
        lines = tuple(Line(line["item"], Decimal(line["quantity"]), Decimal(line["unit_price"])) for line in found["lines"])
        if "total" in found:
            document = Invoice(found["number"], found["supplier"], found["po_number"], lines, Decimal(found["tax"]), Decimal(found["total"]))
        else:
            document = PurchaseOrder(found["number"], found["supplier"], lines)
        cases.append(Case(answer["file"], document, answer["mistake"], answer["scanned"], (folder / answer["file"]).read_bytes()))
    return cases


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


def evaluate(cases: list[Case], settings) -> dict:
    scores = {"digital": Score(), "scanned": Score()}
    errors, orders, invoices = [], [], []
    start = time.perf_counter()
    for case in cases:
        try:
            actual = read_document(case.pdf, settings)
        except UnreadableDocument as error:
            actual = None
            errors.append(f"{case.file}: {error}")
        expected, found, wrong = fields(case.document), fields(actual), compare(case.document, actual)
        score = scores["scanned" if case.scanned else "digital"]
        score.total += len(expected)
        score.right += len(expected) - min(len(wrong), len(expected))
        score.documents += 1
        score.perfect += not wrong
        if wrong and actual:
            errors.append(f"{case.file}: " + ", ".join(f"{name} {expected.get(name)} -> {found.get(name)}" for name in wrong[:4]))
        if isinstance(case.document, Invoice):
            invoices.append((case.mistake, actual))
        elif isinstance(actual, PurchaseOrder):
            orders.append(actual)
    seconds = (time.perf_counter() - start) / len(cases)
    results = iter(check_invoices([document for _, document in invoices if isinstance(document, Invoice)], orders))
    approved = [isinstance(document, Invoice) and next(results).decision == "approve" for _, document in invoices]
    return {
        "scores": {name: vars(score) for name, score in scores.items()},
        "mistakes": sum(bool(mistake) for mistake, _ in invoices),
        "caught": sum(bool(mistake) and not ok for (mistake, _), ok in zip(invoices, approved)),
        "correct": sum(not mistake for mistake, _ in invoices),
        "approved": sum(not mistake and ok for (mistake, _), ok in zip(invoices, approved)),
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
    parser.add_argument("--folder", type=Path, help="Score a saved test set instead of making one")
    parser.add_argument("--make", type=Path, help="Save a new test set to this folder without scoring it")
    args = parser.parse_args()
    layouts = {"tuning": TUNING, "unseen": UNSEEN}[args.layouts]
    cases = load_cases(args.folder) if args.folder else build_cases(args.count, args.seed, layouts)
    if args.make:
        save_cases(cases, args.make)
        raise SystemExit(f"Saved {len(cases)} PDFs to {args.make}")
    report = evaluate(cases, {"baseline": BASELINE, "tuned": TUNED}[args.settings])
    for name, score in report["scores"].items():
        print(f"{name}: fields {score['right']}/{score['total']}, perfect documents {score['perfect']}/{score['documents']}")
    print(f"mistakes caught {report['caught']}/{report['mistakes']}, correct approved {report['approved']}/{report['correct']}, {report['seconds_per_document']}s each")
    print("\n".join(report["errors"]))
