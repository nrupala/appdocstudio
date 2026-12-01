"""Go parser — a lightweight line parser in the same honesty class as
the JS parser's declaration grammar, not a full Go grammar.

The source is first cleaned by a character scanner that blanks string
literals, rune literals, raw (backtick) strings, and comments (so a
``func`` look-alike inside a string or comment can never become a
phantom declaration), while preserving comment text so the doc comment
block attached to each declaration can be recovered. A line pass over
the cleaned code then extracts:

- ``func`` declarations at package level (exported and unexported)
- methods: ``func`` declarations with a receiver, grouped under a
  ClassInfo named for the receiver type, the method name qualified as
  ``Type.Name`` in its signature surface via the class grouping
- each declaration's preceding doc comment: the contiguous ``//`` line
  block (or a single ``/* */`` block) directly above it, per Go's own
  doc-comment convention; the block above ``package`` becomes the
  module doc

What this parser does NOT handle, by design:

- function literals (``func() { ... }`` assigned to variables) — they
  are anonymous and not part of the named documented surface, the
  same exclusion the other parsers make for local items
- declarations produced by code generation (``//go:generate`` output
  is parsed as ordinary source when present as .go files; the
  generator's templates are not)
- parameter names are read best-effort from the cleaned signature
  text; grouped parameters (``a, b int``) yield one Param per name
  position the simple splitter can see

Copyright 2026 2351485 ALBERTA INC. — SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import re
from pathlib import Path

from .model import ClassInfo, FunctionInfo, ModuleInfo, Param, first_summary


# --------------------------------------------------------------------------
# Source cleaning: blank literals, keep comment text for doc recovery
# --------------------------------------------------------------------------

def _clean_lines(source: str) -> list[tuple[str, str | None]]:
    """Clean Go source line by line: returns (code, comment) per line, with string/rune/raw-string literals blanked out of code and the line's comment text (without the // or /* */ frame) returned separately, or None when the line carries no comment."""
    out: list[tuple[str, str | None]] = []
    state = "code"  # code | block | raw
    block_parts: list[str] = []
    for raw_line in source.split("\n"):
        code: list[str] = []
        comment: str | None = None
        i, n = 0, len(raw_line)
        while i < n:
            if state == "block":
                j = raw_line.find("*/", i)
                if j < 0:
                    block_parts.append(raw_line[i:])
                    i = n
                    continue
                block_parts.append(raw_line[i:j])
                comment = "\n".join(
                    line.strip().lstrip("*").strip()
                    for line in "\n".join(block_parts).splitlines()).strip() or None
                block_parts = []
                state = "code"
                i = j + 2
                continue
            if state == "raw":
                j = raw_line.find("`", i)
                if j < 0:
                    i = n
                    continue
                state = "code"
                i = j + 1
                code.append(" ")
                continue
            if raw_line.startswith("//", i):
                comment = raw_line[i + 2:].strip()
                break  # the rest of the line is a comment either way
            if raw_line.startswith("/*", i):
                state = "block"
                block_parts = []
                i += 2
                continue
            ch = raw_line[i]
            if ch in "\"'":
                quote = ch
                j = i + 1
                while j < n:
                    if raw_line[j] == "\\":
                        j += 2
                        continue
                    if raw_line[j] == quote:
                        j += 1
                        break
                    j += 1
                code.append(" ")
                i = j
                continue
            if ch == "`":
                state = "raw"
                i += 1
                continue
            code.append(ch)
            i += 1
        out.append(("".join(code), comment))
    return out


# --------------------------------------------------------------------------
# Declaration pass over the cleaned lines
# --------------------------------------------------------------------------

_FUNC_RE = re.compile(r"^func\s+(?:\(([^)]*)\)\s+)?([A-Za-z_]\w*)\s*[(<\[]")
_PACKAGE_RE = re.compile(r"^package\s+([A-Za-z_]\w*)")


