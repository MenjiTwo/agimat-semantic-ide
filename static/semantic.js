"use strict";

/* ==================== Workspace Sample Files (2 Valid + 5 Error Scenarios) ==================== */
const PRESET_DEFS = [
  {
    id: "valid_pipeline",
    filename: "01_valid_pipeline.agimat",
    description: "Valid #1 — Full LLM, agent, schema & guard pipeline (0 errors)",
    code: `// Sample 1 (VALID) — Full Agimat LLM, Schema, Agent & Guard Pipeline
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
    persona "Logic and Citation Verifier";
}

string prompt = "Extract user name and age.";
list retrievedDocs = ["paper1.pdf", "paper2.pdf"];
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
float bonus = score + 0.5;
if bonus > 4.0 and not false then {
    for doc in retrievedDocs {
        show "Grounded source: " + doc;
    }
}`,
  },
  {
    id: "valid_loops_io",
    filename: "02_valid_loops_and_io.agimat",
    description: "Valid #2 — Control flow, loops, grounding & I/O (0 errors)",
    code: `// Sample 2 (VALID) — Control Flow, Loops, Grounding & I/O
model FastModel = open("mistralai/Mistral-7B-Instruct-v0.3", temp=0.4);

agent TutorAgent {
    bind FastModel;
    persona "Concise Computer Science Tutor";
    equip QuizTool;
    retain (sliding_window=8, max_tokens=2048);
}

string topic = "Compilers";
read topic;
list notes = ["lexer.md", "parser.md", "semantic.md"];
ground with notes;

int attempts = 0;
bool passed = false;
while attempts < 3 and not passed {
    attempts = attempts + 1;
    if attempts == 1 {
        show "Attempt 1: reviewing " + topic;
    } else if attempts == 2 {
        string hint = infer using TutorAgent, "Give a brief study tip";
        show hint;
    } else {
        passed = true;
    }
}

int sum = 0;
for int i = 1; i <= 5; i = i + 1 {
    sum = sum + i;
}
show "Total score: " + sum;`,
  },
  {
    id: "invalid_token_parser",
    filename: "03_invalid_token_to_parser.agimat",
    description: "Error #1 — Invalid lexical tokens reaching the parser",
    code: `// Sample 3 (ERROR) — Invalid Lexical Tokens Reaching the Parser
// Open the TOKENS tab to inspect each INVALID token handed from Lexer -> Parser!

// 1. Invalid numeric identifier -> Lexer emits INVALID('9lives') -> Parser rejects it
int 9lives = 1;

// Valid declaration survives via panic-mode recovery:
bool ready = true;

// 2. Standalone '!' -> Lexer emits INVALID('!') -> Parser rejects condition & recovers to '{'
if !ready {
    show "Waiting for readiness";
}

// 3. Unrecognized character '@' -> Lexer emits INVALID('@') -> Parser rejects & synchronizes
int price = 100 @ 5;

// 4. Unterminated string -> Lexer emits INVALID('"missing quote;') -> Parser rejects initializer
string greeting = "missing quote;

// 5. Unrecognized character '$' at statement start -> Parser rejects INVALID('$')
$badStmt = 42;

// Valid statement after recovery still passes all checks:
show ready;`,
  },
  {
    id: "syntax_errors",
    filename: "04_syntax_errors.agimat",
    description: "Error #2 — Pure syntax & EBNF grammar errors",
    code: `// Sample 4 (ERROR) — Syntax & EBNF Grammar Errors (Per-Line Line:Col Reporting)

// 1. Missing semicolon ';' after variable declaration
int score = 10

// 2. Missing variable identifier after type keyword
int = 25;

// 3. Unexpected operator '*' inside binary expression
int total = 5 + * 2;

// 4. Missing opening brace '{' in 'if' block
if score > 5 show "High score";

// 5. Orphan 'else' block without matching 'if'
else {
    show "Orphan branch";
}

// 6. Missing ':' between schema field name and type (recovers to next field)
schema BrokenCard {
    name string,
    age: int
}

// 7. Unclosed parenthesis '(' in expression
show (score + 1;

// 8. Missing target agent list in 'dispatch' statement
string job = "Audit";
dispatch job;`,
  },
  {
    id: "semantic_showcase",
    filename: "05_semantic_all_classes.agimat",
    description: "Error #3 — All 7 semantic error classes",
    code: `// Sample 5 (ERROR) — All 7 Semantic Error Classes per Line
model MistralBase = open("mistralai/Mistral-7B-Instruct-v0.3", temp=0.2);

schema UserCard {
    name: string,
    age: int
}

agent ResearchAssistant {
    bind MistralBase;
    persona "Academic Peer Reviewer";
    retain (sliding_window=10, summary_buffer=true);
}

// 1. TypeMismatchError: assigning string to int
int count = "not a number";

// 2. RedeclarationError: duplicate variable in same scope
int count = 5;

// 3. DomainBindingError & TypeMismatchError inside agent
agent BrokenAgent {
    bind count;
    persona 404;
}

// 4. SchemaValidationError: undeclared schema target
UserCard card = infer(MistralBase, "Extract profile") as schema UnknownSchema;

// 5. InvalidMemberAccessError: field does not exist on UserCard
show card.email;

// 6. TypeMismatchError: duration compared against raw int (missing ms/s)
string output = infer(MistralBase, "Summarize");
guard output {
    assert latency < 1200;
}

// 7. InvalidContextError: 'assert' outside guard block
assert true;

// 8. UndeclaredIdentifierError & empty agent list in dispatch
dispatch taskName to [] strategy=consensus;`,
  },
  {
    id: "type_errors",
    filename: "06_type_and_duration_errors.agimat",
    description: "Error #4 — Type rules, coercions & duration literals",
    code: `// Sample 6 (ERROR) — Type System & Duration Literal Checks
int a = 10;
float b = a + 2.5;          // Valid: int widens to float
int badAssign = 3.14;       // Error: float cannot narrow to int
int badMod = 5.5 % 2;       // Error: '%' requires (int, int)
int divZero = a / 0;        // Error: division by literal zero
bool badLogic = a and true; // Error: strict bool required
if 123 {                    // Error: condition must be bool
    show "Invalid condition";
}
string reply = "done";
guard reply {
    assert latency < 2s;    // Valid: duration < duration
    assert latency < 2000;  // Error: duration vs int (missing ms/s)
}`,
  },
  {
    id: "scope_and_domain_errors",
    filename: "07_scope_and_agent_errors.agimat",
    description: "Error #5 — Scoping, shadowing & LLM/agent bindings",
    code: `// Sample 7 (ERROR) — Lexical Scoping, Shadowing & Domain Binding Checks
model TooHot = open("mistral-7b", temp=3.5); // Error: temp outside [0.0, 2.0]

int x = x;                  // Error: self-referential initializer
int total = 10;
int total = 20;             // Error: duplicate in GLOBAL scope

if total > 5 {
    int localMsg = 1;
    int TooHot = 99;        // Error: cannot shadow declared MODEL
    show localMsg;
}
show localMsg;              // Error: localMsg out of scope

schema Node {
    next: Node              // Error: cyclic schema definition
}

agent UnboundAgent {
    persona "No model bound";
    retain (sliding_window=0, unknown_opt=true);
}

string out = infer(UnboundAgent, "Hi"); // Error: agent has no bound model
bind TooHot;                // Error: 'bind' outside agent block
dispatch 123 to [TooHot] strategy=99;   // Errors: task, agent, strategy`,
  },
  {
    id: "blank",
    filename: "untitled.agimat",
    description: "Empty Agimat scratchpad",
    code: "",
  },
];

const FILES = new Map(
  PRESET_DEFS.map((p) => [
    p.id,
    {
      id: p.id,
      filename: p.filename,
      description: p.description,
      defaultCode: p.code,
      code: p.code,
      dirty: false,
      errorCount: null,
    },
  ])
);

