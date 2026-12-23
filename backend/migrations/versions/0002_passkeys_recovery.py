"""passkeys and recovery codes. BACK UP FIRST (Settings > Backup, or `python -m app.cli backup`) before running `alembic upgrade head`."""
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    import app.models_auth_ext as m
    for t in (m.PasskeyCredential.__table__, m.RecoveryCodeSet.__table__):
        t.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    import app.models_auth_ext as m
    for t in (m.RecoveryCodeSet.__table__, m.PasskeyCredential.__table__):
        t.drop(bind=op.get_bind(), checkfirst=True)
