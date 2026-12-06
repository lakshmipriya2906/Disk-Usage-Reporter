# Disk Usage Reporter

![CI](https://github.com/viswa-tej/disk-usage-reporter/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A production-grade disk usage monitoring tool that:
- Finds the **top 10 largest directories** under any path
- **Warns when any partition exceeds 80%** usage (configurable)
- Sends a **formatted Slack notification** with colour-coded severity
- Saves a **plain-text report** to disk for audit trails
- Exits with **code 1** when warnings exist — cron-friendly

---

## Architecture

```
disk_reporter.sh (cron entry point)
        │
        ▼
disk_reporter.py
  ├── get_partition_usage()     # shutil.disk_usage() across all mounts
  ├── get_top_directories()     # du -sb --max-depth=1 (fast) or os.scandir() (fallback)
  ├── build_terminal_report()   # colour-coded terminal output + plain text
  └── send_slack()              # stdlib urllib — no requests dependency
```

---

## Quick Start

```bash
# Clone
git clone https://github.com/viswa-tej/disk-usage-reporter
cd disk-usage-reporter

# Run immediately — no install needed, only Python stdlib used
python3 disk_reporter.py

# Scan a specific path, custom threshold
python3 disk_reporter.py --path /home --threshold 85 --top 5

# With Slack notifications
export SLACK_WEBHOOK_URL="https://hooks.slack.com/services/YOUR/WEBHOOK/URL"
python3 disk_reporter.py

# Save report to file
python3 disk_reporter.py --output reports/weekly.txt
```

---

## Command Line Options

| Flag | Default | Description |
|---|---|---|
| `--path` | `/` | Root path to scan for large directories |
| `--top` | `10` | Number of largest directories to show |
| `--threshold` | `80` | Warn when partition usage exceeds this % |
| `--slack-webhook` | env var | Slack incoming webhook URL |
| `--output` | none | Save report to this file path |

---

## Sample Output

```
============================================================
  Disk Usage Report — 2025-05-15 09:30:00
============================================================

Partition Summary:
  /                    [████████████░░░░░░░░]  62.3%  186.9 GB / 300.0 GB
  /boot                [███░░░░░░░░░░░░░░░░░]  18.5%  185.0 MB / 1.0 GB

Top 10 Largest Directories under '/':
   1.    186.9 GB   /usr
   2.     24.3 GB   /home
   3.      8.1 GB   /var
   4.      2.4 GB   /opt
   ...

  All partitions below 80% — no action needed.
============================================================
```

---

## Slack Notification

When a partition exceeds the threshold, the report is sent to Slack:

- **Red attachment** if any partition is above threshold (⚠ WARNING)
- **Green attachment** if all partitions are healthy (✅ all clear)

### How to get a Slack webhook URL
1. Go to `api.slack.com/apps` → Create New App → From scratch
2. Add feature: Incoming Webhooks → Activate
3. Click "Add New Webhook to Workspace" → pick your channel
4. Copy the webhook URL → set as `SLACK_WEBHOOK_URL`

---

## Cron Setup (run every Sunday at 8am)

```bash
# Edit crontab
crontab -e

# Add this line:
0 8 * * 0 SLACK_WEBHOOK_URL=https://hooks.slack.com/... /path/to/disk_reporter.sh / 80 >> /var/log/disk_reporter.log 2>&1
```

**Cron expression breakdown:**
- `0` — minute 0
- `8` — hour 8 (8am)
- `*` — every day of month
- `*` — every month
- `0` — day of week 0 = Sunday

---

## Running Tests

```bash
# Install pytest (only test dependency)
pip install pytest pytest-cov

# Run all tests
python -m pytest test_disk_reporter.py -v

# Run with coverage
python -m pytest test_disk_reporter.py -v --cov=disk_reporter --cov-report=term-missing
```

---

## CI/CD Pipeline

GitHub Actions runs on every push and PR:

| Job | What it does |
|---|---|
| test (3.10, 3.11, 3.12) | pytest across 3 Python versions |
| lint | flake8 style check |
| security | Bandit security scan |

---

## Zero External Dependencies

This tool uses **only Python standard library**:
- `os`, `sys`, `shutil` — filesystem operations
- `subprocess` — calls system `du` for fast scanning
- `urllib.request` — Slack HTTP notifications
- `argparse` — CLI argument parsing
- `json` — Slack payload serialisation
- `pathlib` — cross-platform path handling

No `pip install` needed to run it.

---

## What I Learned

- `shutil.disk_usage()` is cross-platform but misses network mounts — `df` gives more accurate partition data on Linux
- `subprocess` timeout prevents the script hanging on unresponsive NFS mounts
- Exiting with code 1 when warnings exist makes the script composable — `cron`, `Nagios`, `Datadog` can all detect failures via exit codes
- Pure `urllib.request` for HTTP is more portable than `requests` — no dependency management for ops scripts
- `du --max-depth=1` is 50x faster than Python's `os.scandir()` recursion for large filesystems

---

## Part of 90-Day SRE/DevOps Project Series

This is **Week 1 Day 6** of a daily project series building SRE, DevOps, DevSecOps, and Platform Engineering skills.

**Tools used:** Python · Bash · GitHub Actions · Slack webhooks · cron
**Skills demonstrated:** Monitoring · Alerting · Automation · CI/CD · Security scanning
