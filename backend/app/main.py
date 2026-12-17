"""Starts the backend. Run with:  uvicorn app.main:app --reload"""
from fastapi import FastAPI

from app.core.router import campus_router, safety_router

app = FastAPI(title="AI Smart & Safe Campus API", version="0.1.0")

app.include_router(campus_router)
app.include_router(safety_router)
# Later steps add: education, wellbeing and safety routers.


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}
