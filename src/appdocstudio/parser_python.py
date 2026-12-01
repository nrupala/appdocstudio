"""Python parser — real AST parsing via the standard-library ``ast`` module.

Copyright 2026 2351485 ALBERTA INC. — SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import ast
from pathlib import Path

from .model import ClassInfo, FunctionInfo, ModuleInfo, Param, first_summary


def _unparse(node) -> str | None:
    """Unparse an AST node back to source text; returns None for a missing node or when unparsing fails."""
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _params(args: ast.arguments) -> list[Param]:
    """Convert an ast.arguments node to Param records: positional, *args, keyword-only and **kwargs parameters with annotations, defaults, and optionality."""
    out: list[Param] = []
    positional = list(args.posonlyargs) + list(args.args)
    defaults: list = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    for arg, default in zip(positional, defaults):
        out.append(Param(
            name=arg.arg,
            type=_unparse(arg.annotation),
            default=_unparse(default),
            optional=default is not None,
        ))
    if args.vararg:
        out.append(Param(name="*" + args.vararg.arg, type=_unparse(args.vararg.annotation)))
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        out.append(Param(
            name=arg.arg,
            type=_unparse(arg.annotation),
            default=_unparse(default),
            optional=True,
        ))
    if args.kwarg:
        out.append(Param(name="**" + args.kwarg.arg, type=_unparse(args.kwarg.annotation)))
    return out


def _function(node, kind: str = "function") -> FunctionInfo:
    """Convert a function AST node to a FunctionInfo carrying its docstring and summary, parameters, return annotation, decorators, and async flag."""
    doc = ast.get_docstring(node)
    return FunctionInfo(
        name=node.name,
        params=_params(node.args),
        returns=_unparse(node.returns),
        doc=doc,
        summary=first_summary(doc),
        kind=kind,
        is_async=isinstance(node, ast.AsyncFunctionDef),
        line=getattr(node, "lineno", 0),
        decorators=[_unparse(d) for d in node.decorator_list if _unparse(d)],
    )


def _class(node: ast.ClassDef) -> ClassInfo:
    """Convert a class AST node to a ClassInfo: base classes, methods (including nested classes' methods), and annotated or assigned properties."""
    doc = ast.get_docstring(node)
    cls = ClassInfo(
        name=node.name,
        bases=[_unparse(b) for b in node.bases if _unparse(b)],
        doc=doc,
        summary=first_summary(doc),
        line=getattr(node, "lineno", 0),
    )
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            cls.methods.append(_function(item, kind="method"))
        elif isinstance(item, ast.ClassDef):
            nested = _class(item)
            nested.name = f"{node.name}.{item.name}"
            cls.methods.extend(nested.methods)
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            cls.properties.append(Param(name=item.target.id, type=_unparse(item.annotation)))
        elif isinstance(item, ast.Assign):
            for t in item.targets:
                if isinstance(t, ast.Name):
                    cls.properties.append(Param(name=t.id))
    return cls


def _imports(tree: ast.Module) -> list[str]:
    """Collect the sorted, de-duplicated module names imported anywhere in the AST."""
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.append(a.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                out.append(node.module)
    return sorted(set(out))


def parse_python(source: str, rel_path: str) -> ModuleInfo:
    """Parse Python source text into a ModuleInfo; a syntax error is recorded as the module's parse_error instead of being raised."""
    mod = ModuleInfo(path=rel_path, language="python", lines=source.count("\n") + 1)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        mod.parse_error = f"{exc.__class__.__name__}: {exc.msg} (line {exc.lineno})"
        return mod
    mod.doc = ast.get_docstring(tree)
    mod.summary = first_summary(mod.doc)
    mod.imports = _imports(tree)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn = _function(node)
            fn.exported = not fn.name.startswith("_")
            mod.functions.append(fn)
        elif isinstance(node, ast.ClassDef):
            cls = _class(node)
            cls.exported = not cls.name.startswith("_")
            mod.classes.append(cls)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    mod.variables.append(Param(name=t.id, default=_unparse(node.value)))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            mod.variables.append(Param(name=node.target.id, type=_unparse(node.annotation)))
    return mod


def parse_python_file(path: Path, root: Path) -> ModuleInfo:
    """Read a Python file (undecodable bytes replaced) and parse it, recording its path relative to the project root."""
    source = path.read_text(encoding="utf-8", errors="replace")
    return parse_python(source, str(path.relative_to(root)))
