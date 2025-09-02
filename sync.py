import os
import re
import difflib
import string
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any

# ========= Paths =========
ROOT = Path(".").resolve()
README_PATH = ROOT / "README.md"
COLLECTIONS_DIR = ROOT / "collections"
PAPERS_DIR = ROOT / "papers"
TEMPLATE_PATH = ROOT / "paper-template.md"

# ========= Parsing rules =========
SECTION_TITLE_RE = re.compile(r"^##\s*Paper Reading List\s*$", re.IGNORECASE)
SEP_RE = re.compile(r"^\|\s*:?-{3,}.*\|\s*$")
HEADER6_RE = re.compile(
    r"^\|\s*No\.\s*\|\s*Title\s*\|\s*Year\s*\|\s*Date\s*\|\s*Status\s*\|\s*Tag\s*\|\s*$"
)

# Priority (higher wins)
STATUS_PRIORITY: Dict[str, int] = {"🧠": 1, "📝": 2, "📖": 3, "✅": 4, "🔁": 5, "💤": 0, "❌": 0}
TAG_PRIORITY: Dict[str, int] = {"📰": 1, "👀": 2, "⭐": 3, "💎": 4}

# Similar-title alert threshold (loose entries vs existing table rows)
SIMILARITY_THRESHOLD = 0.92

def log(msg: str) -> None:
    print(f"[sync] {msg}")

def load_template() -> str:
    """Load note template; fall back to a minimal default if missing."""
    if TEMPLATE_PATH.exists():
        return TEMPLATE_PATH.read_text(encoding="utf-8")
    log(f"WARNING: '{TEMPLATE_PATH}' not found. Using a minimal default template.")
    return "# {title}\n\n- Year: {year}\n- Date: {date}\n\n## Notes\n\n"

def normalize_text(s: str) -> str:
    """Normalize common full-width punctuation and whitespace; trim trailing spaces per line."""
    rep = {
        "｜": "|", "—": "-", "–": "-",
        "“": "\"", "”": "\"", "’": "'",
        "：": ":", "，": ",", "（": "(", "）": ")",
        "\u00a0": " ",
    }
    for k, v in rep.items():
        s = s.replace(k, v)
    return "\n".join(line.rstrip() for line in s.splitlines())

def sanitize_filename(title: str) -> str:
    """Slugify title to 'paper-name.md' (ascii/number + dashes)."""
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (title or "").lower()).strip("-")
    if not slug:
        slug = "paper"
    return slug + ".md"

def key_of_title(title: str) -> str:
    """Global dedup key = slug without '.md'."""
    return sanitize_filename(title)[:-3]

def strip_markdown_link(text: str) -> str:
    """Turn '[text](url)' into 'text'."""
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)

def rel_link(title: str, from_file: Path) -> str:
    """Relative link from 'from_file' to papers/<slug>.md (works for nested paths)."""
    target = PAPERS_DIR / sanitize_filename(title)
    rel = os.path.relpath(target, start=from_file.parent)
    return rel.replace(os.sep, "/")

def linked_title_cell(title: str, from_file: Path) -> str:
    return f"[{title}]({rel_link(title, from_file)})"

def parse_date(d: str) -> Optional[datetime]:
    try:
        return datetime.strptime(d, "%Y-%m-%d")
    except Exception:
        return None

def ensure_note_file(title: str, year: str, date: str, template: str) -> None:
    """Create note file under papers/ if not exists, using template placeholders."""
    PAPERS_DIR.mkdir(parents=True, exist_ok=True)
    path = PAPERS_DIR / sanitize_filename(title)
    if not path.exists():
        content = (
            template.replace("{title}", title)
            .replace("{year}", year or "TODO")
            .replace("{date}", date or "TODO")
        )
        path.write_text(content, encoding="utf-8")
        log(f"Created: {path.relative_to(ROOT)}")

# ========= Fuzzy title matching (for loose entries only) =========
_PUNCT_TABLE = str.maketrans("", "", string.punctuation)

def normalize_title_for_match(title: str) -> str:
    """Lowercase, strip punctuation, collapse spaces (does not affect display/filenames)."""
    t = (title or "").lower()
    t = t.translate(_PUNCT_TABLE)
    t = re.sub(r"\s+", " ", t).strip()
    return t

def title_similarity(a: str, b: str) -> float:
    na, nb = normalize_title_for_match(a), normalize_title_for_match(b)
    if not na or not nb:
        return 0.0
    return difflib.SequenceMatcher(a=na, b=nb).ratio()