def _receiver_type(receiver: str) -> str:
    """Reduce a Go receiver clause (e.g. 'g *Greeter' or 'l List[T]') to the bare receiver type name: last token, pointer and generic arguments stripped, package qualifier dropped."""
    parts = receiver.split()
    token = parts[-1] if parts else ""
    token = token.lstrip("*")
    token = re.sub(r"\[.*\]$", "", token)
    return token.split(".")[-1]


def _split_params(inner: str) -> list[str]:
    """Split a parameter-list body on top-level commas, tracking (), [] and {} nesting so composite types do not split."""
    groups: list[str] = []
    depth = 0
    current: list[str] = []
    for ch in inner:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            groups.append("".join(current))
            current = []
        else:
            current.append(ch)
    if current:
        groups.append("".join(current))
    return groups


def _params_from(lines: list[str], start: int, code: str,
                 open_idx: int) -> tuple[list[Param], str | None]:
    """Scan a balanced (...) group starting at open_idx of the given cleaned line (continuing across lines when needed) and return its parameters plus the result-type text that follows it."""
    if open_idx < 0:
        return [], None
    text = code[open_idx:]
    end = None
    for extra in range(13):
        depth = 0
        for pos, ch in enumerate(text):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    end = pos
                    break
        if end is not None or start + extra + 1 >= len(lines):
            break
        text += " " + lines[start + extra + 1]
    if end is None:
        return [], None
    inner = text[1:end]
    tail = text[end + 1:]
    params: list[Param] = []
    for group in _split_params(inner):
        group = group.strip()
        if not group:
            continue
        tokens = group.split(None, 1)
        params.append(Param(name=tokens[0],
                            type=tokens[1].strip() if len(tokens) > 1 else None))
    returns = None
    tail = tail.split("{", 1)[0].strip()
    if tail:
        returns = tail
    return params, returns


def parse_go(source: str, rel_path: str) -> ModuleInfo:
    """Parse Go source text into a ModuleInfo: package-level functions, methods grouped under ClassInfo entries named for their receiver type, and the module doc taken from the comment block above the package clause."""
    mod = ModuleInfo(path=rel_path, language="go", lines=source.count("\n") + 1)
    cleaned = _clean_lines(source)
    codes = [code for code, _ in cleaned]
    classes: dict[str, ClassInfo] = {}
    depth = 0
    pending_doc: list[str] = []
    for idx, (code, comment) in enumerate(cleaned):
        line_no = idx + 1
        stripped = code.strip()
        if not stripped:
            if comment is not None:
                pending_doc.append(comment)
            else:
                pending_doc = []
            continue
        doc_text = "\n".join(pending_doc).strip() or None
        pending_doc = []
        if _PACKAGE_RE.match(stripped):
            if doc_text:
                mod.doc = doc_text
                mod.summary = first_summary(doc_text)
            depth += code.count("{") - code.count("}")
            continue
        match = _FUNC_RE.match(stripped)
        if match and depth == 0:
            receiver, name = match.group(1), match.group(2)
            # locate the parameter list on the full cleaned line: after
            # the receiver group when present, else the first '('
            if receiver is not None:
                recv_end = code.find(")", code.find("("))
                open_idx = code.find("(", recv_end + 1)
            else:
                open_idx = code.find("(")
            params, returns = _params_from(codes, idx, code, open_idx)
            fn = FunctionInfo(
                name=name, params=params, returns=returns, doc=doc_text,
                summary=first_summary(doc_text),
                kind="method" if receiver is not None else "function",
                exported=name[:1].isupper(), line=line_no)
            if receiver is not None:
                type_name = _receiver_type(receiver)
                cls = classes.get(type_name)
                if cls is None:
                    cls = ClassInfo(name=type_name, kind="class", line=line_no)
                    classes[type_name] = cls
                cls.methods.append(fn)
            else:
                mod.functions.append(fn)
        depth += code.count("{") - code.count("}")
    mod.classes = list(classes.values())
    return mod


def parse_go_file(path: Path, root: Path) -> ModuleInfo:
    """Read a Go file (undecodable bytes replaced) and parse it, recording its path relative to the project root."""
    source = path.read_text(encoding="utf-8", errors="replace")
    return parse_go(source, str(path.relative_to(root)))
