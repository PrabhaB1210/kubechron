#!/usr/bin/env bash
# Put the project under Git and push it to GitHub (Jenkins pulls from there).
#   1. Create an EMPTY repository on GitHub (no README), e.g. https://github.com/<you>/kubechron
#   2. bash scripts/git-setup.sh https://github.com/<you>/kubechron.git
set -euo pipefail
cd "$(dirname "$0")/.."
REMOTE="${1:?usage: bash scripts/git-setup.sh <github-repo-url>}"
[ -d .git ] || git init -b main
git config user.name  >/dev/null 2>&1 || git config user.name  "$(read -rp 'Git user name: ' n; echo "$n")"
git config user.email >/dev/null 2>&1 || git config user.email "$(read -rp 'Git e-mail: ' e; echo "$e")"
git remote get-url origin >/dev/null 2>&1 && git remote set-url origin "$REMOTE" || git remote add origin "$REMOTE"
git add -A
git diff --cached --quiet || git commit -m "KubeChron: campus data operations on Kubernetes"
git push -u origin main
echo
echo "Pushed. Now tell the platform where the repo is:"
echo "  cd ansible && ansible-playbook site.yml -e git_repo_url=${REMOTE%.git}"
