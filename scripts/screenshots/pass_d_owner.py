"""Pass D - owner (Krish), the core flow.
Figures 5.8, 5.9, 6.4, 6.5, 5.21, 5.10, 5.11, 5.12, 5.13, 6.6, 5.18.

    python scripts/screenshots/pass_d_owner.py
    python scripts/screenshots/pass_d_owner.py 5.12 5.13      # just some
    python scripts/screenshots/pass_d_owner.py --force        # search / claim again even if done before

Needs: Pass B done (the found laptop exists), services running, and
`python scripts/screenshots/signin.py owner` done once.
"""
from __future__ import annotations

import json
import sqlite3
import sys

from common import DEMO_DB, INPUTS, Tab, close, figure, launch, log, only_selected, render_code, require_services

LAPTOP = dict(photo="lost_hp_laptop_owner.jpg", item="Laptop",
              desc="Black HP Victus laptop with a V logo on the lid, three stickers and a few scratches near the hinge",
              loc="Labs, 5th floor", when=(2026, 11, 21, 13, 30))
BACKPACK = dict(photo="lost_backpack.jpg", item="Backpack", desc="Black Nike backpack with a laptop sleeve",
                loc="Central Library entrance", when=(2026, 11, 22, 16, 0))
PROOF = ("There is a purple holographic sticker on the top-left of the lid and a small cat-and-girl sticker in the "
         "middle. The charger is a black HP adapter, and there are light scratches next to the right hinge.")
FOUND_HP = "Black HP laptop found on a desk in Lab 03. V logo in the centre of the lid and three stickers on it"

FORCE = "--force" in sys.argv
tab: Tab | None = None
state = {"searched": False}


def db(sql, *args):
    con = sqlite3.connect(f"file:{DEMO_DB}?mode=ro", uri=True)
    try:
        return con.execute(sql, args).fetchone()
    finally:
        con.close()


def lost_id(desc):
    r = db("SELECT report_id FROM reports WHERE report_type='lost' AND description=? ORDER BY created_at DESC", desc)
    return r[0] if r else None


def found_hp_id():
    r = db("SELECT report_id FROM reports WHERE report_type='found' AND description=?", FOUND_HP)
    if not r:
        raise SystemExit("The found HP laptop report doesn't exist yet - run pass_b_finder.py first.")
    return r[0]


def fill_search(r):
    tab.viewport()
    tab.go("/search", wait_for="Find my item", settle=2)
    tab.upload("input[type=file]", INPUTS / r["photo"])
    tab.wait("document.querySelector('.b2-find__photo img')", 20, what="photo preview did not appear")
    tab.type("#f-name", r["item"])
    tab.type("#f-desc", r["desc"])
    tab.type("#f-loc", r["loc"])
    tab.set_date("f-date", *r["when"])
    tab.wait_text("Ready to look", 10)
    tab.pause(1)


def run_search(slow_capture: str | None = None):
    tab.events.clear()
    if slow_capture:
        tab.throttle(True)
    tab.click_text("Find my item", tag="button")
    if slow_capture:
        tab.wait_text("waiting for the server", 30)
        tab.pause(2.5)
        tab.shot(slow_capture)
        tab.throttle(False)
    tab.wait_any(["Top candidate", "match this kind of item yet", "Other candidates", "No match", "didn’t go through"], 240)
    tab.pause(3)


@figure("5.8", "fig_5_8_search_form.png")
def fig_5_8():
    fill_search(LAPTOP)
    tab.scroll_to(".b2-find", block="start", offset=-90)
    tab.shot("fig_5_8_search_form.png")


@figure("5.9", "fig_5_9_search_loading.png")
def fig_5_9():
    if lost_id(LAPTOP["desc"]) and not FORCE:
        raise RuntimeError("the lost-laptop search was already run (it files a lost report); use --force to run it again")
    if "Ready to look" not in tab.text():
        fill_search(LAPTOP)
    run_search(slow_capture="fig_5_9_search_loading.png")
    state["searched"] = True


@figure("6.4", "fig_6_4_match_result.png")
def fig_6_4():
    if not state["searched"]:
        raise RuntimeError("needs the live search from Fig 5.9 in the same run (results aren't stored in the page)")
    tab.top()
    tab.shot("fig_6_4_match_result.png", full=True)
    res = tab.response_bodies("/retrieval/search")
    if res:
        top = (res[-1].get("results") or [{}])[0]
        return f"top score {top.get('similarity_score')} decision {top.get('decision')}"


