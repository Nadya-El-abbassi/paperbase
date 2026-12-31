"""Field extraction. Every value carries its method, page and evidence.

Status of a field:
  found         a value was extracted
  absent        no cue for this field exists in the front matter (the paper does not print it)
  not_detected  a cue exists, or the field is mandatory, but the rules failed
"""
import re
import unicodedata

from . import patterns as P
from .reader import clean_prose, fix_ligatures, is_glued, vocabulary

FIELDS = ["title", "journal", "publisher", "authors", "affiliations", "corresponding_author",
          "corresponding_email", "abstract", "year", "doi", "keywords"]
COUNTRIES = ("Morocco|Canada|Malaysia|Iraq|Saudi Arabia|Bangladesh|United Kingdom|UK|USA|United States|France|Germany|"
             "Italy|Spain|Portugal|Belgium|Netherlands|Switzerland|Austria|Poland|Greece|Turkey|Türkiye|Egypt|Algeria|"
             "Tunisia|Nigeria|South Africa|Kenya|Ghana|China|India|Pakistan|Iran|Japan|South Korea|Korea|Singapore|"
             "Indonesia|Thailand|Vietnam|Australia|New Zealand|Brazil|Mexico|Argentina|Chile|Colombia|Norway|Sweden|"
             "Finland|Denmark|Ireland|Czech Republic|Hungary|Romania|Russia|Ukraine|Israel|Jordan|Lebanon|Qatar|Kuwait|"
             "United Arab Emirates|UAE|Taiwan|Hong Kong")
SHOW_MARK = re.compile(r"⟦[^⟧]*⟧")


def fold(text):
    """Letters and digits only, lower case, no accents: robust comparison key."""
    text = unicodedata.normalize("NFKD", fix_ligatures(text or ""))
    return "".join(c for c in text.lower() if c.isalnum())


def find_span(haystack, needle, last=False):
    """Locate `needle` ignoring spaces, case, line breaks. Returns (start, end) or None."""
    keys, index = [], []
    for i, char in enumerate(haystack):
        for k in fold(char):
            keys.append(k)
            index.append(i)
    target = fold(needle)
    joined = "".join(keys)
    at = (joined.rfind(target) if last else joined.find(target)) if target else -1
    return (index[at], index[at + len(target) - 1] + 1) if at >= 0 else None


