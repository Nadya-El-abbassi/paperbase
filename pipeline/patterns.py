"""All regular expressions, one concern per pattern.

Keeping them here (instead of inline) makes each one testable: see tests/test_patterns.py.
"""
import re

# --- DOI --------------------------------------------------------------------
# PyPDF2 sometimes inserts a space inside the prefix ("10.1 109/ACCESS...", IEEE)
# or a line break right after the slash ("10.3390/\nbiomedinformatics...", MDPI).
# Both are tolerated here and removed later by normalize_doi().
DOI = re.compile(r"\b10\.(?:\s?\d){4,9}/(?:\s*\n\s*)?[-._;()/:<>A-Za-z0-9]+")

# --- Email ------------------------------------------------------------------
# The TLD is lower-case only and must not be followed by another lower-case letter,
# so "x@uca.maHajar" stops at ".ma".
EMAIL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[a-z]{2,6}(?![a-z])")

# --- Year -------------------------------------------------------------------
YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
# Ordered from most to least trustworthy. `\s*` everywhere because some Elsevier
# PDFs lose their spaces ("Availableonline25July2020").
YEAR_CUES = [
    ("online / publication date", re.compile(
        r"(?:Available\s*online|Published(?:\s*online)?\s*:?|date\s*of\s*publication)\s*:?\s*"
        r"(?:\d{1,2}\s*[A-Za-z]{3,9}\.?|[A-Za-z]{3,9}\.?\s*\d{1,2},?)\s*((?:19|20)\d{2})", re.I)),
    ("journal banner, volume (year)", re.compile(r"\d+\s*\(((?:19|20)\d{2})\)\s*\d+")),
    ("copyright line", re.compile(r"(?:©|\(c\)|Copyright)[^\n]{0,80}?((?:19|20)\d{2})", re.I)),
]
# Dates that must never win over the ones above.
YEAR_WEAK = re.compile(r"(?:Received|Accepted)[^\n]{0,40}?((?:19|20)\d{2})", re.I)

# --- Section headings -------------------------------------------------------
# Alternatives: spaced capitals ("A B S T R A C T"), spaced lower case, plain heading alone
# on its line, inline heading ("Abstract. Human factors", "Abstract-", "ABSTRACT The").
# No line-start anchor on the upper-case forms: PyPDF2 glues them to the previous
# column ("Edge ComputingABSTRACT").
ABSTRACT_HEAD = re.compile(
    r"A\s?B\s?S\s?T\s?R\s?A\s?C\s?T\b[ \t]*[.:—–-]?\s*"
    r"|a b s t r a c t\s*"
    r"|(?m:^)[ \t]*(?:Abstract|Summary|SUMMARY)(?:[ \t]*\n|[ \t]*[.:—–-]\s*)")
KEYWORDS_HEAD = re.compile(
    r"(?m:^)[ \t]*(?:Key\s?words?|KEY\s?WORDS?|Index Terms|INDEX TERMS)(?:\s+and phrases)?[ \t]*[:.—–-]?\s*")
INTRO_HEAD = re.compile(r"(?m:^)[ \t]*(?:(?:1|I)\s*\.?\s*)?(?:Introduction|INTRODUCTION)[ \t]*$|[ \t]*1 Introduction[ \t]*$", re.M)
ABSTRACT_END = re.compile(
    KEYWORDS_HEAD.pattern + r"|ARTICLE HISTORY|" + INTRO_HEAD.pattern + r"|(?m:^)[ \t]*(?:©|/C223)", re.M)

# --- Author / affiliation block ---------------------------------------------
# Superscripts are rewritten as ⟦a⟧ by reader.py (font size drop), so a marker is explicit.
MARK = re.compile(r"⟦([^⟧]*)⟧")
AFFIL_WORD = re.compile(
    r"Universit|Laborator|\bLab\b|Department|Institut|School|Facult|Cent(?:re|er)\b|Colleg|"
    r"Research|Hospital|Academy|Ltd|Inc\.|Corporation|Headquarter", re.I)
