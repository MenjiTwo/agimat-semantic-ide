""" Unified lexical analyzer for Agimat.

This module deliberately performs *lexical analysis only*. It does not parse,
validate, or execute Agimat statements, or call any language model.

Requires Python 3.10+ and no third-party packages. """

from __future__ import annotations

from dataclasses import dataclass
import argparse
import json
from pathlib import Path


# Original classification tables were contributed by the group's modules.
# Added the categories identified in sections 2.4-2.5 of the PL proposal.
RESERVED_WORDS = frozenset({
    "model", "agent", "infer", "schema", "dispatch",           # LLM constructs
    "string", "int", "float", "bool", "list",                  # Data types
    "if", "else", "for", "while", "in",                        # Control flow
    "read", "show",                                            # Input/output
})
KEYWORDS = frozenset({
    "persona", "equip", "guard", "assert", "ground",
    "retain", "bind", "strategy", "as",
})
LOGICAL_OPERATORS = frozenset({"not", "and", "or"})
BOOLEAN_LITERALS = frozenset({"true", "false"})
NOISE_WORDS = frozenset({"to", "using", "with", "then"})

# Retains the delimiter names used in the team's delimiter/bracket module.
DELIMITERS = {
    ";": "SEMICOLON", ",": "COMMA", ":": "COLON",
    "(": "LPAREN", ")": "RPAREN",
    "{": "LBRACE", "}": "RBRACE",
    "[": "LBRACKET", "]": "RBRACKET",
    ".": "DOT",
}
DOUBLE_OPERATORS = frozenset({"<=", ">=", "==", "!="})


@dataclass(frozen=True)
class Token:
    """A token with a lexeme and 1-based source location."""

    type: str
    lexeme: str
    line: int
    col: int

    def to_dict(self) -> dict[str, str | int]:
        return {
            "type": self.type,
            "lexeme": self.lexeme,
            "line": self.line,
            "col": self.col,
        }


class LexicalError(ValueError):
    """A lexically invalid character, number, or unterminated string/comment."""

    def __init__(self, message: str, line: int, col: int) -> None:
        self.line = line
        self.col = col
        super().__init__(f"{message} (line {line}, column {col})")


def _identifier_start(char: str) -> bool:
    return ("A" <= char <= "Z") or ("a" <= char <= "z") or char == "_"


def _ascii_digit(char: str) -> bool:
    return "0" <= char <= "9"


def _identifier_body(char: str) -> bool:
    return _identifier_start(char) or _ascii_digit(char)


def classify_word(word: str) -> str:
    """Classify an already-scanned *complete* ASCII identifier.

    The language is case-sensitive. 'and' is an Agimat reserved word but is
    labeled LOGICAL to retain the operator team's more descriptive token type.
    """
    if word in NOISE_WORDS:
        return "NOISE"
    if word in BOOLEAN_LITERALS:
        return "BOOLEAN_LITERAL"
    if word in LOGICAL_OPERATORS:
        return "LOGICAL"
    if word in RESERVED_WORDS:
        return "RESERVED"
    if word in KEYWORDS:
        return "KEYWORD"
    return "IDENTIFIER"


