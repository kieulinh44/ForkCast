"""Isolated PDF parsing worker. Importing this module has no side effects.

Only text is parsed: no rendering, OCR, URL fetches, or PDF actions. Decoder
configuration targets pypdf 6.19.0; external JBIG2 decoding is disabled.
"""
from contextlib import contextmanager
import io
import json
import logging
from typing import cast
import sys

MAX_PDF_BYTES = 3 * 1024 * 1024
MAX_OUTPUT_BYTES = 250_000
MAX_TEXT = 60_000
MAX_STREAM_BYTES = 5 * 1024 * 1024
MAX_DECODE_BYTES = 10 * 1024 * 1024


class RejectedPDF(Exception):
    """A fixed protocol error code, never untrusted document content."""


def _apply_limits() -> None:
    """Set CPU and allocation limits in the child only, when supported.

    macOS RLIMIT_AS is unsafe for an already-mapped Python interpreter; DATA
    limits heap growth instead. It is not a hard RSS/mmap ceiling on macOS.
    Decoder budgets and the parent's wall-clock deadline apply on every OS.
    """
    try:
        import resource
    except ImportError:
        return
    limits = [(resource.RLIMIT_CPU, 3, 4)]
    memory = getattr(resource, "RLIMIT_AS" if sys.platform.startswith("linux") else "RLIMIT_DATA", None)
    if memory is not None:
        limits.append((memory, 256 * 1024 * 1024, 256 * 1024 * 1024))
    for kind, soft, hard in limits:
        try:
            _, previous_hard = resource.getrlimit(kind)
            if previous_hard != resource.RLIM_INFINITY:
                hard = min(hard, previous_hard)
            resource.setrlimit(kind, (min(soft, hard), hard))
        except (OSError, ValueError):
            # Some platforms expose a limit but cannot enforce it.
            continue


@contextmanager
def _decoded_budget():
    """Charge every stream read, including cached/repeated reads, conservatively.

    Patch only inside this single-use worker. The decode configuration prevents
    oversized expansion before this accounting; the accounting also covers
    unfiltered streams and prevents unlimited repeated XObject/stream work.
    """
    from pypdf.errors import LimitReachedError
    from pypdf.generic import ContentStream, DecodedStreamObject, EncodedStreamObject
    state = {"bytes": 0, "error": None}
    originals = []

    def bounded(original):
        def read(stream):
            try:
                data = original(stream)
                state["bytes"] += len(data)
                if len(data) > MAX_STREAM_BYTES or state["bytes"] > MAX_DECODE_BYTES:
                    raise RejectedPDF("processing_limit")
                return data
            except Exception as exc:
                state["error"] = "processing_limit" if isinstance(exc, (LimitReachedError, RejectedPDF, MemoryError)) else "malformed"
                raise
        return read

    try:
        for cls in (DecodedStreamObject, EncodedStreamObject, ContentStream):
            original = cls.get_data
            originals.append((cls, original))
            cls.get_data = bounded(original)
        yield state
    finally:
        for cls, original in originals:
            cls.get_data = original


class _Diagnostics(logging.Handler):
    """Record only the occurrence of a diagnostic, never its content."""
    failed = False

    def emit(self, record):
        # A nonzero first subsection is legal (e.g. linearized PDFs). pypdf
        # warns before validating any references; strict=True still raises on
        # actual object-ID mismatches. This exact advisory is not partial text.
        if (
            record.name == "pypdf._reader"
            and record.levelno == logging.WARNING
            and record.msg == "Xref table not zero-indexed. ID numbers for objects will be corrected."
            and not record.args
        ):
            return
        self.failed = True


@contextmanager
def _strict_diagnostics():
    logger = logging.getLogger("pypdf")
    previous = logger.handlers, logger.level, logger.propagate
    handler = _Diagnostics()
    logger.handlers = [handler]
    logger.setLevel(logging.WARNING)
    logger.propagate = False
    try:
        yield handler
    finally:
        logger.handlers, logger.level, logger.propagate = previous


