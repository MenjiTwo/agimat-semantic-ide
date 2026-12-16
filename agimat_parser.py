"""Parser, AST definitions, and multi-error recovery scanner for Agimat.

Implements Agimat's complete EBNF grammar (Sections 2.10-2.11 and the Syntax
Analyzer specification) on top of agimat_lexer.py, with line-accurate source
positions and panic-mode recovery so lexical, syntax, and semantic errors
across multiple lines are all reported in a single pass.

Requires Python 3.10+ and no third-party packages.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agimat_lexer import (
    DELIMITERS,
    DOUBLE_OPERATORS,
    Token,
    _ascii_digit,
    _identifier_body,
    _identifier_start,
    classify_word,
)

PRIMITIVE_TYPES = frozenset({"string", "int", "float", "bool", "list"})
AGENT_DIRECTIVES = frozenset({"bind", "persona", "equip", "retain"})
SYNC_KEYWORDS = frozenset({
    "model", "schema", "agent", "read", "show", "guard", "dispatch",
    "if", "else", "for", "while", "ground", "assert",
    "string", "int", "float", "bool", "list",
    "bind", "persona", "equip", "retain",
})


@dataclass
class Diagnostic:
    """A source-pinned lexical, syntax, or semantic diagnostic."""

    phase: str          # "Lexical" | "Syntax" | "Semantic"
    error_class: str    # e.g. "TypeMismatchError", "LexicalError", "SyntaxError"
    message: str
    line: int
    col: int
    end_col: int | None = None
    severity: str = "error"  # "error" | "warning"
    hint: str = ""
    source_line: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "error_class": self.error_class,
            "severity": self.severity,
            "line": self.line,
            "col": self.col,
            "end_col": self.end_col if self.end_col is not None else self.col + 1,
            "message": self.message,
            "hint": self.hint,
            "source_line": self.source_line,
        }


def _line_text(lines: list[str], line: int) -> str:
    if 1 <= line <= len(lines):
        return lines[line - 1]
    return ""


def scan_with_recovery(source: str) -> tuple[list[Token], list[Diagnostic]]:
    """Scan Agimat source using agimat_lexer rules while recovering from errors.

    Unlike tokenize() which raises on the first LexicalError, this collects
    every lexical error per line AND emits explicit Token("INVALID", ...)
    entries into the token stream so the parser receives invalid tokens
    directly, reports how it rejects them, and recovers cleanly.
    """
    lines = source.splitlines()
    tokens: list[Token] = []
    errors: list[Diagnostic] = []

    length = len(source)
    index = 0
    line = 1
    col = 1
    last_was_cr = False

    def peek(offset: int = 0) -> str:
        i = index + offset
        return source[i] if i < length else ""

    def advance() -> str:
        nonlocal index, line, col, last_was_cr
        ch = source[index]
        index += 1
        if ch == "\r":
            line += 1
            col = 1
        elif ch == "\n":
            if not last_was_cr:
                line += 1
            col = 1
        else:
            col += 1
        last_was_cr = ch == "\r"
        return ch

    while index < length:
        ch = peek()
        start, s_line, s_col = index, line, col

        if ch in " \t\r\n":
            advance()
        elif ch == "/" and peek(1) == "/":
            advance()
            advance()
            while index < length and peek() not in "\r\n":
                advance()
        elif ch == "/" and peek(1) == "*":
            advance()
            advance()
            closed = False
            while index < length:
                if peek() == "*" and peek(1) == "/":
                    advance()
                    advance()
                    closed = True
                    break
                advance()
            if not closed:
                bad_comment = source[start:min(index, start + 24)]
                tokens.append(Token("INVALID", bad_comment, s_line, s_col))
                errors.append(Diagnostic(
                    phase="Lexical",
                    error_class="LexicalError",
                    message="Unterminated block comment '/* ... */' (emitted INVALID token to parser).",
                    line=s_line,
                    col=s_col,
                    end_col=s_col + 2,
                    hint="Close the block comment with '*/'.",
                    source_line=_line_text(lines, s_line),
                ))
        elif ch == '"':
            advance()
            closed = False
            while index < length:
                c = peek()
                if c in "\r\n":
                    break
                if c == '"':
                    advance()
                    closed = True
                    tokens.append(Token("STRING", source[start:index], s_line, s_col))
                    break
                if c == "\\":
                    advance()
                    if peek() == "" or peek() in "\r\n":
                        break
                    advance()
                else:
                    advance()
            if not closed:
                bad_str = source[start:index]
                tokens.append(Token("INVALID", bad_str, s_line, s_col))
                errors.append(Diagnostic(
                    phase="Lexical",
                    error_class="LexicalError",
                    message=f"Unterminated string literal {bad_str!r} before end of line or file (emitted INVALID token to parser).",
                    line=s_line,
                    col=s_col,
                    end_col=max(s_col + 1, col),
                    hint='Close the string literal with a matching double quote (").',
                    source_line=_line_text(lines, s_line),
                ))
        elif _identifier_start(ch):
            while _identifier_body(peek()):
                advance()
            word = source[start:index]
            kind = classify_word(word)
            if kind != "NOISE":
                tokens.append(Token(kind, word, s_line, s_col))
        elif _ascii_digit(ch):
            while _ascii_digit(peek()):
                advance()
            kind = "INTEGER_LITERAL"
            if peek() == "." and _ascii_digit(peek(1)):
                kind = "FLOAT_LITERAL"
                advance()
                while _ascii_digit(peek()):
                    advance()
            if source.startswith("ms", index) and not _identifier_body(peek(2)):
                advance()
                advance()
                kind = "DURATION_LITERAL"
            elif peek() == "s" and not _identifier_body(peek(1)):
                advance()
                kind = "DURATION_LITERAL"

            if _identifier_start(peek()):
                while _identifier_body(peek()):
                    advance()
                bad = source[start:index]
                tokens.append(Token("INVALID", bad, s_line, s_col))
                errors.append(Diagnostic(
                    phase="Lexical",
                    error_class="LexicalError",
                    message=f"Invalid numeric literal {bad!r}: identifiers cannot start with a digit (emitted INVALID token to parser).",
                    line=s_line,
                    col=s_col,
                    end_col=s_col + len(bad),
                    hint="Start identifiers with a letter or '_', or use valid duration suffixes ('ms', 's').",
                    source_line=_line_text(lines, s_line),
                ))
            else:
                tokens.append(Token(kind, source[start:index], s_line, s_col))
        elif ch in "+-*/%":
            advance()
            tokens.append(Token("ARITHMETIC", ch, s_line, s_col))
        elif ch in "<>=!":
            if ch + peek(1) in DOUBLE_OPERATORS:
                advance()
                advance()
                tokens.append(Token("REL_DOUBLE", source[start:index], s_line, s_col))
            elif ch == "!":
                advance()
                tokens.append(Token("INVALID", "!", s_line, s_col))
                errors.append(Diagnostic(
                    phase="Lexical",
                    error_class="LexicalError",
                    message="Standalone '!' is invalid in Agimat; use 'not' for negation or '!=' for inequality (emitted INVALID token to parser).",
                    line=s_line,
                    col=s_col,
                    end_col=s_col + 1,
                    hint="Replace '!' with 'not' (or '!=' for comparison).",
                    source_line=_line_text(lines, s_line),
                ))
            else:
                advance()
                tokens.append(Token("ASSIGN" if ch == "=" else "REL_SINGLE", ch, s_line, s_col))
        elif ch in DELIMITERS:
            advance()
            tokens.append(Token(DELIMITERS[ch], ch, s_line, s_col))
        else:
            advance()
            tokens.append(Token("INVALID", ch, s_line, s_col))
            errors.append(Diagnostic(
                phase="Lexical",
                error_class="LexicalError",
                message=f"Unrecognized character {ch!r} outside Agimat's alphabet ALPHA (emitted INVALID token to parser).",
                line=s_line,
                col=s_col,
                end_col=s_col + 1,
                hint="Remove the character or place it inside a string literal or comment.",
                source_line=_line_text(lines, s_line),
            ))

    return tokens, errors


# ==================== AST Node Definitions ====================


@dataclass
class ASTNode:
    line: int
    col: int
    end_col: int = 0
    inferred_type: str | None = field(default=None, kw_only=True)
    semantic_note: str | None = field(default=None, kw_only=True)

    def to_dict(self) -> dict[str, Any]:
        raise NotImplementedError


@dataclass
class Program(ASTNode):
    statements: list[ASTNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "Program",
            "line": self.line,
            "statements": [s.to_dict() for s in self.statements],
        }


@dataclass
class Block(ASTNode):
    statements: list[ASTNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "Block",
            "line": self.line,
            "statements": [s.to_dict() for s in self.statements],
        }


@dataclass
class VarDecl(ASTNode):
    type_name: str = ""
    type_col: int = 1
    name: str = ""
    name_col: int = 1
    initializer: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "node": "VarDecl",
            "line": self.line,
            "col": self.col,
            "declared_type": self.type_name,
            "name": self.name,
            "inferred_type": self.inferred_type,
        }
        if self.initializer is not None:
            d["initializer"] = self.initializer.to_dict()
        return d


@dataclass
class ModelDecl(ASTNode):
    name: str = ""
    name_col: int = 1
    expr: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "ModelDecl",
            "line": self.line,
            "col": self.col,
            "name": self.name,
            "inferred_type": self.inferred_type,
            "expr": self.expr.to_dict() if self.expr else None,
        }


@dataclass
class SchemaField(ASTNode):
    name: str = ""
    type_name: str = ""
    type_col: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "SchemaField",
            "line": self.line,
            "col": self.col,
            "name": self.name,
            "type_name": self.type_name,
        }


@dataclass
class SchemaDecl(ASTNode):
    name: str = ""
    name_col: int = 1
    fields: list[SchemaField] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "SchemaDecl",
            "line": self.line,
            "col": self.col,
            "name": self.name,
            "inferred_type": self.inferred_type,
            "fields": [f.to_dict() for f in self.fields],
        }


@dataclass
class AgentDirective(ASTNode):
    kind: str = ""  # "bind" | "persona" | "equip" | "retain"
    target_name: str | None = None
    target_col: int = 1
    expr: ASTNode | None = None
    names: list[tuple[str, int, int]] = field(default_factory=list)  # (name, line, col)
    args: list[ASTNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "node": "AgentDirective",
            "kind": self.kind,
            "line": self.line,
            "col": self.col,
        }
        if self.target_name is not None:
            d["target"] = self.target_name
        if self.expr is not None:
            d["expr"] = self.expr.to_dict()
        if self.names:
            d["names"] = [n for n, _, _ in self.names]
        if self.args:
            d["args"] = [a.to_dict() for a in self.args]
        return d


@dataclass
class AgentDecl(ASTNode):
    name: str = ""
    name_col: int = 1
    directives: list[AgentDirective] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "AgentDecl",
            "line": self.line,
            "col": self.col,
            "name": self.name,
            "inferred_type": self.inferred_type,
            "directives": [d.to_dict() for d in self.directives],
        }


@dataclass
class ReadStmt(ASTNode):
    target: str = ""
    target_col: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "ReadStmt",
            "line": self.line,
            "col": self.col,
            "target": self.target,
            "inferred_type": self.inferred_type,
        }


@dataclass
class ShowStmt(ASTNode):
    expr: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "ShowStmt",
            "line": self.line,
            "col": self.col,
            "expr": self.expr.to_dict() if self.expr else None,
        }


@dataclass
class AssignStmt(ASTNode):
    target: ASTNode | None = None
    value: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "AssignStmt",
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "target": self.target.to_dict() if self.target else None,
            "value": self.value.to_dict() if self.value else None,
        }


@dataclass
class AssertStmt(ASTNode):
    expr: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "AssertStmt",
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "expr": self.expr.to_dict() if self.expr else None,
        }


@dataclass
class GuardStmt(ASTNode):
    target: str = ""
    target_col: int = 1
    assertions: list[AssertStmt] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "GuardStmt",
            "line": self.line,
            "col": self.col,
            "target": self.target,
            "assertions": [a.to_dict() for a in self.assertions],
        }


@dataclass
class DispatchStmt(ASTNode):
    task: ASTNode | None = None
    agents: ASTNode | None = None
    strategy: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "node": "DispatchStmt",
            "line": self.line,
            "col": self.col,
            "task": self.task.to_dict() if self.task else None,
            "agents": self.agents.to_dict() if self.agents else None,
        }
        if self.strategy is not None:
            d["strategy"] = self.strategy.to_dict()
        return d


@dataclass
class GroundStmt(ASTNode):
    docs: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "GroundStmt",
            "line": self.line,
            "col": self.col,
            "docs": self.docs.to_dict() if self.docs else None,
        }


@dataclass
class IfStmt(ASTNode):
    condition: ASTNode | None = None
    then_block: Block | None = None
    elifs: list[tuple[ASTNode, Block, int]] = field(default_factory=list)
    else_block: Block | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "node": "IfStmt",
            "line": self.line,
            "col": self.col,
            "condition": self.condition.to_dict() if self.condition else None,
            "then_block": self.then_block.to_dict() if self.then_block else None,
        }
        if self.elifs:
            d["elifs"] = [
                {"line": ln, "condition": c.to_dict(), "block": b.to_dict()}
                for c, b, ln in self.elifs
            ]
        if self.else_block is not None:
            d["else_block"] = self.else_block.to_dict()
        return d


@dataclass
class ForStmt(ASTNode):
    init: ASTNode | None = None
    condition: ASTNode | None = None
    step: ASTNode | None = None
    body: Block | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "ForStmt",
            "line": self.line,
            "col": self.col,
            "init": self.init.to_dict() if self.init else None,
            "condition": self.condition.to_dict() if self.condition else None,
            "step": self.step.to_dict() if self.step else None,
            "body": self.body.to_dict() if self.body else None,
        }


@dataclass
class ForInStmt(ASTNode):
    var_name: str = ""
    var_col: int = 1
    iterable: ASTNode | None = None
    body: Block | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "ForInStmt",
            "line": self.line,
            "col": self.col,
            "var_name": self.var_name,
            "inferred_type": self.inferred_type,
            "iterable": self.iterable.to_dict() if self.iterable else None,
            "body": self.body.to_dict() if self.body else None,
        }


@dataclass
class WhileStmt(ASTNode):
    condition: ASTNode | None = None
    body: Block | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "WhileStmt",
            "line": self.line,
            "col": self.col,
            "condition": self.condition.to_dict() if self.condition else None,
            "body": self.body.to_dict() if self.body else None,
        }


@dataclass
class ExprStmt(ASTNode):
    expr: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "ExprStmt",
            "line": self.line,
            "col": self.col,
            "expr": self.expr.to_dict() if self.expr else None,
        }


# ==================== Expressions ====================


@dataclass
class BinaryOp(ASTNode):
    op: str = ""
    left: ASTNode | None = None
    right: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "BinaryOp",
            "op": self.op,
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "left": self.left.to_dict() if self.left else None,
            "right": self.right.to_dict() if self.right else None,
        }


@dataclass
class UnaryOp(ASTNode):
    op: str = ""
    operand: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "UnaryOp",
            "op": self.op,
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "operand": self.operand.to_dict() if self.operand else None,
        }


@dataclass
class AssignExpr(ASTNode):
    target: ASTNode | None = None
    value: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "AssignExpr",
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "target": self.target.to_dict() if self.target else None,
            "value": self.value.to_dict() if self.value else None,
        }


@dataclass
class NamedArg(ASTNode):
    name: str = ""
    value: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "NamedArg",
            "name": self.name,
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "value": self.value.to_dict() if self.value else None,
        }


@dataclass
class CallExpr(ASTNode):
    callee: ASTNode | None = None
    args: list[ASTNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "CallExpr",
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "callee": self.callee.to_dict() if self.callee else None,
            "args": [a.to_dict() for a in self.args],
        }


@dataclass
class MemberExpr(ASTNode):
    obj: ASTNode | None = None
    member: str = ""
    member_col: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "MemberExpr",
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "object": self.obj.to_dict() if self.obj else None,
            "member": self.member,
        }


@dataclass
class IndexExpr(ASTNode):
    obj: ASTNode | None = None
    index: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "IndexExpr",
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "object": self.obj.to_dict() if self.obj else None,
            "index": self.index.to_dict() if self.index else None,
        }


@dataclass
class ListLit(ASTNode):
    elements: list[ASTNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "ListLit",
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "elements": [e.to_dict() for e in self.elements],
        }


@dataclass
class InferExpr(ASTNode):
    args: list[ASTNode] = field(default_factory=list)
    schema_name: str | None = None
    schema_line: int = 1
    schema_col: int = 1
    ground_expr: ASTNode | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "node": "InferExpr",
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
            "args": [a.to_dict() for a in self.args],
        }
        if self.schema_name is not None:
            d["as_schema"] = self.schema_name
        if self.ground_expr is not None:
            d["ground"] = self.ground_expr.to_dict()
        return d


@dataclass
class Literal(ASTNode):
    lit_type: str = ""  # "int" | "float" | "duration" | "string" | "bool"
    raw: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": "Literal",
            "lit_type": self.lit_type,
            "value": self.raw,
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type or self.lit_type,
        }


@dataclass
class Identifier(ASTNode):
    name: str = ""
    resolved_scope: str | None = field(default=None, kw_only=True)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "node": "Identifier",
            "name": self.name,
            "line": self.line,
            "col": self.col,
            "inferred_type": self.inferred_type,
        }
        if self.resolved_scope is not None:
            d["resolved_scope"] = self.resolved_scope
        return d


# ==================== Recursive-Descent + Precedence Parser ====================


class _ParseAbort(Exception):
    """Internal control-flow signal for panic-mode recovery."""


class AgimatParser:
    """Recursive-descent parser with panic-mode multi-error recovery."""

    def __init__(self, tokens: list[Token], source: str) -> None:
        self.tokens = tokens
        self.lines = source.splitlines()
        self.pos = 0
        self.errors: list[Diagnostic] = []
        self._allow_postfix_index = True
        self._eof = Token("EOF", "", max(1, len(self.lines)), 1)

    def _peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if 0 <= idx < len(self.tokens):
            return self.tokens[idx]
        return self._eof

    def _prev(self) -> Token:
        if self.pos > 0:
            return self.tokens[self.pos - 1]
        return self._eof

    def _at_end(self) -> bool:
        return self.pos >= len(self.tokens)

    def _advance(self) -> Token:
        tok = self._peek()
        if not self._at_end():
            self.pos += 1
        return tok

    def _check(self, tok_type: str, lexeme: str | None = None) -> bool:
        tok = self._peek()
        if tok.type != tok_type:
            return False
        return lexeme is None or tok.lexeme == lexeme

    def _match(self, tok_type: str, lexeme: str | None = None) -> Token | None:
        if self._check(tok_type, lexeme):
            return self._advance()
        return None

    def _error(self, tok: Token, message: str, hint: str = "", error_class: str = "SyntaxError") -> _ParseAbort:
        end_c = tok.col + max(1, len(tok.lexeme))
        self.errors.append(Diagnostic(
            phase="Syntax",
            error_class=error_class,
            message=message,
            line=tok.line,
            col=tok.col,
            end_col=end_c,
            hint=hint,
            source_line=_line_text(self.lines, tok.line),
        ))
        return _ParseAbort()

    def _invalid_token_error(self, tok: Token, expected: str) -> _ParseAbort:
        return self._error(
            tok,
            (
                f"Parser received INVALID token {tok.lexeme!r} from the lexical analyzer "
                f"while expecting {expected} (line {tok.line}, col {tok.col}); "
                f"skipping to next recovery point."
            ),
            hint=f"Fix the invalid lexeme {tok.lexeme!r} at line {tok.line}, col {tok.col} so the lexer produces a valid token.",
            error_class="InvalidTokenError",
        )

    def _expect(self, tok_type: str, lexeme: str | None = None, msg: str | None = None, hint: str = "") -> Token:
        if self._check(tok_type, lexeme):
            return self._advance()
        tok = self._peek()
        expected = f"'{lexeme}'" if lexeme else tok_type
        if tok.type == "INVALID":
            raise self._invalid_token_error(tok, expected)
        found = f"'{tok.lexeme}'" if tok.lexeme else "end of file"
        raise self._error(tok, msg or f"Expected {expected}, found {found}.", hint=hint)

    def _expect_semicolon(self, context: str) -> None:
        if self._match("SEMICOLON"):
            return
        tok = self._peek()
        if tok.type == "INVALID":
            raise self._invalid_token_error(tok, f"';' after {context}")
        prev = self._prev()
        found = f"'{tok.lexeme}'" if tok.lexeme else "end of file"
        # Report missing semicolon at the end of the offending line!
        end_c = prev.col + max(1, len(prev.lexeme))
        self.errors.append(Diagnostic(
            phase="Syntax",
            error_class="SyntaxError",
            message=f"Expected ';' after {context}, found {found}.",
            line=prev.line,
            col=end_c,
            end_col=end_c + 1,
            hint="Terminate Agimat statements with a semicolon ';'.",
            source_line=_line_text(self.lines, prev.line),
        ))

    def _synchronize(self) -> None:
        """Advance to the next clean statement boundary after a syntax error."""
        err_line = self._peek().line if not self._at_end() else self._prev().line
        if not self._at_end():
            self._advance()
        while not self._at_end():
            if self._prev().type == "SEMICOLON":
                return
            tok = self._peek()
            if tok.type == "RBRACE":
                return
            if tok.type in ("RESERVED", "KEYWORD") and tok.lexeme in SYNC_KEYWORDS:
                return
            if tok.line > err_line and tok.type == "IDENTIFIER" and self._peek(1).type in ("ASSIGN", "IDENTIFIER"):
                return
            if tok.line > err_line and tok.type == "INVALID":
                return
            self._advance()

    def parse(self) -> tuple[Program, list[Diagnostic]]:
        stmts: list[ASTNode] = []
        while not self._at_end():
            if self._check("RBRACE"):
                tok = self._advance()
                self._error(tok, "Unexpected closing brace '}' at top level.", hint="Remove the extra '}'.")
                continue
            try:
                stmt = self._parse_statement()
                if stmt is not None:
                    stmts.append(stmt)
            except _ParseAbort:
                self._synchronize()
        return Program(line=1, col=1, statements=stmts), self.errors

    def _parse_block(self) -> Block:
        lb = self._expect("LBRACE", "{", "Expected '{' to open block.")
        stmts: list[ASTNode] = []
        while not self._at_end() and not self._check("RBRACE"):
            try:
                stmt = self._parse_statement()
                if stmt is not None:
                    stmts.append(stmt)
            except _ParseAbort:
                self._synchronize()
        self._expect("RBRACE", "}", "Expected '}' to close block.")
        return Block(line=lb.line, col=lb.col, statements=stmts)

    def _parse_statement(self) -> ASTNode | None:
        tok = self._peek()

        # Skip stray empty semicolons cleanly
        if self._match("SEMICOLON"):
            return None

        if tok.type == "INVALID":
            raise self._invalid_token_error(tok, "a statement")

        if tok.type == "RESERVED":
            if tok.lexeme in PRIMITIVE_TYPES:
                return self._parse_var_decl()
            if tok.lexeme == "model":
                return self._parse_model_decl()
            if tok.lexeme == "schema":
                return self._parse_schema_decl()
            if tok.lexeme == "agent":
                return self._parse_agent_decl()
            if tok.lexeme == "read":
                return self._parse_read_stmt()
            if tok.lexeme == "show":
                return self._parse_show_stmt()
            if tok.lexeme == "dispatch":
                return self._parse_dispatch_stmt()
            if tok.lexeme == "if":
                return self._parse_if_stmt()
            if tok.lexeme == "for":
                return self._parse_for_stmt()
            if tok.lexeme == "while":
                return self._parse_while_stmt()
            if tok.lexeme == "else":
                self._advance()
                self._error(
                    tok,
                    "Unexpected 'else' without a matching 'if' block.",
                    hint="Place 'else' immediately after a preceding 'if { ... }' block.",
                )
                if self._check("LBRACE"):
                    self._parse_block()
                return None

        if tok.type == "KEYWORD":
            if tok.lexeme == "guard":
                return self._parse_guard_stmt()
            if tok.lexeme == "ground":
                return self._parse_ground_stmt()
            # Parse scoped keywords even out of context so the Semantic Analyzer
            # can issue clean InvalidContextError diagnostics!
            if tok.lexeme == "assert":
                return self._parse_assert_stmt()
            if tok.lexeme in AGENT_DIRECTIVES:
                return self._parse_agent_directive()

        # Schema-typed variable declaration: UserCard data = ...; or UserCard data;
        if tok.type == "IDENTIFIER" and self._peek(1).type == "IDENTIFIER":
            return self._parse_var_decl()

        # Expression or Assignment statement
        expr = self._parse_expr()
        if isinstance(expr, AssignExpr):
            self._expect_semicolon("assignment statement")
            return AssignStmt(
                line=expr.line,
                col=expr.col,
                end_col=expr.end_col,
                target=expr.target,
                value=expr.value,
            )
        self._expect_semicolon("expression statement")
        return ExprStmt(line=expr.line, col=expr.col, end_col=expr.end_col, expr=expr)

    def _parse_type_token(self) -> Token:
        tok = self._peek()
        if (tok.type == "RESERVED" and tok.lexeme in PRIMITIVE_TYPES) or tok.type == "IDENTIFIER":
            return self._advance()
        if tok.type == "INVALID":
            raise self._invalid_token_error(tok, "a type name (int, float, string, bool, list, or schema)")
        raise self._error(
            tok,
            f"Expected a type name (int, float, string, bool, list, or schema), found '{tok.lexeme or 'EOF'}'.",
        )

    def _parse_var_decl(self) -> VarDecl:
        type_tok = self._parse_type_token()
        name_tok = self._expect("IDENTIFIER", msg=f"Expected variable name after type '{type_tok.lexeme}'.")
        init_expr = None
        if self._match("ASSIGN", "="):
            init_expr = self._parse_expr()
        self._expect_semicolon(f"variable declaration '{name_tok.lexeme}'")
        return VarDecl(
            line=type_tok.line,
            col=type_tok.col,
            end_col=name_tok.col + len(name_tok.lexeme),
            type_name=type_tok.lexeme,
            type_col=type_tok.col,
            name=name_tok.lexeme,
            name_col=name_tok.col,
            initializer=init_expr,
        )

    def _parse_model_decl(self) -> ModelDecl:
        kw = self._advance()  # model
        name_tok = self._expect("IDENTIFIER", msg="Expected model identifier after 'model'.")
        self._expect("ASSIGN", "=", f"Expected '=' in model declaration '{name_tok.lexeme}'.")
        expr = self._parse_expr()
        self._expect_semicolon(f"model declaration '{name_tok.lexeme}'")
        return ModelDecl(
            line=kw.line,
            col=kw.col,
            end_col=name_tok.col + len(name_tok.lexeme),
            name=name_tok.lexeme,
            name_col=name_tok.col,
            expr=expr,
        )

    def _parse_schema_decl(self) -> SchemaDecl:
        kw = self._advance()  # schema
        name_tok = self._expect("IDENTIFIER", msg="Expected schema name after 'schema'.")
        self._expect("LBRACE", "{", f"Expected '{{' to open schema '{name_tok.lexeme}'.")
        fields: list[SchemaField] = []
        while not self._at_end() and not self._check("RBRACE"):
            try:
                f_name = self._expect("IDENTIFIER", msg="Expected field name inside schema body.")
                self._expect(
                    "COLON",
                    ":",
                    f"Expected ':' after schema field '{f_name.lexeme}'.",
                    hint="Schema fields use 'fieldName: type' syntax.",
                )
                f_type = self._parse_type_token()
                fields.append(SchemaField(
                    line=f_name.line,
                    col=f_name.col,
                    end_col=f_type.col + len(f_type.lexeme),
                    name=f_name.lexeme,
                    type_name=f_type.lexeme,
                    type_col=f_type.col,
                ))
                if self._match("COMMA"):
                    continue
                if self._match("SEMICOLON"):
                    continue
                if not self._check("RBRACE"):
                    raise self._error(
                        self._peek(),
                        f"Expected ',' or '}}' after schema field '{f_name.lexeme}'.",
                        hint="Separate schema fields with commas ','.",
                    )
            except _ParseAbort:
                # Recover cleanly to the next comma or closing brace inside schema
                if not self._at_end() and not self._check("RBRACE"):
                    self._advance()
                while not self._at_end() and not self._check("RBRACE"):
                    if self._match("COMMA") or self._match("SEMICOLON"):
                        break
                    self._advance()
        self._expect("RBRACE", "}", f"Expected '}}' to close schema '{name_tok.lexeme}'.")
        self._match("SEMICOLON")  # optional trailing semicolon
        return SchemaDecl(
            line=kw.line,
            col=kw.col,
            end_col=name_tok.col + len(name_tok.lexeme),
            name=name_tok.lexeme,
            name_col=name_tok.col,
            fields=fields,
        )

    def _parse_agent_decl(self) -> AgentDecl:
        kw = self._advance()  # agent
        name_tok = self._expect("IDENTIFIER", msg="Expected agent name after 'agent'.")
        self._expect("LBRACE", "{", f"Expected '{{' to open agent '{name_tok.lexeme}'.")
        directives: list[AgentDirective] = []
        while not self._at_end() and not self._check("RBRACE"):
            try:
                tok = self._peek()
                if tok.type == "KEYWORD" and tok.lexeme in AGENT_DIRECTIVES:
                    directives.append(self._parse_agent_directive())
                elif tok.type == "INVALID":
                    raise self._invalid_token_error(
                        tok,
                        f"an agent directive inside agent '{name_tok.lexeme}'",
                    )
                else:
                    raise self._error(
                        tok,
                        f"Unexpected '{tok.lexeme or 'EOF'}' inside agent '{name_tok.lexeme}' body.",
                        hint="Only 'bind', 'persona', 'equip', and 'retain' directives are allowed inside an agent block.",
                    )
            except _ParseAbort:
                self._synchronize()
        self._expect("RBRACE", "}", f"Expected '}}' to close agent '{name_tok.lexeme}'.")
        self._match("SEMICOLON")
        return AgentDecl(
            line=kw.line,
            col=kw.col,
            end_col=name_tok.col + len(name_tok.lexeme),
            name=name_tok.lexeme,
            name_col=name_tok.col,
            directives=directives,
        )

    def _parse_agent_directive(self) -> AgentDirective:
        kw = self._advance()
        if kw.lexeme == "bind":
            target = self._expect("IDENTIFIER", msg="Expected model identifier after 'bind'.")
            self._expect_semicolon("'bind' directive")
            return AgentDirective(
                line=kw.line,
                col=kw.col,
                end_col=target.col + len(target.lexeme),
                kind="bind",
                target_name=target.lexeme,
                target_col=target.col,
            )
        if kw.lexeme == "persona":
            expr = self._parse_expr()
            self._expect_semicolon("'persona' directive")
            return AgentDirective(
                line=kw.line,
                col=kw.col,
                end_col=expr.end_col,
                kind="persona",
                expr=expr,
            )
        if kw.lexeme == "equip":
            names: list[tuple[str, int, int]] = []
            first = self._expect("IDENTIFIER", msg="Expected tool identifier after 'equip'.")
            names.append((first.lexeme, first.line, first.col))
            last_end = first.col + len(first.lexeme)
            while self._match("COMMA"):
                nxt = self._expect("IDENTIFIER", msg="Expected tool identifier after ','.")
                names.append((nxt.lexeme, nxt.line, nxt.col))
                last_end = nxt.col + len(nxt.lexeme)
            self._expect_semicolon("'equip' directive")
            return AgentDirective(
                line=kw.line,
                col=kw.col,
                end_col=last_end,
                kind="equip",
                names=names,
            )
        # retain ( [arg_list] );
        self._expect("LPAREN", "(", "Expected '(' after 'retain'.")
        args: list[ASTNode] = []
        if not self._check("RPAREN"):
            args = self._parse_arg_list()
        rp = self._expect("RPAREN", ")", "Expected ')' after retain options.")
        self._expect_semicolon("'retain' directive")
        return AgentDirective(
            line=kw.line,
            col=kw.col,
            end_col=rp.col + 1,
            kind="retain",
            args=args,
        )

    def _parse_read_stmt(self) -> ReadStmt:
        kw = self._advance()  # read
        target = self._expect("IDENTIFIER", msg="Expected variable identifier after 'read'.")
        self._expect_semicolon("'read' statement")
        return ReadStmt(
            line=kw.line,
            col=kw.col,
            end_col=target.col + len(target.lexeme),
            target=target.lexeme,
            target_col=target.col,
        )

    def _parse_show_stmt(self) -> ShowStmt:
        kw = self._advance()  # show
        expr = self._parse_expr()
        self._expect_semicolon("'show' statement")
        return ShowStmt(line=kw.line, col=kw.col, end_col=expr.end_col, expr=expr)

    def _parse_guard_stmt(self) -> GuardStmt:
        kw = self._advance()  # guard
        target = self._expect("IDENTIFIER", msg="Expected target identifier after 'guard'.")
        self._expect("LBRACE", "{", f"Expected '{{' to open guard block for '{target.lexeme}'.")
        assertions: list[AssertStmt] = []
        while not self._at_end() and not self._check("RBRACE"):
            try:
                tok = self._peek()
                if tok.type == "KEYWORD" and tok.lexeme == "assert":
                    assertions.append(self._parse_assert_stmt())
                elif tok.type == "INVALID":
                    raise self._invalid_token_error(tok, "'assert' inside guard block")
                else:
                    raise self._error(
                        tok,
                        f"Expected 'assert' inside guard block, found '{tok.lexeme or 'EOF'}'.",
                        hint="Guard blocks contain one or more 'assert <bool_expr>;' statements.",
                    )
            except _ParseAbort:
                self._synchronize()
        self._expect("RBRACE", "}", "Expected '}' to close guard block.")
        return GuardStmt(
            line=kw.line,
            col=kw.col,
            end_col=target.col + len(target.lexeme),
            target=target.lexeme,
            target_col=target.col,
            assertions=assertions,
        )

    def _parse_assert_stmt(self) -> AssertStmt:
        kw = self._advance()  # assert
        expr = self._parse_expr()
        self._expect_semicolon("'assert' statement")
        return AssertStmt(line=kw.line, col=kw.col, end_col=expr.end_col, expr=expr)

    def _parse_dispatch_stmt(self) -> DispatchStmt:
        kw = self._advance()  # dispatch
        prev_idx_flag = self._allow_postfix_index
        self._allow_postfix_index = False
        try:
            task = self._parse_expr()
        finally:
            self._allow_postfix_index = prev_idx_flag
        if self._check("SEMICOLON") or self._check("KEYWORD", "strategy") or self._at_end():
            tok = self._peek()
            raise self._error(
                tok,
                f"Expected target agent list '[AgentA, ...]' in 'dispatch' statement, found '{tok.lexeme or 'EOF'}'.",
                hint="Use syntax: dispatch <task> to [AgentA, AgentB] strategy=consensus;",
            )
        agents = self._parse_list_lit() if self._check("LBRACKET") else self._parse_expr()
        strategy = None
        if self._match("KEYWORD", "strategy"):
            self._expect("ASSIGN", "=", "Expected '=' after 'strategy'.")
            strategy = self._parse_expr()
        self._expect_semicolon("'dispatch' statement")
        return DispatchStmt(
            line=kw.line,
            col=kw.col,
            end_col=(strategy.end_col if strategy else agents.end_col),
            task=task,
            agents=agents,
            strategy=strategy,
        )

    def _parse_ground_stmt(self) -> GroundStmt:
        kw = self._advance()  # ground
        if self._match("LPAREN"):
            docs = self._parse_expr()
            self._expect("RPAREN", ")", "Expected ')' after ground argument.")
        else:
            docs = self._parse_expr()
        self._expect_semicolon("'ground' statement")
        return GroundStmt(line=kw.line, col=kw.col, end_col=docs.end_col, docs=docs)

    def _parse_condition_before_block(self, kw_tok: Token) -> ASTNode:
        """Parse a condition expression for if/while, recovering cleanly to '{' if broken."""
        try:
            return self._parse_expr()
        except _ParseAbort:
            while not self._at_end() and self._peek().line == kw_tok.line and not self._check("LBRACE"):
                if self._check("SEMICOLON") or self._check("RBRACE"):
                    raise
                self._advance()
            if self._check("LBRACE"):
                return Literal(line=kw_tok.line, col=kw_tok.col, end_col=kw_tok.col + len(kw_tok.lexeme), lit_type="bool", raw="false")
            raise

    def _parse_if_stmt(self) -> IfStmt:
        kw = self._advance()  # if
        cond = self._parse_condition_before_block(kw)
        then_blk = self._parse_block()
        elifs: list[tuple[ASTNode, Block, int]] = []
        else_blk = None
        while self._match("RESERVED", "else"):
            if self._check("RESERVED", "if"):
                elif_kw = self._advance()
                elif_cond = self._parse_condition_before_block(elif_kw)
                elif_blk = self._parse_block()
                elifs.append((elif_cond, elif_blk, elif_kw.line))
            else:
                else_blk = self._parse_block()
                break
        return IfStmt(
            line=kw.line,
            col=kw.col,
            end_col=cond.end_col,
            condition=cond,
            then_block=then_blk,
            elifs=elifs,
            else_block=else_blk,
        )

    def _parse_for_stmt(self) -> ForStmt | ForInStmt:
        kw = self._advance()  # for
        # Check collection form: for <ID> in <EXPR> { ... }
        if self._check("IDENTIFIER") and self._peek(1).type == "RESERVED" and self._peek(1).lexeme == "in":
            var_tok = self._advance()
            self._advance()  # in
            iterable = self._parse_expr()
            body = self._parse_block()
            return ForInStmt(
                line=kw.line,
                col=kw.col,
                end_col=iterable.end_col,
                var_name=var_tok.lexeme,
                var_col=var_tok.col,
                iterable=iterable,
                body=body,
            )

        # C-style for: for (VarDecl | Expr) ; Expr ; Expr { ... }
        if self._peek().type == "RESERVED" and self._peek().lexeme in PRIMITIVE_TYPES:
            type_tok = self._advance()
            name_tok = self._expect("IDENTIFIER", msg="Expected loop variable identifier.")
            init_val = self._parse_expr() if self._match("ASSIGN", "=") else None
            init_node: ASTNode = VarDecl(
                line=type_tok.line,
                col=type_tok.col,
                end_col=name_tok.col + len(name_tok.lexeme),
                type_name=type_tok.lexeme,
                type_col=type_tok.col,
                name=name_tok.lexeme,
                name_col=name_tok.col,
                initializer=init_val,
            )
        else:
            init_node = self._parse_expr()
        self._expect("SEMICOLON", ";", "Expected ';' after 'for' initializer.")
        cond = self._parse_expr()
        self._expect("SEMICOLON", ";", "Expected ';' after 'for' condition.")
        step = self._parse_expr()
        body = self._parse_block()
        return ForStmt(
            line=kw.line,
            col=kw.col,
            end_col=step.end_col,
            init=init_node,
            condition=cond,
            step=step,
            body=body,
        )

    def _parse_while_stmt(self) -> WhileStmt:
        kw = self._advance()  # while
        cond = self._parse_condition_before_block(kw)
        body = self._parse_block()
        return WhileStmt(line=kw.line, col=kw.col, end_col=cond.end_col, condition=cond, body=body)

    # ==================== 9-Level Precedence Expressions ====================

    def _parse_expr(self) -> ASTNode:
        left = self._parse_or()
        if self._match("ASSIGN", "="):
            right = self._parse_expr()
            return AssignExpr(line=left.line, col=left.col, end_col=right.end_col, target=left, value=right)
        return left

    def _parse_or(self) -> ASTNode:
        node = self._parse_and()
        while op := self._match("LOGICAL", "or"):
            right = self._parse_and()
            node = BinaryOp(line=node.line, col=node.col, end_col=right.end_col, op=op.lexeme, left=node, right=right)
        return node

    def _parse_and(self) -> ASTNode:
        node = self._parse_equality()
        while op := self._match("LOGICAL", "and"):
            right = self._parse_equality()
            node = BinaryOp(line=node.line, col=node.col, end_col=right.end_col, op=op.lexeme, left=node, right=right)
        return node

    def _parse_equality(self) -> ASTNode:
        node = self._parse_relational()
        while self._check("REL_DOUBLE") and self._peek().lexeme in ("==", "!="):
            op = self._advance()
            right = self._parse_relational()
            node = BinaryOp(line=node.line, col=node.col, end_col=right.end_col, op=op.lexeme, left=node, right=right)
        return node

    def _parse_relational(self) -> ASTNode:
        node = self._parse_additive()
        while (self._check("REL_SINGLE") and self._peek().lexeme in ("<", ">")) or (
            self._check("REL_DOUBLE") and self._peek().lexeme in ("<=", ">=")
        ):
            op = self._advance()
            right = self._parse_additive()
            node = BinaryOp(line=node.line, col=node.col, end_col=right.end_col, op=op.lexeme, left=node, right=right)
        return node

    def _parse_additive(self) -> ASTNode:
        node = self._parse_multiplicative()
        while self._check("ARITHMETIC") and self._peek().lexeme in ("+", "-"):
            op = self._advance()
            right = self._parse_multiplicative()
            node = BinaryOp(line=node.line, col=node.col, end_col=right.end_col, op=op.lexeme, left=node, right=right)
        return node

    def _parse_multiplicative(self) -> ASTNode:
        node = self._parse_unary()
        while self._check("ARITHMETIC") and self._peek().lexeme in ("*", "/", "%"):
            op = self._advance()
            right = self._parse_unary()
            node = BinaryOp(line=node.line, col=node.col, end_col=right.end_col, op=op.lexeme, left=node, right=right)
        return node

    def _parse_unary(self) -> ASTNode:
        if (self._check("ARITHMETIC", "-")) or (self._check("LOGICAL", "not")):
            op = self._advance()
            operand = self._parse_unary()
            return UnaryOp(line=op.line, col=op.col, end_col=operand.end_col, op=op.lexeme, operand=operand)
        return self._parse_postfix()

    def _parse_postfix(self) -> ASTNode:
        node = self._parse_primary()
        while True:
            if self._match("LPAREN"):
                args: list[ASTNode] = []
                if not self._check("RPAREN"):
                    args = self._parse_arg_list()
                rp = self._expect("RPAREN", ")", "Expected ')' after call arguments.")
                node = CallExpr(line=node.line, col=node.col, end_col=rp.col + 1, callee=node, args=args)
            elif self._match("DOT"):
                mem = self._expect("IDENTIFIER", msg="Expected field name after '.'.")
                node = MemberExpr(
                    line=node.line,
                    col=node.col,
                    end_col=mem.col + len(mem.lexeme),
                    obj=node,
                    member=mem.lexeme,
                    member_col=mem.col,
                )
            elif self._allow_postfix_index and self._match("LBRACKET"):
                idx_expr = self._parse_expr()
                rb = self._expect("RBRACKET", "]", "Expected ']' after list index.")
                node = IndexExpr(line=node.line, col=node.col, end_col=rb.col + 1, obj=node, index=idx_expr)
            else:
                break
        return node

    def _parse_primary(self) -> ASTNode:
        tok = self._peek()
        if self._match("LPAREN"):
            expr = self._parse_expr()
            self._expect("RPAREN", ")", "Expected ')' after parenthesized expression.")
            return expr
        if self._check("LBRACKET"):
            return self._parse_list_lit()
        if self._check("RESERVED", "infer"):
            return self._parse_infer_expr()
        if tok.type == "INTEGER_LITERAL":
            self._advance()
            return Literal(line=tok.line, col=tok.col, end_col=tok.col + len(tok.lexeme), lit_type="int", raw=tok.lexeme)
        if tok.type == "FLOAT_LITERAL":
            self._advance()
            return Literal(line=tok.line, col=tok.col, end_col=tok.col + len(tok.lexeme), lit_type="float", raw=tok.lexeme)
        if tok.type == "DURATION_LITERAL":
            self._advance()
            return Literal(line=tok.line, col=tok.col, end_col=tok.col + len(tok.lexeme), lit_type="duration", raw=tok.lexeme)
        if tok.type == "STRING":
            self._advance()
            return Literal(line=tok.line, col=tok.col, end_col=tok.col + len(tok.lexeme), lit_type="string", raw=tok.lexeme)
        if tok.type == "BOOLEAN_LITERAL":
            self._advance()
            return Literal(line=tok.line, col=tok.col, end_col=tok.col + len(tok.lexeme), lit_type="bool", raw=tok.lexeme)
        if tok.type == "IDENTIFIER":
            self._advance()
            return Identifier(line=tok.line, col=tok.col, end_col=tok.col + len(tok.lexeme), name=tok.lexeme)
        if tok.type == "INVALID":
            raise self._invalid_token_error(tok, "an expression")
        # Allow domain keyword used as identifier-like token only to raise clear syntax error
        raise self._error(
            tok,
            f"Unexpected token '{tok.lexeme or 'EOF'}' where an expression was expected.",
            hint="Check for missing operands, extra operators, or misplaced keywords.",
        )

    def _parse_list_lit(self) -> ListLit:
        lb = self._expect("LBRACKET", "[", "Expected '[' to start list literal.")
        elems: list[ASTNode] = []
        if not self._check("RBRACKET"):
            elems.append(self._parse_expr())
            while self._match("COMMA"):
                if self._check("RBRACKET"):
                    break
                elems.append(self._parse_expr())
        rb = self._expect("RBRACKET", "]", "Expected ']' to close list literal.")
        return ListLit(line=lb.line, col=lb.col, end_col=rb.col + 1, elements=elems)

    def _parse_infer_expr(self) -> InferExpr:
        kw = self._advance()  # infer
        args: list[ASTNode] = []
        end_c = kw.col + len(kw.lexeme)
        if self._match("LPAREN"):
            if not self._check("RPAREN"):
                args = self._parse_arg_list()
            rp = self._expect("RPAREN", ")", "Expected ')' after 'infer' arguments.")
            end_c = rp.col + 1
        else:
            # Noise-word form: infer [using] Model, "Prompt"
            args.append(self._parse_or())
            while self._match("COMMA"):
                args.append(self._parse_or())
            end_c = args[-1].end_col

        schema_name = None
        schema_line = kw.line
        schema_col = kw.col
        ground_expr = None

        # Postfix clauses: [as schema S] [ground(...) | ground docs] (in either order)
        for _ in range(2):
            if self._match("KEYWORD", "as"):
                self._expect("RESERVED", "schema", "Expected 'schema' after 'as' in infer expression.")
                s_tok = self._expect("IDENTIFIER", msg="Expected schema name after 'as schema'.")
                schema_name = s_tok.lexeme
                schema_line = s_tok.line
                schema_col = s_tok.col
                end_c = s_tok.col + len(s_tok.lexeme)
            elif self._match("KEYWORD", "ground"):
                if self._match("LPAREN"):
                    ground_expr = self._parse_expr()
                    rp = self._expect("RPAREN", ")", "Expected ')' after ground argument.")
                    end_c = rp.col + 1
                else:
                    ground_expr = self._parse_or()
                    end_c = ground_expr.end_col
            else:
                break

        return InferExpr(
            line=kw.line,
            col=kw.col,
            end_col=end_c,
            args=args,
            schema_name=schema_name,
            schema_line=schema_line,
            schema_col=schema_col,
            ground_expr=ground_expr,
        )

    def _parse_arg_list(self) -> list[ASTNode]:
        args: list[ASTNode] = []
        while True:
            if self._check("IDENTIFIER") and self._peek(1).type == "ASSIGN":
                k_tok = self._advance()
                self._advance()  # =
                val = self._parse_or()
                args.append(NamedArg(line=k_tok.line, col=k_tok.col, end_col=val.end_col, name=k_tok.lexeme, value=val))
            else:
                args.append(self._parse_expr())
            if not self._match("COMMA"):
                break
        return args


def parse_agimat(source: str) -> tuple[Program, list[Token], list[Diagnostic]]:
    """Scan and parse Agimat source, collecting all lexical and syntax diagnostics."""
    tokens, lex_errors = scan_with_recovery(source)
    parser = AgimatParser(tokens, source)
    program, syn_errors = parser.parse()
    all_errors = sorted(lex_errors + syn_errors, key=lambda d: (d.line, d.col))
    return program, tokens, all_errors
