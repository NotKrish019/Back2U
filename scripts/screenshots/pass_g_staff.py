"""Pass G - staff dashboard, review and approval.  Figures 5.14, 5.15, 5.16, 5.17.

    python scripts/screenshots/pass_g_staff.py 5.14     # empty claims queue: run BEFORE Pass D
    python scripts/screenshots/pass_g_staff.py          # 5.15, 5.16, 5.17 (approves the pending claim!)

Signs in with the temporary staff account from data/uploads/.demo_accounts.json (email + password;
the password is typed into the field only, never printed or captured). Approving is real and final:
the found report becomes resolved and leaves search results - so run Passes E and F first.
"""
from __future__ import annotations

import sqlite3
import sys

from common import DEMO_DB, Tab, close, figure, launch, log, only_selected, require_services, staff_credentials

tab: Tab | None = None


def pending_claims() -> int:
    con = sqlite3.connect(f"file:{DEMO_DB}?mode=ro", uri=True)
    try:
        return con.execute("SELECT COUNT(*) FROM claims WHERE status='pending'").fetchone()[0]
    finally:
        con.close()


def open_dashboard():
    tab.viewport()
    email, password = staff_credentials()
    tab.go("/staff/login", settle=2)
    if (tab.signed_in_email() or "").lower() != email.lower():
        tab.wait("document.querySelector('input[type=password]')", 60, what="staff login form did not load")
        tab.type("input[type=email]", email)
        tab.type("input[type=password]", password)
        tab.click("form button[type=submit]")
        tab.wait_any(["The desk", "Couldn’t sign in"], 60)
    tab.go("/staff", settle=2)
    try:
        tab.wait_text("The desk", 60)
    except TimeoutError:
        raise SystemExit("Staff dashboard did not open. Page says: " + tab.text()[:200])
    tab.wait("!document.querySelector('.b2-skeleton')", 60, what="dashboard data did not load")
    tab.pause(3)  # let the chart animations finish


def queue_tab(label: str):
    tab.click_text(label, tag="[role=tab]")
    tab.pause(1.5)
    tab.scroll_to("#st-queue", block="start", offset=-80)


@figure("5.14", "fig_5_14_staff_no_claims.png")
def fig_5_14():
    if pending_claims():
        raise RuntimeError("there is already a claim, so the queue isn't empty; run this before Pass D")
    open_dashboard()
    queue_tab("Claims")
    tab.shot("fig_5_14_staff_no_claims.png")


@figure("5.15", "fig_5_15_staff_dashboard.png")
def fig_5_15():
    open_dashboard()
    tab.top()
    tab.shot("fig_5_15_staff_dashboard.png", full=True)


@figure("5.16", "fig_5_16_staff_claims.png")
def fig_5_16():
    if not pending_claims():
        raise RuntimeError("no pending claim - run Pass D (Fig 5.13) first")
    open_dashboard()
    queue_tab("Claims")
    tab.shot("fig_5_16_staff_claims.png")


@figure("5.17", "fig_5_17_staff_returned.png")
def fig_5_17():
    open_dashboard()
    if pending_claims():
        queue_tab("Claims")
        tab.click_text("Approve & return", tag="button")
        tab.wait(f"document.querySelectorAll('.st-claim').length && !document.body.innerText.includes('Approve & return')", 60,
                 what="claim was not approved")
        log("claim approved - item marked returned")
        tab.pause(2)
    queue_tab("Returned")
    tab.shot("fig_5_17_staff_returned.png")


def main():
    global tab
    require_services(ml=False)
    launch("staff")
    tab = Tab("staff")
    named = [a for a in sys.argv[1:] if not a.startswith("-")]
    pool = ([fig_5_14] if "5.14" in named else []) + [fig_5_15, fig_5_16, fig_5_17]
    for f in only_selected(pool):
        f()
    close("staff")


if __name__ == "__main__":
    main()
