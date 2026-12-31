"""Read PDFs with PyPDF2 and repair the damage text extraction does.

The raw text is always kept untouched; repairs are applied on copies.
"""
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import wordninja
from PyPDF2 import PdfReader

logging.getLogger("PyPDF2").setLevel(logging.ERROR)

LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}
SHORT_WORDS = {"a", "an", "the", "of", "to", "in", "is", "as", "by", "on", "or", "and", "for", "with", "at",
               "be", "we", "it", "its", "are", "was", "that", "this", "from", "can", "may", "not", "out", "all"}
PREFIXES = {"pre", "non", "multi", "sub", "un", "hyper", "inter", "intra", "anti", "over", "under", "semi",
            "micro", "macro", "meta", "auto", "bio", "geo", "neuro", "cyber", "trans", "super", "co", "re"}
WORDCOST = wordninja.DEFAULT_LANGUAGE_MODEL._wordcost   # {word: cost}, low cost = common word


@dataclass
class Document:
    path: Path
    pages: list = field(default_factory=list)    # raw text, one string per page
    marked: list = field(default_factory=list)   # first pages, superscripts written ⟦a⟧
    chunks: list = field(default_factory=list)   # first pages, [(font size, text)]
    metadata: dict = field(default_factory=dict)
    n_pages: int = 0
    error: str = ""

    @property
    def has_text(self):
        return sum(len(p.strip()) for p in self.pages) > 200


def _read_marked(page):
    """Second pass on a page that uses font sizes to recover superscripts.

    "Elassada,∗" (name + marker fused) becomes "Elassad⟦a,∗⟧".
    """
    out, chunks, last = [], [], [None]

    def visit(text, cm, tm, _font, size):
        if not text:
            return
        real = (size or 0) * (abs(tm[3]) or abs(tm[1]) or 1) * (abs(cm[3]) or 1)
        core = text.strip()
        if core and last[0] and real < 0.85 * last[0] and re.fullmatch(r"[a-z0-9,*∗\s]{1,8}", core):
            out.append("⟦" + core + "⟧" + ("\n" if "\n" in text else ""))
            return
        if core:
            last[0] = real
            chunks.append((round(real, 1), text))
        out.append(text)

    page.extract_text(visitor_text=visit)
    text = "".join(out).replace("⟧⟦", "").replace("(&)", "⟦✉⟧")
    text = re.sub(r"⟧[*∗]", ",*⟧", text)
    return text, chunks


def read_pdf(path, front_pages=3):
    """Never raises: an unreadable file comes back as a Document with .error set."""
    doc = Document(Path(path))
    try:
        with open(path, "rb") as handle:
            reader = PdfReader(handle)
            if reader.is_encrypted and not reader.decrypt(""):
                raise ValueError("password protected")
            doc.n_pages = len(reader.pages)
            try:
                doc.metadata = {str(k).lstrip("/"): str(v).strip() for k, v in (reader.metadata or {}).items()}
            except Exception:
                doc.metadata = {}
            for index, page in enumerate(reader.pages):
                try:
                    doc.pages.append(page.extract_text() or "")
                except Exception as exc:          # one broken page must not lose the paper
                    doc.pages.append("")
                    doc.error = f"page {index + 1} not readable ({type(exc).__name__})"
                if index < front_pages:
                    try:
                        marked, chunks = _read_marked(page)
                    except Exception:
                        marked, chunks = doc.pages[-1], []
                    doc.marked.append(marked)
                    doc.chunks.append(chunks)
    except Exception as exc:
        doc.error = f"unreadable PDF ({type(exc).__name__}: {exc})"
    return doc


# ---------------------------------------------------------------- text repair

def fix_ligatures(text):
    """'classi ﬁcation' -> 'classification', but 'out of ﬁve' -> 'out of five'."""
    def join(match):
        left, lig = match.group(1), LIGATURES[match.group(2)]
        return left + (" " if left.lower() in SHORT_WORDS else "") + lig
    text = re.sub(r"(\b[A-Za-z]+) ([ﬁﬂﬀﬃﬄ])", join, text)
    for lig, plain in LIGATURES.items():
        text = text.replace(lig, plain)
    return text


def vocabulary(text):
    counts = {}
    for word in re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)*", text):
        counts[word.lower()] = counts.get(word.lower(), 0) + 1
    for pair in re.findall(r"(?=\b([a-z]+ [a-z]+)\b)", text.lower()):
        counts[pair] = counts.get(pair, 0) + 1
    return counts


