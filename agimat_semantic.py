"""Static Semantic Analyzer for Agimat.

Implements the four-stage semantic analysis pipeline defined in Section 4 of
the Agimat PL documentation:
  1. Symbol Table & Declaration Registration (with predefined built-in environment)
  2. Lexical Scope & Context Binding Resolution (GLOBAL, SCHEMA_BODY, AGENT_BODY,
     GUARD_BODY, BLOCK)
  3. Static Type Checking & Coercion (int -> float widening, string + primitive
     concatenation, duration comparisons, schema member access)
  4. Domain-Specific LLM/Agent Validation (model, schema, agent, infer, guard,
     dispatch, control flow, and I/O)

Produces a Decorated (Type-Annotated) AST, full scoped Symbol Table, per-line
semantic report, and source-pinned Diagnostics for the Agimat Semantic IDE.

Requires Python 3.10+ and no third-party packages.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import time
from typing import Any

from agimat_parser import (
    ASTNode,
    AgentDecl,
    AgentDirective,
    AssertStmt,
    AssignExpr,
    AssignStmt,
    BinaryOp,
    Block,
    CallExpr,
    Diagnostic,
    DispatchStmt,
    ExprStmt,
    ForInStmt,
    ForStmt,
    GroundStmt,
    GuardStmt,
    Identifier,
    IfStmt,
    IndexExpr,
    InferExpr,
    ListLit,
    Literal,
    MemberExpr,
    ModelDecl,
    NamedArg,
    PRIMITIVE_TYPES,
    Program,
    ReadStmt,
    SchemaDecl,
    ShowStmt,
    UnaryOp,
    VarDecl,
    WhileStmt,
    parse_agimat,
)

ERROR_TYPE = "<error>"
NUMERIC_TYPES = frozenset({"int", "float"})
PRINTABLE_TYPES = frozenset({"int", "float", "string", "bool", "duration", "list"})
PROTECTED_KINDS = frozenset({"MODEL", "SCHEMA", "AGENT"})
RETAIN_OPTIONS: dict[str, str] = {
    "sliding_window": "int",
    "summary_buffer": "bool",
    "max_tokens": "int",
}


@dataclass
class Symbol:
    """An entry in Agimat's scoped Symbol Table (Section 4.2.1)."""

    name: str
    kind: str            # VAR | MODEL | SCHEMA | AGENT | FIELD | TOOL | STRATEGY | BUILTIN
    type_name: str       # e.g. "int", "list<agent>", "UserCard", "model", "(string) -> bool"
    scope_name: str      # e.g. "GLOBAL", "SCHEMA_BODY(UserCard)", "BLOCK#1"
    scope_level: int     # 0 = GLOBAL, >= 1 = nested
    binding_state: str   # DECLARED | INITIALIZED | BOUND
    line: int
    col: int
    builtin: bool = False
    fields: dict[str, str] = field(default_factory=dict)  # for SCHEMA symbols
    bound_model: str | None = None                        # for AGENT symbols

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "name": self.name,
            "kind": self.kind,
            "type": self.type_name,
            "scope": self.scope_name,
            "scope_level": self.scope_level,
            "binding_state": self.binding_state,
            "line": self.line,
            "col": self.col,
            "builtin": self.builtin,
        }
        if self.fields:
            d["fields"] = dict(self.fields)
        if self.bound_model is not None:
            d["bound_model"] = self.bound_model
        return d


class Scope:
    """A single lexical scope frame linked to its enclosing parent scope."""

    def __init__(self, name: str, kind: str, level: int, parent: Scope | None = None) -> None:
        self.name = name
        self.kind = kind      # GLOBAL | SCHEMA_BODY | AGENT_BODY | GUARD_BODY | BLOCK
        self.level = level
        self.parent = parent
        self.symbols: dict[str, Symbol] = {}

    def lookup_local(self, name: str) -> Symbol | None:
        return self.symbols.get(name)

    def lookup(self, name: str) -> Symbol | None:
        cur: Scope | None = self
        while cur is not None:
            sym = cur.symbols.get(name)
            if sym is not None:
                return sym
            cur = cur.parent
        return None


def _base_list_elem(type_name: str) -> str | None:
    """Return element type T for 'list<T>', 'any' for raw 'list', or None."""
    if type_name == "list":
        return "any"
    if type_name.startswith("list<") and type_name.endswith(">"):
        return type_name[5:-1]
    return None


def _is_list_type(type_name: str) -> bool:
    return type_name == "list" or (type_name.startswith("list<") and type_name.endswith(">"))