def warn_similar(new_title: str, exist_title: str, new_meta: Dict[str, str], exist_meta: Dict[str, str], src_path: Path) -> None:
    ny, ey = new_meta.get("year", ""), exist_meta.get("year", "")
    sim = title_similarity(new_title, exist_title)
    log(f"[ALERT] Possible similar titles (≈{sim:.3f}):")
    log(f"        new(loose):   “{new_title}”  year={ny or '??'}  source={src_path.relative_to(ROOT)}")
    log(f"        exist(table): “{exist_title}”  year={ey or '??'}  source=README/collections")

# ========= Parse a single 6-col row =========
def parse_row6(line: str) -> Optional[Dict[str, str]]:
    s = line.strip()
    if not (s.startswith("|") and s.endswith("|")):
        return None
    if SEP_RE.match(s):
        return None
    cells = [c.strip() for c in s.split("|")[1:-1]]
    if len(cells) < 6:
        return None
    no, title_cell, year, date, status, tag = cells[:6]
    if not re.fullmatch(r"\d+", no):
        return None
    title = strip_markdown_link(title_cell) if "](" in title_cell else title_cell
    return {"title": title, "year": year, "date": date, "status": status, "tag": tag}

# ========= Parse loose entries (title [+ optional year]) for collections only =========
def parse_loose_entries(lines: List[str], after_idx: int) -> Tuple[List[Dict[str, str]], int]:
    """
    Consume free-form lines after a table block until blank line / next table / header.
    Supported patterns:
      - 'Title 2025'
      - 'Title, 2025'
      - 'Title'
    Returns (loose_records, stop_idx).
    """
    out: List[Dict[str, str]] = []
    i = after_idx
    n = len(lines)
    while i < n:
        raw = lines[i].strip()
        if not raw:
            break
        if raw.startswith("|") or raw.startswith("#"):
            break
        m = re.search(r"^(.*?)(?:,\s+|\s+)(\d{4})$", raw)  # title + year
        if m:
            title = strip_markdown_link(m.group(1).strip())
            year = m.group(2)
            if title:
                out.append({"title": title, "year": year, "date": "", "status": "", "tag": ""})
        else:
            title = strip_markdown_link(raw)
            if title:
                out.append({"title": title, "year": "", "date": "", "status": "", "tag": ""})
        i += 1
    return out, i

# ========= Parse multiple table blocks =========
def parse_table6_blocks(md_text: str, is_readme: bool) -> Tuple[List[Dict[str, Any]], List[str], str]:
    """
    Scan markdown text and return all 6-col table blocks.
    Returns (blocks, lines, raw_text)
      block: dict with indices (header_idx, sep_idx, data_start, data_end, loose_end) and 'rows' (data lines only).
    """
    text = normalize_text(md_text)
    lines = text.splitlines()
    n = len(lines)

    # If README has a '## Paper Reading List' section header, scan after it.
    start_scan = 0
    if is_readme:
        for i, line in enumerate(lines):
            if SECTION_TITLE_RE.match(line.strip()):
                start_scan = i + 1
                break

    blocks: List[Dict[str, Any]] = []
    i = start_scan
    while i < n:
        line = lines[i].strip()
        if HEADER6_RE.match(line):
            header_idx = i
            sep_idx = header_idx + 1 if header_idx + 1 < n and SEP_RE.match(lines[header_idx + 1].strip()) else None
            data_start = (sep_idx + 1) if sep_idx is not None else (header_idx + 1)

            # data region: consecutive lines starting with '|' and not a separator
            j = data_start
            while j < n and lines[j].strip().startswith("|") and not SEP_RE.match(lines[j].strip()):
                j += 1
            data_end = j

            # loose region: until blank / next table / header
            k = data_end
            while k < n:
                s = lines[k].strip()
                if not s or s.startswith("|") or s.startswith("#"):
                    break
                k += 1
            loose_end = k

            rows = lines[data_start:data_end]
            blocks.append({
                "header_idx": header_idx,
                "sep_idx": sep_idx,
                "data_start": data_start,
                "data_end": data_end,
                "loose_end": loose_end,
                "rows": rows,
            })
            i = loose_end
        else:
            i += 1

    return blocks, lines, md_text

