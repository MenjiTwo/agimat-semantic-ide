import unittest

from app import app
from agimat_semantic import DEMO_VALID


class AppTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

    def test_frontend_loads(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Agimat", res.data)
        self.assertIn(b"/semantic", res.data)

    def test_semantic_page_loads(self):
        res = self.client.get("/semantic")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Semantic Analyzer", res.data)

    def test_static_files_load(self):
        for path in (
            "/static/style.css",
            "/static/script.js",
            "/static/semantic.css",
            "/static/semantic.js",
            "/static/agimat-logo.png",
        ):
            with self.client.get(path) as res:
                self.assertEqual(res.status_code, 200, f"Failed static path: {path}")

    def test_tokenize(self):
        res = self.client.post("/tokenize", json={"code": 'if ready then { show "OK"; }'})
        self.assertEqual(res.status_code, 200)
        lexemes = [t["lexeme"] for t in res.json["tokens"]]
        self.assertEqual(lexemes, ["if", "ready", "{", "show", '"OK"', ";", "}"])
        self.assertEqual(res.json["count"], 7)

    def test_include_noise(self):
        res = self.client.post("/tokenize", json={"code": "if x then { }", "include_noise": True})
        self.assertEqual(res.status_code, 200)
        self.assertIn({"type": "NOISE", "lexeme": "then", "line": 1, "col": 6}, res.json["tokens"])

    def test_lexical_error(self):
        res = self.client.post("/tokenize", json={"code": "a ! b"})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json["line"], 1)
        self.assertEqual(res.json["column"], 3)

    def test_missing_invalid_data(self):
        self.assertEqual(self.client.post("/tokenize", json={}).status_code, 400)
        self.assertEqual(self.client.post("/tokenize", json={"code": ""}).status_code, 400)
        self.assertEqual(self.client.post("/tokenize", json={"code": 123}).status_code, 400)
        self.assertEqual(self.client.post("/tokenize", json={"code": "show x;", "include_noise": "yes"}).status_code, 400)

    def test_semantic_analyze_valid(self):
        res = self.client.post("/semantic/analyze", json={"code": DEMO_VALID})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json["valid"])
        self.assertEqual(res.json["summary"]["error_count"], 0)
        self.assertTrue(len(res.json["line_report"]) > 10)
        self.assertTrue(len(res.json["symbols"]) > 5)

    def test_semantic_analyze_per_line_errors(self):
        code = (
            'int count = "bad";\n'
            'int count = 5;\n'
            'assert true;\n'
            'show missingVar;\n'
        )
        res = self.client.post("/semantic/analyze", json={"code": code})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json["valid"])
        self.assertEqual(res.json["summary"]["error_lines"], [1, 2, 3, 4])
        classes = [d["error_class"] for d in res.json["diagnostics"]]
        self.assertEqual(
            classes,
            ["TypeMismatchError", "RedeclarationError", "InvalidContextError", "UndeclaredIdentifierError"],
        )

    def test_semantic_analyze_bad_payload(self):
        self.assertEqual(self.client.post("/semantic/analyze", json={}).status_code, 400)
        self.assertEqual(self.client.post("/semantic/analyze", json={"code": "   "}).status_code, 400)
        self.assertEqual(self.client.post("/semantic/analyze", json={"code": 42}).status_code, 400)

    def test_invalid_token_reaches_parser_via_api(self):
        code = 'int 9lives = 1;\nint price = 10 @ 5;\nshow "ok";\n'
        res = self.client.post("/semantic/analyze", json={"code": code})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json["valid"])
        invalid_tokens = [t for t in res.json["tokens"] if t["type"] == "INVALID"]
        self.assertEqual([t["lexeme"] for t in invalid_tokens], ["9lives", "@"])
        self.assertEqual(res.json["summary"]["invalid_token_count"], 2)
        phases = {d["phase"] for d in res.json["diagnostics"]}
        self.assertIn("Lexical", phases)
        self.assertIn("Syntax", phases)
        self.assertTrue(
            any(d["phase"] == "Syntax" and d["error_class"] == "InvalidTokenError" for d in res.json["diagnostics"])
        )

    def test_syntax_errors_via_api(self):
        code = 'int score = 10\nint = 25;\nif score > 5 show "Hi";\n'
        res = self.client.post("/semantic/analyze", json={"code": code})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json["valid"])
        self.assertGreaterEqual(res.json["summary"]["syntax_errors"], 3)

    def test_tokenize_recover_invalid_mode(self):
        res = self.client.post("/tokenize", json={"code": "int 9lives = 1;", "recover_invalid": True})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json["invalid_count"], 1)
        self.assertTrue(any(t["type"] == "INVALID" and t["lexeme"] == "9lives" for t in res.json["tokens"]))
        self.assertEqual(len(res.json["errors"]), 1)


if __name__ == "__main__":
    unittest.main()
