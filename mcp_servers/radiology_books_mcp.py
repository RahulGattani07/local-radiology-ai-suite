"""Local radiology textbook library MCP (v2, 2026-12-17).

What changed from v1 and why:
- Printed page numbers (what a book's TOC/index says) are mapped to PDF page numbers
  (what the reader opens). v1 opened the PDF page with the printed number, which in
  most books lands on the wrong page because of front matter.
- Duplicate PDFs (same book saved twice) are detected and left out of results.
- Books split into several PDFs (e.g. "harrison 22e-0001-1068.pdf" + "harrison 22e index.pdf")
  are treated as one group, so an index entry resolves into the right part file.
- Back-of-book index detection starts at the TOC's "Index" bookmark when there is one,
  and is skipped on middle parts of a split book.
- Pages are read with pymupdf4llm (keeps tables such as grading/RADS tables as Markdown),
  falling back to plain text.
- Search expands common radiology synonyms and returns both PDF and printed page numbers.
"""

import hashlib
import os
import re
import sqlite3
from collections import Counter
from pathlib import Path

import pymupdf as fitz  # PyMuPDF: supports PDF, EPUB, TXT, XPS
from mcp.server.fastmcp import FastMCP

# Route PyMuPDF / pymupdf4llm notices to stderr: stdout is the MCP protocol channel.
try:
    fitz.set_messages(fd=2)
except Exception:
    pass

mcp = FastMCP("radiology-books-index")

BASE_DIR = Path(__file__).resolve().parent
BOOKS_DIR = Path(os.environ.get("RADIOLOGY_BOOKS_DIR", str(BASE_DIR.parent / "library")))
DB_PATH = BASE_DIR / "data" / "library_index.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
SUPPORTED_EXTS = {".pdf", ".epub", ".txt", ".md"}
INDEX_SCHEMA_VERSION = 2
READ_CHAR_CAP = 12000

# Split-book part files: "<name>-0001-1068.pdf" / "<name> 0001-1068.pdf"
SPLIT_PART_RE = re.compile(r"^(?P<base>.+?)[\s_\-]+(?P<a>\d{3,5})\s*-\s*(?P<b>\d{3,5})$")
SPLIT_INDEX_RE = re.compile(r"^(?P<base>.+?)[\s_\-]+index$", re.IGNORECASE)

