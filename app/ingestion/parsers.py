from abc import ABC, abstractmethod
from io import BytesIO
from pathlib import PurePosixPath

import openpyxl
from docx import Document as DocxDocument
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
        for paragraph in document.paragraphs:
            text = paragraph.text.strip()
            if text:
                items.append(
                    ParsedItem(
                        text,
                        "heading" if paragraph.style.name.startswith("Heading") else "text",
                        section_name=paragraph.style.name,
                    )
                )
        for table_index, table in enumerate(document.tables):
            rows = [
                " | ".join(cell.text.strip().replace("|", "\\|") for cell in row.cells)
                for row in table.rows
            ]
            items.append(
                ParsedItem(
                    "\n".join(rows),
                    "table",
                    section_name=f"Table {table_index + 1}",
                )
            )
        return items


class CsvParser(DocumentParser):
    def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
        del filename
        text = content.decode("utf-8-sig")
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
    if suffix == ".csv":
        return CsvParser()
    if suffix in {".xlsx", ".xls"}:
        return SpreadsheetParser()
    if suffix == ".pptx":
        return PresentationParser()
    return UnsupportedParser()
