"""Structure-aware chunking (headings, paragraphs, sentences), built for Arabic and English.

Rules:
- Headings are detected (Wikipedia "== x ==", Markdown "# x", or short standalone title lines when
  the document has no explicit headings) and removed from the body.
- Every chunk starts with its heading path ("Parent / Child"), so a chunk is never heading-only and
  always says which section it belongs to.
- A chunk never crosses a section boundary, except that a tiny section is merged with a neighbouring
  sibling section (same parent) when the result still fits.
- Long sections are split by paragraph, then sentence (English + Arabic punctuation); the heading path
  is repeated on every piece. A tiny tail piece is merged into the previous piece or dropped when it is
  already contained in it (overlap).
- Pieces with almost no text (under MIN_KEEP_CHARS of body) are dropped.

Markdown documents (.md / .markdown) get one extra guarantee on top of the same rules: a fenced code block
and a table are single blocks, so they are never cut in half and a "#" inside a fence is never read as a
heading. See chunk_markdown_structured() at the end of this file.
"""
import re
from typing import List, Tuple

from langchain_text_splitters import RecursiveCharacterTextSplitter

from utils.arabic import normalize_arabic

SEPARATORS = ["\n\n", "\n", ". ", "؟ ", "! ", "? ", "؛ ", "، ", ", ", " ", ""]
MIN_CHUNK_CHARS = 200   # sections/pieces smaller than this are merged when possible
MIN_KEEP_CHARS = 40     # body smaller than this (and not mergeable) is dropped
HEADING_SEP = " / "

# Sections whose title is one of these are dropped with everything under them (they are link/citation
# lists, not content, and they pollute retrieval). Set DROP_REFERENCE_SECTIONS = False to keep them.
DROP_REFERENCE_SECTIONS = True
_REFERENCE_TITLES = {
    "مراجع", "المراجع", "مصادر", "المصادر", "هوامش", "الهوامش", "وصلات خارجيه", "روابط خارجيه",
    "وصلات خارجية", "روابط خارجية", "انظر ايضا", "انظر ايضا", "انظر أيضا", "قراءات اخرى", "قراءات إضافية",
    "references", "external links", "see also", "further reading", "bibliography", "notes", "footnotes",
}

_WIKI = re.compile(r"^\s*(={2,})\s*(.+?)\s*\1\s*$")
_MD = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$")
_SENTENCE_END = tuple(".!?؟؛:،,;…")
_LEADING_PUNCT = re.compile(r"^[\s.!?؟؛،,;]+")


def _explicit_heading(line: str):
    m = _WIKI.match(line)
    if m:
        return len(m.group(1)), m.group(2).strip()
    m = _MD.match(line)
    if m:
        return len(m.group(1)), m.group(2).strip()
    return None


def _is_plain_heading(lines: List[str], i: int) -> bool:
    """Short standalone line between blank lines, no sentence punctuation, followed by text."""
    s = lines[i].strip()
    if not s or len(s) > 80 or len(s.split()) > 10 or s.endswith(_SENTENCE_END):
        return False
    if i > 0 and lines[i - 1].strip():
        return False
    if i + 1 >= len(lines) or lines[i + 1].strip():
        return False
    return any(l.strip() for l in lines[i + 2:i + 4])


def _is_article_title(lines: List[str], i: int) -> bool:
    """Stricter check used inside documents that DO have explicit headings: a short title line on its own
    (blank line before and after) followed by a real paragraph. Catches 'title / blank / extract' articles
    that were concatenated into one file."""
    s = lines[i].strip()
    if not s or len(s) > 60 or len(s.split()) > 7 or s.endswith(_SENTENCE_END):
        return False
    if s[0] in "-*•#=|>" or re.match(r"^\d+[.)\-]", s):
        return False
    if i > 0 and lines[i - 1].strip():
        return False
    if i + 1 >= len(lines) or lines[i + 1].strip():
        return False
    j = i + 2
    while j < len(lines) and not lines[j].strip():
        j += 1
    if j >= len(lines) or _explicit_heading(lines[j]):
        return False
    para = []
    while j < len(lines) and lines[j].strip():
        para.append(lines[j].strip())
        j += 1
    return len(" ".join(para)) >= 80