# ========= Collect tables from a file (may contain multiple blocks) =========
def collect_records_multi(path: Path, is_readme: bool) -> Tuple[List[Dict[str, Any]], Tuple[List[str], str, List[Dict[str, Any]]]]:
    """
    Returns (tables, ctx)
      tables: list of { "recs_table": [record], "loose": [record], "block": {...} }
      ctx: (lines, raw_text, blocks)
    """
    raw = path.read_text(encoding="utf-8")
    blocks, lines, raw_text = parse_table6_blocks(raw, is_readme=is_readme)
    if not blocks:
        log(f"NO 6-col table found in {path.relative_to(ROOT)}")
        return [], (lines, raw_text, [])

    tables: List[Dict[str, Any]] = []
    for b in blocks:
        recs_table: List[Dict[str, str]] = []
        for r in b["rows"]:
            pr = parse_row6(r)
            if pr:
                recs_table.append(pr)

        loose: List[Dict[str, str]] = []
        if not is_readme:
            loose, _ = parse_loose_entries(lines, b["data_end"])
            if loose:
                log(f"{path.relative_to(ROOT)}: parsed {len(loose)} loose entries after block@{b['header_idx']}")

        tables.append({"recs_table": recs_table, "loose": loose, "block": b})

    return tables, (lines, raw_text, blocks)

# ========= Merge rules =========
def better_status(a: str, b: str) -> str:
    return a if STATUS_PRIORITY.get(a, -1) >= STATUS_PRIORITY.get(b, -1) else b

def better_tag(a: str, b: str) -> str:
    return a if TAG_PRIORITY.get(a, -1) >= TAG_PRIORITY.get(b, -1) else b

def better_date(a: str, b: str) -> str:
    pa, pb = parse_date(a or ""), parse_date(b or "")
    if pb and (not pa or pb > pa):
        return b
    return a

def merge_two(a: Dict[str, str], b: Dict[str, str]) -> Dict[str, str]:
    """
    Symmetric merge:
      - Status/Tag: keep the one with higher priority
      - Date: keep the newer (YYYY-MM-DD)
      - Year: fill if missing in 'a'
      - Title: handled by caller (prefer README's display title)
    """
    out = dict(a)
    out["status"] = better_status(a.get("status", ""), b.get("status", ""))
    out["tag"] = better_tag(a.get("tag", ""), b.get("tag", ""))
    out["date"] = better_date(a.get("date", ""), b.get("date", ""))
    ya, yb = a.get("year", ""), b.get("year", "")
    if not ya and yb:
        out["year"] = yb
    return out

# ========= Write back =========
def build_rows6(records: List[Dict[str, str]], from_file: Path) -> List[str]:
    out: List[str] = []
    for i, r in enumerate(records, start=1):
        out.append(
            f"| {i} | {linked_title_cell(r['title'], from_file)} | {r.get('year','')} | {r.get('date','')} | {r.get('status','')} | {r.get('tag','')} |"
        )
    return out

def _sep_like(header_line: str) -> str:
    cols = header_line.strip().split("|")[1:-1]
    return "|" + "|".join(" --- " for _ in cols) + "|"

def rewrite_blocks(lines: List[str], blocks: List[Dict[str, Any]], new_rows_list: List[List[str]]) -> List[str]:
    """
    Replace each block region [header_idx .. loose_end) with
    header + separator + new data rows (loose entries are cleared).
    """
    assert len(blocks) == len(new_rows_list)
    out: List[str] = []
    cursor = 0
    for b, new_rows in zip(blocks, new_rows_list):
        h, s, ds, de, le = b["header_idx"], b["sep_idx"], b["data_start"], b["data_end"], b["loose_end"]
        out.extend(lines[cursor:h])          # unchanged prefix
        out.append(lines[h])                 # header
        out.append(lines[s] if s is not None else _sep_like(lines[h]))  # separator
        out.extend(new_rows)                 # new data rows
        cursor = le                          # skip original block (incl. loose)
    out.extend(lines[cursor:])               # tail
    return out

