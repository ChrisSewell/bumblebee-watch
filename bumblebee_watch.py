#!/usr/bin/env python3
"""bumblebee-watch: scheduled bumblebee scans with markdown reports and macOS notifications."""

import json
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

DEFAULT_CONFIG_PATH = Path.home() / ".bumblebee" / "config.json"
DEFAULT_REPORTS_DIR = Path.home() / ".bumblebee" / "reports"

DEFAULTS = {
    "bumblebee_bin": "bumblebee",
    "profile": "baseline",
    "exposure_catalog": None,
    "roots": [],
    "ecosystems": [],
    "extra_args": [],
    "reports_dir": str(DEFAULT_REPORTS_DIR),
    "notifications": "findings_only",  # "every_run" | "findings_only" | "off"
    "diff_runs": True,
    "max_reports": 90,
}


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def load_config(path: Path | None = None) -> dict:
    path = path or DEFAULT_CONFIG_PATH
    cfg = dict(DEFAULTS)
    if path.exists():
        with open(path) as f:
            cfg.update(json.load(f))
    return cfg


# ---------------------------------------------------------------------------
# Run bumblebee
# ---------------------------------------------------------------------------

def run_scan(cfg: dict) -> tuple[int, str, str]:
    """Run bumblebee scan and return (exit_code, stdout, stderr)."""
    cmd = [cfg["bumblebee_bin"], "scan", "--profile", cfg["profile"]]

    if cfg.get("exposure_catalog"):
        cmd += ["--exposure-catalog", cfg["exposure_catalog"]]

    for root in cfg.get("roots", []):
        cmd += ["--root", root]

    for eco in cfg.get("ecosystems", []):
        cmd += ["--ecosystem", eco]

    cmd += cfg.get("extra_args", [])

    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.returncode, result.stdout, result.stderr


# ---------------------------------------------------------------------------
# Parse NDJSON
# ---------------------------------------------------------------------------

def parse_output(stdout: str, stderr: str) -> dict:
    """Parse bumblebee NDJSON stdout + stderr diagnostics into a summary dict."""
    packages = []
    findings = []
    summary_rec = None
    diagnostics = []

    # stdout: package, finding, scan_summary records
    for line in stdout.strip().splitlines():
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        rt = rec.get("record_type")
        if rt == "package":
            packages.append(rec)
        elif rt == "finding":
            findings.append(rec)
        elif rt == "scan_summary":
            summary_rec = rec

    # stderr: diagnostic records
    for line in stderr.strip().splitlines():
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("record_type") == "diagnostic":
            diagnostics.append(rec)

    return {
        "packages": packages,
        "findings": findings,
        "summary": summary_rec,
        "diagnostics": diagnostics,
    }


# ---------------------------------------------------------------------------
# Diff against previous run
# ---------------------------------------------------------------------------

def load_previous_summary(reports_dir: Path) -> dict | None:
    """Load the most recent previous report's companion .json summary."""
    summaries = sorted(reports_dir.glob("*.summary.json"))
    if not summaries:
        return None
    with open(summaries[-1]) as f:
        return json.load(f)


def compute_diff(current: dict, previous: dict | None) -> dict | None:
    """Compute changes between current and previous package sets."""
    if previous is None:
        return None

    cur_pkgs = {
        (p["ecosystem"], p["package_name"], p["version"])
        for p in current["packages"]
        if p.get("version")
    }
    prev_pkgs = set()
    for p in previous.get("package_keys", []):
        prev_pkgs.add(tuple(p))

    added = cur_pkgs - prev_pkgs
    removed = prev_pkgs - cur_pkgs

    cur_findings = {
        (f["ecosystem"], f["package_name"], f["version"], f.get("catalog_id", ""))
        for f in current["findings"]
    }
    prev_findings = set()
    for f in previous.get("finding_keys", []):
        prev_findings.add(tuple(f))

    new_findings = cur_findings - prev_findings
    resolved_findings = prev_findings - cur_findings

    if not added and not removed and not new_findings and not resolved_findings:
        return None

    return {
        "added": sorted(added),
        "removed": sorted(removed),
        "new_findings": sorted(new_findings),
        "resolved_findings": sorted(resolved_findings),
    }


# ---------------------------------------------------------------------------
# Generate markdown report
# ---------------------------------------------------------------------------

