import redis
import json
import os
import time
from datetime import datetime
from models import init_db, update_pipeline_status
from builder import build_and_push
from deployer import deploy_to_cluster, wait_for_healthy, rollback

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

redis_client = redis.from_url(REDIS_URL)

def run_pipeline(job: dict):
    pipeline_id = job["pipeline_id"]
    app_name    = job["app_name"]
    commit_sha  = job["commit_sha"]
    start_time  = time.time()

    print(f"\n{'='*50}")
    print(f"🚀 Pipeline #{pipeline_id} started")
    print(f"   App:    {app_name}")
    print(f"   Commit: {commit_sha[:8]}")
    print(f"{'='*50}")

    # Track previous image tag for rollback
    previous_tag = "latest"

    try:
        # ── Step 1: Build + push Docker image to ECR ──
        print(f"\n📦 Step 1/3: Building image...")
        update_pipeline_status(pipeline_id, "building")
        image_tag = build_and_push(job)
        print(f"✅ Image built: {image_tag}")

        # ── Step 2: Deploy via GitOps (update values.yaml) ──
        print(f"\n🚢 Step 2/3: Deploying via Argo CD...")
        update_pipeline_status(pipeline_id, "deploying")
        deploy_to_cluster(job, image_tag)
        print(f"✅ GitOps config updated, Argo CD syncing...")

        # ── Step 3: Wait for healthy ──
        print(f"\n⏳ Step 3/3: Waiting for health check...")
        is_healthy = wait_for_healthy(job["namespace"], app_name)

        if is_healthy:
            duration = int(time.time() - start_time)
            update_pipeline_status(pipeline_id, "success", duration)
            print(f"\n🎉 Pipeline #{pipeline_id} SUCCEEDED in {duration}s")
            print(f"   App {app_name} is live!")
        else:
            raise Exception("Health check failed after 5 minutes")

    except Exception as e:
        duration = int(time.time() - start_time)
        print(f"\n❌ Pipeline #{pipeline_id} FAILED: {e}")
        print(f"   Rolling back {app_name} to {previous_tag}...")

        try:
            rollback(job, previous_tag)
            update_pipeline_status(pipeline_id, "failed_rolled_back", duration)
            print(f"✅ Rollback complete")
        except Exception as rb_err:
            print(f"❌ Rollback also failed: {rb_err}")
            update_pipeline_status(pipeline_id, "failed", duration)

def main():
    init_db()
    print("🔄 Worker started — waiting for jobs...")
    print(f"   Redis: {REDIS_URL}")

    while True:
        try:
            # BLPOP blocks until job arrives — zero CPU when idle
            result = redis_client.blpop("pipeline:queue", timeout=30)

            if result:
                _, job_json = result
                job = json.loads(job_json)
                run_pipeline(job)

        except redis.exceptions.ConnectionError:
            print("⚠️  Redis connection lost, retrying in 5s...")
            time.sleep(5)
        except Exception as e:
            print(f"⚠️  Worker error: {e}")
            time.sleep(2)

if __name__ == "__main__":
    main()