"""Render mkdocstrings `::: path` stubs into Markdown from the source's docstrings.

The v2 docs' API reference pages are mkdocstrings directives (`::: pydantic.config`) that the docs
build expands from docstrings; the checkout only has the directives. This renders them the same way,
by static analysis (griffe, no imports) of the source at the pinned tag: one heading per public
object with its signature and docstring, so the pages carry text instead of a placeholder.
"""

import re
from collections.abc import Iterable
from pathlib import Path

import griffe

_DIRECTIVE = re.compile(r"^:::\s*([\w.]+)\s*$")
_OPTION = re.compile(r"^\s+\S")
_MEMBER = re.compile(r"^\s+-\s*([\w.]+)\s*$")


class ApiRenderer:
    """Loads objects by dotted path from `search_paths` (source roots, site-packages)."""

    def __init__(self, search_paths: Iterable[Path]) -> None:
        self.loader = griffe.GriffeLoader(search_paths=[str(p) for p in search_paths], allow_inspection=False)

    def find(self, path: str) -> griffe.Object | None:
        package = path.split(".", 1)[0]
        try:
            module = self.loader.modules_collection[package] if package in self.loader.modules_collection \
                else self.loader.load(package)
            obj = module if path == package else module[path.split(".", 1)[1]]
            return obj.final_target if obj.is_alias else obj
        except (ImportError, KeyError, griffe.AliasResolutionError, griffe.CyclicAliasError):
            return None

    def render(self, path: str, members: list[str] | None = None) -> str | None:
        obj = self.find(path)
        if obj is None:
            return None
        if obj.is_module:
            parts = [_doc(obj)] if _doc(obj) else []
            for member in _public_members(obj, members):
                parts.append(_render_object(member, level=2))
            text = "\n\n".join(p for p in parts if p)
        else:
            text = _render_object(obj, level=2, members=members)
        return text or None


def _doc(obj: griffe.Object) -> str:
    return obj.docstring.value.strip() if obj.docstring else ""


def _target(obj):
    try:
        return obj.final_target if obj.is_alias else obj
    except (griffe.AliasResolutionError, griffe.CyclicAliasError):
        return None


def _public_members(module: griffe.Object, only: list[str] | None) -> list[griffe.Object]:
    out = []
    names = only if only is not None else [n for n in module.members if not n.startswith("_")]
    for name in names:
        member = module.members.get(name)
        if member is None:
            continue
        if only is None and member.is_alias:
            exported = module.exports is not None and name in module.exports
            if not exported:
                continue  # imported from elsewhere: documented where it is defined
        target = _target(member)
        if target is not None and target.kind in (griffe.Kind.CLASS, griffe.Kind.FUNCTION, griffe.Kind.ATTRIBUTE):
            out.append(target)
    return out


def _param(p: griffe.Parameter) -> str:
    text = p.name
    if p.kind is griffe.ParameterKind.var_positional:
        text = "*" + text
    elif p.kind is griffe.ParameterKind.var_keyword:
        text = "**" + text
    if p.annotation is not None:
        text += f": {p.annotation}"
    if p.default is not None:
        text += f" = {p.default}" if p.annotation is not None else f"={p.default}"
    return text


def signature(fn: griffe.Function) -> str:
    params, keyword_marked = [], False
    for p in fn.parameters:
        if p.kind is griffe.ParameterKind.keyword_only and not keyword_marked:
            params.append("*")
            keyword_marked = True
        if p.kind is griffe.ParameterKind.var_positional:
            keyword_marked = True
        params.append(_param(p))
    returns = f" -> {fn.returns}" if fn.returns is not None else ""
    return f"def {fn.name}({', '.join(params)}){returns}"


def _render_object(obj: griffe.Object, *, level: int, members: list[str] | None = None, prefix: str = "") -> str:
    heading = "#" * level + f" {prefix}{obj.name}"
    doc = _doc(obj)
    if obj.is_function:
        return "\n\n".join(x for x in (heading, f"```python\n{signature(obj)}\n```", doc) if x)
    if obj.is_attribute:
        annotation = f": {obj.annotation}" if obj.annotation is not None else ""
        value = f" = {obj.value}" if obj.value is not None and len(str(obj.value)) <= 200 else ""
        line = f"```python\n{obj.name}{annotation}{value}\n```"
        return "\n\n".join(x for x in (heading, line, doc) if x)
    if obj.is_class:
        bases = f"({', '.join(str(b) for b in obj.bases)})" if obj.bases else ""
        parts = [heading, f"```python\nclass {obj.name}{bases}\n```", doc]
        names = members if members is not None else [n for n in obj.members if not n.startswith("_") or n == "__init__"]
        for name in names:
            member = _target(obj.members[name]) if name in obj.members else None
            if member is None or (name.startswith("_") and members is None and not _doc(member)):
                continue
            renderable = member.kind in (griffe.Kind.FUNCTION, griffe.Kind.ATTRIBUTE, griffe.Kind.CLASS)
            if renderable and (member.is_class or member.is_function or _doc(member)):
                parts.append(_render_object(member, level=min(level + 1, 6), prefix=f"{obj.name}."))
        return "\n\n".join(p for p in parts if p)
    return ""


def _directives(lines: list[str]) -> list[tuple[int, int, str, list[str] | None]]:
    """(start, end, path, members) for each `::: path` block (the directive plus its indented options)."""
    out, i = [], 0
    while i < len(lines):
        m = _DIRECTIVE.match(lines[i])
        if not m:
            i += 1
            continue
        start, path, members = i, m.group(1), None
        i += 1
        in_members = False
        while i < len(lines) and (_OPTION.match(lines[i]) or not lines[i].strip()):
            if not lines[i].strip():
                if i + 1 < len(lines) and _OPTION.match(lines[i + 1]):
                    i += 1
                    continue
                break
            stripped = lines[i].strip()
            if stripped.startswith("members:"):
                in_members, members = True, []
                if stripped.endswith("false"):
                    in_members, members = False, []
            elif in_members and (mm := _MEMBER.match(lines[i])):
                members.append(mm.group(1))
            elif not stripped.startswith("-"):
                in_members = False
            i += 1
        out.append((start, i, path, members))
    return out


def expand_page(text: str, renderer: ApiRenderer) -> str | None:
    """The page with every directive rendered. Unresolvable directives are dropped; a page that had
    directives but rendered none gives None (excluded, never indexed as a placeholder)."""
    lines = text.splitlines()
    blocks = _directives(lines)
    if not blocks:
        return text
    out, cursor, rendered = [], 0, 0
    for start, end, path, members in blocks:
        out.extend(lines[cursor:start])
        body = renderer.render(path, members)
        if body:
            out.extend(body.splitlines())
            rendered += 1
        cursor = end
    out.extend(lines[cursor:])
    return "\n".join(out).strip() + "\n" if rendered else None
