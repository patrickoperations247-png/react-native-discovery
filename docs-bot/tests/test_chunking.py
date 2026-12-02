from docsbot.chunking import chunk_text


def test_empty_text_gives_no_chunks():
    assert chunk_text("   \n\n  ") == []


def test_short_text_is_one_chunk():
    assert chunk_text("Holiday policy.\n\nStaff get 25 days.") == [
        "Holiday policy.\n\nStaff get 25 days."
    ]


def test_paragraphs_are_packed_without_exceeding_max_chars():
    paras = [f"Paragraph {i} " + "word " * 40 for i in range(10)]
    chunks = chunk_text("\n\n".join(paras), max_chars=500, overlap=50)
    assert len(chunks) > 1
    assert all(len(c) <= 500 for c in chunks)


def test_every_word_survives_chunking():
    words = [f"w{i}" for i in range(2000)]
    text = " ".join(words)  # one giant paragraph forces hard splits
    chunks = chunk_text(text, max_chars=300, overlap=60)
    seen = set(" ".join(chunks).split())
    assert seen == set(words)


def test_hard_split_chunks_overlap():
    text = " ".join(f"w{i}" for i in range(500))
    a, b = chunk_text(text, max_chars=300, overlap=60)[:2]
    assert a.split()[-1] in b.split()


def test_whitespace_inside_paragraph_is_normalised():
    assert chunk_text("Line one\nline   two") == ["Line one line two"]
