#!/usr/bin/env python3
"""
Disk Usage Reporter — Windows + Linux + Mac compatible
-------------------------------------------------------
- Finds top N largest directories under a given path
- Warns when any partition exceeds threshold % usage
- Sends formatted report to Slack via webhook
- Zero external dependencies — pure Python stdlib
"""

import os
import sys
import json
import shutil
import argparse
import platform
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

# ── ANSI colours (work on Windows 10+ with colorama fallback) ────────────────
IS_WINDOWS = platform.system() == "Windows"

# Windows needs virtual terminal processing enabled
if IS_WINDOWS:
    import ctypes
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
        COLORS_SUPPORTED = True
    except Exception:
        COLORS_SUPPORTED = False
else:
    COLORS_SUPPORTED = True

RED    = "\033[91m" if COLORS_SUPPORTED else ""
YELLOW = "\033[93m" if COLORS_SUPPORTED else ""
GREEN  = "\033[92m" if COLORS_SUPPORTED else ""
CYAN   = "\033[96m" if COLORS_SUPPORTED else ""
BOLD   = "\033[1m"  if COLORS_SUPPORTED else ""
RESET  = "\033[0m"  if COLORS_SUPPORTED else ""


def bytes_to_human(num_bytes: int) -> str:
    """Convert raw bytes to human-readable string."""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(num_bytes) < 1024.0:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} PB"


def get_partition_usage() -> list:
    """
    Return disk usage for mounted partitions.
    Works on Windows, Linux, and Mac.
    """
    partitions = []
    seen_totals = set()

    if IS_WINDOWS:
        # On Windows, check every drive letter A-Z
        import string
        drive_letters = [
            f"{letter}:\\"
            for letter in string.ascii_uppercase
            if Path(f"{letter}:\\").exists()
        ]
        mount_points = drive_letters
    else:
        # On Linux/Mac, use df to get real mount points
        try:
            import subprocess
            result = subprocess.run(
                ["df", "-x", "tmpfs", "-x", "devtmpfs", "--output=target"],
                capture_output=True, text=True, timeout=10
            )
            mount_points = [
                line.strip()
                for line in result.stdout.strip().splitlines()[1:]
                if line.strip()
            ]
        except Exception:
            mount_points = ["/"]

    for mp in mount_points:
        try:
            usage = shutil.disk_usage(mp)
            if usage.total == 0:
                continue
            if usage.total in seen_totals:
                continue
            seen_totals.add(usage.total)

            pct = (usage.used / usage.total) * 100
            partitions.append({
                "mount":   mp,
                "total":   usage.total,
                "used":    usage.used,
                "free":    usage.free,
                "percent": round(pct, 1),
            })
        except (PermissionError, OSError):
            continue

    return sorted(partitions, key=lambda x: x["percent"], reverse=True)


def get_dir_size_windows(path: Path) -> int:
    """
    Fast directory size calculation for Windows using os.scandir().
    Only goes ONE level deep (immediate subdirectories of scan_path).
    Does NOT recurse into the whole filesystem — avoids hanging.
    """
    total = 0
    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    if entry.is_file(follow_symlinks=False):
                        total += entry.stat().st_size
                    elif entry.is_dir(follow_symlinks=False):
                        # One level of recursion only for immediate children
                        try:
                            with os.scandir(entry.path) as sub_it:
                                for sub_entry in sub_it:
                                    try:
                                        if sub_entry.is_file(follow_symlinks=False):
                                            total += sub_entry.stat().st_size
                                    except (PermissionError, OSError):
                                        continue
                        except (PermissionError, OSError):
                            continue
                except (PermissionError, OSError):
                    continue
    except (PermissionError, OSError):
        pass
    return total


