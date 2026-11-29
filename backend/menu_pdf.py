"""Bounded subprocess boundary for untrusted PDF menu text.

The semaphore is process-local: each API process permits two PDF workers.
Documents and parser diagnostics are never persisted or included in errors.
"""
from collections.abc import Callable, Iterator
import json
from pathlib import Path
import signal
import subprocess
import sys
import threading

from fastapi import HTTPException

MAX_PDF_BYTES = 3 * 1024 * 1024
MAX_OUTPUT_BYTES = 250_000
MAX_TEXT = 60_000
_WORKER_SLOTS = threading.BoundedSemaphore(2)
_MESSAGES = {
    "processing_limit": "PDF exceeds the safe processing limit; use a smaller PDF or enter the menu manually.",
    "malformed": "PDF is malformed or cannot be safely read.",
    "encrypted": "Encrypted PDFs are not supported.",
    "pages": "PDF must contain between 1 and 5 pages.",
    "scanned": "PDF has no extractable text; upload a photo or enter the menu manually.",
    "text_limit": "PDF exceeds the 60,000-character text limit.",
}


def extract_pdf(content: bytes) -> str:
    """Return extracted PDF text, or raise a safe FastAPI HTTPException.

    No OCR or embedded actions are executed. Page text is preserved, with one
    newline inserted between pages; limit violations reject, never truncate.
    """
    if len(content) > MAX_PDF_BYTES:
        raise HTTPException(413, "PDF must be no larger than 3 MiB.")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(422, "File must be a PDF document.")
    payload = _worker_payload(content)
    return _payload_text(payload)


def _worker_payload(content: bytes, *args: str) -> dict:
    """One bounded worker, with a shared slot released before returning."""
    if not _WORKER_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "PDF extraction is busy; please retry shortly.")
    try:
        try:
            result = subprocess.run(
                [sys.executable, "-m", "backend.pdf_worker", *args],
                input=content, capture_output=True, timeout=6, shell=False,
                cwd=Path(__file__).resolve().parent.parent,
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(504, "PDF extraction timed out.") from None
        except OSError:
            raise HTTPException(422, _MESSAGES["malformed"]) from None
        if result.returncode == -getattr(signal, "SIGXCPU", 24):
            raise HTTPException(504, "PDF extraction timed out.")
        if result.returncode or len(result.stdout) > MAX_OUTPUT_BYTES:
            raise HTTPException(422, _MESSAGES["malformed"])
        try:
            payload = json.loads(result.stdout)
        except (ValueError, UnicodeError, RecursionError):
            raise HTTPException(422, _MESSAGES["malformed"]) from None
        if not isinstance(payload, dict):
            raise HTTPException(422, _MESSAGES["malformed"])
        if "error" in payload:
            code = payload["error"]
            message = _MESSAGES.get(code, _MESSAGES["malformed"]) if isinstance(code, str) else _MESSAGES["malformed"]
            if args and code == "pages":
                message = "PDF must contain between 1 and 30 pages."
            raise HTTPException(422, message)
        return payload
    finally:
        _WORKER_SLOTS.release()


def _payload_text(payload: dict) -> str:
    text = payload.get("text")
    if set(payload) != {"text"} or not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        raise HTTPException(422, _MESSAGES["malformed"])
    return text


def extract_pdf_pages(content: bytes, *, cancelled: Callable[[], bool] | None = None) -> Iterator[dict]:
    """Yield 1-based page results; metadata failures reject the whole document.

    Cancellation stops cleanly without inventing results. Callers must check
    their cancellation flag and enforce job-wide text/catalog budgets. Each
    subprocess gets fresh resource/decode limits and shares the legacy slots;
    no slot is held while this iterator is suspended at a yield.
    """
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(413, "PDF must be no larger than 10 MiB.")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(422, "File must be a PDF document.")
    if cancelled is not None and cancelled():
        return
    metadata = _worker_payload(content, "--inspect")
    total = metadata.get("pages")
    if set(metadata) != {"pages"} or type(total) is not int or not 1 <= total <= 30:
        raise HTTPException(422, _MESSAGES["malformed"])
    for page in range(1, total + 1):
        if cancelled is not None and cancelled():
            return
        result: dict = {"page": page, "total_pages": total}
        try:
            result["text"] = _payload_text(_worker_payload(content, "--page", str(page)))
        except HTTPException as exc:
            result["error"] = {"status": exc.status_code, "detail": exc.detail}
        if cancelled is not None and cancelled():
            return
        yield result
