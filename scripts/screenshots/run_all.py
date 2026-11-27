"""Run every screenshot pass in the right order and print a summary.

    python scripts/screenshots/run_all.py              # services must already be up
    python scripts/screenshots/run_all.py --start      # start the 3 demo services first
    python scripts/screenshots/run_all.py --from D     # resume from a pass (A B C D E F G H)
    python scripts/screenshots/run_all.py --summary    # only print the results table

Order matters (the demo data builds up):
  A code/terminal -> G(5.14, empty queue) -> B finder -> C public -> D owner -> E Swagger -> F scores -> G staff -> H database
"""
from __future__ import annotations

import json
import subprocess
import sys

from common import HERE, RESULTS, ROOT, log

STEPS = [
    ("A", ["pass_a_code.py"]),
    ("G0", ["pass_g_staff.py", "5.14"]),
    ("B", ["pass_b_finder.py"]),
    ("C", ["pass_c_public.py"]),
    ("D", ["pass_d_owner.py"]),
    ("E", ["pass_e_api.py"]),
    ("F", ["pass_f_scores.py"]),
    ("G", ["pass_g_staff.py"]),
    ("H", ["pass_h_db.py"]),
]
EXPECTED = ["3.1", "3.2", "3.3", "3.4", "4.1", "4.2", "5.3", "5.4", "5.5", "5.6", "5.7", "5.8", "5.9", "5.10",
            "5.11", "5.12", "5.13", "5.14", "5.15", "5.16", "5.17", "5.18", "5.20", "5.21", "5.22",
            "6.1", "6.2", "6.3", "6.4", "6.5", "6.6", "6.7"]


def summary():
    data = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    key = lambda f: tuple(int(x) for x in f.split("."))
    print("\n Fig    Status  File / note")
    print(" -----  ------  " + "-" * 60)
    for fig in sorted(set(EXPECTED) | set(data), key=key):
        r = data.get(fig)
        if not r:
            print(f" {fig:<6} --      not run yet")
        else:
            print(f" {fig:<6} {'ok' if r['ok'] else 'FAILED':<7} {r['file']}" + (f"  - {r['note']}" if r["note"] else ""))
    failed = [f for f in EXPECTED if f in data and not data[f]["ok"]]
    missing = [f for f in EXPECTED if f not in data]
    print(f"\n {sum(1 for f in EXPECTED if data.get(f, {}).get('ok'))}/{len(EXPECTED)} done."
          + (f"  Retry a failed one with e.g.  python scripts/screenshots/pass_d_owner.py {failed[0]}" if failed else "")
          + (f"  Not run: {', '.join(missing)}" if missing else ""))


def main():
    args = sys.argv[1:]
    if "--summary" in args:
        return summary()
    if "--start" in args:
        subprocess.run([sys.executable, str(HERE / "services.py"), "start"], check=True)
    start_at = args[args.index("--from") + 1].upper() if "--from" in args else "A"
    names = [s for s, _ in STEPS]
    if start_at not in names:
        raise SystemExit(f"--from must be one of {names}")

    # Google profiles must be signed in before the browser passes
    chk = subprocess.run([sys.executable, str(HERE / "signin.py"), "check"], capture_output=True, text=True)
    print(chk.stdout.strip())
    if "NOT signed in" in chk.stdout:
        raise SystemExit("Sign in first (one time):  python scripts/screenshots/signin.py finder   and   ... owner")

    for name, cmd in STEPS[names.index(start_at):]:
        log(f"===== Pass {name}: {' '.join(cmd)}")
        r = subprocess.run([sys.executable, str(HERE / cmd[0]), *cmd[1:]], cwd=ROOT)
        if r.returncode:
            log(f"Pass {name} stopped (exit {r.returncode}). Fix the message above, then:  run_all.py --from {name.rstrip('0')}")
            if name in ("B", "D"):  # later passes depend on these
                break
    summary()


if __name__ == "__main__":
    main()
