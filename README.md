# System Resource Monitor

A lightweight Windows utility that continuously monitors CPU, memory, and disk usage, logs all readings to a file, and fires desktop notifications when configurable thresholds are breached.

## Features

- Monitors CPU, memory, and all fixed disk drives
- Windows desktop toast notifications via [winotify](https://github.com/versa-syahptr/winotify)
- Alert cooldown — no notification spam (configurable, default: 5 minutes)
- Logs every poll to `monitor.log` with timestamps (`INFO` normally, `WARNING` on breach)
- Graceful shutdown on `Ctrl+C` with a final log entry
- All thresholds and intervals configurable in one place at the top of the script

## Requirements

- Windows 10 or 11
- Python 3.9+

## Installation

```powershell
pip install -r requirements.txt
```

## Usage

```powershell
python monitor.py
```

Press **Ctrl+C** to stop cleanly.

## Configuration

Open `monitor.py` and edit the `CONFIG` line near the top:

```python
CONFIG = Config(
    poll_interval=5,        # seconds between each reading
    cpu_threshold=90.0,     # alert when CPU exceeds this %
    memory_threshold=85.0,  # alert when memory exceeds this %
    disk_threshold=90.0,    # alert when any fixed drive exceeds this %
    cooldown_minutes=5,     # minimum minutes between repeat alerts for the same metric
    log_file="monitor.log", # log file path (relative to working directory)
    app_id="System Monitor" # name shown in Windows notifications
)
```

## Log output

```
2026-05-23 14:00:01  INFO     Monitor starting — interval=5s  thresholds: CPU>90%  MEM>85%  DISK>90%  cooldown=5min
2026-05-23 14:00:06  INFO     CPU=12.3%  MEM=61.4%  DISK [ C:\=47.2% ]
2026-05-23 14:00:11  WARNING  CPU=93.7%  MEM=61.4%  DISK [ C:\=47.2% ]
2026-05-23 14:00:11  WARNING    CPU 93.7% exceeds threshold 90%
```

## Files

| File | Description |
|---|---|
| `monitor.py` | Main script |
| `requirements.txt` | Python dependencies |
| `monitor.log` | Generated at runtime — not committed to git |
