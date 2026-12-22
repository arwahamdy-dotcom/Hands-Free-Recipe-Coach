#!/bin/zsh
set -e
cd "${0:A:h}"
export PYTHONUTF8=1 YOLO_OFFLINE=true YOLO_AUTOINSTALL=false
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
py=.venv/bin/python
if [[ ! -x "$py" ]]; then
  if ! command -v python3.11 >/dev/null; then
    echo "Install Python 3.11 first, then open Start.command again."
    exit 1
  fi
  python3.11 -m venv .venv
fi
if [[ ! -f .venv/ready.txt || requirements.txt -nt .venv/ready.txt ]]; then
  echo "Installing dependencies. First launch needs internet."
  "$py" -m pip install -r requirements.txt
  touch .venv/ready.txt
fi
exec "$py" -u run.py --no-bluetooth "$@"