# Small radiology synonym map: each query word also matches its partners.
SYNONYMS: dict[str, list[str]] = {
    "emphysema": ["centrilobular", "panlobular", "paraseptal", "emphysematous"],
    "bulla": ["bullae", "bullous", "bleb"],
    "septal": ["interlobular", "septa"],
    "nodule": ["nodules", "nodular"],
    "lymphadenopathy": ["lymph", "nodes", "adenopathy"],
    "node": ["nodes", "lymph"],
    "stenosis": ["narrowing", "stenotic"],
    "canal": ["spinal", "thecal"],
    "spondylosis": ["degenerative", "osteophyte", "spondylotic"],
    "disc": ["disk", "intervertebral"],
    "haemorrhage": ["hemorrhage", "bleed", "hematoma", "haematoma"],
    "hemorrhage": ["haemorrhage", "bleed", "hematoma", "haematoma"],
    "oesophagus": ["esophagus", "esophageal", "oesophageal"],
    "esophagus": ["oesophagus", "esophageal", "oesophageal"],
    "tumour": ["tumor", "neoplasm", "mass"],
    "tumor": ["tumour", "neoplasm", "mass"],
    "carcinoma": ["cancer", "malignancy", "neoplasm"],
    "infarct": ["infarction", "ischemia", "ischaemia", "stroke"],
    "calcified": ["calcification", "calcific"],
    "ggo": ["ground", "glass"],
    "consolidation": ["airspace"],
    "effusion": ["fluid"],
    "metastasis": ["metastases", "metastatic", "secondary"],
}


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS books (
            book_name TEXT PRIMARY KEY,
            rel_path TEXT,
            mtime REAL,
            page_count INTEGER,
            has_toc INTEGER
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS toc_fts USING fts5(
            book_name,
            entry_type,
            heading,
            page_num UNINDEXED,
            tokenize='porter unicode61'
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
            book_name,
            page_num UNINDEXED,
            content,
            tokenize='porter unicode61'
        )
        """
    )
    # v2 additions (safe on an old database: added only when missing)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(books)").fetchall()}
    for col, ddl in (
        ("content_hash", "TEXT"),
        ("duplicate_of", "TEXT"),
        ("group_name", "TEXT"),
        ("index_start_page", "INTEGER"),
        ("labels_version", "INTEGER"),
    ):
        if col not in cols:
            conn.execute(f"ALTER TABLE books ADD COLUMN {col} {ddl}")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS page_labels (
            book_name TEXT,
            pdf_page INTEGER,
            printed INTEGER,
            source TEXT,
            PRIMARY KEY (book_name, pdf_page)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_labels_printed ON page_labels(book_name, printed)")
    conn.commit()
    return conn


# ---------------------------------------------------------------------------
# Query handling
# ---------------------------------------------------------------------------

_STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "for", "to", "and", "or", "with", "without", "is", "are", "was", "were",
    "be", "what", "which", "who", "when", "how", "why", "does", "do", "did", "should", "would", "could", "can",
    "patient", "patients", "please", "tell", "me", "about", "according", "recommendation", "recommended",
    "recommend", "single", "there", "this", "that", "these", "those", "it", "its", "as", "at", "by", "from",
    "into", "than", "then", "vs", "versus", "per", "any", "some", "my", "our", "your",
}


def _tokens(query: str) -> list[str]:
    raw = re.findall(r"[A-Za-z0-9\-\+]+", query)
    kept = [t for t in raw if t.lower() not in _STOPWORDS]
    return (kept or raw)[:16]


def _sanitize_fts_query(query: str, joiner: str = " AND ") -> str:
    tokens = _tokens(query)
    if not tokens:
        return '""'
    return joiner.join(f'"{t}"' for t in tokens)


def _expanded_query(query: str) -> str:
    """Every word must match, but each word may match itself OR one of its synonyms."""
    tokens = _tokens(query)
    if not tokens:
        return '""'
    parts = []
    for t in tokens:
        alts = [t] + SYNONYMS.get(t.lower(), [])
        parts.append("(" + " OR ".join(f'"{a}"' for a in alts) + ")")
    return " AND ".join(parts)


# ---------------------------------------------------------------------------
# Book grouping, duplicates, page labels
# ---------------------------------------------------------------------------

def _group_name_for(file_stem: str) -> str | None:
    m = SPLIT_PART_RE.match(file_stem)
    if m:
        return m.group("base").strip().lower()
    m = SPLIT_INDEX_RE.match(file_stem)
    if m:
        return m.group("base").strip().lower()
    return None


def _content_hash(doc) -> str:
    h = hashlib.sha1()
    h.update(str(len(doc)).encode())
    taken = 0
    for pno in range(len(doc)):
        txt = (doc.load_page(pno).get_text("text") or "").strip()
        if txt:
            h.update(re.sub(r"\s+", " ", txt)[:2000].encode("utf-8", "ignore"))
            taken += 1
        if taken >= 25:
            break
    return h.hexdigest()


_EDGE_NUM_RE = re.compile(r"^(?:page\s+)?(\d{1,4})$", re.IGNORECASE)
_EDGE_NUM_IN_LINE_RE = re.compile(r"(?:^(\d{1,4})\s{1,}\S)|(?:\S\s{1,}(\d{1,4})$)")


def _printed_candidates(page_text: str) -> list[int]:
    """Numbers that look like a printed folio in the first/last lines of a page."""
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    if not lines:
        return []
    edge = lines[:3] + lines[-3:]
    out: list[int] = []
    for ln in edge:
        m = _EDGE_NUM_RE.match(ln)
        if m:
            out.append(int(m.group(1)))
            continue
        if len(ln) <= 90:  # running header like "1234  SECTION 5  Chest" or "Chest Imaging  412"
            m2 = _EDGE_NUM_IN_LINE_RE.search(ln)
            if m2:
                out.append(int(m2.group(1) or m2.group(2)))
    return out


def _build_label_map(page_texts: dict[int, str], pdf_labels: dict[int, str] | None = None) -> dict[int, tuple[int, str]]:
    """pdf_page -> (printed_page, source). Uses embedded PDF page labels when they are numeric,
    otherwise a robust local-offset vote over folio numbers found at page edges."""
    result: dict[int, tuple[int, str]] = {}
    if pdf_labels:
        numeric = {p: int(lb) for p, lb in pdf_labels.items() if lb and lb.isdigit()}
        if len(numeric) >= 0.5 * max(1, len(page_texts)):
            return {p: (n, "pdf_label") for p, n in numeric.items()}
    offsets: dict[int, list[int]] = {}
    for p, txt in page_texts.items():
        cands = _printed_candidates(txt)
        offs = [p - c for c in cands if 0 <= p - c <= 400]
        if offs:
            offsets[p] = offs
    if not offsets:
        return result
    pages = sorted(page_texts)
    keys = sorted(offsets)
    for p in pages:
        # vote within +-25 pages so offset changes (plates, front matter) are followed
        votes: Counter[int] = Counter()
        lo, hi = p - 25, p + 25
        for k in keys:
            if k < lo:
                continue
            if k > hi:
                break
            votes.update(offsets[k])
        if not votes:
            continue
        off, n = votes.most_common(1)[0]
        if n >= 3 and p - off >= 1:
            result[p] = (p - off, "folio_vote")
    return result


def _store_labels(conn: sqlite3.Connection, book_name: str, label_map: dict[int, tuple[int, str]]) -> int:
    conn.execute("DELETE FROM page_labels WHERE book_name = ?", (book_name,))
    conn.executemany(
        "INSERT OR REPLACE INTO page_labels (book_name, pdf_page, printed, source) VALUES (?, ?, ?, ?)",
        [(book_name, p, pr, src) for p, (pr, src) in label_map.items()],
    )
    conn.execute("UPDATE books SET labels_version = ? WHERE book_name = ?", (INDEX_SCHEMA_VERSION, book_name))
    return len(label_map)


def _books_in_group(conn: sqlite3.Connection, book_name: str) -> list[str]:
    row = conn.execute("SELECT group_name FROM books WHERE book_name = ?", (book_name,)).fetchone()
    if not row or not row[0]:
        return [book_name]
    return [r[0] for r in conn.execute(
        "SELECT book_name FROM books WHERE group_name = ? AND duplicate_of IS NULL ORDER BY book_name", (row[0],)
    ).fetchall()]


def _printed_to_pdf(conn: sqlite3.Connection, book_name: str, printed: int) -> list[tuple[str, int]]:
    """All (book file, pdf page) whose printed folio equals `printed` (searching the whole split group)."""
    hits: list[tuple[str, int]] = []
    for b in _books_in_group(conn, book_name):
        rows = conn.execute(
            "SELECT pdf_page FROM page_labels WHERE book_name = ? AND printed = ? ORDER BY pdf_page", (b, printed)
        ).fetchall()
        hits += [(b, r[0]) for r in rows]
    return hits


def _pdf_to_printed(conn: sqlite3.Connection, book_name: str, pdf_page: int) -> int | None:
    row = conn.execute(
        "SELECT printed FROM page_labels WHERE book_name = ? AND pdf_page = ?", (book_name, pdf_page)
    ).fetchone()
    return int(row[0]) if row else None


# ---------------------------------------------------------------------------
# Indexing
# ---------------------------------------------------------------------------

def _find_index_start(doc, toc: list) -> int | None:
    for level, title, page_num in toc:
        if title and page_num > 0 and re.fullmatch(r"\s*(subject\s+|general\s+)?index\s*", title, re.IGNORECASE):
            return int(page_num)
    return None


def _index_single_file(conn: sqlite3.Connection, file_path: Path, rel_path: str) -> tuple[int, int, str]:
    book_name = file_path.name
    conn.execute("DELETE FROM toc_fts WHERE book_name = ?", (book_name,))
    conn.execute("DELETE FROM pages_fts WHERE book_name = ?", (book_name,))
    conn.execute("DELETE FROM page_labels WHERE book_name = ?", (book_name,))

    ext = file_path.suffix.lower()
    toc_count = 0
    group = _group_name_for(file_path.stem)

    if ext in (".txt", ".md"):
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        chunks = [text[i:i + 4000] for i in range(0, len(text), 4000)] or [""]
        for idx, chunk in enumerate(chunks, start=1):
            conn.execute(
                "INSERT INTO pages_fts (book_name, page_num, content) VALUES (?, ?, ?)",
                (book_name, idx, chunk),
            )
            for heading in re.findall(r"^#{1,4}\s+(.+)$", chunk, flags=re.MULTILINE):
                conn.execute(
                    "INSERT INTO toc_fts (book_name, entry_type, heading, page_num) VALUES (?, ?, ?, ?)",
                    (book_name, "heading", heading.strip(), idx),
                )
                toc_count += 1
        conn.execute(
            "REPLACE INTO books (book_name, rel_path, mtime, page_count, has_toc, content_hash, duplicate_of, group_name, index_start_page, labels_version) "
            "VALUES (?, ?, ?, ?, ?, ?, NULL, ?, NULL, ?)",
            (book_name, rel_path, file_path.stat().st_mtime, len(chunks), 1 if toc_count else 0,
             hashlib.sha1(text[:50000].encode("utf-8", "ignore")).hexdigest(), group, INDEX_SCHEMA_VERSION),
        )
        return len(chunks), toc_count, "indexed"

    doc = fitz.open(file_path)
    page_count = len(doc)
    chash = _content_hash(doc)
    dup = conn.execute(
        "SELECT book_name FROM books WHERE content_hash = ? AND book_name != ? AND duplicate_of IS NULL", (chash, book_name)
    ).fetchone()
    if dup:
        conn.execute(
            "REPLACE INTO books (book_name, rel_path, mtime, page_count, has_toc, content_hash, duplicate_of, group_name, index_start_page, labels_version) "
            "VALUES (?, ?, ?, ?, 0, ?, ?, ?, NULL, ?)",
            (book_name, rel_path, file_path.stat().st_mtime, page_count, chash, dup[0], group, INDEX_SCHEMA_VERSION),
        )
        doc.close()
        return page_count, 0, f"duplicate of {dup[0]} (skipped)"

    toc = doc.get_toc()
    for level, title, page_num in toc:
        if title and page_num > 0:
            conn.execute(
                "INSERT INTO toc_fts (book_name, entry_type, heading, page_num) VALUES (?, ?, ?, ?)",
                (book_name, f"toc_L{level}", title.strip(), int(page_num)),
            )
            toc_count += 1

    index_start = _find_index_start(doc, toc)
    is_split_middle = bool(SPLIT_PART_RE.match(file_path.stem))
    is_index_file = bool(SPLIT_INDEX_RE.match(file_path.stem))
    if index_start is None and not is_split_middle:
        index_start = 1 if is_index_file else int(page_count * 0.88)

    page_texts: dict[int, str] = {}
    pdf_labels: dict[int, str] = {}
    for pno in range(page_count):
        page = doc.load_page(pno)
        page_text = page.get_text("text") or ""
        try:
            lbl = page.get_label()
            if lbl:
                pdf_labels[pno + 1] = lbl
        except Exception:
            pass
        if not page_text.strip():
            continue
        page_texts[pno + 1] = page_text
        conn.execute(
            "INSERT INTO pages_fts (book_name, page_num, content) VALUES (?, ?, ?)",
            (book_name, pno + 1, page_text),
        )
        if index_start is not None and pno + 1 >= index_start:
            first_lines = page_text[:200].lower()
            is_index_page = is_index_file or ("index" in first_lines) or (len(re.findall(r",\s*\d{2,4}", page_text)) >= 12)
            if is_index_page:
                for line in page_text.splitlines():
                    line = line.strip()
                    if 4 <= len(line) <= 160 and re.search(r"\d+", line):
                        conn.execute(
                            "INSERT INTO toc_fts (book_name, entry_type, heading, page_num) VALUES (?, ?, ?, ?)",
                            (book_name, "book_index", line, pno + 1),
                        )
                        toc_count += 1

    doc.close()
    conn.execute(
        "REPLACE INTO books (book_name, rel_path, mtime, page_count, has_toc, content_hash, duplicate_of, group_name, index_start_page, labels_version) "
        "VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?, NULL)",
        (book_name, rel_path, file_path.stat().st_mtime, page_count, 1 if toc_count else 0, chash, group, index_start),
    )
    _store_labels(conn, book_name, _build_label_map(page_texts, pdf_labels))
    return page_count, toc_count, "indexed"


def upgrade_existing_index(only_book: str = "") -> str:
    """Add v2 data (page labels, groups, duplicate flags) to an index built by v1, without
    re-extracting text: page text already stored in pages_fts is reused. Safe to re-run."""
    conn = _get_conn()
    books = conn.execute("SELECT book_name, rel_path, page_count FROM books ORDER BY rel_path").fetchall()
    report: list[str] = []
    for book_name, rel_path, page_count in books:
        if only_book and only_book.lower() not in book_name.lower():
            continue
        stem = Path(book_name).stem
        group = _group_name_for(stem)
        # duplicate check on stored text (same page count + same first 25 text pages)
        rows = conn.execute(
            "SELECT page_num, content FROM pages_fts WHERE book_name = ? ORDER BY CAST(page_num AS INTEGER)", (book_name,)
        ).fetchall()
        h = hashlib.sha1()
        h.update(str(page_count).encode())
        for _, txt in rows[:25]:
            h.update(re.sub(r"\s+", " ", txt.strip())[:2000].encode("utf-8", "ignore"))
        chash = h.hexdigest()
        dup = conn.execute(
            "SELECT book_name FROM books WHERE content_hash = ? AND book_name != ? AND duplicate_of IS NULL", (chash, book_name)
        ).fetchone()
        conn.execute(
            "UPDATE books SET content_hash = ?, group_name = ?, duplicate_of = ? WHERE book_name = ?",
            (chash, group, dup[0] if dup else None, book_name),
        )
        if dup:
            report.append(f"- {book_name}: duplicate of {dup[0]} (hidden from results)")
            continue
        # index entries wrongly taken from the end of a middle part of a split book
        if SPLIT_PART_RE.match(stem):
            n = conn.execute("SELECT count(*) FROM toc_fts WHERE book_name = ? AND entry_type = 'book_index'", (book_name,)).fetchone()[0]
            if n:
                conn.execute("DELETE FROM toc_fts WHERE book_name = ? AND entry_type = 'book_index'", (book_name,))
                report.append(f"- {book_name}: removed {n} false index entries (middle part of a split book)")
        pdf_labels: dict[int, str] = {}
        fp = BOOKS_DIR / rel_path if rel_path else None
        if fp and fp.exists() and fp.suffix.lower() == ".pdf":
            try:
                d = fitz.open(fp)
                for pno in range(len(d)):
                    lbl = d.load_page(pno).get_label()
                    if lbl:
                        pdf_labels[pno + 1] = lbl
                d.close()
            except Exception:
                pdf_labels = {}
        texts = {int(p): t for p, t in rows}
        n_labels = _store_labels(conn, book_name, _build_label_map(texts, pdf_labels))
        report.append(f"- {book_name}: {n_labels}/{len(texts)} pages mapped to printed page numbers")
        conn.commit()
    conn.commit()
    conn.close()
    return "\n".join(report) or "Nothing to upgrade."


@mcp.tool()
def reindex_library(full: bool = False) -> str:
    """
    Incrementally index new or changed PDF, EPUB, Markdown and TXT books in C:/Reporting/library
    (TOC, back-of-book index, full text, printed->PDF page map, duplicate and split-book detection).
    Books indexed by the old version are upgraded in place (page map added) without re-reading text.
    Set full=True to re-extract everything from scratch.
    """
    if not BOOKS_DIR.exists():
        return f"Library folder not found: {BOOKS_DIR}"

    conn = _get_conn()
    existing = {
        row[0]: (row[1], row[2])
        for row in conn.execute("SELECT book_name, mtime, labels_version FROM books").fetchall()
    }
    found_files = {
        p.name: p
        for p in BOOKS_DIR.rglob("*")
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    }

    removed = 0
    for old_name in set(existing.keys()) - set(found_files.keys()):
        conn.execute("DELETE FROM books WHERE book_name = ?", (old_name,))
        conn.execute("DELETE FROM toc_fts WHERE book_name = ?", (old_name,))
        conn.execute("DELETE FROM pages_fts WHERE book_name = ?", (old_name,))
        conn.execute("DELETE FROM page_labels WHERE book_name = ?", (old_name,))
        removed += 1
    conn.commit()

    indexed, skipped, errors, to_upgrade = [], 0, [], []
    # originals before copies, so the first-seen file stays the primary
    for name, path in sorted(found_files.items(), key=lambda kv: (len(kv[0]), kv[0])):
        mtime = path.stat().st_mtime
        if not full and name in existing and abs((existing[name][0] or 0) - mtime) < 1.0:
            if existing[name][1] != INDEX_SCHEMA_VERSION:
                to_upgrade.append(name)
            else:
                skipped += 1
            continue
        try:
            rel_path = str(path.relative_to(BOOKS_DIR))
            pages, toc_entries, status = _index_single_file(conn, path, rel_path)
            conn.commit()
            indexed.append(f"- {name}: {pages} pages, {toc_entries} TOC/index entries ({status})")
        except Exception as exc:
            errors.append(f"- {name}: ERROR ({exc})")
    conn.commit()
    conn.close()

    upgraded = ""
    if to_upgrade:
        upgraded = "\n".join(upgrade_existing_index(b) for b in to_upgrade)

    summary = [
        f"Library folder: {BOOKS_DIR}",
        f"Newly indexed: {len(indexed)} | Upgraded to v2: {len(to_upgrade)} | Unchanged: {skipped} | Removed: {removed}",
    ]
    if indexed:
        summary.append("\nIndexed:\n" + "\n".join(indexed))
    if upgraded:
        summary.append("\nUpgraded:\n" + upgraded)
    if errors:
        summary.append("\nErrors:\n" + "\n".join(errors))
    return "\n".join(summary)


def _book_filter_clause(table_name: str, book_filter: str) -> tuple[str, list[str]]:
    """Match book_name or subfolder rel_path, and always hide duplicate copies."""
    clause = f" AND {table_name}.book_name NOT IN (SELECT book_name FROM books WHERE duplicate_of IS NOT NULL)"
    if not book_filter.strip():
        return clause, []
    pat = f"%{book_filter.strip().lower()}%"
    clause += (
        f" AND (lower({table_name}.book_name) LIKE ? OR lower({table_name}.book_name) IN "
        f"(SELECT lower(book_name) FROM books WHERE lower(rel_path) LIKE ?))"
    )
    return clause, [pat, pat]


@mcp.tool()
def list_library_books(category_filter: str = "") -> str:
    """
    List indexed radiology textbooks and reference medical texts in C:/Reporting/library.
    Optional category_filter matches folder/path or filename (e.g. 'radiology books' or 'reference medical text').
    """
    conn = _get_conn()
    sql = "SELECT book_name, rel_path, page_count, has_toc, duplicate_of, group_name FROM books"
    params: list[str] = []
    if category_filter.strip():
        pat = f"%{category_filter.strip().lower()}%"
        sql += " WHERE lower(rel_path) LIKE ? OR lower(book_name) LIKE ?"
        params.extend([pat, pat])
    sql += " ORDER BY rel_path, book_name"
    rows = conn.execute(sql, params).fetchall()
    label_counts = dict(conn.execute("SELECT book_name, count(*) FROM page_labels GROUP BY book_name").fetchall())
    conn.close()
    if not rows:
        if category_filter.strip():
            return f"No indexed books matching '{category_filter}'."
        return "No books indexed yet. Add PDFs/EPUBs/MDs to C:/Reporting/library and run reindex_library."
    lines = []
    for book_name, rel_path, page_count, has_toc, dup, group in rows:
        parent = Path(rel_path).parent.as_posix() if rel_path else ""
        cat_tag = f"[{parent}] " if parent and parent != "." else ""
        extra = []
        if dup:
            extra.append(f"DUPLICATE of {dup}, hidden")
        if group:
            extra.append(f"part of '{group}'")
        if label_counts.get(book_name):
            extra.append(f"{label_counts[book_name]} pages mapped to printed numbers")
        lines.append(
            f"- {cat_tag}{book_name} ({page_count} pages | TOC/Index: {'Yes' if has_toc else 'No'}"
            + (" | " + "; ".join(extra) if extra else "") + ")"
        )
    return "\n".join(lines)


def _resolve_index_line(conn: sqlite3.Connection, book_name: str, heading: str) -> list[str]:
    """Turn the printed page numbers inside a back-of-book index line into PDF pages."""
    nums = [int(n) for n in re.findall(r"(?<![\d.])(\d{1,4})(?:[-\u2013]\d{1,4})?(?:[tfb])?(?![\d.])", heading)]
    out: list[str] = []
    for n in nums[:6]:
        hits = _printed_to_pdf(conn, book_name, n)
        if hits:
            out.append("; ".join(f"printed p.{n} -> {b} PDF p.{p}" for b, p in hits[:2]))
        else:
            out.append(f"printed p.{n} -> PDF page unknown (use find_in_library to locate the text)")
    return out


@mcp.tool()
def search_book_indexes(query: str, book_filter: str = "", limit: int = 15) -> str:
    """
    Search chapter/section headings (TOC bookmarks, which already point to PDF pages) and
    back-of-book index entries (printed page numbers, converted here to PDF pages).
    Always pass the PDF page shown to read_book_pages.
    """
    conn = _get_conn()
    filter_sql, filter_params = _book_filter_clause("toc_fts", book_filter)
    rows = []
    for q in (_sanitize_fts_query(query, " AND "), _expanded_query(query), _sanitize_fts_query(query, " OR ")):
        sql = """
            SELECT toc_fts.book_name, toc_fts.entry_type, toc_fts.heading, toc_fts.page_num
            FROM toc_fts
            WHERE toc_fts MATCH ?
        """ + filter_sql + " ORDER BY bm25(toc_fts) LIMIT ?"
        try:
            rows = conn.execute(sql, [q, *filter_params, limit]).fetchall()
        except sqlite3.OperationalError:
            rows = []
        if rows:
            break
    if not rows:
        conn.close()
        return f"No TOC/Index matches for '{query}'. Try find_in_library or search_textbooks for full-text search."
    out = []
    for book, etype, heading, page in rows:
        if etype == "book_index":
            resolved = _resolve_index_line(conn, book, heading)
            out.append(f"- [{book} | index entry] {heading}\n    " + "\n    ".join(resolved or ["no page numbers in entry"]))
        else:
            printed = _pdf_to_printed(conn, book, int(page))
            pr = f", printed p.{printed}" if printed else ""
            out.append(f"- [{book} | {etype} | PDF p.{page}{pr}] {heading}")
    conn.close()
    return "\n".join(out)


@mcp.tool()
def search_textbooks(query: str, book_filter: str = "", limit: int = 10) -> str:
    """
    Full-text BM25 search across indexed radiology books and reference texts (synonym-aware).
    book_filter matches book filename or subfolder (e.g. 'radiology books' or 'reference medical text').
    Returns book, PDF page (plus printed page when known) and an excerpt.
    """
    conn = _get_conn()
    filter_sql, filter_params = _book_filter_clause("pages_fts", book_filter)
    sql = """
        SELECT pages_fts.book_name, pages_fts.page_num, snippet(pages_fts, 2, '[', ']', ' ... ', 32)
        FROM pages_fts
        WHERE pages_fts MATCH ?
    """ + filter_sql + " ORDER BY bm25(pages_fts) LIMIT ?"
    rows = []
    for q in (_sanitize_fts_query(query, " AND "), _expanded_query(query), _sanitize_fts_query(query, " OR ")):
        try:
            rows = conn.execute(sql, [q, *filter_params, limit]).fetchall()
        except sqlite3.OperationalError:
            rows = []
        if rows:
            break
    if not rows:
        conn.close()
        return f"No full-text matches for '{query}'."
    out = []
    for book, page, snip in rows:
        printed = _pdf_to_printed(conn, book, int(page))
        pr = f" (printed p.{printed})" if printed else ""
        out.append(f"**{book} - PDF page {page}{pr}**\n{snip.replace(chr(10), ' ')}")
    conn.close()
    return "\n\n".join(out)


_REF_LIST_RE = re.compile(r"\bet al\b|\b(?:19|20)\d\d\s*;\s*\d|\bdoi\b|\bJ\s+[A-Z][a-z]+\b")


def _rank_pages(conn: sqlite3.Connection, query: str, book_filter: str, limit: int) -> list[tuple[tuple[str, int], dict]]:
    """Combined text + heading/index ranking. Pages that are mostly a reference list are down-weighted."""
    scored: dict[tuple[str, int], dict] = {}
    f_sql, f_params = _book_filter_clause("pages_fts", book_filter)
    for weight, q in ((3.0, _sanitize_fts_query(query, " AND ")), (2.0, _expanded_query(query)), (1.0, _sanitize_fts_query(query, " OR "))):
        try:
            rows = conn.execute(
                "SELECT pages_fts.book_name, pages_fts.page_num, bm25(pages_fts), "
                "snippet(pages_fts, 2, '[', ']', ' ... ', 24), substr(pages_fts.content, 1, 6000) "
                "FROM pages_fts WHERE pages_fts MATCH ?" + f_sql + " ORDER BY bm25(pages_fts) LIMIT ?",
                [q, *f_params, limit * 2],
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
        for book, page, bm, snip, content in rows:
            key = (book, int(page))
            score = weight * (1.0 + max(0.0, -float(bm)) / 10.0)
            if len(_REF_LIST_RE.findall(content or "")) > 8:
                score *= 0.35  # bibliography page: rarely the page that states the criterion
            ent = scored.setdefault(key, {"score": 0.0, "why": set(), "snip": snip})
            ent["score"] += score
            ent["why"].add("text")
        if len(scored) >= limit:
            break

    t_sql, t_params = _book_filter_clause("toc_fts", book_filter)
    try:
        trows = conn.execute(
            "SELECT toc_fts.book_name, toc_fts.entry_type, toc_fts.heading, toc_fts.page_num FROM toc_fts WHERE toc_fts MATCH ?"
            + t_sql + " ORDER BY bm25(toc_fts) LIMIT ?",
            [_expanded_query(query), *t_params, limit],
        ).fetchall()
    except sqlite3.OperationalError:
        trows = []
    for book, etype, heading, page in trows:
        targets: list[tuple[str, int]] = []
        if etype == "book_index":
            for n in [int(x) for x in re.findall(r"(?<![\d.])(\d{1,4})(?![\d.])", heading)][:4]:
                targets += _printed_to_pdf(conn, book, n)[:1]
        else:
            targets.append((book, int(page)))
        for b, p in targets:
            ent = scored.setdefault((b, p), {"score": 0.0, "why": set(), "snip": heading})
            ent["score"] += 2.5
            ent["why"].add("index" if etype == "book_index" else "heading")
    return sorted(scored.items(), key=lambda kv: -kv[1]["score"])[:limit]


@mcp.tool()
def find_in_library(query: str, book_filter: str = "radiology books", limit: int = 8) -> str:
    """
    One-call library lookup: combines heading/index hits and full-text hits, removes
    duplicates, and returns the best PDF pages to read next with read_book_pages.
    Use this first for any criterion, grade, threshold or imaging sign.
    """
    conn = _get_conn()
    best = _rank_pages(conn, query, book_filter, limit)
    if not best:
        conn.close()
        return f"Nothing found for '{query}'. Try other words (e.g. the sign's name, the classification name) or book_filter=''."
    out = []
    for (book, page), ent in best:
        printed = _pdf_to_printed(conn, book, page)
        pr = f", printed p.{printed}" if printed else ""
        out.append(
            f"- {book} | PDF p.{page}{pr} | via {'+'.join(sorted(ent['why']))}\n    {str(ent['snip']).replace(chr(10), ' ')[:300]}"
        )
    conn.close()
    return "Read the top 1-2 with read_book_pages (PDF page numbers):\n" + "\n".join(out)


def retrieve_passages(query: str, book_filter: str = "", max_pages: int = 3, chars_per_page: int = 2400) -> list[dict]:
    """Deterministic retrieval for the local model (no tool loop): best pages, each cut to the
    window around the query terms, from the text already stored in the index."""
    conn = _get_conn()
    best = _rank_pages(conn, query, book_filter, max(max_pages * 2, 6))
    terms = [t.lower() for t in _tokens(query) if len(t) >= 2]
    out: list[dict] = []
    seen_books: dict[str, int] = {}
    for (book, page), ent in best:
        if len(out) >= max_pages:
            break
        if seen_books.get(book, 0) >= 2:
            continue
        row = conn.execute(
            "SELECT content FROM pages_fts WHERE book_name = ? AND page_num = ?", (book, page)
        ).fetchone()
        text = re.sub(r"\s+", " ", (row[0] if row else "") or "").strip()
        if not text:
            continue
        low = text.lower()
        # whole-word matches (so "ct" does not hit "fact"); rarer terms weigh more
        occ = sorted((m.start(), t) for t in terms for m in re.finditer(r"(?<![a-z0-9])" + re.escape(t), low))
        start, best_n = 0, -1
        for pos, _ in occ:
            cand = max(0, pos - chars_per_page // 4)
            window = {t for q, t in occ if cand <= q < cand + chars_per_page}
            n = len(window) * 100 + sum(1 for q, _ in occ if cand <= q < cand + chars_per_page)
            if n > best_n:
                start, best_n = cand, n
        excerpt = text[start:start + chars_per_page]
        printed = _pdf_to_printed(conn, book, page)
        out.append({"book": book, "pdf_page": page, "printed_page": printed, "excerpt": excerpt})
        seen_books[book] = seen_books.get(book, 0) + 1
    conn.close()
    return out


@mcp.tool()
def resolve_printed_page(book_filename: str, printed_page: int) -> str:
    """Convert a printed page number (from a book's index, a citation or a TOC) to the PDF page(s) to open."""
    conn = _get_conn()
    hits = _printed_to_pdf(conn, book_filename, int(printed_page))
    conn.close()
    if not hits:
        return f"No PDF page found with printed number {printed_page} in '{book_filename}' (or its split parts)."
    return "\n".join(f"- {b}: PDF p.{p}" for b, p in hits)


def _page_markdown(file_path: Path, pages_1based: list[int]) -> dict[int, str]:
    """Layout-aware text (tables kept as Markdown) via pymupdf4llm; plain text as fallback."""
    out: dict[int, str] = {}
    try:
        import contextlib
        import sys

        import pymupdf4llm  # installed in .venv

        # MCP stdio servers must never print to stdout (it is the protocol channel);
        # pymupdf4llm prints parser notes, so send them to stderr.
        with contextlib.redirect_stdout(sys.stderr):
            chunks = pymupdf4llm.to_markdown(str(file_path), pages=[p - 1 for p in pages_1based], page_chunks=True, show_progress=False)
        for ch in chunks:
            meta = ch.get("metadata") or {}
            pno = meta.get("page") or meta.get("page_number")
            if pno is not None:
                out[int(pno) if int(pno) in pages_1based else int(pno) + 1] = ch.get("text") or ""
        if out and all(p in out for p in pages_1based):
            return out
    except Exception:
        out = {}
    doc = fitz.open(file_path)
    for p in pages_1based:
        if 1 <= p <= len(doc):
            out[p] = doc.load_page(p - 1).get_text("text").strip()
    doc.close()
    return out


@mcp.tool()
def read_book_pages(book_filename: str, start_page: int, end_page: int, page_kind: str = "pdf") -> str:
    """
    Read pages from an indexed textbook (max 5 pages per call). page_kind="pdf" (default) uses the PDF page
    numbers returned by the search tools; page_kind="printed" converts printed book page numbers first.
    Tables are kept as Markdown so grading/criteria tables stay readable.
    """
    conn = _get_conn()
    row = conn.execute(
        "SELECT rel_path, duplicate_of FROM books WHERE lower(book_name) = lower(?)", (book_filename,)
    ).fetchone()
    if row and row[1]:
        book_filename = row[1]
        row = conn.execute("SELECT rel_path, duplicate_of FROM books WHERE lower(book_name) = lower(?)", (book_filename,)).fetchone()
    if not row:
        conn.close()
        return f"Book '{book_filename}' not found in index. Run list_library_books first."

    start_p = max(1, int(start_page))
    end_p = min(start_p + 4, max(start_p, int(end_page)))
    target_book = book_filename
    if page_kind.lower().startswith("print"):
        s_hits = _printed_to_pdf(conn, book_filename, start_p)
        if not s_hits:
            conn.close()
            return f"Printed page {start_p} not found in '{book_filename}'. Use find_in_library to locate the text."
        target_book, s_pdf = s_hits[0]
        span = end_p - start_p
        start_p, end_p = s_pdf, s_pdf + span
        row = conn.execute("SELECT rel_path, duplicate_of FROM books WHERE book_name = ?", (target_book,)).fetchone()

    file_path = BOOKS_DIR / row[0]
    if not file_path.exists():
        conn.close()
        return f"File missing on disk: {file_path}"

    if file_path.suffix.lower() in (".txt", ".md"):
        conn.close()
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        chunks = [text[i:i + 4000] for i in range(0, len(text), 4000)]
        selected = chunks[start_p - 1:end_p]
        return "\n\n".join(
            f"--- {target_book} (Section {start_p + i}) ---\n{c}"
            for i, c in enumerate(selected)
        )

    doc = fitz.open(file_path)
    end_p = min(end_p, len(doc))
    doc.close()
    pages = list(range(start_p, end_p + 1))
    texts = _page_markdown(file_path, pages)
    out = []
    for p in pages:
        printed = _pdf_to_printed(conn, target_book, p)
        pr = f", printed p.{printed}" if printed else ""
        out.append(f"--- {target_book} (PDF page {p}{pr}) ---\n{texts.get(p, '').strip()}")
    conn.close()
    joined = "\n\n".join(out)
    if len(joined) > READ_CHAR_CAP:
        joined = joined[:READ_CHAR_CAP] + f"\n[...cut at {READ_CHAR_CAP} chars; read fewer pages for the rest]"
    return joined


if __name__ == "__main__":
    mcp.run(transport="stdio")
