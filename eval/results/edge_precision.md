# Edge precision: tenant_a (Pydantic docs)

**Checked by an AI model, not a human.** Each sampled edge was judged against the target page's own
text in the pinned checkouts (v1.10.27, v2.14.4). An edge is *correct* when the target page
really documents or uses the API (or page) the edge's evidence talks about.

Run: `opspilot ingest --tenant tenant_a --steps fetch,parse,graph,chunk` on 2026-12-16.
Corpus: 173 documents (115 doc pages, 1 migration guide, 57 release-note docs), 2,581 chunks,
53 edges, 0 unresolved targets.

## Sample (50 of 53 edges, seed 16)

Every non-official-list edge, plus official-list edges drawn at random to make 50.

| Method | Type | In graph | Sampled | Correct | Precision |
|---|---|---|---|---|---|
| version_history | supersedes | 21 | 21 | 21 | 100% |
| version_history | removed_in | 3 | 3 | 3 | 100% |
| official_list | renamed_to / deprecated_in / removed_in | 29 | 26 | 23 | 88% |
| **Total** | | **53** | **50** | **47** | **94%** |

The three wrong edges all come from matching a method name that another class also has:
- `| json() | model_dump_json() |` → `usage/dataclasses.md`: the page says dataclasses do *not* have `.json()`.
- `| json() | model_dump_json() |` → `usage/validation_decorator.md`: this is `ValidationError.json()`.
- `| json_schema() | model_json_schema() |` → `blog/pydantic-v2-alpha.md`: called on a pydantic-core validator.

The migration guide itself is authoritative (`official_list`, confidence 1.0). Which v1 page an API
change applies to is a heuristic (the page names the old symbol in a code span, or calls the method).

## First pass, before fixes

The first build had 63 edges. The same sampling gave about **36/50 (72%)**: the 14 errors were
grouped into four causes, each confirmed against page text, then fixed test-first:

| Cause | Wrong in sample | Fix |
|---|---|---|
| Release-note docs share the "1.10" label and were scanned as pages | 3 | symbol lookup reads doc pages only |
| `dict()`/`json()` method renames matched pages that mention the `dict` type | 3 | method renames need a `.name(` call on the page |
| v1 pages moved to v2 pages that the mkdocs redirect map omits were marked removed; a `.md` snippet counted as a page | 4 | curated `page_moves` in `configs/sources.yaml`; dot-files skipped |
| "Deprecate `Field.include`" matched pages on the bare word `include` (regex, conf 0.7) | 4 | a class attribute needs its full name on the page |
