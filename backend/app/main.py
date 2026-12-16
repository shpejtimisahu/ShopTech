import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.core.config import settings
from app.db.base import init_db
from app.routers import user, auth, product, cart, order, recommendations, stats


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # create tables and the default admin on startup
    yield


app = FastAPI(title="ShopTech API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

app.include_router(user.router)
app.include_router(auth.router)
app.include_router(product.router)
app.include_router(cart.router)
app.include_router(order.router)
app.include_router(recommendations.router)
app.include_router(stats.router)

@app.get("/")
def root():
    return {"message": "ShopTech API is running", "docs": "/docs"}
