# Agimat Lexical & Semantic Analyzer IDE

Standalone Flask web application for the **Agimat** domain-specific programming language, containing both the **Lexical Analyzer** (`/`) and the **VS Code-style Semantic Analyzer IDE** (`/semantic`), pre-configured for zero-cost deployment on **Vercel**.

## Routes

| Route | Description |
| --- | --- |
| `/` | Agimat Lexical Analyzer (token table & JSON stream) |
| `/semantic` | Agimat Semantic Analyzer IDE (VS Code Dark Modern / Light Modern workbench with per-line diagnostics, Error Lens, Explorer + Outline, Problems pane, Line Audit, Symbol Table, and Decorated AST) |
| `POST /tokenize` | Lexer API endpoint |
| `POST /semantic/analyze` | 4-pass static semantic analyzer API endpoint |

## Local Development

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000/semantic` (or `http://127.0.0.1:5000/`).

## Running Tests

```bash
python agimat_lexer.py --test
python agimat_semantic.py --test
python -m unittest discover -s tests -v
```

## Deploying to Vercel (Free Hobby Tier)

1. Push this repository to your GitHub account.
2. Open [vercel.com/new](https://vercel.com/new) and import the repository.
3. Keep default settings (no build command or custom output directory required — `vercel.json` routes all requests to `api/index.py` and bundles `templates/` and `static/`).
4. Click **Deploy** and open `/semantic` on your generated `.vercel.app` URL.
