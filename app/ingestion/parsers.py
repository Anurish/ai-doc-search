import csv
from abc import ABC, abstractmethod
from io import BytesIO, StringIO
from pathlib import PurePosixPath

import openpyxl
from docx import Document as DocxDocument
from docx.table import Table
from pptx import Presentation
from pypdf import PdfReader


class ParsedItem:
    def __init__(
        self,
        content: str,
        content_type: str,
        page_number: int | None = None,
        section_name: str | None = None,
    ) -> None:
        self.content = content
        self.content_type = content_type
        self.page_number = page_number
        self.section_name = section_name


class DocumentParser(ABC):
    @abstractmethod
    def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
        raise NotImplementedError


class PdfParser(DocumentParser):
    def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
        del filename
        items = []
        reader = PdfReader(BytesIO(content))
        for page_number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                items.append(ParsedItem(text.strip(), "text", page_number=page_number))
        return items


class DocxParser(DocumentParser):
    def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
        del filename
        document = DocxDocument(BytesIO(content))
        items = []
        heading = None
        paragraphs: list[str] = []
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                if paragraphs:
                    items.append(ParsedItem("\n\n".join(paragraphs), "text", section_name=heading))
                    paragraphs.clear()
                rows = [
                    " | ".join(cell.text.strip().replace("|", "\\|") for cell in row.cells)
                    for row in block.rows
                ]
                if any(cell.text.strip() for row in block.rows for cell in row.cells):
                    items.append(ParsedItem("\n".join(rows), "table", section_name=heading))
                continue
            text = block.text.strip()
            if text and block.style.name.startswith(("Heading", "Title")):
                if paragraphs:
                    items.append(ParsedItem("\n\n".join(paragraphs), "text", section_name=heading))
                paragraphs = [text]
                heading = text[:255]
            elif text:
                paragraphs.append(text)
        if paragraphs:
            items.append(ParsedItem("\n\n".join(paragraphs), "text", section_name=heading))
        return items


class TextParser(DocumentParser):
    def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
        del filename
        return [ParsedItem(content.decode("utf-8-sig"), "text")]



class CsvParser(DocumentParser):
    def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
        del filename
        text = content.decode("utf-8-sig")
        rows = list(csv.reader(StringIO(text, newline=""), strict=True))
        if not any(cell.strip() for row in rows for cell in row):
            return []
        return [ParsedItem(text, "table")]


class SpreadsheetParser(DocumentParser):
    def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
        del filename
        workbook = openpyxl.load_workbook(BytesIO(content), read_only=True, data_only=True)
        items = []
        for worksheet in workbook.worksheets:
            rows = []
            for row in worksheet.iter_rows(values_only=True):
                values = ["" if value is None else str(value) for value in row]
                if any(values):
                    rows.append(" | ".join(values).replace("\n", " "))
            if rows:
                items.append(
                    ParsedItem(
                        "\n".join(rows),
                        "table",
                        section_name=worksheet.title,
                    )
                )
        return items


class PresentationParser(DocumentParser):
    def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
        del filename
        presentation = Presentation(BytesIO(content))
        items = []
        for slide_number, slide in enumerate(presentation.slides, start=1):
            texts = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    text = shape.text.strip()
                    if text:
                        texts.append(text)
            if texts:
                items.append(
                    ParsedItem(
                        "\n".join(texts),
                        "text",
                        page_number=slide_number,
                        section_name=f"Slide {slide_number}",
                    )
                )
        return items


class UnsupportedParser(DocumentParser):
    def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
        del content
        raise ValueError(f"Unsupported document type: {PurePosixPath(filename).suffix.lower()}")


def get_parser(filename: str) -> DocumentParser:
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix == ".pdf":
        return PdfParser()
    if suffix == ".docx":
        return DocxParser()
    if suffix == ".txt":
        return TextParser()
    if suffix == ".csv":
        return CsvParser()
    if suffix in {".xlsx", ".xls"}:
        return SpreadsheetParser()
    if suffix == ".pptx":
        return PresentationParser()
    return UnsupportedParser()
