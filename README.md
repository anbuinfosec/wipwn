# WIPWN

**WIPWN 4.0.0** is a Python-based wireless assessment toolkit for Linux, rooted Android/Termux, and macOS. It provides discovery, capture and analysis utilities alongside optional integrations with system-installed wireless tools. Wireless-driver and operating-system capabilities vary substantially; a successful install does not imply that a particular adapter supports monitor mode or packet injection.

> **Authorized use only.** Use this software only on networks and devices you own or where you have explicit written authorization. Keep testing inside a controlled lab, define a narrow target scope, and stop if testing affects systems outside that scope. WIPWN includes functions that can disrupt wireless connectivity and attempt to recover network credentials; do not run those functions against third-party networks.

## Project status and verified facts

- Version reported by the source: `4.0.0`.
- Main implementation: `wipwn.py`; the `wipwn` shell script launches it with Python.
- Persistent data defaults to `~/.wipwn`; `WIPWN_HOME` is supported by the implementation.
- Python standard-library imports are used by the main source. Optional external programs are discovered at runtime; availability depends on the platform and installed packages.
- The repository also contains `docs/USAGE.md`, `docs/TERMUX.md`, `CHANGELOG.md`, `wordlists/`, and `vulnwsc.txt`.
- The repository's `requirements.txt` was present in the initial workspace inventory but was unavailable on the subsequent file read. Dependency installation via pip is therefore not documented here.

## Platforms

| Platform | Notes |
|---|---|
| Linux | Best-supported environment for wireless interfaces; elevated privileges and compatible drivers may be required for some operations. |
| Android / Termux | Root and suitable kernel/adapter support are needed for privileged wireless operations. The setup script installs packages from Termux repositories. |
| macOS | Python and analysis features can run, but built-in Wi-Fi monitor/injection support is limited. External adapters and driver support are platform-specific. |

## Install (Termux — recommended primary path)

**From a clean Termux environment:**

```bash
pkg update && pkg upgrade -y
pkg install root-repo -y
pkg install git python wpa-supplicant pixiewps iw openssl -y
pkg install tsu -y
git clone https://github.com/anbuinfosec/wipwn
cd wipwn
```

Then, from inside the cloned directory:

```bash
bash setup-termux.sh
```

That script uses `pkg`, requests Android shared-storage access, and copies the program into `$PREFIX/bin`. It does **not** grant root access or make unsupported wireless hardware capable of monitor mode.

If monitor mode is needed on Android, see the notes in [`docs/TERMUX.md`](docs/TERMUX.md): an external USB adapter with a supported chipset or a custom kernel may be required.

### Platform-specific installers (from the project directory)

| Profile | Command |
|---|---|
| `--core` | Install minimum dependencies (`python + iw + wpa_supplicant`) |
| `--wps` | Add `aircrack-ng`, `reaver`, `pixiewps` |
| `--full` | Everything: `hashcat`, `hcxdumptool`, `hcxtools`, `qrencode`, `macchanger`, `dnsmasq`, etc. |

**Linux / macOS**

```bash
bash install.sh --core
# or
bash install.sh --wps
# or
bash install.sh --full
```

This copies `wipwn.py` and the `wipwn` launcher into a platform-specific bin directory (`/usr/local/bin` on macOS, `$HOME/.local/bin` on Linux, or `$PREFIX/bin` on Termux) and tries to install the selected dependency profile. Review `install.sh` before running it.

### Running directly from the checkout (no install)

```bash
python3 wipwn.py --help
python3 wipwn.py check
python3 wipwn.py doctor
```

## Run

### Termux (Android)

```bash
tsu                       # become root
wipwn check               # tool + interface report
wipwn                     # colored menu
```

If the monitor-mode column says `no`, don't panic:

- **WPS attacks via `wipwn ose ...`** work over `wpa_supplicant` on a *managed* interface — **no monitor mode required**. This is the most reliable path on phones with locked-down Wi-Fi drivers.
- For monitor mode you need either:
  - a kernel/driver that allows monitor mode (custom kernel), or
  - an **external USB Wi-Fi adapter** with a supported chipset (`rt2800usb`, `mt7601u`, `ath9k_htc`, `rtl8812au` …), via OTG.

### Linux / macOS

```bash
python3 wipwn.py check
python3 wipwn.py doctor
python3 wipwn.py
```

## Command reference

- [`docs/USAGE.md`](docs/USAGE.md) — complete command reference.
- [`docs/TERMUX.md`](docs/TERMUX.md) — Termux-specific setup and troubleshooting.

## Data and privacy

WIPWN stores assessment output under `~/.wipwn` by default. This may include captures, network metadata, recovered credentials, generated wordlists, logs, and reports. Treat this directory as sensitive, restrict its permissions, and do not publish it or attach it to bug reports without reviewing and redacting it. `WIPWN_HOME` can point data storage to a separate location.

The uninstaller (`uninstall.sh`) removes installed launcher and source files. Its `--purge` option also recursively removes `~/.wipwn`; inspect the script and back up anything you need before using that option.

## Validation

Run from the project directory:

```bash
python3 -m py_compile wipwn.py
bash -n install.sh setup-termux.sh uninstall.sh wipwn fixroot.sh
python3 wipwn.py --help
python3 wipwn.py selftest
```

The self-test writes test data under WIPWN's data directory. Run it in a disposable environment or set `WIPWN_HOME` to a temporary test directory:

```bash
WIPWN_HOME="$(mktemp -d)" python3 wipwn.py selftest
```

Remove that temporary directory after confirming which path was created. These checks do not validate wireless hardware, live packet operations, or compatibility with any particular device/build.

For check details and known limits, see [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

## License and attribution

<p align="center">
  <a href="https://wipwn.pro.bd">
    <img src="https://img.shields.io/badge/Documentation-00A8FF?style=for-the-badge&logo=readthedocs&logoColor=white" alt="Documentation">
  </a>
  <span>&nbsp;&nbsp;</span>
  <a href="https://m.me/j/AbbEqWUTxCqdYG8j/?send_source=gc%3Acopy_invite_link_c">
    <img src="https://img.shields.io/badge/Messenger%20Community-0084FF?style=for-the-badge&logo=messenger&logoColor=white" alt="Messenger Community">
  </a>
  <span>&nbsp;&nbsp;</span>
  <a href="https://t.me/AnbuSoft">
    <img src="https://img.shields.io/badge/Telegram-@AnbuSoft-26A5E4?style=for-the-badge&logo=telegram&logoColor=white" alt="Telegram Channel">
  </a>
</p>

### 💳 Donation Methods

<a href="https://donate.anbuinfosec.dev">
  <img src="https://raw.githubusercontent.com/anbuinfosec/anbuinfosec/refs/heads/main/assets/donation.png" alt="Donate" />
</a>

See [`LICENSE`](LICENSE) for the repository's license. The project documentation attributes parts of its WPS engine and PIN algorithms to OneShot-Extended and OneShot; review the source and license notices before redistribution. WIPWN's own attribution lists Mohammad Alamin, [@anbuinfosec](https://github.com/anbuinfosec), and [@AnbuSoft](https://t.me/AnbuSoft).