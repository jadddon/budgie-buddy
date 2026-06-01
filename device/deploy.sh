#!/usr/bin/env bash
# Sync device-side code + faces to the Pi.
#
# Usage:
#     ./deploy.sh                # rsync code/faces, no service touch
#     ./deploy.sh --install      # also install/refresh the systemd unit
#     ./deploy.sh --restart      # rsync + restart the service
#
# Assumes SSH key auth to jadddon@budgie.local (set up earlier in the
# project; if not, run `ssh-copy-id jadddon@budgie.local` once).
set -euo pipefail

PI_USER="jadddon"
PI_HOST="budgie.local"
PI="${PI_USER}@${PI_HOST}"

DEVICE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

INSTALL_SERVICE=0
RESTART_SERVICE=0
for arg in "$@"; do
  case "$arg" in
    --install) INSTALL_SERVICE=1 ;;
    --restart) RESTART_SERVICE=1 ;;
    *) echo "unknown arg: $arg" >&2; exit 2 ;;
  esac
done

echo "==> Verifying SSH to ${PI}"
ssh -o BatchMode=yes -o ConnectTimeout=5 "${PI}" "echo ok" >/dev/null

echo "==> Syncing python files to ~/"
# Each file individually so we don't drag along editor cruft or replay frames.
scp -q \
  "${DEVICE_DIR}/device.py" \
  "${DEVICE_DIR}/inference.py" \
  "${DEVICE_DIR}/inference_worker.py" \
  "${DEVICE_DIR}/display.py" \
  "${DEVICE_DIR}/device_offline.py" \
  "${PI}:~/"

echo "==> Syncing faces to ~/faces/"
ssh "${PI}" "mkdir -p ~/faces"
scp -q "${DEVICE_DIR}/faces/"*.png "${PI}:~/faces/"

if [[ "${INSTALL_SERVICE}" == 1 ]]; then
  echo "==> Installing systemd unit (will sudo on the Pi)"
  scp -q "${DEVICE_DIR}/budgie-buddy.service" "${PI}:/tmp/budgie-buddy.service"
  ssh -t "${PI}" "sudo install -m 644 /tmp/budgie-buddy.service /etc/systemd/system/budgie-buddy.service \
    && sudo systemctl daemon-reload \
    && sudo systemctl enable budgie-buddy.service \
    && rm /tmp/budgie-buddy.service \
    && echo 'service installed + enabled'"
fi

if [[ "${RESTART_SERVICE}" == 1 ]]; then
  echo "==> Restarting service"
  ssh -t "${PI}" "sudo systemctl restart budgie-buddy.service && sudo systemctl --no-pager status budgie-buddy.service | head -12"
fi

echo "==> Done."
echo "Tail logs with:  ssh ${PI} 'sudo journalctl -u budgie-buddy.service -f'"
