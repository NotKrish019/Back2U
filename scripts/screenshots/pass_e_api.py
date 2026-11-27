"""Pass E - Swagger UI (FastAPI /docs).  Figures 4.1, 6.2, 6.3.

    python scripts/screenshots/pass_e_api.py

Run 6.2 BEFORE Pass G (after staff approves the claim the laptop drops out of the results).
Note: headless capture has no address bar; the URL is visible in the Swagger request URL panel.
"""
from __future__ import annotations

import json

from common import API, Tab, close, figure, launch, only_selected, require_services

tab: Tab | None = None
BODY = {"text": "black HP laptop with a V logo and three stickers on the lid", "top_k": 3, "query_type": "lost"}


def opblock(method: str, path: str) -> str:
    """JS expression for the Swagger operation block of METHOD PATH."""
    return (f"[...document.querySelectorAll('.opblock.opblock-{method}')].find(b => "
            f"(b.querySelector('.opblock-summary-path')?.getAttribute('data-path') || "
            f"b.querySelector('.opblock-summary-path')?.innerText || '').replace(/\\u200b/g,'').trim() === {json.dumps(path)})")


def try_it(method: str, path: str, body: dict | None):
    blk = opblock(method, path)
    tab.wait(f"!!({blk})", 30, what=f"{method.upper()} {path} not in Swagger")
    tab.js(f"(() => {{ const b = {blk}; if (!b.classList.contains('is-open')) b.querySelector('.opblock-summary').click(); }})()")
    tab.pause(1)
    tab.js(f"({blk}).querySelector('.try-out__btn').click()")
    tab.pause(1)
    if body is not None:
        tab.js(f"(() => {{ const t = ({blk}).querySelector('textarea.body-param__text'); t.id = 'b2-swagger-body'; }})()")
        tab.type("#b2-swagger-body", json.dumps(body, indent=2))
    tab.js(f"({blk}).querySelector('button.execute').click()")
    tab.wait(f"({blk}).querySelector('.live-responses-table .response-col_status')", 180, what="no response in Swagger")
    tab.pause(2)
    status = tab.js(f"({blk}).querySelector('.live-responses-table .response-col_status').innerText.trim()")
    tab.js(f"({blk}).scrollIntoView({{block: 'start'}})")
    tab.pause(1)
    return blk, status


@figure("4.1", "fig_4_1_api_endpoints.png")
def fig_4_1():
    tab.viewport()
    tab.go(f"{API}/docs", settle=3)
    tab.wait("document.querySelectorAll('.opblock').length > 5", 30)
    tab.shot("fig_4_1_api_endpoints.png", full=True)
    return f"{tab.js('document.querySelectorAll(\".opblock\").length')} endpoints"


@figure("6.2", "fig_6_2_api_success.png")
def fig_6_2():
    tab.go(f"{API}/docs", settle=3)
    blk, status = try_it("post", "/api/v1/retrieval/search", BODY)
    if not status.startswith("200"):
        raise RuntimeError(f"expected 200, got {status}")
    tab.shot("fig_6_2_api_success.png", clip=tab.element_clip(blk, max_h=2000))
    return status


@figure("6.3", "fig_6_3_api_unauthorized.png")
def fig_6_3():
    tab.go(f"{API}/docs", settle=3)  # fresh page: never "Authorize"d
    blk, status = try_it("get", "/api/v1/users/me", None)
    if not status.startswith("401"):
        raise RuntimeError(f"expected 401, got {status}")
    tab.shot("fig_6_3_api_unauthorized.png", clip=tab.element_clip(blk, max_h=1400))
    return status


def main():
    global tab
    require_services(web=False)
    launch("api")
    tab = Tab("api")
    for f in only_selected([fig_4_1, fig_6_2, fig_6_3]):
        f()
    close("api")


if __name__ == "__main__":
    main()
