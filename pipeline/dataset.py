"""Folder of PDFs -> records -> pandas DataFrame -> CSV, plus quality measures."""
import difflib
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

import pandas as pd

from .extract import FIELDS, Extractor, fold
from .reader import read_pdf

COLUMNS = ["source_file", "title", "journal", "publisher", "authors", "affiliations", "corresponding_author",
           "corresponding_email", "abstract", "year", "doi", "keywords", "raw_text", "extraction_notes",
           "publisher_method", "author_affiliation_map"]          # last two: traceability extras
RAW_PAGES = 3
UPLOADS = "uploads"                                               # sub-folder filled by the web app
CELL_LIMIT = 32000                                                # Excel truncates cells above 32 767


def file_id(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def group_name(relative, inferred):
    """Publisher used in the quality tables: the folder when there is one (it was chosen by a human),
    the inferred publisher for uploads. The folder is never used by the extraction rules."""
    folder = relative.parts[0] if len(relative.parts) > 1 else ""
    if folder in ("", UPLOADS) or fold(folder) == fold(inferred):
        return inferred or "Unknown"
    return folder


def process_pdf(path, root):
    """One PDF -> one JSON-ready record. Never raises on a bad PDF."""
    path, root = Path(path), Path(root)
    doc = read_pdf(path)
    result = Extractor(doc).run()
    relative = path.relative_to(root)
    raw = "\n\f\n".join(doc.pages[:RAW_PAGES]).encode("utf-8", "replace").decode("utf-8")
    raw = re.sub(r"[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f]", "", raw)            # control bytes break CSV readers
    if len(raw) > CELL_LIMIT:
        result.notes.append(f"raw_text: cut to {CELL_LIMIT} characters")
    return {
        "id": file_id(path), "source_file": relative.as_posix(),
        "folder": relative.parts[0] if len(relative.parts) > 1 else "(root)",
        "group": group_name(relative, result.fields["publisher"]["value"]),
        "pages": doc.n_pages, "error": doc.error, "fields": result.fields,
        "links": result.author_links, "raw_text": raw[:CELL_LIMIT], "notes": list(dict.fromkeys(result.notes)),
    }


def inventory(root):
    """Every file of the corpus, PDF or not (part A of the brief)."""
    root = Path(root)
    return pd.DataFrame([
        {"file": p.relative_to(root).as_posix(), "extension": p.suffix.lower(),
         "folder": p.relative_to(root).parts[0] if len(p.relative_to(root).parts) > 1 else "(root)",
         "size_kb": round(p.stat().st_size / 1024)}
        for p in sorted(root.rglob("*")) if p.is_file() and not p.name.startswith(".")],
        columns=["file", "extension", "folder", "size_kb"])


def process_folder(root, log=lambda message: None):
    records, seen = [], {}
    for path in sorted(p for p in Path(root).rglob("*") if p.suffix.lower() == ".pdf"):
        log(f"  {path.relative_to(root)}")
        record = process_pdf(path, root)
        if record["id"] in seen:
            record["notes"].append(f"duplicate file: same content as {seen[record['id']]}")
            record["id"] += f"-{len(records)}"
        seen.setdefault(record["id"], record["source_file"])
        records.append(record)
    return flag_duplicates(records)


def flag_duplicates(records):
    for r in records:
        r["notes"] = [n for n in r["notes"] if not n.startswith("duplicate DOI")]
    groups = {}
    for r in records:
        if r["fields"]["doi"]["value"]:
            groups.setdefault(r["fields"]["doi"]["value"].lower(), []).append(r)
    for doi, group in groups.items():
        for r in group if len(group) > 1 else []:
            r["notes"].append(f"duplicate DOI: {doi} also in " +
                              ", ".join(o["source_file"] for o in group if o is not r))
    return records


def to_frame(records, corrections=None):
    """DataFrame in the schema of the brief. `corrections` = {id: {field: value}} from the audit."""
    rows = []
    for r in records:
        row = {name: r["fields"][name]["value"] for name in FIELDS}
        row.update(source_file=r["source_file"], raw_text=r["raw_text"],
                   publisher_method=r["fields"]["publisher"]["method"],
                   author_affiliation_map="; ".join(f"{n} -> {','.join(m) or '?'}" for n, m in r["links"]))
        notes = list(r["notes"])
        for name, value in (corrections or {}).get(r["id"], {}).items():
            row[name] = value
            notes.append(f"{name}: corrected by hand")
        row["extraction_notes"] = " | ".join(notes)
        rows.append(row)
    frame = pd.DataFrame(rows, columns=COLUMNS)
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce").astype("Int64")
    return frame


def export_csv(frame, path):
    """Write, read back, and check rows and columns (part F of the brief)."""
    frame.to_csv(path, index=False, encoding="utf-8-sig")
    back = pd.read_csv(path, encoding="utf-8-sig", dtype={"year": "Int64"})
    assert len(back) == len(frame), f"row count changed: {len(frame)} -> {len(back)}"
    assert list(back.columns) == COLUMNS, "columns changed"
    return back


# ------------------------------------------------------------------- quality

def extraction_rate(records):
    """Share of papers with a value, per publisher folder and field, in %."""
    frame = pd.DataFrame([{"group": r["group"], **{f: r["fields"][f]["status"] == "found" for f in FIELDS}}
                          for r in records])
    table = frame.groupby("group")[FIELDS].mean().mul(100).round().astype(int)
    table.insert(0, "papers", frame.groupby("group").size())
    return table


def same(field, value, truth):
    """Is the extracted value right? Strict for identifiers, tolerant to spacing noise for prose."""
    value, truth = str(value or ""), str(truth or "")
    if field in ("doi", "corresponding_email", "year"):
        return value.lower() == truth.lower()
    if field == "keywords":
        split = lambda v: [w.strip().lower() for w in v.split(";") if w.strip()]
        return split(value) == split(truth)
    if field == "affiliations":
        value = re.sub(r"\[[a-z\d]+\]\s*", "", value)
    if field in ("abstract", "title", "affiliations"):
        words = lambda v: re.findall(r"\w+", v.lower())
        return difflib.SequenceMatcher(None, words(value), words(truth), autojunk=False).ratio() >= 0.97
    return fold(value) == fold(truth)


def accuracy(records, verdicts):
    """verdicts: iterable of (record id, field, bool). Returns {publisher: {field: [ok, checked]}}."""
    group = {r["id"]: r["group"] for r in records}
    table = {}
    for rid, field, ok in verdicts:
        if rid in group:
            cell = table.setdefault(group[rid], {}).setdefault(field, [0, 0])
            cell[0] += bool(ok)
            cell[1] += 1
    return table


def load_reference(data):
    """Expected values. Abstracts are in a second file, kept out of the public repository."""
    reference = load_json(Path(data) / "reference.json", {})
    for name, text in load_json(Path(data) / "reference_abstracts.json", {}).items():
        reference.get(name, {})["abstract"] = text
    return reference


def compare_with_reference(records, reference):
    """Verdicts against data/reference.json, matched on the file name."""
    for r in records:
        truth = reference.get(Path(r["source_file"]).name)
        for field in [f for f in FIELDS if f in truth] if truth else []:
            yield r["id"], field, same(field, r["fields"][field]["value"], truth[field])


# ------------------------------------------------------- search and references

STOP = set("""a an the of to in is as by on or and for with at be we it its are was were that this these those from can may
not have has been which such their our more than also into using used use based paper study results result however between
while both other each new two three they but most thus one all proposed approach show shows article review""".split())


def tokens(text):
    return [w for w in re.findall(r"[a-z][a-z-]{2,}", (text or "").lower()) if w not in STOP]


class SearchIndex:
    """Small TF-IDF index: ranked search and 'similar papers', no external dependency."""

    def __init__(self, records):
        self.ids, docs = [r["id"] for r in records], []
        for r in records:
            f = {k: str(v["value"]) for k, v in r["fields"].items()}
            docs.append(Counter(tokens(f["title"]) * 4 + tokens(f["keywords"]) * 3 + tokens(f["abstract"]) * 2 +
                                tokens(f["authors"]) * 3 + tokens(f["journal"]) + tokens(r["raw_text"])))
        df = Counter(w for d in docs for w in d)
        self.idf = {w: math.log((1 + len(docs)) / (1 + n)) + 1 for w, n in df.items()}
        self.vectors = [self._vector(d) for d in docs]

    def _vector(self, counts):
        v = {w: (1 + math.log(n)) * self.idf.get(w, 0) for w, n in counts.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        return {w: x / norm for w, x in v.items()}

    def search(self, query):
        words = set(tokens(query))
        # Prefix match, so 'segment' finds 'segmentation'.
        wanted = {w: [k for k in self.idf if k.startswith(w)] for w in words}
        hits = []
        for rid, vector in zip(self.ids, self.vectors):
            parts = [max((vector.get(k, 0) for k in keys), default=0) for keys in wanted.values()]
            if parts and all(parts):
                hits.append((sum(parts), rid))
        return [rid for _, rid in sorted(hits, reverse=True)]

    def similar(self, rid, n=3):
        me = self.vectors[self.ids.index(rid)]
        scores = [(sum(x * v.get(w, 0) for w, x in me.items()), o) for o, v in zip(self.ids, self.vectors) if o != rid]
        return [(o, round(s, 2)) for s, o in sorted(scores, reverse=True)[:n]]


def to_bibtex(row):
    """One DataFrame row -> BibTeX entry."""
    clean = lambda v: re.sub(r"([&%#_])", r"\\\1", re.sub(r"[{}\\]", "", str(v)))
    authors = [a.strip() for a in str(row["authors"] or "").split(";") if a.strip()]
    year = "" if pd.isna(row["year"]) else str(row["year"])
    first = fold(authors[0].split()[-1]) if authors else "unknown"
    word = next((fold(w) for w in str(row["title"]).split() if len(w) > 3), "paper")
    chapter = bool(re.match(r"10\.1007/978", str(row["doi"])))
    items = {"title": "{" + clean(row["title"]) + "}", "author": clean(" and ".join(authors)),
             "booktitle" if chapter else "journal": clean(row["journal"]), "year": year,
             "publisher": clean(row["publisher"]), "doi": str(row["doi"] or "")}
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in items.items() if v)
    return f"@{'incollection' if chapter else 'article'}{{{first}{year}{word},\n{body}\n}}"


def load_json(path, default):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path, data):
    temporary = Path(str(path) + ".tmp")                          # atomic: a crash never leaves half a file
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)
