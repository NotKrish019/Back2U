"""Pass C - logged-out (public) views.  Figures 5.6, 5.7.

    python scripts/screenshots/pass_c_public.py
    python scripts/screenshots/pass_c_public.py 5.2 5.19     # retake already-done figures (only if named)

Run after Pass B so the three found reports exist. Uses a separate, never-signed-in profile.
"""
from __future__ import annotations

import sys

from common import Tab, close, figure, launch, only_selected, require_services

tab: Tab | None = None


@figure("5.6", "fig_5_6_browse_blurred.png")
def fig_5_6():
    tab.viewport()
    tab.go("/browse", wait_for="open found report", settle=4)
    tab.click_text("All reports", exact=True)
    tab.pause(2)
    tab.shot("fig_5_6_browse_blurred.png")
    return tab.js("(document.body.innerText.match(/\\d+ open found reports?/) || [''])[0]")


@figure("5.7", "fig_5_7_campus_hotspots.png")
def fig_5_7():
    tab.go("/map", wait_for="Campus Hotspots", settle=3)
    try:
        tab.click_text("Lab 03", tag="div[style*='cursor'], div[style*='pointer'], button, a")
        tab.pause(1.5)
    except RuntimeError:
        pass  # no selectable hotspot - capture the board as it is
    tab.shot("fig_5_7_campus_hotspots.png")


@figure("5.2", "fig_5_2_login.png")
def fig_5_2():
    tab.go("/login", wait_for="Continue with Google", settle=4)
    tab.shot("fig_5_2_login.png")


@figure("5.19", "fig_5_19_landing_mobile.png")
def fig_5_19():
    tab.viewport(mobile=True)
    tab.go("/", settle=45)  # the 3D hero needs time to render in a software-GL browser
    tab.shot("fig_5_19_landing_mobile.png")
    tab.viewport()


def main():
    global tab
    require_services(ml=False)
    launch("anon")
    tab = Tab("anon")
    named = [a for a in sys.argv[1:] if not a.startswith("-")]
    pool = [fig_5_6, fig_5_7] + [f for f in (fig_5_2, fig_5_19) if f.fig in named]
    for f in only_selected(pool):
        f()
    close("anon")


if __name__ == "__main__":
    main()
