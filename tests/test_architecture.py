"""Architecture guard: the core stays domain-agnostic (docs/ARCHITECTURE.md §2, Phase F).

Core = every module under src/opspilot except the source adapters (src/opspilot/ingest/adapters/).
"""

import ast
import re
from pathlib import Path

SRC = Path(__file__).parents[1] / "src" / "opspilot"
ADAPTERS_DIR = SRC / "ingest" / "adapters"
ADAPTER_PACKAGE = "opspilot.ingest.adapters"
# The pipeline is the one core module allowed to reach the adapter registry.
REGISTRY_USERS = {SRC / "ingest" / "pipeline.py"}
DOMAIN_WORDS = re.compile(r"(?i)\brbi\b|pydantic_docs|olist")
TENANT_PARAMS = {"tenant", "tenant_id"}


def core_modules() -> list[Path]:
    return [p for p in SRC.rglob("*.py") if ADAPTERS_DIR not in p.parents]


def adapter_imports(tree: ast.AST) -> list[str]:
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.startswith(ADAPTER_PACKAGE)]
        elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(ADAPTER_PACKAGE):
            found.append(node.module)
    return found


def domain_literals(tree: ast.AST) -> list[str]:
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and DOMAIN_WORDS.search(node.value)]


def _decorator_name(dec: ast.expr) -> str:
    target = dec.func if isinstance(dec, ast.Call) else dec
    if isinstance(target, ast.Attribute):
        return target.attr
    return target.id if isinstance(target, ast.Name) else ""


def tools_taking_tenant(tree: ast.AST) -> list[str]:
    """Functions decorated as tools (@tool, @mcp.tool(), ...) whose arguments include a tenant id."""
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and any(
                _decorator_name(d) == "tool" for d in node.decorator_list):
            params = {a.arg for a in node.args.args + node.args.kwonlyargs}
            if params & TENANT_PARAMS:
                bad.append(node.name)
    return bad


def parse(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


# ---------- the guards ----------

def test_core_never_imports_an_adapter_except_through_the_registry():
    offenders = {}
    for path in core_modules():
        imports = adapter_imports(parse(path))
        allowed = path in REGISTRY_USERS and set(imports) <= {ADAPTER_PACKAGE}
        if imports and not allowed:
            offenders[str(path.relative_to(SRC))] = imports
    assert offenders == {}


def test_core_has_no_domain_names_in_string_literals():
    offenders = {str(p.relative_to(SRC)): hits for p in core_modules() if (hits := domain_literals(parse(p)))}
    assert offenders == {}


def test_tools_never_take_a_tenant_id_from_their_arguments():
    offenders = {str(p.relative_to(SRC)): bad for p in SRC.rglob("*.py") if (bad := tools_taking_tenant(parse(p)))}
    assert offenders == {}


def test_guards_cover_the_core_packages():
    rel = {str(p.relative_to(SRC)).replace("\\", "/") for p in core_modules()}
    assert {"common/contracts.py", "ingest/pipeline.py", "knowledge/version_graph/graph.py",
            "ingest/chunk/section_chunker.py", "tenancy/context.py", "mcp_servers/knowledge_server.py",
            "agents/subgraphs/knowledge.py"} <= rel
    assert not any(r.startswith("ingest/adapters/") for r in rel)


# ---------- the scanners catch what they claim to (so a green guard means something) ----------

def test_scanners_flag_bad_code():
    bad = ast.parse('''
from opspilot.ingest.adapters.rbi_slice.ids import rbi_doc_id
import opspilot.ingest.adapters.rbi_slice.crawler
SOURCE = "RBI"

@mcp.tool()
def ask(question: str, tenant_id: str): ...

@tool
async def lookup(tenant: str): ...
''')
    assert adapter_imports(bad) == ["opspilot.ingest.adapters.rbi_slice.ids",
                                    "opspilot.ingest.adapters.rbi_slice.crawler"]
    assert domain_literals(bad) == ["RBI"]
    assert tools_taking_tenant(bad) == ["ask", "lookup"]


def test_scanners_pass_clean_code():
    good = ast.parse('''
from opspilot.ingest.adapters import ADAPTERS
LABEL = "rbiological"  # not the word rbi

@mcp.tool()
def ask(question: str): ...
''')
    assert adapter_imports(good) == ["opspilot.ingest.adapters"]
    assert domain_literals(good) == []
    assert tools_taking_tenant(good) == []
