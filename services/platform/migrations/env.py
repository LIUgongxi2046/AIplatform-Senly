import os

from alembic import context
from sqlalchemy import create_engine


def run_migrations() -> None:
    engine = create_engine(os.environ["SENLY_DATABASE_URL"], hide_parameters=True)
    with engine.connect() as connection:
        context.configure(
            connection=connection, include_schemas=True, transaction_per_migration=True
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations()
