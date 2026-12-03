#!/bin/bash
set -e
cd /opt/webapp/app
sudo -H -u webapp git pull origin master
sudo -H -u webapp /opt/webapp/.venv/bin/pip install -r requirements.txt
sudo systemctl restart webapp
sleep 2
curl -sf localhost:8000/health && echo " deploy ok"