"""Local decks, card scheduling, reviewed deadlines and product preferences."""

from alembic import op
import sqlalchemy as sa
import hashlib
import unicodedata

revision = "0008"
down_revision = "0007"
branch_labels = depends_on = None


def upgrade():
    for table in ("decks", "cards", "tasks"):
        op.add_column(table, sa.Column("uid", sa.String()))
        op.execute(f"UPDATE {table} SET uid=lower(hex(randomblob(16)))")
        op.create_index("ux_" + table + "_uid", table, ["uid"], unique=True)
    op.add_column("decks", sa.Column("tags", sa.JSON()))
    for col, typ in [
        ("origin", sa.String),
        ("question_key", sa.String),
        ("details", sa.JSON),
        ("due", sa.DateTime),
    ]:
        op.add_column("cards", sa.Column(col, typ()))
    # Keep earlier user-authored cards, including duplicates, and reserve each existing question.
    connection = op.get_bind()
    seen = set()
    for cid, did, front in connection.exec_driver_sql(
        "SELECT id,deck_id,front FROM cards ORDER BY id"
    ):
        canonical = " ".join(unicodedata.normalize("NFKC", front).casefold().split())
        key = hashlib.sha256(canonical.encode()).hexdigest()
        if (did, key) not in seen:
            connection.exec_driver_sql(
                "UPDATE cards SET question_key=? WHERE id=?", (key, cid)
            )
            seen.add((did, key))
    for name, col in [("origin", "origin"), ("question", "question_key")]:
        op.create_index("ux_card_" + name, "cards", ["deck_id", col], unique=True)
    op.add_column("tasks", sa.Column("details", sa.JSON()))
    op.add_column("tasks", sa.Column("due_day", sa.String()))
    op.add_column(
        "tasks",
        sa.Column("status", sa.String(), nullable=False, server_default="accepted"),
    )
    op.execute(
        """UPDATE tasks SET due_day=date(due_at),
        details=json_object('timezone','UTC','original_date',due_at,'clock',
        CASE WHEN time(due_at)!='00:00:00' THEN strftime('%H:%M',due_at) END)
        WHERE due_at IS NOT NULL"""
    )
    op.create_index("ix_tasks_due_day", "tasks", ["due_day"])
    op.create_table(
        "local_generations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime,
            nullable=False,
            server_default=sa.func.current_timestamp(),
        ),
        sa.Column("model", sa.String, nullable=False),
        sa.Column("usage", sa.JSON, nullable=False),
    )
    op.create_table(
        "preferences",
        sa.Column("name", sa.String, primary_key=True),
        sa.Column("value", sa.JSON, nullable=False),
    )
    op.create_table(
        "suggestion_receipts", sa.Column("key", sa.String, primary_key=True)
    )
    op.create_table(
        "card_reviews",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime,
            nullable=False,
            server_default=sa.func.current_timestamp(),
        ),
        sa.Column(
            "card_id",
            sa.Integer,
            sa.ForeignKey("cards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("outcome", sa.String, nullable=False),
        sa.Column("due", sa.DateTime, nullable=False),
    )
    op.create_index("ix_card_reviews_card_id", "card_reviews", ["card_id"])


def downgrade():
    for table in (
        "card_reviews",
        "suggestion_receipts",
        "preferences",
        "local_generations",
    ):
        op.drop_table(table)
    for name, table in [
        ("ux_card_origin", "cards"),
        ("ux_card_question", "cards"),
        ("ix_tasks_due_day", "tasks"),
    ]:
        op.drop_index(name, table_name=table)
    for table, cols in [
        ("tasks", ["details", "due_day", "status"]),
        ("cards", ["origin", "question_key", "details", "due"]),
        ("decks", ["tags"]),
    ]:
        op.drop_index("ux_" + table + "_uid", table_name=table)
        for col in [*cols, "uid"]:
            op.drop_column(table, col)
