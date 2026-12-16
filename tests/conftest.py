import gc

import pytest


@pytest.fixture(scope="session", autouse=True)
def _release_docling_models():
    yield
    from opspilot.ingest.parse.docling_parser import release_models

    release_models()
    gc.collect()
