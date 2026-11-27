"""Pass H - database figures, drawn from demo_screenshots.db (opened read-only).  Figures 4.2, 5.22.

    python scripts/screenshots/pass_h_db.py

5.22 is meant for the end, after staff approved the claim (Pass G).
No emails, Firebase UIDs or image data are selected.
"""
from __future__ import annotations

import sqlite3

from common import DEMO_DB, figure, only_selected, render_table

TABLES = ["users", "reports", "item_instances", "candidate_matches", "claims", "report_embeddings"]

SQL_5_22 = """SELECT c.claim_id, c.status AS claim_status, cu.display_name AS claimant,
       fr.report_id AS found_report, fr.item_category, fr.status AS found_status,
       lr.report_id AS lost_report, lr.status AS lost_status,
       m.match_id, ROUND(m.similarity_score, 3) AS match_score, m.status AS match_status,
       ii.item_instance_id, ii.resolved_at,
       fu.display_name AS finder
FROM claims c
JOIN users cu            ON cu.id = c.claimer_user_id
JOIN reports fr          ON fr.report_id = c.report_id
JOIN users fu            ON fu.id = fr.user_id
LEFT JOIN candidate_matches m ON m.found_report_id = fr.report_id
LEFT JOIN reports lr     ON lr.report_id = m.lost_report_id
JOIN item_instances ii   ON ii.item_instance_id = fr.item_instance_id;"""


def connect():
    return sqlite3.connect(f"file:{DEMO_DB}?mode=ro", uri=True)


@figure("4.2", "fig_4_2_db_schema.png")
def fig_4_2():
    con = connect()
    rows = []
    for t in TABLES:
        cols = con.execute(f"PRAGMA table_info({t})").fetchall()
        fks = {r[3]: f"{r[2]}.{r[4]}" for r in con.execute(f"PRAGMA foreign_key_list({t})").fetchall()}
        for i, (_, name, typ, notnull, _default, pk) in enumerate(cols):
            rows.append([t if i == 0 else "", name, typ or "", "PK" if pk else ("FK -> " + fks[name] if name in fks else ""),
                         "NOT NULL" if notnull else ""])
    con.close()
    render_table("fig_4_2_db_schema.png", "Database Structure", ["Table", "Column", "Type", "Key", "Constraint"], rows,
                 subtitle=f"{len(TABLES)} tables", size=15)


@figure("5.22", "fig_5_22_db_record.png")
def fig_5_22():
    con = connect()
    sql = SQL_5_22
    cur = con.execute(sql)
    rows = cur.fetchall()
    if rows and all(r[2] in (None, "") for r in rows):  # Google users may have no display_name stored
        sql = sql.replace("cu.display_name AS claimant", "COALESCE(cu.display_name, 'owner') AS claimant") \
                 .replace("fu.display_name AS finder", "COALESCE(fu.display_name, 'finder') AS finder")
        cur = con.execute(sql)
        rows = cur.fetchall()
    headers = [d[0] for d in cur.description]
    con.close()
    if not rows:
        raise RuntimeError("no claim in the demo DB yet - run Passes D and G first")
    render_table("fig_5_22_db_record.png", "Execute SQL", headers, [list(r) for r in rows],
                 subtitle="one record across the main tables", size=14, max_col=26, sql=sql)
    return f"{len(rows)} row(s)"


if __name__ == "__main__":
    for f in only_selected([fig_4_2, fig_5_22]):
        f()
