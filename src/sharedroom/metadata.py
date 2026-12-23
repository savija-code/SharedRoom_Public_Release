"""One atomic JSON record per file; invalid or missing data never enters the list."""

import json
import logging
import os
import secrets
from pathlib import Path

from sharedroom.schemas import FileRecord, valid_file_id

logger = logging.getLogger(__name__)


class MetadataStore:
    def __init__(self, root: Path):
        self.meta = root / "meta"
        self.uploads = root / "uploads"

    def scan(self) -> list[FileRecord]:
        records = []
        invalid = 0
        for path in self.meta.glob("*.json"):
            try:
                if path.is_symlink() or not valid_file_id(path.stem) or path.stat().st_size > 8192:
                    raise ValueError("Invalid metadata")
                record = FileRecord.model_validate_json(path.read_bytes())
                blob = self.uploads / record.stored_name
                if (
                    record.id != path.stem
                    or record.id != record.stored_name
                    or blob.is_symlink()
                    or not blob.is_file()
                    or blob.stat().st_size != record.size_bytes
                ):
                    raise ValueError("Missing or mismatched file")
                records.append(record)
            except (OSError, ValueError):
                invalid += 1
        if invalid:
            logger.warning("Skipped %d invalid or incomplete metadata records.", invalid)
        return sorted(records, key=lambda record: record.uploaded_at, reverse=True)

    def save(self, record: FileRecord) -> None:
        temporary = self.meta / f"{record.id}.{secrets.token_hex(8)}.part"
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(record.model_dump(mode="json"), stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.meta / f"{record.id}.json")
        finally:
            temporary.unlink(missing_ok=True)
