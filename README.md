# Invoice Agent

Checks supplier invoices against purchase orders. You give it the PDFs, it reads them, and each invoice comes back as approved or needs review, with the reason.

I built it because matching invoices by hand is slow and it is easy to miss a wrong price or an invoice sent twice.

Everything runs on your own computer. The PDFs are read by Qwen3-VL 8B through Ollama, so nothing is uploaded and there is no API key.

## What it catches

- Price or quantity different from the order
- Item that was never ordered
- Same invoice sent twice
- Total that does not add up
- Wrong supplier, or no matching order

Anything it cannot read goes to review too.

## Setup

You need Python 3.11 and [Ollama](https://ollama.com). I run it on an RTX 4070, where the model uses about 7 GB of graphics memory.

```
ollama pull qwen3-vl:8b-instruct
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Use

Start the page, then open http://localhost:8020 and add the files in `samples`:

```
python -m invoice_agent.app
```

Or check a folder and write a spreadsheet:

```
python -m invoice_agent samples results.csv
```

## Results

I tested it on 40 invoices and 39 orders in three layouts I had not used while building it. Half were made to look like bad scans: low resolution, tilted and faded.

| | Result |
|---|---|
| Fields read correctly, normal PDFs | 618 of 618 |
| Fields read correctly, bad scans | 503 of 525 |
| Invoices with a mistake sent to review | 13 of 13 |
| Correct invoices approved without a person | 20 of 27 |

The other 7 correct invoices went to review because a digit or letter was misread on a bad scan. It takes about 8 seconds per document.

When the numbers on a page do not add up, it reads the page again at a higher resolution. That approved 20 correct invoices instead of 18, compared with a plain prompt and one reading.

To run the test yourself:

```
python -m scripts.evaluate --count 40 --seed 500 --layouts unseen
python -m unittest
```

## Limits

- The test documents are generated, not real supplier invoices.
- It only remembers duplicates within one batch.
- One currency, and up to 5 pages per PDF.
- It has no login, so it only listens on your own computer.
