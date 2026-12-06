"""Uploaded ownership documents (web/CLAUDE.md 3.1, R-TRUST-04).

The upload rules: a PDF, PNG, JPEG or SVG of at most 5 MB. The type is read from the file's first
bytes, never trusted from the browser's label, so a renamed file can't pass as a document. An
accepted file is stored as `<uuid hex>.<ext>` in the uploads folder (`services.uploads_dir()`,
`web/api/uploads/` by default), which no route serves: only its name is ever shown, and an SVG is
never executed or rendered. A scenario load empties the folder (`services.load_scenario`).
"""

import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO

from core import config, services, verification

SNIFF_BYTES = 2048
UNKNOWN_TYPE = "application/octet-stream"
FILE_NAME_MAX = 100


def sniff(head: bytes) -> str:
    """The document's type from its first bytes, or UNKNOWN_TYPE."""
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    text = head.decode("utf-8", errors="ignore").lstrip("﻿ \t\r\n").lower()
    if text.startswith(("<?xml", "<svg", "<!--", "<!doctype svg")) and "<svg" in text:
        return "image/svg+xml"
    return UNKNOWN_TYPE


def display_name(raw: str | None) -> str | None:
    """The uploaded file's own name, without any folder part, for "Document on file: <name>"."""
    name = PureWindowsPath(PurePosixPath(raw or "").name).name.strip()
    if name.strip(".") == "":
        return None  # "", "." or ".." names no file
    return name[:FILE_NAME_MAX]


class Upload:
    """One uploaded file, read with a ceiling (never more than the limit plus one byte)."""

    def __init__(self, stream: BinaryIO, raw_name: str | None) -> None:
        data = stream.read(config.OWNERSHIP_MAX_BYTES + 1)
        self.data = data
        self.size = len(data)
        self.content_type = sniff(data[:SNIFF_BYTES])
        self.file_name = display_name(raw_name) or ("document" if self.size else None)
        self.stored: Path | None = None

    @property
    def acceptable(self) -> bool:
        return verification.ownership_file_problem(self.content_type, self.size) is None

    def store(self) -> str | None:
        """Write an acceptable file into the uploads folder; returns its stored name."""
        if not self.acceptable:
            return None
        folder = services.uploads_dir()
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4().hex}.{config.OWNERSHIP_CONTENT_TYPES[self.content_type]}"
        path = folder / name
        path.write_bytes(self.data)
        self.stored = path
        return name

    def discard(self) -> None:
        """Remove a stored file the service didn't record (a refusal)."""
        if self.stored is not None:
            self.stored.unlink(missing_ok=True)
            self.stored = None
