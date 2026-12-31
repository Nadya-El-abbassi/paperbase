"""Behaviour on whole papers: real corpus, synthetic layouts, and broken files."""
import shutil
from pathlib import Path

import pytest
from PyPDF2 import PdfWriter

from pipeline import dataset as D
from pipeline.extract import FIELDS, Extractor
from pipeline.reader import Document

ROOT = Path(__file__).resolve().parent.parent
PAPERS = sorted((ROOT / "papers").rglob("*.pdf"))


def synthetic(text, **metadata):
    doc = Document(Path("x.pdf"), pages=[text], marked=[text], metadata=metadata, n_pages=1)
    first = text.strip().split("\n")[0]
    doc.chunks = [[(18.0, first), (10.0, text[len(first):])]]
    return Extractor(doc).run()


BODY = "This study measures how rule based extraction behaves on documents it has never seen before. " * 5


def test_unknown_layout_without_doi_is_absent_not_failed():
    r = synthetic("A Small Study of Reading Things\nAda Lovelace and Alan Turing\nUniversity of Somewhere, France\n"
                  f"Abstract\n{BODY}\n1 Introduction\nText [1] Smith 2018.")
    assert r.fields["doi"]["status"] == "absent"
    assert r.fields["corresponding_email"]["status"] == "absent"
    assert r.fields["year"]["status"] == "not_detected"           # 2018 is a citation, it must not be used
    assert r.fields["authors"]["value"] == "Ada Lovelace; Alan Turing"
    assert any("missing DOI" in n for n in r.notes)


def test_doi_of_the_paper_beats_a_cited_doi():
    r = synthetic("A Small Study of Reading Things\nAda Lovelace\nUniversity of Somewhere, France\n"
                  f"Abstract\n{BODY} See 10.1109/OTHER.2001.1234.\n1 Introduction\nhttps://doi.org/10.1002/abc.12345\n")
    assert r.fields["doi"]["value"] == "10.1002/abc.12345"
    assert r.fields["publisher"]["value"] == "Wiley"


def test_several_corresponding_authors():
    r = synthetic("A Small Study of Reading Things\nAda Lovelace⟦1⟧, Alan Turing⟦2⟧\n⟦1⟧University of Somewhere, France\n"
                  "⟦2⟧Institute of Elsewhere, Italy\nCorresponding authors: Ada Lovelace (ada@some.fr) and Alan Turing (alan@else.it)\n"
                  f"Abstract\n{BODY}\n1 Introduction\n")
    assert r.fields["corresponding_author"]["value"] == "Ada Lovelace; Alan Turing"
    assert r.fields["corresponding_email"]["value"] == "ada@some.fr; alan@else.it"
    assert r.author_links == [["Ada Lovelace", ["1"]], ["Alan Turing", ["2"]]]


def test_bad_files_keep_a_row(tmp_path):
    (tmp_path / "ieee").mkdir()
    (tmp_path / "ieee" / "broken.pdf").write_bytes(b"%PDF-1.4 this is not a real file")
    writer = PdfWriter()
    writer.add_blank_page(300, 300)
    writer.write(str(tmp_path / "ieee" / "scan.pdf"))
    locked = PdfWriter()
    locked.add_blank_page(300, 300)
    locked.encrypt("secret")
    locked.write(str(tmp_path / "ieee" / "locked.pdf"))
    records = {Path(r["source_file"]).stem: r for r in D.process_folder(tmp_path)}
    assert len(records) == 3
    assert "unreadable" in records["broken"]["error"]
    assert "unreadable" in records["locked"]["error"]
    assert any("OCR" in n for n in records["scan"]["notes"])
    assert all(f["status"] == "not_detected" for f in records["scan"]["fields"].values())
    assert len(D.export_csv(D.to_frame(list(records.values())), tmp_path / "x.csv")) == 3


@pytest.mark.skipif(len(PAPERS) < 12, reason="course corpus not in papers/")
def test_corpus_regression_and_csv(tmp_path):
    records = D.process_folder(ROOT / "papers")
    reference = D.load_reference(ROOT / "data")
    wrong = {(r["source_file"], f) for r in records for rid, f, ok in D.compare_with_reference([r], reference) if not ok}
    # One known miss: 'multilayerperceptron' (line break lost by PyPDF2).
    assert {f for _, f in wrong} <= {"keywords"} and len(wrong) <= 1
    assert list(D.export_csv(D.to_frame(records), tmp_path / "x.csv").columns) == D.COLUMNS


@pytest.fixture
def client(tmp_path):
    from webapp.app import create_app
    app = create_app(tmp_path / "papers", tmp_path / "data")
    return app.test_client()


def test_web_upload_review_export(client, tmp_path):
    ok = {"X-Paperbase": "1"}
    writer = PdfWriter()
    writer.add_blank_page(300, 300)
    writer.write(str(tmp_path / "a.pdf"))

    def send(name, path, headers=ok):
        with open(path, "rb") as handle:
            return client.post("/api/papers", data={"files": (handle, name)}, headers=headers)

    assert send("a.pdf", tmp_path / "a.pdf", {}).status_code == 403          # no header: cross-site write refused
    (tmp_path / "evil.pdf").write_text("<script>alert(1)</script>")
    assert send("evil.pdf", tmp_path / "evil.pdf").json["refused"]
    rid = send("../../a.pdf", tmp_path / "a.pdf").json["added"][0]
    assert [p.name for p in (tmp_path / "papers" / "uploads").iterdir()] == ["a.pdf"]     # no path escape
    assert send("copy.pdf", tmp_path / "a.pdf").json["refused"]                          # same content twice

    put = lambda **body: client.put(f"/api/papers/{rid}/review", json=body, headers=ok)
    assert put(field="year", verdict="wrong", value="20x4").status_code == 400
    assert put(field="title", verdict="wrong", value="Fixed title").status_code == 200
    assert "Fixed title" not in client.get("/api/export.csv").text
    assert "Fixed title" in client.get("/api/export.csv?audited=1").text
    assert client.get("/api/quality").json["audit"]["Unknown"]["title"] == [0, 1]
    assert client.delete(f"/api/papers/{rid}", headers=ok).status_code == 200
    assert client.get("/api/state").json["records"] == []
    assert client.get("/api/quality").status_code == 200
