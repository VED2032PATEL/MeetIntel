from alembic import context

from app.core.config import Settings
from app.core.database import connect
from app.models import Base


def include_name(name, kind, _parents):
    return not (kind == "table" and (name == "source_fts" or name.startswith("source_fts_")))


def run(connection):
    # Python 3.11's sqlite3 otherwise auto-commits DDL before the first DML.
    if not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True,
                      include_name=include_name)
    with context.begin_transaction():
        context.run_migrations()


if "connection" in context.config.attributes:
    run(context.config.attributes["connection"])
else:
    engine = connect(Settings())
    with engine.begin() as connection:
        run(connection)
    engine.dispose()
