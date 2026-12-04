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
