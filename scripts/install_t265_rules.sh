#!/usr/bin/env bash
# Render offline by default. Applying a system rule requires explicit consent.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
RULE="$ROOT/config/99-t265-reborn.rules"
TARGET=/etc/udev/rules.d/99-t265-reborn.rules
if [[ $# != 2 || ( "$1" != --print && "$1" != --install ) ]]; then
    echo 'Usage: install_t265_rules.sh --print|--install USER' >&2
    exit 2
fi
uid=$(id -u -- "$2")
[[ "$uid" =~ ^[1-9][0-9]*$ ]] || { echo 'Choose a non-root account' >&2; exit 2; }
render() {
    sed "1c# Local access for the selected T265 user.
    s/@T265_UID@/$uid/g" "$RULE"
}
if [[ $1 == --print ]]; then
    render
    exit 0
fi
[[ $(id -u) == 0 ]] || { echo 'Root required for an approved installation' >&2; exit 1; }
tmp=$(mktemp)
trap 'rm -f -- "$tmp"' EXIT
render > "$tmp"
if [[ -L "$TARGET" ]] || { [[ -e "$TARGET" ]] && ! cmp -s "$tmp" "$TARGET"; }; then
    echo 'Refusing to overwrite a different rule or a symlink' >&2
    exit 1
fi
install -m 0644 "$tmp" "$TARGET"
udevadm control --reload-rules
udevadm trigger --action=change --subsystem-match=usb --attr-match=idVendor=03e7 --attr-match=idProduct=2150
udevadm trigger --action=change --subsystem-match=usb --attr-match=idVendor=8087 --attr-match=idProduct=0b37
udevadm settle --timeout=10
