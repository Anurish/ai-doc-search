"""Generate small synthetic browser upload fixtures."""

from pathlib import Path
from sys import argv

from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def main():
    directory = Path(argv[1])
    directory.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    page = writer.add_blank_page(300, 300)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 30 250 Td (WATERMARK-891 is a laboratory sample.) Tj ET")
    page.replace_contents(content)
    writer.write(directory / "sample.pdf")
    docx = Document()
    docx.add_heading("Maintenance", 1)
    docx.add_paragraph("Seal replacement requires a calibration pass.")
    table = docx.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Seal"
    table.cell(0, 1).text = "TR-19"
    docx.save(directory / "sample.docx")
    (directory / "sample.txt").write_text("ORIGAMI-517 is a paper inventory code.", encoding="utf-8")
    (directory / "sample.csv").write_text("code,stock\nMZ-812,37\n", encoding="utf-8")


if __name__ == "__main__":
    main()
