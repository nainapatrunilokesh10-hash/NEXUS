"""PDF validation, safe storage, text extraction, OCR fallback, and section identification.

Security note: All uploaded PDF bytes and extracted text are treated as untrusted data.
Embedded JavaScript, launch actions, and instructions inside documents are never executed.
"""

from dataclasses import dataclass
import hashlib
import importlib.util
import logging
from pathlib import Path
import re
import shutil
from typing import Dict, List, Sequence, Tuple
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationFailureError
from app.models.enums import ProcessingStatus
from app.models.paper import ExtractedSection, ResearchPaper

logger = logging.getLogger(__name__)

_PDF_MAGIC_PREFIX = b"%PDF-"
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
_YEAR_RE = re.compile(r"\b(19[89]\d|20[0-3]\d)\b")
_PDF_DATE_YEAR_RE = re.compile(r"^(?:D:)?(19[89]\d|20[0-3]\d)")

# Ordered regex rules mapping academic headings to canonical section names
_SECTION_PATTERNS: Sequence[Tuple[str, re.Pattern[str]]] = (
    ("abstract", re.compile(r"^(?:\d+\.?\s*)?abstract\b[:\s]*$", re.IGNORECASE)),
    (
        "introduction",
        re.compile(r"^(?:[IVX\d.]+\s+)?introduction\b[:\s]*$", re.IGNORECASE),
    ),
    (
        "related_work",
        re.compile(
            r"^(?:[IVX\d.]+\s+)?(?:related\s+work|literature\s+review|background|prior\s+work)\b[:\s]*$",
            re.IGNORECASE,
        ),
    ),
    (
        "methodology",
        re.compile(
            r"^(?:[IVX\d.]+\s+)?(?:method(?:ology|s)?|proposed\s+(?:method|approach|framework|model|system)|materials\s+and\s+methods|approach|architecture)\b[:\s]*$",
            re.IGNORECASE,
        ),
    ),
    (
        "experiments",
        re.compile(
            r"^(?:[IVX\d.]+\s+)?(?:experiment(?:s|al\s+(?:setup|design|evaluation|results))?|evaluation|implementation(?:\s+details)?|datasets?(?:\s+and\s+setup)?)\b[:\s]*$",
            re.IGNORECASE,
        ),
    ),
    (
        "results",
        re.compile(
            r"^(?:[IVX\d.]+\s+)?(?:results?(?:\s+and\s+discussion)?|findings|performance\s+analysis|empirical\s+results)\b[:\s]*$",
            re.IGNORECASE,
        ),
    ),
    (
        "discussion",
        re.compile(r"^(?:[IVX\d.]+\s+)?discussion\b[:\s]*$", re.IGNORECASE),
    ),
    (
        "limitations",
        re.compile(
            r"^(?:[IVX\d.]+\s+)?(?:limitations?(?:\s+and\s+threats\s+to\s+validity)?|threats\s+to\s+validity)\b[:\s]*$",
            re.IGNORECASE,
        ),
    ),
    (
        "future_work",
        re.compile(
            r"^(?:[IVX\d.]+\s+)?(?:future\s+(?:work|directions?|research)|open\s+problems?)\b[:\s]*$",
            re.IGNORECASE,
        ),
    ),
    (
        "conclusion",
        re.compile(
            r"^(?:[IVX\d.]+\s+)?(?:conclusions?(?:\s+and\s+future\s+work)?|summary\s+and\s+conclusion|concluding\s+remarks)\b[:\s]*$",
            re.IGNORECASE,
        ),
    ),
    (
        "references",
        re.compile(r"^(?:[IVX\d.]+\s+)?(?:references|bibliography)\b[:\s]*$", re.IGNORECASE),
    ),
)


@dataclass(frozen=True)
class PageText:
    """Cleaned text belonging to a single 1-indexed PDF page."""

    page_number: int
    text: str