class AgimatLexer:
    """Single-pass, O(n) scanner for Agimat source code."""

    def __init__(self, source: str, *, include_noise: bool = False) -> None:
        if not isinstance(source, str):
            raise TypeError("source must be a string")
        self.source = source
        self.length = len(source)
        self.index = 0
        self.line = 1
        self.col = 1
        self._last_was_cr = False
        self.include_noise = include_noise
        self.tokens: list[Token] = []

    def _peek(self, offset: int = 0) -> str:
        i = self.index + offset
        return self.source[i] if i < self.length else ""

    def _advance(self) -> str:
        """Consume one character, counting CRLF as one newline."""
        char = self.source[self.index]
        self.index += 1
        if char == "\r":
            self.line += 1
            self.col = 1
        elif char == "\n":
            if not self._last_was_cr:
                self.line += 1
            self.col = 1
        else:
            self.col += 1
        self._last_was_cr = char == "\r"
        return char

    def _emit(self, kind: str, start: int, line: int, col: int) -> None:
        if kind != "NOISE" or self.include_noise:
            self.tokens.append(Token(kind, self.source[start:self.index], line, col))

    def _word(self) -> None:
        start, line, col = self.index, self.line, self.col
        while _identifier_body(self._peek()):
            self._advance()
        kind = classify_word(self.source[start:self.index])
        self._emit(kind, start, line, col)

    def _number(self) -> None:
        """Match integer, decimal float, or duration (e.g. 1200ms / 2s)."""
        start, line, col = self.index, self.line, self.col
        while _ascii_digit(self._peek()):
            self._advance()
        kind = "INTEGER_LITERAL"

        # A decimal point belongs to the number only when followed by a digit.
        if self._peek() == "." and _ascii_digit(self._peek(1)):
            kind = "FLOAT_LITERAL"
            self._advance()
            while _ascii_digit(self._peek()):
                self._advance()

        # Section 2.3 documents durations with suffixes 'ms' and 's'.
        # The suffix must end at an identifier boundary: '2s1' is not '2s' + '1'.
        if self.source.startswith("ms", self.index) and not _identifier_body(self._peek(2)):
            self._advance()
            self._advance()
            kind = "DURATION_LITERAL"
        elif self._peek() == "s" and not _identifier_body(self._peek(1)):
            self._advance()
            kind = "DURATION_LITERAL"

        # The documentation explicitly rejects identifiers such as '9lives'.
        if _identifier_start(self._peek()):
            while _identifier_body(self._peek()):
                self._advance()
            raise LexicalError(
                f"Invalid numeric literal {self.source[start:self.index]!r}", line, col
            )
        self._emit(kind, start, line, col)

    def _string(self) -> None:
        """Double-quoted string: backslash escapes exactly the next char."""
        start, line, col = self.index, self.line, self.col
        self._advance()  # opening double quote
        while self.index < self.length:
            char = self._peek()
            if char in "\r\n":
                raise LexicalError("Unterminated string literal", line, col)
            if char == '"':
                self._advance()
                self._emit("STRING", start, line, col)
                return
            if char == "\\":
                self._advance()
                if self._peek() == "" or self._peek() in "\r\n":
                    raise LexicalError("Unterminated string literal", line, col)
                self._advance()  # consume one escaped character
            else:
                self._advance()
        raise LexicalError("Unterminated string literal", line, col)

    def _line_comment(self) -> None:
        self._advance()  # /
        self._advance()  # /
        while self.index < self.length and self._peek() not in "\r\n":
            self._advance()

    def _block_comment(self) -> None:
        line, col = self.line, self.col
        self._advance()  # /
        self._advance()  # *
        while self.index < self.length:
            if self._peek() == "*" and self._peek(1) == "/":
                self._advance()
                self._advance()
                return
            self._advance()
        raise LexicalError("Unterminated block comment", line, col)

    def scan(self) -> list[Token]:
        """Return tokens in source order, excluding whitespace/comments/noise."""
        while self.index < self.length:
            char = self._peek()
            start, line, col = self.index, self.line, self.col

            if char in " \t\r\n":
                self._advance()
            elif char == "/" and self._peek(1) == "/":
                self._line_comment()
            elif char == "/" and self._peek(1) == "*":
                self._block_comment()
            elif char == '"':
                self._string()
            elif _identifier_start(char):
                self._word()
            elif _ascii_digit(char):
                self._number()
            elif char in "+-*/%":
                self._advance()
                self._emit("ARITHMETIC", start, line, col)
            elif char in "<>=!":
                if char + self._peek(1) in DOUBLE_OPERATORS:
                    self._advance()
                    self._advance()
                    self._emit("REL_DOUBLE", start, line, col)
                elif char == "!":
                    raise LexicalError("A standalone '!' is invalid; use 'not'", line, col)
                else:
                    self._advance()
                    self._emit("ASSIGN" if char == "=" else "REL_SINGLE", start, line, col)
            elif char in DELIMITERS:
                self._advance()
                self._emit(DELIMITERS[char], start, line, col)
            else:
                raise LexicalError(f"Unrecognized character {char!r}", line, col)

        return self.tokens


def tokenize(source: str, *, include_noise: bool = False) -> list[Token]:
    """Primary Python API. The returned Token objects have type/lexeme/line/col."""
    return AgimatLexer(source, include_noise=include_noise).scan()


def tokenize_dicts(source: str, *, include_noise: bool = False) -> list[dict[str, str | int]]:
    """Flask-friendly API: JSON-serializable dicts instead of Token objects."""
    return [token.to_dict() for token in tokenize(source, include_noise=include_noise)]


