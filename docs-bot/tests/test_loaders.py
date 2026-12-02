import docx
import pytest

from docsbot.loaders import UnsupportedFileType, iter_documents, load_text
from helpers import make_pdf


def test_reads_plain_text_and_markdown(tmp_path):
    (tmp_path / "a.txt").write_text("Plain words")
    (tmp_path / "b.md").write_text("# Title\n\nBody")
    assert load_text(tmp_path / "a.txt") == "Plain words"
    assert load_text(tmp_path / "b.md") == "# Title\n\nBody"


def test_reads_docx_paragraphs(tmp_path):
    d = docx.Document()
    d.add_paragraph("Expense policy")
    d.add_paragraph("Receipts are required over 50 euros.")
    d.save(tmp_path / "policy.docx")
    assert load_text(tmp_path / "policy.docx") == (
        "Expense policy\n\nReceipts are required over 50 euros."
    )


def test_reads_pdf_text(tmp_path):
    (tmp_path / "handbook.pdf").write_bytes(make_pdf("Security badge rules"))
    assert "Security badge rules" in load_text(tmp_path / "handbook.pdf")


def test_unsupported_type_is_refused(tmp_path):
    (tmp_path / "photo.png").write_bytes(b"\x89PNG")
    with pytest.raises(UnsupportedFileType):
        load_text(tmp_path / "photo.png")


def test_iter_documents_finds_supported_files_and_skips_hidden(tmp_path):
    (tmp_path / "hr").mkdir()
    (tmp_path / "hr" / "leave.md").write_text("x")
    (tmp_path / "notes.TXT").write_text("x")
    (tmp_path / "image.png").write_bytes(b"x")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config.txt").write_text("x")
    (tmp_path / ".~lock.txt").write_text("x")
    found = [p.relative_to(tmp_path).as_posix() for p in iter_documents(tmp_path)]
    assert found == ["hr/leave.md", "notes.TXT"]


def test_iter_documents_accepts_a_single_file(tmp_path):
    f = tmp_path / "one.md"
    f.write_text("x")
    assert list(iter_documents(f)) == [f]
