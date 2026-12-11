#!/bin/sh
# Preparação única do servidor (Ubuntu 24.04). Corrido automaticamente pelo GitHub Actions na 1.ª instalação.
set -eu
if ! command -v docker >/dev/null 2>&1; then
  apt-get update -y
  apt-get install -y ca-certificates curl ufw unattended-upgrades
  curl -fsSL https://get.docker.com | sh
fi
# Firewall: só SSH e web
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw --force enable
# Atualizações de segurança automáticas
dpkg-reconfigure -f noninteractive unattended-upgrades || true
mkdir -p /opt/godrive && chmod 700 /opt/godrive