@dataclass(frozen=True)
class SectionDraft:
    """Intermediate representation of an identified section before DB persistence."""

    section_name: str
    content: str
    page_start: int
    page_end: int
    sequence_index: int


@dataclass(frozen=True)
class ExtractionOutcome:
    """Structured result returned by PDF extraction and sectioning."""

    page_count: int
    is_scanned: bool
    ocr_applied: bool
    ocr_note: str | None
    title: str | None
    authors: List[str]
    publication_year: int | None
    abstract: str | None
    sections: List[SectionDraft]


def sanitize_filename(raw_name: str | None) -> str:
    """Strip directory components and unsafe characters from an uploaded filename."""
    if not raw_name:
        return "untitled.pdf"
    basename = Path(raw_name.replace("\\", "/")).name
    basename = _CONTROL_CHAR_RE.sub("", basename).strip()
    basename = _SAFE_FILENAME_RE.sub("_", basename)
    if not basename:
        basename = "untitled.pdf"
    if not basename.lower().endswith(".pdf"):
        basename = f"{basename}.pdf"
    return basename[:240]


def compute_sha256(content: bytes) -> str:
    """Return hex-encoded SHA-256 digest of raw file bytes."""
    return hashlib.sha256(content).hexdigest()


def validate_pdf_bytes(filename: str, content: bytes) -> None:
    """Validate uploaded PDF size, non-emptiness, extension, and %PDF- magic header."""
    settings = get_settings()
    if not content:
        raise ValidationFailureError(f"File '{filename}' is empty.")
    if len(content) > settings.max_upload_bytes:
        raise ValidationFailureError(
            f"File '{filename}' exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
            details={"max_bytes": settings.max_upload_bytes, "actual_bytes": len(content)},
        )
    if not filename.lower().endswith(".pdf"):
        raise ValidationFailureError(f"File '{filename}' must have a .pdf extension.")
    if not content.lstrip()[:16].startswith(_PDF_MAGIC_PREFIX):
        raise ValidationFailureError(
            f"File '{filename}' does not appear to be a valid PDF (missing %PDF- header)."
        )


def _resolve_safe_storage_path(storage_key: str) -> Path:
    """Resolve storage_key inside upload_path and block any path traversal attempt."""
    settings = get_settings()
    settings.ensure_directories()
    root = settings.upload_path.resolve()
    candidate = (root / storage_key).resolve()
    if root not in candidate.parents:
        raise ValidationFailureError("Invalid storage key path.")
    return candidate


def save_pdf_bytes(content: bytes) -> Tuple[str, Path]:
    """Persist validated PDF bytes under a random UUID storage key."""
    storage_key = f"{uuid.uuid4().hex}.pdf"
    destination = _resolve_safe_storage_path(storage_key)
    destination.write_bytes(content)
    return storage_key, destination


def remove_stored_pdf(storage_key: str) -> bool:
    """Delete a stored PDF safely if it exists on disk."""
    try:
        path = _resolve_safe_storage_path(storage_key)
    except ValidationFailureError:
        logger.warning("Refused unsafe storage key removal: %s", storage_key)
        return False
    if path.exists() and path.is_file():
        path.unlink()
        return True
    return False


def find_duplicate_paper(db: Session, user_id: int, sha256_hash: str) -> ResearchPaper | None:
    """Return an existing paper uploaded by the same user with identical SHA-256 hash."""
    stmt = select(ResearchPaper).where(
        ResearchPaper.user_id == user_id,
        ResearchPaper.sha256_hash == sha256_hash,
    )
    return db.execute(stmt).scalar_one_or_none()