# ========= Main =========
def main() -> None:
    template = load_template()
    PAPERS_DIR.mkdir(parents=True, exist_ok=True)
    COLLECTIONS_DIR.mkdir(parents=True, exist_ok=True)

    # (1) Read README as the ordering baseline (may contain multiple blocks)
    if not README_PATH.exists():
        log("ERROR: README missing main table."); return

    readme_tables, readme_ctx = collect_records_multi(README_PATH, is_readme=True)
    if not readme_ctx or not readme_tables:
        log("ERROR: README missing main table."); return
    readme_lines, readme_raw, readme_blocks = readme_ctx

    # Baseline order = all README records in block order
    readme_base: List[Dict[str, str]] = []
    readme_block_keys: List[List[str]] = []  # slug-key order per block
    for t in readme_tables:
        keys = [key_of_title(r["title"]) for r in t["recs_table"]]
        readme_block_keys.append(list(keys))
        readme_base.extend(t["recs_table"])
    log(f"README base records: {len(readme_base)}")

    # (2) Parse all collection files (each may contain multiple blocks)
    col_files = [p for p in COLLECTIONS_DIR.rglob("*.md") if p.is_file()]
    col_tables: List[Tuple[Path, List[Dict[str, Any]], Tuple[List[str], str, List[Dict[str, Any]]]]] = []
    for p in sorted(col_files):
        tables, ctx = collect_records_multi(p, is_readme=False)
        col_tables.append((p, tables, ctx))
        cnt = sum(len(t["recs_table"]) for t in tables)
        log(f"Collected table rows from {p.relative_to(ROOT)}: {cnt}")

    # (3) Build global union (README wins for display title)
    union_order: List[str] = [key_of_title(r["title"]) for r in readme_base]
    union_map: Dict[str, Dict[str, str]] = {key_of_title(r["title"]): dict(r) for r in readme_base}

    for _, tables, _ in col_tables:
        for t in tables:
            for r in t["recs_table"]:
                k = key_of_title(r["title"])
                if k in union_map:
                    merged = merge_two(union_map[k], r)
                    merged["title"] = union_map[k].get("title") or r["title"]  # prefer existing title
                    union_map[k] = merged
                else:
                    union_map[k] = dict(r)
                    union_order.append(k)

    # (4) Second pass: handle loose entries per collection block
    finalized_collections: List[Tuple[Path, List[Dict[str, Any]], Tuple[List[str], str, List[Dict[str, Any]]]]] = []
    for p, tables, ctx in col_tables:
        if not ctx:
            finalized_collections.append((p, tables, ctx))
            continue
        lines, raw_text, blocks = ctx

        new_tables: List[Dict[str, Any]] = []
        for t in tables:
            b = t["block"]
            recs_table = list(t["recs_table"])
            loose_entries = list(t["loose"])

            # Alert on similar titles when loose entry is new (not in union)
            for lr in loose_entries:
                lt = lr["title"]
                k = key_of_title(lt)
                if k not in union_map:
                    for exist_rec in union_map.values():
                        exist_title = exist_rec["title"]
                        if title_similarity(lt, exist_title) >= SIMILARITY_THRESHOLD:
                            warn_similar(lt, exist_title, lr, exist_rec, src_path=p)
                            break

            # Merge loose entries into this block & into global union
            merged_self = list(recs_table)
            for lr in loose_entries:
                merged_self.append(lr)
                k = key_of_title(lr["title"])
                if k in union_map:
                    merged = merge_two(union_map[k], lr)
                    merged["title"] = union_map[k].get("title") or lr["title"]
                    union_map[k] = merged
                else:
                    union_map[k] = dict(lr)
                    union_order.append(k)

            new_tables.append({"recs_table": merged_self, "loose": [], "block": b})

        finalized_collections.append((p, new_tables, ctx))

    # (5) Ensure note files for all union records
    for k in union_order:
        info = union_map[k]
        ensure_note_file(info.get("title", ""), info.get("year", ""), info.get("date", ""), template)

    # (6) Write back each collection (block keeps original order + appended loose; loose cleared)
    for p, tables, ctx in finalized_collections:
        if not ctx:
            continue
        lines, raw_text, blocks = ctx
        assert len(blocks) == len(tables)

        new_rows_list: List[List[str]] = []
        for t in tables:
            recs = t["recs_table"]
            merged_best = [union_map[key_of_title(r["title"])] for r in recs]
            new_rows_list.append(build_rows6(merged_best, from_file=p))

        new_lines = rewrite_blocks(lines, blocks, new_rows_list)
        p.write_text("\n".join(new_lines) + ("\n" if not raw_text.endswith("\n") else ""), encoding="utf-8")
        log(f"Updated collection: {p.relative_to(ROOT)}")

    # (7) Write back README:
    #     - keep original per-block key order
    #     - append any new union keys to the last block
    readme_existing_keys_flat = [k for group in readme_block_keys for k in group]
    extra_keys = [k for k in union_order if k not in readme_existing_keys_flat]
    if readme_block_keys:
        readme_block_keys[-1].extend(extra_keys)

    new_rows_readme_list: List[List[str]] = []
    for group_keys in readme_block_keys:
        merged_best = [union_map[k] for k in group_keys]
        new_rows_readme_list.append(build_rows6(merged_best, from_file=README_PATH))

    new_lines_readme = rewrite_blocks(readme_lines, readme_blocks, new_rows_readme_list)
    README_PATH.write_text("\n".join(new_lines_readme) + ("\n" if not readme_raw.endswith("\n") else ""), encoding="utf-8")
    log("README.md updated.")

if __name__ == "__main__":
    main()
