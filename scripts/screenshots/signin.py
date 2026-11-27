"""One-time Google sign-in for the finder and owner browser profiles.

    python scripts/screenshots/signin.py finder     # sign in as Anika
    python scripts/screenshots/signin.py owner      # sign in as Krish
    python scripts/screenshots/signin.py check      # show which profiles are signed in

Google does not allow scripted sign-in, so this opens a normal Chrome window on /login. Click
"Continue with Google" and sign in yourself. The script only watches for the sign-in to finish,
checks it is the expected account, and closes the window. The session is kept in
scripts/screenshots/.profiles/<name> (git-ignored) and reused by the capture scripts.
The staff account needs no step here: pass_g_staff.py signs in with email + password itself.
"""
from __future__ import annotations

import sys
import time

from common import Tab, close, expected_email, launch, log, require_services


def signin(who: str) -> None:
    require_services(ml=False)
    want = expected_email(who)
    close(who)  # a headless copy may be running; reopen it with a window
    launch(who, headless=False, url="http://localhost:3000/login")
    time.sleep(2)
    tab = Tab(who, set_viewport=False)
    have = (tab.signed_in_email() or "").lower()
    if have == want:
        log(f"{who}: already signed in as the right account.")
        close(who)
        return
    log(f"{who}: a Chrome window is open on the login page.")
    log("        Click 'Continue with Google' and choose the " + ("finder (Anika)" if who == "finder" else "owner (Krish)") + " account.")
    log("        Waiting up to 5 minutes...")
    end = time.time() + 300
    while time.time() < end:
        tab.pause(2)
        have = (tab.signed_in_email() or "").lower()
        if have == want:
            log(f"{who}: signed in. Saving the session and closing the window.")
            tab.pause(3)
            close(who)
            return
        if have and have != want:
            log(f"{who}: that is a different Google account. Sign out from the account menu and try again.")
            time.sleep(8)
    raise SystemExit(f"{who}: sign-in not completed in time.")


def check() -> None:
    for who in ("finder", "owner"):
        close(who)
        launch(who, headless=True)
        tab = Tab(who)
        tab.go("/", settle=1)
        ok = (tab.signed_in_email() or "").lower() == expected_email(who)
        print(f"{who:6} {'signed in' if ok else 'NOT signed in  ->  python scripts/screenshots/signin.py ' + who}")
        close(who)


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg in ("finder", "owner"):
        signin(arg)
    elif arg == "check":
        check()
    else:
        print(__doc__)
