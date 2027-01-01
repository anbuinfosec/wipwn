#!/data/data/com.termux/files/usr/bin/bash
# WIPWN 4.0.0 - Termux setup (official Termux `pkg` + latest GitLab release builds)
# author: Mohammad Alamin · Github: @anbuinfosec · tg @AnbuSoft
#
# run:  bash setup-termux.sh
# then: tsu -c wipwn            (root shell + menu)
#       tsu -c wipwn pwn --target <bssid>
set -euo pipefail

if [ ! -d /data/data/com.termux ]; then
  echo "[!] this script is for Termux on Android only."
  echo "    on Linux / macOS use:  bash install.sh"
  exit 1
fi

echo ">>> enabling root-repo & updating pkg index"
pkg update -y || true
pkg install -y root-repo
pkg update -y

echo ">>> installing official Termux packages + runtime libraries"
pkg install -y \
  python \
  tsu \
  iw \
  iproute2 \
  openssl-tool \
  wpa-supplicant \
  aircrack-ng \
  pixiewps \
  net-tools \
  curl \
  tar \
  libpcap \
  libnl \
  openssl \
  zlib \
  libcurl \
  libiconv \
  libandroid-glob

echo ">>> fetching latest GitLab release packages for this architecture"
ARCH="$(dpkg --print-architecture)"
RELEASE_API="https://gitlab.com/api/v4/projects/anbuinfosec%2Ftermux-repo/releases/permalink/latest"

read -r LATEST_TAG BUNDLE_URL <<EOF
$(python3 - "$ARCH" "$RELEASE_API" <<'PY'
import json, sys, urllib.request

arch, api_url = sys.argv[1], sys.argv[2]
req = urllib.request.Request(api_url, headers={"User-Agent": "wipwn-termux-setup"})
with urllib.request.urlopen(req, timeout=30) as resp:
    rel = json.load(resp)

prefix = f"termux-packages-{arch}-"
for link in rel.get("assets", {}).get("links", []):
    name = link.get("name", "")
    if name.startswith(prefix) and name.endswith(".tar.gz"):
        print(rel["tag_name"], link.get("direct_asset_url") or link["url"])
        sys.exit(0)

sys.stderr.write(f"[!] No release bundle found for architecture '{arch}' in {rel.get('tag_name')}\n")
sys.exit(1)
PY
)
EOF

echo ">>> installing GitLab release ${LATEST_TAG} (${ARCH}):"
echo "    reaver, bully, hcxdumptool, hcxtools, hashcat (64-bit), hostapd, dnsmasq, macchanger, libqrencode, qrencode"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

curl -fL --progress-bar "$BUNDLE_URL" -o "$TMP_DIR/bundle.tar.gz"
tar -xzf "$TMP_DIR/bundle.tar.gz" -C "$TMP_DIR"

(
  cd "$TMP_DIR"
  sha256sum -c SHA256SUMS
  shopt -s nullglob
  DEBS=(./*_"${ARCH}".deb ./*_all.deb)
  if (( ${#DEBS[@]} == 0 )); then
    echo "[!] No .deb packages found for architecture '$ARCH' in bundle." >&2
    exit 1
  fi
  dpkg -i "${DEBS[@]}" || apt-get install -f -y
)

echo ">>> granting storage access (needed for wordlists / captures)"
termux-setup-storage || true

DIR="$(cd -P "$(dirname "$0")" && pwd)"
BIN_DIR="${PREFIX:-/data/data/com.termux/files/usr}/bin"
mkdir -p "$BIN_DIR"
cp "$DIR/wipwn.py" "$BIN_DIR/wipwn.py"
cp "$DIR/wipwn" "$BIN_DIR/wipwn"
cp -r "$DIR/wordlists" "$BIN_DIR/../share/wipwn-wordlists" 2>/dev/null || true
chmod +x "$BIN_DIR/wipwn" "$BIN_DIR/wipwn.py"

echo
echo "[+] installed -> $BIN_DIR/wipwn"
echo "[+] next steps:"
echo "    1) root your device (Magisk / KernelSU) and install tsu"
echo "    2) tsu -c wipwn check"
echo "    3) tsu -c wipwn"