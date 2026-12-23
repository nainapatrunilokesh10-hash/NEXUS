"""REST API routes for converting uploaded photos into a multi-page PDF (FastAPI + Pillow)."""

from typing import List, Literal, Tuple

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.exceptions import ValidationFailureError
from app.models.user import User
from app.services.pdf_generator_service import convert_images_to_pdf

router = APIRouter(prefix="/pdf-generator", tags=["PDF Generator"])


@router.post(
    "/convert",
    summary="Convert one or more photos into a downloadable multi-page PDF",
)
async def convert_photos_to_pdf(
    files: List[UploadFile] = File(..., description="One or more image files (PNG, JPEG, WEBP, BMP, TIFF, GIF)."),
    page_size: Literal["original", "a4", "letter"] = Form(default="a4"),
    orientation: Literal["auto", "portrait", "landscape"] = Form(default="auto"),
    output_filename: str = Form(default="generated-document.pdf"),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Validate uploaded images and merge them into a single PDF document using Pillow."""
    _ = current_user
    settings = get_settings()
    if not files:
        raise ValidationFailureError("At least one image file must be provided.")
    if len(files) > settings.MAX_FILES_PER_BATCH:
        raise ValidationFailureError(
            f"Image batch exceeds maximum of {settings.MAX_FILES_PER_BATCH} files.",
            details={"max_files": settings.MAX_FILES_PER_BATCH, "received": len(files)},
        )

    image_payloads: List[Tuple[str, bytes]] = []
    for upload in files:
        content = await upload.read(settings.max_upload_bytes + 1)
        await upload.close()
        if len(content) > settings.max_upload_bytes:
            raise ValidationFailureError(
                f"Image '{upload.filename or 'image'}' exceeds max size of {settings.MAX_UPLOAD_SIZE_MB} MB."
            )
        image_payloads.append((upload.filename or "image", content))

    pdf_bytes, safe_filename, page_count = convert_images_to_pdf(
        images=image_payloads,
        page_size=page_size,
        orientation=orientation,
        output_filename=output_filename,
    )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
            "X-Page-Count": str(page_count),
            "X-File-Size-Bytes": str(len(pdf_bytes)),
        },
    )
