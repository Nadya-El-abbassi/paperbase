"""Command line entry point:  python run_pipeline.py [papers folder]"""
import sys
from pathlib import Path

from pipeline import dataset as D
from pipeline.extract import FIELDS

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"


def main():
    papers = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE / "papers"
    if not papers.is_dir():
        sys.exit(f"Folder not found: {papers}\nAdd the papers first: see 'Step 2: add the papers' in README.md.")
    DATA.mkdir(exist_ok=True)

    files = D.inventory(papers)
    print("Files per folder and extension")
    print(files.groupby(["folder", "extension"]).size().to_string(), "\n\nExtracting")
    records = D.process_folder(papers, print)
    if not records:
        sys.exit(f"No PDF found in {papers}\nSee 'Step 2: add the papers' in README.md.")
    D.save_json(DATA / "records.json", records)
    csv = DATA / "papers_dataset.csv"
    D.export_csv(D.to_frame(records), csv)

    print("\nExtraction rate (%)")
    print(D.extraction_rate(records).T.to_string())
    reference = D.load_reference(DATA)
    table = D.accuracy(records, D.compare_with_reference(records, reference))
    if table:
        print("\nAccuracy against data/reference.json (correct/checked)")
        print(f"{'':22}" + "".join(f"{p:>18}" for p in table))
        for f in FIELDS:
            print(f"{f:22}" + "".join(f"{'%d/%d' % tuple(table[p].get(f, (0, 0))):>18}" for p in table))
    bad = [r["source_file"] for r in records if r["error"]]
    print(f"\n{len(records)} rows -> {csv}" + (f"\nFiles with read errors: {bad}" if bad else ""))


if __name__ == "__main__":
    main()
