# WIPWN on Termux (rooted Android)

## 0. Requirements

- Android phone with **root** (Magisk / KernelSU / SuperSU)
- **Termux** installed from **F-Droid** (Play Store build is outdated and broken)
- `tsu` (installable via `pkg install tsu`) or your manager's root shell

## 1. One-shot setup

Copy the WIPWN folder to your phone (e.g. `~/WIPWN`) and run:

```bash
bash setup-termux.sh
```

It runs, using **only `pkg` packages**:

```
pkg update -y
pkg install -y python root-repo tsu iw iproute2 openssl-tool wpa-supplicant \
               aircrack-ng reaver pixiewps hcxdumptool hcxtools hashcat \
               hostapd dnsmasq macchanger qrencode net-tools
termux-setup-storage
```

…then installs `wipwn` + `wipwn.py` into `$PREFIX/bin`.

## 2. Run

```bash
tsu                       # become root
wipwn check               # tool + interface report
wipwn                     # colored menu
```

If the monitor-mode column says `no`, don't panic:

- **WPS attacks via `wipwn ose ...`** work over `wpa_supplicant` on a *managed*
  interface — **no monitor mode required**. This is the most reliable path on
  phones with locked-down Wi-Fi drivers.
- For monitor mode you need either:
  - a kernel/driver that allows monitor mode (custom kernel), or
  - an **external USB Wi-Fi adapter** with a supported chipset
    (`rt2800usb`, `mt7601u`, `ath9k_htc`, `rtl8812au` …), via OTG.

  Termux sees it as another `wlanX`; `wipwn check` will list it.

## 3. Android specifics WIPWN handles for you

- **Android Wi-Fi framework** holds the driver: WIPWN's WPS lab can stop the
  Android Wi-Fi service so the interface is free, and restore it afterwards.
- **MediaTek** devices: `/dev/wmtWifi` toggling (`wipwn ose -M`).
- **RF-Kill**: automatic unblock on interface-up (`rfkill unblock wifi`).
- **Interfering processes** holding a netlink socket: list, kill and restore
  (`wipwn ose -k` / `-r`).
- **`cmd wifi connect-network`** is used to join a cracked network on Android
  when `wpa_cli` is not available.

## 4. Storage

- Loot, captures, wordlists, reports: `~/.wipwn` (inside Termux home,
  `/data/data/com.termux/files/home/.wipwn`).
- After `termux-setup-storage` you can also write to `/sdcard`:

  ```bash
  wipwn report -o /sdcard/wipwn-report.html
  ```

## 5. Typical session

```bash
tsu
wipwn scan -s 30                      # store nearby APs
wipwn ose --scan-only                 # WPS-capable APs
wipwn ose -i wlan0 -P                 # pixie dust on the chosen one
wipwn pmkid AA:BB:CC:DD:EE:FF         # if monitor mode works
wipwn wordlist --ssid "MyWiFi" --crack
wipwn connect --last
wipwn report -o /sdcard/report.html
```

## 6. Battery / noise tips

- Use `-s 20` scans and stop when you have what you need.
- `wipwn deauth ... --rounds 20 --delay 0.3` instead of an endless flood.
- WPS PIN brute force is slow by design (AP locks after ~10 wrong pins);
  WIPWN saves session state in `~/.wipwn/sessions` so you can resume later.

## 7. Common issues

| Symptom | Fix |
|---|---|
| `no wireless interface found` | Wi-Fi is off, or `ip link` shows none — turn Wi-Fi on then re-run `wipwn ose` |
| `Operation not permitted` on raw socket | not root — run `tsu` first |
| monitor mode fails | use `wipwn ose ...` (no monitor needed) or an OTG adapter |
| `pkg: command not found` | you're not in Termux |
| storage permission | `termux-setup-storage` |
