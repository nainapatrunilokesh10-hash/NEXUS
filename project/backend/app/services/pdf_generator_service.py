"""Image-to-PDF conversion service powered by Pillow."""

import io
import re
from typing import List, Literal, Sequence, Tuple

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.exceptions import ValidationFailureError

PageSizeOption = Literal["original", "a4", "letter"]
OrientationOption = Literal["auto", "portrait", "landscape"]

_ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP", "BMP", "TIFF", "GIF", "MPO"}
# Target page sizes at 150 DPI for crisp readable output without huge PDF files
_PAGE_DIMENSIONS_PX = {
    "a4": (1240, 1754),      # 210mm x 297mm @ 150 DPI
    "letter": (1275, 1650),  # 8.5in x 11in @ 150 DPI
}
_MARGIN_PX = 48
_DPI = 150.0


def sanitize_pdf_filename(raw_name: str | None) -> str:
    """Return a safe .pdf download filename."""
    cleaned = (raw_name or "generated-document.pdf").strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", cleaned).strip("._")
    if not cleaned:
        cleaned = "generated-document"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:120]


def _to_rgb_image(raw_bytes: bytes, filename: str) -> Image.Image:
    """Open, verify, EXIF-transpose, and flatten transparency onto a white RGB canvas."""
    if not raw_bytes:
        raise ValidationFailureError(f"Image file '{filename}' is empty.")
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img_format = (img.format or "").upper()
            if img_format and img_format not in _ALLOWED_FORMATS:
                raise ValidationFailureError(
                    f"Unsupported image format '{img_format}' in '{filename}'. "
                    "Use PNG, JPEG, WEBP, BMP, TIFF, or GIF."
                )
            transposed = ImageOps.exif_transpose(img)
            if transposed.mode in ("RGBA", "LA") or (
                transposed.mode == "P" and "transparency" in transposed.info
            ):
                rgba = transposed.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.split()[3])
                return background
            return transposed.convert("RGB")
    except UnidentifiedImageError as exc:
        raise ValidationFailureError(
            f"File '{filename}' is not a valid image."
        ) from exc


def _place_on_page(
    img: Image.Image,
    page_size: PageSizeOption,
    orientation: OrientationOption,
) -> Image.Image:
    """Fit an image cleanly onto the requested page canvas while preserving aspect ratio."""
    if page_size == "original":
        return img

    base_w, base_h = _PAGE_DIMENSIONS_PX[page_size]
    if orientation == "landscape":
        page_w, page_h = max(base_w, base_h), min(base_w, base_h)
    elif orientation == "portrait":
        page_w, page_h = min(base_w, base_h), max(base_w, base_h)
    else:
        # auto: match the photo's natural orientation
        if img.width > img.height:
            page_w, page_h = max(base_w, base_h), min(base_w, base_h)
        else:
            page_w, page_h = min(base_w, base_h), max(base_w, base_h)

    usable_w = max(100, page_w - (_MARGIN_PX * 2))
    usable_h = max(100, page_h - (_MARGIN_PX * 2))

    fitted = ImageOps.contain(img, (usable_w, usable_h), method=Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (page_w, page_h), (255, 255, 255))
    offset_x = (page_w - fitted.width) // 2
    offset_y = (page_h - fitted.height) // 2
    canvas.paste(fitted, (offset_x, offset_y))
    return canvas


def convert_images_to_pdf(
    images: Sequence[Tuple[str, bytes]],
    page_size: PageSizeOption = "a4",
    orientation: OrientationOption = "auto",
    output_filename: str | None = None,
) -> Tuple[bytes, str, int]:
    """Convert one or more (filename, bytes) image tuples into a single multi-page PDF.

    Returns (pdf_bytes, safe_filename, page_count).
    """
    if not images:
        raise ValidationFailureError("Upload at least one image file to generate a PDF.")

    pages: List[Image.Image] = []
    try:
        for filename, raw_bytes in images:
            rgb = _to_rgb_image(raw_bytes, filename)
            pages.append(_place_on_page(rgb, page_size=page_size, orientation=orientation))

        buffer = io.BytesIO()
        first, rest = pages[0], pages[1:]
        first.save(
            buffer,
            format="PDF",
            resolution=_DPI,
            save_all=bool(rest),
            append_images=rest,
        )
        pdf_bytes = buffer.getvalue()
        safe_name = sanitize_pdf_filename(output_filename)
        return pdf_bytes, safe_name, len(pages)
    finally:
        for page in pages:
            page.close()
