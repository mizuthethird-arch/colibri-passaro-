#!/bin/sh
# ./ws <command> [args]: run a command inside the docker-workspace (image coder-ws).
set -eu
[ $# -gt 0 ] || { echo "usage: ./ws <command> [args]" >&2; exit 2; }
export MSYS_NO_PATHCONV=1 # Git Bash on Windows: do not rewrite container paths
repo=$(cd "$(dirname "$0")" && { pwd -W 2>/dev/null || pwd; })
cmd_count=$#

# Options are appended after the command, then the command is rotated to the end.
set -- "$@" --rm -i --pull=never --network host -v "$repo:/repo" -w /repo
if [ -t 0 ] && [ -t 1 ]; then set -- "$@" -t; fi
if [ -e /dev/dri ]; then
    set -- "$@" --device /dev/dri
    # The video and render groups, by the ids that own the device nodes.
    for gid in $(stat -c %g /dev/dri/* | sort -u); do set -- "$@" --group-add "$gid"; done
fi
# Non-root always. On Linux use the caller's ids so files in the repo stay theirs.
if [ "$(uname)" = Linux ] && [ "$(id -u)" -ne 0 ]; then set -- "$@" --user "$(id -u):$(id -g)"; fi
if [ "${WS_DOCKER:-}" = 1 ]; then
    echo "ws: WARNING: mounting /var/run/docker.sock, which gives the container root-level control of Docker" >&2
    gid=0 # Docker Desktop: the socket is root:root and not visible here
    if [ -S /var/run/docker.sock ]; then gid=$(stat -c %g /var/run/docker.sock); fi
    set -- "$@" -v /var/run/docker.sock:/var/run/docker.sock --group-add "$gid"
fi
if [ -n "${MODELS_DIR:-}" ]; then set -- "$@" -v "$MODELS_DIR:/models"; fi
for name in ENGINE_MODE ENGINE_URL EXPERTS EXPERT_MAP DRAFT KV_FORMAT KV_PAGE_DIR \
    ROUTE_LOG TELEMETRY_SRC EVAL_SET $(env | sed -n 's/^\(COLI_[A-Za-z0-9_]*\)=.*/\1/p'); do
    if printenv "$name" >/dev/null; then set -- "$@" -e "$name"; fi
done
if [ -z "${ENGINE_URL:-}" ]; then
    port=8000
    if [ "${ENGINE_MODE:-}" = mock ]; then port=8001; fi
    set -- "$@" -e "ENGINE_URL=http://127.0.0.1:$port"
fi
set -- "$@" coder-ws

while [ "$cmd_count" -gt 0 ]; do
    set -- "$@" "$1"
    shift
    cmd_count=$((cmd_count - 1))
done
exec docker run "$@"
