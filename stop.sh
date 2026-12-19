#!/usr/bin/env bash
# Stop the server that ./start.sh started, on both Sparks, and free its memory.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
source ./settings.sh
[[ -x upstream/stop.sh ]] || { echo "Nothing to stop: ./start.sh has not run here yet"; exit 0; }
cd upstream
exec ./stop.sh "$@"
