"""Build each tenant's company database (`make seed-db`).

tenant_a (Orbit Labs): the Olist e-commerce tables (downloaded by hand into data/tenant_a/raw/olist/)
plus synthetic deployments and API errors. tenant_b (Kestrel Pay): synthetic merchants, KYC status
and transactions. Every synthetic table name starts with `synthetic_`.
"""

import sys
from pathlib import Path

from opspilot.ingest.adapters.olist.load import OlistMissing, load_olist, locate_olist
from opspilot.ingest.adapters.synthetic.tenant_a import seed_tenant_a_synthetic
from opspilot.ingest.adapters.synthetic.tenant_b import seed_tenant_b

DB_NAME = "company.sqlite"


def seed_all(data_dir: Path, *, seed: int = 42) -> dict[str, dict[str, int]]:
    data_dir = Path(data_dir)
    a_db = data_dir / "tenant_a" / DB_NAME
    report_a = load_olist(locate_olist(data_dir / "tenant_a" / "raw" / "olist"), a_db)
    report_a |= seed_tenant_a_synthetic(a_db, seed=seed)
    return {"tenant_a": report_a, "tenant_b": seed_tenant_b(data_dir / "tenant_b" / DB_NAME, seed=seed)}


def main() -> int:
    from opspilot.common.config import get_settings

    try:
        report = seed_all(get_settings().data_dir)
    except OlistMissing as exc:
        print(exc, file=sys.stderr)
        return 1
    for tenant, counts in report.items():
        print(f"{tenant}: " + ", ".join(f"{t} {n:,}" for t, n in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
