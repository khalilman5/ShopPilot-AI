import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from sqlite3 import Error as SQLiteError

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.business import router as business_router
from .api.copilot import router as copilot_router
from .api.knowledge import router as knowledge_router
from .database.sqlite import DEFAULT_DATABASE, initialize
from .services.documents import DocumentError, MAX_BYTES
from .services.knowledge import Library


def create_app(database_path: Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        path = database_path or Path(os.getenv("SHOPPILOT_DB_PATH", DEFAULT_DATABASE))
        initialize(path)
        app.state.database_path = path
        app.state.library = Library(path)
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="indexer") as executor:
            app.state.indexer = executor
            app.state.library.resume(executor)
            yield

    app = FastAPI(title="ShopPilot AI API", version="2.0.0", lifespan=lifespan)

    @app.middleware("http")
    async def upload_limit(request: Request, call_next):
        if request.method == "POST" and request.url.path.rstrip("/").endswith("/documents"):
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 9 or int(length) > MAX_BYTES + 65536:
                return JSONResponse({"detail": "fileTooLarge"}, 413)
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )
    app.include_router(business_router)
    app.include_router(copilot_router)
    app.include_router(knowledge_router)

    @app.exception_handler(DocumentError)
    async def document_error(request: Request, exc: DocumentError):
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})

    @app.exception_handler(SQLiteError)
    async def database_error(request: Request, exc: SQLiteError):
        return JSONResponse(
            status_code=503, content={"detail": "Local storage is unavailable. Please retry."}
        )

    @app.get("/")
    def home():
        return {"message": "Welcome to ShopPilot AI 2.0"}

    @app.get("/api/health", tags=["Health"])
    def health():
        return {"status": "ok", "application": "ShopPilot AI", "version": "2.0"}

    return app


app = create_app()