class Extractor:
    def __init__(self, doc):
        self.doc = doc
        self.fields, self.notes = {}, []
        self.pages = [fix_ligatures(p) for p in doc.pages]
        # Taylor & Francis puts a cover sheet first: the article starts on page 2.
        self.cover = bool(self.pages) and "To cite this article" in self.pages[0]
        self.front = 1 if self.cover and len(self.pages) > 1 else 0
        self.text = self.pages[self.front] if self.pages else ""
        self.marked = fix_ligatures(doc.marked[self.front]) if len(doc.marked) > self.front else self.text
        self.head = "\n".join(self.pages[:2])
        self.glued = is_glued(self.text)
        self.vocab = vocabulary("\n".join(self.pages))
        self.author_links = []

    # -- bookkeeping --------------------------------------------------------
    def put(self, name, value, method, evidence="", page=None, status="found"):
        # Display only: drop lines PyPDF2 decoded wrongly (Elsevier banner). raw_text keeps them.
        evidence = "\n".join(x for x in evidence.split("\n") if not re.search(r"[\ufffd\x00-\x08\x7f-\x9f]|ÐÐ", x))
        self.fields[name] = {
            "value": value, "status": status if value or status != "found" else "not_detected", "method": method,
            "evidence": re.sub(r"\s+", " ", SHOW_MARK.sub("", evidence)).strip()[:260],
            "page": (self.front + 1 if page is None else page) if value else None}

    def miss(self, name, absent, why):
        self.put(name, "", why, status="absent" if absent else "not_detected")
        self.notes.append(f"{name}: {why}")

    def prose(self, text):
        return clean_prose(SHOW_MARK.sub("", text), self.vocab, self.glued)

    def context(self, text, start, end, pad=45):
        before, after = text[max(0, start - pad):start], text[end:end + pad]
        if start > pad and " " in before:           # do not start or stop in the middle of a word
            before = before.split(" ", 1)[1]
        if end + pad < len(text) and " " in after:
            after = after.rsplit(" ", 1)[0]
        return before + text[start:end] + after

    # -- fields --------------------------------------------------------------
    def doi(self):
        subject = P.normalize_doi((P.DOI.search(self.doc.metadata.get("Subject", "")) or [""])[0])
        candidates = []
        for number, page in enumerate(self.pages[:2], 1):
            for m in P.DOI.finditer(page):
                value = P.normalize_doi(m[0])
                if len(value.split("/", 1)[1]) < 4:
                    continue
                before = page[max(0, m.start() - 60):m.start()].lower()
                score = 3 * (value.lower() == subject.lower()) + bool(re.search(r"doi|identifier", before))
                candidates.append((score, -number, -m.start(), value, number, self.context(page, m.start(), m.end())))
        if candidates:
            best = max(candidates)
            agree = " + PDF metadata agree" if best[0] >= 3 else ""
            self.put("doi", best[3], "DOI pattern on the first pages" + agree, best[5], best[4])
            others = {c[3].lower() for c in candidates} - {best[3].lower()}
            if others:
                self.notes.append(f"doi: {len(others)} other DOI(s) on the first pages ignored")
        elif subject:
            self.put("doi", subject, "PDF metadata only (not printed on the first pages)",
                     self.doc.metadata["Subject"], 1)
            self.notes.append("doi: taken from PDF metadata only")
        else:
            printed = re.search(r"\bdoi\b|doi\.org", self.head, re.I)
            self.miss("doi", not printed, "DOI cue present but pattern failed" if printed else "missing DOI")

    def publisher(self):
        votes = {}
        doi = self.fields["doi"]["value"]
        by_prefix = P.DOI_PREFIX.get(doi.split("/")[0]) if doi else None
        if by_prefix:
            votes.setdefault(by_prefix, []).append(f"DOI prefix {doi.split('/')[0]}")
        evidence = doi
        for name, cue in P.PUBLISHER_CUES.items():
            m = cue.search(self.head)
            if m:
                votes.setdefault(name, []).append("banner or copyright line")
                if name == by_prefix or not by_prefix:
                    evidence = self.context(self.head, m.start(), m.end())
        if not votes:
            return self.miss("publisher", False, "no copyright, DOI prefix or banner cue")
        winner = by_prefix or max(votes, key=lambda n: len(votes[n]))
        self.put("publisher", winner, " + ".join(votes[winner]), evidence)
        if len(votes) > 1:
            self.notes.append("publisher: conflicting cues " + ", ".join(sorted(votes)))

    def title(self):
        meta = self.doc.metadata.get("Title", "")
        if len(meta) > 15:
            for number, page in enumerate(self.pages[:2], 1):
                span = find_span(page, meta)
                if span and page[span[1]:span[1] + 1].isalpha():     # cut in the middle of a word
                    self.notes.append(f"title: PDF metadata title is truncated at {len(meta)} characters, not used")
                    meta = ""
                    break
                if span:
                    return self.put("title", re.sub(r"\s+", " ", meta), "PDF metadata, confirmed in the page text",
                                    meta, number)
            if meta:
                self.notes.append("title: PDF metadata title rejected (not found in the page)")
        # Fallback: the largest text on the article's first page that is not the journal name.
        chunks = self.doc.chunks[self.front] if len(self.doc.chunks) > self.front else []
        journal, groups = fold(self.fields["journal"]["value"]), []
        for size, text in chunks:
            if groups and abs(groups[-1][0] - size) < 0.4:
                groups[-1][1] += text
            else:
                groups.append([size, text])
        groups = [g for g in groups if len(fold(g[1])) > 15 and not (journal and fold(g[1]) == journal)]
        if not groups:
            return self.miss("title", False, "no title candidate")
        size, text = max(groups, key=lambda g: (g[0], len(g[1])))
        self.put("title", self.prose(text).strip(" ✩☆*†⋆"), f"largest text on the page ({size:g} pt)", text)

    def journal(self):
        page = fold(self.head)
        subject = self.doc.metadata.get("Subject", "")
        m = re.match(r"\s*(.+?)(?:,\s*(?:\d+\s*\(|https?:|doi:)|;\s*\d{4};)", subject)
        if m and len(m[1]) < 150 and fold(re.sub(r"\(.*?\)", "", m[1])) in page:
            return self.put("journal", m[1].strip(), "PDF metadata, confirmed in the page text", subject, 1)
        tries = [
            ("citation line on the cover sheet", r"[,:]\s*([^,:]+?),\s*DOI:", self.head),
            ("banner 'journal volume (year) article'", r"(?m)^\s*([A-Z][^\n\d]{3,80}?)\s*\d+\s*\((?:19|20)\d{2}\)\s*\d+", self.text),
            ("line after the ScienceDirect banner", r"ScienceDirect\s*\n\s*([^\n]{4,100})", self.text),
            ("footer 'journal year, volume, article'", r"(?m)^([A-Z][A-Za-z &-]{2,60}?)\s+(?:19|20)\d{2}\s*,\s*\d+\s*,\s*\d+", self.text),
            ("journal line above the DOI", r"\A\s*([A-Z][^\n\d]{5,90})\n\s*https?://doi", self.text),
        ]
        for method, pattern, where in tries:
            m = re.search(pattern, where)
            if m:
                return self.put("journal", self.prose(m[1]), method, m[0], 1)
        if m := re.match(r"\s*([^,;:]{5,140}?)\s*(?:,\s*doi:|;\s*\d{4};)", subject):
            self.notes.append("journal: taken from PDF metadata only")
            return self.put("journal", m[1], "PDF metadata only (not printed on the first page)", subject, 1)
        self.miss("journal", False, "no journal banner or citation line")

    def year(self):
        hits = {}
        for label, pattern in P.YEAR_CUES:
            for number, page in enumerate(self.pages[:2], 1):
                if m := pattern.search(page):
                    hits[label] = (int(m[1]), number, self.context(page, m.start(), m.end(), 15))
                    break
        if not hits:
            m = P.YEAR_WEAK.search(self.head)
            if not m:
                return self.miss("year", False, "no dated cue on the first pages")
            self.notes.append("year: only a received/accepted date was available")
            return self.put("year", int(m[1]), "received/accepted date (weak)", m[0])
        label = next(iter(hits))
        value, number, evidence = hits[label]
        self.put("year", value, label, evidence, number)
        differ = [f"{k} says {v[0]}" for k, v in hits.items() if v[0] != value]
        if differ:
            self.notes.append(f"year: kept {value} from {label}; " + "; ".join(differ))

    # -- people ----------------------------------------------------------------
    def split_front(self):
        """Lines between the title and the abstract, cut into author and affiliation text."""
        title = self.fields["title"]["value"]
        # Last occurrence: MDPI repeats the title earlier, in the "Citation:" side box.
        span = find_span(self.marked, title, last=True) if title else None
        if not span:
            return "", ""
        names, affils, in_affils = [], [], False
        for line in self.marked[span[1]:].split("\n"):
            if not line.strip(" ✩☆*†⋆"):
                continue
            if P.FRONT_STOP.match(line) or (P.EMAIL.search(line) and not in_affils):
                break
            in_affils = in_affils or bool(P.AFFIL_LINE.match(line) or P.AFFIL_WORD.search(line))
            (affils if in_affils else names).append(line)
            if len(names) > 25 or len(affils) > 30:
                break
        return "\n".join(names).strip(" ✩☆\n"), "\n".join(affils)

    def people(self):
        names, affils = self.split_front()
        source = names
        names = P.MEMBERSHIP.sub("", re.sub(r"\s+", " ", names))
        names = re.sub(r"\s+(?=⟦)", "", names)
        names = re.sub(r"(?:(?<=⟧)|(?<=[\s,]))(?:and|AND|&)\s+", ",", names)
        if "⟦" not in names:                       # markers printed inline: 'Labbihi1·Othmane'
            names = re.sub(r"(?<=[^\W\d])(\d(?:,\d)*)(?=\W|$)", r"⟦\1⟧", names)
        plain = re.findall(r"(?:^|;\s?|\n)([a-z])(?=[A-Z])", affils) if "⟦" not in affils else []
        people = []
        for part in re.split(r"[,;·•](?![^⟦]*⟧)", names):
            marks = [x for g in P.MARK.findall(part) for x in re.findall(r"[a-z]|\d+|[*∗✉]", g)]
            name = P.MARK.sub("", part).strip(" .*∗†‡")
            if "*" in part.replace("⟦", "") and "*" not in marks:
                marks.append("*")
            if not name and people:
                people[-1][1].extend(marks)
            elif len(fold(name)) >= 4 and not re.search(r"\d", name):
                people.append([name, marks])
        # Letters fused with the name ('Elassada'): only trusted when every author carries one.
        if people and plain and all(p[0][-1:] in plain for p in people):
            people = [[n[:-1], m + [n[-1]]] for n, m in people]
            self.notes.append("authors: affiliation letters were fused with the names and separated by rule")
        for person in people:
            if self.glued:
                person[0] = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", person[0])
            if person[0].isupper():
                person[0] = person[0].title()
        if not people:
            self.miss("authors", False, "author line not located after the title")
        else:
            self.put("authors", "; ".join(p[0] for p in people), "lines between the title and the affiliations", source)
        self.people_list = people
        self.affiliations(people, affils)

    def affiliations(self, people, affils):
        needed = sorted({m for _, marks in people for m in marks if m not in "*∗✉"})
        found, method = {}, "numbered or lettered lines under the authors"
        if plain := (re.sub(r"(^|;\s?|\n)([a-z])(?=[A-Z])", r"\1⟦\2⟧", affils) if "⟦" not in affils and needed else affils):
            for m in re.finditer(r"⟦([a-z\d]{1,2})⟧\s*([A-Z].*?)(?=⟦[a-z\d]{1,2}⟧\s*[A-Z]|\Z)", plain, re.S):
                found.setdefault(m[1], m[2])
        if needed and not found:                   # Springer: footnotes at the bottom, columns mixed
            method = "numbered footnotes elsewhere on the page"
            for mark in needed:
                m = re.search(rf"(?m)^{mark}\s?([A-Z][^\n]*?(?:\n[^\n]*?){{0,3}}?(?:{COUNTRIES}))", self.text)
                if m and P.AFFIL_WORD.search(m[1]):
                    found[mark] = re.sub(r"(?<=[a-z]{3})(?=[A-Z][a-z]{3})", " ", m[1])
            if found:
                self.notes.append("affiliations: read from page footnotes")

        def tidy(text):
            text = re.sub(r"[;,]?\s*" + P.EMAIL.pattern + r"(?:\s*\([A-Z.\s-]+\))?", "", SHOW_MARK.sub("", text))
            text = re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*", "-", text))
            return re.sub(r",(?=[A-Za-z\d])", ", ", text).strip(" ;,.").replace(";", ",")

        if found:
            value = "; ".join(f"[{k}] {tidy(v)}" for k, v in found.items())
            self.put("affiliations", value, method, " ".join(found.values()))
            self.author_links = [[n, [m for m in marks if m in found]] for n, marks in people]
            lost = [m for m in needed if m not in found]
            if lost:
                self.notes.append("affiliations: marker(s) without text: " + ", ".join(lost))
        elif affils and len(affils) < 700:      # longer: this is body text, not an address
            value = tidy(affils)
            self.put("affiliations", value, "unnumbered block under the authors", affils)
            self.author_links = [[n, ["all"]] for n, _ in people]
            if len(people) > 1:
                self.notes.append("affiliations: no markers, the single block applies to every author")
        else:
            self.miss("affiliations", False, "affiliation block not located")

    def corresponding(self):
        names, emails, method, evidence, page = [], [], "", "", self.front + 1
        authors = [p[0] for p in self.people_list]
        starred = [n for n, marks in self.people_list if set(marks) & set("*∗✉")]
        text = self.text

        def author_like(raw):
            """Map 'S. El Amrani' or 'Lip Yee Por' to the spelling used in the author list."""
            words = [w for w in re.findall(r"[^\W\d_]+", raw.lower()) if len(w) > 1]
            words = words or [raw.lower()]
            best = max(authors, key=lambda a: sum(fold(w) in fold(a) for w in words), default="")
            return best if best and any(fold(w) in fold(best) for w in words) else raw.strip()

        if m := P.CORR_NAMED.search(text):
            pairs = P.CORR_NAMED_PAIR.findall(m[1])
            names = [author_like(re.sub(r"^\s*and\s+", "", n)) for n, _ in pairs]
            emails, method, evidence = [e for _, e in pairs], "'Corresponding author: Name (email)'", m[0]
        if not emails and (m := P.CORR_MDPI.search(text)):
            emails, names, method, evidence = P.EMAIL.findall(m[1]), starred, "'* Correspondence:' line + * marker", m[0]
        if not emails and (m := P.CORR_CONTACT.search(text)):
            emails, names, method, evidence = [m[2]], [author_like(m[1])], "'CONTACT Name email' footnote", m[0]
        if not emails and (m := P.CORR_FOOTNOTE.search(text)):
            tail = m[1].split("Contents lists")[0]
            emails = P.EMAIL.findall(tail)
            signed = re.findall(P.EMAIL.pattern + r"\s*\(([^)]+)\)", tail)
            names = starred or [author_like(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)) for s in signed]
            method, evidence = "'* Corresponding author' footnote + * marker", m[0]
            if emails:                                # stop after the last address: the banner below can be unreadable
                evidence = re.match(r".*" + re.escape(emails[-1]) + r"(?:\s*\([^)]*\)\.?)?", m[0], re.S)[0]
        if not emails and (m := P.ENVELOPE_LINE.search(text)):
            block = text[m.end():m.end() + 160]
            who = next((a for a in authors if find_span(block[:len(a) + 4], a)), "")
            if who:
                rest = block[find_span(block, who)[1]:]      # 'Labbihiismayl.labbihi@': cut the name off first
                if e := P.EMAIL.search(rest):
                    names, emails, method = [who], [e[0]], "envelope icon before the name (Springer)"
                    evidence = m[0] + block[:80]
        if not emails and starred:
            pool = P.EMAIL.findall(text)
            scored = [(max((len(w) for w in re.findall(r"[a-z]{4,}", s.lower()) if w in e.lower()), default=0), e)
                      for s in starred for e in pool]
            names, method, evidence = starred, "marker on the author line", self.fields["authors"]["evidence"]
            if scored and max(scored)[0]:
                emails, method = [max(scored)[1]], "envelope marker + email that matches the surname"
        emails = list(dict.fromkeys(e.rstrip(".") for e in emails))
        cue = bool(P.CORR_ANY.search(text))
        for name, value in (("corresponding_author", "; ".join(names)), ("corresponding_email", "; ".join(emails))):
            if value:
                self.put(name, value, method, evidence, page)
            else:
                self.miss(name, not cue, "cue present but not parsed" if cue else "no corresponding author is marked")
        if len(names) > 1 or len(emails) > 1:
            self.notes.append(f"corresponding: {len(names)} author(s), {len(emails)} email(s) listed")
        others = [e for e in P.EMAIL.findall(text) if not any(e.endswith(k) for k in emails)]
        if others:
            self.notes.append(f"emails: {len(set(others))} non-corresponding address(es) ignored")

    # -- text blocks -------------------------------------------------------------
    def abstract(self):
        for m in P.ABSTRACT_HEAD.finditer(self.text):
            end = P.ABSTRACT_END.search(self.text, m.end() + 100)
            body = self.text[m.end():end.start() if end else m.end() + 3500]
            if 250 <= len(body) <= 5000:
                value = self.prose(body)
                self.put("abstract", value, f"heading '{m[0].strip()}' up to " +
                         (f"'{re.sub(chr(10), ' ', end[0]).strip()[:20]}'" if end else "a length limit"), body)
                if not end:
                    self.notes.append("abstract: end marker not found, text cut at a length limit")
                if len(re.findall(r"\b(?:Background|Objective|Methods?|Results?|Conclusions?)\s*:", value)) > 2:
                    self.notes.append("abstract: structured (labelled sections kept)")
                return
        intro = P.INTRO_HEAD.search(self.text)
        blocks = re.split(r"\n\s*\n|(?<=\.)\n(?=[A-Z])", self.text[:intro.start()]) if intro else []
        best = max(blocks, key=len, default="")
        if len(best) > 500:
            self.notes.append("abstract: heading not found, longest block before the introduction used")
            return self.put("abstract", self.prose(best), "no heading: longest block before the introduction (weak)", best)
        self.miss("abstract", False, "abstract heading not found")

    def keywords(self):
        m = P.KEYWORDS_HEAD.search(self.text)
        if not m:
            return self.miss("keywords", True, "no keywords heading")
        rest = self.text[m.end():m.end() + 900]
        stop = re.search(P.ABSTRACT_HEAD.pattern + "|" + P.INTRO_HEAD.pattern, rest, re.M)
        rest = rest[:stop.start()] if stop else rest
        dotted = re.sub(r"/C1(?=[A-Z])", "·", rest)
        lines = [x.strip() for x in dotted.split("\n") if x.strip()]
        if ";" in rest:
            parts = re.sub(r"-\s*\n\s*", "-", rest).split(";")
        elif "·" in dotted or "•" in dotted:
            kept = lines[:1]
            for line in lines[1:]:
                if "·" not in line and "•" not in line:
                    break
                kept.append(line)
            parts = re.split(r"[·•]", " ".join(kept))
        elif "," in lines[0]:
            sentence = re.split(r"\.\s*(?:\n|$)", rest)[0]
            parts = re.sub(r"-\s*\n\s*", "-", sentence).split(",")
        else:                                       # Elsevier: one keyword per line
            parts = []
            for line in lines:
                if parts and line[0].islower():
                    parts[-1] += " " + line
                else:
                    parts.append(line)
        words = [self.prose(p).strip(" .;,") for p in parts]
        words = [w for w in words if 1 < len(w) < 90][:15]
        if words:
            self.put("keywords", "; ".join(words), f"heading '{m[0].strip()}'", rest)
        else:
            self.miss("keywords", False, "keywords heading found but list empty")

    # -- run -----------------------------------------------------------------------
    def run(self):
        if self.doc.error:
            self.notes.append(self.doc.error)
        if not self.doc.has_text:
            why = "unreadable PDF" if self.doc.error and not self.doc.pages else "no text layer, OCR required"
            for name in FIELDS:
                self.put(name, "", why, status="not_detected")
            self.notes.append(why)
            return self
        self.people_list = []
        for step in (self.doi, self.publisher, self.journal, self.title, self.year, self.people,
                     self.corresponding, self.abstract, self.keywords):
            try:
                step()
            except Exception as exc:               # a rule bug costs one field, never the paper
                self.notes.append(f"{step.__name__}: rule crashed ({type(exc).__name__})")
        for name in FIELDS:
            if name not in self.fields:
                self.put(name, "", "rule crashed", status="not_detected")
        if self.glued:
            self.notes.append("spacing: PDF text had no spaces, words were re-segmented (check title and abstract)")
        return self
