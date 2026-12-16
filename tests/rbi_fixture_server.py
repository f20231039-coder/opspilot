"""An offline stand-in for www.rbi.org.in that serves the HTML fixtures."""

import httpx
from crawl_helpers import make_session
from helpers import FIXTURES

FIX = FIXTURES / "rbi"
PAGES = {
    "NotificationUserWithdrawnCircularDOR.aspx": "withdrawn_dor.html",
    "BS_ViewMasterDirections.aspx": "md_did344.html",
    "Histid=": "hist_12896_361.html",
    "id=11566": "md_11566.html",
    "id=13141": "md_13141.html",
    "NotificationPreVersion.aspx": "prev_12896.html",
    "Id=13170": "circ_13170.html",
    "Id=13171": "circ_13171.html",
}


def fixture_server(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    name = next((f for key, f in PAGES.items() if key in url), "md_12896.html")
    return httpx.Response(200, content=(FIX / name).read_bytes())


def fixture_session(settings=None):
    return make_session(fixture_server)[0]