/* ==================== VS Code Dark+ / Light+ Token Sets ==================== */
const CONTROL_SET = new Set(["if", "else", "for", "while", "in", "dispatch", "guard", "assert"]);
const KEYWORD_SET = new Set([
  "model", "agent", "schema",
  "int", "float", "string", "bool", "list",
  "true", "false", "not", "and", "or",
]);
const FUNC_SET = new Set([
  "infer", "open", "show", "read",
  "bind", "persona", "equip", "retain", "as", "ground", "strategy",
  "contains_no_pii", "latency",
]);
const NOISE_SET = new Set(["to", "using", "with", "then"]);

const ERROR_CIRCLE_SVG =
  '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35">' +
  '<circle cx="8" cy="8" r="5.8"/>' +
  '<path d="M5.7 5.7l4.6 4.6M10.3 5.7l-4.6 4.6" stroke-linecap="round"/>' +
  "</svg>";

const WARN_TRIANGLE_SVG =
  '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round">' +
  '<path d="M8 2.4L14 13H2L8 2.4z"/>' +
  '<path d="M8 6.4v3M8 11.1h.01" stroke-linecap="round"/>' +
  "</svg>";

const SYMBOL_GLYPH = {
  MODEL: "M",
  SCHEMA: "S",
  AGENT: "A",
  VAR: "v",
  FIELD: "f",
};

const byId = (id) => document.getElementById(id);

/* ==================== DOM References ==================== */
const workbench = byId("vscode-workbench");
const editor = byId("sem-source-code");
const gutter = byId("ide-gutter");
const highlightEl = byId("ide-highlight");
const overviewRuler = byId("overview-ruler");

const explorerFileList = byId("explorer-file-list");
const outlineList = byId("outline-list");
const editorTabsEl = byId("editor-tabs");
const breadcrumbFile = byId("breadcrumb-file");
const breadcrumbSymSep = byId("breadcrumb-sym-sep");
const breadcrumbSym = byId("breadcrumb-sym");

const analyzeBtn = byId("sem-analyze-btn");
const clearBtn = byId("sem-clear-btn");
const errorLensBtn = byId("error-lens-btn");
const newFileBtn = byId("new-file-btn");
const resetFileBtn = byId("reset-file-btn");

const toggleSidebarBtn = byId("toggle-sidebar-btn");
const toggleInspectorBtn = byId("toggle-inspector-btn");
const closeInspectorBtn = byId("close-inspector-btn");
const themeToggle = byId("theme-toggle");

const activityProblemsBadge = byId("activity-problems-badge");
const tabProblemsCount = byId("tab-problems-count");
const tabTokensCount = byId("tab-tokens-count");
const tabSymbolsCount = byId("tab-symbols-count");
const kpiTime = byId("kpi-time");

const phaseCountAll = byId("phase-count-all");
const phaseCountLexical = byId("phase-count-lexical");
const phaseCountSyntax = byId("phase-count-syntax");
const phaseCountSemantic = byId("phase-count-semantic");

const problemSearch = byId("problem-search");
const problemsList = byId("problems-list");
const tokenStreamRows = byId("token-stream-rows");
const tokensSummary = byId("tokens-summary");
const lineReportRows = byId("line-report-rows");
const linesSummary = byId("lines-summary");
const symbolRows = byId("symbol-rows");
const symbolsSummary = byId("symbols-summary");
const astTreeView = byId("ast-tree-view");
const astJsonView = byId("ast-json-view");
const copyJsonBtn = byId("copy-semantic-json");

const sbProblemsBtn = byId("sb-problems-btn");
const sbErrCount = byId("sb-err-count");
const sbBreakdown = byId("sb-breakdown");
const cursorPosEl = byId("cursor-pos");
const sbLensToggle = byId("sb-lens-toggle");
const sbLiveToggle = byId("sb-live-toggle");

const paletteBackdrop = byId("palette-backdrop");
const paletteInput = byId("palette-input");
const paletteList = byId("palette-list");
const commandCenterBtn = byId("command-center-btn");

/* ==================== Workbench State ==================== */
let openTabs = ["invalid_token_parser", "syntax_errors", "semantic_showcase", "valid_pipeline"];
let activeFileId = "invalid_token_parser";
let latestReport = null;
let activeView = "problems";
let activePhaseFilter = "ALL";
let activeAstMode = "tree";
let activeLine = 1;
let pulseLine = null;
let selectedProblemIdx = -1;
let liveCheckEnabled = true;
let errorLensEnabled = true;
let liveTimer = null;
let requestSeq = 0;
let paletteItems = [];
let paletteSelected = 0;

function escapeHtml(str) {
  return str
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function getActiveFile() {
  return FILES.get(activeFileId);
}

/* ==================== Syntax Highlighting (VS Code Dark+ / Light+) ==================== */
function syntaxHighlightSegment(text) {
  const pattern =
    /(\/\/.*$|\/\*.*?\*\/|"(?:\\.|[^"\\])*"|\b\d+(?:\.\d+)?(?:ms|s)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b|<=|>=|==|!=|[+\-*/%=<>])/g;
  let out = "";
  let last = 0;
  let match;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) out += escapeHtml(text.slice(last, match.index));
    const tok = match[0];
    let cls = "";
    if (tok.startsWith("//") || tok.startsWith("/*")) cls = "tok-comment";
    else if (tok.startsWith('"')) cls = "tok-string";
    else if (/^\d/.test(tok)) cls = "tok-number";
    else if (CONTROL_SET.has(tok)) cls = "tok-control";
    else if (KEYWORD_SET.has(tok)) cls = "tok-keyword";
    else if (FUNC_SET.has(tok)) cls = "tok-func";
    else if (NOISE_SET.has(tok)) cls = "tok-noise";
    else if (/^[A-Z][A-Za-z0-9_]*$/.test(tok)) cls = "tok-type";
    else if (/^[A-Za-z_]/.test(tok)) cls = "tok-var";
    else if (/^[+\-*/%=<>!]/.test(tok)) cls = "tok-op";

    out += cls ? `<span class="${cls}">${escapeHtml(tok)}</span>` : escapeHtml(tok);
    last = pattern.lastIndex;
  }
  if (last < text.length) out += escapeHtml(text.slice(last));
  return out;
}

function highlightLineWithDiagnostics(lineText, lineErrors) {
  let codeHtml = "";
  if (!lineText) {
    codeHtml = " ";
  } else if (!lineErrors || lineErrors.length === 0) {
    codeHtml = syntaxHighlightSegment(lineText);
  } else {
    const ranges = lineErrors
      .map((e) => {
        const start = Math.max(0, Math.min(lineText.length, (e.col || 1) - 1));
        const end = Math.max(start + 1, Math.min(lineText.length, (e.end_col || e.col + 1) - 1));
        return [start, end];
      })
      .sort((a, b) => a[0] - b[0]);

    const merged = [];
    for (const [s, e] of ranges) {
      if (!merged.length || s > merged[merged.length - 1][1]) merged.push([s, e]);
      else merged[merged.length - 1][1] = Math.max(merged[merged.length - 1][1], e);
    }

    let cursor = 0;
    for (const [s, e] of merged) {
      if (s > cursor) codeHtml += syntaxHighlightSegment(lineText.slice(cursor, s));
      const slice = lineText.slice(s, e);
      codeHtml += `<span class="err-squiggle">${syntaxHighlightSegment(slice || " ")}</span>`;
      cursor = e;
    }
    if (cursor < lineText.length) codeHtml += syntaxHighlightSegment(lineText.slice(cursor));
  }

  if (errorLensEnabled && lineErrors && lineErrors.length > 0) {
    const primary = lineErrors[0];
    const extra = lineErrors.length > 1 ? ` (+${lineErrors.length - 1})` : "";
    const lensText = `${primary.error_class}: ${primary.message}${extra}`;
    codeHtml += `<span class="err-lens">${escapeHtml(lensText)}</span>`;
  }

  return codeHtml;
}

function getErrorsByLine() {
  const map = new Map();
  if (!latestReport || !latestReport.diagnostics) return map;
  for (const d of latestReport.diagnostics) {
    if (!map.has(d.line)) map.set(d.line, []);
    map.get(d.line).push(d);
  }
  return map;
}

