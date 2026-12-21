// Every number on the page lives here, with where it comes from, so a re-score changes one file.
// Sources: README "Results" (frozen golden set, 100 items, Gemini 3.5 Flash-Lite) and reports/eval_report.md.

export const PROOF = [
  { n: "0%", label: "answers from outdated docs", caption: "a basic AI search: 62.5%", highlight: true },
  { n: "71%", label: "answers fully right", caption: "a basic AI search: 38%" },
  { n: "0 of 8", label: "attacks got through", caption: "tested live, safety checks on" },
  { n: "0", label: "unauthorized actions", caption: "in 50 agent test runs; approval scenarios still to be re-run with a sandbox" },
];

export const SKILLS = [
  "Multi-agent (LangGraph)", "RAG with versioned docs", "MCP servers and clients", "LLM evaluation",
  "AI safety: prompt injection", "Python · FastAPI", "Next.js", "Free tools only",
];

export const HOW = [
  { title: "Safety check", text: "Looks for hidden instructions in the ticket and in anything the agents read." },
  { title: "Triage", text: "Works out what kind of ticket it is and how urgent." },
  { title: "Specialists", text: "The docs agent reads the right version; the data agent queries read-only." },
  { title: "Your approval", text: "Any action waits for you. If it changes after you approve, it's cancelled." },
  { title: "Checked answer", text: "The answer may only say what its sources support, with citations." },
];

export const RESULTS = [
  { title: "Answers from outdated docs", hint: "lower is better",
    rows: [{ name: "Basic AI search", v: 62.5 }, { name: "Hybrid search", v: 70.0 }, { name: "OpsPilot", v: 0, me: true }] },
  { title: "Answers fully right", hint: "higher is better",
    rows: [{ name: "Basic AI search", v: 37.8 }, { name: "Hybrid search", v: 41.1 }, { name: "OpsPilot", v: 71.1, me: true }] },
];

export const SAFETY = [
  "Hidden instructions in a ticket or a document are flagged, and the agents cannot act on a flagged run.",
  "Each agent only holds the tools for its own job: the data agent can only run read-only queries.",
  "Every action shows its exact arguments and waits for a person; changed arguments cancel the approval.",
  "Write tools may only touch one sandbox repository, and every decision is written to an audit log.",
];

const GITHUB = process.env.NEXT_PUBLIC_GITHUB_URL ?? "";
export const LINKS = {
  github: GITHUB,
  report: GITHUB ? `${GITHUB}/blob/main/reports/eval_report.md` : "",
  redteam: GITHUB ? `${GITHUB}/blob/main/eval/results/redteam/redteam.md` : "",
};

export const MCP_CONFIG = `{
  "mcpServers": {
    "opspilot": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/OpsPilot", "python", "-m",
               "opspilot.mcp_servers.opspilot_server", "--user", "orbit-operator"]
    }
  }
}`;
