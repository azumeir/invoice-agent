# Dependencies

from pathlib import Path

import httpx
import ollama
import uvicorn
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .pipeline import process, to_csv

# Settings

MAX_FILES = 20
MAX_BYTES = 10 * 1024 * 1024
PAGE = Path(__file__).parent / "static" / "index.html"

app = FastAPI(title="Invoice Agent")

# Routes


@app.get("/")
def home() -> FileResponse:
    return FileResponse(PAGE)


@app.post("/check")
def check(files: list[UploadFile]) -> dict:
    if len(files) > MAX_FILES:
        raise HTTPException(413, f"Upload up to {MAX_FILES} files at a time.")
    documents = []
    for file in files:
        content = file.file.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise HTTPException(413, f"{file.filename} is larger than 10 MB.")
        documents.append((file.filename or "document.pdf", content))
    try:
        rows = process(documents)
    except (ConnectionError, httpx.HTTPError, ollama.ResponseError) as error:
        raise HTTPException(503, "The local model is not available. Start Ollama and check the model is installed.") from error
    return {"rows": [vars(row) for row in rows], "csv": to_csv(rows)}


# Command

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8020)
