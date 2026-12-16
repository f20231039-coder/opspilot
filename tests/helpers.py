from datetime import date
from pathlib import Path

from opspilot.common.models import DocMeta

FIXTURES = Path(__file__).parent / "fixtures"


def make_meta(**overrides) -> DocMeta:
    base = {
        "doc_id": "rbi_2025-26_101",
        "issuer": "RBI",
        "doc_type": "circular",
        "ref_numbers": ["RBI/2025-26/101"],
        "issue_date": date(2025, 11, 28),
        "department": "DPSS",
        "addressees": ["All PPI issuers"],
        "subject": "Compliance with KYC norms",
        "language": "en",
        "source_url": "https://www.rbi.org.in/x",
        "fetched_at": None,
        "sha256": "x",
        "provenance": "official",
        "topics": ["kyc"],
    }
    base.update(overrides)
    return DocMeta(**base)


class FakeEmbedder:
    """Deterministic stand-in for BGE-M3: bag-of-words dense vector + token-id sparse weights."""

    dim = 64

    def _tokens(self, text):
        import re

        return re.findall(r"[a-z0-9]+", text.lower())

    def _id(self, token):
        import hashlib

        return int(hashlib.md5(token.encode()).hexdigest()[:6], 16)

    def encode(self, texts):
        out = []
        for text in texts:
            dense = [0.0] * self.dim
            sparse: dict[int, float] = {}
            for tok in self._tokens(text):
                dense[self._id(tok) % self.dim] += 1.0
                sparse[self._id(tok)] = sparse.get(self._id(tok), 0.0) + 1.0
            norm = sum(v * v for v in dense) ** 0.5 or 1.0
            out.append(([v / norm for v in dense], sparse))
        return out