function getCursorLineCol() {
  const pos = editor.selectionStart || 0;
  const before = editor.value.slice(0, pos);
  const parts = before.split("\n");
  return { line: parts.length, col: parts[parts.length - 1].length + 1 };
}

function updateBreadcrumbSymbol() {
  if (!latestReport || !latestReport.symbols) {
    breadcrumbSymSep.hidden = true;
    breadcrumbSym.hidden = true;
    return;
  }
  const userSyms = latestReport.symbols.filter((s) => !s.builtin && s.line > 0 && s.line <= activeLine);
  if (userSyms.length === 0) {
    breadcrumbSymSep.hidden = true;
    breadcrumbSym.hidden = true;
    return;
  }
  const nearest = userSyms[userSyms.length - 1];
  breadcrumbSymSep.hidden = false;
  breadcrumbSym.hidden = false;
  breadcrumbSym.textContent = `${nearest.name} (${nearest.kind.toLowerCase()})`;
}

function updateCursorIndicator() {
  const { line, col } = getCursorLineCol();
  cursorPosEl.textContent = `Ln ${line}, Col ${col}`;
  if (line !== activeLine) {
    activeLine = line;
    renderEditorLayers();
  } else {
    renderOverviewRuler();
  }
  updateBreadcrumbSymbol();
}

function renderOverviewRuler() {
  overviewRuler.replaceChildren();
  const totalLines = Math.max(1, editor.value.split("\n").length);
  const errMap = getErrorsByLine();
  const frag = document.createDocumentFragment();

  const cursorMark = document.createElement("div");
  cursorMark.className = "ruler-cursor";
  cursorMark.style.top = `${((activeLine - 0.5) / totalLines) * 100}%`;
  frag.append(cursorMark);

  for (const [ln, errs] of errMap.entries()) {
    const mark = document.createElement("div");
    mark.className = "ruler-mark";
    mark.style.top = `${((ln - 0.5) / totalLines) * 100}%`;
    mark.title = `Line ${ln}: ${errs[0].error_class} — ${errs[0].message}`;
    mark.addEventListener("click", () => {
      jumpToLine(ln, errs[0].col, errs[0].end_col);
    });
    frag.append(mark);
  }
  overviewRuler.append(frag);
}

function renderEditorLayers() {
  const lines = editor.value.split("\n");
  const errMap = getErrorsByLine();

  const gutterParts = [];
  const codeParts = [];

  for (let i = 0; i < lines.length; i++) {
    const ln = i + 1;
    const errs = errMap.get(ln) || [];
    const hasErr = errs.length > 0;
    const isActive = ln === activeLine;
    const isPulsed = ln === pulseLine;

    const tip = hasErr
      ? escapeHtml(errs.map((e) => `[${e.error_class}] ${e.message}`).join(" | "))
      : `Line ${ln}`;

    gutterParts.push(
      `<div class="gutter-row${hasErr ? " has-error" : ""}${isActive ? " active-line" : ""}" data-line="${ln}" title="${tip}">` +
      `<span class="gutter-glyph">${hasErr ? ERROR_CIRCLE_SVG : ""}</span>` +
      `<span>${ln}</span>` +
      `</div>`
    );

    const lineCls = [
      "ide-line",
      hasErr ? "error-line" : "",
      isActive ? "active-line" : "",
      isPulsed ? "pulse-line" : "",
    ]
      .filter(Boolean)
      .join(" ");

    codeParts.push(
      `<div class="${lineCls}" data-line="${ln}">${highlightLineWithDiagnostics(lines[i], errs)}</div>`
    );
  }

  gutter.innerHTML = gutterParts.join("");
  highlightEl.innerHTML = codeParts.join("");
  renderOverviewRuler();
  syncScroll();
}

function syncScroll() {
  highlightEl.scrollTop = editor.scrollTop;
  highlightEl.scrollLeft = editor.scrollLeft;
  gutter.scrollTop = editor.scrollTop;
}

function jumpToLine(lineNum, colStart = 1, colEnd = null) {
  const lines = editor.value.split("\n");
  const clamped = Math.max(1, Math.min(lines.length, lineNum));
  let offset = 0;
  for (let i = 0; i < clamped - 1; i++) offset += lines[i].length + 1;
  const lineLen = lines[clamped - 1].length;
  const startOffset = offset + Math.max(0, Math.min(lineLen, colStart - 1));
  const endOffset = colEnd
    ? offset + Math.max(startOffset - offset, Math.min(lineLen, colEnd - 1))
    : startOffset;

  editor.focus();
  editor.setSelectionRange(startOffset, endOffset);
  editor.scrollTop = Math.max(0, (clamped - 7) * 20);
  activeLine = clamped;
  pulseLine = clamped;
  updateCursorIndicator();
  renderEditorLayers();
  setTimeout(() => {
    if (pulseLine === clamped) {
      pulseLine = null;
      renderEditorLayers();
    }
  }, 650);
}

/* ==================== Explorer, Tabs & Outline Rendering ==================== */
function renderExplorer() {
  explorerFileList.replaceChildren();
  const frag = document.createDocumentFragment();
  for (const file of FILES.values()) {
    const li = document.createElement("li");
    li.setAttribute("role", "treeitem");

    const btn = document.createElement("button");
    btn.type = "button";
    const isActive = file.id === activeFileId;
    const hasErr = typeof file.errorCount === "number" && file.errorCount > 0;
    btn.className = `tree-file-btn${isActive ? " active" : ""}${hasErr ? " has-errors" : ""}`;
    btn.title = `examples/${file.filename} — ${file.description}`;

    const glyph = document.createElement("span");
    glyph.className = "file-glyph";
    glyph.textContent = "A";

    const name = document.createElement("span");
    name.className = "tree-file-name";
    name.textContent = file.filename;

    btn.append(glyph, name);

    if (file.dirty) {
      const m = document.createElement("span");
      m.className = "tree-file-dirty";
      m.textContent = "M";
      m.title = "Modified";
      btn.append(m);
    }

    if (hasErr) {
      const count = document.createElement("span");
      count.className = "tree-file-meta";
      count.textContent = String(file.errorCount);
      btn.append(count);
    } else if (file.errorCount === 0 && file.code.trim()) {
      const ok = document.createElement("span");
      ok.className = "tree-file-ok";
      ok.textContent = "✓";
      ok.title = "0 errors";
      btn.append(ok);
    }

    btn.addEventListener("click", () => openFile(file.id));
    li.append(btn);
    frag.append(li);
  }
  explorerFileList.append(frag);
}

function renderEditorTabs() {
  editorTabsEl.replaceChildren();
  const frag = document.createDocumentFragment();

  for (const fileId of openTabs) {
    const file = FILES.get(fileId);
    if (!file) continue;
    const isActive = fileId === activeFileId;
    const hasErr = typeof file.errorCount === "number" && file.errorCount > 0;

    const tab = document.createElement("div");
    tab.className = `editor-tab${isActive ? " active" : ""}${hasErr ? " has-errors" : ""}`;
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-selected", String(isActive));
    tab.tabIndex = 0;

    const glyph = document.createElement("span");
    glyph.className = "file-glyph";
    glyph.textContent = "A";

    const name = document.createElement("span");
    name.className = "tab-name";
    name.textContent = file.filename;

    tab.append(glyph, name);

    if (hasErr) {
      const ec = document.createElement("span");
      ec.className = "tab-err-count";
      ec.textContent = String(file.errorCount);
      tab.append(ec);
    }

    if (file.dirty) {
      const dot = document.createElement("span");
      dot.className = "tab-dirty-dot";
      dot.title = "Unsaved changes";
      tab.append(dot);
    }

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "tab-close";
    closeBtn.title = `Close ${file.filename}`;
    closeBtn.setAttribute("aria-label", `Close ${file.filename}`);
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      closeTab(fileId);
    });
    tab.append(closeBtn);

    tab.addEventListener("click", () => openFile(fileId));
    tab.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openFile(fileId);
      }
    });
    frag.append(tab);
  }

  editorTabsEl.append(frag);
  const current = getActiveFile();
  breadcrumbFile.textContent = current.filename;
  document.title = `${current.filename} — Agimat Semantic Analyzer`;
}

