from pathlib import Path

from opspilot.knowledge.qdrant_store import collection_for
from opspilot.tenancy.context import load_tenants


def test_tenant_config_names_the_collection_and_database_the_code_uses():
    for name, cfg in load_tenants(Path(__file__).parents[2] / "configs" / "tenants.yaml").items():
        assert cfg.collection == collection_for(name)
        assert Path(cfg.db_path) == Path("data") / name / "company.sqlite"
        assert cfg.sql_tables, name
