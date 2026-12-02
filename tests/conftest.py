from app.core.asyncio_compat import configure_asyncio_policy

# psycopg's async checkpointer requires a selector loop on Windows.
configure_asyncio_policy()