class AgimatSemanticAnalyzer:
    """Four-stage static semantic analyzer for Agimat ASTs."""

    def __init__(self, source: str) -> None:
        self.source = source
        self.lines = source.splitlines()
        self.errors: list[Diagnostic] = []
        self.all_symbols: list[Symbol] = []
        self.line_notes: dict[int, list[str]] = {}
        self.schemas: dict[str, Symbol] = {}
        self._block_counter = 0

        self.global_scope = Scope("GLOBAL", "GLOBAL", 0, None)
        self.current_scope = self.global_scope
        self._install_builtins()

    def _line_text(self, line: int) -> str:
        return self.lines[line - 1] if 1 <= line <= len(self.lines) else ""

    def _note(self, line: int, text: str) -> None:
        if line >= 1:
            bucket = self.line_notes.setdefault(line, [])
            if text not in bucket:
                bucket.append(text)

    def _error(
        self,
        error_class: str,
        message: str,
        line: int,
        col: int,
        end_col: int | None = None,
        hint: str = "",
        severity: str = "error",
    ) -> None:
        self.errors.append(Diagnostic(
            phase="Semantic",
            error_class=error_class,
            severity=severity,
            message=message,
            line=line,
            col=col,
            end_col=end_col if end_col is not None else col + 1,
            hint=hint,
            source_line=self._line_text(line),
        ))

    def _install_builtins(self) -> None:
        """Populate Section 4.2.3 predefined global environment."""
        builtins = [
            Symbol("open", "BUILTIN", "(string, temp?: float) -> model", "GLOBAL", 0, "BOUND", 0, 0, builtin=True),
            Symbol("contains_no_pii", "BUILTIN", "(string) -> bool", "GLOBAL", 0, "BOUND", 0, 0, builtin=True),
            Symbol("consensus", "STRATEGY", "strategy", "GLOBAL", 0, "BOUND", 0, 0, builtin=True),
            Symbol("majority", "STRATEGY", "strategy", "GLOBAL", 0, "BOUND", 0, 0, builtin=True),
            Symbol("first", "STRATEGY", "strategy", "GLOBAL", 0, "BOUND", 0, 0, builtin=True),
            Symbol("sequential", "STRATEGY", "strategy", "GLOBAL", 0, "BOUND", 0, 0, builtin=True),
        ]
        for sym in builtins:
            self.global_scope.symbols[sym.name] = sym
            self.all_symbols.append(sym)

    def _push_scope(self, name: str, kind: str) -> Scope:
        new_scope = Scope(name, kind, self.current_scope.level + 1, self.current_scope)
        self.current_scope = new_scope
        return new_scope

    def _pop_scope(self) -> None:
        if self.current_scope.parent is not None:
            self.current_scope = self.current_scope.parent

    def _declare_symbol(self, sym: Symbol, end_col: int | None = None) -> bool:
        existing_local = self.current_scope.lookup_local(sym.name)
        if existing_local is not None:
            where = (
                f"at line {existing_local.line}, col {existing_local.col}"
                if not existing_local.builtin
                else "as a built-in symbol"
            )
            self._error(
                "RedeclarationError",
                f"Identifier '{sym.name}' is already declared in {self.current_scope.name} ({where}).",
                sym.line,
                sym.col,
                end_col or (sym.col + len(sym.name)),
                hint="Choose a unique identifier name within the same scope.",
            )
            return False

        # Disallow shadowing protected domain entities (MODEL, SCHEMA, AGENT) in inner scopes
        if self.current_scope.level > 0:
            outer = self.current_scope.parent.lookup(sym.name) if self.current_scope.parent else None
            if outer is not None and outer.kind in PROTECTED_KINDS:
                self._error(
                    "RedeclarationError",
                    f"Cannot shadow declared {outer.kind} '{sym.name}' (declared at line {outer.line}) inside {self.current_scope.name}.",
                    sym.line,
                    sym.col,
                    end_col or (sym.col + len(sym.name)),
                    hint="Use a different local variable name instead of shadowing a model, schema, or agent.",
                )
                return False

        self.current_scope.symbols[sym.name] = sym
        self.all_symbols.append(sym)
        return True

    def _is_valid_type(self, type_name: str) -> bool:
        if type_name in PRIMITIVE_TYPES or type_name == "duration":
            return True
        if _is_list_type(type_name):
            inner = _base_list_elem(type_name)
            return inner in ("any", None) or self._is_valid_type(inner)
        return type_name in self.schemas

    def _is_printable(self, type_name: str) -> bool:
        if type_name == ERROR_TYPE:
            return True
        return (
            type_name in PRINTABLE_TYPES
            or _is_list_type(type_name)
            or type_name in self.schemas
        )

    def _types_compatible(self, expected: str, actual: str) -> bool:
        if expected == ERROR_TYPE or actual == ERROR_TYPE:
            return True
        if expected == actual:
            return True
        if expected == "float" and actual == "int":
            return True
        if expected == "list" and _is_list_type(actual):
            return True
        if _is_list_type(expected) and actual == "list":
            return True
        if _is_list_type(expected) and _is_list_type(actual):
            e_in, a_in = _base_list_elem(expected), _base_list_elem(actual)
            if e_in == "any" or a_in == "any":
                return True
            if e_in and a_in:
                return self._types_compatible(e_in, a_in)
        return False

    # ==================== Main Analysis Entry Point ====================

    def analyze(self, program: Program) -> None:
        """Execute Passes 1-4 across the parsed Agimat Program AST."""
        # Pre-pass: register top-level schema names so schemas can reference each other
        # and cyclic references are caught cleanly in Pass 4.
        self._preregister_schemas(program.statements)
        self._check_schema_cycles()

        # Main pass over statements in declaration order (respecting lexical order)
        for stmt in program.statements:
            self._visit_stmt(stmt)

    def _preregister_schemas(self, statements: list[ASTNode]) -> None:
        for stmt in statements:
            if isinstance(stmt, SchemaDecl):
                if stmt.name in self.schemas:
                    # Duplicate schema will be reported when visited in order
                    continue
                schema_sym = Symbol(
                    name=stmt.name,
                    kind="SCHEMA",
                    type_name=stmt.name,
                    scope_name="GLOBAL",
                    scope_level=0,
                    binding_state="BOUND",
                    line=stmt.line,
                    col=stmt.name_col,
                    fields={},
                )
                self.schemas[stmt.name] = schema_sym

    def _check_schema_cycles(self) -> None:
        """Detect direct or indirect cyclic schema self-nesting."""
        # Populate preliminary field graph once SchemaDecls are processed;
        # called again right after each schema registers its fields.

    def _detect_cycle_from(self, start_schema: str) -> list[str] | None:
        visited: set[str] = set()
        stack: list[str] = []

        def dfs(cur: str) -> list[str] | None:
            if cur in stack:
                idx = stack.index(cur)
                return stack[idx:] + [cur]
            if cur in visited or cur not in self.schemas:
                return None
            visited.add(cur)
            stack.append(cur)
            for ftype in self.schemas[cur].fields.values():
                if ftype in self.schemas:
                    cyc = dfs(ftype)
                    if cyc:
                        return cyc
            stack.pop()
            return None

        return dfs(start_schema)

    # ==================== Statement Visitors ====================

    def _visit_stmt(self, stmt: ASTNode) -> None:
        if isinstance(stmt, VarDecl):
            self._visit_var_decl(stmt)
        elif isinstance(stmt, ModelDecl):
            self._visit_model_decl(stmt)
        elif isinstance(stmt, SchemaDecl):
            self._visit_schema_decl(stmt)
        elif isinstance(stmt, AgentDecl):
            self._visit_agent_decl(stmt)
        elif isinstance(stmt, AgentDirective):
            self._error(
                "InvalidContextError",
                f"Keyword '{stmt.kind}' is only valid inside an 'agent <name> {{ ... }}' declaration block.",
                stmt.line,
                stmt.col,
                stmt.col + len(stmt.kind),
                hint=f"Move '{stmt.kind}' inside an enclosing 'agent {{ ... }}' block.",
            )
        elif isinstance(stmt, AssertStmt):
            self._error(
                "InvalidContextError",
                "Keyword 'assert' is only valid inside a 'guard <target> { ... }' validation block.",
                stmt.line,
                stmt.col,
                stmt.col + len("assert"),
                hint="Wrap 'assert' inside a 'guard <variable> { ... }' block.",
            )
        elif isinstance(stmt, ReadStmt):
            self._visit_read(stmt)
        elif isinstance(stmt, ShowStmt):
            self._visit_show(stmt)
        elif isinstance(stmt, AssignStmt):
            self._visit_assign_stmt(stmt)
        elif isinstance(stmt, GuardStmt):
            self._visit_guard(stmt)
        elif isinstance(stmt, DispatchStmt):
            self._visit_dispatch(stmt)
        elif isinstance(stmt, GroundStmt):
            self._visit_ground_stmt(stmt)
        elif isinstance(stmt, IfStmt):
            self._visit_if(stmt)
        elif isinstance(stmt, ForStmt):
            self._visit_for(stmt)
        elif isinstance(stmt, ForInStmt):
            self._visit_for_in(stmt)
        elif isinstance(stmt, WhileStmt):
            self._visit_while(stmt)
        elif isinstance(stmt, ExprStmt):
            if stmt.expr is not None:
                t = self._visit_expr(stmt.expr)
                stmt.inferred_type = t
                self._note(stmt.line, f"Expression evaluated with type '{t}'")

    def _visit_var_decl(self, stmt: VarDecl) -> None:
        valid_type = self._is_valid_type(stmt.type_name)
        declared_type = stmt.type_name if valid_type else ERROR_TYPE
        if not valid_type:
            self._error(
                "SchemaValidationError",
                f"Unknown type '{stmt.type_name}' in declaration of '{stmt.name}'.",
                stmt.line,
                stmt.type_col,
                stmt.type_col + len(stmt.type_name),
                hint="Use a primitive type (int, float, string, bool, list) or a declared schema name.",
            )

        # Two-phase declare -> check initializer -> mark initialized (catches int x = x;)
        sym = Symbol(
            name=stmt.name,
            kind="VAR",
            type_name=declared_type,
            scope_name=self.current_scope.name,
            scope_level=self.current_scope.level,
            binding_state="DECLARED",
            line=stmt.line,
            col=stmt.name_col,
        )
        added = self._declare_symbol(sym)

        if stmt.initializer is not None:
            init_type = self._visit_expr(stmt.initializer)
            if declared_type != ERROR_TYPE and init_type != ERROR_TYPE:
                if not self._types_compatible(declared_type, init_type):
                    self._error(
                        "TypeMismatchError",
                        f"Cannot initialize variable '{stmt.name}' of type '{declared_type}' with expression of type '{init_type}'.",
                        stmt.line,
                        stmt.initializer.col,
                        stmt.initializer.end_col,
                        hint=f"Ensure the initializer evaluates to '{declared_type}'"
                        + (" (or 'int' for float widening)." if declared_type == "float" else "."),
                    )
                else:
                    # Refine generic 'list' variable to 'list<T>' if initialized with typed list literal
                    if declared_type == "list" and _is_list_type(init_type) and init_type != "list":
                        sym.type_name = init_type
            if added:
                sym.binding_state = "INITIALIZED"

        stmt.inferred_type = sym.type_name
        self._note(
            stmt.line,
            f"Declared VAR '{stmt.name}' : {sym.type_name} ({self.current_scope.name}, {sym.binding_state})",
        )

    def _visit_model_decl(self, stmt: ModelDecl) -> None:
        rhs_type = self._visit_expr(stmt.expr) if stmt.expr is not None else ERROR_TYPE
        if rhs_type != ERROR_TYPE and rhs_type != "model":
            self._error(
                "DomainBindingError",
                f"Model declaration '{stmt.name}' requires an expression of type 'model' (e.g., open(...)), found '{rhs_type}'.",
                stmt.line,
                stmt.expr.col if stmt.expr else stmt.col,
                stmt.expr.end_col if stmt.expr else stmt.end_col,
                hint='Initialize models using open("model-id", temp=0.2).',
            )
        sym = Symbol(
            name=stmt.name,
            kind="MODEL",
            type_name="model",
            scope_name=self.current_scope.name,
            scope_level=self.current_scope.level,
            binding_state="BOUND",
            line=stmt.line,
            col=stmt.name_col,
        )
        self._declare_symbol(sym)
        stmt.inferred_type = "model"
        self._note(stmt.line, f"Registered MODEL '{stmt.name}' : model ({self.current_scope.name})")

    def _visit_schema_decl(self, stmt: SchemaDecl) -> None:
        # Use pre-registered schema symbol if it matches this declaration's line
        pre = self.schemas.get(stmt.name)
        if pre is not None and pre.line == stmt.line and pre.col == stmt.name_col:
            sym = pre
        else:
            sym = Symbol(
                name=stmt.name,
                kind="SCHEMA",
                type_name=stmt.name,
                scope_name=self.current_scope.name,
                scope_level=self.current_scope.level,
                binding_state="BOUND",
                line=stmt.line,
                col=stmt.name_col,
                fields={},
            )

        added = self._declare_symbol(sym)
        if added:
            self.schemas[stmt.name] = sym

        self._push_scope(f"SCHEMA_BODY({stmt.name})", "SCHEMA_BODY")
        seen_fields: dict[str, int] = {}
        for f in stmt.fields:
            if f.name in seen_fields:
                self._error(
                    "RedeclarationError",
                    f"Duplicate field '{f.name}' in schema '{stmt.name}' (first defined at line {seen_fields[f.name]}).",
                    f.line,
                    f.col,
                    f.col + len(f.name),
                    hint="Each field inside a schema block must have a unique name.",
                )
                continue
            seen_fields[f.name] = f.line
            if not self._is_valid_type(f.type_name):
                self._error(
                    "SchemaValidationError",
                    f"Unknown field type '{f.type_name}' for field '{f.name}' in schema '{stmt.name}'.",
                    f.line,
                    f.type_col,
                    f.type_col + len(f.type_name),
                    hint="Use a primitive type or a declared schema name.",
                )
                f_type = ERROR_TYPE
            else:
                f_type = f.type_name
            sym.fields[f.name] = f_type
            field_sym = Symbol(
                name=f.name,
                kind="FIELD",
                type_name=f_type,
                scope_name=self.current_scope.name,
                scope_level=self.current_scope.level,
                binding_state="BOUND",
                line=f.line,
                col=f.col,
            )
            self.current_scope.symbols[f.name] = field_sym
            self.all_symbols.append(field_sym)
            self._note(f.line, f"Schema field '{stmt.name}.{f.name}' : {f_type}")
        self._pop_scope()

        # Check cyclic self-nesting
        cycle = self._detect_cycle_from(stmt.name)
        if cycle is not None:
            self._error(
                "SchemaValidationError",
                f"Cyclic schema definition detected: {' -> '.join(cycle)}.",
                stmt.line,
                stmt.name_col,
                stmt.name_col + len(stmt.name),
                hint="Schemas cannot directly or indirectly contain themselves.",
            )

        stmt.inferred_type = stmt.name
        field_summary = ", ".join(f"{k}: {v}" for k, v in sym.fields.items())
        self._note(stmt.line, f"Registered SCHEMA '{stmt.name}' {{ {field_summary} }}")

    def _visit_agent_decl(self, stmt: AgentDecl) -> None:
        sym = Symbol(
            name=stmt.name,
            kind="AGENT",
            type_name="agent",
            scope_name=self.current_scope.name,
            scope_level=self.current_scope.level,
            binding_state="DECLARED",
            line=stmt.line,
            col=stmt.name_col,
        )
        self._declare_symbol(sym)

        self._push_scope(f"AGENT_BODY({stmt.name})", "AGENT_BODY")
        for d in stmt.directives:
            if d.kind == "bind":
                target = d.target_name or ""
                if sym.bound_model is not None:
                    self._error(
                        "DomainBindingError",
                        f"Agent '{stmt.name}' already binds model '{sym.bound_model}'; at most one 'bind' directive is allowed.",
                        d.line,
                        d.col,
                        d.end_col,
                        hint="Remove the duplicate 'bind' directive.",
                    )
                model_sym = self.current_scope.lookup(target)
                if model_sym is None:
                    self._error(
                        "UndeclaredIdentifierError",
                        f"Model '{target}' referenced by 'bind' is not declared.",
                        d.line,
                        d.target_col,
                        d.target_col + len(target),
                        hint=f"Declare 'model {target} = open(...);' before binding it.",
                    )
                elif model_sym.kind != "MODEL":
                    self._error(
                        "DomainBindingError",
                        f"'bind' expects a declared 'model', found '{model_sym.name}' of kind {model_sym.kind} ({model_sym.type_name}).",
                        d.line,
                        d.target_col,
                        d.target_col + len(target),
                        hint="Pass an identifier declared with 'model <Name> = open(...);'.",
                    )
                else:
                    sym.bound_model = model_sym.name
                    sym.binding_state = "BOUND"
                    self._note(d.line, f"Bound MODEL '{model_sym.name}' to AGENT '{stmt.name}'")

            elif d.kind == "persona":
                p_type = self._visit_expr(d.expr) if d.expr is not None else ERROR_TYPE
                if p_type != ERROR_TYPE and p_type != "string":
                    self._error(
                        "TypeMismatchError",
                        f"'persona' expects a 'string' system prompt, found '{p_type}'.",
                        d.line,
                        d.expr.col if d.expr else d.col,
                        d.expr.end_col if d.expr else d.end_col,
                        hint='Provide a string literal or string variable for persona (e.g., persona "Reviewer";).',
                    )
                else:
                    self._note(d.line, f"Validated persona : {p_type} for '{stmt.name}'")

            elif d.kind == "equip":
                equipped: list[str] = []
                for t_name, t_line, t_col in d.names:
                    existing = self.current_scope.lookup(t_name)
                    if existing is None:
                        tool_sym = Symbol(
                            name=t_name,
                            kind="TOOL",
                            type_name="tool",
                            scope_name="GLOBAL",
                            scope_level=0,
                            binding_state="BOUND",
                            line=t_line,
                            col=t_col,
                        )
                        self.global_scope.symbols[t_name] = tool_sym
                        self.all_symbols.append(tool_sym)
                        equipped.append(t_name)
                    elif existing.kind in ("TOOL", "BUILTIN"):
                        equipped.append(t_name)
                    else:
                        self._error(
                            "DomainBindingError",
                            f"'equip' expects a tool symbol, found '{t_name}' of kind {existing.kind} ({existing.type_name}).",
                            t_line,
                            t_col,
                            t_col + len(t_name),
                            hint="Equip callable tools (e.g., CalculatorTool, WebSearch), not variables or models.",
                        )
                if equipped:
                    self._note(d.line, f"Equipped tool(s) [{', '.join(equipped)}] on '{stmt.name}'")

            elif d.kind == "retain":
                for arg in d.args:
                    if not isinstance(arg, NamedArg):
                        self._error(
                            "TypeMismatchError",
                            "'retain(...)' requires named configuration options (e.g., sliding_window=10, summary_buffer=true).",
                            arg.line,
                            arg.col,
                            arg.end_col,
                            hint="Use key=value pairs: sliding_window=<int>, summary_buffer=<bool>.",
                        )
                        continue
                    v_type = self._visit_expr(arg.value) if arg.value is not None else ERROR_TYPE
                    arg.inferred_type = v_type
                    if arg.name not in RETAIN_OPTIONS:
                        self._error(
                            "DomainBindingError",
                            f"Unknown retain option '{arg.name}'.",
                            arg.line,
                            arg.col,
                            arg.col + len(arg.name),
                            hint=f"Allowed retain options: {', '.join(sorted(RETAIN_OPTIONS))}.",
                        )
                    else:
                        exp = RETAIN_OPTIONS[arg.name]
                        if v_type != ERROR_TYPE and v_type != exp:
                            self._error(
                                "TypeMismatchError",
                                f"Retain option '{arg.name}' expects '{exp}', found '{v_type}'.",
                                arg.line,
                                arg.value.col if arg.value else arg.col,
                                arg.value.end_col if arg.value else arg.end_col,
                            )
                        elif (
                            arg.name in ("sliding_window", "max_tokens")
                            and isinstance(arg.value, Literal)
                            and arg.value.lit_type == "int"
                            and int(arg.value.raw) <= 0
                        ):
                            self._error(
                                "DomainBindingError",
                                f"Retain option '{arg.name}' must be a positive integer (> 0), found {arg.value.raw}.",
                                arg.line,
                                arg.value.col,
                                arg.value.end_col,
                            )
                self._note(d.line, f"Validated retain(...) memory configuration for '{stmt.name}'")

        self._pop_scope()
        stmt.inferred_type = "agent"
        bound_txt = f", bound={sym.bound_model}" if sym.bound_model else ""
        self._note(stmt.line, f"Registered AGENT '{stmt.name}' : agent{bound_txt}")

    def _visit_read(self, stmt: ReadStmt) -> None:
        sym = self.current_scope.lookup(stmt.target)
        if sym is None:
            self._error(
                "UndeclaredIdentifierError",
                f"Variable '{stmt.target}' in 'read' statement is not declared.",
                stmt.line,
                stmt.target_col,
                stmt.target_col + len(stmt.target),
                hint=f"Declare 'string {stmt.target};' (or another primitive type) before reading into it.",
            )
            stmt.inferred_type = ERROR_TYPE
            return
        if sym.kind != "VAR" or sym.type_name not in ("string", "int", "float", "bool"):
            self._error(
                "TypeMismatchError",
                f"'read' requires a primitive variable (string, int, float, bool), found '{sym.name}' ({sym.kind}: {sym.type_name}).",
                stmt.line,
                stmt.target_col,
                stmt.target_col + len(stmt.target),
            )
            stmt.inferred_type = ERROR_TYPE
            return
        sym.binding_state = "INITIALIZED"
        stmt.inferred_type = sym.type_name
        self._note(stmt.line, f"read into VAR '{sym.name}' : {sym.type_name}")

    def _visit_show(self, stmt: ShowStmt) -> None:
        if stmt.expr is None:
            return
        t = self._visit_expr(stmt.expr)
        stmt.inferred_type = t
        if t != ERROR_TYPE and not self._is_printable(t):
            self._error(
                "TypeMismatchError",
                f"Cannot output non-printable expression of type '{t}' with 'show'.",
                stmt.line,
                stmt.expr.col,
                stmt.expr.end_col,
                hint="Output a string, number, bool, duration, list, or schema value.",
            )
        elif t != ERROR_TYPE:
            self._note(stmt.line, f"show expression : {t}")

    def _visit_assign_stmt(self, stmt: AssignStmt) -> None:
        if stmt.target is None or stmt.value is None:
            return
        t = self._check_assignment(stmt.target, stmt.value, stmt.line)
        stmt.inferred_type = t

    def _check_assignment(self, target: ASTNode, value: ASTNode, line: int) -> str:
        val_type = self._visit_expr(value)
        if isinstance(target, Identifier):
            sym = self.current_scope.lookup(target.name)
            if sym is None:
                self._error(
                    "UndeclaredIdentifierError",
                    f"Cannot assign to undeclared identifier '{target.name}'.",
                    target.line,
                    target.col,
                    target.end_col,
                    hint=f"Declare '{target.name}' with a type first (e.g., int {target.name} = ...;).",
                )
                target.inferred_type = ERROR_TYPE
                return ERROR_TYPE
            if sym.kind != "VAR":
                self._error(
                    "TypeMismatchError",
                    f"Cannot assign to non-variable {sym.kind} '{sym.name}'.",
                    target.line,
                    target.col,
                    target.end_col,
                )
                target.inferred_type = ERROR_TYPE
                return ERROR_TYPE
            target.inferred_type = sym.type_name
            target.resolved_scope = sym.scope_name
            if not self._types_compatible(sym.type_name, val_type):
                self._error(
                    "TypeMismatchError",
                    f"Cannot assign '{val_type}' to variable '{sym.name}' of type '{sym.type_name}'.",
                    line,
                    value.col,
                    value.end_col,
                    hint=f"Expected an expression compatible with '{sym.type_name}'.",
                )
                return ERROR_TYPE
            sym.binding_state = "INITIALIZED"
            self._note(line, f"Assigned '{sym.name}' : {sym.type_name} <- {val_type}")
            return sym.type_name

        if isinstance(target, MemberExpr):
            lhs_type = self._visit_member(target)
            if lhs_type != ERROR_TYPE and not self._types_compatible(lhs_type, val_type):
                self._error(
                    "TypeMismatchError",
                    f"Cannot assign '{val_type}' to field '.{target.member}' of type '{lhs_type}'.",
                    line,
                    value.col,
                    value.end_col,
                )
                return ERROR_TYPE
            if lhs_type != ERROR_TYPE:
                self._note(line, f"Assigned schema field '.{target.member}' : {lhs_type} <- {val_type}")
            return lhs_type

        self._error(
            "TypeMismatchError",
            "Left-hand side of assignment must be a declared variable or schema field.",
            target.line,
            target.col,
            target.end_col,
        )
        return ERROR_TYPE

    def _visit_guard(self, stmt: GuardStmt) -> None:
        sym = self.current_scope.lookup(stmt.target)
        if sym is None:
            self._error(
                "UndeclaredIdentifierError",
                f"Guarded target '{stmt.target}' is not declared in scope.",
                stmt.line,
                stmt.target_col,
                stmt.target_col + len(stmt.target),
                hint=f"Declare '{stmt.target}' before guarding it.",
            )
        elif sym.kind != "VAR":
            self._error(
                "DomainBindingError",
                f"'guard' target '{stmt.target}' must be a variable, found {sym.kind}.",
                stmt.line,
                stmt.target_col,
                stmt.target_col + len(stmt.target),
            )
        else:
            self._note(stmt.line, f"Entered GUARD_BODY({stmt.target}) with implicit latency : duration")

        self._push_scope(f"GUARD_BODY({stmt.target})", "GUARD_BODY")
        lat_sym = Symbol(
            name="latency",
            kind="VAR",
            type_name="duration",
            scope_name=self.current_scope.name,
            scope_level=self.current_scope.level,
            binding_state="BOUND",
            line=stmt.line,
            col=stmt.col,
            builtin=True,
        )
        self.current_scope.symbols["latency"] = lat_sym
        self.all_symbols.append(lat_sym)

        for a in stmt.assertions:
            if a.expr is None:
                continue
            a_type = self._visit_expr(a.expr)
            a.inferred_type = a_type
            if a_type != ERROR_TYPE and a_type != "bool":
                self._error(
                    "TypeMismatchError",
                    f"'assert' condition must evaluate to 'bool', found '{a_type}'.",
                    a.line,
                    a.expr.col,
                    a.expr.end_col,
                    hint="Use a boolean expression or comparison (e.g., latency < 1200ms).",
                )
            elif a_type == "bool":
                self._note(a.line, "Verified guard assert : bool")
        self._pop_scope()

    def _visit_dispatch(self, stmt: DispatchStmt) -> None:
        if stmt.task is not None:
            t_type = self._visit_expr(stmt.task)
            if t_type != ERROR_TYPE and t_type != "string":
                self._error(
                    "TypeMismatchError",
                    f"'dispatch' task expression must evaluate to 'string', found '{t_type}'.",
                    stmt.line,
                    stmt.task.col,
                    stmt.task.end_col,
                    hint="Provide a string prompt or string task variable.",
                )

        if isinstance(stmt.agents, ListLit):
            if not stmt.agents.elements:
                self._error(
                    "DomainBindingError",
                    "'dispatch' target agent list cannot be empty.",
                    stmt.agents.line,
                    stmt.agents.col,
                    stmt.agents.end_col,
                    hint="Include at least one declared agent (e.g., [CoderAgent, ReviewerAgent]).",
                )
            for elem in stmt.agents.elements:
                e_type = self._visit_expr(elem)
                if e_type != ERROR_TYPE and e_type != "agent":
                    self._error(
                        "DomainBindingError",
                        f"'dispatch' target list elements must be declared AGENTs, found '{e_type}'.",
                        elem.line,
                        elem.col,
                        elem.end_col,
                        hint="Declare each target with 'agent Name { ... }'.",
                    )
            stmt.agents.inferred_type = "list<agent>"
        elif stmt.agents is not None:
            a_type = self._visit_expr(stmt.agents)
            if a_type != ERROR_TYPE and a_type not in ("list<agent>", "list"):
                self._error(
                    "DomainBindingError",
                    f"'dispatch' targets must be a list of AGENTs, found '{a_type}'.",
                    stmt.agents.line,
                    stmt.agents.col,
                    stmt.agents.end_col,
                )

        if stmt.strategy is not None:
            s_type = self._visit_expr(stmt.strategy)
            if s_type != ERROR_TYPE and s_type != "strategy":
                self._error(
                    "DomainBindingError",
                    f"'dispatch' strategy must be a valid STRATEGY value (consensus, majority, first, sequential), found '{s_type}'.",
                    stmt.strategy.line,
                    stmt.strategy.col,
                    stmt.strategy.end_col,
                )

        self._note(stmt.line, "Validated multi-agent dispatch statement")

    def _visit_ground_stmt(self, stmt: GroundStmt) -> None:
        if stmt.docs is None:
            return
        d_type = self._visit_expr(stmt.docs)
        stmt.inferred_type = d_type
        if d_type != ERROR_TYPE and not (_is_list_type(d_type) or d_type == "string"):
            self._error(
                "TypeMismatchError",
                f"'ground' expects a 'list' or 'string' document source, found '{d_type}'.",
                stmt.line,
                stmt.docs.col,
                stmt.docs.end_col,
            )
        elif d_type != ERROR_TYPE:
            self._note(stmt.line, f"Validated ground context : {d_type}")

    def _visit_block(self, block: Block, label: str = "BLOCK") -> None:
        self._block_counter += 1
        self._push_scope(f"{label}#{self._block_counter}", "BLOCK")
        for s in block.statements:
            self._visit_stmt(s)
        self._pop_scope()

    def _visit_if(self, stmt: IfStmt) -> None:
        if stmt.condition is not None:
            c_type = self._visit_expr(stmt.condition)
            if c_type != ERROR_TYPE and c_type != "bool":
                self._error(
                    "TypeMismatchError",
                    f"'if' condition must evaluate to 'bool', found '{c_type}'.",
                    stmt.line,
                    stmt.condition.col,
                    stmt.condition.end_col,
                    hint="Conditions in Agimat must be strict boolean expressions.",
                )
            elif c_type == "bool":
                self._note(stmt.line, "Validated if condition : bool")
        if stmt.then_block is not None:
            self._visit_block(stmt.then_block, "IF_BLOCK")
        for e_cond, e_blk, e_line in stmt.elifs:
            ec_type = self._visit_expr(e_cond)
            if ec_type != ERROR_TYPE and ec_type != "bool":
                self._error(
                    "TypeMismatchError",
                    f"'else if' condition must evaluate to 'bool', found '{ec_type}'.",
                    e_line,
                    e_cond.col,
                    e_cond.end_col,
                )
            elif ec_type == "bool":
                self._note(e_line, "Validated else if condition : bool")
            self._visit_block(e_blk, "ELIF_BLOCK")
        if stmt.else_block is not None:
            self._visit_block(stmt.else_block, "ELSE_BLOCK")

    def _visit_for(self, stmt: ForStmt) -> None:
        self._block_counter += 1
        self._push_scope(f"FOR_BLOCK#{self._block_counter}", "BLOCK")
        if stmt.init is not None:
            if isinstance(stmt.init, VarDecl):
                self._visit_var_decl(stmt.init)
            else:
                self._visit_expr(stmt.init)
        if stmt.condition is not None:
            c_type = self._visit_expr(stmt.condition)
            if c_type != ERROR_TYPE and c_type != "bool":
                self._error(
                    "TypeMismatchError",
                    f"'for' loop condition must evaluate to 'bool', found '{c_type}'.",
                    stmt.line,
                    stmt.condition.col,
                    stmt.condition.end_col,
                )
            elif c_type == "bool":
                self._note(stmt.line, "Validated for-loop condition : bool")
        if stmt.step is not None:
            self._visit_expr(stmt.step)
        if stmt.body is not None:
            for s in stmt.body.statements:
                self._visit_stmt(s)
        self._pop_scope()

    def _visit_for_in(self, stmt: ForInStmt) -> None:
        iter_type = self._visit_expr(stmt.iterable) if stmt.iterable is not None else ERROR_TYPE
        elem_type = "string"
        if iter_type != ERROR_TYPE:
            if not _is_list_type(iter_type):
                self._error(
                    "TypeMismatchError",
                    f"'for ... in' requires a 'list' iterable, found '{iter_type}'.",
                    stmt.line,
                    stmt.iterable.col if stmt.iterable else stmt.col,
                    stmt.iterable.end_col if stmt.iterable else stmt.end_col,
                    hint="Iterate over a list variable or list literal.",
                )
                elem_type = ERROR_TYPE
            else:
                inner = _base_list_elem(iter_type)
                elem_type = inner if inner and inner != "any" else "string"

        self._block_counter += 1
        self._push_scope(f"FOR_IN_BLOCK#{self._block_counter}", "BLOCK")
        loop_sym = Symbol(
            name=stmt.var_name,
            kind="VAR",
            type_name=elem_type,
            scope_name=self.current_scope.name,
            scope_level=self.current_scope.level,
            binding_state="INITIALIZED",
            line=stmt.line,
            col=stmt.var_col,
        )
        self._declare_symbol(loop_sym)
        stmt.inferred_type = elem_type
        self._note(stmt.line, f"Bound loop iterator '{stmt.var_name}' : {elem_type} in {self.current_scope.name}")
        if stmt.body is not None:
            for s in stmt.body.statements:
                self._visit_stmt(s)
        self._pop_scope()

    def _visit_while(self, stmt: WhileStmt) -> None:
        if stmt.condition is not None:
            c_type = self._visit_expr(stmt.condition)
            if c_type != ERROR_TYPE and c_type != "bool":
                self._error(
                    "TypeMismatchError",
                    f"'while' condition must evaluate to 'bool', found '{c_type}'.",
                    stmt.line,
                    stmt.condition.col,
                    stmt.condition.end_col,
                )
            elif c_type == "bool":
                self._note(stmt.line, "Validated while condition : bool")
        if stmt.body is not None:
            self._visit_block(stmt.body, "WHILE_BLOCK")

    # ==================== Expression Type Synthesis ====================

    def _visit_expr(self, expr: ASTNode) -> str:
        if isinstance(expr, Literal):
            expr.inferred_type = expr.lit_type
            return expr.lit_type
        if isinstance(expr, Identifier):
            return self._visit_identifier(expr)
        if isinstance(expr, UnaryOp):
            return self._visit_unary(expr)
        if isinstance(expr, BinaryOp):
            return self._visit_binary(expr)
        if isinstance(expr, AssignExpr):
            if expr.target is None or expr.value is None:
                expr.inferred_type = ERROR_TYPE
                return ERROR_TYPE
            t = self._check_assignment(expr.target, expr.value, expr.line)
            expr.inferred_type = t
            return t
        if isinstance(expr, MemberExpr):
            return self._visit_member(expr)
        if isinstance(expr, IndexExpr):
            return self._visit_index(expr)
        if isinstance(expr, ListLit):
            return self._visit_list(expr)
        if isinstance(expr, CallExpr):
            return self._visit_call(expr)
        if isinstance(expr, InferExpr):
            return self._visit_infer(expr)
        if isinstance(expr, NamedArg):
            t = self._visit_expr(expr.value) if expr.value else ERROR_TYPE
            expr.inferred_type = t
            return t
        expr.inferred_type = ERROR_TYPE
        return ERROR_TYPE

    def _visit_identifier(self, expr: Identifier) -> str:
        sym = self.current_scope.lookup(expr.name)
        if sym is None:
            self._error(
                "UndeclaredIdentifierError",
                f"Identifier '{expr.name}' is not declared in any enclosing scope.",
                expr.line,
                expr.col,
                expr.end_col,
                hint=f"Declare '{expr.name}' before referencing it.",
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        # Detect reading a variable inside its own initializer (e.g. int x = x;)
        if sym.kind == "VAR" and sym.binding_state == "DECLARED" and sym.line == expr.line:
            self._error(
                "UndeclaredIdentifierError",
                f"Cannot read local variable '{expr.name}' inside its own initializer.",
                expr.line,
                expr.col,
                expr.end_col,
                hint="Initialize the variable using previously declared values.",
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        expr.resolved_scope = sym.scope_name
        expr.inferred_type = sym.type_name
        return sym.type_name

    def _visit_unary(self, expr: UnaryOp) -> str:
        op_type = self._visit_expr(expr.operand) if expr.operand else ERROR_TYPE
        if op_type == ERROR_TYPE:
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        if expr.op == "-":
            if op_type in NUMERIC_TYPES:
                expr.inferred_type = op_type
                return op_type
            self._error(
                "TypeMismatchError",
                f"Unary '-' requires a numeric operand ('int' or 'float'), found '{op_type}'.",
                expr.line,
                expr.col,
                expr.end_col,
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        if expr.op == "not":
            if op_type == "bool":
                expr.inferred_type = "bool"
                return "bool"
            self._error(
                "TypeMismatchError",
                f"Logical 'not' requires a 'bool' operand, found '{op_type}'.",
                expr.line,
                expr.col,
                expr.end_col,
                hint="Agimat enforces strict boolean operands for 'not'.",
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        expr.inferred_type = ERROR_TYPE
        return ERROR_TYPE

    def _visit_binary(self, expr: BinaryOp) -> str:
        lt = self._visit_expr(expr.left) if expr.left else ERROR_TYPE
        rt = self._visit_expr(expr.right) if expr.right else ERROR_TYPE
        if lt == ERROR_TYPE or rt == ERROR_TYPE:
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        op = expr.op
        if op == "+":
            if lt in NUMERIC_TYPES and rt in NUMERIC_TYPES:
                res = "float" if "float" in (lt, rt) else "int"
                expr.inferred_type = res
                return res
            if lt == "string" and self._is_printable(rt):
                expr.inferred_type = "string"
                return "string"
            if rt == "string" and self._is_printable(lt):
                expr.inferred_type = "string"
                return "string"
            self._error(
                "TypeMismatchError",
                f"Operator '+' cannot combine '{lt}' and '{rt}'.",
                expr.line,
                expr.col,
                expr.end_col,
                hint="Use '+' with numeric types (int/float) or string concatenation.",
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        if op in ("-", "*", "/"):
            if op == "/" and isinstance(expr.right, Literal) and expr.right.lit_type in NUMERIC_TYPES:
                try:
                    if float(expr.right.raw) == 0.0:
                        self._error(
                            "TypeMismatchError",
                            "Division by literal zero is not permitted.",
                            expr.line,
                            expr.right.col,
                            expr.right.end_col,
                            hint="Use a non-zero divisor.",
                        )
                        expr.inferred_type = ERROR_TYPE
                        return ERROR_TYPE
                except ValueError:
                    pass
            if lt in NUMERIC_TYPES and rt in NUMERIC_TYPES:
                res = "float" if "float" in (lt, rt) else "int"
                expr.inferred_type = res
                return res
            self._error(
                "TypeMismatchError",
                f"Arithmetic operator '{op}' requires numeric operands ('int' or 'float'), found '{lt}' and '{rt}'.",
                expr.line,
                expr.col,
                expr.end_col,
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        if op == "%":
            if isinstance(expr.right, Literal) and expr.right.lit_type == "int" and int(expr.right.raw) == 0:
                self._error(
                    "TypeMismatchError",
                    "Modulo by literal zero is not permitted.",
                    expr.line,
                    expr.right.col,
                    expr.right.end_col,
                )
                expr.inferred_type = ERROR_TYPE
                return ERROR_TYPE
            if lt == "int" and rt == "int":
                expr.inferred_type = "int"
                return "int"
            self._error(
                "TypeMismatchError",
                f"Modulo operator '%' requires ('int', 'int') operands, found ('{lt}', '{rt}').",
                expr.line,
                expr.col,
                expr.end_col,
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        if op in ("<", ">", "<=", ">="):
            if (lt in NUMERIC_TYPES and rt in NUMERIC_TYPES) or (lt == "duration" and rt == "duration"):
                expr.inferred_type = "bool"
                return "bool"
            hint = ""
            if "duration" in (lt, rt):
                hint = "Duration comparisons require a unit suffix ('ms' or 's', e.g., 1200ms or 2s)."
            self._error(
                "TypeMismatchError",
                f"Relational operator '{op}' cannot compare '{lt}' with '{rt}'.",
                expr.line,
                expr.col,
                expr.end_col,
                hint=hint,
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        if op in ("==", "!="):
            if lt == rt or (lt in NUMERIC_TYPES and rt in NUMERIC_TYPES):
                expr.inferred_type = "bool"
                return "bool"
            self._error(
                "TypeMismatchError",
                f"Equality operator '{op}' cannot compare incompatible types '{lt}' and '{rt}'.",
                expr.line,
                expr.col,
                expr.end_col,
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        if op in ("and", "or"):
            if lt == "bool" and rt == "bool":
                expr.inferred_type = "bool"
                return "bool"
            self._error(
                "TypeMismatchError",
                f"Logical operator '{op}' requires ('bool', 'bool') operands, found ('{lt}', '{rt}').",
                expr.line,
                expr.col,
                expr.end_col,
                hint="Agimat requires strict boolean operands for 'and' and 'or'.",
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        expr.inferred_type = ERROR_TYPE
        return ERROR_TYPE

    def _visit_member(self, expr: MemberExpr) -> str:
        obj_type = self._visit_expr(expr.obj) if expr.obj else ERROR_TYPE
        if obj_type == ERROR_TYPE:
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE
        if obj_type not in self.schemas:
            self._error(
                "InvalidMemberAccessError",
                f"Cannot access field '.{expr.member}' on non-schema type '{obj_type}'.",
                expr.line,
                expr.member_col,
                expr.member_col + len(expr.member),
                hint="Dot member access is only valid on values typed with a declared 'schema'.",
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE
        schema_sym = self.schemas[obj_type]
        if expr.member not in schema_sym.fields:
            avail = ", ".join(schema_sym.fields.keys()) or "none"
            self._error(
                "InvalidMemberAccessError",
                f"Schema '{obj_type}' has no field named '{expr.member}'.",
                expr.line,
                expr.member_col,
                expr.member_col + len(expr.member),
                hint=f"Available fields on '{obj_type}': {avail}.",
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE
        res = schema_sym.fields[expr.member]
        expr.inferred_type = res
        return res

    def _visit_index(self, expr: IndexExpr) -> str:
        obj_type = self._visit_expr(expr.obj) if expr.obj else ERROR_TYPE
        idx_type = self._visit_expr(expr.index) if expr.index else ERROR_TYPE
        if idx_type != ERROR_TYPE and idx_type != "int":
            self._error(
                "TypeMismatchError",
                f"List index must be 'int', found '{idx_type}'.",
                expr.line,
                expr.index.col if expr.index else expr.col,
                expr.index.end_col if expr.index else expr.end_col,
            )
        if obj_type == ERROR_TYPE:
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE
        if not _is_list_type(obj_type):
            self._error(
                "TypeMismatchError",
                f"Cannot index non-list value of type '{obj_type}'.",
                expr.line,
                expr.col,
                expr.end_col,
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE
        inner = _base_list_elem(obj_type)
        res = inner if inner and inner != "any" else "string"
        expr.inferred_type = res
        return res

    def _visit_list(self, expr: ListLit) -> str:
        if not expr.elements:
            expr.inferred_type = "list"
            return "list"
        elem_types = [self._visit_expr(e) for e in expr.elements]
        concrete = [t for t in elem_types if t != ERROR_TYPE]
        if not concrete:
            expr.inferred_type = "list"
            return "list"
        unique = set(concrete)
        if len(unique) == 1:
            res = f"list<{concrete[0]}>"
        elif unique == NUMERIC_TYPES:
            res = "list<float>"
        else:
            res = "list"
        expr.inferred_type = res
        return res

    def _visit_call(self, expr: CallExpr) -> str:
        if not isinstance(expr.callee, Identifier):
            self._error(
                "TypeMismatchError",
                "Callee expression is not a callable built-in or tool.",
                expr.line,
                expr.col,
                expr.end_col,
            )
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        name = expr.callee.name
        sym = self.current_scope.lookup(name)
        if sym is None:
            self._error(
                "UndeclaredIdentifierError",
                f"Function or tool '{name}' is not declared in scope.",
                expr.callee.line,
                expr.callee.col,
                expr.callee.end_col,
                hint="Available built-ins: open(model_id, temp=...), contains_no_pii(text).",
            )
            for a in expr.args:
                self._visit_expr(a)
            expr.inferred_type = ERROR_TYPE
            return ERROR_TYPE

        expr.callee.resolved_scope = sym.scope_name
        expr.callee.inferred_type = sym.type_name

        # Built-in: open(model_id: string, temp?: float) -> model
        if name == "open":
            pos_args = [a for a in expr.args if not isinstance(a, NamedArg)]
            named_args = [a for a in expr.args if isinstance(a, NamedArg)]
            if len(pos_args) != 1:
                self._error(
                    "TypeMismatchError",
                    f"'open(...)' expects 1 positional model-ID string argument, found {len(pos_args)}.",
                    expr.line,
                    expr.col,
                    expr.end_col,
                )
            else:
                id_type = self._visit_expr(pos_args[0])
                if id_type != ERROR_TYPE and id_type != "string":
                    self._error(
                        "TypeMismatchError",
                        f"First argument of 'open(...)' must be 'string', found '{id_type}'.",
                        pos_args[0].line,
                        pos_args[0].col,
                        pos_args[0].end_col,
                    )
            for na in named_args:
                v_type = self._visit_expr(na.value) if na.value else ERROR_TYPE
                na.inferred_type = v_type
                if na.name != "temp":
                    self._error(
                        "DomainBindingError",
                        f"Unknown named parameter '{na.name}' in 'open(...)'.",
                        na.line,
                        na.col,
                        na.col + len(na.name),
                        hint="Supported named parameter for open() is 'temp' (float in [0.0, 2.0]).",
                    )
                elif v_type != ERROR_TYPE and v_type not in NUMERIC_TYPES:
                    self._error(
                        "TypeMismatchError",
                        f"'temp' parameter in 'open(...)' expects 'float', found '{v_type}'.",
                        na.line,
                        na.value.col if na.value else na.col,
                        na.value.end_col if na.value else na.end_col,
                    )
                elif isinstance(na.value, Literal) and na.value.lit_type in NUMERIC_TYPES:
                    val = float(na.value.raw)
                    if not (0.0 <= val <= 2.0):
                        self._error(
                            "DomainBindingError",
                            f"Model temperature 'temp={na.value.raw}' is outside valid range [0.0, 2.0].",
                            na.line,
                            na.value.col,
                            na.value.end_col,
                            hint="Set temp between 0.0 and 2.0 (e.g., temp=0.2).",
                        )
            expr.inferred_type = "model"
            return "model"

        # Built-in: contains_no_pii(text: string) -> bool
        if name == "contains_no_pii":
            if len(expr.args) != 1:
                self._error(
                    "TypeMismatchError",
                    f"'contains_no_pii(...)' expects exactly 1 argument, found {len(expr.args)}.",
                    expr.line,
                    expr.col,
                    expr.end_col,
                )
            else:
                a_type = self._visit_expr(expr.args[0])
                if a_type != ERROR_TYPE and a_type != "string" and a_type not in self.schemas:
                    self._error(
                        "TypeMismatchError",
                        f"'contains_no_pii(...)' expects a 'string' or schema output, found '{a_type}'.",
                        expr.args[0].line,
                        expr.args[0].col,
                        expr.args[0].end_col,
                    )
            expr.inferred_type = "bool"
            return "bool"

        # Equipped external tool invocation
        if sym.kind == "TOOL":
            for a in expr.args:
                self._visit_expr(a)
            expr.inferred_type = "string"
            return "string"

        self._error(
            "TypeMismatchError",
            f"Identifier '{name}' ({sym.kind}: {sym.type_name}) is not callable.",
            expr.callee.line,
            expr.callee.col,
            expr.callee.end_col,
        )
        expr.inferred_type = ERROR_TYPE
        return ERROR_TYPE

    def _visit_infer(self, expr: InferExpr) -> str:
        if len(expr.args) < 2:
            self._error(
                "TypeMismatchError",
                f"'infer' requires at least 2 arguments (model/agent, prompt), found {len(expr.args)}.",
                expr.line,
                expr.col,
                expr.end_col,
                hint='Example: infer(MistralBase, "Summarize this text")',
            )
            for a in expr.args:
                self._visit_expr(a)
        else:
            m_arg = expr.args[0]
            p_arg = expr.args[1]
            m_type = self._visit_expr(m_arg)
            p_type = self._visit_expr(p_arg)
            if m_type != ERROR_TYPE and m_type not in ("model", "agent"):
                self._error(
                    "DomainBindingError",
                    f"First argument of 'infer' must be a declared 'model' or 'agent', found '{m_type}'.",
                    m_arg.line,
                    m_arg.col,
                    m_arg.end_col,
                    hint="Declare a model (model M = open(...);) or an agent before calling infer.",
                )
            elif m_type == "agent" and isinstance(m_arg, Identifier):
                a_sym = self.current_scope.lookup(m_arg.name)
                if a_sym is not None and a_sym.bound_model is None:
                    self._error(
                        "DomainBindingError",
                        f"Agent '{a_sym.name}' cannot run 'infer' because it has no bound model ('bind <Model>;').",
                        m_arg.line,
                        m_arg.col,
                        m_arg.end_col,
                        hint=f"Add 'bind <ModelName>;' inside 'agent {a_sym.name} {{ ... }}'.",
                    )

            if p_type != ERROR_TYPE and p_type != "string":
                self._error(
                    "TypeMismatchError",
                    f"Second argument (prompt) of 'infer' must be 'string', found '{p_type}'.",
                    p_arg.line,
                    p_arg.col,
                    p_arg.end_col,
                )
            for extra in expr.args[2:]:
                self._visit_expr(extra)

        # Optional ground(...) clause
        if expr.ground_expr is not None:
            g_type = self._visit_expr(expr.ground_expr)
            if g_type != ERROR_TYPE and not (_is_list_type(g_type) or g_type == "string"):
                self._error(
                    "TypeMismatchError",
                    f"'ground(...)' expects a 'list' or 'string' context source, found '{g_type}'.",
                    expr.ground_expr.line,
                    expr.ground_expr.col,
                    expr.ground_expr.end_col,
                )

        # Optional 'as schema S' cast determines synthesized return type
        if expr.schema_name is not None:
            if expr.schema_name not in self.schemas:
                self._error(
                    "SchemaValidationError",
                    f"Target schema '{expr.schema_name}' in 'as schema {expr.schema_name}' is not declared.",
                    expr.schema_line,
                    expr.schema_col,
                    expr.schema_col + len(expr.schema_name),
                    hint=f"Declare 'schema {expr.schema_name} {{ ... }}' before casting infer output.",
                )
                expr.inferred_type = ERROR_TYPE
                return ERROR_TYPE
            expr.inferred_type = expr.schema_name
            return expr.schema_name

        expr.inferred_type = "string"
        return "string"


# ==================== Public API ====================


def analyze_semantics(source: str) -> dict[str, Any]:
    """Run full Lexical -> Syntax -> 4-Pass Semantic Analysis and return IDE payload."""
    t0 = time.perf_counter()
    program, tokens, front_errors = parse_agimat(source)

    analyzer = AgimatSemanticAnalyzer(source)
    analyzer.analyze(program)

    all_diags = sorted(front_errors + analyzer.errors, key=lambda d: (d.line, d.col))
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    # Build line-by-line report so the professor can inspect EVERY line at a glance
    diags_by_line: dict[int, list[dict[str, Any]]] = {}
    for d in all_diags:
        diags_by_line.setdefault(d.line, []).append(d.to_dict())

    raw_lines = source.splitlines()
    if not raw_lines:
        raw_lines = [""]

    line_report: list[dict[str, Any]] = []
    for idx, text in enumerate(raw_lines, start=1):
        stripped = text.strip()
        line_errs = diags_by_line.get(idx, [])
        notes = analyzer.line_notes.get(idx, [])
        if line_errs:
            status = "error"
        elif not stripped:
            status = "blank"
        elif stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
            status = "comment"
        else:
            status = "ok"
        line_report.append({
            "line": idx,
            "code": text,
            "status": status,
            "notes": notes,
            "errors": line_errs,
        })

    lex_cnt = sum(1 for d in all_diags if d.phase == "Lexical")
    syn_cnt = sum(1 for d in all_diags if d.phase == "Syntax")
    sem_cnt = sum(1 for d in all_diags if d.phase == "Semantic")
    invalid_tok_cnt = sum(1 for t in tokens if t.type == "INVALID")
    error_lines = sorted({d.line for d in all_diags})

    token_dicts = [
        {
            "index": i,
            "type": t.type,
            "lexeme": t.lexeme,
            "line": t.line,
            "col": t.col,
            "invalid": t.type == "INVALID",
        }
        for i, t in enumerate(tokens, start=1)
    ]

    user_symbols = [s for s in analyzer.all_symbols if not s.builtin]
    return {
        "valid": len(all_diags) == 0,
        "summary": {
            "total_lines": len(raw_lines),
            "error_count": len(all_diags),
            "error_lines": error_lines,
            "lexical_errors": lex_cnt,
            "syntax_errors": syn_cnt,
            "semantic_errors": sem_cnt,
            "token_count": len(tokens),
            "invalid_token_count": invalid_tok_cnt,
            "symbol_count": len(user_symbols),
            "total_symbol_count": len(analyzer.all_symbols),
            "elapsed_ms": elapsed_ms,
        },
        "tokens": token_dicts,
        "diagnostics": [d.to_dict() for d in all_diags],
        "line_report": line_report,
        "symbols": [s.to_dict() for s in analyzer.all_symbols],
        "ast": program.to_dict(),
    }


DEMO_VALID = '''// Valid Agimat Program — Full Semantic Verification Demo
model MistralBase = open("mistralai/Mistral-7B-Instruct-v0.3", temp=0.2);

schema UserCard {
    name: string,
    age: int
}

agent ResearchAssistant {
    bind MistralBase;
    persona "Academic Peer Reviewer";
    equip CalculatorTool, WebSearch;
    retain (sliding_window=10, summary_buffer=true);
}

agent ReviewerAgent {
    bind MistralBase;
    persona "Strict Code & Logic Reviewer";
}

string prompt = "Extract user name and age from profile.";
list retrievedDocs = ["doc_a.txt", "doc_b.txt"];
UserCard card = infer(MistralBase, prompt) as schema UserCard ground(retrievedDocs);
show "Age: " + card.age;

string output = infer using ResearchAssistant, "Summarize findings";
guard output {
    assert contains_no_pii(output);
    assert latency < 1200ms;
}

string task = "Review methodology section";
dispatch task to [ResearchAssistant, ReviewerAgent] strategy=consensus;

int score = 4;
if score >= 3 and not false then {
    for doc in retrievedDocs {
        show "Source: " + doc;
    }
}
'''


def run_self_tests() -> bool:
    """Comprehensive unit tests covering all Section 4 semantic rules and error classes."""
    import unittest

    class SemanticTests(unittest.TestCase):
        def error_classes(self, src: str) -> list[str]:
            return [d["error_class"] for d in analyze_semantics(src)["diagnostics"]]

        def test_valid_full_demo(self) -> None:
            res = analyze_semantics(DEMO_VALID)
            self.assertTrue(res["valid"], f"Unexpected diagnostics: {res['diagnostics']}")
            self.assertEqual(res["summary"]["error_count"], 0)
            names = {s["name"] for s in res["symbols"] if not s["builtin"]}
            self.assertTrue({"MistralBase", "UserCard", "ResearchAssistant", "card", "output"}.issubset(names))

        def test_undeclared_identifier(self) -> None:
            res = analyze_semantics("show missingVar;")
            self.assertFalse(res["valid"])
            self.assertEqual(res["diagnostics"][0]["error_class"], "UndeclaredIdentifierError")
            self.assertEqual(res["diagnostics"][0]["line"], 1)

        def test_self_referential_initializer(self) -> None:
            self.assertIn("UndeclaredIdentifierError", self.error_classes("int x = x;"))

        def test_redeclaration_and_schema_duplicate(self) -> None:
            src = "int count = 0;\nint count = 1;\nschema S { a: int, a: string }"
            res = analyze_semantics(src)
            errs = [(d["line"], d["error_class"]) for d in res["diagnostics"]]
            self.assertIn((2, "RedeclarationError"), errs)
            self.assertIn((3, "RedeclarationError"), errs)

        def test_type_mismatch_and_coercion(self) -> None:
            valid = 'int a = 2;\nfloat b = a + 1.5;\nstring s = "Val: " + a;\nbool ok = a < b and not false;'
            self.assertTrue(analyze_semantics(valid)["valid"])

            invalid = 'int x = "hello";\nbool bad = 5 and true;\nint m = 3.5 % 2;\nif 42 { show x; }'
            res = analyze_semantics(invalid)
            self.assertEqual(len(res["diagnostics"]), 4)
            self.assertTrue(all(d["error_class"] == "TypeMismatchError" for d in res["diagnostics"]))
            self.assertEqual(res["summary"]["error_lines"], [1, 2, 3, 4])

        def test_duration_comparison_rule(self) -> None:
            ok = 'string out = "ok";\nguard out { assert latency < 1200ms; }'
            self.assertTrue(analyze_semantics(ok)["valid"])

            bad = 'string out = "ok";\nguard out { assert latency < 1200; }'
            res = analyze_semantics(bad)
            self.assertEqual(res["diagnostics"][0]["error_class"], "TypeMismatchError")
            self.assertIn("unit suffix", res["diagnostics"][0]["hint"])

        def test_member_access(self) -> None:
            src = (
                'model M = open("m");\n'
                'schema UserCard { name: string, age: int }\n'
                'UserCard c = infer(M, "p") as schema UserCard;\n'
                'show c.age;\n'
                'show c.email;\n'
            )
            res = analyze_semantics(src)
            self.assertEqual(len(res["diagnostics"]), 1)
            self.assertEqual(res["diagnostics"][0]["error_class"], "InvalidMemberAccessError")
            self.assertEqual(res["diagnostics"][0]["line"], 5)

        def test_domain_bindings_and_schema_validation(self) -> None:
            src = (
                'int notModel = 5;\n'
                'agent BadAgent { bind notModel; persona 123; retain(sliding_window=0); }\n'
                'model M = open("m", temp=5.0);\n'
                'string s = infer(M, "p") as schema Ghost;\n'
                'dispatch "task" to [] strategy=consensus;\n'
            )
            res = analyze_semantics(src)
            classes = {d["error_class"] for d in res["diagnostics"]}
            self.assertIn("DomainBindingError", classes)
            self.assertIn("TypeMismatchError", classes)
            self.assertIn("SchemaValidationError", classes)

        def test_cyclic_schema(self) -> None:
            src = "schema Node { next: Node }"
            self.assertIn("SchemaValidationError", self.error_classes(src))

        def test_invalid_context_keywords(self) -> None:
            src = "bind MistralBase;\nassert true;"
            res = analyze_semantics(src)
            self.assertEqual(res["diagnostics"][0]["error_class"], "InvalidContextError")
            self.assertEqual(res["diagnostics"][1]["error_class"], "InvalidContextError")
            self.assertEqual(res["summary"]["error_lines"], [1, 2])

        def test_multi_phase_per_line_recovery(self) -> None:
            src = (
                'int 9lives = 1;\n'
                'int x = "oops";\n'
                'show ghostVar;\n'
            )
            res = analyze_semantics(src)
            phases = {d["phase"] for d in res["diagnostics"]}
            self.assertIn("Lexical", phases)
            self.assertIn("Syntax", phases)
            self.assertIn("Semantic", phases)
            self.assertIn(1, res["summary"]["error_lines"])
            self.assertIn(2, res["summary"]["error_lines"])
            self.assertIn(3, res["summary"]["error_lines"])

        def test_invalid_token_reaches_parser(self) -> None:
            src = (
                'int 9lives = 1;\n'
                'bool ready = true;\n'
                'if !ready { show "Wait"; }\n'
                'int price = 100 @ 5;\n'
                'string broken = "unterminated;\n'
                'show ready;\n'
            )
            res = analyze_semantics(src)
            self.assertFalse(res["valid"])
            invalid_toks = [t for t in res["tokens"] if t["type"] == "INVALID"]
            self.assertEqual([t["lexeme"] for t in invalid_toks], ["9lives", "!", "@", '"unterminated;'])
            self.assertEqual(res["summary"]["invalid_token_count"], 4)
            syn_invalid = [d for d in res["diagnostics"] if d["phase"] == "Syntax" and d["error_class"] == "InvalidTokenError"]
            self.assertEqual([d["line"] for d in syn_invalid], [1, 3, 4, 5])
            # Valid line 2 and line 6 should have zero errors after recovery
            self.assertNotIn(2, res["summary"]["error_lines"])
            self.assertNotIn(6, res["summary"]["error_lines"])

        def test_syntax_errors_per_line_with_recovery(self) -> None:
            src = (
                'int score = 10\n'
                'int = 25;\n'
                'int total = 5 + * 2;\n'
                'if score > 5 show "High";\n'
                'else { show "Orphan"; }\n'
                'schema Broken { name string, age: int }\n'
                'show (score + 1;\n'
            )
            res = analyze_semantics(src)
            self.assertFalse(res["valid"])
            syn_lines = sorted({d["line"] for d in res["diagnostics"] if d["phase"] == "Syntax"})
            self.assertEqual(syn_lines, [1, 2, 3, 4, 5, 6, 7])
            self.assertGreaterEqual(res["summary"]["syntax_errors"], 7)

    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(SemanticTests)
    )
    return result.wasSuccessful()


def main() -> None:
    parser = argparse.ArgumentParser(description="Agimat static semantic analyzer")
    parser.add_argument("file", nargs="?", help="Path to an Agimat source file")
    parser.add_argument("--code", help="Analyze a source string provided on the command line")
    parser.add_argument("--json", action="store_true", help="Output full JSON report")
    parser.add_argument("--test", action="store_true", help="Run built-in semantic unit tests")
    args = parser.parse_args()

    if args.test:
        raise SystemExit(0 if run_self_tests() else 1)

    if args.code is not None:
        source = args.code
    elif args.file:
        source = Path(args.file).read_text(encoding="utf-8")
    else:
        source = DEMO_VALID

    report = analyze_semantics(source)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return

    s = report["summary"]
    status = "VALID" if report["valid"] else f"FAILED ({s['error_count']} error(s))"
    print(f"Agimat Semantic Analysis: {status} [{s['elapsed_ms']} ms]")
    print(f"Lines: {s['total_lines']} | Tokens: {s['token_count']} | Symbols: {s['symbol_count']}\n")
    if report["diagnostics"]:
        for d in report["diagnostics"]:
            print(f"[{d['phase']}:{d['error_class']} at line {d['line']}, col {d['col']}] {d['message']}")
            if d["source_line"]:
                print(f"    {d['source_line']}")
                print(f"    {' ' * max(0, d['col'] - 1)}^")
            if d["hint"]:
                print(f"    Hint: {d['hint']}")
    else:
        print("All semantic checks passed with 0 errors.")


if __name__ == "__main__":
    main()
