import asyncio
from io import BytesIO
from uuid import uuid4

import openpyxl
from docx import Document as DocxDocument
from pptx import Presentation

import pytest

from app.ingestion.parsers import (
    CsvParser,
    DocxParser,
    PresentationParser,
    SpreadsheetParser,
    get_parser,
)
from app.ingestion.queue import enqueue_document, dequeue_document, requeue_document


def test_document_parser_selection() -> None:
    assert get_parser("report.pdf").__class__.__name__ == "PdfParser"
    assert get_parser("report.docx").__class__.__name__ == "DocxParser"
    assert get_parser("report.csv").__class__.__name__ == "CsvParser"
    assert get_parser("report.xlsx").__class__.__name__ == "SpreadsheetParser"
    assert get_parser("report.pptx").__class__.__name__ == "PresentationParser"
    assert get_parser("report.exe").__class__.__name__ == "UnsupportedParser"


def test_csv_parser_extracts_content() -> None:
    items = CsvParser().parse("report.csv", "name,amount\nAcme,10\n".encode())

    assert len(items) == 1
    assert items[0].content_type == "table"
    assert "Acme" in items[0].content


def test_docx_parser_extracts_text_and_tables() -> None:
    output = BytesIO()
    document = DocxDocument()
    document.add_heading("Phase 5", level=1)
    document.add_paragraph("Parsed paragraph")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Name"
    table.rows[0].cells[1].text = "Value"
    document.save(output)

    items = DocxParser().parse("report.docx", output.getvalue())

    assert any(item.content == "Phase 5" and item.content_type == "heading" for item in items)
    assert any(item.content_type == "table" and "Name | Value" in item.content for item in items)


def test_xlsx_parser_extracts_worksheet_metadata() -> None:
    output = BytesIO()
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Financials"
    sheet.append(["Account", "Amount"])
    sheet.append(["Revenue", 125])
    workbook.save(output)

    items = SpreadsheetParser().parse("report.xlsx", output.getvalue())

    assert len(items) == 1
    assert items[0].section_name == "Financials"
    assert "Revenue | 125" in items[0].content


def test_pptx_parser_extracts_slide_numbers() -> None:
    output = BytesIO()
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Quarterly Review"
    slide.placeholders[1].text = "Revenue increased"
    presentation.save(output)

    items = PresentationParser().parse("report.pptx", output.getvalue())

    assert items
    assert items[0].page_number == 1
    assert "Quarterly Review" in items[0].content
    assert "Revenue increased" in items[0].content


def test_unsupported_file_parser_reports_explicit_error() -> None:
    try:
        get_parser("image.png").parse("image.png", b"png")
        raise AssertionError("Unsupported parser unexpectedly succeeded")
    except ValueError as exc:
        assert "Unsupported document type" in str(exc)


def test_redis_queue_enqueue_dequeue_and_retry(monkeypatch) -> None:
    from app.core.config import get_settings
    from app.ingestion.queue import get_queue_client

    queue = f"documind:test:documents:{uuid4().hex}"
    monkeypatch.setattr(get_settings(), "document_queue_name", queue)
    document_id = uuid4().hex
    try:
        enqueue_document(document_id)

        queued = dequeue_document(timeout_seconds=1)
        assert queued is not None
        assert queued["document_id"] == document_id
        assert queued["attempt"] == 1

        requeue_document(document_id, 2)
        retried = dequeue_document(timeout_seconds=1)
        assert retried is not None
        assert retried["document_id"] == document_id
        assert retried["attempt"] == 2
    finally:
        get_queue_client().delete(queue)


@pytest.mark.asyncio
async def test_worker_processes_multiple_documents_on_the_same_event_loop(monkeypatch) -> None:
    from app.ingestion import worker

    documents = [uuid4(), uuid4()]
    queued = iter({"document_id": str(document), "attempt": 1} for document in documents)
    loops = []
    processed = []

    def dequeue(timeout_seconds):
        job = next(queued, None)
        if job is None:
            raise asyncio.CancelledError
        return job

    async def start():
        loops.append(asyncio.get_running_loop())

    async def process(document_id, attempt):
        loops.append(asyncio.get_running_loop())
        processed.append((document_id, attempt))

    async def stop():
        loops.append(asyncio.get_running_loop())

    monkeypatch.setattr(worker, "init_database", start)
    monkeypatch.setattr(worker, "close_database", stop)
    monkeypatch.setattr(worker, "dequeue_document", dequeue)
    monkeypatch.setattr(worker, "process_document", process)

    with pytest.raises(asyncio.CancelledError):
        await worker._run_forever()

    assert processed == [(document, 1) for document in documents]
    assert len(loops) == 4
    assert all(loop is loops[0] for loop in loops)
