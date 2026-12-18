"""Alembic setup: uses the same database settings and models as the app."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

import app.core.models  # noqa: F401  (registers the core tables)
import app.education.models  # noqa: F401  (registers the education tables)
import app.safety.models  # noqa: F401  (registers the safety tables)
import app.wellbeing.models  # noqa: F401  (registers the wellbeing tables)
from app.config import settings
from app.database import Base

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Our tables live in schemas: core, safety, education and wellbeing.
MANAGED_SCHEMAS = {"core", "safety", "education", "wellbeing"}


def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table":
        return obj.schema in MANAGED_SCHEMAS
    return True


def run_migrations_online() -> None:
    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata,
                          include_schemas=True, include_object=include_object)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
