from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import os
from webhook import handle_webhook
from models import init_db, get_app_by_repo, get_all_apps, get_pipelines
from register import register_app_handler

app = FastAPI(
    title="Mini Heroku - Internal Developer Platform",
    description="Platform API for automated app deployment",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup():
    init_db()
    print("✅ Platform API started")
    print("✅ Database initialized")

@app.get("/")
async def root():
    return {
        "platform": "Mini Heroku IDP",
        "version": "1.0.0",
        "status": "running"
    }

@app.get("/health")
async def health():
    return {"status": "ok"}

# ── Webhook endpoint — GitHub calls this on every push ──
@app.post("/webhook")
async def webhook(request: Request, background_tasks: BackgroundTasks):
    return await handle_webhook(request, background_tasks)

# ── App registration ──
@app.post("/apps/register")
async def register(payload: dict):
    return await register_app_handler(payload)

# ── Status endpoints ──
@app.get("/apps")
async def list_apps():
    apps = get_all_apps()
    return {"apps": apps}

@app.get("/apps/{app_name}/status")
async def app_status(app_name: str):
    app = get_app_by_repo(app_name)
    if not app:
        raise HTTPException(status_code=404, detail="App not found")
    pipelines = get_pipelines(app["id"], limit=5)
    return {
        "app": app,
        "recent_pipelines": pipelines
    }

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)