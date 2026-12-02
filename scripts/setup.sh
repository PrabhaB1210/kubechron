#!/usr/bin/env bash
# One-time setup on Ubuntu (20.04 / 22.04 / 24.04) or WSL2 Ubuntu.
# Installs: Docker, kubectl, minikube, Ansible, the Python Kubernetes client,
# the kubernetes.core collection and jq. Safe to run more than once.
#     bash scripts/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> Installing base packages"
sudo apt-get update -qq
sudo apt-get install -y -qq curl ca-certificates python3-pip python3-venv jq conntrack >/dev/null

# ---------------------------------------------------------------- Docker ---
if ! command -v docker >/dev/null; then
  echo "==> Installing Docker"
  sudo apt-get install -y -qq docker.io >/dev/null
  sudo systemctl enable --now docker
fi
if ! groups "$USER" | grep -qw docker; then
  echo "==> Allowing $USER to use Docker without sudo"
  sudo usermod -aG docker "$USER"
  NEED_RELOGIN=1
fi
sudo systemctl start docker 2>/dev/null || true

ARCH=$(dpkg --print-architecture 2>/dev/null || echo amd64)

# --------------------------------------------------------------- kubectl ---
if ! command -v kubectl >/dev/null; then
  echo "==> Installing kubectl"
  curl -fsSLo /tmp/kubectl "https://dl.k8s.io/release/$(curl -fsSL https://dl.k8s.io/release/stable.txt)/bin/linux/${ARCH}/kubectl"
  sudo install -m 0755 /tmp/kubectl /usr/local/bin/kubectl
fi

# -------------------------------------------------------------- minikube ---
if ! command -v minikube >/dev/null; then
  echo "==> Installing minikube"
  curl -fsSLo /tmp/minikube "https://storage.googleapis.com/minikube/releases/latest/minikube-linux-${ARCH}"
  sudo install -m 0755 /tmp/minikube /usr/local/bin/minikube
fi

# --------------------------------------------------------------- Ansible ---
echo "==> Installing Ansible + Python Kubernetes client (in ~/.kubechron-venv)"
python3 -m venv "$HOME/.kubechron-venv"
"$HOME/.kubechron-venv/bin/pip" install -q --upgrade pip
"$HOME/.kubechron-venv/bin/pip" install -q ansible kubernetes
"$HOME/.kubechron-venv/bin/ansible-galaxy" collection install -r ansible/requirements.yml >/dev/null

echo
echo "Installed:"
echo "  docker   $(docker --version 2>/dev/null | cut -d' ' -f3 | tr -d ,)"
echo "  kubectl  $(kubectl version --client -o json 2>/dev/null | jq -r .clientVersion.gitVersion)"
echo "  minikube $(minikube version --short 2>/dev/null)"
echo "  ansible  $("$HOME/.kubechron-venv/bin/ansible" --version | head -1 | grep -o '[0-9.]*' | head -1)"
echo
if [ "${NEED_RELOGIN:-0}" = 1 ]; then
  echo "IMPORTANT: you were just added to the 'docker' group."
  echo "Log out and log back in (or reboot) once, then continue."
  echo
fi
echo "Next steps (in every new terminal, activate the tools first):"
echo "    source ~/.kubechron-venv/bin/activate"
echo "    cd ansible && ansible-playbook site.yml"
