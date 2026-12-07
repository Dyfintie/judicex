#!/bin/sh
set -eu

start_tailnet() (
    umask 077
    state_dir=/data/tailscale
    socket=/tmp/judicex-tailscaled.sock
    mkdir -p "$state_dir" || exit 1
    env -u TS_AUTHKEY tailscaled --tun=userspace-networking --socket="$socket" \
        --state="$state_dir/tailscaled.state" \
        --outbound-http-proxy-listen=127.0.0.1:1055 &
    for attempt in 1 2 3 4 5; do
        [ ! -S "$socket" ] || break
        sleep 1
    done

    set --
    if [ -n "${TS_AUTHKEY:-}" ]; then
        key_file=$(mktemp)
        trap 'rm -f "$key_file"' EXIT
        printf '%s' "$TS_AUTHKEY" > "$key_file"
        set -- "--auth-key=file:$key_file"
    fi
    tailscale --socket="$socket" up --hostname=judicex-railway \
        --accept-dns=false --timeout=20s "$@" >/dev/null 2>&1
)

if [ "${JUDICEX_TAILSCALE:-}" = 1 ]; then
    if start_tailnet; then
        echo "Judicex joined Tailscale."
    else
        echo "Judicex could not join Tailscale. Check the cloud device and enrollment key." >&2
    fi
fi
unset TS_AUTHKEY

exec gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers 1 --threads 16 --timeout 70 deploy.web:app
