#!/usr/bin/env bash
# WIPWN 4.0.0 installer (Termux / Linux / macOS)
# usage: bash install.sh [--core|--wps|--full]
# author: Mohammad Alamin · Github: @anbuinfosec · tg @AnbuSoft
set -eu

DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROFILE="${1:---core}"
case "$PROFILE" in
  --core|core) PROFILE="core" ;;
  --wps|wps)   PROFILE="wps" ;;
  --full|full) PROFILE="full" ;;
  *) PROFILE="core" ;;
esac

if [ -d /data/data/com.termux ]; then
  PLAT="termux"
  BIN_DIR="${PREFIX:-/data/data/com.termux/files/usr}/bin"
elif [ "$(uname -s 2>/dev/null || echo unknown)" = "Darwin" ]; then
  PLAT="macos"
  BIN_DIR="/usr/local/bin"
else
  PLAT="linux"
  BIN_DIR="$HOME/.local/bin"
fi

mkdir -p "$BIN_DIR"
cp "$DIR/wipwn.py" "$BIN_DIR/wipwn.py"
cp "$DIR/wipwn" "$BIN_DIR/wipwn"
chmod +x "$BIN_DIR/wipwn" "$BIN_DIR/wipwn.py"

echo "[*] platform : $PLAT"
echo "[*] installed: $BIN_DIR/wipwn"

PY="$(command -v python3 2>/dev/null || command -v python 2>/dev/null || true)"
if [ -z "$PY" ]; then
  if [ "$PLAT" = "termux" ]; then
    pkg install -y python || true
    PY="$(command -v python3 || command -v python || true)"
  elif [ "$PLAT" = "macos" ]; then
    echo "[!] install python3 first: brew install python3"
  else
    echo "[!] install python3 first: sudo apt-get install -y python3"
  fi
fi

if [ -n "$PY" ]; then
  "$PY" "$BIN_DIR/wipwn.py" install "--$PROFILE" || true
fi

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *)
    echo "[!] $BIN_DIR is not in your PATH. Add this line to your shell rc:"
    echo "    export PATH=\"$BIN_DIR:\$PATH\""
    ;;
esac

echo "[+] done. run:  wipwn        (menu)   |   wipwn --help"
