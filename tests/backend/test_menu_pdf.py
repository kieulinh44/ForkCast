"""Synthetic, public-data-only tests for isolated PDF menu extraction."""
import importlib
import json
import subprocess
import threading
from types import SimpleNamespace
import pytest
from fastapi import HTTPException


@pytest.mark.parametrize("content,status", [(b"not a PDF", 422), (b"%PDF-" + b"x" * (3 * 1024 * 1024), 413)])
def test_rejects_invalid_input_before_starting_worker(content, status, monkeypatch):
    module = importlib.import_module("backend.menu_pdf")
    def unexpected(*args, **kwargs):
        pytest.fail("invalid input must not start a process")
    monkeypatch.setattr(module.subprocess, "run", unexpected)
    with pytest.raises(HTTPException) as error:
        module.extract_pdf(content)
    assert error.value.status_code == status


def menu_pdf(text="Soup $12", pages=1):
    """Build a small valid PDF without a fixture or third-party writer."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    kids = []
    for _ in range(pages):
        page_id = len(objects) + 1
        kids.append(f"{page_id} 0 R")
        stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
        objects.extend([
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Resources << /Font << /F1 {page_id+2} 0 R >> >> /Contents {page_id+1} 0 R >>".encode(),
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ])
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {pages} >>".encode()
    result = b"%PDF-1.4\n"
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    start = len(result)
    result += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    result += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    return result + f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()


def test_extracts_menu_text_in_real_subprocess():
    module = importlib.import_module("backend.menu_pdf")
    assert module.extract_pdf(menu_pdf()) == "Soup $12"


def encrypted_pdf():
    import io
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(menu_pdf())))
    writer.encrypt("private")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.parametrize("factory,status,detail", [
    (lambda: b"%PDF-1.4\nsecret invalid document", 422, "malformed"),
    (lambda: menu_pdf(text=""), 422, "photo"),
    (encrypted_pdf, 422, "encrypted"),
    (lambda: menu_pdf(pages=6), 422, "5 pages"),
    (lambda: menu_pdf(text="x" * 60001), 422, "text limit"),
])
def test_rejects_unsupported_documents_in_real_worker(factory, status, detail):
    module = importlib.import_module("backend.menu_pdf")
    with pytest.raises(HTTPException) as error:
        module.extract_pdf(factory())
    assert error.value.status_code == status
    assert detail in error.value.detail.lower()
    assert "secret" not in error.value.detail


@pytest.mark.parametrize("failure,status", [
    (subprocess.TimeoutExpired("pdf_worker", 6, stderr=b"private"), 504),
    (OSError("private internal path"), 422),
    (SimpleNamespace(returncode=1, stdout=b"", stderr=b"private content"), 422),
    (SimpleNamespace(returncode=-24, stdout=b"", stderr=b"private content"), 504),
    (SimpleNamespace(returncode=0, stdout=b"not json", stderr=b"private content"), 422),
    (SimpleNamespace(returncode=0, stdout=b"x" * 250001, stderr=b""), 422),
    (SimpleNamespace(returncode=0, stdout=b'{"text":42}', stderr=b""), 422),
    (SimpleNamespace(returncode=0, stdout=json.dumps({"text": "x" * 60001}).encode(), stderr=b""), 422),
])
def test_worker_failures_are_safe_and_release_slot(failure, status, monkeypatch):
    module = importlib.import_module("backend.menu_pdf")
    original = module.subprocess.run
    def fail(*args, **kwargs):
        if isinstance(failure, Exception):
            raise failure
        return failure
    monkeypatch.setattr(module.subprocess, "run", fail)
    for _ in range(3):
        with pytest.raises(HTTPException) as error:
            module.extract_pdf(menu_pdf())
        assert error.value.status_code == status
        assert "private" not in error.value.detail
    monkeypatch.setattr(module.subprocess, "run", original)
    assert module.extract_pdf(menu_pdf()) == "Soup $12"


def test_only_two_workers_run_at_once(monkeypatch):
    module = importlib.import_module("backend.menu_pdf")
    entered = threading.Barrier(3)
    release = threading.Event()
    errors = []
    def blocked(*args, **kwargs):
        entered.wait(timeout=5)
        assert release.wait(timeout=5)
        return SimpleNamespace(returncode=0, stdout=b'{"text":"Soup $12"}', stderr=b"")
    monkeypatch.setattr(module.subprocess, "run", blocked)
    def extract():
        try:
            module.extract_pdf(menu_pdf())
        except BaseException as exc:
            errors.append(exc)
    threads = [threading.Thread(target=extract) for _ in range(2)]
    for thread in threads:
        thread.start()
    try:
        entered.wait(timeout=5)
        with pytest.raises(HTTPException) as error:
            module.extract_pdf(menu_pdf())
        assert error.value.status_code == 429
    finally:
        release.set()
        for thread in threads:
            thread.join(timeout=5)
    assert not errors


def compressed_pdf(padding_bytes, pages=1):
    import io
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(menu_pdf(pages=pages))))
    for page in writer.pages:
        stream = DecodedStreamObject()
        stream.set_data(b" " * padding_bytes + b"BT /F1 12 Tf 20 100 Td (Soup $12) Tj ET\n")
        page[NameObject("/Contents")] = writer._add_object(stream.flate_encode())
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.parametrize("padding,pages", [(5 * 1024 * 1024 + 1, 1), (4 * 1024 * 1024, 3)])
def test_decode_budgets_reject_compressed_expansion(padding, pages):
    module = importlib.import_module("backend.menu_pdf")
    content = compressed_pdf(padding, pages)
    assert len(content) < 100_000
    with pytest.raises(HTTPException) as error:
        module.extract_pdf(content)
    assert error.value.status_code == 422
    assert "processing limit" in error.value.detail.lower()


def test_worker_limits_use_safe_platform_specific_memory_limit(monkeypatch):
    worker = importlib.import_module("backend.pdf_worker")
    import resource
    calls = []
    monkeypatch.setattr(resource, "setrlimit", lambda key, value: calls.append((key, value)))
    monkeypatch.setattr(resource, "getrlimit", lambda key: (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
    for platform, memory_limit in [("linux", resource.RLIMIT_AS), ("darwin", resource.RLIMIT_DATA)]:
        calls.clear()
        monkeypatch.setattr(worker.sys, "platform", platform)
        worker._apply_limits()
        assert (resource.RLIMIT_CPU, (3, 4)) in calls
        assert (memory_limit, (256 * 1024 * 1024, 256 * 1024 * 1024)) in calls
        if platform == "darwin":
            assert not any(key == resource.RLIMIT_AS for key, _ in calls)


def run_worker(content):
    import sys
    from pathlib import Path
    return subprocess.run(
        [sys.executable, "-m", "backend.pdf_worker"], input=content,
        capture_output=True, timeout=6, cwd=Path(__file__).resolve().parents[2],
    )


def test_worker_itself_bounds_input():
    result = run_worker(menu_pdf() + b" " * (3 * 1024 * 1024))
    assert json.loads(result.stdout) == {"error": "size"}
    assert result.stderr == b""


def test_worker_output_is_byte_bounded_even_for_escaped_control_characters():
    worker = importlib.import_module("backend.pdf_worker")
    payload = worker._encode_payload({"text": "\x00" * 60000})
    assert len(payload) <= 250000
    assert json.loads(payload) == {"error": "output_limit"}
    assert json.loads(worker._encode_payload({"text": "Soup $12\n"})) == {"text": "Soup $12\n"}


def broken_xform_pdf():
    import io
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(menu_pdf())))
    page = writer.pages[0]
    stream = DecodedStreamObject()
    stream.set_data(page.get_contents().get_data() + b" /PrivateMissingObject Do")
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_worker_does_not_accept_partial_text_or_emit_document_diagnostics():
    result = run_worker(broken_xform_pdf())
    assert json.loads(result.stdout) == {"error": "malformed"}
    assert result.stderr == b""


@pytest.mark.parametrize("text,pages", [(" Soup $12 ", 5), ("x" * 60000, 1)])
def test_exact_limits_preserve_text_without_truncating(text, pages):
    module = importlib.import_module("backend.menu_pdf")
    assert module.extract_pdf(menu_pdf(text, pages)) == "\n".join([text] * pages)


def test_subprocess_contract_uses_no_shell(monkeypatch):
    module = importlib.import_module("backend.menu_pdf")
    import sys
    content = menu_pdf()
    def run(args, **kwargs):
        assert args == [sys.executable, "-m", "backend.pdf_worker"]
        assert kwargs["input"] == content
        assert kwargs["timeout"] == 6
        assert kwargs["capture_output"] is True
        assert kwargs["shell"] is False
        return SimpleNamespace(returncode=0, stdout=b'{"text":"Soup $12"}', stderr=b"")
    monkeypatch.setattr(module.subprocess, "run", run)
    assert module.extract_pdf(content) == "Soup $12"


def nonzero_xref_pdf():
    """Valid xref subsection omitting only the unreferenced free object 0."""
    content = menu_pdf(text="Soup $12 Fish $19", pages=2)
    prefix, xref = content.split(b"xref\n", 1)
    header, free_entry, remainder = xref.split(b"\n", 2)
    assert free_entry == b"0000000000 65535 f "
    first, size = map(int, header.split())
    assert first == 0
    return prefix + f"xref\n1 {size - 1}\n".encode() + remainder


def test_nonzero_xref_subsection_preserves_all_text_in_real_worker():
    import io
    from pypdf import PdfReader
    content = nonzero_xref_pdf()
    baseline = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(menu_pdf("Soup $12 Fish $19", 2)), strict=True).pages)
    module = importlib.import_module("backend.menu_pdf")
    assert module.extract_pdf(content) == baseline == "Soup $12 Fish $19\nSoup $12 Fish $19"


def test_nonzero_xref_still_rejects_actual_object_id_mismatch():
    module = importlib.import_module("backend.menu_pdf")
    content = nonzero_xref_pdf().replace(b"1 0 obj\n", b"9 0 obj\n", 1)
    with pytest.raises(HTTPException) as error:
        module.extract_pdf(content)
    assert error.value.status_code == 422
