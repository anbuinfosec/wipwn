#!/usr/bin/env bash
# WIPWN 4.0.0 uninstaller - removes the installed binaries + loot DB (optional)
# author: Mohammad Alamin · Github: @anbuinfosec · tg @AnbuSoft
set -u

if [ -d /data/data/com.termux ]; then
  BIN_DIR="${PREFIX:-/data/data/com.termux/files/usr}/bin"
elif [ "$(uname -s 2>/dev/null || echo unknown)" = "Darwin" ]; then
  BIN_DIR="/usr/local/bin"
else
  BIN_DIR="$HOME/.local/bin"
fi

rm -f "$BIN_DIR/wipwn" "$BIN_DIR/wipwn.py"
echo "[+] removed binaries from $BIN_DIR"

if [ "${1:-}" = "--purge" ]; then
  rm -rf "$HOME/.wipwn"
  echo "[+] removed data dir ~/.wipwn"
else
  echo "[*] data kept at ~/.wipwn   (use --purge to delete loot + wordlists)"
fi
