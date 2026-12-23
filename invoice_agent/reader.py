# Dependencies

import io
import os
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Literal

import ollama
import pypdfium2 as pdfium
from pydantic import BaseModel, Field, ValidationError, WithJsonSchema

from .models import Invoice, Line, PurchaseOrder

# Settings

MODEL = os.environ.get("INVOICE_MODEL", "qwen3-vl:8b-instruct")
MAX_PAGES = 5
MIN_TEXT = 40
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Settings:
    prompt: str
    scales: tuple[float, ...]
    use_text: bool


BASELINE = Settings("Extract the fields from this document.", (1.0,), False)

TUNED = Settings(
    """Read this business document and fill in the fields.
kind: "invoice" if it asks for payment, "purchase_order" if it orders goods.
number: the number of this document itself, not a quotation, customer or order reference.
supplier: the company selling the goods, never the buyer it is billed or addressed to.
po_number: on an invoice, the buyer's purchase order it refers to. Use null if none is printed.
lines: one entry per product row, in order. Copy the description exactly, without the product code.
quantity and unit_price: copy from their own columns. unit_price is the price of one.
amount: the printed amount for the whole row.
tax and total: copy the printed tax amount and the final amount due. Use null if not printed.
Copy numbers exactly as printed, even if they look wrong. Never calculate or correct them.""",
    (1.0, 2.0, 1.5),
    True,
)

# Schema

Amount = Annotated[Decimal, Field(ge=0), WithJsonSchema({"type": "number"})]


class LineFields(BaseModel):
    item: str = Field(min_length=1)
    quantity: Amount
    unit_price: Amount
    amount: Amount | None


class DocumentFields(BaseModel):
    kind: Literal["invoice", "purchase_order"]
    number: str = Field(min_length=1)
    supplier: str = Field(min_length=1)
    po_number: str | None
    lines: list[LineFields] = Field(min_length=1)
    tax: Amount | None
    total: Amount | None


class UnreadableDocument(Exception):
    pass


# Core Functions


def open_pages(pdf: bytes, scale: float) -> tuple[list[bytes], str]:
    try:
        document = pdfium.PdfDocument(pdf)
    except pdfium.PdfiumError as error:
        raise UnreadableDocument("Not a readable PDF") from error
    with document:
        if len(document) > MAX_PAGES:
            raise UnreadableDocument(f"More than {MAX_PAGES} pages")
        images, texts = [], []
        for page in document:
            buffer = io.BytesIO()
            text = page.get_textpage().get_text_bounded()
            image = page.render(scale=scale).to_pil().convert("RGB")
            image.save(buffer, "PNG")
            images.append(buffer.getvalue())
            texts.append(text)
    return images, "\n".join(texts).strip()


def read_document(pdf: bytes, settings: Settings = TUNED, client: ollama.Client | None = None) -> Invoice | PurchaseOrder:
    client = client or ollama.Client(timeout=300)
    readings = []
    for scale in settings.scales:
        images, text = open_pages(pdf, scale)
        prompt = settings.prompt
        if settings.use_text and len(text) >= MIN_TEXT:
            prompt += f"\n\nText found in the file, for checking spelling and digits:\n<document>\n{text}\n</document>"
        fields = ask_model(client, prompt, images)
        if fields:
            readings.append(fields)
            if not count_doubts(fields):
                break
    if not readings:
        raise UnreadableDocument("Could not find all the needed fields")
    return to_document(min(readings, key=count_doubts))


def ask_model(client: ollama.Client, prompt: str, images: list[bytes]) -> DocumentFields | None:
    reply = client.chat(
        model=MODEL,
        messages=[{"role": "user", "content": prompt, "images": images}],
        format=DocumentFields.model_json_schema(),
        options={"temperature": 0, "seed": 1, "num_ctx": 8192, "num_predict": 2048},
    )
    try:
        return DocumentFields.model_validate_json(reply.message.content or "")
    except ValidationError:
        return None


def count_doubts(fields: DocumentFields) -> int:
    amounts = [line.quantity * line.unit_price for line in fields.lines]
    doubts = sum(line.amount is not None and abs(line.amount - amount) > CENT for line, amount in zip(fields.lines, amounts))
    if fields.kind == "invoice":
        doubts += fields.total is None or abs(sum(amounts) + (fields.tax or 0) - fields.total) > CENT
    return doubts


def to_document(fields: DocumentFields) -> Invoice | PurchaseOrder:
    lines = tuple(Line(line.item, line.quantity, line.unit_price) for line in fields.lines)
    if fields.kind == "purchase_order":
        return PurchaseOrder(fields.number, fields.supplier, lines)
    if fields.total is None:
        raise UnreadableDocument("No total found")
    return Invoice(fields.number, fields.supplier, fields.po_number, lines, fields.tax or Decimal(0), fields.total)
