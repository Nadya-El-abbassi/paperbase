"""Paperbase web app:  python -m webapp.app   then open http://127.0.0.1:5000"""
import mimetypes
import os
import re
import sys
import threading
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_file

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import dataset as D            # noqa: E402
from pipeline.extract import FIELDS          # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAX_UPLOAD_MB = 60
# Windows can map .js to text/plain in its registry; browsers then refuse to run the scripts.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("application/wasm", ".wasm")


def create_app(papers=ROOT / "papers", data=ROOT / "data"):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
    papers, data = Path(papers), Path(data)
    data.mkdir(parents=True, exist_ok=True)
    papers.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    # Sync with the folder: forget deleted PDFs, extract new ones, keep the rest as is.
    stored = D.load_json(data / "records.json", [])
    on_disk = {p.relative_to(papers).as_posix(): p for p in sorted(papers.rglob("*")) if p.suffix.lower() == ".pdf"}
    records = [r for r in stored if r["source_file"] in on_disk]
    for name in on_disk.keys() - {r["source_file"] for r in records}:
        print(f"Extracting {name}")
        record = D.process_pdf(on_disk[name], papers)
        if any(r["id"] == record["id"] for r in records):
            record["notes"].append("duplicate file: same content as another PDF of the library")
            record["id"] += f"-{len(records)}"
        records.append(record)
    records.sort(key=lambda r: r["source_file"])
    store = {"records": records, "reviews": D.load_json(data / "reviews.json", {})}

    def save_records():
        D.flag_duplicates(store["records"])
        store["index"] = D.SearchIndex(store["records"])
        D.save_json(data / "records.json", store["records"])
        D.export_csv(D.to_frame(store["records"]), data / "papers_dataset.csv")

    save_records()

    def find(rid):
        return next((r for r in store["records"] if r["id"] == rid), None) or abort(404)

    def public(record):
        return {k: v for k, v in record.items() if k != "raw_text"}

    def corrections():
        return {rid: {f: v["value"] for f, v in fields.items() if v["verdict"] == "wrong"}
                for rid, fields in store["reviews"].items()}

    @app.before_request
    def same_origin_writes():
        # A custom header cannot be sent cross-site without a CORS preflight, which we never grant.
        if request.method in ("POST", "PUT", "DELETE") and request.headers.get("X-Paperbase") != "1":
            abort(403)

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        if response.mimetype != "application/pdf":      # a CSP on the PDF itself breaks some built-in viewers
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; img-src 'self' data: blob:; object-src 'self'; frame-ancestors 'self'; base-uri 'none'")
        return response

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error=f"Upload larger than {MAX_UPLOAD_MB} MB."), 413

    @app.get("/")
    def home():
        return app.send_static_file("index.html")

    @app.get("/api/state")
    def state():
        return jsonify(fields=FIELDS, records=[public(r) for r in store["records"]], reviews=store["reviews"])

    @app.get("/api/search")
    def search():
        return jsonify(store["index"].search(request.args.get("q", "")[:200]))

    @app.get("/api/papers/<rid>")
    def paper(rid):
        record = find(rid)
        row = D.to_frame([record], corrections()).iloc[0]
        return jsonify(raw_text=record["raw_text"], bibtex=D.to_bibtex(row), similar=store["index"].similar(rid))

    @app.get("/api/papers/<rid>/pdf")
    def pdf(rid):
        path = (papers / find(rid)["source_file"]).resolve()
        if not path.is_relative_to(papers.resolve()) or not path.is_file():
            abort(404)
        return send_file(path, mimetype="application/pdf")

    @app.post("/api/papers")
    def upload():
        added, refused = [], []
        target = papers / D.UPLOADS
        target.mkdir(exist_ok=True)
        for item in request.files.getlist("files"):
            shown = Path((item.filename or "file").replace("\\", "/")).name
            blob = item.read()
            if b"%PDF-" not in blob[:1024]:
                refused.append({"file": shown, "why": "not a PDF file"})
                continue
            name = re.sub(r"[^\w.-]+", "_", shown).strip("._")[-120:] or "paper"
            if not name.lower().endswith(".pdf"):
                name += ".pdf"
            path, n = target / name, 1
            with lock:
                while path.exists():
                    n += 1
                    path = target / f"{Path(name).stem}_{n}.pdf"
                path.write_bytes(blob)
                known = next((r for r in store["records"] if r["id"] == D.file_id(path)), None)
                if known:
                    path.unlink()
                    refused.append({"file": shown, "why": f"already in the library ({known['source_file']})"})
                    continue
                record = D.process_pdf(path, papers)
                store["records"].append(record)
                save_records()
            added.append(record["id"])
        return jsonify(added=added, refused=refused)

    @app.delete("/api/papers/<rid>")
    def delete(rid):
        record = find(rid)
        if record["folder"] != D.UPLOADS:
            abort(403)                       # the original corpus is read-only
        with lock:
            (papers / record["source_file"]).unlink(missing_ok=True)
            store["records"].remove(record)
            store["reviews"].pop(rid, None)
            D.save_json(data / "reviews.json", store["reviews"])
            save_records()
        return jsonify(ok=True)

    @app.put("/api/papers/<rid>/review")
    def review(rid):
        find(rid)
        body = request.get_json(force=True, silent=True) or {}
        field, verdict = body.get("field"), body.get("verdict")
        if field not in FIELDS or verdict not in ("ok", "wrong", None):
            abort(400)
        value = str(body.get("value") or "").strip()[:8000]
        if field == "year" and verdict == "wrong" and value and not re.fullmatch(r"(?:19|20)\d{2}", value):
            return jsonify(error="The year must have four digits."), 400
        with lock:
            fields = store["reviews"].setdefault(rid, {})
            if verdict:
                fields[field] = {"verdict": verdict, "value": value if verdict == "wrong" else ""}
            else:
                fields.pop(field, None)
            D.save_json(data / "reviews.json", store["reviews"])
        return jsonify(fields)

    @app.get("/api/quality")
    def quality():
        records = store["records"]
        if not records:
            return jsonify(papers={}, rate={}, reference={}, audit={}, wrong=[])
        rate = D.extraction_rate(records)
        audit = [(rid, f, v["verdict"] == "ok") for rid, fs in store["reviews"].items() for f, v in fs.items()]
        reference = D.load_reference(data)
        verdicts = list(D.compare_with_reference(records, reference))
        sizes = rate["papers"].to_dict()
        found = {g: {f: [sum(r["fields"][f]["status"] == "found" for r in records if r["group"] == g), n]
                     for f in FIELDS} for g, n in sizes.items()}
        return jsonify(papers=sizes, rate=found, audit=D.accuracy(records, audit),
                       reference=D.accuracy(records, verdicts), wrong=[[rid, f] for rid, f, ok in verdicts if not ok])

    def selected():
        ids = [i for i in request.args.get("ids", "").split(",") if i]
        return [r for r in store["records"] if not ids or r["id"] in ids]

    def download(body, name, kind):
        return Response(body, mimetype=kind, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/export.csv")
    def export_csv():
        audited = request.args.get("audited") == "1"
        frame = D.to_frame(selected(), corrections() if audited else None)
        name = "papers_dataset_audited.csv" if audited else "papers_dataset.csv"
        return download(frame.to_csv(index=False).encode("utf-8-sig"), name, "text/csv")

    @app.get("/api/export.bib")
    def export_bib():
        frame = D.to_frame(selected(), corrections())
        return download("\n\n".join(D.to_bibtex(row) for _, row in frame.iterrows()) + "\n",
                        "papers.bib", "application/x-bibtex")

    return app


if __name__ == "__main__":
    create_app().run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)), threaded=True)
