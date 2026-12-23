# Dependencies

from dataclasses import dataclass
from decimal import Decimal

# Types


@dataclass(frozen=True)
class Line:
    item: str
    quantity: Decimal
    unit_price: Decimal


@dataclass(frozen=True)
class PurchaseOrder:
    number: str
    supplier: str
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class Invoice:
    number: str
    supplier: str
    po_number: str | None
    lines: tuple[Line, ...]
    tax: Decimal
    total: Decimal


@dataclass(frozen=True)
class Result:
    invoice: Invoice
    issues: tuple[str, ...]

    @property
    def decision(self) -> str:
        return "review" if self.issues else "approve"
