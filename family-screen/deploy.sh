#!/usr/bin/env bash
# Run the family screen's play with kalmia's pi_kiosk role, at the commit in
# kalmia.pin (family-screen/README.md).
#
#   family-screen/deploy.sh [ansible-playbook arguments]
#   family-screen/deploy.sh --card <base image> <image name> [play arguments]
#
# The second form builds a card image instead, with kalmia's card-build.sh.
# KALMIA_DIR uses a checkout of your own, to try a change before pinning it.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
kalmia=${KALMIA_DIR:-}
if [ -z "$kalmia" ]; then
  pin=$(cat "$here/kalmia.pin")
  [[ "$pin" =~ ^[0-9a-f]{40}$ ]] || { echo "kalmia.pin must hold one full commit id" >&2; exit 2; }
  kalmia="$here/.kalmia"
  [ -d "$kalmia/.git" ] || git init -q "$kalmia"
  if [ "$(git -C "$kalmia" rev-parse -q --verify HEAD || true)" != "$pin" ]; then
    git -C "$kalmia" fetch -q --depth 1 https://github.com/lentago/kalmia.git "$pin"
    git -C "$kalmia" -c advice.detachedHead=false checkout -q "$pin"
  fi
fi
export ANSIBLE_CONFIG="$kalmia/ansible.cfg" ANSIBLE_ROLES_PATH="$kalmia/roles"
play=(-i "$here/inventory.yml" "$here/family-screen.yml")
if [ "${1:-}" = --card ]; then
  base=${2:?usage: $0 --card <base image> <image name>} name=${3:?usage: $0 --card <base image> <image name>}
  shift 3
  exec "$kalmia/forge/pi/card-build.sh" "$base" "$name" -- "${play[@]}" "$@"
fi
exec ansible-playbook "${play[@]}" "$@"
