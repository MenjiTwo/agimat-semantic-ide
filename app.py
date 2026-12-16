"""Flask web interface for the Agimat lexical and semantic analyzers.

Local development:
    python app.py
Then open:
  - http://127.0.0.1:5000/          (Lexical Analyzer)
  - http://127.0.0.1:5000/semantic  (Semantic Analyzer IDE)

Vercel natively detects this file as a zero-configuration Flask entrypoint.
"""

from pathlib import Path

from flask import Flask, jsonify, render_template, request

from agimat_lexer import LexicalError, tokenize_dicts
from agimat_parser import scan_with_recovery
from agimat_semantic import analyze_semantics

BASE_DIR = Path(__file__).resolve().parent

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = 128 * 1024  # 128 KB request body limit


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/semantic")
def semantic_page():
    return render_template("semantic.html")


@app.post("/tokenize")
def tokenize_code():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Send a JSON object containing a 'code' string."), 400

    code = payload.get("code")
    include_noise = payload.get("include_noise", False)
    recover_invalid = payload.get("recover_invalid", False)

    if not isinstance(code, str):
        return jsonify(error="The 'code' field must be a string."), 400
    if not code.strip():
        return jsonify(error="Enter some Agimat code before analyzing."), 400
    if not isinstance(include_noise, bool):
        return jsonify(error="The 'include_noise' field must be true or false."), 400
    if not isinstance(recover_invalid, bool):
        return jsonify(error="The 'recover_invalid' field must be true or false."), 400

    if recover_invalid:
        tokens_obj, lex_errors = scan_with_recovery(code)
        tokens = [t.to_dict() for t in tokens_obj]
        return jsonify(
            tokens=tokens,
            count=len(tokens),
            invalid_count=sum(1 for t in tokens_obj if t.type == "INVALID"),
            errors=[e.to_dict() for e in lex_errors],
        )

    try:
        tokens = tokenize_dicts(code, include_noise=include_noise)
    except LexicalError as exc:
        return jsonify(error=str(exc), line=exc.line, column=exc.col), 400

    return jsonify(tokens=tokens, count=len(tokens))


@app.post("/semantic/analyze")
def semantic_analyze():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Send a JSON object containing a 'code' string."), 400

    code = payload.get("code")
    if not isinstance(code, str):
        return jsonify(error="The 'code' field must be a string."), 400
    if not code.strip():
        return jsonify(error="Enter some Agimat code before running semantic analysis."), 400

    report = analyze_semantics(code)
    return jsonify(report), 200


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="Input is too large (maximum request size: 128 KB)."), 413


if __name__ == "__main__":
    # Local development only. Do not deploy with debug=True.
    app.run(debug=True)
