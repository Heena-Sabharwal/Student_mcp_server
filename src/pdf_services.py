
import re
import sqlite3
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image
from pypdf import PdfReader

from src.study_services import DB_PATH


pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STUDY_ROOT = PROJECT_ROOT / "study_materials"
INBOX_DIR = STUDY_ROOT / "inbox"
PDF_DIR = STUDY_ROOT / "pdfs"
NOTES_DIR = STUDY_ROOT / "notes"

for folder in (INBOX_DIR, PDF_DIR, NOTES_DIR):
    folder.mkdir(parents=True, exist_ok=True)



def extract_pdf_text(pdf_path: str | Path) -> str:
    """Extract PDF text and use OCR for scanned pages."""
    import pymupdf
    import pytesseract
    from PIL import Image

    pytesseract.pytesseract.tesseract_cmd = (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    )

    reader = PdfReader(str(pdf_path))
    extracted_pages = [
        page.extract_text() or ""
        for page in reader.pages
    ]

    doc = pymupdf.open(str(pdf_path))

    try:
        for index, page in enumerate(doc):
            current_text = extracted_pages[index].strip()

            # Keep selectable text; OCR pages with little text.
            if len(current_text) >= 40:
                continue

            pix = page.get_pixmap(
                matrix=pymupdf.Matrix(2, 2),
                alpha=False,
            )
            image = Image.frombytes(
                "RGB",
                [pix.width, pix.height],
                pix.samples,
            )

            ocr_text = pytesseract.image_to_string(
                image,
                lang="eng",
            ).strip()

            if len(ocr_text) > len(current_text):
                extracted_pages[index] = ocr_text
    finally:
        doc.close()

    text = "\n\n".join(extracted_pages).strip()

    if not text:
        raise ValueError(
            "No text could be extracted. The PDF may be blank, "
            "or OCR may need a different language."
        )

    return text



def register_study_file(
    student_id: int,
    title: str,
    file_path: str | Path,
    file_type: str,
    subject_id: int | None = None,
) -> int:
    path = Path(file_path).resolve()

    if not path.is_file():
        raise FileNotFoundError(
            f"Study file does not exist: {path}"
        )

    with sqlite3.connect(DB_PATH) as connection:
        student = connection.execute(
            "SELECT id FROM students WHERE id = ?",
            (student_id,),
        ).fetchone()

        if student is None:
            raise ValueError(
                f"Student ID {student_id} does not exist."
            )

        if subject_id is not None:
            subject = connection.execute(
                "SELECT id FROM subjects WHERE id = ?",
                (subject_id,),
            ).fetchone()

            if subject is None:
                raise ValueError(
                    f"Subject ID {subject_id} does not exist."
                )

        cursor = connection.execute(
            """
            INSERT INTO study_files
                (student_id, title, file_path, file_type, subject_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                student_id,
                title,
                str(path),
                file_type,
                subject_id,
            ),
        )

        return int(cursor.lastrowid)


def safe_filename(filename: str) -> str:
    name = Path(filename).name
    name = re.sub(r"[^\w.\- ]+", "_", name).strip(" .")

    if not name:
        name = "study_material.pdf"

    return name
