import asyncio
import sys


def configure_asyncio_policy() -> None:
    """Use the Windows selector loop required by psycopg's async connections."""
    if sys.platform != "win32":
        return
    selector_policy = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
    if selector_policy is not None and not isinstance(
        asyncio.get_event_loop_policy(), selector_policy
    ):
        asyncio.set_event_loop_policy(selector_policy())


def create_selector_event_loop(use_subprocess: bool = False) -> asyncio.AbstractEventLoop:
    """Uvicorn loop factory for Windows deployments using async psycopg."""
    if sys.platform == "win32":
        return asyncio.SelectorEventLoop()
    return asyncio.new_event_loop()
