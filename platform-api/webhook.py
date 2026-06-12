import hmac
import hashlib
import json
import os
import redis
from fastapi import Request, HTTPException
from models import get_app_by_repo, create_pipeline, update_pipeline_status

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "your-webhook-secret")
REDIS_URL      = os.getenv("REDIS_URL", "redis://localhost:6379")

redis_client = redis.from_url(REDIS_URL)

async def handle_webhook(request: Request, background_tasks):
    body = await request.body()

    # ── Step 1: Verify HMAC signature ──
    signature = request.headers.get("X-Hub-Signature-256", "")
    expected  = "sha256=" + hmac.new(
        WEBHOOK_SECRET.encode(),
        body,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=401, detail="Invalid signature")

    payload = json.loads(body)

    # ── Step 2: Only act on pushes to main ──
    ref = payload.get("ref", "")
    if ref != "refs/heads/main":
        return {"message": f"Ignored ref: {ref}"}

    # ── Step 3: Look up app in database ──
    repo_full_name = payload["repository"]["full_name"]
    app = get_app_by_repo(repo_full_name)

    if not app:
        return {"message": f"App not registered: {repo_full_name}"}

    commit_sha  = payload["after"]
    commit_msg  = payload["head_commit"]["message"]
    pusher      = payload["pusher"]["name"]

    print(f"🚀 Push received: {repo_full_name} @ {commit_sha[:8]} by {pusher}")

    # ── Step 4: Create pipeline record ──
    pipeline_id = create_pipeline(
        app_id=app["id"],
        commit_sha=commit_sha,
        commit_msg=commit_msg,
        pusher=pusher
    )

    # ── Step 5: Push job to Redis queue ──
    job = {
        "pipeline_id": pipeline_id,
        "app_id":      app["id"],
        "app_name":    app["name"],
        "repo_url":    app["repo_url"],
        "ecr_repo":    app["ecr_repo"],
        "namespace":   app["namespace"],
        "commit_sha":  commit_sha,
        "commit_msg":  commit_msg,
        "pusher":      pusher
    }

    redis_client.rpush("pipeline:queue", json.dumps(job))
    print(f"✅ Job queued: pipeline #{pipeline_id}")

    return {
        "message": "Pipeline triggered",
        "pipeline_id": pipeline_id,
        "commit": commit_sha[:8],
        "app": app["name"]
    }