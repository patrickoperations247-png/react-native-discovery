"""Load documents from disk, chunk, embed and store them with access groups."""

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from docsbot import db
from docsbot.chunking import chunk_text
from docsbot.llm import LLMError
from docsbot.loaders import iter_documents, load_text


@dataclass
class IngestReport:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    failed: list[tuple[Path, str]] = field(default_factory=list)


def ingest_path(
    conn: psycopg.Connection,
    llm,
    root: Path,
    groups: list[str],
    *,
    max_chars: int = 1200,
    overlap: int = 200,
    batch_size: int = 32,
    prune: bool = False,
) -> IngestReport:
    """Index root (file or folder). prune=True also forgets files deleted from it."""
    groups = sorted({g.strip() for g in groups if g.strip()})
    if not groups:
        raise ValueError("At least one access group is required")

    root = Path(root)
    if not root.exists():
        raise FileNotFoundError(f"{root} not found (is the drive or share connected?)")

    report = IngestReport()
    seen: set[str] = set()
    for path in iter_documents(root):
        key = str(path.resolve())
        seen.add(key)
        try:
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            existing = db.find_document(conn, key)
            if existing and existing.sha256 == sha:
                if sorted(existing.allowed_groups) == groups:
                    report.unchanged += 1
                else:
                    db.set_document_groups(conn, existing.id, groups)
                    report.updated += 1
                continue

            chunks = chunk_text(load_text(path), max_chars, overlap)
            if not chunks:
                report.failed.append((path, "no extractable text"))
                continue
            embeddings: list[list[float]] = []
            for i in range(0, len(chunks), batch_size):
                embeddings.extend(llm.embed(chunks[i : i + batch_size]))
            db.replace_document(
                conn, key, title=path.stem, sha256=sha, allowed_groups=groups,
                chunks=chunks, embeddings=embeddings,
            )
            if existing:
                report.updated += 1
            else:
                report.added += 1
        except (LLMError, psycopg.Error):
            raise  # model server or database down: stop rather than fail every file
        except Exception as exc:  # corrupt or unreadable file: skip it, keep going
            report.failed.append((path, str(exc) or type(exc).__name__))
    if prune and root.is_dir():
        report.removed = db.delete_documents_under(conn, str(root.resolve()) + os.sep, seen)
    return report
