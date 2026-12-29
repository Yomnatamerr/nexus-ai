from collections.abc import Iterator
from contextlib import ExitStack, contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.store.postgres import PostgresStore
from sqlalchemy.engine import make_url

from nexus.platform.config import Settings


@contextmanager
def postgres_checkpointer(settings: Settings) -> Iterator[PostgresSaver]:
    """Open and initialize a PostgreSQL checkpointer for a long-lived app lifespan."""
    url = make_url(settings.database_url.get_secret_value()).set(drivername="postgresql")
    with PostgresSaver.from_conn_string(url.render_as_string(hide_password=False)) as saver:
        saver.setup()
        yield saver


@contextmanager
def postgres_graph_resources(settings: Settings):
    """Open the production checkpointer and cross-thread store for an app lifespan."""
    url = make_url(settings.database_url.get_secret_value()).set(drivername="postgresql")
    connection_string = url.render_as_string(hide_password=False)
    embedding_key = settings.memory_embedding_api_key or settings.openai_api_key
    index = None
    if embedding_key is not None:
        from langchain_openai import OpenAIEmbeddings

        index = {
            "dims": settings.memory_embedding_dimensions,
            "embed": OpenAIEmbeddings(
                model=settings.memory_embedding_model,
                dimensions=settings.memory_embedding_dimensions,
                api_key=embedding_key.get_secret_value(),
            ),
            "fields": ["content"],
        }
    with ExitStack() as stack:
        saver = stack.enter_context(PostgresSaver.from_conn_string(connection_string))
        store = stack.enter_context(PostgresStore.from_conn_string(connection_string, index=index))
        saver.setup()
        store.setup()
        yield saver, store, index is not None
