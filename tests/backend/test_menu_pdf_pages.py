"""Public synthetic fixtures for bounded page-oriented PDF imports."""
import importlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from test_menu_pdf import menu_pdf, encrypted_pdf, compressed_pdf, broken_xform_pdf


def run_worker(content, *args):
    return subprocess.run(
        [sys.executable, "-m", "backend.pdf_worker", *args],
        input=content, capture_output=True, timeout=6, shell=False,
        cwd=Path(__file__).resolve().parents[2],
    )


@pytest.mark.parametrize("args", [
    ("--page", "0"), ("--page", "31"), ("--page", "-1"),
    ("--page", "1.5"), ("--page", "1", "--inspect"),
    ("--ins",), ("/private/menu.pdf",), ("--private-document-contents",),
])
def test_cli_rejects_invalid_arguments_without_echoing_them(args):
    result = run_worker(menu_pdf(), *args)
    assert result.returncode != 0
    assert b"private" not in result.stderr
    assert len(result.stderr) < 500
    assert result.stdout == b""


@pytest.mark.parametrize("pages", [6, 12, 30])
def test_real_worker_extracts_every_page_beyond_legacy_limit(pages):
    module = importlib.import_module("backend.menu_pdf")
    assert list(module.extract_pdf_pages(menu_pdf(pages=pages))) == [
        {"page": n, "total_pages": pages, "text": "Soup $12"}
        for n in range(1, pages + 1)
    ]


def mixed_pdf(texts):
    import io
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for text in texts:
        writer.append(PdfReader(io.BytesIO(menu_pdf(text))))
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_page_numbers_preserve_coverage_and_scanned_page_is_local_failure():
    module = importlib.import_module("backend.menu_pdf")
    records = list(module.extract_pdf_pages(mixed_pdf(["First $1", "", "Last $9"])))
    assert records[0] == {"page": 1, "total_pages": 3, "text": "First $1"}
    assert records[1]["page"] == 2
    assert records[1]["error"]["status"] == 422
    assert "photo" in records[1]["error"]["detail"]
    assert records[2] == {"page": 3, "total_pages": 3, "text": "Last $9"}


@pytest.mark.parametrize("factory,status,detail", [
    (lambda: menu_pdf(pages=31), 422, "30 pages"),
    (encrypted_pdf, 422, "Encrypted"),
    (lambda: b"%PDF-1.4 private malformed data", 422, "malformed"),
    (lambda: b"not pdf", 422, "PDF document"),
    (lambda: b"%PDF-" + b"x" * (10 * 1024 * 1024), 413, "10 MiB"),
])
def test_metadata_failure_rejects_whole_document(factory, status, detail):
    module = importlib.import_module("backend.menu_pdf")
    with pytest.raises(HTTPException) as error:
        next(module.extract_pdf_pages(factory()))
    assert error.value.status_code == status
    assert detail in error.value.detail
    assert "private" not in error.value.detail


def test_new_byte_limit_does_not_change_legacy_limit():
    module = importlib.import_module("backend.menu_pdf")
    content = menu_pdf()
    content += b" " * (10 * 1024 * 1024 - len(content))
    assert list(module.extract_pdf_pages(content)) == [{"page": 1, "total_pages": 1, "text": "Soup $12"}]
    with pytest.raises(HTTPException) as error:
        module.extract_pdf(content)
    assert error.value.status_code == 413
    assert "3 MiB" in error.value.detail
    assert json.loads(run_worker(content + b" ", "--inspect").stdout) == {"error": "size"}
    assert json.loads(run_worker(content + b" ", "--page", "1").stdout) == {"error": "size"}


@pytest.mark.parametrize("factory,code", [
    (lambda: menu_pdf("x" * 60001), "text_limit"),
    (lambda: compressed_pdf(5 * 1024 * 1024 + 1), "processing_limit"),
    (broken_xform_pdf, "malformed"),
])
def test_page_limits_and_diagnostics_are_not_silently_truncated(factory, code):
    content = factory()
    inspected = run_worker(content, "--inspect")
    assert json.loads(inspected.stdout) == {"pages": 1}
    assert inspected.stderr == b""
    extracted = run_worker(content, "--page", "1")
    assert json.loads(extracted.stdout) == {"error": code}
    assert extracted.stderr == b""
    module = importlib.import_module("backend.menu_pdf")
    records = list(module.extract_pdf_pages(content))
    assert records[0]["error"]["status"] == 422
    assert "text" not in records[0]


def test_page_worker_has_fresh_budgets_not_legacy_aggregate_limits():
    module = importlib.import_module("backend.menu_pdf")
    records = list(module.extract_pdf_pages(compressed_pdf(4 * 1024 * 1024, pages=3)))
    assert [r["text"] for r in records] == ["Soup $12"] * 3
    records = list(module.extract_pdf_pages(menu_pdf("x" * 60000, pages=6)))
    assert [len(r["text"]) for r in records] == [60000] * 6


def test_new_worker_cli_inspect_and_page_are_one_based():
    content = mixed_pdf(["First", "Second"])
    assert json.loads(run_worker(content, "--inspect").stdout) == {"pages": 2}
    assert json.loads(run_worker(content, "--page", "2").stdout) == {"text": "Second"}
    assert json.loads(run_worker(content, "--page", "3").stdout) == {"error": "pages"}


