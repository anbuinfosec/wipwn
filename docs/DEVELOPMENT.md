# Development and validation notes

## Layout

- `wipwn.py` — application and CLI implementation.
- `wipwn` — shell launcher that locates Python and execs the implementation.
- `install.sh` — copies the application to a platform-specific bin directory and invokes dependency setup.
- `setup-termux.sh` — Termux package/setup flow.
- `uninstall.sh` — removes installed application files; `--purge` additionally deletes the user data directory.
- `docs/USAGE.md` — command reference.
- `docs/TERMUX.md` — Termux-specific setup and troubleshooting.
- `wordlists/` and `vulnwsc.txt` — bundled data.

## Local checks

Run from the repository root:

```bash
python3 -m py_compile wipwn.py
bash -n install.sh setup-termux.sh uninstall.sh wipwn fixroot.sh
python3 wipwn.py --help
```

The built-in self-test performs local parser/crypto checks and writes fixtures under the configured WIPWN data directory. Use a disposable directory to avoid mixing fixtures with real assessment data:

```bash
WIPWN_HOME="$(mktemp -d)" python3 wipwn.py selftest
```

Remove that temporary directory after confirming which path was created. A successful self-test is not evidence of compatibility with a live adapter, driver, kernel, or target.

## Findings from the repository check

- Python syntax compilation passed.
- Shell syntax checks passed for the listed shell scripts.
- Top-level help rendered successfully.
- The self-test reached local checks but failed when creating a capture fixture in the default user data directory in this environment (`Operation not permitted`). This is an environment write-permission issue; rerun with a writable `WIPWN_HOME` as shown above.
- `requirements.txt` was listed in the initial workspace inventory but was unavailable on the subsequent file read. Confirm whether it was removed or restored; do not rely on it until present and reviewed.
- No Git metadata was found in this directory during the check, so a tracked-file diff/status could not be produced.
- No live wireless hardware or target was tested.

## Change discipline

Keep platform-specific behavior and optional external-tool dependencies explicit. Avoid presenting guessed adapter support or untested runtime behavior as verified. When updating docs, cross-check command names and flags against `python3 wipwn.py --help` and the relevant parser in `wipwn.py`.
