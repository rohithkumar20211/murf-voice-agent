"""Access checks for sensitive routes and safe handling of uploaded files."""
import os
import secrets
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, UploadFile

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
ALLOWED_AUDIO_EXTENSIONS = {".webm", ".wav", ".mp3", ".m4a", ".ogg", ".flac"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
_READ_SIZE = 64 * 1024


def _is_local_request(request: Request) -> bool:
    """True only for requests made on this machine, from the app's own page."""
    client_host = request.client.host if request.client else None
    if client_host not in LOCAL_HOSTS or request.url.hostname not in LOCAL_HOSTS:
        return False
    # Browsers send Origin on cross-site requests, so reject other websites.
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


async def require_admin(request: Request) -> None:
    """Protect routes that read or change API keys.

    With ADMIN_TOKEN set, requests must send it in the X-Admin-Token header.
    Without it, only requests from this machine are allowed.
    """
    expected = os.getenv("ADMIN_TOKEN", "")
    if expected:
        supplied = request.headers.get("x-admin-token", "")
        if not secrets.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPException(status_code=401, detail="A valid admin token is required")
    elif not _is_local_request(request):
        raise HTTPException(
            status_code=403,
            detail="Set ADMIN_TOKEN on the server to change settings remotely",
        )


async def save_audio_upload(file: UploadFile, directory: Path) -> int:
    """Save an audio upload under a generated name and return its size."""
    extension = Path(file.filename or "").suffix.lower()
    if extension not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Unsupported audio file type")

    destination = directory / f"{uuid.uuid4().hex}{extension}"
    size = 0
    try:
        with open(destination, "wb") as output:
            while chunk := await file.read(_READ_SIZE):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Audio file is larger than 10 MB")
                output.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    return size