DEMO = '''// Agimat lexical analysis sample
model MistralBase = open("mistralai/Mistral-7B-Instruct-v0.3", temp=0.2);
int score = 5;
if score >= 3 then {
    show "Passed";
} else {
    show "Try again";
}
dispatch task to [CoderAgent, ReviewerAgent] strategy=consensus;
string summary = infer using MistralBase, "Hello";
ground with docs;
while latency < 1200ms and not done { show score; }
'''


def run_self_tests() -> bool:
    """Executable regression tests kept in this same file for simple sharing."""
    import unittest

    class LexerTests(unittest.TestCase):
        def pairs(self, source: str) -> list[tuple[str, str]]:
            return [(t.type, t.lexeme) for t in tokenize(source)]

        def test_keyword_reserved_and_id(self) -> None:
            self.assertEqual(self.pairs("model infer persona bind foo Model"), [
                ("RESERVED", "model"), ("RESERVED", "infer"),
                ("KEYWORD", "persona"), ("KEYWORD", "bind"),
                ("IDENTIFIER", "foo"), ("IDENTIFIER", "Model"),
            ])

        def test_all_reserved_and_keywords(self) -> None:
            for word in RESERVED_WORDS:
                self.assertEqual(self.pairs(word), [("RESERVED", word)])
            for word in KEYWORDS:
                self.assertEqual(self.pairs(word), [("KEYWORD", word)])

        def test_boolean_and_logical(self) -> None:
            self.assertEqual(self.pairs("true false not and or truex True _false1"), [
                ("BOOLEAN_LITERAL", "true"), ("BOOLEAN_LITERAL", "false"),
                ("LOGICAL", "not"), ("LOGICAL", "and"), ("LOGICAL", "or"),
                ("IDENTIFIER", "truex"), ("IDENTIFIER", "True"),
                ("IDENTIFIER", "_false1"),
            ])

        def test_noise_removed(self) -> None:
            self.assertEqual(self.pairs("if a then { ground with docs; }"), [
                ("RESERVED", "if"), ("IDENTIFIER", "a"), ("LBRACE", "{"),
                ("KEYWORD", "ground"), ("IDENTIFIER", "docs"),
                ("SEMICOLON", ";"), ("RBRACE", "}"),
            ])
            self.assertEqual([t.lexeme for t in tokenize("to using with then", include_noise=True)],
                             ["to", "using", "with", "then"])

        def test_noise_inside_string(self) -> None:
            self.assertEqual(self.pairs('show "then with to using";'), [
                ("RESERVED", "show"), ("STRING", '"then with to using"'),
                ("SEMICOLON", ";"),
            ])

        def test_all_operators(self) -> None:
            self.assertEqual(self.pairs("+ - * / % = < > <= >= == != not and or"), [
                *[("ARITHMETIC", op) for op in "+-*/%"],
                ("ASSIGN", "="), ("REL_SINGLE", "<"), ("REL_SINGLE", ">"),
                *[("REL_DOUBLE", op) for op in ("<=", ">=", "==", "!=")],
                ("LOGICAL", "not"), ("LOGICAL", "and"), ("LOGICAL", "or"),
            ])

        def test_invalid_exclamation(self) -> None:
            with self.assertRaisesRegex(LexicalError, "standalone"):
                tokenize("a ! b")

        def test_numbers_and_durations(self) -> None:
            self.assertEqual(self.pairs("3 0.8 1200ms 2s 0.5ms 3.14"), [
                ("INTEGER_LITERAL", "3"), ("FLOAT_LITERAL", "0.8"),
                ("DURATION_LITERAL", "1200ms"), ("DURATION_LITERAL", "2s"),
                ("DURATION_LITERAL", "0.5ms"), ("FLOAT_LITERAL", "3.14"),
            ])

        def test_invalid_numeric_identifiers(self) -> None:
            for source in ("9lives", "2s1", "123abc", "3msec", "5_int"):
                with self.subTest(source=source), self.assertRaises(LexicalError):
                    tokenize(source)

        def test_delimiters(self) -> None:
            self.assertEqual(self.pairs("; , : ( ) { } [ ] ."),
                             [(kind, lexeme) for lexeme, kind in DELIMITERS.items()])

        def test_double_quoted_string_escapes(self) -> None:
            self.assertEqual(self.pairs('show "say \\"Hello\\"";'), [
                ("RESERVED", "show"), ("STRING", '"say \\"Hello\\""'),
                ("SEMICOLON", ";"),
            ])

        def test_unterminated_string(self) -> None:
            with self.assertRaisesRegex(LexicalError, "Unterminated string"):
                tokenize('show "oops')
            with self.assertRaisesRegex(LexicalError, "Unterminated string"):
                tokenize('"line\nbreak"')

        def test_comment_ignored(self) -> None:
            self.assertEqual(self.pairs('int a; // show "fake"\n/* if then */ show a;'), [
                ("RESERVED", "int"), ("IDENTIFIER", "a"), ("SEMICOLON", ";"),
                ("RESERVED", "show"), ("IDENTIFIER", "a"), ("SEMICOLON", ";"),
            ])

        def test_unterminated_block_comment(self) -> None:
            with self.assertRaisesRegex(LexicalError, "Unterminated block comment"):
                tokenize("/* missing end")

        def test_division_not_comment(self) -> None:
            self.assertEqual(self.pairs("a / b"), [
                ("IDENTIFIER", "a"), ("ARITHMETIC", "/"), ("IDENTIFIER", "b")
            ])

        def test_identifiers_are_case_sensitive(self) -> None:
            self.assertEqual(self.pairs("if IF ifElse _tmp1"), [
                ("RESERVED", "if"), ("IDENTIFIER", "IF"),
                ("IDENTIFIER", "ifElse"), ("IDENTIFIER", "_tmp1"),
            ])

        def test_io_words_in_nested_statements(self) -> None:
            tokens = self.pairs('if ready { show "OK"; read query; }')
            self.assertIn(("RESERVED", "show"), tokens)
            self.assertIn(("RESERVED", "read"), tokens)

        def test_source_positions_crlf(self) -> None:
            tokens = tokenize("if a\r\n  show b;")
            self.assertEqual((tokens[0].line, tokens[0].col), (1, 1))
            self.assertEqual((tokens[2].line, tokens[2].col), (2, 3))

        def test_comments_preserve_lines(self) -> None:
            tokens = tokenize("/* a\nb */\nshow x;")
            self.assertEqual((tokens[0].line, tokens[0].col), (3, 1))

        def test_unicode_only_in_strings_or_comments(self) -> None:
            self.assertEqual(self.pairs('show "Kumusta 👋"; // 👋'), [
                ("RESERVED", "show"), ("STRING", '"Kumusta 👋"'),
                ("SEMICOLON", ";"),
            ])
            with self.assertRaisesRegex(LexicalError, "Unrecognized character"):
                tokenize("x 👋")

        def test_json_output(self) -> None:
            self.assertEqual(tokenize_dicts("show x;"), [
                {"type": "RESERVED", "lexeme": "show", "line": 1, "col": 1},
                {"type": "IDENTIFIER", "lexeme": "x", "line": 1, "col": 6},
                {"type": "SEMICOLON", "lexeme": ";", "line": 1, "col": 7},
            ])

        def test_demo_runs(self) -> None:
            self.assertTrue(tokenize(DEMO))

    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(LexerTests)
    )
    return result.wasSuccessful()