AFFIL_LINE = re.compile(r"^\s*⟦[a-z\d]{1,2}⟧\s*[A-Z]")
FRONT_STOP = re.compile(
    r"^\s*(?:⟦?[*∗]⟧?\s*)?(?:Correspond|CONTACT\b|Abstract|Summary|A\s?B\s?S\s?T\s?R\s?A\s?C\s?T|a b s t r a c t|"
    r"A\s?R\s?T\s?I\s?C\s?L\s?E\s+I|a r t i c l e|Received|Accepted|©|Key\s?words|This work|E-?mail|https?:)")
MEMBERSHIP = re.compile(r"\([^()]*(?:Member|Fellow|IEEE)[^()]*\)")

# --- Corresponding author, one cue per convention ---------------------------
CORR_NAMED = re.compile(r"Corresponding\s*authors?\s*:\s*(.+?)(?=\n\s*(?:This work|ABSTRACT|The associate)|\n\s*\n|\Z)", re.S)
CORR_NAMED_PAIR = re.compile(r"([^(),;]+?)\s*\(\s*([^()\s]+@[^()\s]+?)\s*\)")
CORR_FOOTNOTE = re.compile(r"[*∗]\s*Corresponding\s*authors?\b[^\n]*\n?(.{0,400})", re.S | re.I)
CORR_MDPI = re.compile(r"[*∗]\s*Correspondence\s*:\s*([^\n]+(?:\n[^\n]*@[^\n]*)?)")
CORR_CONTACT = re.compile(r"CONTACT\s+(.+?)\s+(" + EMAIL.pattern + ")", re.S)
# Springer prints an envelope icon that PyPDF2 returns as "(&)" or as a lone "B".
ENVELOPE_LINE = re.compile(r"(?m)^B\s+(?=[A-Z])")
CORR_ANY = re.compile(r"Correspond(?:ing|ence)|CONTACT\b|E-?mail", re.I)

# --- Publisher --------------------------------------------------------------
DOI_PREFIX = {
    "10.1016": "Elsevier", "10.1109": "IEEE", "10.1007": "Springer", "10.1186": "Springer",
    "10.1038": "Springer", "10.1002": "Wiley", "10.1111": "Wiley", "10.3390": "MDPI",
    "10.1080": "Taylor & Francis", "10.1145": "ACM", "10.1371": "PLOS", "10.3389": "Frontiers",
}
PUBLISHER_CUES = {
    "Elsevier": re.compile(r"Elsevier\s*(?:B\.?\s?V|Ltd|Inc)|ScienceDirect|elsevier\.com/locate", re.I),
    "IEEE": re.compile(r"©\s*\d{4}\s*IEEE|\bIEEE Access\b|IEEE Transactions|ieeexplore", re.I),
    "Springer": re.compile(r"©[^\n]{0,60}Springer|Springer Nature|link\.springer", re.I),
    "Wiley": re.compile(r"John Wiley|Wiley Periodicals|onlinelibrary\.wiley", re.I),
    "MDPI": re.compile(r"Licensee\s*MDPI|www\.mdpi\.com", re.I),
    "Taylor & Francis": re.compile(r"Taylor\s*&\s*Francis|tandfonline\.com|Informa UK", re.I),
    "ACM": re.compile(r"Association for Computing Machinery|dl\.acm\.org", re.I),
    "PLOS": re.compile(r"journals\.plos\.org", re.I),
    "Frontiers": re.compile(r"frontiersin\.org", re.I),
}


def normalize_doi(value):
    """10.xxxx/xxxxx: no URL prefix, no inner whitespace, no trailing punctuation."""
    value = re.sub(r"\s+", "", value or "")
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", "", value, flags=re.I)
    value = value.rstrip(".,;:")
    if value.endswith(")") and value.count("(") < value.count(")"):
        value = value[:-1]
    return value
