"""Validated snapshots and atomic writes for scans and device edits."""

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from infrastructure.validation import parse_data, validate_data


@dataclass(frozen=True)
class DeviceSnapshot:
    path: Path
    original: bytes
    payload: dict

    @classmethod
    def load(cls, path: Path):
        original = path.read_bytes()
        return cls(path, original, parse_data(original))

    def save(self, updated: dict) -> None:
        validate_data(updated)
        write_json_atomic(self.path, updated, original=self.original)


def write_json_atomic(path: Path, payload: Any, *, original: bytes | None = None) -> None:
    """Replace data only after the complete JSON has been written successfully."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(payload, out, indent=2, ensure_ascii=True)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        if original is not None and path.read_bytes() != original:
            raise ValueError("Device data changed during the source check. Retry against the latest file.")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
