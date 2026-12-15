# Agimat Lexer Web App — Local Setup

This project is called the Agimat lexical analyzer with a Flask backend and a vanilla HTML/CSS/JavaScript frontend. It performs lexical analysis only, not syntax checking, program execution, or AI inference (as shown in our PL Documentation).

## Structure

```
agimat-web-app/
├── agimat_lexer.py
├── agimat_parser.py
├── agimat_semantic.py
├── app.py
├── requirements.txt
├── .gitignore
├── templates/
│   ├── index.html
│   └── semantic.html
├── static/
│   ├── style.css
│   ├── script.js
│   ├── semantic.css
│   └── semantic.js
└── tests/
    └── test_app.py
```

## Windows setup (PowerShell in VS Code)

1. Install Python 3.10+ and verify: `py --version`.
2. Open the project root folder in VS Code.
3. Create a virtual environment: `py -m venv .venv`.
4. Activate it: `.\.venv\Scripts\Activate.ps1`. (If PowerShell blocks the script, run this first: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`). Or run this, `.\.venv\Scripts\python.exe app.py`
5. Install Flask: `python -m pip install -r requirements.txt`.
6. Run lexer tests: `python agimat_lexer.py --test`.
7. Run semantic analyzer tests: `python agimat_semantic.py --test`.
8. Run Flask integration tests: `python -m unittest discover -s tests -v`.
9. Start server: `python app.py`.
10. Visit **http://127.0.0.1:5000** (Lexical Analyzer) or **http://127.0.0.1:5000/semantic** (Semantic Analyzer IDE).

If PowerShell blocks activation, run `.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.venv\Scripts\python.exe app.py` instead; this does not require activating the environment.

## Flask API

`POST /tokenize` accepts JSON:

```json
{"code":"if ready then { show \"OK\"; }","include_noise":false}
```

It returns:

```json
{"count":7,"tokens":[{"type":"RESERVED","lexeme":"if","line":1,"col":1}]}
```

The response shown above is shortened: the real request returns all 7 tokens.

Lexical errors yield HTTP 400 with `error`, `line` and `column`. Malformed requests yield HTTP 400 with an `error` message.

## Important

- If your current GitHub repository already contains `app.py`, review it before replacing it. The example `app.py` here can be used wholesale only if you do not need any existing routes.
- Keep the existing `agimat_lexer.py` if it is identical to the provided unified lexer.
- Flask automatically serves `/static/` assets and looks for HTML in `/templates/`.
- Use **http://127.0.0.1:5000** rather than opening `index.html` directly, because the frontend calls Flask's `/tokenize` endpoint.
- `debug=True` is for local development only.
- Do not add Node.js/npm or a database for this implementation.
