"""Untrusted Python archive and file ingestion with zip-slip and size protections."""

import io
import stat
import zipfile
from pathlib import Path

from fastapi import UploadFile

from backend.core.errors import BadRequestError

_MAX_FILES_IN_ARCHIVE = 2000
_ALLOWED_TEXT_EXTENSIONS = {".py", ".txt", ".toml", ".cfg", ".ini", ".yaml", ".yml", ".json", ".md"}


def _sanitize_relative_path(raw_name: str) -> Path:
    normalized = raw_name.replace("\\", "/").strip("/")
    if not normalized:
        raise BadRequestError("Uploaded archive contains an empty file path.")
    if normalized.startswith("/") or ":" in normalized:
        raise BadRequestError(f"Unsafe absolute or drive path rejected: '{raw_name}'.")
    parts = [p for p in normalized.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        raise BadRequestError(f"Path traversal segment rejected: '{raw_name}'.")
    return Path(*parts)


async def ingest_uploaded_files(
    files: list[UploadFile],
    destination_dir: Path,
    *,
    max_upload_bytes: int,
) -> list[Path]:
    """Safely extract uploaded .zip archives or .py files into destination_dir."""
    if not files:
        raise BadRequestError("At least one .zip archive or .py source file must be uploaded.")

    destination_dir.mkdir(parents=True, exist_ok=True)
    dest_root = destination_dir.resolve()

    total_compressed_bytes = 0
    total_extracted_bytes = 0
    max_extracted_bytes = max_upload_bytes * 4
    extracted_count = 0
    stored_paths: list[Path] = []

    for upload in files:
        raw_filename = upload.filename or "upload.py"
        data = await upload.read()
        total_compressed_bytes += len(data)
        if total_compressed_bytes > max_upload_bytes:
            raise BadRequestError(
                f"Upload exceeds maximum allowed size of {max_upload_bytes // (1024 * 1024)} MB."
            )

        lower_name = raw_filename.lower()
        if lower_name.endswith(".zip"):
            try:
                zf = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile as exc:
                raise BadRequestError(f"Invalid zip archive '{raw_filename}'.") from exc

            with zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    mode = info.external_attr >> 16
                    if stat.S_ISLNK(mode):
                        raise BadRequestError(
                            f"Symlink entry rejected in archive: '{info.filename}'."
                        )

                    extracted_count += 1
                    if extracted_count > _MAX_FILES_IN_ARCHIVE:
                        raise BadRequestError(
                            f"Archive exceeds maximum file limit ({_MAX_FILES_IN_ARCHIVE})."
                        )

                    rel = _sanitize_relative_path(info.filename)
                    # Skip common virtualenv/cache folders inside uploaded zips
                    if any(
                        part in {"__pycache__", ".git", ".venv", "venv", "node_modules"}
                        for part in rel.parts
                    ):
                        continue
                    if rel.suffix.lower() not in _ALLOWED_TEXT_EXTENSIONS:
                        continue

                    target = (dest_root / rel).resolve()
                    if not target.is_relative_to(dest_root):
                        raise BadRequestError(f"Zip-slip path rejected: '{info.filename}'.")

                    total_extracted_bytes += info.file_size
                    if total_extracted_bytes > max_extracted_bytes:
                        raise BadRequestError("Extracted archive exceeds safe size limit.")

                    member_bytes = zf.read(info.filename)
                    total_extracted_bytes += max(0, len(member_bytes) - info.file_size)
                    if total_extracted_bytes > max_extracted_bytes:
                        raise BadRequestError("Extracted archive exceeds safe size limit.")

                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(member_bytes)
                    stored_paths.append(target)
        else:
            rel = _sanitize_relative_path(Path(raw_filename).name)
            if rel.suffix.lower() not in _ALLOWED_TEXT_EXTENSIONS:
                raise BadRequestError(
                    f"Unsupported file type '{raw_filename}'. Upload .zip or .py files."
                )
            target = (dest_root / rel).resolve()
            if not target.is_relative_to(dest_root):
                raise BadRequestError(f"Unsafe file path rejected: '{raw_filename}'.")
            total_extracted_bytes += len(data)
            if total_extracted_bytes > max_extracted_bytes:
                raise BadRequestError("Uploaded files exceed maximum extracted size limit.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            stored_paths.append(target)

    py_files = [p for p in stored_paths if p.suffix.lower() == ".py"]
    if not py_files:
        raise BadRequestError("No Python (.py) source files were found in the uploaded project.")

    return stored_paths
