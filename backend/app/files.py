
"""Controlled uploads backed by private Supabase Storage.

Files are temporarily processed locally for validation and DOCX conversion.
Validated originals and printable PDFs are then stored in Supabase Storage.
"""
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path

from fastapi import HTTPException, UploadFile
from pypdf import PdfReader
from supabase import create_client

from . import config


ALLOWED = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04"}
PDF_RISKY = re.compile(rb"/(JavaScript|JS|Launch|EmbeddedFile)\b")
MAX_BYTES = config.MAX_UPLOAD_MB * 1024 * 1024

_storage_client = None


def bad(msg: str):
    raise HTTPException(422, msg)


def _storage():
    """Return a lazily initialized Supabase client."""
    global _storage_client

    if _storage_client is None:
        if not config.SUPABASE_URL or not config.SUPABASE_SECRET_KEY:
            raise HTTPException(503, "Document storage is not configured.")

        try:
            _storage_client = create_client(
                config.SUPABASE_URL,
                config.SUPABASE_SECRET_KEY,
            )
        except Exception:
            raise HTTPException(503, "Document storage is unavailable.")

    return _storage_client.storage.from_(config.SUPABASE_STORAGE_BUCKET)


def safe_display_name(name: str) -> str:
    name = Path(name or "document").name
    return re.sub(r"[^\w .()\-]", "_", name)[:200] or "document"


def _save_limited(upload: UploadFile, dest: Path):
    size = 0

    with open(dest, "wb") as out:
        while chunk := upload.file.read(1024 * 1024):
            size += len(chunk)

            if size > MAX_BYTES:
                out.close()
                dest.unlink(missing_ok=True)
                bad(f"File is too large. The limit is {config.MAX_UPLOAD_MB} MB.")

            out.write(chunk)

    if size == 0:
        dest.unlink(missing_ok=True)
        bad("The file is empty.")

    return size


def _check_pdf(path: Path, scan: bool = True) -> int:
    if scan and PDF_RISKY.search(path.read_bytes()):
        bad("This PDF contains scripts or embedded content and was rejected for safety.")

    try:
        reader = PdfReader(str(path))

        if reader.is_encrypted:
            bad("Password-protected PDFs are not accepted. Remove the password and upload again.")

        return len(reader.pages)

    except HTTPException:
        raise
    except Exception:
        bad("This PDF is corrupted or unreadable.")


def _check_docx(path: Path):
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()

            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                bad("This is not a valid Word (.docx) document.")

            if any(
                n.lower().endswith(("vbaproject.bin", ".exe", ".dll", ".js", ".vbs"))
                for n in names
            ):
                bad("This document contains macros or executable content and was rejected for safety.")

            if sum(i.file_size for i in z.infolist()) > 300 * 1024 * 1024:
                bad("This document expands to an unsafe size.")

    except zipfile.BadZipFile:
        bad("This Word document is corrupted.")


def _docx_to_pdf(src: Path, out_dir: Path) -> Path:
    exe = shutil.which("soffice") or shutil.which("libreoffice")

    if not exe:
        raise HTTPException(
            503,
            "Word conversion is unavailable on the server. Please upload a PDF instead.",
        )

    with tempfile.TemporaryDirectory() as profile:
        try:
            subprocess.run(
                [
                    exe,
                    f"-env:UserInstallation={Path(profile).as_uri()}",
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(out_dir),
                    str(src),
                ],
                check=True,
                capture_output=True,
                timeout=120,
            )
        except Exception:
            bad("We could not read this Word document. Try saving it as PDF and upload again.")

    pdf = out_dir / (src.stem + ".pdf")

    if not pdf.exists():
        bad("We could not convert this Word document. Try saving it as PDF and upload again.")

    return pdf


def _clamscan(path: Path):
    if not config.CLAMSCAN:
        return

    exe = shutil.which("clamscan")

    if not exe:
        return

    result = subprocess.run(
        [exe, "--no-summary", str(path)],
        capture_output=True,
        timeout=120,
    )

    if result.returncode == 1:
        bad("The antivirus scan flagged this file. It was rejected.")

    if result.returncode not in (0, 1):
        raise HTTPException(503, "The antivirus scan could not be completed.")


def _upload_object(path: Path, object_name: str, content_type: str):
    """Upload one file to the private bucket."""
    try:
        with open(path, "rb") as f:
            _storage().upload(
                object_name,
                f.read(),
                {
                    "content-type": content_type,
                    "upsert": "false",
                },
            )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "We could not save the document securely. Please try again.")


def store_upload(upload: UploadFile) -> dict:
    """Validate and store an uploaded file. Returns info for a draft job."""
    display = safe_display_name(upload.filename)
    ext = Path(display).suffix.lower()

    if ext not in ALLOWED:
        bad("Only PDF and DOCX files are accepted.")

    stem = uuid.uuid4().hex

    stored_name = f"{stem}{ext}"
    print_name = f"{stem}.pdf"

    uploaded_objects = []

    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)
        src = temp_dir / stored_name

        size = _save_limited(upload, src)

        try:
            with open(src, "rb") as f:
                if f.read(len(ALLOWED[ext])) != ALLOWED[ext]:
                    bad("The file contents do not match its extension.")

            _clamscan(src)

            if ext == ".pdf":
                pages = _check_pdf(src)
                print_path = src
            else:
                _check_docx(src)
                print_path = _docx_to_pdf(src, temp_dir)
                pages = _check_pdf(print_path, scan=False)

            if pages < 1 or pages > config.MAX_PAGES:
                bad(f"Documents must be between 1 and {config.MAX_PAGES} pages.")

            # Upload the original document.
            original_type = (
                "application/pdf"
                if ext == ".pdf"
                else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            )

            _upload_object(src, stored_name, original_type)
            uploaded_objects.append(stored_name)

            # For PDFs, both database fields point to the same stored object.
            if ext == ".pdf":
                print_name = stored_name
            else:
                _upload_object(print_path, print_name, "application/pdf")
                uploaded_objects.append(print_name)

            return {
                "original_name": display,
                "stored_name": stored_name,
                "print_name": print_name,
                "file_size": size,
                "page_count": pages,
            }

        except Exception:
            if uploaded_objects:
                try:
                    _storage().remove(uploaded_objects)
                except Exception:
                    pass

            raise


def get_file_bytes(name: str) -> bytes:
    """Download a private Storage object."""
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise HTTPException(404, "The document was not found.")

    try:
        data = _storage().download(name)

        if not isinstance(data, bytes):
            data = bytes(data)

        return data

    except Exception:
        raise HTTPException(404, "The document is missing from secure storage.")


def remove_files(*names: str):
    """Delete objects from private Supabase Storage."""
    unique_names = list({
        n for n in names
        if n and "/" not in n and "\\" not in n and n not in (".", "..")
    })

    if not unique_names:
        return

    try:
        _storage().remove(unique_names)
    except Exception:
        # Do not silently claim successful cleanup.
        raise HTTPException(503, "Document cleanup failed. Please try again.")
