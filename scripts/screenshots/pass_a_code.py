"""Pass A - project, code and terminal figures (no browser).

    python scripts/screenshots/pass_a_code.py            # all of: 3.1 3.2 3.3 3.4 6.1
    python scripts/screenshots/pass_a_code.py 6.1        # just one
    python scripts/screenshots/pass_a_code.py 6.8        # optional coverage (needs pytest-cov)

Everything is drawn from the real files and real command output.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from common import ROOT, figure, log, only_selected, render_code, render_split_terminals, render_terminal, render_tree, run_capture

PY = sys.executable
TOP_LEVEL = {"configs", "docs", "frontend", "scripts", "src", "tests", "alembic", "models", "checkpoints",
             "data", "requirements.txt", "README.md", ".env.example", ".gitignore", "alembic.ini", "experiments.md"}


@figure("3.1", "fig_3_1_project_structure.png")
def fig_3_1():
    hide = {p.name for p in ROOT.iterdir() if p.name not in TOP_LEVEL}
    hide |= {"node_modules", ".next", "public", "fonts", "__pycache__"}
    expand = {"src", "src/api", "src/api/routers", "src/api/services", "frontend", "frontend/src",
              "frontend/src/app", "configs", "tests"}
    render_tree("fig_3_1_project_structure.png", ROOT, expand, hide)


@figure("3.2", "fig_3_2_dependencies.png")
def fig_3_2():
    pkg = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    pkg_txt = json.dumps({k: pkg[k] for k in ("name", "version", "scripts", "dependencies", "devDependencies") if k in pkg}, indent=2)
    render_code("fig_3_2_dependencies.png", [
        ("requirements.txt", (ROOT / "requirements.txt").read_text(encoding="utf-8")),
        ("frontend/package.json", pkg_txt),
    ], max_lines=44)


@figure("3.3", "fig_3_3_env_examples.png")
def fig_3_3():
    # Only the committed *.example templates (placeholders) - never .env / .env.local.
    render_code("fig_3_3_env_examples.png", [
        (".env.example", (ROOT / ".env.example").read_text(encoding="utf-8")),
        ("frontend/.env.example", (ROOT / "frontend" / ".env.example").read_text(encoding="utf-8")),
    ], max_lines=30)


@figure("3.4", "fig_3_4_services_running.png")
def fig_3_4():
    from services import LOGS, SERVICES, STATE
    if not STATE.exists():
        raise RuntimeError("services were not started by services.py, so there is no startup log to show. "
                           "Run: python scripts/screenshots/services.py stop  then  start")
    panes = []
    for name, title in (("ml", "ML service :8001"), ("api", "Backend API :8000"), ("web", "Frontend :3000")):
        log_text = (LOGS / f"{name}.log").read_text(encoding="utf-8", errors="replace")
        # Keep the service's own startup lines; drop request logs, progress-bar frames and library warnings.
        noise = ("GET /", "POST /", '"GET', '"POST', "Compiling", "Compiled", "Warning", "warn(", "HF_TOKEN",
                 "higher rate limits", "token_id must be", "between 0 and", "Using cache found", "orm_mode",
                 "from_attributes", "_config.py", "swiglu_ffn.py", "attention.py", "block.py", "Valid config keys")
        lines = []
        for l in log_text.replace("\r", "\n").splitlines():
            if not l.strip() or any(n in l for n in noise):
                continue
            if "it/s]" in l or "s/it]" in l:  # tqdm frames: keep only the finished bar, without the block glyphs
                if "100%" not in l:
                    continue
                l = re.sub(r"\|[^|]*\|", "|##########|", l)
            lines.append(l)
        panes.append((title, SERVICES[name]["shown"], "\n".join(lines[-32:])))
    render_split_terminals("fig_3_4_services_running.png", panes)


@figure("6.1", "fig_6_1_tests_passing.png")
def fig_6_1():
    log("running pytest (fake models) ... 1-3 minutes")
    a = run_capture([PY, "-m", "pytest", "tests/api", "tests/ml", "-q", "-p", "no:warnings", "--color=yes"],
                    env_extra={"SKIP_REAL_MODELS": "1"})
    log("running real-model regression suite ...")
    b = run_capture([PY, "-m", "pytest", "tests/ml/test_real_models_regression.py", "-q", "-p", "no:warnings", "--color=yes"],
                    env_drop=("SKIP_REAL_MODELS",))
    render_terminal("fig_6_1_tests_passing.png", [
        ('$env:SKIP_REAL_MODELS = "1"; python -m pytest tests/api tests/ml -q -p no:warnings', a),
        ("Remove-Item Env:SKIP_REAL_MODELS; python -m pytest tests/ml/test_real_models_regression.py -q -p no:warnings", b),
    ], max_lines=24)
    tail = [l for l in (a + b).splitlines() if "passed" in l or "failed" in l]
    return " | ".join(s.strip() for s in tail[-2:])


@figure("6.8", "fig_6_8_coverage.png")
def fig_6_8():
    out = run_capture([PY, "-m", "pytest", "tests/api", "tests/ml", "-q", "-p", "no:warnings",
                       "--cov=src/api", "--cov=src/inference", "--cov=src/retrieval", "--cov-report=term"],
                      env_extra={"SKIP_REAL_MODELS": "1"})
    if "unrecognized arguments: --cov" in out:
        raise RuntimeError("pytest-cov is not installed (pip install pytest-cov)")
    render_terminal("fig_6_8_coverage.png", [
        ('$env:SKIP_REAL_MODELS = "1"; python -m pytest tests/api tests/ml -q --cov=src/api --cov=src/inference --cov=src/retrieval --cov-report=term', out)
    ], max_lines=70)


DEFAULT = [fig_3_1, fig_3_2, fig_3_3, fig_3_4, fig_6_1]

if __name__ == "__main__":
    args = [a for a in sys.argv[1:]]
    pool = DEFAULT + ([fig_6_8] if "6.8" in args else [])
    for f in only_selected(pool):
        f()
