# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/services/documents.py
# Repris tel quel (seul cet en-tête d'attribution est ajouté).
import io
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import PureWindowsPath

from pypdf import PdfReader


MAX_BYTES = 5 * 1024 * 1024
MAX_TEXT = 300_000
MAX_PAGES = 150


class DocumentError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.status = status


def validate_file(name: str, data: bytes) -> str:
    name = unicodedata.normalize("NFC", name)
    if len(data) > MAX_BYTES:
        raise DocumentError("fileTooLarge", 413)
    if (not name or len(name) > 150 or name != name.strip() or ".." in name or
            name.startswith(".") or re.search(r'[\\/:*?"<>|]', name) or
            any(unicodedata.category(c).startswith("C") for c in name) or
            (hasattr(os.path, "isreserved") and os.path.isreserved(name))):
        raise DocumentError("badFilename")
    if not data:
        raise DocumentError("emptyFile")
    ext = PureWindowsPath(name).suffix.lower()
    is_pdf = data.startswith(b"%PDF-")
    if ext not in {".pdf", ".txt"} or (ext == ".pdf") != is_pdf:
        raise DocumentError("badType", 415)
    return name


def extract(name: str, data: bytes) -> list[tuple[int | None, str]]:
    validate_file(name, data)
    if name.lower().endswith(".txt"):
        try:
            text = data.decode("utf-8-sig").strip()
        except UnicodeError as exc:
            raise DocumentError("badText") from exc
        if re.search(r"[\x00-\x08\x0b\x0e-\x1f]", text):
            raise DocumentError("badText")
        if not text:
            raise DocumentError("emptyFile")
        if len(text) > MAX_TEXT:
            raise DocumentError("tooLong")
        return [(None, text)]

    pages = []
    try:
        pdf = PdfReader(io.BytesIO(data))
        if pdf.is_encrypted:
            raise DocumentError("lockedPdf")
        if len(pdf.pages) > MAX_PAGES:
            raise DocumentError("tooLong")
        total = 0
        for number, page in enumerate(pdf.pages, 1):
            text = (page.extract_text() or "").strip()
            total += len(text)
            if total > MAX_TEXT:
                raise DocumentError("tooLong")
            if any(ch.isalnum() for ch in text):
                pages.append((number, text))
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError("badPdf") from exc
    if not pages:
        raise DocumentError("scannedPdf")
    return pages


@dataclass(frozen=True)
class Chunk:
    page: int | None
    text: str


def split_pages(pages, size: int, overlap: int) -> list[Chunk]:
    """Prefer complete sentences, never join pages or invent a TXT page."""
    chunks = []
    for page, raw in pages:
        text = re.sub(r"\s+", " ", raw).strip()
        start = 0
        while start < len(text):
            end = min(len(text), start + size)
            if end < len(text):
                low = start + size * 2 // 3
                boundary = text.rfind(". ", low, end)
                if boundary < low:
                    boundary = text.rfind(" ", low, end)
                if boundary >= low:
                    end = boundary + 1
            chunks.append(Chunk(page, text[start:end].strip()))
            if end == len(text):
                break
            start = end - overlap
            if overlap and text[start - 1] != " ":
                space = text.find(" ", start, start + overlap // 2)
                if space >= 0:
                    start = space + 1
    return chunks