def get_top_directories(scan_path: str, top_n: int = 10) -> list:
    """
    Return top_n largest immediate subdirectories under scan_path.
    Windows: uses fast os.scandir() with 2-level depth.
    Linux/Mac: uses 'du -sb --max-depth=1' for speed.
    """
    dirs = []
    path = Path(scan_path)

    if not path.exists():
        print(f"{RED}ERROR: Path '{scan_path}' does not exist.{RESET}")
        sys.exit(1)

    print(f"{CYAN}  Scanning immediate subdirectories of: {scan_path}{RESET}")
    print(f"{CYAN}  (This may take 10-30 seconds on large directories){RESET}")

    if IS_WINDOWS:
        # Windows: use os.scandir — fast, no external commands needed
        try:
            with os.scandir(path) as it:
                entries = list(it)

            for i, entry in enumerate(entries):
                try:
                    if entry.is_dir(follow_symlinks=False):
                        print(f"\r{CYAN}  Scanning {i+1}/{len(entries)}: {entry.name[:40]:<40}{RESET}",
                              end="", flush=True)
                        size = get_dir_size_windows(Path(entry.path))
                        dirs.append({
                            "path":       entry.path,
                            "name":       entry.name,
                            "size_bytes": size,
                            "size_human": bytes_to_human(size),
                        })
                    elif entry.is_file(follow_symlinks=False):
                        try:
                            size = entry.stat().st_size
                            dirs.append({
                                "path":       entry.path,
                                "name":       entry.name,
                                "size_bytes": size,
                                "size_human": bytes_to_human(size),
                            })
                        except (PermissionError, OSError):
                            continue
                except (PermissionError, OSError):
                    continue
            print()  # newline after progress indicator

        except (PermissionError, OSError) as e:
            print(f"\n{RED}Cannot scan '{scan_path}': {e}{RESET}")
            return []

    else:
        # Linux/Mac: du is fast and accurate
        import subprocess
        try:
            result = subprocess.run(
                ["du", "-sb", "--max-depth=1", str(path)],
                capture_output=True, text=True, timeout=60
            )
            for line in result.stdout.strip().splitlines():
                parts = line.split("\t", 1)
                if len(parts) == 2:
                    try:
                        size_bytes = int(parts[0])
                        dir_path   = parts[1].strip()
                        if dir_path == str(path):
                            continue
                        dirs.append({
                            "path":       dir_path,
                            "name":       Path(dir_path).name,
                            "size_bytes": size_bytes,
                            "size_human": bytes_to_human(size_bytes),
                        })
                    except ValueError:
                        continue
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print(f"{YELLOW}du not available, using Python fallback...{RESET}")
            try:
                with os.scandir(path) as it:
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                size = sum(
                                    f.stat().st_size
                                    for f in Path(entry.path).rglob("*")
                                    if f.is_file(follow_symlinks=False)
                                )
                                dirs.append({
                                    "path":       entry.path,
                                    "name":       entry.name,
                                    "size_bytes": size,
                                    "size_human": bytes_to_human(size),
                                })
                        except (PermissionError, OSError):
                            continue
            except (PermissionError, OSError) as e:
                print(f"{RED}Cannot scan '{scan_path}': {e}{RESET}")
                return []

    return sorted(dirs, key=lambda x: x["size_bytes"], reverse=True)[:top_n]


def build_terminal_report(
    partitions: list,
    top_dirs:   list,
    scan_path:  str,
    threshold:  int,
) -> str:
    """Build colour-coded terminal report. Returns plain text version."""
    now   = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = []

    print(f"\n{BOLD}{CYAN}{'='*60}{RESET}")
    print(f"{BOLD}{CYAN}  Disk Usage Report — {now}{RESET}")
    print(f"{BOLD}{CYAN}  System: {platform.system()} {platform.release()}{RESET}")
    print(f"{BOLD}{CYAN}{'='*60}{RESET}\n")
    lines.append(f"Disk Usage Report — {now}")
    lines.append(f"System: {platform.system()} {platform.release()}")
    lines.append("=" * 60)

    # ── Partition summary ─────────────────────────────────────────────────────
    print(f"{BOLD}Partition / Drive Summary:{RESET}")
    lines.append("\nPartition / Drive Summary:")

    warnings = []
    for p in partitions:
        bar_filled = int(p["percent"] / 5)
        bar_empty  = 20 - bar_filled
        bar        = "=" * bar_filled + "-" * bar_empty   # ASCII bar (works everywhere)

        if p["percent"] >= threshold:
            colour = RED
            tag    = "  << WARNING"
            warnings.append(p)
        elif p["percent"] >= threshold - 10:
            colour = YELLOW
            tag    = ""
        else:
            colour = GREEN
            tag    = ""

        line = (
            f"  {p['mount']:<14} "
            f"[{bar}] {p['percent']:5.1f}%  "
            f"{bytes_to_human(p['used'])} / {bytes_to_human(p['total'])}{tag}"
        )
        print(f"{colour}{line}{RESET}")
        lines.append(line)

    # ── Top directories ───────────────────────────────────────────────────────
    print(f"\n{BOLD}Top {len(top_dirs)} Largest Items under '{scan_path}':{RESET}")
    lines.append(f"\nTop {len(top_dirs)} Largest Items under '{scan_path}':")

    for rank, d in enumerate(top_dirs, 1):
        line = f"  {rank:>2}. {d['size_human']:>10}   {d['path']}"
        print(f"  {rank:>2}. {CYAN}{d['size_human']:>10}{RESET}   {d['path']}")
        lines.append(line)

    # ── Warnings summary ──────────────────────────────────────────────────────
    if warnings:
        print(f"\n{RED}{BOLD}WARNINGS — above {threshold}%:{RESET}")
        lines.append(f"\nWARNINGS — above {threshold}%:")
        for w in warnings:
            msg = f"  {w['mount']} is at {w['percent']}% ({bytes_to_human(w['free'])} free)"
            print(f"{RED}{msg}{RESET}")
            lines.append(msg)
    else:
        ok = f"  All drives/partitions below {threshold}% — no action needed."
        print(f"{GREEN}{ok}{RESET}")
        lines.append(ok)

    print(f"\n{BOLD}{CYAN}{'='*60}{RESET}\n")
    lines.append("=" * 60)
    return "\n".join(lines)


