# Paperbase: from scientific PDFs to a structured dataset

Author: **Nadya EL ABBASSI**

## 1. Description and objectives

Paperbase reads a folder of research papers in PDF format from different publishers (Elsevier, IEEE, MDPI, Springer, Taylor & Francis). It extracts their bibliographic information with regular expressions and simple rules, then writes one row per paper to a CSV file. A local website lets you search the papers, check each extracted value on the original PDF, correct it, and measure quality for each publisher.

Objectives:

- Convert PDFs with different layouts into one common structure.
- Keep the origin of each value: source file, page, rule used and source text.
- Tell a field that is absent from the paper from a field that the rules failed to detect.
- Measure the extraction quality for each publisher instead of assuming it.

## 2. Technologies, libraries and frameworks

| Technology | Use in the project |
|---|---|
| Python 3.10+ | Main language |
| PyPDF2 | Extracts text and metadata from the PDFs |
| re (regular expressions) | Detects DOI, emails, years and section headings |
| pandas | Builds the dataset, checks it and exports the CSV |
| wordninja | Restores spaces lost during text extraction |
| pycryptodome | Lets PyPDF2 open encrypted PDFs that need no password |
| Flask | Web server |
| HTML, CSS, JavaScript | Website interface |
| pdf.js | Displays the PDF pages in the website |
| Jupyter Notebook | Presents the analysis step by step |
| pytest | Automated tests |
| Docker (optional) | Runs the website in a container |

No AI model is used for the extraction.

## 3. Resources and dependencies

- Python 3.10 or later, and a recent web browser.
- The Python packages listed in `requirements.txt`.
- The research papers, in `papers/`, with one sub-folder per publisher (`papers/Elsevier/`, `papers/IEEE/`...).
- An internet connection for the installation only. No API key is needed.

The PDFs belong to their publishers. They are in the submitted archive but not in the GitHub repository. After cloning from GitHub, add the PDFs to `papers/` first.

## 4. Installation and use

Open a terminal in the project folder.

**Windows**

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run_pipeline.py
.venv\Scripts\python -m webapp.app
```

**Linux or macOS**

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_pipeline.py
.venv/bin/python -m webapp.app
```

Then open http://127.0.0.1:5000 in the browser. Press Ctrl+C in the terminal to stop the website.

**Configuration (optional)**

- Other papers folder: add its path after `run_pipeline.py`.
- Other port: set the `PORT` environment variable before starting the website.

**Using the website**

- **Library**: search and filter the papers, add PDFs, export to CSV or BibTeX.
- **Paper**: see the extracted values highlighted on the PDF, mark them *Correct* or *Wrong*, and correct them.
- **Quality**: compare the results for each publisher and each field.

## 5. Reproduce and test the results

On Windows (on Linux or macOS, replace `.venv\Scripts\python` with `.venv/bin/python`):

```
.venv\Scripts\python run_pipeline.py
.venv\Scripts\python -m pytest
.venv\Scripts\python -m notebook notebook.ipynb
```

- The first command rebuilds `data/papers_dataset.csv` and prints the quality tables.
- The second command runs the automated tests.
- The third command opens the notebook with the full analysis.

**Result on the 12 papers (5 publishers):** a value is found for all 132 fields, and 131 match the reference values. The only error is one keyword, `multilayerperceptron`, where a space was lost.

## 6. Project structure

| Path | Content |
|---|---|
| `run_pipeline.py` | Runs the extraction and creates the CSV |
| `notebook.ipynb` | Analysis and comparison between publishers |
| `pipeline/` | PDF reading, regular expressions, extraction, dataset |
| `webapp/` | Flask server and website |
| `tests/` | Automated tests |
| `data/papers_dataset.csv` | Final dataset, one row per paper |
| `data/reference.json` | Expected values used to measure accuracy |

**Dataset columns:** `source_file`, `title`, `journal`, `publisher`, `authors`, `affiliations`, `corresponding_author`, `corresponding_email`, `abstract`, `year`, `doi`, `keywords`, `raw_text`, `extraction_notes`, `publisher_method`, `author_affiliation_map`.

## 7. Limits

- The rules were written using these 12 papers, so the score is optimistic. Other publishers may give more errors.
- Scanned PDFs are not supported because they need OCR. They are kept in the dataset with a warning.
- PyPDF2 can lose spaces or characters. These cases are reported in `extraction_notes` when they are detected.
- The website has no login and is meant for local use only.
