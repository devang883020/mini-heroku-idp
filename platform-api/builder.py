import subprocess
import os
import boto3
import base64
import tempfile
import shutil

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")

def get_ecr_login(ecr_repo: str) -> str:
    """Get ECR auth token and login Docker"""
    account_id = ecr_repo.split(".")[0]
    ecr_client = boto3.client("ecr", region_name=AWS_REGION)

    token     = ecr_client.get_authorization_token()
    auth_data = token["authorizationData"][0]
    auth_token = base64.b64decode(auth_data["authorizationToken"]).decode()
    username, password = auth_token.split(":")
    registry = auth_data["proxyEndpoint"]

    subprocess.run([
        "docker", "login",
        "--username", username,
        "--password-stdin",
        registry
    ], input=password.encode(), check=True, capture_output=True)

    print(f"✅ Logged into ECR: {registry}")
    return registry

def clone_repo(repo_url: str, commit_sha: str, target_dir: str):
    """Clone repo at specific commit"""
    github_token = os.getenv("GITHUB_TOKEN")

    # Inject token into URL for private repos
    if github_token:
        repo_url = repo_url.replace(
            "https://github.com",
            f"https://{github_token}@github.com"
        )

    subprocess.run([
        "git", "clone",
        "--depth", "1",
        repo_url,
        target_dir
    ], check=True, capture_output=True)

    # Checkout exact commit
    subprocess.run([
        "git", "checkout", commit_sha
    ], cwd=target_dir, check=True, capture_output=True)

    print(f"✅ Cloned {repo_url} @ {commit_sha[:8]}")

def build_and_push(job: dict) -> str:
    """Build Docker image and push to ECR"""
    app_name   = job["app_name"]
    ecr_repo   = job["ecr_repo"]
    commit_sha = job["commit_sha"]
    repo_url   = job["repo_url"]

    # Use short SHA as image tag — immutable, traceable
    image_tag     = commit_sha[:8]
    full_image    = f"{ecr_repo}:{image_tag}"
    latest_image  = f"{ecr_repo}:latest"

    # Create temp directory for clone
    tmp_dir = tempfile.mkdtemp(prefix=f"build-{app_name}-")

    try:
        # 1. ECR login
        get_ecr_login(ecr_repo)

        # 2. Clone repo
        clone_repo(f"https://github.com/{repo_url}", commit_sha, tmp_dir)

        # 3. Build image
        print(f"🔨 Building {full_image}...")
        subprocess.run([
            "docker", "build",
            "-t", full_image,
            "-t", latest_image,
            tmp_dir
        ], check=True)

        # 4. Push both tags
        print(f"⬆️  Pushing {full_image}...")
        subprocess.run(["docker", "push", full_image], check=True)
        subprocess.run(["docker", "push", latest_image], check=True)

        print(f"✅ Pushed: {full_image}")
        return image_tag

    finally:
        # Always clean up temp dir
        shutil.rmtree(tmp_dir, ignore_errors=True)