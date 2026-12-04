#!/usr/bin/env python3
"""Report the Jenkins build to GitHub as a commit status: a yellow dot while it runs,
a green tick or a red cross when it ends.

    python scripts/github-status.py <pending|success|failure|error> "<description>"

Needs GITHUB_TOKEN (a token allowed to write commit statuses); without it, it does nothing.
Never fails the build: if GitHub cannot be reached, it only prints a warning.
"""
import json
import os
import re
import sys
import urllib.request


def main() -> int:
    if len(sys.argv) < 3 or sys.argv[1] not in ("pending", "success", "failure", "error"):
        print("usage: github-status.py <pending|success|failure|error> <description>")
        return 0
    state, description = sys.argv[1], sys.argv[2]

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("GITHUB_TOKEN not set - no GitHub commit status")
        return 0
    repo = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?/*$", os.environ.get("REPO_URL", ""))
    sha = os.environ.get("GIT_FULL", "").strip()
    if not repo or not sha:
        print("repository or commit unknown - no GitHub commit status")
        return 0

    owner, name = repo.group(1), repo.group(2)
    job, build = os.environ.get("JOB_NAME", "kubechron"), os.environ.get("BUILD_NUMBER", "")
    body = {
        "state": state,
        "context": "Jenkins / kubechron",
        "description": description[:140],
        # Jenkins is reached through `kubectl port-forward ... 8081:8080` on the laptop
        "target_url": f"http://localhost:8081/job/{job}/{build}/",
    }
    api = os.environ.get("GITHUB_API", "https://api.github.com").rstrip("/")
    req = urllib.request.Request(
        f"{api}/repos/{owner}/{name}/statuses/{sha}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "kubechron-jenkins",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"GitHub status '{state}' set on {owner}/{name}@{sha[:7]} (HTTP {resp.status})")
    except Exception as exc:  # GitHub being unreachable must never fail the build
        print(f"WARNING: could not set the GitHub status: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
