"use strict";

const examples = {
  conditional: `int score = 5;
if score > 3 then {
    show "Passed";
} else {
    show "Try again";
}`,
  agent: `model MistralBase = open("mistralai/Mistral-7B-Instruct-v0.3");
agent ResearchAssistant {
    bind MistralBase;
    persona "Academic Peer Reviewer";
    retain (sliding_window=10);
}
dispatch task to [ResearchAssistant] strategy=consensus;`,
  loop: `for i = 0; i < 3; i = i + 1 {
    show i;
}
while attempts < 3 and not done {
    attempts = attempts + 1;
}`,
  blank: "",
};

const byId = (id) => document.getElementById(id);
const editor = byId("source-code");
const lineNumbers = byId("line-numbers");
const status = byId("status-message");
const rows = byId("token-rows");
const jsonView = byId("json-view");
const tableView = byId("table-view");
const analyzeButton = byId("analyze-button");
const copyButton = byId("copy-json");
let latestTokens = null;

function updateLineNumbers() {
  const lines = editor.value.split("\n").length;
  lineNumbers.textContent = Array.from({ length: lines }, (_, i) => i + 1).join("\n");
}

function setStatus(message, kind = "") {
  status.textContent = message;
  status.className = `status-line ${kind}`;
}

function tokenStyle(type) {
  if (["KEYWORD", "RESERVED", "LOGICAL"].includes(type)) return "keyword";
  if (type === "IDENTIFIER") return "identifier";
  if (["ARITHMETIC", "ASSIGN", "REL_SINGLE", "REL_DOUBLE"].includes(type)) return "operator";
  if (type === "NOISE") return "noise";
  if (["BOOLEAN_LITERAL", "INTEGER_LITERAL", "FLOAT_LITERAL", "DURATION_LITERAL", "STRING"].includes(type)) return "literal";
  return "punctuation";
}

function renderTokens(tokens) {
  rows.replaceChildren();
  const fragment = document.createDocumentFragment();

  if (tokens.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 5;
    td.className = "empty-state";
    td.textContent = "No tokens found. Comments, whitespace, and noise words may have been discarded.";
    tr.append(td);
    rows.append(tr);
  } else {
    tokens.forEach((token, i) => {
      const tr = document.createElement("tr");
      const index = document.createElement("td");
      index.textContent = String(i + 1);

      const lexemeCell = document.createElement("td");
      const code = document.createElement("code");
      code.textContent = token.lexeme;
      lexemeCell.append(code);

      const typeCell = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = `token-type type-${tokenStyle(token.type)}`;
      badge.textContent = token.type;
      typeCell.append(badge);

      const lineCell = document.createElement("td");
      lineCell.textContent = String(token.line);
      const colCell = document.createElement("td");
      colCell.textContent = String(token.col);

      tr.append(index, lexemeCell, typeCell, lineCell, colCell);
      fragment.append(tr);
    });
    rows.append(fragment);
  }

  byId("token-count").textContent = String(tokens.length);
  jsonView.textContent = JSON.stringify(tokens, null, 2);
  copyButton.disabled = false;
}

function clearResults(message = "Ready to analyze your code.") {
  latestTokens = null;
  byId("token-count").textContent = "—";
  copyButton.disabled = true;
  jsonView.textContent = "";
  rows.replaceChildren();
  const tr = document.createElement("tr");
  const td = document.createElement("td");
  td.colSpan = 5;
  td.className = "empty-state";
  td.textContent = "Your tokens will appear here after analysis.";
  tr.append(td);
  rows.append(tr);
  setStatus(message);
}

async function analyze(event) {
  if (event) event.preventDefault();
  if (!editor.value.trim()) {
    clearResults();
    setStatus("Enter some Agimat code before analyzing.", "error");
    editor.focus();
    return;
  }

  analyzeButton.disabled = true;
  analyzeButton.textContent = "Analyzing…";
  setStatus("Analyzing source code…");
  try {
    const response = await fetch("/tokenize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: editor.value, include_noise: byId("include-noise").checked }),
    });
    const data = await response.json();
    if (!response.ok) {
      clearResults();
      setStatus(data.error || "Lexical analysis failed.", "error");
      return;
    }
    latestTokens = data.tokens;
    renderTokens(latestTokens);
    setStatus(`Analysis complete: ${latestTokens.length} token${latestTokens.length === 1 ? "" : "s"} recognized.`, "ok");
  } catch (error) {
    clearResults();
    setStatus("Cannot reach Flask. Start your server, then try again.", "error");
    console.error(error);
  } finally {
    analyzeButton.disabled = false;
    analyzeButton.innerHTML = 'Analyze code <span aria-hidden="true">↗</span>';
  }
}

function selectResultView(view) {
  const isTable = view === "table";
  tableView.hidden = !isTable;
  jsonView.hidden = isTable;
  byId("table-tab").classList.toggle("active", isTable);
  byId("json-tab").classList.toggle("active", !isTable);
  byId("table-tab").setAttribute("aria-pressed", String(isTable));
  byId("json-tab").setAttribute("aria-pressed", String(!isTable));
}

byId("analyze-form").addEventListener("submit", analyze);
byId("example-select").addEventListener("change", (event) => {
  editor.value = examples[event.target.value] ?? "";
  updateLineNumbers();
  clearResults("Example loaded. Click Analyze code to tokenize it.");
});
byId("clear-code").addEventListener("click", () => {
  editor.value = "";
  byId("example-select").value = "blank";
  updateLineNumbers();
  clearResults();
  editor.focus();
});
editor.addEventListener("input", updateLineNumbers);
editor.addEventListener("scroll", () => { lineNumbers.scrollTop = editor.scrollTop; });
editor.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    if (!analyzeButton.disabled) analyze();
  }
  if (event.key === "Tab") {
    event.preventDefault();
    const { selectionStart: start, selectionEnd: end } = editor;
    editor.setRangeText("    ", start, end, "end");
    updateLineNumbers();
  }
});
byId("table-tab").addEventListener("click", () => selectResultView("table"));
byId("json-tab").addEventListener("click", () => selectResultView("json"));
copyButton.addEventListener("click", async () => {
  if (latestTokens === null) return;
  try {
    await navigator.clipboard.writeText(JSON.stringify(latestTokens, null, 2));
    setStatus("JSON tokens copied to clipboard.", "ok");
  } catch {
    setStatus("Clipboard access was blocked. Use the JSON tab to copy manually.", "error");
  }
});

editor.value = examples.conditional;
updateLineNumbers();
selectResultView("table");
