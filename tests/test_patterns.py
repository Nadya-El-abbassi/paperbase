"""Each pattern on an expected example and on the tricky ones met in the corpus."""
import pytest

from pipeline import patterns as P
from pipeline.reader import clean_prose, fix_ligatures, unglue, vocabulary


@pytest.mark.parametrize("text, expected", [
    ("https://doi.org/10.1016/j.cose.2026.105170\nReceived", "10.1016/j.cose.2026.105170"),
    ("Digital Object Identifier 10.1 109/ACCESS.2024.3455410", "10.1109/ACCESS.2024.3455410"),   # space inside
    ("https://doi.org/10.3390/\nbiomedinformatics5030051\nCopyright", "10.3390/biomedinformatics5030051"),  # split
    ("see https://doi.org/10.1016/j.engappai.2019.103312.", "10.1016/j.engappai.2019.103312"),  # final dot
    ("(doi:10.1002/(SICI)1097-0258(19980815)17:15)", "10.1002/(SICI)1097-0258(19980815)17:15"),  # old Wiley form
])
def test_doi(text, expected):
    assert P.normalize_doi(P.DOI.search(text)[0]) == expected


@pytest.mark.parametrize("text", ["version 10.5 of the tool", "pp. 10.1-10.9", "10.12/ab"])
def test_not_a_doi(text):
    assert not P.DOI.search(text)


@pytest.mark.parametrize("text, expected", [
    ("E-mail address: z.elamrani@uca.ma(Z.ElamraniAbouElassad).forcrash", ["z.elamrani@uca.ma"]),
    ("a@uca.ma, b.c@uca.ac.ma", ["a@uca.ma", "b.c@uca.ac.ma"]),
    ("contact x@uca.maHajar", ["x@uca.ma"]),
    ("no address @ here", []),
])
def test_email(text, expected):
    assert P.EMAIL.findall(text) == expected


def year(text):
    return next((int(m[1]) for _, p in P.YEAR_CUES if (m := p.search(text))), None)


def test_year_prefers_publication_and_ignores_citations():
    assert year("Received 14 December 2025; Accepted 13 September 2026 Available online 17 September 2026") == 2026
    assert year("Availableonline25July2020") == 2020
    assert year("accepted 2 September 2024, date of publication 6 September 2024") == 2024
    assert year("as shown by (Wen et al., 2019) and by Smith (2021)") is None
    assert year("Available online xxxx\nIntelligence 87 (2020) 103312") == 2020


@pytest.mark.parametrize("text", ["ABSTRACT The detection", "A B S T R A C T\nDriving", "simulatora b s t r a c t\nReal",
                                  "\nAbstract\nRoad", "\nAbstract. Human", "Edge ComputingABSTRACT\nHealth", "\nSummary\nWe"])
def test_abstract_heading(text):
    assert P.ABSTRACT_HEAD.search(text)


def test_abstract_heading_not_in_prose():
    assert not P.ABSTRACT_HEAD.search("The abstract structure of the graph. In summary we show")


@pytest.mark.parametrize("text", ["Keywords: a", "Key words a", "INDEX TERMS Zero-day", "KEYWORDS\nCrash", "Index Terms—x"])
def test_keywords_heading(text):
    assert P.KEYWORDS_HEAD.match(text)


def test_text_repairs():
    assert fix_ligatures("classi ﬁcation") == "classification"
    assert fix_ligatures("three out of ﬁve") == "three out of five"
    vocab = vocabulary("the over-sampling of real-time data and real-time events")
    assert clean_prose("al-\ngorithms for real-\ntime data", vocab) == "algorithms for real-time data"
    assert "over-sampling" in clean_prose("with over-sampling here", vocab)
    assert clean_prose("psychophysical val-ues", vocab) == "psychophysical values"
    assert unglue("Crashpredictionplaysakeyrole", {}) == "Crash prediction plays a key role"
