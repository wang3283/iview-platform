#!/usr/bin/env bash
# Start the model service. The API key must equal EMVIEW_XAL_API_KEY of the iView back end.
#   XANYLABELING_API_KEY=... bash run.sh [install-folder]   (optional: XAL_HOST, XAL_PORT)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-$HERE/X-AnyLabeling-Server}"
: "${XANYLABELING_API_KEY:?Set XANYLABELING_API_KEY to the same value as EMVIEW_XAL_API_KEY}"
cd "$TARGET"
exec x-anylabeling-server --config configs/server.yaml --host "${XAL_HOST:-0.0.0.0}" --port "${XAL_PORT:-8008}"
