import os
import subprocess
import time
import yaml
import git
import requests

GITOPS_REPO_URL = os.getenv("GITOPS_REPO_URL")
GITOPS_REPO_DIR = os.getenv("GITOPS_REPO_DIR", "/tmp/gitops-config")
GITHUB_TOKEN    = os.getenv("GITHUB_TOKEN")
ARGOCD_URL      = os.getenv("ARGOCD_URL", "https://localhost:8080")
ARGOCD_TOKEN    = os.getenv("ARGOCD_TOKEN")

def update_gitops_config(app_name: str, image_tag: str):
    """Update image tag in gitops-config repo and push"""

    # Clone or pull gitops repo
    auth_url = GITOPS_REPO_URL.replace(
        "https://github.com",
        f"https://{GITHUB_TOKEN}@github.com"
    )

    if os.path.exists(GITOPS_REPO_DIR):
        repo = git.Repo(GITOPS_REPO_DIR)
        repo.remotes.origin.pull()
    else:
        repo = git.Repo.clone_from(auth_url, GITOPS_REPO_DIR)

    # Update values.yaml
    values_path = f"{GITOPS_REPO_DIR}/apps/{app_name}/values.yaml"

    with open(values_path, "r") as f:
        values = yaml.safe_load(f)

    old_tag = values["image"]["tag"]
    values["image"]["tag"] = image_tag

    with open(values_path, "w") as f:
        yaml.dump(values, f, default_flow_style=False)

    # Commit and push
    repo.index.add([values_path])
    repo.index.commit(
        f"deploy: {app_name} → {image_tag} [platform-bot]"
    )
    repo.remotes.origin.push()

    print(f"✅ GitOps updated: {app_name} {old_tag} → {image_tag}")
    return old_tag  # return old tag for rollback

def trigger_argocd_sync(app_name: str):
    """Trigger immediate Argo CD sync"""
    try:
        response = requests.post(
            f"{ARGOCD_URL}/api/v1/applications/{app_name}/sync",
            headers={
                "Authorization": f"Bearer {ARGOCD_TOKEN}",
                "Content-Type": "application/json"
            },
            json={"revision": "HEAD"},
            verify=False,  # self-signed cert
            timeout=30
        )
        if response.status_code == 200:
            print(f"✅ Argo CD sync triggered for {app_name}")
        else:
            print(f"⚠️  Argo CD sync returned {response.status_code}")
    except Exception as e:
        print(f"⚠️  Argo CD sync failed: {e} — Argo CD will auto-sync in 3min")

def wait_for_healthy(namespace: str, app_name: str, timeout: int = 300) -> bool:
    """Poll until deployment is healthy or timeout"""
    print(f"⏳ Waiting for {app_name} to be healthy (max {timeout}s)...")

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            result = subprocess.run([
                "kubectl", "rollout", "status",
                f"deployment/{app_name}",
                "-n", namespace,
                "--timeout=30s"
            ], capture_output=True, text=True)

            if result.returncode == 0:
                print(f"✅ {app_name} is healthy!")
                return True

        except Exception as e:
            print(f"⚠️  Health check error: {e}")

        time.sleep(10)

    print(f"❌ {app_name} did not become healthy in {timeout}s")
    return False

def deploy_to_cluster(job: dict, image_tag: str):
    """Full deploy: update gitops + trigger sync"""
    app_name = job["app_name"]
    update_gitops_config(app_name, image_tag)
    trigger_argocd_sync(app_name)

def rollback(job: dict, previous_tag: str):
    """Rollback by reverting image tag in gitops"""
    print(f"⏪ Rolling back {job['app_name']} to {previous_tag}...")
    update_gitops_config(job["app_name"], previous_tag)
    trigger_argocd_sync(job["app_name"])