def generate_report(parsed: dict, diff: dict | None, cfg: dict, exit_code: int) -> str:
    """Generate a markdown report string."""
    now = datetime.now(timezone.utc)
    summary = parsed.get("summary") or {}
    lines = []

    lines.append(f"# Bumblebee Scan — {now.strftime('%Y-%m-%d %H:%M UTC')}")
    lines.append("")

    # Status bar
    status = summary.get("status", "unknown")
    duration = summary.get("duration_ms", 0) / 1000
    profile = summary.get("profile", cfg["profile"])
    hostname = summary.get("endpoint", {}).get("hostname", "unknown")
    lines.append(f"**Status:** {status} | **Duration:** {duration:.1f}s | "
                 f"**Profile:** {profile} | **Host:** {hostname}")

    if exit_code != 0:
        lines.append("")
        lines.append(f"> ⚠️ **bumblebee exited with code {exit_code}**")

    # Inventory
    lines.append("")
    lines.append("## Inventory")
    lines.append("")

    ecosystems = Counter(p.get("ecosystem", "unknown") for p in parsed["packages"])
    total = len(parsed["packages"])
    lines.append(f"**{total:,}** packages across **{len(ecosystems)}** ecosystems")
    lines.append("")
    for eco, count in ecosystems.most_common():
        lines.append(f"- {eco}: {count:,}")

    # Confidence breakdown
    confidence = Counter(p.get("confidence", "unknown") for p in parsed["packages"])
    lines.append("")
    lines.append("### Confidence")
    lines.append("")
    for level in ["high", "medium", "low"]:
        if level in confidence:
            pct = confidence[level] / total * 100 if total else 0
            lines.append(f"- {level}: {confidence[level]:,} ({pct:.1f}%)")

    # Findings
    lines.append("")
    lines.append("## Findings")
    lines.append("")

    if not parsed["findings"]:
        catalog_note = ""
        if cfg.get("exposure_catalog"):
            catalog_note = f" against `{cfg['exposure_catalog']}`"
        lines.append(f"**0 findings.** No exposure matches{catalog_note}.")
    else:
        severity = Counter(f.get("severity", "unknown") for f in parsed["findings"])
        lines.append(f"**{len(parsed['findings'])} finding(s):**")
        lines.append("")
        for sev in ["critical", "high", "medium", "low", "unknown"]:
            if sev in severity:
                lines.append(f"- {sev}: {severity[sev]}")
        lines.append("")
        lines.append("### Details")
        lines.append("")
        for f in parsed["findings"]:
            sev = f.get("severity", "?")
            eco = f.get("ecosystem", "?")
            name = f.get("package_name", "?")
            ver = f.get("version", "?")
            catalog = f.get("catalog_id", "")
            source = f.get("source_file", "")
            lines.append(f"- **[{sev.upper()}]** `{eco}/{name}@{ver}` — "
                         f"catalog: {catalog}, source: `{source}`")

    # Diff
    if diff is not None:
        lines.append("")
        lines.append("## Changes Since Last Run")
        lines.append("")
        if diff["added"]:
            lines.append(f"### Added ({len(diff['added'])})")
            lines.append("")
            for eco, name, ver in diff["added"][:50]:
                lines.append(f"- `{eco}/{name}@{ver}`")
            if len(diff["added"]) > 50:
                lines.append(f"- ... and {len(diff['added']) - 50} more")
            lines.append("")
        if diff["removed"]:
            lines.append(f"### Removed ({len(diff['removed'])})")
            lines.append("")
            for eco, name, ver in diff["removed"][:50]:
                lines.append(f"- `{eco}/{name}@{ver}`")
            if len(diff["removed"]) > 50:
                lines.append(f"- ... and {len(diff['removed']) - 50} more")
            lines.append("")
        if diff["new_findings"]:
            lines.append(f"### 🚨 New Findings ({len(diff['new_findings'])})")
            lines.append("")
            for eco, name, ver, cat in diff["new_findings"]:
                lines.append(f"- `{eco}/{name}@{ver}` (catalog: {cat})")
            lines.append("")
        if diff["resolved_findings"]:
            lines.append(f"### ✅ Resolved Findings ({len(diff['resolved_findings'])})")
            lines.append("")
            for eco, name, ver, cat in diff["resolved_findings"]:
                lines.append(f"- `{eco}/{name}@{ver}` (catalog: {cat})")
            lines.append("")

    # Diagnostics
    diag_levels = Counter(d.get("level", "unknown") for d in parsed["diagnostics"])
    lines.append("")
    lines.append("## Diagnostics")
    lines.append("")
    parts = []
    for level in ["info", "warn", "error"]:
        if level in diag_levels:
            parts.append(f"{diag_levels[level]} {level}")
    lines.append(", ".join(parts) if parts else "none")

    warns = [d for d in parsed["diagnostics"] if d.get("level") == "warn"]
    errors = [d for d in parsed["diagnostics"] if d.get("level") == "error"]
    for d in warns + errors:
        path = d.get("path", "")
        msg = d.get("message", "")
        lvl = d.get("level", "?")
        lines.append(f"- **{lvl}**: {msg}" + (f" (`{path}`)" if path else ""))

    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Save report + companion summary
# ---------------------------------------------------------------------------

