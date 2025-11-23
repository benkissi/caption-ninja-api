from fastapi import FastAPI
from .routes.v1.router import router as v1_router

app = FastAPI()

# Include versioned routers
app.include_router(v1_router)
