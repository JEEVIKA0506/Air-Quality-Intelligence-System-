import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.dependencies import runtime
from app.api.routes_core import router as core_router
from app.api.routes_ml import router as ml_router
from app.api.routes_ops import router as ops_router
from app.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("airsense")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting AirSense AI Backend (SIMULATION MODE)...")
    runtime.initialize()
    yield
    logger.info("Shutting down AirSense AI Backend.")


app = FastAPI(
    title="AirSense AI – Synthetic Environmental Intelligence API",
    description=(
        "Stage 1 Pilot Prototype for Multi-Location Air Quality Prediction, "
        "CPCB AQI Calculation, Anomaly Detection, and Explainable AI using Synthetic Data."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s: %s", request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error in AirSense AI simulation backend.",
            "error": str(exc),
            "simulation_mode": True,
        },
    )


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "initialized": runtime.initialized,
    }


app.include_router(core_router)
app.include_router(ml_router)
app.include_router(ops_router)
