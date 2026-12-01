#!/usr/bin/env bash
# Installe fab-dash comme service systemd pour l'utilisateur courant.
# Usage : ./install.sh            (depuis le dossier de fab-dash)
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
USER_NAME="${SUDO_USER:-$(id -un)}"

command -v python3 >/dev/null || { echo "python3 is required / python3 est requis"; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' || { echo "Python 3.9+ is required / Python 3.9+ est requis"; exit 1; }
command -v docker >/dev/null || echo "warning: docker not found (services and Updates need it)"
command -v nvidia-smi >/dev/null || echo "warning: nvidia-smi not found (GPU cards will stay empty)"
id -nG "$USER_NAME" | grep -qw docker || echo "warning: $USER_NAME is not in the docker group: sudo usermod -aG docker $USER_NAME"

cd "$DIR"
[ -f config.json ] || { cp config.example.json config.json; echo "config.json created from config.example.json"; }
if [ ! -f .env ]; then
  PW="$(python3 -c 'import secrets; print(secrets.token_urlsafe(12))')"
  printf 'DASH_SETTINGS_PASSWORD=%s\n' "$PW" > .env
  chmod 600 .env
  echo "Settings password (saved in .env): $PW"
fi
mkdir -p data

sed -e "s#@USER@#$USER_NAME#g" -e "s#@DIR@#$DIR#g" fab-dash.service | sudo tee /etc/systemd/system/fab-dash.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now fab-dash
sudo systemctl restart fab-dash
PORT="$(python3 -c 'import json; print(json.load(open("config.json")).get("port", 8095))')"
echo "fab-dash is running: http://127.0.0.1:$PORT"