def send_slack(webhook_url: str, report_text: str, warnings: list) -> bool:
    """Send report to Slack. Uses only stdlib urllib."""
    colour = "danger" if warnings else "good"
    header = (
        ":warning: *Disk Usage WARNING* — action required"
        if warnings
        else ":white_check_mark: *Disk Usage Report* — all clear"
    )
    payload = {
        "text": header,
        "attachments": [{
            "color": colour,
            "text":  f"```{report_text}```",
            "footer": "disk-usage-reporter",
            "ts":     int(datetime.now().timestamp()),
        }],
    }
    data = json.dumps(payload).encode("utf-8")
    req  = urllib.request.Request(
        webhook_url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status == 200:
                print(f"{GREEN}Slack notification sent successfully.{RESET}")
                return True
            print(f"{YELLOW}Slack returned status: {resp.status}{RESET}")
            return False
    except urllib.error.URLError as e:
        print(f"{RED}Failed to send Slack notification: {e}{RESET}")
        return False


def save_report(report_text: str, output_path: str) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report_text, encoding="utf-8")
    print(f"Report saved to: {output_path}")


def main():
    # Smart default path: C:\Users on Windows, /home on Linux/Mac
    if IS_WINDOWS:
        default_path = r"C:\Users"
    else:
        default_path = "/home"

    parser = argparse.ArgumentParser(
        description="Disk Usage Reporter — cross-platform (Windows, Linux, Mac)"
    )
    parser.add_argument(
        "--path",
        default=default_path,
        help=f"Path to scan for large directories (default: {default_path})",
    )
    parser.add_argument(
        "--top", type=int, default=10,
        help="Number of largest directories to show (default: 10)",
    )
    parser.add_argument(
        "--threshold", type=int, default=80,
        help="Warn when drive/partition usage exceeds this %% (default: 80)",
    )
    parser.add_argument(
        "--slack-webhook",
        default=os.environ.get("SLACK_WEBHOOK_URL", ""),
        help="Slack incoming webhook URL (or set SLACK_WEBHOOK_URL env var)",
    )
    parser.add_argument(
        "--output", default="",
        help="Save plain-text report to this file path (optional)",
    )
    args = parser.parse_args()

    print(f"{CYAN}Scanning drives/partitions...{RESET}")
    partitions = get_partition_usage()

    top_dirs = get_top_directories(args.path, args.top)

    report_text = build_terminal_report(
        partitions, top_dirs, args.path, args.threshold
    )

    if args.output:
        save_report(report_text, args.output)

    warnings = [p for p in partitions if p["percent"] >= args.threshold]

    if args.slack_webhook:
        send_slack(args.slack_webhook, report_text, warnings)
    else:
        print(
            f"{YELLOW}Tip: set SLACK_WEBHOOK_URL env var to enable Slack notifications.{RESET}"
        )

    if warnings:
        sys.exit(1)


if __name__ == "__main__":
    main()