@figure("6.5", "fig_6_5_search_response_json.png")
def fig_6_5():
    res = tab.response_bodies("/retrieval/search") if tab else []
    if not res:
        raise RuntimeError("no captured search response - run together with Fig 5.9")
    body = res[-1]

    def trim(o):
        if isinstance(o, dict):
            return {k: (f"<{len(v):,} chars of base64 image - collapsed>" if k == "image_reference" and isinstance(v, str) and len(v) > 120
                        else trim(v)) for k, v in o.items()}
        if isinstance(o, list):
            return [trim(x) for x in o]
        return o
    body = trim(body)
    if isinstance(body.get("results"), list):
        body["results"] = body["results"][:2]
    render_code("fig_6_5_search_response_json.png",
                [("POST /api/v1/retrieval/search - response (Network > Preview)/search.json", json.dumps(body, indent=2))],
                width=1500, max_lines=58)


@figure("5.21", "fig_5_21_results_mobile.png")
def fig_5_21():
    if not state["searched"]:
        raise RuntimeError("needs the live search results from Fig 5.9 in the same run")
    tab.viewport(mobile=True)  # no reload - the results stay on the page
    tab.pause(2)
    tab.scroll_to("Top candidate", block="start", offset=-80)
    tab.shot("fig_5_21_results_mobile.png")
    tab.viewport()


@figure("5.10", "fig_5_10_my_reports.png")
def fig_5_10():
    tab.viewport()
    tab.go("/reports", wait_for="My Reports", settle=4)
    tab.shot("fig_5_10_my_reports.png")


@figure("5.11", "fig_5_11_matches.png")
def fig_5_11():
    lid = lost_id(LAPTOP["desc"])
    if not lid:
        raise RuntimeError("no lost-laptop report yet (run Fig 5.9 first)")
    tab.go(f"/matches?report_id={lid}", settle=4)
    tab.shot("fig_5_11_matches.png")


@figure("5.12", "fig_5_12_item_matched_owner.png")
def fig_5_12():
    tab.go(f"/item/{found_hp_id()}", settle=5)
    tab.shot("fig_5_12_item_matched_owner.png", full=True)


@figure("5.13", "fig_5_13_claim_submitted.png")
def fig_5_13():
    fid = found_hp_id()
    owner_claim = db("SELECT 1 FROM claims WHERE report_id=?", fid)
    tab.go(f"/item/{fid}/compare", settle=4)
    if owner_claim and not FORCE:
        raise RuntimeError("a claim on the found laptop already exists; use --force to submit another")
    tab.click_text("This might be mine", tag="button")
    tab.wait("document.querySelector('textarea')", 10)
    tab.type("textarea", PROOF)
    tab.click_text("Submit Claim", tag="button")
    tab.wait_text("submitted to the admin for review", 60)
    tab.pause(2)
    tab.top()
    tab.shot("fig_5_13_claim_submitted.png", full=True)


@figure("6.6", "fig_6_6_unsupported_item.png")
def fig_6_6():
    if lost_id(BACKPACK["desc"]) and not FORCE:
        log("backpack search already ran once; running it again files a second lost report (use --force to allow)")
        raise RuntimeError("already done; use --force to repeat")
    fill_search(BACKPACK)
    run_search()
    tab.wait_text("match this kind of item yet", 10)
    tab.top()
    tab.shot("fig_6_6_unsupported_item.png")


@figure("5.18", "fig_5_18_settings.png")
def fig_5_18():
    tab.viewport()
    tab.go("/settings", settle=4)
    tab.shot("fig_5_18_settings.png")


def main():
    global tab
    require_services()
    launch("owner")
    tab = Tab("owner")
    tab.ensure_signed_in("owner")
    for f in only_selected([fig_5_8, fig_5_9, fig_6_4, fig_6_5, fig_5_21, fig_5_10, fig_5_11, fig_5_12,
                            fig_5_13, fig_6_6, fig_5_18]):
        f()
    tab.throttle(False)
    close("owner")


if __name__ == "__main__":
    main()