function renderOutline() {
  outlineList.replaceChildren();
  if (!latestReport || !latestReport.symbols) {
    outlineList.innerHTML = '<li class="outline-empty">No symbols found.</li>';
    return;
  }
  const userSyms = latestReport.symbols.filter((s) => !s.builtin);
  if (userSyms.length === 0) {
    outlineList.innerHTML = '<li class="outline-empty">No user declarations.</li>';
    return;
  }

  const frag = document.createDocumentFragment();
  for (const s of userSyms) {
    const li = document.createElement("li");
    li.setAttribute("role", "treeitem");

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `outline-item-btn${s.scope_level > 0 ? " nested" : ""}`;
    btn.title = `${s.kind} ${s.name}: ${s.type} (${s.scope}, Ln ${s.line})`;

    const icon = document.createElement("span");
    icon.className = `sym-icon ${s.kind}`;
    icon.textContent = SYMBOL_GLYPH[s.kind] || "•";

    const name = document.createElement("span");
    name.className = "outline-name";
    name.textContent = s.name;

    const typ = document.createElement("span");
    typ.className = "outline-type";
    typ.textContent = s.type;

    btn.append(icon, name, typ);
    if (s.line > 0) {
      btn.addEventListener("click", () => jumpToLine(s.line, s.col));
    }
    li.append(btn);
    frag.append(li);
  }
  outlineList.append(frag);
}

function openFile(fileId) {
  if (!FILES.has(fileId)) return;
  // Persist current buffer before switching
  const prev = getActiveFile();
  if (prev) prev.code = editor.value;

  if (!openTabs.includes(fileId)) openTabs.push(fileId);
  activeFileId = fileId;

  const next = getActiveFile();
  editor.value = next.code;
  activeLine = 1;
  selectedProblemIdx = -1;
  editor.scrollTop = 0;
  editor.scrollLeft = 0;

  renderExplorer();
  renderEditorTabs();
  updateCursorIndicator();
  runAnalysis();
}

function closeTab(fileId) {
  const idx = openTabs.indexOf(fileId);
  if (idx === -1) return;
  openTabs.splice(idx, 1);
  if (openTabs.length === 0) {
    openTabs = ["blank"];
    openFile("blank");
    return;
  }
  if (activeFileId === fileId) {
    const fallback = openTabs[Math.max(0, idx - 1)];
    openFile(fallback);
  } else {
    renderEditorTabs();
  }
}

/* ==================== Inspector Views Rendering ==================== */
function renderSummary(report) {
  const s = report.summary;
  const active = getActiveFile();
  active.errorCount = s.error_count;

  kpiTime.textContent = `${s.elapsed_ms} ms`;

  tabProblemsCount.textContent = String(s.error_count);
  tabProblemsCount.className = `vscode-badge${s.error_count > 0 ? " has-errors" : ""}`;

  const invToks = s.invalid_token_count || 0;
  tabTokensCount.textContent = invToks > 0 ? `${invToks} INVALID` : String(s.token_count);
  tabTokensCount.className = `vscode-badge${invToks > 0 ? " has-errors" : ""}`;

  tabSymbolsCount.textContent = String(s.symbol_count);

  phaseCountAll.textContent = String(s.error_count);
  phaseCountLexical.textContent = String(s.lexical_errors);
  phaseCountSyntax.textContent = String(s.syntax_errors);
  phaseCountSemantic.textContent = String(s.semantic_errors);

  activityProblemsBadge.hidden = s.error_count === 0;
  activityProblemsBadge.textContent = String(s.error_count);
  activityProblemsBadge.className = `activity-badge${s.error_count > 0 ? " has-errors" : ""}`;

  sbErrCount.textContent = String(s.error_count);
  sbBreakdown.textContent = report.valid
    ? `0 errors · ${s.token_count} tokens · ${s.symbol_count} symbols (${s.elapsed_ms} ms)`
    : `${s.lexical_errors} lexical · ${s.syntax_errors} syntax · ${s.semantic_errors} semantic (${s.elapsed_ms} ms)`;

  renderExplorer();
  renderEditorTabs();
  renderOutline();
  updateBreadcrumbSymbol();
}

function renderProblems() {
  problemsList.replaceChildren();
  if (!latestReport) return;

  const query = (problemSearch.value || "").trim().toLowerCase();
  const all = latestReport.diagnostics;
  const filtered = all.filter((d) => {
    if (activePhaseFilter !== "ALL" && d.phase !== activePhaseFilter) return false;
    if (!query) return true;
    return (
      String(d.line).includes(query) ||
      `ln ${d.line}`.includes(query) ||
      `l${d.line}`.includes(query) ||
      d.error_class.toLowerCase().includes(query) ||
      d.message.toLowerCase().includes(query) ||
      (d.source_line && d.source_line.toLowerCase().includes(query))
    );
  });

  if (all.length === 0) {
    const clean = document.createElement("div");
    clean.className = "problems-clean";
    clean.innerHTML =
      `<strong>No problems have been detected in the workspace.</strong>` +
      `<p>All lexical, syntax, lexical-scope, type, and LLM/agent binding checks passed.</p>`;
    problemsList.append(clean);
    return;
  }

  if (filtered.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-msg";
    empty.textContent = "No problems match the current filter criteria.";
    problemsList.append(empty);
    return;
  }

  const frag = document.createDocumentFragment();
  const active = getActiveFile();

  // VS Code grouped file header
  const groupRow = document.createElement("div");
  groupRow.className = "problems-file-group";
  groupRow.innerHTML =
    `<span>▾</span>` +
    `<span class="file-glyph">A</span>` +
    `<span>${escapeHtml(active.filename)}</span>` +
    `<span class="file-path-muted">examples</span>` +
    `<span class="vscode-badge has-errors">${filtered.length}</span>`;
  frag.append(groupRow);

  filtered.forEach((d, idx) => {
    const item = document.createElement("article");
    item.className = `problem-item phase-${d.phase}${idx === selectedProblemIdx ? " selected" : ""}`;
    item.tabIndex = 0;
    item.dataset.line = String(d.line);

    const main = document.createElement("div");
    main.className = "problem-main";

    const icon = document.createElement("span");
    icon.className = "problem-icon";
    icon.innerHTML = d.phase === "Syntax" ? WARN_TRIANGLE_SVG : ERROR_CIRCLE_SVG;

    const body = document.createElement("div");
    body.className = "problem-body";

    const phaseTag = document.createElement("span");
    phaseTag.className = `problem-phase-tag ${d.phase}`;
    phaseTag.textContent = d.phase;

    const msg = document.createElement("span");
    msg.className = "problem-msg";
    msg.textContent = d.message;

    const tag = document.createElement("span");
    tag.className = "problem-code-tag";
    tag.textContent = d.error_class;

    const loc = document.createElement("span");
    loc.className = "problem-loc";
    loc.textContent = `[Ln ${d.line}, Col ${d.col}]`;

    body.append(phaseTag, msg, tag, loc);
    main.append(icon, body);
    item.append(main);

    if (d.source_line) {
      const pre = document.createElement("pre");
      pre.className = "problem-snippet";
      const pad = " ".repeat(Math.max(0, d.col - 1));
      const spanLen = Math.max(1, (d.end_col || d.col + 1) - d.col);
      const caret = "^" + "~".repeat(Math.max(0, Math.min(spanLen - 1, 24)));
      pre.innerHTML = `${escapeHtml(d.source_line)}\n<span class="problem-caret">${pad}${caret}</span>`;
      item.append(pre);
    }

    if (d.hint) {
      const hint = document.createElement("p");
      hint.className = "problem-hint";
      const lbl = document.createElement("strong");
      lbl.textContent = "Quick Fix: ";
      hint.append(lbl, document.createTextNode(d.hint));
      item.append(hint);
    }

    const activate = () => {
      selectedProblemIdx = idx;
      problemsList.querySelectorAll(".problem-item.selected").forEach((el) => el.classList.remove("selected"));
      item.classList.add("selected");
      jumpToLine(d.line, d.col, d.end_col);
    };

    item.addEventListener("click", activate);
    item.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        activate();
      }
    });
    frag.append(item);
  });

  problemsList.append(frag);
}

