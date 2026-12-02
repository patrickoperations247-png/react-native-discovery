"""Extract plain text from supported document files."""

from collections.abc import Iterator
from pathlib import Path

import docx
from pypdf import PdfReader

SUPPORTED_SUFFIXES = {".txt", ".md", ".pdf", ".docx"}


class UnsupportedFileType(ValueError):
    pass


def load_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".pdf":
        reader = PdfReader(path)
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)
    if suffix == ".docx":
        return "\n\n".join(p.text for p in docx.Document(str(path)).paragraphs if p.text)
    raise UnsupportedFileType(f"{path.name}: unsupported file type {suffix!r}")


def iter_documents(root: Path) -> Iterator[Path]:
    """Yield supported files under root (or root itself), skipping hidden ones."""
    if root.is_file():
        yield root
        return
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part.startswith((".", "~")) for part in rel.parts):
            continue
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
            yield path
