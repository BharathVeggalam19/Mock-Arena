import hashlib
import io
from pathlib import Path
import uuid
import zipfile

from fastapi import HTTPException, status

from app.core.config import settings

ALLOWED_EXTENSIONS = {"pdf", "docx", "txt"}


def validate_and_detect_file_type(filename: str, content: bytes) -> str:
    """Validate file size, extension, and binary/text signature."""
    if not filename or "." not in filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename must include a valid extension (.pdf, .docx, or .txt).",
        )

    ext = filename.rsplit(".", 1)[-1].strip().lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Only PDF, DOCX, and TXT files are allowed.",
        )

    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(content) > settings.MAX_UPLOAD_SIZE_BYTES:
        max_mb = settings.MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {max_mb} MB.",
        )

    if ext == "pdf":
        if not content.lstrip().startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid PDF signature.",
            )
    elif ext == "docx":
        if not content.startswith(b"PK\x03\x04"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid DOCX file signature.",
            )
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Invalid DOCX archive structure.",
                    )
        except zipfile.BadZipFile as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Corrupted DOCX archive.",
            ) from exc
    elif ext == "txt":
        if b"\x00" in content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid TXT file: binary content detected.",
            )
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            try:
                content.decode("latin-1")
            except UnicodeDecodeError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="TXT file encoding is not supported.",
                ) from exc

    return ext


def save_private_document(user_id: uuid.UUID, file_type: str, content: bytes) -> tuple[str, str]:
    """Store uploaded bytes in a private user-scoped directory and return (path, sha256)."""
    base_dir = Path(settings.DOCUMENT_STORAGE_DIR).resolve()
    user_dir = base_dir / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)

    file_id = uuid.uuid4().hex
    dest_path = user_dir / f"{file_id}.{file_type}"
    dest_path.write_bytes(content)

    sha256 = hashlib.sha256(content).hexdigest()
    return str(dest_path), sha256


def delete_private_document(storage_path: str) -> None:
    try:
        p = Path(storage_path)
        if p.exists() and p.is_file():
            p.unlink()
    except OSError:
        pass