def _is_reference_title(title: str) -> bool:
    t = normalize_arabic(title, aggressive=True).strip().lower()
    return t in {normalize_arabic(x, aggressive=True).lower() for x in _REFERENCE_TITLES}


def parse_sections(text: str) -> List[dict]:
    """-> [{'path': [titles], 'body': str}], headings removed, heading-only sections dropped."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    has_explicit = any(_explicit_heading(l) for l in lines)
    sections, stack, body = [], [], []

    def flush():
        txt = "\n".join(body).strip()
        if txt:
            sections.append({"path": [t for _, t in stack], "body": txt})
        body.clear()

    for i, line in enumerate(lines):
        h = _explicit_heading(line) if has_explicit else None
        if h is None and not has_explicit and _is_plain_heading(lines, i):
            h = (1, line.strip())
        elif h is None and has_explicit and _is_article_title(lines, i):
            h = (0, line.strip())   # new top-level article: resets the heading stack
        if h:
            flush()
            level, title = h
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
        else:
            body.append(line)
    flush()
    if DROP_REFERENCE_SECTIONS:
        sections = [s for s in sections if not any(_is_reference_title(t) for t in s["path"])]
    return sections


def _prefix(path: List[str]) -> str:
    return HEADING_SEP.join(path)


def _render(blocks: List[Tuple[List[str], str]]) -> str:
    parts = []
    for path, body in blocks:
        pre = _prefix(path)
        parts.append(f"{pre}\n\n{body}" if pre else body)
    return "\n\n".join(parts)


def _merge_tiny_sections(sections: List[dict], chunk_size: int) -> List[dict]:
    items = [{"path": s["path"], "blocks": [(s["path"], s["body"])]} for s in sections]

    def size(it):
        return sum(len(b) for _, b in it["blocks"])

    def same_parent(a, b):
        return a["path"][:-1] == b["path"][:-1]

    out, i = [], 0
    while i < len(items):
        cur = items[i]
        if size(cur) < MIN_CHUNK_CHARS and i + 1 < len(items):
            nxt = items[i + 1]
            if same_parent(cur, nxt) and len(_render(cur["blocks"] + nxt["blocks"])) <= chunk_size:
                items[i + 1] = {"path": cur["path"], "blocks": cur["blocks"] + nxt["blocks"]}
                i += 1
                continue
        if (size(cur) < MIN_CHUNK_CHARS and out and same_parent(out[-1], cur)
                and len(_render(out[-1]["blocks"] + cur["blocks"])) <= chunk_size):
            out[-1] = {"path": out[-1]["path"], "blocks": out[-1]["blocks"] + cur["blocks"]}
        else:
            out.append(cur)
        i += 1
    return out


def _split_body(body: str, limit: int, overlap: int) -> List[str]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=limit, chunk_overlap=min(overlap, limit // 3),
        length_function=len, separators=SEPARATORS,
    )
    # the splitter keeps the separator at the start of the next piece (". "): remove it
    pieces = [_LEADING_PUNCT.sub("", p).strip() for p in splitter.split_text(body)]
    pieces = [p for p in pieces if p]
    if len(pieces) > 1 and len(pieces[-1]) < MIN_CHUNK_CHARS:
        tail, prev = pieces[-1], pieces[-2]
        if tail in prev:
            pieces.pop()
        elif len(prev) + 1 + len(tail) <= int(limit * 1.25):
            pieces[-2] = prev + " " + tail
            pieces.pop()
    return pieces


def chunk_text_structured(text: str, chunk_size: int = 800, overlap: int = 150) -> List[Tuple[str, str]]:
    """-> list of (chunk_text, heading_path)."""
    if overlap >= chunk_size:
        overlap = max(0, chunk_size // 5)
    sections = parse_sections(text or "")
    merged = _merge_tiny_sections(sections, chunk_size)
    chunks: List[Tuple[str, str]] = []
    for it in merged:
        rendered = _render(it["blocks"])
        heading = _prefix(it["path"])
        if len(it["blocks"]) > 1 or len(rendered) <= chunk_size:
            body_len = sum(len(b) for _, b in it["blocks"])
            if body_len >= MIN_KEEP_CHARS:
                chunks.append((rendered, heading))
            continue
        path, body = it["blocks"][0]
        pre = _prefix(path)
        room = max(200, chunk_size - len(pre) - 2)
        for piece in _split_body(body, room, overlap):
            if len(piece) < MIN_KEEP_CHARS:
                continue
            chunks.append((f"{pre}\n\n{piece}" if pre else piece, heading))
    return chunks


# =====================================================================================================
# Markdown (.md / .markdown)
# =====================================================================================================
#
# A markdown file is already structured, so the rules above still apply: split on headings, keep the
# heading path on every chunk, fall back to size-based splitting inside a section. Three things are
# different, and they are handled here:
#
# - A fenced code block (``` or ~~~) is one block. It is never cut, and a "#" line inside it is code, not
#   a heading. A fence bigger than the chunk size stays whole: a code sample cut in half is worse than a
#   long chunk.
# - A table is one block, for the same reason: a table row means nothing on its own.
# - YAML front matter at the top of the file is metadata, so it is dropped instead of being chunked as if
#   it were the opening paragraph of the document.

_FENCE_OPEN = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_TABLE_DELIM = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_FRONT_MATTER = re.compile(r"\A---[ \t]*\n.*?\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.S)

BLOCK_TEXT = "text"
BLOCK_FENCE = "fence"
BLOCK_TABLE = "table"


def strip_front_matter(text: str) -> str:
    """Drop a leading YAML front matter block. Only at the very top of the file, and only when it is closed."""
    return _FRONT_MATTER.sub("", text or "", count=1)


def _fence_end(lines: List[str], start: int) -> int:
    """Index one past the closing fence, or the end of the file when the fence is never closed."""
    opening = _FENCE_OPEN.match(lines[start])
    marker = opening.group(1) if opening else "```"
    char, width = marker[0], len(marker)
    for j in range(start + 1, len(lines)):
        stripped = lines[j].strip()
        if stripped and set(stripped) == {char} and len(stripped) >= width:
            return j + 1
    return len(lines)


def _is_table_start(lines: List[str], i: int) -> bool:
    return "|" in lines[i] and i + 1 < len(lines) and bool(_TABLE_DELIM.match(lines[i + 1]))


def parse_markdown_sections(text: str) -> List[dict]:
    """-> [{'path': [titles], 'blocks': [(path, kind, text)]}], front matter and heading lines removed.

    kind is BLOCK_TEXT, BLOCK_FENCE or BLOCK_TABLE: the caller must not split a fence or a table.
    """
    body_text = strip_front_matter((text or "").replace("\r\n", "\n").replace("\r", "\n"))
    lines = body_text.split("\n")
    sections: List[dict] = []
    stack: List[Tuple[int, str]] = []
    blocks: List[Tuple[List[str], str, str]] = []
    paragraph: List[str] = []

    def flush_paragraph():
        txt = "\n".join(paragraph).strip()
        paragraph.clear()
        if txt:
            blocks.append(([t for _, t in stack], BLOCK_TEXT, txt))

    def flush_section():
        flush_paragraph()
        if blocks:
            sections.append({"path": [t for _, t in stack], "blocks": list(blocks)})
        blocks.clear()

    i = 0
    while i < len(lines):
        line = lines[i]

        if _FENCE_OPEN.match(line):
            flush_paragraph()
            end = _fence_end(lines, i)
            blocks.append(([t for _, t in stack], BLOCK_FENCE, "\n".join(lines[i:end]).strip("\n")))
            i = end
            continue

        if _is_table_start(lines, i):
            flush_paragraph()
            end = i + 1
            while end < len(lines) and lines[end].strip() and "|" in lines[end]:
                end += 1
            blocks.append(([t for _, t in stack], BLOCK_TABLE, "\n".join(lines[i:end]).strip("\n")))
            i = end
            continue

        heading = _explicit_heading(line)
        if heading:
            flush_section()
            level, title = heading
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            i += 1
            continue

        if not line.strip():
            flush_paragraph()
        else:
            paragraph.append(line)
        i += 1

    flush_section()

    if DROP_REFERENCE_SECTIONS:
        sections = [s for s in sections if not any(_is_reference_title(t) for t in s["path"])]
    return sections


def _render_markdown_blocks(blocks: List[Tuple[List[str], str, str]]) -> str:
    """The blocks of one chunk, each prefixed with the heading path it came from."""
    parts = []
    for path, _kind, text in blocks:
        pre = _prefix(path)
        parts.append(f"{pre}\n\n{text}" if pre else text)
    return "\n\n".join(parts)


def _merge_tiny_markdown_sections(sections: List[dict], chunk_size: int) -> List[dict]:
    """Same merge as _merge_tiny_sections: a tiny section joins a sibling when the result still fits."""
    items = [{"path": s["path"], "blocks": list(s["blocks"])} for s in sections]

    def size(it):
        return sum(len(t) for _, _, t in it["blocks"])

    def same_parent(a, b):
        return a["path"][:-1] == b["path"][:-1]

    def fits(a, b):
        return len(_render_markdown_blocks(a["blocks"] + b["blocks"])) <= chunk_size

    out, i = [], 0
    while i < len(items):
        cur = items[i]
        if size(cur) < MIN_CHUNK_CHARS and i + 1 < len(items):
            nxt = items[i + 1]
            if same_parent(cur, nxt) and fits(cur, nxt):
                items[i + 1] = {"path": cur["path"], "blocks": cur["blocks"] + nxt["blocks"]}
                i += 1
                continue
        if (size(cur) < MIN_CHUNK_CHARS and out and same_parent(out[-1], cur) and fits(out[-1], cur)):
            out[-1] = {"path": out[-1]["path"], "blocks": out[-1]["blocks"] + cur["blocks"]}
        else:
            out.append(cur)
        i += 1
    return out


def _pack_markdown_blocks(blocks, room: int, overlap: int, heading: str = "") -> List[Tuple[str, bool]]:
    """Greedy packing -> [(body, contains_code_or_table)]. Fences and tables are never split.

    A block that came from a merged sibling section keeps its own heading path inline, exactly as
    _render() does for the other formats; the chunk's own heading is not repeated.
    """
    pieces: List[Tuple[str, bool]] = []
    buf = ""
    has_block = False

    def flush():
        nonlocal buf, has_block
        if buf.strip():
            pieces.append((buf.strip(), has_block))
        buf, has_block = "", False

    for path, kind, text in blocks:
        pre = _prefix(path)
        if pre and pre != heading:
            text = f"{pre}\n\n{text}"
        if kind in (BLOCK_FENCE, BLOCK_TABLE):
            if buf.strip() and len(buf) + len(text) + 2 > room:
                flush()
            buf = f"{buf}\n\n{text}" if buf.strip() else text
            has_block = True
            if len(buf) >= room:
                flush()
            continue

        for piece in _split_body(text, room, overlap) or [text]:
            if buf.strip() and len(buf) + len(piece) + 2 > room:
                flush()
            buf = f"{buf}\n\n{piece}" if buf.strip() else piece
    flush()
    return pieces


def chunk_markdown_structured(text: str, chunk_size: int = 800, overlap: int = 150) -> List[Tuple[str, str]]:
    """-> list of (chunk_text, heading_path) for a markdown document. Same contract as chunk_text_structured."""
    if overlap >= chunk_size:
        overlap = max(0, chunk_size // 5)
    sections = parse_markdown_sections((text or "").lstrip("\ufeff"))
    chunks: List[Tuple[str, str]] = []
    for item in _merge_tiny_markdown_sections(sections, chunk_size):
        heading = _prefix(item["path"])
        room = max(200, chunk_size - len(heading) - 2)
        for body, has_block in _pack_markdown_blocks(item["blocks"], room, overlap, heading):
            if not has_block and len(body) < MIN_KEEP_CHARS:
                continue
            chunks.append((f"{heading}\n\n{body}" if heading else body, heading))
    return chunks
