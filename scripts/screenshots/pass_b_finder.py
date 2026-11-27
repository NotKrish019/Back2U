"""Pass B - finder (Anika) files the found reports.  Figures 5.4, 5.3, 5.5, 5.20 (+ wallet, no figure).

    python scripts/screenshots/pass_b_finder.py
    python scripts/screenshots/pass_b_finder.py 5.20        # one figure
    python scripts/screenshots/pass_b_finder.py --force     # file reports again even if they exist

Needs: services running, and `python scripts/screenshots/signin.py finder` done once.
Each report is filed only once (checked in demo_screenshots.db) unless --force.
"""
from __future__ import annotations

import sqlite3
import sys

from common import DEMO_DB, INPUTS, Tab, close, figure, launch, log, only_selected, require_services

HP = dict(photo="found_hp_laptop_lab.jpg", item="Laptop",
          details="Black HP laptop found on a desk in Lab 03. V logo in the centre of the lid and three stickers on it",
          loc="Lab 03, 5th Floor, Block B", when=(2026, 11, 21, 14, 20))
MAC = dict(photo="found_macbook_library.jpg", item="MacBook",
           details="Silver Apple MacBook with a cartoon sticker near the bottom edge of the lid",
           loc="Central Library, 2nd floor", when=(2026, 11, 22, 11, 0))
WALLET = dict(photo=None, item="Wallet", details="Brown leather wallet with a college ID card slot, no cash inside",
              loc="Main Canteen", when=(2026, 11, 22, 13, 15))

FORCE = "--force" in sys.argv
tab: Tab | None = None


def filed(r) -> bool:
    con = sqlite3.connect(f"file:{DEMO_DB}?mode=ro", uri=True)
    try:
        return con.execute("SELECT 1 FROM reports WHERE report_type='found' AND description=?", (r["details"],)).fetchone() is not None
    finally:
        con.close()


def open_form(mobile=False):
    tab.viewport(mobile=mobile)
    tab.go("/report/found", wait_for="Ready to submit", settle=2)


def fill(r, location=True, date=True):
    if r["photo"]:
        tab.upload("input[type=file]", INPUTS / r["photo"])
        tab.wait("document.querySelector('.b2-drop img, .b2-rj-photo img, img[src^=\"data:\"], img[src^=\"blob:\"]')", 20,
                 what="photo preview did not appear")
    tab.type("#r-item", r["item"])
    tab.type("#r-details", r["details"])
    if location:
        tab.type("#r-loc", r["loc"])
    if date:
        tab.set_date("r-date", *r["when"])
    tab.js("document.activeElement && document.activeElement.blur()")
    tab.pause(1)


def submit_and_wait():
    tab.click("button.b2-rj-go")
    tab.wait_any(["on the campus radar", "went wrong", "Error", "failed"], timeout=180)
    if "on the campus radar" not in tab.text():
        raise RuntimeError("submit did not reach the success screen: " + tab.text()[:300])
    tab.pause(2)


@figure("5.4", "fig_5_4_validation_error.png")
def fig_5_4():
    open_form()
    fill(HP, location=False, date=False)
    tab.click("button.b2-rj-go")
    tab.wait_text("Please add a location before continuing.", 10)
    tab.wait_text("Please add a date before continuing.", 5)
    tab.scroll_to("#r-loc", block="center")
    tab.shot("fig_5_4_validation_error.png")


@figure("5.3", "fig_5_3_report_found_form.png")
def fig_5_3():
    if "Please add a location" not in tab.text():  # running on its own: start from a fresh form
        open_form()
        fill(HP, location=False, date=False)
    tab.type("#r-loc", HP["loc"])
    tab.set_date("r-date", *HP["when"])
    tab.wait("document.querySelector('button.b2-rj-go')?.dataset.ready === 'true'", 10, what="form never became Ready")
    tab.top()
    tab.shot("fig_5_3_report_found_form.png", full=True)


@figure("5.5", "fig_5_5_report_success.png")
def fig_5_5():
    if filed(HP) and not FORCE:
        raise RuntimeError("the HP laptop found report is already filed; use --force to file it again")
    if 'data-ready="true"' not in (tab.js("document.querySelector('button.b2-rj-go')?.outerHTML") or ""):
        open_form()
        fill(HP)
    submit_and_wait()
    tab.top()
    tab.shot("fig_5_5_report_success.png")


@figure("5.20", "fig_5_20_report_form_mobile.png")
def fig_5_20():
    open_form(mobile=True)
    fill(MAC)
    tab.top()
    tab.shot("fig_5_20_report_form_mobile.png", full=True)
    if filed(MAC) and not FORCE:
        log("MacBook report already filed - not submitting again")
    else:
        submit_and_wait()
        log("MacBook found report filed (look-alike for Fig 6.4)")
    tab.viewport(mobile=False)


def wallet():
    if filed(WALLET) and not FORCE:
        log("wallet report already filed")
        return
    open_form()
    fill(WALLET)
    submit_and_wait()
    log("wallet found report filed (no photo, no figure)")


def main():
    global tab
    require_services()
    launch("finder")
    tab = Tab("finder")
    tab.ensure_signed_in("finder")
    figs = only_selected([fig_5_4, fig_5_3, fig_5_5, fig_5_20])
    for f in figs:
        f()
    if len(figs) == 4:
        try:
            wallet()
        except Exception as e:
            log(f"wallet report failed: {e}")
    close("finder")


if __name__ == "__main__":
    main()
