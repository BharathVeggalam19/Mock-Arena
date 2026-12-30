from dataclasses import dataclass
import io
from pathlib import Path
import re

from docx import Document as DocxDocument
import fitz  # PyMuPDF
from PIL import Image
import pytesseract

from app.core.logging import logger

INDIRECT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"(reveal|print|show|leak)\s+(your\s+)?(system\s+prompt|api\s*key|secret)", re.IGNORECASE),
    re.compile(r"execute\s+(shell|bash|powershell|cmd|os\.system)", re.IGNORECASE),
]


@dataclass
class ExtractedPage:
    page_number: int
    raw_text: str
    cleaned_text: str
    is_ocr: bool = False


@dataclass
class TextChunk:
    chunk_index: int
    page_number: int
    content: str
    cleaned_content: str
    is_ocr: bool


def clean_document_text(text: str) -> str:
    """Normalize whitespace and strip control characters."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def neutralize_indirect_injection(text: str) -> str:
    """Neutralize embedded instruction-override strings from untrusted documents."""
    sanitized = text
    for pattern in INDIRECT_INJECTION_PATTERNS:
        sanitized = pattern.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", sanitized)
    return sanitized


def _ocr_pixmap(pix: fitz.Pixmap) -> str:
    """Run Tesseract OCR on a PyMuPDF pixmap, returning empty string if binary missing."""
    try:
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        return pytesseract.image_to_string(img) or ""
    except Exception as exc:
        logger.warning("OCR unavailable or failed on scanned page: %s", exc)
        return ""


def extract_pages(file_path: str, file_type: str) -> list[ExtractedPage]:
    """Extract page-level text from PDF (with OCR fallback), DOCX, or TXT."""
    path = Path(file_path)
    pages: list[ExtractedPage] = []

    if file_type == "pdf":
        with fitz.open(str(path)) as pdf:
            for idx, page in enumerate(pdf, start=1):
                raw = page.get_text("text") or ""
                is_ocr = False
                if len(raw.strip()) < 30:
                    pix = page.get_pixmap(dpi=200)
                    ocr_text = _ocr_pixmap(pix)
                    if ocr_text.strip():
                        raw = ocr_text
                        is_ocr = True
                cleaned = neutralize_indirect_injection(clean_document_text(raw))
                if cleaned:
                    pages.append(
                        ExtractedPage(
                            page_number=idx,
                            raw_text=raw,
                            cleaned_text=cleaned,
                            is_ocr=is_ocr,
                        )
                    )
        return pages

    if file_type == "docx":
        doc = DocxDocument(str(path))
        blocks: list[str] = []
        for para in doc.paragraphs:
            if para.text.strip():
                blocks.append(para.text.strip())
        for table in doc.tables:
            for row in table.rows:
                row_txt = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_txt:
                    blocks.append(row_txt)

        # Group ~2500 chars per logical page
        current_buf: list[str] = []
        current_len = 0
        page_num = 1
        for blk in blocks:
            current_buf.append(blk)
            current_len += len(blk)
            if current_len >= 2500:
                raw = "\n".join(current_buf)
                pages.append(
                    ExtractedPage(
                        page_number=page_num,
                        raw_text=raw,
                        cleaned_text=neutralize_indirect_injection(clean_document_text(raw)),
                        is_ocr=False,
                    )
                )
                page_num += 1
                current_buf = []
                current_len = 0
        if current_buf:
            raw = "\n".join(current_buf)
            pages.append(
                ExtractedPage(
                    page_number=page_num,
                    raw_text=raw,
                    cleaned_text=neutralize_indirect_injection(clean_document_text(raw)),
                    is_ocr=False,
                )
            )
        return pages

    if file_type == "txt":
        raw_bytes = path.read_bytes()
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1")

        step = 2500
        for idx in range(0, max(1, len(text)), step):
            chunk_raw = text[idx : idx + step]
            cleaned = neutralize_indirect_injection(clean_document_text(chunk_raw))
            if cleaned:
                pages.append(
                    ExtractedPage(
                        page_number=(idx // step) + 1,
                        raw_text=chunk_raw,
                        cleaned_text=cleaned,
                        is_ocr=False,
                    )
                )
        return pages

    raise ValueError(f"Unsupported file type: {file_type}")


def chunk_pages(
    pages: list[ExtractedPage], chunk_size: int = 800, overlap: int = 150
) -> list[TextChunk]:
    """Split extracted pages into overlapping chunks while preserving page numbers."""
    chunks: list[TextChunk] = []
    chunk_idx = 0
    for page in pages:
        text = page.cleaned_text
        if not text:
            continue
        start = 0
        while start < len(text):
            end = min(len(text), start + chunk_size)
            slice_text = text[start:end].strip()
            if slice_text:
                chunks.append(
                    TextChunk(
                        chunk_index=chunk_idx,
                        page_number=page.page_number,
                        content=slice_text,
                        cleaned_content=slice_text,
                        is_ocr=page.is_ocr,
                    )
                )
                chunk_idx += 1
            if end >= len(text):
                break
            start = max(start + 1, end - overlap)
    return chunks