def _process(content: bytes, *, inspect=False, page=None):
    paged = inspect or page is not None
    if len(content) > (10 * 1024 * 1024 if paged else MAX_PDF_BYTES):
        raise RejectedPDF("size")
    if not content.startswith(b"%PDF-"):
        raise RejectedPDF("malformed")
    from pypdf import Configuration, PdfReader, apply_configuration
    configuration = Configuration(
        maximum_declared_stream_length=MAX_STREAM_BYTES,
        array_based_stream_maximum_output_length=MAX_STREAM_BYTES,
        jbig2_maximum_output_length=MAX_STREAM_BYTES,
        lzw_maximum_output_length=MAX_STREAM_BYTES,
        run_length_maximum_output_length=MAX_STREAM_BYTES,
        zlib_maximum_output_length=MAX_STREAM_BYTES,
        zlib_maximum_recovery_input_length=MAX_STREAM_BYTES,
        flate_maximum_columns=10_000,
        flate_maximum_row_length=MAX_STREAM_BYTES,
        image_maximum_buffer_size=MAX_STREAM_BYTES,
        xmp_maximum_input_length=MAX_STREAM_BYTES,
        xmp_maximum_element_count=1_000,
        outline_maximum_entries=128,
        outline_maximum_depth=16,
        page_tree_maximum_entries=128,
        page_tree_maximum_depth=16,
        xform_maximum_invocations_per_extraction=128,
        jbig2dec_binary=None,
    )
    with apply_configuration(configuration), _decoded_budget() as budget, _strict_diagnostics() as diagnostics:
        reader = PdfReader(io.BytesIO(content), strict=True, root_object_recovery_limit=128)
        if reader.is_encrypted:
            raise RejectedPDF("encrypted")
        total = len(reader.pages)
        if not 1 <= total <= (30 if paged else 5):
            raise RejectedPDF("pages")
        if diagnostics.failed or budget["error"]:
            raise RejectedPDF(budget["error"] or "malformed")
        if inspect:
            return {"pages": total}
        if page is not None and not 1 <= page <= total:
            raise RejectedPDF("pages")
        texts = []
        length = 0
        selected = [reader.pages[page - 1]] if page is not None else reader.pages
        for selected_page in selected:
            text = selected_page.extract_text()
            # pypdf can catch errors from form XObjects: never accept partial text.
            if budget["error"]:
                raise RejectedPDF(budget["error"])
            if diagnostics.failed:
                raise RejectedPDF("malformed")
            length += len(text) + bool(texts)
            if length > MAX_TEXT:
                raise RejectedPDF("text_limit")
            texts.append(text)
        result = "\n".join(texts)
        if not result.strip():
            raise RejectedPDF("scanned")
        return result


def _encode_payload(payload: dict) -> bytes:
    try:
        output = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    except UnicodeError:
        return b'{"error":"malformed"}'
    if len(output) > MAX_OUTPUT_BYTES:
        return b'{"error":"output_limit"}'
    return output


def _extract(content: bytes) -> str:
    return cast(str, _process(content))


def main() -> None:
    import argparse

    def page_number(value):
        if not value.isascii() or not value.isdecimal() or len(value) > 2 or not 1 <= int(value) <= 30:
            raise argparse.ArgumentTypeError("page must be between 1 and 30")
        return int(value)

    class SafeArgumentParser(argparse.ArgumentParser):
        def error(self, message):
            self.exit(2, "pdf_worker: invalid arguments\n")

    parser = SafeArgumentParser(prog="pdf_worker", allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--inspect", action="store_true")
    modes.add_argument("--page", type=page_number)
    args = parser.parse_args()
    _apply_limits()
    try:
        from pypdf.errors import LimitReachedError
        try:
            paged = args.inspect or args.page is not None
            limit = 10 * 1024 * 1024 if paged else MAX_PDF_BYTES
            result = _process(sys.stdin.buffer.read(limit + 1), inspect=args.inspect, page=args.page)
            payload = cast(dict, result) if args.inspect else {"text": result}
        except (LimitReachedError, MemoryError):
            payload = {"error": "processing_limit"}
    except RejectedPDF as exc:
        payload = {"error": str(exc)}
    except Exception:
        payload = {"error": "malformed"}
    sys.stdout.buffer.write(_encode_payload(payload))


if __name__ == "__main__":
    main()
