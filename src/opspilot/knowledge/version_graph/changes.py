"""API changes between versions (renames, removals, deprecations) and a symbol index over them."""

from typing import Literal

from pydantic import BaseModel

from opspilot.knowledge.version_graph.calendar import _version_key


class ApiChange(BaseModel):
    tenant: str
    old_symbol: str
    new_symbol: str | None
    change: Literal["renamed", "removed", "deprecated", "behaviour"]
    version: str
    evidence: str
    source_doc: str


def _matches(query: str, symbol: str | None) -> bool:
    """Exact, or one is a dotted suffix of the other ('pydantic.validator' ~ 'validator')."""
    if not symbol:
        return False
    return query == symbol or symbol.endswith(f".{query}") or query.endswith(f".{symbol}")


class ChangeIndex:
    def __init__(self, changes: list[ApiChange]) -> None:
        self._changes = list(changes)

    def lookup(self, symbol: str) -> list[ApiChange]:
        symbol = symbol.strip().strip("`").removesuffix("()")
        return [c for c in self._changes if _matches(symbol, c.old_symbol) or _matches(symbol, c.new_symbol)]

    def all(self) -> list[ApiChange]:
        return list(self._changes)

    def since(self, version: str) -> list[ApiChange]:
        floor = _version_key(version)
        return [c for c in self._changes if _version_key(c.version) >= floor]
