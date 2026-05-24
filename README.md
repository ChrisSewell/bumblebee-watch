# bumblebee-watch

Scheduled [bumblebee](https://github.com/perplexityai/bumblebee) scans with
human-readable markdown reports and macOS notifications.

## Features

- **Scheduled scans** via macOS launchd (configurable interval)
- **Markdown reports** saved to `~/.bumblebee/reports/`
- **Run-to-run diffs** showing added/removed packages and new/resolved findings
- **macOS notifications** — configurable: every run, findings only, or off
- **Failure alerting** — always notifies on scan errors or timeouts
- **Auto-pruning** of old reports (default: keep 90)
- Zero dependencies beyond Python 3.10+ and bumblebee

## Quick Start

```sh
# 1. Test a manual run (dry-run prints to stdout, no files saved).
python3 bumblebee_watch.py --dry-run

# 2. Run for real — saves report + sends notification.
python3 bumblebee_watch.py

# 3. Install the launchd agent (default: every 4 hours).
chmod +x install.sh
./install.sh

# Or set a custom interval (seconds).
./install.sh 3600   # every hour
./install.sh 28800  # every 8 hours
```

## Config

Config lives at `~/.bumblebee/config.json`. The installer creates it from
`config.example.json` on first run.

| Key | Default | Description |
|---|---|---|
| `bumblebee_bin` | `"bumblebee"` | Path to the bumblebee binary |
| `profile` | `"baseline"` | Scan profile: `baseline`, `project`, or `deep` |
| `exposure_catalog` | `null` | Path to exposure catalog file or directory |
| `roots` | `[]` | Extra `--root` paths (list of strings) |
| `ecosystems` | `[]` | Limit to specific ecosystems (list of strings) |
| `extra_args` | `[]` | Additional CLI args passed to bumblebee |
| `reports_dir` | `"~/.bumblebee/reports"` | Where markdown reports are saved |
| `notifications` | `"findings_only"` | `"every_run"`, `"findings_only"`, or `"off"` |
| `diff_runs` | `true` | Show changes since last run in reports |
| `max_reports` | `90` | Auto-prune reports beyond this count |

## CLI Options

```
python3 bumblebee_watch.py [OPTIONS]

  --config PATH   Config file (default: ~/.bumblebee/config.json)
  --dry-run       Print report to stdout, don't save or notify
  --no-notify     Suppress notifications for this run
  --no-diff       Skip diff against previous run
```

## Notifications

Uses macOS native notifications via `osascript`. Behavior depends on the
`notifications` config value:

- **`"every_run"`** — notifies after every scan with package count and finding status
- **`"findings_only"`** — notifies only when exposure findings are detected (with severity breakdown)
- **`"off"`** — no notifications

Failures (non-zero exit, timeouts) always trigger a notification regardless
of mode, unless `--no-notify` is passed.

## Reports

Reports are saved as timestamped markdown files in `~/.bumblebee/reports/`:

```
~/.bumblebee/reports/
├── 2026-05-24T01-10-00.md              # Human-readable report
├── 2026-05-24T01-10-00.summary.json    # Machine-readable companion (for diffs)
├── 2026-05-24T05-10-00.md
├── 2026-05-24T05-10-00.summary.json
└── ...
```

Each report includes: scan status, inventory breakdown by ecosystem,
confidence levels, findings details, run-to-run diff (if enabled),
and diagnostics.

## Uninstall

```sh
chmod +x uninstall.sh
./uninstall.sh
```

This stops the launchd agent and removes the plist. Config and reports in
`~/.bumblebee/` are preserved — delete manually if desired.

## File Layout

```
bumblebee-watch/
├── bumblebee_watch.py     # Main script
├── config.example.json    # Example config (copied on install)
├── install.sh             # launchd installer
├── uninstall.sh           # launchd uninstaller
└── README.md
```