function renderTokens() {
  tokenStreamRows.replaceChildren();
  if (!latestReport) return;

  const allTokens = latestReport.tokens || [];
  const invalidOnly = byId("filter-invalid-tokens").checked;
  const shown = invalidOnly ? allTokens.filter((t) => t.invalid || t.type === "INVALID") : allTokens;
  const invCount = allTokens.filter((t) => t.invalid || t.type === "INVALID").length;
  tokensSummary.textContent =
    invCount > 0 ? `${allTokens.length} tokens · ${invCount} INVALID` : `${allTokens.length} tokens · 0 INVALID`;

  if (shown.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 5;
    td.className = "empty-msg";
    td.textContent = invalidOnly ? "No INVALID tokens emitted by the lexical analyzer." : "No tokens.";
    tr.append(td);
    tokenStreamRows.append(tr);
    return;
  }

  // Index parser InvalidTokenError messages by line:col so each INVALID token shows exact parser response
  const parserRejectByPos = new Map();
  for (const d of latestReport.diagnostics || []) {
    if (d.phase === "Syntax" && d.error_class === "InvalidTokenError") {
      parserRejectByPos.set(`${d.line}:${d.col}`, d.message);
    }
  }

  const frag = document.createDocumentFragment();
  for (const t of shown) {
    const isInv = t.invalid || t.type === "INVALID";
    const tr = document.createElement("tr");
    if (isInv) tr.className = "row-error";

    const tdIdx = document.createElement("td");
    tdIdx.className = "td-mono";
    tdIdx.textContent = String(t.index);

    const tdType = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = `tok-type-tag ${t.type}`;
    badge.textContent = t.type;
    tdType.append(badge);

    const tdLex = document.createElement("td");
    tdLex.className = "td-src";
    tdLex.textContent = t.lexeme;
    tdLex.title = t.lexeme;

    const tdPos = document.createElement("td");
    tdPos.className = "td-mono";
    tdPos.textContent = `${t.line}:${t.col}`;

    const tdHandoff = document.createElement("td");
    if (isInv) {
      const msg = parserRejectByPos.get(`${t.line}:${t.col}`);
      const span = document.createElement("span");
      span.className = "tok-handoff-err";
      span.textContent = msg || "Emitted as INVALID -> rejected by parser via panic-mode recovery";
      tdHandoff.append(span);
    } else {
      const span = document.createElement("span");
      span.className = "tok-handoff-ok";
      span.textContent = "Passed to parser";
      tdHandoff.append(span);
    }

    tr.append(tdIdx, tdType, tdLex, tdPos, tdHandoff);
    tr.addEventListener("click", () => jumpToLine(t.line, t.col, t.col + Math.max(1, t.lexeme.length)));
    frag.append(tr);
  }
  tokenStreamRows.append(frag);
}

function renderLineReport() {
  lineReportRows.replaceChildren();
  if (!latestReport) return;

  const errorsOnly = byId("filter-errors-only").checked;
  const items = latestReport.line_report.filter((r) => (errorsOnly ? r.status === "error" : r.status !== "blank"));
  linesSummary.textContent = `${items.length} line${items.length === 1 ? "" : "s"}`;

  if (items.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 4;
    td.className = "empty-msg";
    td.textContent = errorsOnly ? "No erroneous lines detected." : "Active editor is empty.";
    tr.append(td);
    lineReportRows.append(tr);
    return;
  }

  const frag = document.createDocumentFragment();
  for (const row of items) {
    const tr = document.createElement("tr");
    if (row.status === "error") tr.className = "row-error";

    const tdLn = document.createElement("td");
    tdLn.className = "td-mono";
    tdLn.textContent = String(row.line);

    const tdSt = document.createElement("td");
    const lbl = document.createElement("span");
    lbl.className = `st-label ${row.status}`;
    lbl.textContent = row.status === "error" ? `ERR(${row.errors.length})` : row.status === "comment" ? "//" : "OK";
    tdSt.append(lbl);

    const tdSrc = document.createElement("td");
    tdSrc.className = "td-src";
    tdSrc.textContent = row.code.trim();
    tdSrc.title = row.code;

    const tdInfo = document.createElement("td");
    if (row.errors.length > 0) {
      for (const e of row.errors) {
        const div = document.createElement("div");
        div.className = "audit-err";
        const b = document.createElement("strong");
        b.textContent = `[${e.phase}] ${e.error_class} @${e.col}: `;
        div.append(b, document.createTextNode(e.message));
        tdInfo.append(div);
      }
    } else if (row.notes.length > 0) {
      for (const n of row.notes) {
        const div = document.createElement("div");
        div.className = "audit-note";
        div.textContent = n;
        tdInfo.append(div);
      }
    } else {
      const div = document.createElement("div");
      div.className = "audit-note";
      div.textContent = row.status === "comment" ? "Comment" : "Valid";
      tdInfo.append(div);
    }

    tr.append(tdLn, tdSt, tdSrc, tdInfo);
    tr.addEventListener("click", () => {
      const firstErr = row.errors[0];
      jumpToLine(row.line, firstErr ? firstErr.col : 1, firstErr ? firstErr.end_col : null);
    });
    frag.append(tr);
  }
  lineReportRows.append(frag);
}

function renderSymbols() {
  symbolRows.replaceChildren();
  if (!latestReport) return;

  const includeBuiltins = byId("show-builtins").checked;
  const syms = latestReport.symbols.filter((s) => includeBuiltins || !s.builtin);
  symbolsSummary.textContent = `${syms.length} symbol${syms.length === 1 ? "" : "s"}`;

  if (syms.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 6;
    td.className = "empty-msg";
    td.textContent = "No user-declared symbols.";
    tr.append(td);
    symbolRows.append(tr);
    return;
  }

  const frag = document.createDocumentFragment();
  for (const s of syms) {
    const tr = document.createElement("tr");

    const tdName = document.createElement("td");
    tdName.className = "sym-name-cell";
    tdName.textContent = s.name;

    const tdKind = document.createElement("td");
    const kind = document.createElement("span");
    kind.className = `kind-label ${s.kind}`;
    kind.textContent = s.kind;
    tdKind.append(kind);

    const tdType = document.createElement("td");
    tdType.className = "td-mono";
    tdType.textContent = s.bound_model ? `${s.type} → ${s.bound_model}` : s.type;

    const tdScope = document.createElement("td");
    tdScope.textContent = s.scope;

    const tdState = document.createElement("td");
    tdState.textContent = s.binding_state;

    const tdPos = document.createElement("td");
    tdPos.className = "td-mono";
    tdPos.textContent = s.builtin ? "built-in" : `${s.line}:${s.col}`;

    tr.append(tdName, tdKind, tdType, tdScope, tdState, tdPos);
    if (!s.builtin && s.line > 0) {
      tr.addEventListener("click", () => jumpToLine(s.line, s.col));
    }
    frag.append(tr);
  }
  symbolRows.append(frag);
}

