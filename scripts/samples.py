# Dependencies

import io
import random
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from invoice_agent.models import Invoice, PurchaseOrder

from .benchmark import generate

# Layouts

WIDTH, HEIGHT = A4
BUYER = "Harbour Precision Pte. Ltd."


@dataclass(frozen=True)
class Layout:
    font: str
    colour: str
    size: int
    titles: tuple[str, str]
    number: str
    order: str
    buyer: str
    headings: dict[str, str]
    columns: tuple[str, ...]
    tax: str
    total: str
    supplier_right: bool = False
    totals_left: bool = False
    grid: bool = False
    symbol: str = ""


TUNING = (
    Layout("Helvetica", "#1f3a5f", 10, ("INVOICE", "PURCHASE ORDER"), "No.", "PO Number", "Bill to",
           {"item": "Description", "quantity": "Qty", "unit_price": "Unit Price", "amount": "Amount"},
           ("item", "quantity", "unit_price", "amount"), "GST 9%", "Total"),
    Layout("Times-Roman", "#000000", 11, ("Tax Invoice", "Purchase Order"), "Reference", "Your order", "Customer",
           {"code": "Code", "item": "Item", "quantity": "Quantity", "unit_price": "Price", "amount": "Total"},
           ("code", "item", "quantity", "unit_price", "amount"), "GST", "Amount Due", supplier_right=True, grid=True),
    Layout("Courier", "#444444", 9, ("INVOICE", "ORDER"), "Doc #", "PO", "To",
           {"quantity": "QTY", "item": "DETAILS", "unit_price": "EACH", "amount": "LINE"},
           ("quantity", "item", "unit_price", "amount"), "TAX", "BALANCE DUE", symbol="$"),
)

UNSEEN = (
    Layout("Helvetica", "#7a1f1f", 9, ("Sales Invoice", "Purchase Order Form"), "Document no", "Customer PO ref", "Sold to",
           {"amount": "Value", "item": "Goods", "unit_price": "Rate", "quantity": "Units"},
           ("item", "unit_price", "quantity", "amount"), "Goods and Services Tax", "Grand total", totals_left=True),
    Layout("Times-Roman", "#0b5d4b", 10, ("BILL", "P.O."), "Number", "Against order", "Attention",
           {"line": "#", "item": "Particulars", "code": "Part no", "quantity": "Pcs", "unit_price": "Unit cost", "amount": "Net"},
           ("line", "item", "code", "quantity", "unit_price", "amount"), "Tax", "Payable", grid=True, symbol="S$"),
    Layout("Courier", "#222222", 10, ("Invoice", "Procurement Order"), "ID", "Ref. PO", "Client",
           {"code": "SKU", "quantity": "Count", "unit_price": "Price/unit", "item": "Product", "amount": "Sum"},
           ("code", "quantity", "unit_price", "item", "amount"), "VAT/GST", "Total payable", supplier_right=True),
)

# Drawing


