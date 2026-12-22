from alembic import context

import app.models  # noqa: F401
from app.database.session import Base, engine
from migrations.filters import include_object

target_metadata = Base.metadata

def run_migrations_online():
    with engine.connect() as conn:
        context.configure(
            connection=conn,
            target_metadata=target_metadata,
            render_as_batch=True,
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()

run_migrations_online()