def is_glued(text):
    """True when the PDF lost its spaces: many 'words' longer than 18 letters."""
    words = re.findall(r"[A-Za-z]+", text[:5000])
    return bool(words) and sum(len(w) > 18 for w in words) / len(words) > 0.05


def unglue(text, vocab):
    """Re-insert spaces in 'Crashpredictionplaysakeyrole' with a unigram word model."""
    def split(match):
        parts = re.findall(r"[A-Z]{2,}|[A-Z]?[a-z]+|[A-Z]", match.group(0))
        words = []
        for part in parts:
            pieces = wordninja.split(part) if len(part) > 3 and not part.isupper() else [part]
            while pieces:                     # 'Perce ptr on' -> 'Perceptron' when the paper uses that word
                size = next((n for n in range(len(pieces), 1, -1) if 6 < len("".join(pieces[:n])) < 15
                             and "".join(pieces[:n]).lower() in vocab and max(map(_cost, pieces[:n])) > 12.5), 1)
                words.append("".join(pieces[:size]))
                pieces = pieces[size:]
                if pieces and pieces[0] == "ly":
                    words[-1] += pieces.pop(0)
        return " ".join(words)
    text = re.sub(r"[A-Za-z]{4,}", split, text)
    text = re.sub(r"([,;:])(?=[A-Za-z])|(?<=[a-z]),(?=\d)|(?<=[a-z)])\.(?=[A-Z])", lambda m: m.group(0) + " ", text)
    text = re.sub(r"\b(a|[a-z]{2,})(\d)", r"\1 \2", text)
    text = re.sub(r"%(?=[A-Za-z])", "% ", text)
    return re.sub(r"\)(?=[a-z])", ") ", re.sub(r"(?<=[a-z])\(", " (", text))


def _cost(word):
    return WORDCOST.get(word.lower(), 99)


def _split_rare(word, vocab):
    """'andtransformer' -> 'and transformer'; words the paper reuses are left alone."""
    if len(word) < 8 or word.lower() in WORDCOST:
        return word
    parts = wordninja.split(word)
    used = vocab.get(word.lower(), 0)
    if used > 1 and vocab.get(" ".join(parts).lower(), 0) <= used:
        return word
    ok = 2 <= len(parts) <= 3 and all(len(p) > 3 or p.lower() in SHORT_WORDS for p in parts)
    return " ".join(parts) if ok and parts[0].lower() not in PREFIXES else word


def clean_prose(text, vocab, glued=False):
    """Line-broken PDF text -> one readable paragraph."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", fix_ligatures(text))

    def line_end(match):
        a, b = match.groups()
        joined, hyphenated = (a + b).lower(), f"{a}-{b}".lower()
        if vocab.get(hyphenated, 0) > 1 and joined not in vocab:
            return f"{a}-{b}"
        two_words = _cost(a) < 12 and _cost(b) < 12
        return a + b if joined in vocab or joined in WORDCOST or not two_words else f"{a}-{b}"
    text = re.sub(r"([A-Za-z]+)\s?-\s*\n\s*([a-z]+)", line_end, text)

    def mid_line(match):                          # 'val-ues': the line break itself was lost
        a, b = match.groups()
        rare = max(_cost(a), _cost(b)) > 13.5
        return a + b if rare and (a + b).lower() in WORDCOST and _cost(a + b) < 12.5 else match.group(0)
    text = re.sub(r"(?<![-\w])([A-Za-z]{2,})-([a-z]{2,})(?![-\w])", mid_line, text)
    text = re.sub(r"\s+", " ", text)
    if glued:
        text = unglue(text, vocab)
    else:
        text = re.sub(r"(?<![-\w])[A-Za-z]?[a-z]{7,}(?![-\w])", lambda m: _split_rare(m.group(0), vocab), text)
        text = re.sub(r"%(?=[a-z])", "% ", text)
        text = re.sub(r"\b(an?|and)(?=\d+\.?\d*%)", r"\1 ", text)
        text = re.sub(r"’(?=[a-z]{3,})", "’ ", text)
    text = re.sub(r"\s?—\s?", "—", re.sub(r"\s–\s?(?=\w)", "–", text))
    text = re.sub(r"(?<=[a-z])\.(?=[A-Z][a-z]+:)", ". ", text)
    return re.sub(r" ([’,.;:)])", r"\1", re.sub(r"\s+", " ", text)).strip()
