"""Bounded file writes, quota serialization, and recoverable local persistence."""

import errno
import hashlib
import logging
import os
import re
import secrets
import shutil
import threading
import unicodedata
from contextlib import nullcontext
from datetime import UTC, datetime

from starlette.datastructures import UploadFile

from sharedroom.config import Settings
from sharedroom.errors import RoomError
from sharedroom.metadata import MetadataStore
from sharedroom.schemas import FileRecord, valid_file_id

logger = logging.getLogger(__name__)


def safe_display_name(filename: str) -> str:
    value = unicodedata.normalize("NFC", filename.replace("\\", "/").split("/")[-1])
    value = "".join(c for c in value if not unicodedata.category(c).startswith("C"))
    value = re.sub(r'[<>:"|?*]', "_", value).strip(" .")
    if not value or value in (".", ".."):
        raise RoomError(400, "INVALID_FILENAME", "Choose a file with a valid filename.")
    stem, dot, extension = value.rpartition(".")
    if not dot:
        stem, extension = value, ""
    if re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", stem):
        value = "_" + value
    if len(value) > 180:
        suffix = ("." + extension[:20]) if dot else ""
        value = value[: 180 - len(suffix)] + suffix
    return value


class Storage:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.root = settings.data_dir
        self.lock = threading.RLock()
        self.active_uploads = 0
        self.active_downloads: dict[str, int] = {}
        self.download_sessions: dict[str, int] = {}
        self._directory_lock = None
        for name in ("uploads", "meta", "temp"):
            path = self.root / name
            if path.is_symlink():
                raise ValueError("Storage subdirectories cannot be symbolic links.")
            path.mkdir(parents=True, exist_ok=True)
        self._acquire_directory_lock()
        self.metadata = MetadataStore(self.root)
        try:
            self.recover()
        except BaseException:
            self.close()
            raise

    def _acquire_directory_lock(self) -> None:
        stream = (self.root / ".sharedroom.lock").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                stream.seek(0)
                if stream.read(1) == b"":
                    stream.write(b"0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            stream.close()
            raise ValueError(
                "Storage is locked by another SharedRoom process or is unwritable."
            ) from None
        self._directory_lock = stream

    def close(self) -> None:
        if self._directory_lock is not None:
            self._directory_lock.close()
            self._directory_lock = None

    def recover(self) -> None:
        # This process owns the directory lock. Only generated temporary names are removed.
        for directory in (self.root / "temp", self.root / "meta"):
            for path in directory.glob("*.part"):
                if re.fullmatch(r"[a-f0-9]{32}(\.[a-f0-9]{16})?\.part", path.name):
                    path.unlink(missing_ok=True)
        records = self.metadata.scan()
        committed = {record.id for record in records}
        for path in (self.root / "uploads").iterdir():
            if (
                valid_file_id(path.name)
                and path.name not in committed
                and not path.is_dir()
                and not (self.root / "meta" / f"{path.name}.json").exists()
            ):
                path.unlink(missing_ok=True)
                logger.warning("Removed an incomplete stored file during recovery.")

    def records(self) -> list[FileRecord]:
        return self.metadata.scan()

    def usage(self) -> dict[str, int]:
        with self.lock:
            records = self.records()
            used = sum(record.size_bytes for record in records)
            return {
                "file_count": len(records),
                "used_bytes": used,
                "remaining_bytes": max(0, self.settings.max_total_bytes - used),
            }

    def begin_upload(self, estimated_bytes: int | None) -> None:
        with self.lock:
            if self.active_uploads >= self.settings.max_uploads:
                raise RoomError(
                    429, "UPLOAD_BUSY", "The host's transfer slots are busy. Try again shortly."
                )
            usage = self.usage()
            if usage["file_count"] >= self.settings.max_files:
                raise RoomError(409, "FILE_COUNT_LIMIT", "The room has reached its file limit.")
            if usage["remaining_bytes"] == 0:
                raise RoomError(409, "STORAGE_QUOTA", "The room's storage quota is full.")
            # Multipart spooling and our atomic copy may coexist until the request ends.
            estimate = estimated_bytes or self.settings.max_file_bytes
            required = (
                2 * estimate
                + self.settings.disk_headroom_bytes
                + 2 * self.active_uploads * self.settings.max_file_bytes
            )
            if shutil.disk_usage(self.root).free < required:
                raise RoomError(507, "DISK_SPACE", "The host needs more free disk space.")
            self.active_uploads += 1

    def end_upload(self) -> None:
        with self.lock:
            self.active_uploads -= 1

    def save_upload(
        self, upload: UploadFile, sender: str, check_session, commit_guard=None
    ) -> FileRecord:
        name = safe_display_name(upload.filename or "")
        file_id = secrets.token_hex(16)
        temporary = self.root / "temp" / f"{file_id}.part"
        destination = self.root / "uploads" / file_id
        committed = False
        try:
            size = 0
            digest = hashlib.sha256()
            with temporary.open("xb") as output:
                while chunk := upload.file.read(self.settings.chunk_bytes):
                    check_session()
                    size += len(chunk)
                    if size > self.settings.max_file_bytes:
                        raise RoomError(
                            413, "FILE_TOO_LARGE", "This file exceeds the room's per-file limit."
                        )
                    if size > self.settings.max_total_bytes:
                        raise RoomError(
                            409, "STORAGE_QUOTA", "This file exceeds the room's storage quota."
                        )
                    if (
                        shutil.disk_usage(self.root).free
                        < len(chunk) + self.settings.disk_headroom_bytes
                    ):
                        raise RoomError(507, "DISK_SPACE", "The host needs more free disk space.")
                    output.write(chunk)
                    digest.update(chunk)
                output.flush()
                os.fsync(output.fileno())
            record = FileRecord(
                id=file_id,
                stored_name=file_id,
                display_name=name,
                size_bytes=size,
                sha256=digest.hexdigest(),
                sender_label=sender,
                content_type_claim=(upload.content_type or "application/octet-stream")[:120],
                uploaded_at=datetime.now(UTC),
            )
            # Hold the session lock through commit, so a rotation cannot slip between
            # the last authorization check and publishing this file's metadata.
            with self.lock, commit_guard if commit_guard is not None else nullcontext():
                # Rotation/logout must also invalidate an upload that was already parsing.
                check_session()
                usage = self.usage()
                if usage["file_count"] >= self.settings.max_files:
                    raise RoomError(409, "FILE_COUNT_LIMIT", "The room has reached its file limit.")
                if usage["used_bytes"] + size > self.settings.max_total_bytes:
                    raise RoomError(
                        409, "STORAGE_QUOTA", "This file would exceed the room's storage quota."
                    )
                os.replace(temporary, destination)
                self.metadata.save(record)
                committed = True
            return record
        except OSError as error:
            if error.errno == errno.ENOSPC:
                raise RoomError(507, "DISK_SPACE", "The host's disk is full.") from None
            logger.warning("Upload storage operation failed (%s).", type(error).__name__)
            raise RoomError(
                503, "STORAGE_ERROR", "The host could not store this file. Try again."
            ) from None
        finally:
            temporary.unlink(missing_ok=True)
            if not committed:
                destination.unlink(missing_ok=True)

    def find(self, file_id: str) -> FileRecord:
        if valid_file_id(file_id):
            for record in self.records():
                if record.id == file_id:
                    return record
        raise RoomError(404, "FILE_NOT_FOUND", "This shared file is no longer available.")

    def open_download(self, file_id: str, session_id: str | None = None):
        with self.lock:
            if sum(self.active_downloads.values()) >= self.settings.max_downloads or (
                session_id is not None
                and self.download_sessions.get(session_id, 0)
                >= self.settings.max_downloads_per_session
            ):
                raise RoomError(
                    429, "DOWNLOAD_BUSY", "Download slots are busy. Wait for a transfer to finish."
                )
            record = self.find(file_id)
            try:
                stream = (self.root / "uploads" / record.stored_name).open("rb")
            except OSError:
                raise RoomError(
                    404, "FILE_NOT_FOUND", "This shared file is no longer available."
                ) from None
            self.active_downloads[file_id] = self.active_downloads.get(file_id, 0) + 1
            if session_id is not None:
                self.download_sessions[session_id] = self.download_sessions.get(session_id, 0) + 1
            return record, stream

    def close_download(self, file_id: str, stream, session_id: str | None = None) -> None:
        with self.lock:
            stream.close()
            self.active_downloads[file_id] -= 1
            if not self.active_downloads[file_id]:
                del self.active_downloads[file_id]
            if session_id is not None:
                self.download_sessions[session_id] -= 1
                if not self.download_sessions[session_id]:
                    del self.download_sessions[session_id]

    def delete(self, file_id: str) -> None:
        with self.lock:
            record = self.find(file_id)
            if self.active_downloads.get(file_id):
                raise RoomError(
                    409, "FILE_IN_USE", "This file is being downloaded. Try again shortly."
                )
            try:
                # Bytes first: a crash before removing metadata leaves a harmless skipped record.
                (self.root / "uploads" / record.stored_name).unlink()
                (self.root / "meta" / f"{file_id}.json").unlink(missing_ok=True)
            except PermissionError:
                raise RoomError(
                    409, "FILE_IN_USE", "The host cannot remove this file while it is in use."
                ) from None
            except OSError:
                logger.warning("A file deletion needs attention in the host data directory.")
                raise RoomError(
                    503, "DELETE_FAILED", "The host could not complete deletion. Refresh and retry."
                ) from None
