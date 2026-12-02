"""Split document text into overlapping chunks sized for embedding."""

import re


def _split_long(paragraph: str, max_chars: int, overlap: int) -> list[str]:
    words = paragraph.split(" ")
    chunks: list[str] = []
    start = 0
    while start < len(words):
        end, length = start, 0
        while end < len(words) and length + len(words[end]) + (end > start) <= max_chars:
            length += len(words[end]) + (end > start)
            end += 1
        end = max(end, start + 1)  # a single over-long word still moves forward
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        # step back so the next chunk repeats roughly `overlap` characters
        back, carried = end, 0
        while back > start + 1 and carried + len(words[back - 1]) + 1 <= overlap:
            back -= 1
            carried += len(words[back]) + 1
        start = back
    return chunks


def chunk_text(text: str, max_chars: int = 1200, overlap: int = 200) -> list[str]:
    paragraphs = [
        re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)
    ]
    paragraphs = [p for p in paragraphs if p]

    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(para) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_long(para, max_chars, overlap))
        elif not current:
            current = para
        elif len(current) + 2 + len(para) <= max_chars:
            current = f"{current}\n\n{para}"
        else:
            chunks.append(current)
            current = para
    if current:
        chunks.append(current)
    return chunks