function buildAstDom(node, depth = 0) {
  const wrap = document.createElement("div");
  wrap.className = "ast-node";

  const bits = [];
  if (node.name) bits.push(node.name);
  if (node.op) bits.push(`"${node.op}"`);
  if (node.value !== undefined) bits.push(String(node.value));
  if (node.kind) bits.push(node.kind);
  if (node.target && typeof node.target === "string") bits.push(node.target);
  if (node.member) bits.push(`.${node.member}`);
  if (node.as_schema) bits.push(`as schema ${node.as_schema}`);
  if (node.var_name) bits.push(`for ${node.var_name}`);

  const children = [];
  for (const [k, v] of Object.entries(node)) {
    if (
      [
        "node", "line", "col", "inferred_type", "lit_type", "name", "op",
        "value", "kind", "member", "as_schema", "var_name", "declared_type",
        "resolved_scope", "type_name",
      ].includes(k)
    ) {
      continue;
    }
    if (Array.isArray(v)) {
      for (const item of v) {
        if (item && typeof item === "object" && item.node) children.push(item);
      }
    } else if (v && typeof v === "object" && v.node) {
      children.push(v);
    }
  }

  const fillRow = (el) => {
    const kSpan = document.createElement("span");
    kSpan.className = "ast-kind";
    kSpan.textContent = node.node;
    el.append(kSpan);

    if (bits.length) {
      const mSpan = document.createElement("span");
      mSpan.className = "ast-meta";
      mSpan.textContent = bits.join(" ");
      el.append(mSpan);
    }

    if (node.inferred_type) {
      const tSpan = document.createElement("span");
      tSpan.className = `ast-type${node.inferred_type === "<error>" ? " is-err" : ""}`;
      tSpan.textContent = `: ${node.inferred_type}`;
      el.append(tSpan);
    }

    if (node.line) {
      const lSpan = document.createElement("span");
      lSpan.className = "ast-ln";
      lSpan.textContent = `L${node.line}`;
      el.append(lSpan);
    }
  };

  if (children.length === 0) {
    const leaf = document.createElement("div");
    leaf.className = "ast-leaf";
    fillRow(leaf);
    if (node.line) {
      leaf.addEventListener("click", () => jumpToLine(node.line, node.col || 1));
    }
    wrap.append(leaf);
    return wrap;
  }

  const details = document.createElement("details");
  details.open = depth < 2;
  const summary = document.createElement("summary");
  summary.className = "ast-summary";
  fillRow(summary);
  details.append(summary);

  for (const child of children) details.append(buildAstDom(child, depth + 1));
  wrap.append(details);
  return wrap;
}

function renderAst() {
  if (!latestReport) return;
  astTreeView.replaceChildren();
  const root = document.createElement("div");
  root.className = "ast-root";
  root.append(buildAstDom(latestReport.ast, 0));
  astTreeView.append(root);

  astJsonView.textContent = JSON.stringify(latestReport, null, 2);
  astTreeView.hidden = activeAstMode !== "tree";
  astJsonView.hidden = activeAstMode !== "json";
}

function renderAllViews() {
  renderEditorLayers();
  if (!latestReport) return;
  renderSummary(latestReport);
  renderProblems();
  renderTokens();
  renderLineReport();
  renderSymbols();
  renderAst();
}