def test_cancellation_before_inspection_starts_no_process(monkeypatch):
    module = importlib.import_module("backend.menu_pdf")
    def unexpected(*args, **kwargs):
        pytest.fail("cancelled import started a process")
    monkeypatch.setattr(module.subprocess, "run", unexpected)
    assert list(module.extract_pdf_pages(menu_pdf(), cancelled=lambda: True)) == []


@pytest.mark.parametrize("cancel_at", ["inspect", "page", "yield"])
def test_cancellation_checked_between_processes_and_after_each_page(monkeypatch, cancel_at):
    module = importlib.import_module("backend.menu_pdf")
    calls = []
    cancelled = False
    def run(args, **kwargs):
        nonlocal cancelled
        calls.append(args[3:])
        if args[-1] == "--inspect":
            cancelled = cancel_at == "inspect"
            payload = {"pages": 3}
        else:
            cancelled = cancel_at == "page"
            payload = {"text": "Soup"}
        return SimpleNamespace(returncode=0, stdout=json.dumps(payload).encode(), stderr=b"")
    monkeypatch.setattr(module.subprocess, "run", run)
    iterator = module.extract_pdf_pages(menu_pdf(), cancelled=lambda: cancelled)
    if cancel_at == "yield":
        assert next(iterator) == {"page": 1, "total_pages": 3, "text": "Soup"}
        cancelled = True
    assert list(iterator) == []
    expected = [["--inspect"]] if cancel_at == "inspect" else [["--inspect"], ["--page", "1"]]
    assert calls == expected


@pytest.mark.parametrize("failure,status", [
    (subprocess.TimeoutExpired("worker", 6, stderr=b"private"), 504),
    (OSError("private"), 422),
    (SimpleNamespace(returncode=-24, stdout=b"", stderr=b"private"), 504),
    (SimpleNamespace(returncode=1, stdout=b"", stderr=b"private"), 422),
    (SimpleNamespace(returncode=0, stdout=b"x" * 250001, stderr=b"private"), 422),
    (SimpleNamespace(returncode=0, stdout=b'{"text":42}', stderr=b"private"), 422),
    (SimpleNamespace(returncode=0, stdout=b'{"error":{"private":1}}', stderr=b"private"), 422),
])
def test_page_process_failures_are_local_sanitized_and_release_slots(monkeypatch, failure, status):
    module = importlib.import_module("backend.menu_pdf")
    calls = []
    def run(args, **kwargs):
        calls.append(args[3:])
        assert args[:3] == [sys.executable, "-m", "backend.pdf_worker"]
        assert kwargs["timeout"] == 6
        assert kwargs["shell"] is False
        assert kwargs["capture_output"] is True
        assert kwargs["cwd"] == Path(module.__file__).resolve().parent.parent
        if args[-1] == "--inspect":
            return SimpleNamespace(returncode=0, stdout=b'{"pages":3}', stderr=b"")
        if args[-1] == "2":
            if isinstance(failure, Exception):
                raise failure
            return failure
        return SimpleNamespace(returncode=0, stdout=b'{"text":"Soup"}', stderr=b"")
    monkeypatch.setattr(module.subprocess, "run", run)
    for _ in range(3):
        records = list(module.extract_pdf_pages(menu_pdf()))
        assert records[0]["text"] == records[2]["text"] == "Soup"
        assert records[1]["error"]["status"] == status
        assert "private" not in records[1]["error"]["detail"]
    assert len(calls) == 12


@pytest.mark.parametrize("metadata", [
    {"pages": True}, {"pages": 0}, {"pages": 31}, {"pages": "2"},
    {"pages": 2, "text": "private"}, [], {"error": "private"},
])
def test_invalid_metadata_protocol_is_rejected_without_page_calls(monkeypatch, metadata):
    module = importlib.import_module("backend.menu_pdf")
    calls = []
    def run(args, **kwargs):
        calls.append(args[3:])
        return SimpleNamespace(returncode=0, stdout=json.dumps(metadata).encode(), stderr=b"private")
    monkeypatch.setattr(module.subprocess, "run", run)
    with pytest.raises(HTTPException) as error:
        list(module.extract_pdf_pages(menu_pdf()))
    assert error.value.status_code == 422
    assert "private" not in error.value.detail
    assert calls == [["--inspect"]]


def test_new_and_legacy_modes_share_slots_and_never_hold_slot_across_yield():
    module = importlib.import_module("backend.menu_pdf")
    assert module._WORKER_SLOTS.acquire(blocking=False)
    assert module._WORKER_SLOTS.acquire(blocking=False)
    try:
        for extract in [module.extract_pdf, lambda content: list(module.extract_pdf_pages(content))]:
            with pytest.raises(HTTPException) as error:
                extract(menu_pdf())
            assert error.value.status_code == 429
    finally:
        module._WORKER_SLOTS.release()
        module._WORKER_SLOTS.release()
    iterator = module.extract_pdf_pages(menu_pdf(pages=2))
    assert next(iterator)["page"] == 1
    assert module._WORKER_SLOTS.acquire(blocking=False)
    assert module._WORKER_SLOTS.acquire(blocking=False)
    module._WORKER_SLOTS.release()
    module._WORKER_SLOTS.release()
    iterator.close()


def test_worker_import_has_no_resource_or_process_side_effects(monkeypatch):
    import resource
    worker = importlib.import_module("backend.pdf_worker")
    def unexpected(*args, **kwargs):
        pytest.fail("worker import performed an action")
    monkeypatch.setattr(resource, "setrlimit", unexpected)
    monkeypatch.setattr(subprocess, "run", unexpected)
    importlib.reload(worker)
