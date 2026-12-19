# Shared by start.sh and stop.sh. Reads ./.env, fills in defaults and exports what the upstream recipe reads.
if [[ -f .env ]]; then set -a; source ./.env; set +a; fi

UPSTREAM_REPO=${UPSTREAM_REPO:-https://github.com/MiaAI-Lab/Inkling-2-Small-DGX-Sparks.git}
UPSTREAM_REF=${UPSTREAM_REF:-5afbcadbda186aba19dd33fb565f8b96330102de}
HF_REPO=${HF_REPO:-Mia-AiLab/Inkling-2-Small-EXL3-2.55bpw}
WORKER=${WORKER:-}
MODELS=${MODELS:-$HOME/models/hf}
MODEL_DIR=${MODEL_DIR:-$MODELS/Inkling-2-Small-EXL3-2.55bpw-g28}
WORKER_MODEL_DIR=${WORKER_MODEL_DIR:-${WORKER_MODELS:+$WORKER_MODELS/${MODEL_DIR##*/}}}
WORKER_MODEL_DIR=${WORKER_MODEL_DIR:-$MODEL_DIR}
SSH_OPTS=${SSH_OPTS:--o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new}

# The address the worker reaches this Spark on: the source address of the route to the worker.
if [[ -z "${MASTER_ADDR:-}" && -n "$WORKER" ]]; then
  _ip=$(getent ahostsv4 "${WORKER#*@}" | awk 'NR == 1 { print $1 }')
  MASTER_ADDR=$(ip -4 route get "${_ip:-0.0.0.0}" 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p')
  unset _ip
fi

# What the upstream recipe reads. The weights are a local copy on each Spark, so no NFS export or sudo is needed.
export HF_REPO MODEL_DIR WORKER_MODEL_DIR SSH_OPTS MASTER_ADDR
export WORKER1=$WORKER TP=2 WORKER_WEIGHTS=check AUTO_DOWNLOAD=0 STOP_WORKERS=active
export HOST=${BIND:-127.0.0.1} PORT=${PORT:-8888}

fetch_upstream() {
  if [[ ! -d upstream/.git ]]; then
    git init -q upstream && git -C upstream remote add origin "$UPSTREAM_REPO"
  fi
  if [[ "$(git -C upstream rev-parse HEAD 2>/dev/null)" != "$UPSTREAM_REF" ]]; then
    git -C upstream fetch -q --depth 1 origin "$UPSTREAM_REF" && git -C upstream checkout -q --detach FETCH_HEAD
  fi
}
