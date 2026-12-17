#!/usr/bin/env bash
# Draait op de Oracle-server (Ubuntu 24.04). upload.bat roept dit na elke upload aan.
# De eerste keer installeert het Python, swap en de service; daarna alleen nieuwe pakketten + herstart.
set -euo pipefail
APP=/home/ubuntu/sensa-bot
cd "$APP"

if [ ! -d .venv ]; then
    echo "== Eerste keer: Python installeren =="
    sudo apt-get update -y
    sudo apt-get install -y python3-venv python3-pip fonts-dejavu-core
    python3 -m venv .venv
    .venv/bin/pip install -q --upgrade pip
fi

# 1 GB RAM is krap: 2 GB swap erbij zodat de bot niet crasht bij het tekenen van afbeeldingen
if ! swapon --show | grep -q .; then
    echo "== Swap aanmaken (2 GB) =="
    sudo fallocate -l 2G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile >/dev/null
    sudo swapon /swapfile
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

mkdir -p data
sed -i 's/\r$//' sensa/.env  # Windows-regeleinden weg, anders klopt het token niet
.venv/bin/pip install -q -r requirements.txt

sudo cp deploy/sensa.service /etc/systemd/system/sensa.service
sudo systemctl daemon-reload
sudo systemctl enable sensa >/dev/null 2>&1
sudo systemctl restart sensa
sleep 3
systemctl --no-pager status sensa | head -n 5
