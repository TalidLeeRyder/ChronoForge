from sqlalchemy import create_engine

from alembic import context
from chronoforge.storage.db import load_settings, url

load_settings()
from chronoforge.storage.tables import metadata

with create_engine(url()).connect() as conn:
    context.configure(connection=conn, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()
