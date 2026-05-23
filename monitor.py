"""
System Resource Monitor for Windows
=====================================
Monitors CPU, memory, and disk usage and fires Windows desktop notifications
when configurable thresholds are breached. All readings are appended to a
timestamped log file (monitor.log) alongside console output.

Requirements:
    pip install -r requirements.txt

Usage:
    python monitor.py

Stop:
    Press Ctrl+C — the monitor shuts down cleanly and writes a final log entry.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import psutil

try:
    from winotify import Notification
    from winotify import audio as winotify_audio
    _NOTIFICATIONS_AVAILABLE = True
except ImportError:
    _NOTIFICATIONS_AVAILABLE = False


# ---------------------------------------------------------------------------
# Configuration — edit the CONFIG instance at the bottom of this section.
# ---------------------------------------------------------------------------

@dataclass
class Config:
    """All tuneable parameters in one place.  Change CONFIG below, not this class."""

    # Seconds between each poll cycle.
    poll_interval: int = 5

    # Alert thresholds (0–100 %).  A reading strictly above these fires an alert.
    cpu_threshold: float = 90.0
    memory_threshold: float = 85.0
    disk_threshold: float = 90.0

    # Minimum minutes to wait before repeating a notification for the same metric.
    cooldown_minutes: int = 5

    # Log file path — relative to the working directory the script is run from.
    log_file: str = "monitor.log"

    # App name displayed in Windows toast notifications.
    app_id: str = "System Monitor"


# << Adjust thresholds, intervals, and cooldown here >>
CONFIG = Config()


# ---------------------------------------------------------------------------
# Logging — simultaneous file (appended) and console output.
# ---------------------------------------------------------------------------

def setup_logging(cfg: Config) -> logging.Logger:
    """Return a logger that writes to both monitor.log and stdout."""
    logger = logging.getLogger("monitor")
    logger.setLevel(logging.DEBUG)

    formatter = logging.Formatter(
        "%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(cfg.log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.DEBUG)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


# ---------------------------------------------------------------------------
# Cooldown tracker — prevents notification spam for the same metric.
# ---------------------------------------------------------------------------

class CooldownTracker:
    """
    Records when each metric last fired a notification.

    A metric is suppressed until either:
      - the cooldown window expires, OR
      - the metric recovers below its threshold and then breaches again
        (reset() is called on recovery, so the next breach re-alerts immediately).
    """

    def __init__(self, cooldown_minutes: int) -> None:
        self._cooldown = timedelta(minutes=cooldown_minutes)
        self._last_alert: dict[str, datetime] = {}

    def should_alert(self, key: str) -> bool:
        """True if no notification has fired for *key* within the cooldown window."""
        last = self._last_alert.get(key)
        return last is None or (datetime.now() - last) >= self._cooldown

    def record(self, key: str) -> None:
        """Mark that a notification just fired for *key*."""
        self._last_alert[key] = datetime.now()

    def reset(self, key: str) -> None:
        """Clear the cooldown so the next breach for *key* fires immediately."""
        self._last_alert.pop(key, None)


# ---------------------------------------------------------------------------
# Windows toast notification helper.
# ---------------------------------------------------------------------------

def send_notification(app_id: str, metric: str, value: float, threshold: float) -> None:
    """
    Fire a Windows desktop toast notification for a threshold breach.
    Silently no-ops if winotify is not installed or the notification fails,
    so a notification problem never crashes the monitoring loop.
    """
    if not _NOTIFICATIONS_AVAILABLE:
        return
    try:
        toast = Notification(
            app_id=app_id,
            title=f"Resource Alert: {metric}",
            msg=f"{metric} is at {value:.1f}% (threshold: {threshold:.0f}%)",
            duration="short",
        )
        toast.set_audio(winotify_audio.Default, loop=False)
        toast.show()
    except Exception as exc:
        logging.getLogger("monitor").debug("Notification skipped: %s", exc)


# ---------------------------------------------------------------------------
# Metric collection helpers.
# ---------------------------------------------------------------------------

def get_cpu_percent() -> float:
    """
    Return CPU usage (%) measured since the previous call.
    psutil.cpu_percent(interval=None) is non-blocking; call it once as a
    warmup in main() before the loop so the first real reading isn't 0.0.
    """
    return psutil.cpu_percent(interval=None)


def get_memory_percent() -> float:
    """Return current virtual-memory usage as a percentage."""
    return psutil.virtual_memory().percent


def get_disk_usages() -> dict[str, float]:
    """
    Return {mountpoint: percent_used} for every fixed drive the OS can read.

    Drives that raise an error (e.g. a USB drive just removed, or a partition
    without read permission) are skipped individually so a bad drive never
    crashes the monitoring loop.
    """
    logger = logging.getLogger("monitor")
    usages: dict[str, float] = {}

    for partition in psutil.disk_partitions(all=False):
        # Skip optical drives and unrecognised filesystem types.
        if not partition.fstype or "cdrom" in partition.opts:
            continue
        try:
            usage = psutil.disk_usage(partition.mountpoint)
            usages[partition.mountpoint] = usage.percent
        except PermissionError:
            pass  # Readable by the OS but not by this process — skip silently.
        except OSError as exc:
            logger.debug("Skipping disk %s: %s", partition.mountpoint, exc)

    return usages


# ---------------------------------------------------------------------------
# Single poll cycle — collect, log, alert.
# ---------------------------------------------------------------------------

def poll(cfg: Config, logger: logging.Logger, cooldown: CooldownTracker) -> None:
    """
    Collect all metrics, write a summary log line at INFO (or WARNING if any
    threshold is breached), log individual breach details, and fire desktop
    notifications subject to the cooldown policy.
    """
    cpu = get_cpu_percent()
    mem = get_memory_percent()
    disks = get_disk_usages()

    # Compact one-line summary written every poll.
    disk_parts = "  ".join(
        f"{mount}={pct:.1f}%" for mount, pct in sorted(disks.items())
    )
    summary = f"CPU={cpu:.1f}%  MEM={mem:.1f}%  DISK [ {disk_parts} ]"

    cpu_breach = cpu > cfg.cpu_threshold
    mem_breach = mem > cfg.memory_threshold
    disk_breaches = {m: p for m, p in disks.items() if p > cfg.disk_threshold}
    any_breach = cpu_breach or mem_breach or bool(disk_breaches)

    # Elevate the summary line to WARNING whenever something is out of range.
    if any_breach:
        logger.warning(summary)
    else:
        logger.info(summary)

    # --- CPU ---
    if cpu_breach:
        logger.warning("  CPU %.1f%% exceeds threshold %.0f%%", cpu, cfg.cpu_threshold)
        if cooldown.should_alert("cpu"):
            send_notification(cfg.app_id, "CPU Usage", cpu, cfg.cpu_threshold)
            cooldown.record("cpu")
    else:
        # Metric recovered — reset so the next breach fires immediately.
        cooldown.reset("cpu")

    # --- Memory ---
    if mem_breach:
        logger.warning("  Memory %.1f%% exceeds threshold %.0f%%", mem, cfg.memory_threshold)
        if cooldown.should_alert("memory"):
            send_notification(cfg.app_id, "Memory Usage", mem, cfg.memory_threshold)
            cooldown.record("memory")
    else:
        cooldown.reset("memory")

    # --- Disks (one independent cooldown per drive letter) ---
    for mount, pct in disks.items():
        key = f"disk:{mount}"
        if mount in disk_breaches:
            logger.warning(
                "  Disk %s %.1f%% exceeds threshold %.0f%%",
                mount, pct, cfg.disk_threshold,
            )
            if cooldown.should_alert(key):
                send_notification(
                    cfg.app_id, f"Disk Usage ({mount})", pct, cfg.disk_threshold
                )
                cooldown.record(key)
        else:
            cooldown.reset(key)


# ---------------------------------------------------------------------------
# Entry point.
# ---------------------------------------------------------------------------

def main() -> None:
    cfg = CONFIG
    logger = setup_logging(cfg)

    if not _NOTIFICATIONS_AVAILABLE:
        logger.warning(
            "winotify not found — desktop notifications are disabled. "
            "Install with: pip install winotify"
        )

    logger.info(
        "Monitor starting — interval=%ds  thresholds: CPU>%.0f%%  MEM>%.0f%%"
        "  DISK>%.0f%%  cooldown=%dmin",
        cfg.poll_interval,
        cfg.cpu_threshold,
        cfg.memory_threshold,
        cfg.disk_threshold,
        cfg.cooldown_minutes,
    )

    # One warmup call so the first cpu_percent reading reflects real usage
    # rather than returning 0.0 (psutil requires a prior baseline sample).
    psutil.cpu_percent(interval=None)

    cooldown = CooldownTracker(cfg.cooldown_minutes)

    try:
        while True:
            poll(cfg, logger, cooldown)
            time.sleep(cfg.poll_interval)
    except KeyboardInterrupt:
        logger.info("Monitor stopped cleanly (Ctrl+C).")


if __name__ == "__main__":
    main()
