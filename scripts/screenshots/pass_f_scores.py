"""Pass F - matching scores for every open report (dry run, changes nothing).  Figure 6.7.

    python scripts/screenshots/pass_f_scores.py

Run BEFORE Pass G, while the found laptop is still open. Needs the ML service running.
"""
from __future__ import annotations

import sys

from common import figure, only_selected, render_terminal, require_services, run_capture


@figure("6.7", "fig_6_7_matching_scores_terminal.png")
def fig_6_7():
    out = run_capture([sys.executable, "scripts/rematch_open_reports.py"],
                      env_extra={"DATABASE_URL": "sqlite:///./demo_screenshots.db"})
    # keep the script's own lines; drop library log noise (the checklist's `2>$null`)
    keep = [l for l in out.splitlines()
            if l.startswith("auto-match threshold") or " -> " in l or "Traceback" in l or "Error" in l]
    if not any(" -> " in l for l in keep):
        raise RuntimeError("no matches printed - are there open reports and is the ML service up?\n" + out[-800:])
    render_terminal("fig_6_7_matching_scores_terminal.png", [
        ('$env:DATABASE_URL = "sqlite:///./demo_screenshots.db"', ""),
        ("python scripts\\rematch_open_reports.py 2>$null", "\n".join(keep)),
    ], max_lines=50)
    return f"{sum(' -> ' in l for l in keep)} pairs, {sum('[AUTO-MATCH]' in l for l in keep)} auto-match"


if __name__ == "__main__":
    require_services(web=False)
    for f in only_selected([fig_6_7]):
        f()
