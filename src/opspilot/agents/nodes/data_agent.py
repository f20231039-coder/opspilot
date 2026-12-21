"""Data agent: read the schema, write one SELECT (small model), run it; on rejection the strong model
rewrites it with the reason, up to settings.agents.sql_retries times."""

import asyncio
import json

from pydantic import BaseModel, Field

from opspilot.agents.nodes.tools import (
    ToolException,
    ToolUnavailable,
    call_tool,
    find_tool,
    finding,
)
from opspilot.agents.prompts import load_prompt
from opspilot.agents.state import RunState
from opspilot.security.spotlight import SPOTLIGHT_RULE, spotlight

SCHEMA, SELECT = "company-data.describe_schema", "company-data.run_select"


class SqlDraft(BaseModel):
    sql: str = Field(description="One SQLite SELECT over the listed tables.")
    reason: str = Field(description="One line: what the query answers.")


def make_data_agent(registry, small, strong, settings):
    system = load_prompt("data_agent") + "\n" + SPOTLIGHT_RULE

    async def data_agent(state: RunState) -> dict:
        ctx = state["tenant_ctx"]
        try:
            schema = await call_tool(find_tool(registry, ctx, "data", SCHEMA), {})
            run_select = find_tool(registry, ctx, "data", SELECT)
        except (ToolException, ToolUnavailable) as exc:
            return {"findings": {**state.get("findings", {}), "data": finding(SELECT, None, error=str(exc))}}
        base = (f"Request:\n{spotlight(state['question'], source='request')}\n\n"
                f"Schema:\n{spotlight(json.dumps(schema, ensure_ascii=False), source=SCHEMA)}")
        draft: SqlDraft = await asyncio.to_thread(  # a sync call here would stall every other request on the loop
            small.with_structured_output(SqlDraft).invoke, [("system", system), ("human", base)])
        for attempt in range(settings.agents.sql_retries + 1):
            try:
                rows = await call_tool(run_select, {"sql": draft.sql})
                return {"findings": {**state.get("findings", {}), "data": finding(SELECT, rows) | {"sql": draft.sql}}}
            except ToolException as exc:
                error = str(exc)
                if attempt == settings.agents.sql_retries:
                    break
                retry = (f"{base}\n\nYour previous query was rejected.\nQuery:\n{spotlight(draft.sql, source='previous_sql')}"
                         f"\nReason:\n{spotlight(error, source=SELECT)}\nWrite a corrected query.")
                draft = await asyncio.to_thread(
                    strong.with_structured_output(SqlDraft).invoke, [("system", system), ("human", retry)])
        return {"findings": {**state.get("findings", {}), "data": finding(SELECT, None, error=error) | {"sql": draft.sql}}}

    return data_agent
