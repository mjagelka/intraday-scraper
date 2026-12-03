"""FastAPI application: a small read API over the stored market prices."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from energy_platform.api.routes import health, prices
from energy_platform.config import get_settings
from energy_platform.database.session import create_engine, create_session_factory
from energy_platform.logging_config import configure_logging


def create_app(session_factory: async_sessionmaker[AsyncSession] | None = None) -> FastAPI:
    """Build the app. ``session_factory`` is injectable for tests; otherwise built from settings."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = None
        if session_factory is None:
            settings = get_settings()
            configure_logging(settings.log_level)
            engine = create_engine(settings.database_url)
            app.state.session_factory = create_session_factory(engine)
        yield
        if engine is not None:
            await engine.dispose()

    app = FastAPI(title="Energy platform API", version="0.1.0", lifespan=lifespan)
    if session_factory is not None:
        app.state.session_factory = session_factory
    app.include_router(health.router)
    app.include_router(prices.router, prefix="/api/v1")
    return app


app = create_app()  # module-level app for uvicorn; the database engine is built at startup


def main() -> None:
    settings = get_settings()
    uvicorn.run(app, host=settings.api_host, port=settings.api_port, log_config=None)


if __name__ == "__main__":
    main()
