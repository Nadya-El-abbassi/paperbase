<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="webapp/static/logo-dark.svg">
    <img alt="Paperbase" src="webapp/static/logo.svg" width="380">
  </picture>
</p>

<h1 align="center">From Scientific Papers to a Structured Research Dataset</h1>

<p align="center">
  <b>Paperbase turns a folder of research papers in PDF into structured data: it reads the text, extracts the title, authors, abstract, DOI and seven other fields with regular expressions and rules, and highlights each value on the page, for review in a web interface and export to CSV.</b>
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="PyPDF2 3.0.1" src="https://img.shields.io/badge/PyPDF2-3.0.1-B3261E">
  <img alt="Regex re" src="https://img.shields.io/badge/Regex-re-17203A">
  <img alt="pandas 2+" src="https://img.shields.io/badge/pandas-2%2B-150458?logo=pandas&logoColor=white">
  <img alt="Flask 3" src="https://img.shields.io/badge/Flask-3-3BABC3?logo=flask&logoColor=white">
  <img alt="JavaScript ES modules" src="https://img.shields.io/badge/JavaScript-ES%20modules-E8B800?logo=javascript&logoColor=white">
  <br>
  <img alt="pdf.js 5.7" src="https://img.shields.io/badge/pdf.js-5.7-C2410C">
  <img alt="Jupyter Notebook" src="https://img.shields.io/badge/Jupyter-Notebook-F37626?logo=jupyter&logoColor=white">
  <img alt="pytest 33 tests" src="https://img.shields.io/badge/pytest-33%20tests-0A9EDC?logo=pytest&logoColor=white">
  <img alt="Docker optional" src="https://img.shields.io/badge/Docker-optional-2496ED?logo=docker&logoColor=white">
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#technologies">Technologies</a> ·
  <a href="#field-extraction">Field extraction</a> ·
  <a href="#results">Results</a> ·
  <a href="#getting-started">Getting started</a> ·
  <a href="#limits">Limits</a>
</p>

Author: **Nadya EL ABBASSI**

## Objectives

- Convert PDFs with different layouts into one common structure.
- Keep the origin of each value: source file, page, rule used and source text.
- Tell a field that is absent from the paper from a field that the rules failed to detect.
- Measure the extraction quality for each publisher instead of assuming it.

## Features

- **Extraction**: 11 fields per paper, from five publishers with different layouts.
- **Traceability**: each value keeps its page, the rule used and the source text.
- **Review**: values are highlighted on the original PDF. Mark them *Correct* or *Wrong* and correct them.
- **Quality**: results compared for each publisher and each field.
- **Search**: ranked search, filters and similar papers.
- **Upload**: add new PDFs from the browser.
- **Export**: CSV, CSV with your corrections, or BibTeX.

## Architecture

```mermaid
flowchart LR
    A[PDF papers] --> B[Read the text<br>PyPDF2]
    B --> C[Repair spaces<br>and hyphens]
    C --> D[Extract 11 fields<br>regex and rules]
    D --> E[Build and check<br>pandas]
    E --> F[CSV dataset]
    E --> G[Website<br>Flask and pdf.js]
    G --> H[Manual review]
    H --> I[Corrected CSV<br>and quality scores]
```

| Path | Content |
|---|---|
| `run_pipeline.py` | Runs the extraction and creates the CSV |
| `notebook.ipynb` | Analysis and comparison between publishers |
| `pipeline/` | PDF reading, regular expressions, extraction, dataset |
| `webapp/` | Flask server and website |
| `tests/` | Automated tests |
| `data/papers_dataset.csv` | Final dataset, one row per paper |
| `data/reference.json` | Expected values used to measure accuracy |

## Technologies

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

## Field extraction

| Field | Main rule |
|---|---|
| Title | PDF metadata if the page confirms it, otherwise the largest text on the page |
| Authors and affiliations | Lines between the title and the abstract, linked by superscript markers |
| Corresponding author and email | One rule per publisher style: footnote, `Correspondence:`, `CONTACT`, envelope icon |
| Abstract | Text from its heading to the keywords, the article history or the introduction |
| Keywords | Text after `Keywords` or `Index Terms` |
| DOI | Pattern `10.xxxx/...` on the first two pages, even when split over two lines |
| Year | Online date first, then journal issue, then copyright line |
| Journal and publisher | Banner, citation line, copyright line, DOI prefix, PDF metadata |

A missing value is marked *absent from the paper* or *not detected by the rules*.

**Dataset columns:** `source_file`, `title`, `journal`, `publisher`, `authors`, `affiliations`, `corresponding_author`, `corresponding_email`, `abstract`, `year`, `doi`, `keywords`, `raw_text`, `extraction_notes`, `publisher_method`, `author_affiliation_map`.

## Results

Measured on 12 papers from 5 publishers:

| Measure | Result |
|---|---|
| Fields with a value | 132 of 132 |
| Values that match the reference | 131 of 132 |

The only error is one keyword, `multilayerperceptron`, where a space was lost. The rules were written using these same papers, so this score is optimistic.

No single rule works for every publisher. The rule that finds the corresponding email in Elsevier papers succeeds on 4 of 4, and on none of the papers from the other four publishers. The notebook gives the full comparison.

## Getting started

### Requirements

- Python 3.10 or later, and a recent web browser.
- The Python packages listed in `requirements.txt`.
- The 12 research papers of the course: [papers folder on Google Drive](https://drive.google.com/drive/folders/1ES4v0O8t-N_psmmHsLLEVQcaPOtLx0kR?usp=sharing).
- An internet connection for the installation only. No API key is needed.

### Step 1: get the project

Use the submitted archive, or clone this repository.

### Step 2: add the papers

**With the submitted archive, skip this step:** the papers are already in `papers/`.

The GitHub repository does not contain the PDFs, because they belong to their publishers. After cloning:

1. Open the [papers folder on Google Drive](https://drive.google.com/drive/folders/1ES4v0O8t-N_psmmHsLLEVQcaPOtLx0kR?usp=sharing) and select **Download all**.
2. Extract the downloaded archive.
3. Copy the `papers` folder into the project folder, next to `run_pipeline.py`.

The result must look like this:

```
paperbase/
├── run_pipeline.py
├── papers/
│   ├── Elsevier/
│   ├── IEEE/
│   ├── MDPI/
│   ├── Springer/
│   └── Taylor&Francis/
└── ...
```

If Google Drive creates several archives, extract them all into the same `papers` folder.

### Step 3: install and run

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

### Reproduce and test the results

On Windows (on Linux or macOS, replace `.venv\Scripts\python` with `.venv/bin/python`):

```
.venv\Scripts\python run_pipeline.py
.venv\Scripts\python -m pytest
.venv\Scripts\python -m notebook notebook.ipynb
```

- The first command rebuilds `data/papers_dataset.csv` and prints the quality tables. From a GitHub clone, the accuracy table has no abstract row (119 of 120 values match), because the reference abstracts are only in the submitted archive.
- The second command runs the automated tests.
- The third command opens the notebook with the full analysis.

## Limits

- Scanned PDFs are not supported because they need OCR. They are kept in the dataset with a warning.
- PyPDF2 can lose spaces or characters. These cases are reported in `extraction_notes` when they are detected.
- The website has no login and is meant for local use only.
- The rules may give more errors on publishers they have never seen.
