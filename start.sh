#!/usr/bin/env bash
# Serve Thinking Machines' Inkling 2 Small (594B) on two NVIDIA DGX Sparks.
# This is a thin launcher around Mia AI Lab's TensorFold recipe, pinned to one commit:
#   https://github.com/MiaAI-Lab/Inkling-2-Small-DGX-Sparks
# It fetches that recipe, downloads the 2.55-bit EXL3 checkpoint, copies it to the second Spark
# and starts the server. Run it on the Spark that will serve the API.
#
# Usage: WORKER=user@second-spark ./start.sh       Settings (environment or ./.env, KEY=value):
#   WORKER=user@host       SSH target of the second Spark, key-based login (required)
#   MASTER_ADDR=           this Spark's address on the link to the worker (found automatically)
#   PORT=8888              port on this machine
#   BIND=127.0.0.1         address to listen on (0.0.0.0 opens it to your network; there is no API key)
#   MODELS=~/models/hf     folder the checkpoint is kept in, on both Sparks
#   WORKER_MODELS=         the same folder on the worker, if its path differs
#   CONTEXT, PARALLEL, DRAFTS, VISION, REASONING_EFFORT ...  passed to the recipe unchanged; see its README
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
source ./settings.sh

[[ -n "$WORKER" ]] || { echo "Set WORKER to the second Spark's SSH target, for example WORKER=me@192.168.100.11" >&2; exit 1; }
ssh $SSH_OPTS "$WORKER" true || { echo "Cannot reach $WORKER over SSH without a password. Run: ssh-copy-id $WORKER" >&2; exit 1; }

echo "[1/4] Recipe: $UPSTREAM_REPO at ${UPSTREAM_REF:0:7}"
fetch_upstream

echo "[2/4] Checkpoint on this Spark: $MODEL_DIR"
if [[ -f "$MODEL_DIR/.download-complete" ]]; then
  echo "      Found"
else
  command -v hf >/dev/null || { echo "The 'hf' command is missing: pip install -U huggingface_hub" >&2; exit 1; }
  echo "      Downloading $HF_REPO (about 188 GiB). An interrupted download resumes."
  hf download "$HF_REPO" --local-dir "$MODEL_DIR"
  touch "$MODEL_DIR/.download-complete"
fi

echo "[3/4] Checkpoint on $WORKER: $WORKER_MODEL_DIR"
ssh $SSH_OPTS "$WORKER" mkdir -p "$WORKER_MODEL_DIR"
rsync -a --partial --exclude .cache --info=progress2 -e "ssh $SSH_OPTS" "$MODEL_DIR/" "$WORKER:$WORKER_MODEL_DIR/"

echo "[4/4] Starting the server (the first run builds the engine image, which takes a while)"
cd upstream
exec ./start.sh "$@"
