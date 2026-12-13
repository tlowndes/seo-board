#!/usr/bin/env bash
# One-shot installer for the SEO board on an Ubuntu VM.
# Run from inside the seo-board folder:  bash install.sh
# Safe to re-run: it skips steps that are already done.
set -euo pipefail

cd "$(dirname "$0")"
say() { printf '\n== %s\n' "$1"; }

say "Installing Docker and Compose"
if ! command -v docker >/dev/null 2>&1; then
  sudo apt-get update -y
  sudo apt-get install -y docker.io docker-compose-v2 openssl
  sudo usermod -aG docker "$USER"
  NEED_RELOGIN=1
fi
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; fi

say "Ahrefs key"
if [ ! -f .env ]; then
  cp .env.example .env
fi
if grep -q 'PASTE_YOUR_KEY_HERE' .env; then
  read -r -s -p "Paste your Ahrefs API v3 key (input hidden): " KEY; echo
  [ -n "$KEY" ] || { echo "No key entered. Re-run the script."; exit 1; }
  sed -i "s|PASTE_YOUR_KEY_HERE|$KEY|" .env
  unset KEY
fi
chmod 600 .env

say "Login secrets (Authelia)"
if grep -q 'REPLACE_WITH_LONG_RANDOM_HEX' authelia/configuration.yml; then
  while grep -q 'REPLACE_WITH_LONG_RANDOM_HEX' authelia/configuration.yml; do
    sed -i "0,/REPLACE_WITH_LONG_RANDOM_HEX/s//$(openssl rand -hex 32)/" authelia/configuration.yml
  done
  echo "Generated three random secrets."
fi

if grep -q 'REPLACE_WITH_ARGON2_HASH' authelia/users_database.yml; then
  read -r -p "Your email for Authelia: " EMAIL
  read -r -s -p "Choose your login password (hidden): " PW; echo
  read -r -s -p "Type it again: " PW2; echo
  [ "$PW" = "$PW2" ] || { echo "Passwords did not match. Re-run the script."; exit 1; }
  HASH=$($DOCKER run --rm authelia/authelia:latest authelia crypto hash generate argon2 --password "$PW" \
        | grep -o '\$argon2id\$[^ ]*' | head -1)
  [ -n "$HASH" ] || { echo "Could not make a password hash."; exit 1; }
  sed -i "s|REPLACE_WITH_ARGON2_HASH|$HASH|; s|you@example.com|$EMAIL|" authelia/users_database.yml
  unset PW PW2 HASH
  echo "Saved your login."
fi

say "Starting the site"
$DOCKER compose up -d --build
$DOCKER compose ps

say "Firewall (ports 80 and 443)"
if command -v iptables >/dev/null 2>&1; then
  sudo iptables -C INPUT -m state --state NEW -p tcp --dport 80 -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
  sudo iptables -C INPUT -m state --state NEW -p tcp --dport 443 -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
  echo "Local firewall: ports 80 and 443 open. Also check the Oracle Security List allows TCP 80 and 443."
fi

say "Done"
echo "1. Check DNS: seo and auth .tomlowndes.co.uk must point at this VM's IP."
echo "2. Open https://seo.tomlowndes.co.uk and log in as tom."
echo "3. Get the 2FA code: cat authelia/notification.txt"
if [ "${NEED_RELOGIN:-0}" = 1 ]; then
  echo "Note: you were just added to the docker group. Log out and back in before using docker without sudo."
fi
