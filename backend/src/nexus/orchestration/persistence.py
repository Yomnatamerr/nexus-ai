from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy.engine import make_url

from nexus.platform.config import Settings


@contextmanager
def postgres_checkpointer(settings: Settings) -> Iterator[PostgresSaver]:
    """Open and initialize a PostgreSQL checkpointer for a long-lived app lifespan."""
    url = make_url(settings.database_url.get_secret_value()).set(drivername="postgresql")
    with PostgresSaver.from_conn_string(url.render_as_string(hide_password=False)) as saver:
        saver.setup()
        yield saver
