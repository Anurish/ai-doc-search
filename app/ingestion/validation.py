from io import BytesIO
from zipfile import BadZipFile, ZipFile

OOXML_MAIN_PARTS = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/workbook.xml",
    ".pptx": "ppt/presentation.xml",
}
MAX_ARCHIVE_ENTRIES = 10_000
MAX_EXPANDED_SIZE = 250 * 1024 * 1024
MAX_EXPANDED_ENTRY_SIZE = 100 * 1024 * 1024


def matches_document_format(extension: str, content: bytes) -> bool:
    if extension == ".pdf":
        return content.startswith(b"%PDF-") and b"%%EOF" in content[-1024:]
    if extension in {".csv", ".txt"}:
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            return False
        return b"\x00" not in content
    if extension not in OOXML_MAIN_PARTS or not content.startswith(b"PK\x03\x04"):
        return False
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ARCHIVE_ENTRIES:
                return False
            names = {entry.filename for entry in entries}
            return (
                len(names) == len(entries)
                and {"[Content_Types].xml", OOXML_MAIN_PARTS[extension]} <= names
                and all(
                    entry.file_size <= MAX_EXPANDED_ENTRY_SIZE and not entry.flag_bits & 1
                    for entry in entries
                )
                and sum(entry.file_size for entry in entries) <= MAX_EXPANDED_SIZE
            )
    except (BadZipFile, ValueError, NotImplementedError):
        return False
