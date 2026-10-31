from contextlib import contextmanager
from langgraph.checkpoint.postgres import PostgresSaver
from app.core.config import settings


@contextmanager
def get_postgres_checkpointer():
    """
    Context manager yielding an active PostgresSaver connected to the isolated database.
    Uses POSTGRES_RAW_URI (postgresql://...) required by psycopg/PostgresSaver.
    """
    with PostgresSaver.from_conn_string(settings.POSTGRES_RAW_URI) as checkpointer:
        yield checkpointer


def setup_checkpointer():
    """Initializes LangGraph checkpoint tables (checkpoints, checkpoint_blobs, etc.)."""
    with PostgresSaver.from_conn_string(settings.POSTGRES_RAW_URI) as checkpointer:
        checkpointer.setup()
