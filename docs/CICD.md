# Git, Docker Hub and Jenkins (CI/CD)

```
 git push ──► Jenkins ──► agent POD (python + kaniko + kubectl)
                              │ 1 Test   : pytest
                              │ 2 Build  : Kaniko builds backend / frontend / worker
                              │ 3 Push   : images -> Docker Hub  (tag <build>-<commit>)
                              └ 4 Deploy : kubectl set image -> rolling update, zero downtime
```
Jenkins itself is a pod. It runs **no builds on the controller** (`numExecutors: 0`). For every build it asks
Kubernetes for a fresh agent pod, which you can watch appear and disappear on **Dashboard -> Orchestration**.
The **CI/CD** page shows the pipeline, the latest builds, and which image/build/commit is live.

## One-time setup

1. **GitHub**: create an empty repo, then `bash scripts/git-setup.sh https://github.com/<you>/kubechron.git`
2. **Docker Hub**: create a *public* repository namespace (your username) and an **access token**
   (Account settings -> Personal access tokens -> Read & Write). Public repos mean the cluster needs no pull secret.
3. **Secrets** (never commit them):
   ```bash
   cd ansible
   cp secrets.yml.example secrets.yml     # set dockerhub_token, jenkins_admin_password (and smtp_* if used)
   ansible-vault encrypt secrets.yml
   ```
4. **Give minikube more memory** (Jenkins + build pods need it): `minikube delete && minikube start --memory=6144 --cpus=4`
   (or set `minikube_memory: 6144` in `group_vars/all.yml`).
5. **Deploy everything** (builds locally, pushes to Docker Hub, cluster pulls from Docker Hub, Jenkins as a pod):
   ```bash
   docker login -u <you>                         # or let Ansible log in with dockerhub_token
   ansible-playbook site.yml --ask-vault-pass \
     -e image_builder=dockerhub -e dockerhub_user=<you> \
     -e git_repo_url=https://github.com/<you>/kubechron \
     -e jenkins_enabled=true
   ```
6. **Open Jenkins**: `kubectl port-forward -n kubechron svc/jenkins 8081:8080` -> http://localhost:8081
   (user `admin`, password = `jenkins_admin_password`). The `kubechron` pipeline job and the `dockerhub`
   credential already exist (Jenkins Configuration as Code, `jenkins/casc.yaml`).
7. Click **Build Now** once. After that every `git push` to `main` is picked up within 2 minutes (SCM polling).
   (A GitHub webhook would make it instant but needs a publicly reachable Jenkins.)

## Green ticks on GitHub (commit status)
Every build reports back to GitHub: a yellow dot while it runs, then a green tick or a red cross next to
the commit (repo page, Commits, Pull requests). `scripts/github-status.py` calls GitHub's commit-status API;
the `Jenkinsfile` runs it after Checkout (pending) and in `post` (success / failure).
It needs a GitHub token allowed to write commit statuses (classic token: `repo` scope; fine-grained:
*Commit statuses: Read and write*) as `github_token` in `secrets.yml`. It reaches the build pod through the
`jenkins-secrets` Secret, so no Jenkins restart is needed. Without a token the builds still run, just without ticks.

## Daily flow
```bash
git add -A && git commit -m "change the attendance threshold" && git push
# Jenkins builds -> Docker Hub -> rolling update.   Dashboard -> CI/CD shows build #N and the commit.
```

## What each file does
| File | Role |
|---|---|
| `Jenkinsfile` | the pipeline: agent pod template, Test, Build & push (Kaniko), Deploy (kubectl) |
| `jenkins/Dockerfile`, `plugins.txt`, `casc.yaml` | Jenkins image with plugins + configuration baked in |
| `ansible/roles/deploy/templates/10-jenkins.yaml.j2` | Jenkins Deployment, Services, PVC, ServiceAccount + least-privilege Role |
| `ansible/roles/build/tasks/main.yml` | `image_builder: dockerhub` -> docker build + push |
| `tests/` | the unit tests the Test stage runs (`python -m pytest -q tests`) |

## Troubleshooting
* **ImagePullBackOff** after switching to Docker Hub: the repositories must be public, and the username in
  `dockerhub_user` must match. Check Orchestration -> pod state.
* **Jenkins build stuck "waiting for agent"**: not enough memory/quota. Increase minikube memory; look at
  `kubectl get events -n kubechron`.
* **Kaniko `UNAUTHORIZED`**: the `dockerhub` credential has a wrong token. Re-run Ansible with the right
  `dockerhub_token` (the Jenkins pod restarts with the new secret).
* **CI/CD page says "job not found"**: the pipeline has not been created yet - check `git_repo_url` was set
  and open Jenkins -> Manage Jenkins -> System Log.
