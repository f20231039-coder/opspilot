"""Week 0 hello-world: a two-node LangGraph calling the "small" model, traced in Langfuse.

    uv run python scripts/hello_graph.py
"""

import uuid
from typing import TypedDict

from dotenv import load_dotenv
from langgraph.graph import END, START, StateGraph

from opspilot.common.config import get_settings
from opspilot.common.llm import get_chat_model, quota_guard
from opspilot.common.tracing import trace_config, tracing_enabled


class State(TypedDict):
    question: str
    answer: str


def ask(state: State) -> dict:
    return {"answer": get_chat_model("small").invoke(state["question"]).text}


def shout(state: State) -> dict:
    return {"answer": str(state["answer"]).strip().upper()}


def main() -> None:
    load_dotenv()
    graph = StateGraph(State)
    graph.add_node("ask", ask)
    graph.add_node("shout", shout)
    graph.add_edge(START, "ask")
    graph.add_edge("ask", "shout")
    graph.add_edge("shout", END)
    run_id = f"hello-{uuid.uuid4().hex[:8]}"
    config = trace_config(tenant_id="setup", run_id=run_id, user_id="developer")
    with quota_guard(get_settings().models.small):
        out = graph.compile().invoke({"question": "In five words: what is OpsPilot?", "answer": ""}, config)
    print(out["answer"])
    if tracing_enabled():
        from langfuse import get_client

        get_client().flush()
        print(f"trace sent to Langfuse (session {run_id})")


if __name__ == "__main__":
    main()
