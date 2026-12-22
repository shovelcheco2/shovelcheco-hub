#!/usr/bin/env bash
set -euo pipefail

APP_ID="io.github.shovelcheco2.Hub"
RAW="https://github.com/shovelcheco2/shovelcheco-hub/archive/refs/heads/main.tar.gz"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN="$HOME/.local/bin"

if [[ "${1:-}" == "--remover" ]]; then
  rm -rf "$DATA/shovelcheco-hub"
  rm -f "$BIN/shovelcheco-hub" "$DATA/applications/$APP_ID.desktop" \
        "$DATA/icons/hicolor/scalable/apps/$APP_ID.svg"
  update-desktop-database "$DATA/applications" 2>/dev/null || true
  echo "Shovelcheco Hub removido. Os apps instalados por ele continuam no lugar."
  exit 0
fi

missing=()
/usr/bin/python3 - <<'PY' || missing+=("GTK 4.14+, libadwaita 1.6+ e libsoup 3 para Python")
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Soup", "3.0")
from gi.repository import Adw, Gtk, Soup
assert (Gtk.get_major_version(), Gtk.get_minor_version()) >= (4, 14)
assert (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 6)
PY
if ((${#missing[@]})); then
  echo "Faltam: ${missing[*]}." >&2
  echo "No Ubuntu: sudo apt install python3-gi gir1.2-adw-1 gir1.2-soup-3.0" >&2
  exit 1
fi

/usr/bin/python3 -c "import qrcode" 2>/dev/null ||
  echo "Opcional: sudo apt install python3-qrcode, para instalar apps no celular por código QR."

SRC="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [[ ! -f "$SRC/shovelcheco_hub/__init__.py" ]]; then
  SRC="$(mktemp -d)"
  trap 'rm -rf "$SRC"' EXIT
  curl -fsSL "$RAW" | tar -xz -C "$SRC" --strip-components=1
fi

rm -rf "$DATA/shovelcheco-hub"
mkdir -p "$DATA/shovelcheco-hub"
cp -r "$SRC/shovelcheco_hub" "$DATA/shovelcheco-hub/"
find "$DATA/shovelcheco-hub" -name __pycache__ -prune -exec rm -rf {} +
install -Dm755 "$SRC/shovelcheco-hub.sh" "$BIN/shovelcheco-hub"
install -Dm644 "$SRC/$APP_ID.desktop" "$DATA/applications/$APP_ID.desktop"
install -Dm644 "$SRC/$APP_ID.svg" "$DATA/icons/hicolor/scalable/apps/$APP_ID.svg"
update-desktop-database "$DATA/applications" 2>/dev/null || true

echo "Shovelcheco Hub instalado. Abra pelo menu de aplicativos ou rode: shovelcheco-hub"