def clean_extracted_text(raw_text: str) -> str:
    """Normalize line breaks, de-hyphenate wrapped words, and remove control characters."""
    if not raw_text:
        return ""
    text = _CONTROL_CHAR_RE.sub("", raw_text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Rejoin words split across lines with a trailing hyphen (e.g., "multi-\nmodal")
    text = re.sub(r"([A-Za-z])-\n([a-z])", r"\1\2", text)
    # Collapse excessive spaces/tabs within each line while keeping paragraph breaks
    cleaned_lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    collapsed = "\n".join(cleaned_lines)
    collapsed = re.sub(r"\n{3,}", "\n\n", collapsed)
    return collapsed.strip()


def _extract_with_pymupdf(file_path: Path) -> Tuple[List[PageText], Dict[str, str]]:
    """Extract per-page text and document metadata via PyMuPDF."""
    import fitz  # type: ignore[import-untyped]

    pages: List[PageText] = []
    metadata: Dict[str, str] = {}
    with fitz.open(str(file_path), filetype="pdf") as doc:
        if doc.is_encrypted:
            raise ValidationFailureError("PDF is password-protected or encrypted.")
        raw_meta = doc.metadata or {}
        metadata = {k: str(v).strip() for k, v in raw_meta.items() if v}
        for idx, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            pages.append(PageText(page_number=idx, text=text))
    return pages, metadata


def _extract_with_pdfplumber(file_path: Path) -> List[PageText]:
    """Fallback per-page extractor using pdfplumber."""
    import pdfplumber  # type: ignore[import-untyped]

    pages: List[PageText] = []
    with pdfplumber.open(str(file_path)) as pdf:
        for idx, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            pages.append(PageText(page_number=idx, text=text))
    return pages


def _ocr_available() -> bool:
    """Return True only when Tesseract binary, pytesseract, and pdf2image are installed."""
    return (
        bool(shutil.which("tesseract"))
        and importlib.util.find_spec("pytesseract") is not None
        and importlib.util.find_spec("pdf2image") is not None
    )


def _apply_ocr_to_pages(file_path: Path, target_pages: List[int]) -> Dict[int, str]:
    """Run optional OCR on scanned pages using pytesseract + pdf2image."""
    import pytesseract  # type: ignore[import-not-found]
    from pdf2image import convert_from_path  # type: ignore[import-not-found]

    recovered: Dict[int, str] = {}
    for page_num in target_pages:
        images = convert_from_path(
            str(file_path),
            dpi=200,
            first_page=page_num,
            last_page=page_num,
        )
        if images:
            recovered[page_num] = pytesseract.image_to_string(images[0]) or ""
    return recovered


def _match_section_heading(line: str) -> str | None:
    """Return canonical section name if line looks like a standalone academic heading."""
    candidate = line.strip()
    if not candidate or len(candidate) > 80:
        return None
    # Headings should not read like full sentences ending in a period
    if candidate.endswith(".") and len(candidate.split()) > 4:
        return None
    for canonical, pattern in _SECTION_PATTERNS:
        if pattern.match(candidate):
            return canonical
    return None


def _identify_sections(pages: List[PageText]) -> List[SectionDraft]:
    """Segment page-tagged text into ordered academic sections with page spans."""
    drafts: List[SectionDraft] = []
    current_name = "header"
    current_lines: List[str] = []
    current_start = pages[0].page_number if pages else 1
    current_end = current_start

    def flush() -> None:
        text = clean_extracted_text("\n".join(current_lines))
        if not text:
            return
        drafts.append(
            SectionDraft(
                section_name=current_name,
                content=text,
                page_start=current_start,
                page_end=current_end,
                sequence_index=len(drafts),
            )
        )

    for page in pages:
        for raw_line in page.text.splitlines():
            heading = _match_section_heading(raw_line)
            if heading is not None:
                flush()
                current_name = heading
                current_lines = []
                current_start = page.page_number
                current_end = page.page_number
                continue
            if raw_line.strip():
                if not current_lines:
                    current_start = page.page_number
                current_lines.append(raw_line)
                current_end = page.page_number
            else:
                if current_lines:
                    current_lines.append("")

    flush()
    if not drafts and pages:
        combined = clean_extracted_text("\n\n".join(p.text for p in pages))
        if combined:
            drafts.append(
                SectionDraft(
                    section_name="body",
                    content=combined,
                    page_start=pages[0].page_number,
                    page_end=pages[-1].page_number,
                    sequence_index=0,
                )
            )
    return drafts


def _extract_metadata(
    raw_meta: Dict[str, str],
    pages: List[PageText],
    sections: List[SectionDraft],
) -> Tuple[str | None, List[str], int | None, str | None]:
    """Derive basic bibliographic metadata conservatively without fabricating values."""
    title = raw_meta.get("title") or None
    if title and title.lower() in ("untitled", "document", "microsoft word"):
        title = None

    authors: List[str] = []
    raw_author = raw_meta.get("author", "")
    if raw_author:
        authors = [part.strip() for part in re.split(r"[;,]| and ", raw_author) if part.strip()]

    # Fall back to first non-empty meaningful line of header/page 1 for title
    if not title and pages:
        first_lines = [ln.strip() for ln in pages[0].text.splitlines() if ln.strip()]
        for line in first_lines[:5]:
            if _match_section_heading(line) is not None:
                break
            if 6 <= len(line) <= 220:
                title = line
                break

    year: int | None = None
    creation_date = raw_meta.get("creationDate", "")
    year_match = _PDF_DATE_YEAR_RE.match(creation_date.strip())
    if year_match:
        year = int(year_match.group(1))
    elif pages:
        header_sample = "\n".join(pages[0].text.splitlines()[:15])
        header_year = _YEAR_RE.search(header_sample)
        if header_year:
            year = int(header_year.group(1))

    abstract: str | None = None
    for sec in sections:
        if sec.section_name == "abstract":
            abstract = sec.content[:4000]
            break

    return title, authors[:20], year, abstract


def extract_pdf_content(file_path: Path) -> ExtractionOutcome:
    """Run full extraction, OCR fallback (if available), cleaning, and section detection."""
    settings = get_settings()
    raw_meta: Dict[str, str] = {}
    pages: List[PageText] = []

    try:
        pages, raw_meta = _extract_with_pymupdf(file_path)
    except ValidationFailureError:
        raise
    except Exception as exc:
        logger.warning("PyMuPDF extraction failed for '%s': %s. Trying pdfplumber.", file_path.name, exc)
        try:
            pages = _extract_with_pdfplumber(file_path)
        except Exception as fallback_exc:
            raise ValidationFailureError(
                "Could not parse PDF content; file may be corrupted or malformed."
            ) from fallback_exc

    if not pages:
        raise ValidationFailureError("PDF contains zero readable pages.")

    # Secondary pdfplumber pass if PyMuPDF yielded almost no text overall
    total_chars = sum(len(clean_extracted_text(p.text)) for p in pages)
    if total_chars < settings.MIN_TEXT_CHARS_PER_PAGE:
        try:
            plumber_pages = _extract_with_pdfplumber(file_path)
            plumber_chars = sum(len(clean_extracted_text(p.text)) for p in plumber_pages)
            if plumber_chars > total_chars:
                pages = plumber_pages
        except Exception as exc:
            logger.debug("pdfplumber fallback skipped for '%s': %s", file_path.name, exc)

    low_text_pages = [
        p.page_number
        for p in pages
        if len(clean_extracted_text(p.text)) < settings.MIN_TEXT_CHARS_PER_PAGE
    ]
    is_scanned = len(low_text_pages) > 0 and len(low_text_pages) >= max(1, len(pages) // 2)
    ocr_applied = False
    ocr_note: str | None = None

    if low_text_pages and settings.ENABLE_OCR_FALLBACK:
        if _ocr_available():
            try:
                ocr_texts = _apply_ocr_to_pages(file_path, low_text_pages)
                updated_pages: List[PageText] = []
                for p in pages:
                    ocr_text = ocr_texts.get(p.page_number, "")
                    if len(clean_extracted_text(ocr_text)) > len(clean_extracted_text(p.text)):
                        updated_pages.append(PageText(page_number=p.page_number, text=ocr_text))
                        ocr_applied = True
                    else:
                        updated_pages.append(p)
                pages = updated_pages
                if ocr_applied:
                    ocr_note = f"OCR applied to {len(ocr_texts)} low-text page(s)."
            except Exception as exc:
                logger.warning("OCR fallback failed for '%s': %s", file_path.name, exc)
                ocr_note = f"OCR fallback failed ({type(exc).__name__}); retained native text."
        elif is_scanned:
            ocr_note = (
                "Scanned/low-text PDF detected, but OCR dependencies (Tesseract, pytesseract, "
                "pdf2image) are not installed."
            )

    cleaned_pages = [PageText(page_number=p.page_number, text=clean_extracted_text(p.text)) for p in pages]
    sections = _identify_sections(cleaned_pages)
    title, authors, year, abstract = _extract_metadata(raw_meta, cleaned_pages, sections)

    return ExtractionOutcome(
        page_count=len(cleaned_pages),
        is_scanned=is_scanned,
        ocr_applied=ocr_applied,
        ocr_note=ocr_note,
        title=title,
        authors=authors,
        publication_year=year,
        abstract=abstract,
        sections=sections,
    )


def _set_status(
    db: Session,
    paper: ResearchPaper,
    status: ProcessingStatus,
    progress_pct: int,
    message: str,
    error_message: str | None = None,
) -> None:
    paper.status = status
    paper.progress_pct = progress_pct
    paper.status_message = message
    paper.error_message = error_message
    db.commit()


def process_paper_ingestion(db: Session, paper: ResearchPaper) -> ResearchPaper:
    """Execute validation -> extraction -> cleaning -> section persistence for a paper."""
    file_path = _resolve_safe_storage_path(paper.storage_key)
    try:
        _set_status(db, paper, ProcessingStatus.VALIDATING, 15, "Validating stored PDF document.")
        if not file_path.exists():
            raise ValidationFailureError("Stored PDF file is missing from disk.")

        _set_status(
            db,
            paper,
            ProcessingStatus.EXTRACTING_TEXT,
            40,
            "Extracting text and checking for scanned pages.",
        )
        outcome = extract_pdf_content(file_path)

        _set_status(
            db,
            paper,
            ProcessingStatus.CLEANING,
            65,
            "Normalizing extracted text and bibliographic metadata.",
        )
        paper.page_count = outcome.page_count
        paper.is_scanned = outcome.is_scanned
        paper.ocr_applied = outcome.ocr_applied
        paper.title = outcome.title
        paper.authors = outcome.authors
        paper.publication_year = outcome.publication_year
        paper.abstract = outcome.abstract

        _set_status(
            db,
            paper,
            ProcessingStatus.DETECTING_SECTIONS,
            85,
            f"Saving {len(outcome.sections)} identified section(s).",
        )
        # Clear previous sections on reprocess for idempotent replacement
        paper.sections.clear()
        db.flush()

        for draft in outcome.sections:
            paper.sections.append(
                ExtractedSection(
                    section_name=draft.section_name,
                    content=draft.content,
                    page_start=draft.page_start,
                    page_end=draft.page_end,
                    sequence_index=draft.sequence_index,
                    char_count=len(draft.content),
                )
            )

        summary_msg = f"Extracted {outcome.page_count} page(s) and {len(outcome.sections)} section(s)."
        if outcome.ocr_note:
            summary_msg = f"{summary_msg} {outcome.ocr_note}"
        _set_status(db, paper, ProcessingStatus.COMPLETED, 100, summary_msg)
        db.refresh(paper)
        return paper

    except Exception as exc:
        err_text = exc.message if isinstance(exc, ValidationFailureError) else str(exc)
        logger.warning("Paper ingestion failed (paper_id=%s): %s", paper.id, err_text)
        _set_status(
            db,
            paper,
            ProcessingStatus.FAILED,
            0,
            "PDF processing failed.",
            error_message=err_text,
        )
        db.refresh(paper)
        return paper


def ingest_single_upload(
    db: Session,
    user_id: int,
    raw_filename: str | None,
    content: bytes,
) -> Tuple[str, str, ResearchPaper | None, int | None]:
    """Validate, deduplicate, save, and extract a single uploaded PDF.

    Returns (outcome, message, paper, duplicate_of_paper_id).
    """
    filename = sanitize_filename(raw_filename)
    try:
        validate_pdf_bytes(filename, content)
    except ValidationFailureError as exc:
        return "rejected", exc.message, None, None

    digest = compute_sha256(content)
    duplicate = find_duplicate_paper(db, user_id, digest)
    if duplicate is not None:
        return (
            "duplicate",
            f"Duplicate of existing paper '{duplicate.original_filename}' (ID {duplicate.id}).",
            duplicate,
            duplicate.id,
        )

    storage_key, _ = save_pdf_bytes(content)
    paper = ResearchPaper(
        user_id=user_id,
        original_filename=filename,
        storage_key=storage_key,
        sha256_hash=digest,
        file_size_bytes=len(content),
        status=ProcessingStatus.QUEUED,
        progress_pct=5,
        status_message="Queued for PDF processing.",
    )
    db.add(paper)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        remove_stored_pdf(storage_key)
        duplicate = find_duplicate_paper(db, user_id, digest)
        if duplicate is not None:
            return (
                "duplicate",
                f"Duplicate of existing paper '{duplicate.original_filename}' (ID {duplicate.id}).",
                duplicate,
                duplicate.id,
            )
        return "failed", "Database conflict while saving uploaded PDF.", None, None
    except Exception:
        db.rollback()
        remove_stored_pdf(storage_key)
        raise
    db.refresh(paper)

    processed = process_paper_ingestion(db, paper)
    if processed.status == ProcessingStatus.FAILED:
        return (
            "failed",
            processed.error_message or "Failed to extract PDF content.",
            processed,
            None,
        )
    return "uploaded", processed.status_message or "Uploaded and processed.", processed, None


def list_user_papers(
    db: Session,
    user_id: int,
    search: str | None = None,
    status: ProcessingStatus | None = None,
    offset: int = 0,
    limit: int = 50,
) -> Tuple[int, List[ResearchPaper]]:
    """Return total count and paginated papers owned by the given user."""
    base_filter = [ResearchPaper.user_id == user_id]
    if status is not None:
        base_filter.append(ResearchPaper.status == status)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        base_filter.append(
            or_(
                ResearchPaper.original_filename.ilike(pattern),
                ResearchPaper.title.ilike(pattern),
                ResearchPaper.abstract.ilike(pattern),
            )
        )

    count_stmt = select(func.count(ResearchPaper.id)).where(*base_filter)
    total = int(db.execute(count_stmt).scalar_one())

    query_stmt = (
        select(ResearchPaper)
        .where(*base_filter)
        .order_by(ResearchPaper.created_at.desc(), ResearchPaper.id.desc())
        .offset(offset)
        .limit(limit)
    )
    papers = list(db.execute(query_stmt).scalars().all())
    return total, papers


def get_user_paper(db: Session, user_id: int, paper_id: int) -> ResearchPaper:
    """Fetch a paper owned by user_id or raise NotFoundError (prevents IDOR)."""
    stmt = select(ResearchPaper).where(
        ResearchPaper.id == paper_id,
        ResearchPaper.user_id == user_id,
    )
    paper = db.execute(stmt).scalar_one_or_none()
    if paper is None:
        raise NotFoundError("ResearchPaper", paper_id)
    return paper


def delete_user_paper(db: Session, user_id: int, paper_id: int) -> Tuple[str, bool]:
    """Delete a user's paper record (cascading children) and remove its file from disk."""
    paper = get_user_paper(db, user_id, paper_id)
    filename = paper.original_filename
    storage_key = paper.storage_key
    db.delete(paper)
    db.commit()
    file_removed = remove_stored_pdf(storage_key)
    return filename, file_removed
