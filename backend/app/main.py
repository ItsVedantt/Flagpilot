from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import Base, engine, ensure_sqlite_columns
from app.api.health import router as health_router
from app.api.flags import router as flags_router
from app.api.approvals import router as approvals_router
from app.api.advisor import router as advisor_router

# Create database tables and apply non-destructive column migrations upon startup
Base.metadata.create_all(bind=engine)
ensure_sqlite_columns()

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="FlagPilot API - Release Safety & Environment Control Center for Flagsmith"
)

# Configure CORS to allow frontend communication from Vite dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:3000",
        "http://127.0.0.1:3000"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers under /api namespace
app.include_router(health_router, prefix="/api")
app.include_router(flags_router, prefix="/api")
app.include_router(approvals_router, prefix="/api")
app.include_router(advisor_router, prefix="/api")

@app.get("/")
def root():
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs_url": "/docs",
        "health_check": "/api/health"
    }
