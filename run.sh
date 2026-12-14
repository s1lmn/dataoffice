#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
export NEXT_TELEMETRY_DISABLED=1
: "${PYTHON:=python3.12}"
: "${PORT:=8030}"
"$PYTHON" -c 'import sys; assert sys.version_info[:2] == (3,12), "Python 3.12 required"'
node -e 'if (Number(process.versions.node.split(".")[0]) < 22) throw Error("Node 22+ required")'
command -v tesseract >/dev/null || { echo 'Install Tesseract and its English + Russian models first'; exit 1; }
test -x .venv/bin/python || "$PYTHON" -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
(cd web && npm ci --no-fund --no-audit && npm run build)
exec .venv/bin/python -m uvicorn dataoffice.api:app --host 127.0.0.1 --port "$PORT" --no-access-log --no-proxy-headers
