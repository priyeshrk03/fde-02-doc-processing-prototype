"""Turn an uploaded file into plain text (PDF text layer, plain text, optional OCR for images)."""

from __future__ import annotations

import io

from pypdf import PdfReader

TEXT_EXTS = {".txt", ".eml", ".md"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}


class UnsupportedDocument(Exception):
    """Raised when a file cannot be turned into text; message is safe to show to users."""

    def __init__(self, message: str, status_code: int = 415):
        super().__init__(message)
        self.status_code = status_code


def _ext(filename: str) -> str:
    return "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def ocr_available() -> bool:
    try:
        import PIL  # noqa: F401
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return True


def extract_text(filename: str, data: bytes) -> str:
    if not data:
        raise UnsupportedDocument("The uploaded file is empty", status_code=400)
    ext = _ext(filename)
    if data.startswith(b"%PDF") or ext == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:  # pypdf raises several error types
            raise UnsupportedDocument(f"Could not read PDF: {exc.__class__.__name__}", 422) from exc
        if not text.strip():
            raise UnsupportedDocument(
                "The PDF has no text layer (scanned image?). OCR for scanned PDFs is not implemented.", 422
            )
        return text
    if ext in TEXT_EXTS:
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data.decode("latin-1")
    if ext in IMAGE_EXTS:
        if not ocr_available():
            raise UnsupportedDocument(
                "Image upload needs OCR: install the optional 'pytesseract' and 'Pillow' packages and the "
                "tesseract binary. PDF and text files work without it."
            )
        import pytesseract
        from PIL import Image

        text = pytesseract.image_to_string(Image.open(io.BytesIO(data)))
        if not text.strip():
            raise UnsupportedDocument("OCR found no text in the image", 422)
        return text
    raise UnsupportedDocument(f"Unsupported file type '{ext or filename}'. Upload a PDF, .txt or image.")