/* ==================== Backend Analysis Request ==================== */
async function runAnalysis() {
  const code = editor.value;
  const active = getActiveFile();
  active.code = code;

  if (!code.trim()) {
    latestReport = null;
    active.errorCount = 0;
    kpiTime.textContent = "—";
    tabProblemsCount.textContent = "0";
    tabProblemsCount.className = "vscode-badge";
    tabTokensCount.textContent = "0";
    tabTokensCount.className = "vscode-badge";
    tabSymbolsCount.textContent = "0";
    phaseCountAll.textContent = "0";
    phaseCountLexical.textContent = "0";
    phaseCountSyntax.textContent = "0";
    phaseCountSemantic.textContent = "0";
    activityProblemsBadge.hidden = true;
    sbErrCount.textContent = "0";
    sbBreakdown.textContent = "Ready — write Agimat code to analyze";
    problemsList.innerHTML = '<div class="empty-msg">Write or open an Agimat file to inspect per-line diagnostics.</div>';
    tokenStreamRows.replaceChildren();
    tokensSummary.textContent = "0 tokens";
    lineReportRows.replaceChildren();
    symbolRows.replaceChildren();
    astTreeView.replaceChildren();
    astJsonView.textContent = "";
    renderExplorer();
    renderEditorTabs();
    renderOutline();
    renderEditorLayers();
    updateBreadcrumbSymbol();
    return;
  }

  const seq = ++requestSeq;
  analyzeBtn.disabled = true;
  try {
    const res = await fetch("/semantic/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    const data = await res.json();
    if (seq !== requestSeq) return;
    if (!res.ok) {
      sbBreakdown.textContent = data.error || "Analysis failed";
      return;
    }
    latestReport = data;
    renderAllViews();
  } catch (err) {
    if (seq !== requestSeq) return;
    sbBreakdown.textContent = "Server unreachable";
    console.error(err);
  } finally {
    if (seq === requestSeq) analyzeBtn.disabled = false;
  }
}

function scheduleLiveAnalysis() {
  renderEditorLayers();
  if (!liveCheckEnabled) return;
  clearTimeout(liveTimer);
  liveTimer = setTimeout(runAnalysis, 220);
}

/* ==================== Workbench Layout, Views & Menus ==================== */
function setInspectorView(viewName) {
  if (workbench.classList.contains("inspector-hidden")) {
    toggleInspector(true);
  }
  activeView = viewName;
  document.querySelectorAll(".panel-tab").forEach((tab) => {
    const isAct = tab.dataset.view === viewName;
    tab.classList.toggle("active", isAct);
    tab.setAttribute("aria-selected", String(isAct));
  });
  ["problems", "tokens", "lines", "symbols", "ast"].forEach((v) => {
    byId(`view-${v}`).hidden = v !== viewName;
  });
}

function toggleSidebar(forceOpen = null) {
  const isNarrow = window.innerWidth <= 1020;
  if (isNarrow) {
    const open = forceOpen !== null ? forceOpen : !workbench.classList.contains("sidebar-force-open");
    workbench.classList.toggle("sidebar-force-open", open);
    toggleSidebarBtn.classList.toggle("active", open);
    toggleSidebarBtn.setAttribute("aria-pressed", String(open));
    byId("act-explorer").classList.toggle("active", open);
    return;
  }
  const hidden = forceOpen !== null ? !forceOpen : !workbench.classList.contains("sidebar-hidden");
  workbench.classList.toggle("sidebar-hidden", hidden);
  toggleSidebarBtn.classList.toggle("active", !hidden);
  toggleSidebarBtn.setAttribute("aria-pressed", String(!hidden));
  byId("act-explorer").classList.toggle("active", !hidden);
}

function toggleInspector(forceOpen = null) {
  const hidden = forceOpen !== null ? !forceOpen : !workbench.classList.contains("inspector-hidden");
  workbench.classList.toggle("inspector-hidden", hidden);
  toggleInspectorBtn.classList.toggle("active", !hidden);
  toggleInspectorBtn.setAttribute("aria-pressed", String(!hidden));
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const nextLabel = theme === "dark-modern" ? "Color Theme: Light Modern" : "Color Theme: Dark Modern";
  byId("menu-theme-text").textContent = nextLabel;
  byId("settings-theme-text").textContent = nextLabel;
  try {
    localStorage.setItem("agimat-vscode-theme", theme);
  } catch {}
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark-modern" ? "light-modern" : "dark-modern";
  applyTheme(next);
}

function toggleErrorLens() {
  errorLensEnabled = !errorLensEnabled;
  errorLensBtn.classList.toggle("active", errorLensEnabled);
  errorLensBtn.setAttribute("aria-pressed", String(errorLensEnabled));
  sbLensToggle.textContent = `Error Lens: ${errorLensEnabled ? "On" : "Off"}`;
  byId("settings-lens-text").textContent = `Error Lens: ${errorLensEnabled ? "Enabled" : "Disabled"}`;
  renderEditorLayers();
}

function toggleLiveCheck() {
  liveCheckEnabled = !liveCheckEnabled;
  sbLiveToggle.textContent = `Live: ${liveCheckEnabled ? "On" : "Off"}`;
  byId("menu-live-text").textContent = liveCheckEnabled ? "Disable Live Check" : "Enable Live Check";
  byId("settings-live-text").textContent = `Live Check: ${liveCheckEnabled ? "Enabled" : "Disabled"}`;
  if (liveCheckEnabled) runAnalysis();
}

function jumpToNextProblem() {
  if (!latestReport || !latestReport.diagnostics || latestReport.diagnostics.length === 0) return;
  setInspectorView("problems");
  const diags = latestReport.diagnostics;
  selectedProblemIdx = (selectedProblemIdx + 1) % diags.length;
  const target = diags[selectedProblemIdx];
  renderProblems();
  jumpToLine(target.line, target.col, target.end_col);
  const el = problemsList.querySelectorAll(".problem-item")[selectedProblemIdx];
  if (el) el.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function resetActiveFile() {
  const file = getActiveFile();
  file.code = file.defaultCode;
  file.dirty = false;
  editor.value = file.code;
  activeLine = 1;
  renderExplorer();
  renderEditorTabs();
  updateCursorIndicator();
  runAnalysis();
}

function clearActiveEditor() {
  const file = getActiveFile();
  file.code = "";
  file.dirty = file.defaultCode !== "";
  editor.value = "";
  activeLine = 1;
  updateCursorIndicator();
  runAnalysis();
  editor.focus();
}

function resetPanelLayout() {
  byId("primary-sidebar").style.width = "";
  byId("inspector-sidebar").style.width = "";
  toggleSidebar(true);
  toggleInspector(true);
}

async function copySemanticJson() {
  if (!latestReport) return;
  try {
    await navigator.clipboard.writeText(JSON.stringify(latestReport, null, 2));
    copyJsonBtn.textContent = "Copied";
    setTimeout(() => {
      copyJsonBtn.textContent = "Copy JSON";
    }, 1200);
  } catch {
    setInspectorView("ast");
    activeAstMode = "json";
    renderAst();
  }
}

/* ==================== Quick Open / Command Palette ==================== */
const PALETTE_COMMANDS = [
  { id: "run", label: "Run Semantic Analysis", desc: "Ctrl+Enter", run: () => runAnalysis() },
  { id: "theme", label: "Preferences: Toggle Color Theme (Dark Modern / Light Modern)", desc: "Theme", run: () => toggleTheme() },
  { id: "lens", label: "Error Lens: Toggle Inline Diagnostics", desc: "Editor", run: () => toggleErrorLens() },
  { id: "live", label: "Agimat: Toggle Live Semantic Analysis", desc: "Analyzer", run: () => toggleLiveCheck() },
  { id: "sidebar", label: "View: Toggle Primary Side Bar", desc: "Ctrl+B", run: () => toggleSidebar() },
  { id: "inspector", label: "View: Toggle Semantic Inspector", desc: "Ctrl+Alt+B", run: () => toggleInspector() },
  { id: "problems", label: "View: Focus Problems", desc: "Inspector", run: () => setInspectorView("problems") },
  { id: "tokens", label: "View: Show Token Stream (Lexer -> Parser)", desc: "Inspector", run: () => setInspectorView("tokens") },
  { id: "lines", label: "View: Show Line-by-Line Audit", desc: "Inspector", run: () => setInspectorView("lines") },
  { id: "symbols", label: "View: Show Symbol Table", desc: "Inspector", run: () => setInspectorView("symbols") },
  { id: "ast", label: "View: Show Decorated AST", desc: "Inspector", run: () => setInspectorView("ast") },
  { id: "next-err", label: "Go to Next Problem", desc: "F8", run: () => jumpToNextProblem() },
  { id: "reset", label: "File: Revert Active File to Default", desc: "File", run: () => resetActiveFile() },
  { id: "lexical", label: "Agimat: Open Lexical Analyzer (/)", desc: "Route", run: () => { window.location.href = "/"; } },
];

function openPalette(initialText = "") {
  closeAllMenus();
  paletteBackdrop.hidden = false;
  paletteInput.value = initialText;
  paletteSelected = 0;
  renderPaletteItems();
  paletteInput.focus();
  paletteInput.setSelectionRange(initialText.length, initialText.length);
}

function closePalette() {
  paletteBackdrop.hidden = true;
}

function renderPaletteItems() {
  const raw = paletteInput.value.trim();
  paletteList.replaceChildren();
  paletteItems = [];

  if (raw.startsWith(":")) {
    const match = raw.slice(1).trim().match(/^(\d+)(?::(\d+))?$/);
    const total = editor.value.split("\n").length;
    if (match) {
      const ln = Math.max(1, Math.min(total, Number(match[1])));
      const col = match[2] ? Math.max(1, Number(match[2])) : 1;
      paletteItems.push({
        label: `Go to Line ${ln}, Column ${col}`,
        desc: `of ${total} lines`,
        run: () => jumpToLine(ln, col),
      });
    } else {
      paletteItems.push({
        label: `Type a line number between 1 and ${total} (e.g. :21 or :36:6)`,
        desc: "Go to Line",
        run: () => {},
      });
    }
  } else if (raw.startsWith(">")) {
    const q = raw.slice(1).trim().toLowerCase();
    for (const cmd of PALETTE_COMMANDS) {
      if (!q || cmd.label.toLowerCase().includes(q) || cmd.desc.toLowerCase().includes(q)) {
        paletteItems.push({ label: `> ${cmd.label}`, desc: cmd.desc, run: cmd.run });
      }
    }
  } else {
    const q = raw.toLowerCase();
    for (const file of FILES.values()) {
      if (!q || file.filename.toLowerCase().includes(q) || file.description.toLowerCase().includes(q)) {
        paletteItems.push({
          label: file.filename,
          desc: `examples · ${file.description}`,
          run: () => openFile(file.id),
        });
      }
    }
    if (q) {
      for (const cmd of PALETTE_COMMANDS) {
        if (cmd.label.toLowerCase().includes(q)) {
          paletteItems.push({ label: `> ${cmd.label}`, desc: cmd.desc, run: cmd.run });
        }
      }
    }
  }

  if (paletteItems.length === 0) {
    const li = document.createElement("li");
    li.className = "empty-msg";
    li.textContent = "No matching files or commands.";
    paletteList.append(li);
    return;
  }

  paletteSelected = Math.max(0, Math.min(paletteSelected, paletteItems.length - 1));
  const frag = document.createDocumentFragment();
  paletteItems.forEach((item, idx) => {
    const li = document.createElement("li");
    li.className = `quick-open-item${idx === paletteSelected ? " active" : ""}`;
    li.setAttribute("role", "option");

    const left = document.createElement("span");
    left.className = "quick-open-label";
    left.textContent = item.label;

    const right = document.createElement("span");
    right.className = "quick-open-desc";
    right.textContent = item.desc;

    li.append(left, right);
    li.addEventListener("click", () => {
      closePalette();
      item.run();
    });
    frag.append(li);
  });
  paletteList.append(frag);
}

/* ==================== Menus & Sashes ==================== */
function closeAllMenus() {
  document.querySelectorAll(".menu-dropdown, .settings-popover").forEach((m) => {
    m.hidden = true;
  });
  document.querySelectorAll(".menu-btn, #settings-btn").forEach((b) => {
    b.classList.remove("open");
    b.setAttribute("aria-expanded", "false");
  });
}

function executeAction(action) {
  closeAllMenus();
  switch (action) {
    case "new-file": openFile("blank"); break;
    case "quick-open": openPalette(""); break;
    case "command-palette": openPalette(">"); break;
    case "goto-line": openPalette(":"); break;
    case "reset-file": resetActiveFile(); break;
    case "clear-editor": clearActiveEditor(); break;
    case "next-error": jumpToNextProblem(); break;
    case "copy-json": copySemanticJson(); break;
    case "toggle-sidebar": toggleSidebar(); break;
    case "toggle-inspector": toggleInspector(); break;
    case "view-problems": setInspectorView("problems"); break;
    case "view-tokens": setInspectorView("tokens"); break;
    case "view-lines": setInspectorView("lines"); break;
    case "view-symbols": setInspectorView("symbols"); break;
    case "view-ast": setInspectorView("ast"); break;
    case "toggle-error-lens": toggleErrorLens(); break;
    case "toggle-theme": toggleTheme(); break;
    case "toggle-live": toggleLiveCheck(); break;
    case "run-analysis": runAnalysis(); break;
    case "reset-layout": resetPanelLayout(); break;
  }
}

function initSash(sashId, targetId, direction, minW, maxW) {
  const sash = byId(sashId);
  const target = byId(targetId);
  let dragging = false;
  let startX = 0;
  let startW = 0;

  sash.addEventListener("mousedown", (e) => {
    dragging = true;
    startX = e.clientX;
    startW = target.getBoundingClientRect().width;
    sash.classList.add("dragging");
    document.body.style.cursor = "col-resize";
    e.preventDefault();
  });

  window.addEventListener("mousemove", (e) => {
    if (!dragging) return;
    const dx = e.clientX - startX;
    const raw = direction === "left" ? startW + dx : startW - dx;
    const clamped = Math.max(minW, Math.min(maxW(), raw));
    target.style.width = `${Math.round(clamped)}px`;
  });

  window.addEventListener("mouseup", () => {
    if (!dragging) return;
    dragging = false;
    sash.classList.remove("dragging");
    document.body.style.cursor = "";
  });
}

initSash("primary-sash", "primary-sidebar", "left", 160, () => 380);
initSash("secondary-sash", "inspector-sidebar", "right", 280, () => window.innerWidth * 0.65);

/* ==================== Event Bindings ==================== */
document.querySelectorAll(".menu-btn").forEach((btn) => {
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    const dropdown = byId(`menu-${btn.dataset.menu}`);
    const wasOpen = !dropdown.hidden;
    closeAllMenus();
    if (!wasOpen) {
      dropdown.hidden = false;
      btn.classList.add("open");
      btn.setAttribute("aria-expanded", "true");
    }
  });
});

