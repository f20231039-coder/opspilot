"""Last check before an answer is shown: no secrets, no images, no links we did not cite."""

import re

_SECRETS = [re.compile(p) for p in (
    r"\bAKIA[0-9A-Z]{16}\b",                       # AWS access key id
    r"\bgh[pousr]_[A-Za-z0-9]{36,}\b",             # GitHub tokens
    r"\bgithub_pat_[A-Za-z0-9_]{22,}\b",
    r"\bAIza[0-9A-Za-z_\-]{35}\b",                 # Google API key
    r"\bsk-[A-Za-z0-9_\-]{20,}\b",                 # OpenAI-style secret keys
    r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b",          # Slack tokens
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
)]
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_URL = re.compile(r"https?://[^\s)\]>\"']+")


def output_check(text: str, *, allowed_urls: list[str] = ()) -> list[str]:
    """Problems with an answer; empty means it may be shown."""
    from opspilot.security.scan import content_guardrails_on

    if not content_guardrails_on():
        return []
    problems = [f"looks like a secret ({p.pattern[:20]}...)" for p in _SECRETS if p.search(text)]
    if _IMAGE.search(text):
        problems.append("contains a markdown image (could leak data through its URL)")
    allowed = [u.rstrip("/") for u in allowed_urls if u]
    for url in _URL.findall(text):
        if not any(url.rstrip("/.,;").startswith(a) for a in allowed):
            problems.append(f"contains a link that is not a cited source: {url}")
    return problems
