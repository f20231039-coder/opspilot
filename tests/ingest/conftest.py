import httpx
import pytest
from crawl_helpers import make_session


@pytest.fixture
def ok_session():
    return make_session(lambda r: httpx.Response(200, text="ok"))
