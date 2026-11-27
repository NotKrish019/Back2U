"""Create an EMPTY schema with SQLAlchemy create_all. Development / throwaway databases only.

The real database is created and upgraded with Alembic (`alembic upgrade head`, docs/DATABASE.md).
This script DROPS EVERY TABLE first, so it refuses to touch a database that holds any rows.
"""
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BACK2U_ALLOW_NEW_DATABASE", "1")  # creating a new file is the point here

from sqlalchemy import inspect, text  # noqa: E402

from src.api.database import Base, DATABASE_FILE, engine  # noqa: E402
import src.api.models  # noqa: E402,F401  (registers all models)

with engine.connect() as conn:
    populated = [t for t in inspect(conn).get_table_names()
                 if t != "alembic_version" and conn.execute(text(f'SELECT 1 FROM "{t}" LIMIT 1')).first()]
if populated:
    sys.exit(f"Refusing: {DATABASE_FILE or engine.url.render_as_string(hide_password=True)} has data "
             f"in {', '.join(sorted(populated))}. init_db.py would delete it. Use `alembic upgrade head`.")

print(f"Creating database schema in {DATABASE_FILE}...")
Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
print("Done!")