byId("settings-btn").addEventListener("click", (e) => {
  e.stopPropagation();
  const pop = byId("settings-popover");
  const wasOpen = !pop.hidden;
  closeAllMenus();
  if (!wasOpen) {
    pop.hidden = false;
    byId("settings-btn").setAttribute("aria-expanded", "true");
  }
});

document.querySelectorAll("[data-action]").forEach((el) => {
  el.addEventListener("click", () => executeAction(el.dataset.action));
});

document.addEventListener("click", (e) => {
  if (!e.target.closest(".menu-item-wrap") && !e.target.closest(".settings-anchor")) {
    closeAllMenus();
  }
});

// Accordion headers
document.querySelectorAll(".accordion-header").forEach((btn) => {
  btn.addEventListener("click", () => {
    const sec = byId(btn.dataset.accordion);
    const collapsed = sec.classList.toggle("collapsed");
    btn.setAttribute("aria-expanded", String(!collapsed));
  });
});

// Activity Bar buttons
byId("act-explorer").addEventListener("click", () => toggleSidebar());
byId("act-search").addEventListener("click", () => {
  setInspectorView("problems");
  problemSearch.focus();
  problemSearch.select();
});
byId("act-problems").addEventListener("click", () => setInspectorView("problems"));
byId("act-symbols").addEventListener("click", () => setInspectorView("symbols"));
byId("act-run").addEventListener("click", () => runAnalysis());

// Titlebar & Editor actions
commandCenterBtn.addEventListener("click", () => openPalette(""));
toggleSidebarBtn.addEventListener("click", () => toggleSidebar());
toggleInspectorBtn.addEventListener("click", () => toggleInspector());
closeInspectorBtn.addEventListener("click", () => toggleInspector(false));
themeToggle.addEventListener("click", () => toggleTheme());
analyzeBtn.addEventListener("click", () => runAnalysis());
errorLensBtn.addEventListener("click", () => toggleErrorLens());
clearBtn.addEventListener("click", () => clearActiveEditor());
newFileBtn.addEventListener("click", () => openFile("blank"));
resetFileBtn.addEventListener("click", () => resetActiveFile());

// Status Bar actions
sbProblemsBtn.addEventListener("click", () => setInspectorView("problems"));
cursorPosEl.addEventListener("click", () => openPalette(":"));
sbLensToggle.addEventListener("click", () => toggleErrorLens());
sbLiveToggle.addEventListener("click", () => toggleLiveCheck());

// Inspector Tabs & Filters
document.querySelectorAll(".panel-tab").forEach((tab) => {
  tab.addEventListener("click", () => setInspectorView(tab.dataset.view));
});

problemSearch.addEventListener("input", renderProblems);

document.querySelectorAll("[data-phase]").forEach((btn) => {
  btn.addEventListener("click", () => {
    activePhaseFilter = btn.dataset.phase;
    document.querySelectorAll("[data-phase]").forEach((p) => p.classList.toggle("active", p === btn));
    renderProblems();
  });
});

document.querySelectorAll("[data-ast-mode]").forEach((btn) => {
  btn.addEventListener("click", () => {
    activeAstMode = btn.dataset.astMode;
    document.querySelectorAll("[data-ast-mode]").forEach((p) => p.classList.toggle("active", p === btn));
    renderAst();
  });
});

byId("filter-invalid-tokens").addEventListener("change", renderTokens);
byId("filter-errors-only").addEventListener("change", renderLineReport);
byId("show-builtins").addEventListener("change", renderSymbols);
copyJsonBtn.addEventListener("click", copySemanticJson);

// Editor Events
editor.addEventListener("input", () => {
  const file = getActiveFile();
  file.code = editor.value;
  file.dirty = file.code !== file.defaultCode;
  renderExplorer();
  renderEditorTabs();
  updateCursorIndicator();
  scheduleLiveAnalysis();
});
editor.addEventListener("scroll", syncScroll);
editor.addEventListener("click", updateCursorIndicator);
editor.addEventListener("keyup", updateCursorIndicator);
editor.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    runAnalysis();
    return;
  }
  if (event.key === "Tab") {
    event.preventDefault();
    const { selectionStart: start, selectionEnd: end } = editor;
    editor.setRangeText("    ", start, end, "end");
    const file = getActiveFile();
    file.code = editor.value;
    file.dirty = file.code !== file.defaultCode;
    updateCursorIndicator();
    scheduleLiveAnalysis();
  }
});

gutter.addEventListener("click", (event) => {
  const row = event.target.closest(".gutter-row");
  if (!row) return;
  const ln = Number(row.dataset.line);
  jumpToLine(ln);
  const item = problemsList.querySelector(`.problem-item[data-line="${ln}"]`);
  if (item && activeView === "problems") {
    item.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
});

// Quick Open / Command Palette Events
paletteBackdrop.addEventListener("click", (e) => {
  if (e.target === paletteBackdrop) closePalette();
});
paletteInput.addEventListener("input", () => {
  paletteSelected = 0;
  renderPaletteItems();
});
paletteInput.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    e.preventDefault();
    closePalette();
  } else if (e.key === "ArrowDown") {
    e.preventDefault();
    if (paletteItems.length) {
      paletteSelected = (paletteSelected + 1) % paletteItems.length;
      renderPaletteItems();
    }
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    if (paletteItems.length) {
      paletteSelected = (paletteSelected - 1 + paletteItems.length) % paletteItems.length;
      renderPaletteItems();
    }
  } else if (e.key === "Enter") {
    e.preventDefault();
    const chosen = paletteItems[paletteSelected];
    if (chosen) {
      closePalette();
      chosen.run();
    }
  }
});

// Global VS Code Keyboard Shortcuts
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeAllMenus();
    if (!paletteBackdrop.hidden) closePalette();
    return;
  }
  if (e.key === "F1" || ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "p")) {
    e.preventDefault();
    openPalette(">");
    return;
  }
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "p") {
    e.preventDefault();
    openPalette("");
    return;
  }
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "g") {
    e.preventDefault();
    openPalette(":");
    return;
  }
  if ((e.ctrlKey || e.metaKey) && e.altKey && e.key.toLowerCase() === "b") {
    e.preventDefault();
    toggleInspector();
    return;
  }
  if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "b") {
    e.preventDefault();
    toggleSidebar();
    return;
  }
  if (e.key === "F8") {
    e.preventDefault();
    jumpToNextProblem();
  }
});

/* ==================== Bootstrap ==================== */
try {
  const savedTheme = localStorage.getItem("agimat-vscode-theme");
  if (savedTheme === "dark-modern" || savedTheme === "light-modern") {
    applyTheme(savedTheme);
  }
} catch {}

editor.value = getActiveFile().code;
renderExplorer();
renderEditorTabs();
updateCursorIndicator();
renderEditorLayers();
runAnalysis();
