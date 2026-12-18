"""Tool pinning: an admin approves a tool's exact name, description and schema; any change disables it.

Guards against a server silently changing what a tool says it does (a "rug pull"): the tool stays
hidden until an admin approves the new version.
"""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

from langchain_core.tools import BaseTool

from opspilot.tenancy.context import TenantContext


def _schema(tool: BaseTool) -> dict:
    schema = tool.args_schema
    if isinstance(schema, dict):
        return schema
    return schema.model_json_schema() if schema is not None else {}


def pin_hash(tool: BaseTool) -> str:
    payload = tool.name + "\n" + (tool.description or "") + "\n" + json.dumps(_schema(tool), sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class PinStore:
    def __init__(self, path: Path, *, audit: Callable[[dict], None] | None = None) -> None:
        self.path = Path(path)
        self.audit = audit or (lambda event: None)
        self._pins: dict[str, str] = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def approve(self, tool: BaseTool, *, by: TenantContext) -> None:
        if by.role != "admin":
            raise PermissionError("only an admin can approve a tool")
        self._pins[tool.name] = pin_hash(tool)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._pins, indent=2, sort_keys=True), encoding="utf-8")
        self.audit({"event": "tool_pinned", "tool": tool.name, "by": by.user_id})

    def check(self, tool: BaseTool) -> bool:
        pinned = self._pins.get(tool.name)
        if pinned is None:
            return False  # never approved: hidden
        if pinned != pin_hash(tool):
            self.audit({"event": "tool_pin_mismatch", "tool": tool.name})
            return False
        return True