def main() -> None:
    parser = argparse.ArgumentParser(description="Agimat unified lexical analyzer")
    parser.add_argument("file", nargs="?", help="Path to an Agimat source file")
    parser.add_argument("--code", help="Scan a source string provided on the command line")
    parser.add_argument("--demo", action="store_true", help="Tokenize the built-in demonstration")
    parser.add_argument("--json", action="store_true", help="Print tokens as JSON")
    parser.add_argument("--include-noise", action="store_true", help="Show normally discarded NOISE tokens")
    parser.add_argument("--test", action="store_true", help="Run the built-in regression tests")
    args = parser.parse_args()

    if args.test:
        raise SystemExit(0 if run_self_tests() else 1)

    if args.code is not None:
        source = args.code
    elif args.file:
        source = Path(args.file).read_text(encoding="utf-8")
    else:
        source = DEMO

    try:
        tokens = tokenize(source, include_noise=args.include_noise)
    except LexicalError as exc:
        parser.exit(1, f"Lexical error: {exc}\n")

    if args.json:
        print(json.dumps([t.to_dict() for t in tokens], indent=2, ensure_ascii=False))
    else:
        print(f"{'TYPE':<19} {'LEXEME':<35} {'LINE':>4} {'COL':>4}")
        print("-" * 67)
        for token in tokens:
            print(f"{token.type:<19} {token.lexeme!r:<35} {token.line:>4} {token.col:>4}")
        print(f"\nTotal tokens: {len(tokens)}")


if __name__ == "__main__":
    main()