def render(document: Invoice | PurchaseOrder, layout: Layout, rng: random.Random, scanned: bool) -> bytes:
    buffer = io.BytesIO()
    page = Canvas(buffer, pagesize=A4)
    bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}[layout.font]
    size, is_invoice = layout.size, isinstance(document, Invoice)

    def text(x, y, value, font=layout.font, points=size, right=False):
        page.setFont(font, points)
        (page.drawRightString if right else page.drawString)(x, y, str(value))

    seller = (50, HEIGHT - 60) if not layout.supplier_right else (WIDTH - 50, HEIGHT - 60)
    title = (WIDTH - 50, HEIGHT - 60) if not layout.supplier_right else (50, HEIGHT - 60)
    page.setFillColor(HexColor(layout.colour))
    text(*title, layout.titles[0 if is_invoice else 1], bold, 20, right=not layout.supplier_right)
    names = (document.supplier, BUYER) if is_invoice else (BUYER, document.supplier)
    text(*seller, names[0], bold, 13, right=layout.supplier_right)
    page.setFillColor(HexColor("#222222"))
    text(seller[0], seller[1] - 15, f"{rng.randint(2, 90)} Pioneer Road, Singapore {rng.randint(100000, 799999)}", right=layout.supplier_right)

    y = HEIGHT - 125
    text(50, y, layout.buyer if is_invoice else "Supplier", bold)
    text(50, y - 14, names[1])
    text(50, y - 28, f"{rng.randint(2, 90)} Jalan Bukit Merah, Singapore {rng.randint(100000, 799999)}")
    details = [(layout.number, document.number), ("Date", f"{rng.randint(1, 28):02}/{rng.randint(1, 12):02}/2026"), ("Quotation", f"QT-{rng.randint(1000, 9999)}")]
    if is_invoice and document.po_number:
        details.insert(2, (layout.order, document.po_number))
    for offset, (label, value) in enumerate(details):
        text(330, y - 14 * offset, f"{label}:", bold)
        text(WIDTH - 50, y - 14 * offset, value, right=True)

    y -= 85
    weights = {"item": 3.4, "code": 1.3, "line": 0.5, "quantity": 1.1, "unit_price": 1.5, "amount": 1.5}
    unit = (WIDTH - 100) / sum(weights[column] for column in layout.columns)
    edges, x = {}, 50.0
    for column in layout.columns:
        edges[column] = (x, x + weights[column] * unit)
        x = edges[column][1]

    def row(values, y, font):
        for column, (left, end) in edges.items():
            numeric = column in ("quantity", "unit_price", "amount")
            text(end - 4 if numeric else left + 4, y, values[column], font, right=numeric)

    row(layout.headings, y, bold)
    page.line(50, y - 5, WIDTH - 50, y - 5)
    subtotal = 0
    for index, line in enumerate(document.lines, 1):
        y -= 22
        amount = line.quantity * line.unit_price
        subtotal += amount
        row({"line": index, "code": f"{rng.choice('KTRX')}{rng.randint(100, 999)}", "item": line.item, "quantity": line.quantity,
             "unit_price": f"{layout.symbol}{line.unit_price:,.2f}", "amount": f"{layout.symbol}{amount:,.2f}"}, y, layout.font)
        if layout.grid:
            page.line(50, y - 6, WIDTH - 50, y - 6)
    y -= 34
    left, right = (50, 260) if layout.totals_left else (330, WIDTH - 50)
    totals = [("Subtotal", subtotal, layout.font)]
    if is_invoice:
        totals += [(layout.tax, document.tax, layout.font), (layout.total, document.total, bold)]
    for label, value, font in totals:
        text(left, y, label, font)
        text(right, y, f"{layout.symbol}{value:,.2f}", font, right=True)
        y -= 16
    text(50, 60, "Payment within 30 days. Please quote the document number." if is_invoice else "Please deliver to the address above and quote this order.", points=8)
    page.save()
    return scan(buffer.getvalue(), rng) if scanned else buffer.getvalue()


def scan(pdf: bytes, rng: random.Random) -> bytes:
    dpi = rng.randint(75, 110)
    with pdfium.PdfDocument(pdf) as document:
        image = document[0].render(scale=dpi / 72).to_pil().convert("L")
    image = image.rotate(rng.uniform(-3, 3), fillcolor=255, resample=Image.Resampling.BICUBIC)
    image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 0.8)))
    image = Image.blend(image, Image.new("L", image.size, 205), rng.uniform(0.2, 0.5))
    image = Image.blend(image, Image.effect_noise(image.size, 45), 0.15)
    buffer = io.BytesIO()
    image.save(buffer, "PDF", resolution=dpi, quality=rng.randint(25, 50))
    return buffer.getvalue()


# Command

if __name__ == "__main__":
    folder = Path("samples")
    folder.mkdir(exist_ok=True)
    rng = random.Random(7)
    orders, invoices, mistakes = generate(6, 20)
    for index, order in enumerate(orders):
        (folder / f"order-{index + 1}.pdf").write_bytes(render(order, UNSEEN[index % 3], rng, False))
    for index, invoice in enumerate(invoices):
        (folder / f"invoice-{index + 1}.pdf").write_bytes(render(invoice, UNSEEN[index % 3], rng, index % 2 == 1))
    print("Planted mistakes:", mistakes)