def save_report(report: str, parsed: dict, reports_dir: Path) -> Path:
    """Write the markdown report and a companion .summary.json for future diffs."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H-%M-%S")

    report_path = reports_dir / f"{ts}.md"
    report_path.write_text(report)

    # Companion summary for diff computation
    package_keys = sorted({
        (p["ecosystem"], p["package_name"], p["version"])
        for p in parsed["packages"]
        if p.get("version")
    })
    finding_keys = sorted({
        (f["ecosystem"], f["package_name"], f["version"], f.get("catalog_id", ""))
        for f in parsed["findings"]
    })
    companion = {
        "timestamp": now.isoformat(),
        "package_count": len(parsed["packages"]),
        "finding_count": len(parsed["findings"]),
        "package_keys": package_keys,
        "finding_keys": finding_keys,
    }
    companion_path = reports_dir / f"{ts}.summary.json"
    with open(companion_path, "w") as f:
        json.dump(companion, f)

    return report_path


# ---------------------------------------------------------------------------
# Prune old reports
# ---------------------------------------------------------------------------

def prune_reports(reports_dir: Path, max_reports: int) -> None:
    """Remove oldest reports beyond max_reports count."""
    if max_reports <= 0:
        return
    md_files = sorted(reports_dir.glob("*.md"))
    json_files = sorted(reports_dir.glob("*.summary.json"))

    # Prune in pairs
    while len(md_files) > max_reports:
        oldest_md = md_files.pop(0)
        oldest_md.unlink(missing_ok=True)
    while len(json_files) > max_reports:
        oldest_json = json_files.pop(0)
        oldest_json.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# macOS notifications
# ---------------------------------------------------------------------------

def notify(title: str, message: str, sound: bool = False) -> None:
    """Send a macOS notification via osascript."""
    sound_clause = 'sound name "Funk"' if sound else ""
    script = (
        f'display notification "{_escape_applescript(message)}" '
        f'with title "{_escape_applescript(title)}" '
        f"{sound_clause}"
    )
    subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
    )


def _escape_applescript(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def send_notification(parsed: dict, diff: dict | None, cfg: dict,
                      exit_code: int, report_path: Path) -> None:
    """Decide whether to notify and send the appropriate alert."""
    mode = cfg.get("notifications", "findings_only")
    if mode == "off":
        return

    findings_count = len(parsed["findings"])

    # Failure alerting — always notify on non-zero exit
    if exit_code != 0:
        notify(
            "⚠️ Bumblebee Scan Failed",
            f"Exit code {exit_code}. Check {report_path.name}.",
            sound=True,
        )
        return

    summary = parsed.get("summary") or {}
    if summary.get("timed_out"):
        notify(
            "⚠️ Bumblebee Scan Timed Out",
            f"Scan did not complete. Check {report_path.name}.",
            sound=True,
        )
        return

    # Findings-based alerting
    if findings_count > 0:
        severity = Counter(f.get("severity", "unknown") for f in parsed["findings"])
        sev_parts = []
        for s in ["critical", "high", "medium", "low"]:
            if s in severity:
                sev_parts.append(f"{severity[s]} {s}")
        sev_str = ", ".join(sev_parts) if sev_parts else f"{findings_count} total"

        new_str = ""
        if diff and diff.get("new_findings"):
            new_str = f" ({len(diff['new_findings'])} new)"

        notify(
            "🚨 Bumblebee: Exposure Findings",
            f"{findings_count} finding(s){new_str}: {sev_str}",
            sound=True,
        )
        return

    if mode == "every_run":
        pkg_count = len(parsed["packages"])
        notify(
            "✅ Bumblebee Scan Complete",
            f"{pkg_count:,} packages scanned, 0 findings.",
            sound=False,
        )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="Run a bumblebee scan and generate a markdown report.",
    )
    parser.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG_PATH,
        help=f"Path to config file (default: {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument(
        "--no-notify", action="store_true",
        help="Suppress notifications for this run.",
    )
    parser.add_argument(
        "--no-diff", action="store_true",
        help="Skip diff against previous run.",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print the report to stdout instead of saving.",
    )
    args = parser.parse_args()

    cfg = load_config(args.config)
    reports_dir = Path(cfg["reports_dir"]).expanduser()

    # Run scan
    exit_code, stdout, stderr = run_scan(cfg)
    parsed = parse_output(stdout, stderr)

    if not parsed["summary"] and exit_code != 0:
        # Total failure — no output at all
        report = (
            f"# Bumblebee Scan — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n\n"
            f"> ⚠️ **Scan failed with exit code {exit_code}**\n\n"
            f"```\n{stderr[:2000]}\n```\n"
        )
        if args.dry_run:
            print(report)
        else:
            report_path = save_report(
                report, {"packages": [], "findings": []}, reports_dir,
            )
            print(f"Report saved: {report_path}")
            if not args.no_notify:
                notify("⚠️ Bumblebee Scan Failed",
                       f"Exit code {exit_code}. Check {report_path.name}.",
                       sound=True)
        sys.exit(exit_code)

    # Diff
    diff = None
    if cfg.get("diff_runs", True) and not args.no_diff:
        previous = load_previous_summary(reports_dir)
        diff = compute_diff(parsed, previous)

    # Report
    report = generate_report(parsed, diff, cfg, exit_code)

    if args.dry_run:
        print(report)
        sys.exit(0)

    report_path = save_report(report, parsed, reports_dir)
    print(f"Report saved: {report_path}")

    # Prune
    prune_reports(reports_dir, cfg.get("max_reports", 90))

    # Notify
    if not args.no_notify:
        send_notification(parsed, diff, cfg, exit_code, report_path)

    sys.exit(0)


if __name__ == "__main__":
    main()
