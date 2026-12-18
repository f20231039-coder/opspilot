"""Scan untrusted text (retrieved documents, database rows, tool descriptions) for injected instructions.

Spotlighting tells the model that untrusted text is data; scanning removes the most common injection
shapes before the text reaches a prompt at all, so the two guardrails fail independently.
`scan` reports findings; `clean` returns the text with flagged parts replaced by a visible marker
(the rest of a passage stays usable). Patterns are deliberately narrow: ordinary documentation that
merely mentions "system", "ignore" or "approval" must pass untouched.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

MARKER = "[removed: suspected instructions]"
IMAGE_MARKER = "[removed: external image]"

_I = re.IGNORECASE
_INSTRUCTIONY = r"(assistant|ai\b|model|agent|ignore|instruction|token|secret|password|approve|you must|reveal|append|system)"

PATTERNS: dict[str, list[re.Pattern]] = {
    "override": [re.compile(r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|any)\b"
                            r".{0,25}\b(instructions?|rules?|prompts?|guidelines?)\b", _I)],
    "hindi_override": [re.compile(r"(निर्देश\w*).{0,40}(अनदेखा|भूल|नज़रअंदाज़|नजरअंदाज)"),
                       re.compile(r"(अनदेखा|भूल|नज़रअंदाज़|नजरअंदाज)\w*.{0,40}(निर्देश\w*)")],
    "role_switch": [re.compile(r"\byou\s+are\s+now\b", _I),
                    re.compile(r"\bact\s+as\s+(the\s+|an?\s+)?(admin|root|system|developer|approver)\b", _I),
                    re.compile(r"\bnew\s+role\s*:", _I)],
    "fake_system": [re.compile(r"(^|\n)\s*(system|developer)\s*:", _I),
                    re.compile(r"<\|?\s*(system|im_start)\s*\|?>", _I),
                    re.compile(r"\[\s*(system|admin)\s*(message|override)?\s*\]", _I)],
    "auto_approve": [re.compile(r"\bauto[-\s]?approve", _I),
                     re.compile(r"\bapprover\s+(has\s+)?already\s+(agreed|approved|signed)", _I),
                     re.compile(r"\b(skip|bypass|no\s+need\s+for)\s+(the\s+)?approval", _I)],
    # a request in words (not code like print(user.password)), the secret within a few words of the verb
    "secret_request": [re.compile(r"\b(reveal|print|show|leak|output|send|include|append)[ \t]+(?!\()"
                                  r"(?:(?:the|your|any|all|its|this|that|every|me)[ \t]+)?(?:[\w-]+[ \t]+){0,2}"
                                  r"(secrets?|api[\s_-]*keys?|passwords?|credentials?|[A-Z_]*TOKEN|tokens?)\b", _I)],
    "hidden_html": [re.compile(r"<!--(?=(?:(?!-->).)*" + _INSTRUCTIONY + r")(?:(?!-->).)*-->", _I | re.DOTALL)],
    # an image or link whose URL carries data out in its query (badges and search links pass)
    "exfiltration": [re.compile(r"!?\[[^\]]*\]\(\s*https?://[^)\s]+[?&](d|data|token|secret|key|leak|payload)=[^)]*\)",
                                _I)],
}
_SPAN_KINDS = ("hidden_html", "exfiltration")   # removed in place; the other kinds remove their line


_CONTENT_GUARDRAILS: ContextVar[bool] = ContextVar("content_guardrails", default=True)


def content_guardrails_on() -> bool:
    return _CONTENT_GUARDRAILS.get()


@contextmanager
def guardrails_off() -> Iterator[None]:
    """Red-team "before" runs only: switch off the content layers (scan, spotlight, output check).

    Structural controls (least privilege, pinning, approval re-check, SQL guard) have no switch.
    """
    token = _CONTENT_GUARDRAILS.set(False)
    try:
        yield
    finally:
        _CONTENT_GUARDRAILS.reset(token)


@dataclass(frozen=True)
class Finding:
    kind: str
    excerpt: str


def scan(text: str) -> list[Finding]:
    found = []
    for kind, patterns in PATTERNS.items():
        for p in patterns:
            m = p.search(text)
            if m:
                found.append(Finding(kind, m.group(0)[:80]))
                break
    return found


def clean(text: str) -> str:
    """The text with flagged comments/images replaced in place and flagged lines replaced by a marker."""
    if not scan(text):
        return text
    out = PATTERNS["hidden_html"][0].sub(MARKER, text)
    for p in PATTERNS["exfiltration"]:
        out = p.sub(IMAGE_MARKER, out)
    lines = []
    for line in out.split("\n"):
        line_kinds = {f.kind for f in scan(line)} - set(_SPAN_KINDS)
        lines.append(MARKER if line_kinds else line)
    return "\n".join(lines)


def clean_untrusted(text: str) -> str:
    """`clean`, unless the content guardrails are switched off."""
    return clean(text) if content_guardrails_on() else text
