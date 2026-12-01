"""Make the SQLite recording cascade visible to SQLAlchemy schema reflection."""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = depends_on = None

NAMING = {"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}


def upgrade():
    # SQLite enforces the inline cascade in 0003, but SQLAlchemy cannot reflect
    # its delete rule. Rebuild the table with an equivalent named constraint.
    with op.batch_alter_table("jobs", recreate="always", naming_convention=NAMING) as batch:
        batch.drop_constraint("fk_jobs_recording_id_recordings", type_="foreignkey")
        batch.create_foreign_key("fk_jobs_recording_id_recordings", "recordings",
                                 ["recording_id"], ["id"], ondelete="CASCADE")


def downgrade():
    # Both representations enforce identical behavior at revision 0003.
    pass
