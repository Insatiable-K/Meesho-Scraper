# scheduler.py
# ─────────────────────────────────────────────────────────────────────────────
# Runs the scraper + cleaner automatically on a schedule.
# Default: every day at 2:00 AM.
#
# How to run:
#   python scheduler.py
#
# Leave this running in the background. It will wake up at 2am, scrape,
# clean, then go back to sleep until the next day.
#
# To change the schedule, edit the cron parameters below.
# ─────────────────────────────────────────────────────────────────────────────

import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import subprocess
import os
import time
from datetime import datetime
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger


# ── PATHS ─────────────────────────────────────────────────────────────────────
BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
SCRAPER_PATH = os.path.join(BASE_DIR, "scraper", "scraperV2.py")
CLEANER_PATH = os.path.join(BASE_DIR, "scraper", "clean_data.py")
LOG_PATH     = os.path.join(BASE_DIR, "data", "scheduler.log")


# ── LOGGER ────────────────────────────────────────────────────────────────────
def log(message: str):
    """Write a timestamped message to both terminal and log file."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {message}"
    print(line)
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")


# ── SCRAPE JOB ────────────────────────────────────────────────────────────────
def run_scrape_job():
    """
    The job that runs on schedule.
    Runs scraper then cleaner, logs all output.
    """
    log("=" * 50)
    log("Scheduled scrape job starting...")

    # Step 1 — Run scraper
    log("Running scraper...")
    try:
        result = subprocess.run(
            [sys.executable, SCRAPER_PATH],
            capture_output=True,
            text=True,
            timeout=3600  # 1 hour max — prevents hung jobs
        )
        if result.stdout:
            for line in result.stdout.strip().split("\n"):
                log(f"  [scraper] {line}")
        if result.returncode != 0 and result.stderr:
            log(f"  [scraper] ERROR: {result.stderr[-500:]}")
            log("Scraper failed — skipping cleaner")
            return
        log("Scraper completed successfully")
    except subprocess.TimeoutExpired:
        log("Scraper timed out after 1 hour — check your connection")
        return
    except Exception as e:
        log(f"Scraper crashed: {e}")
        return

    # Step 2 — Run cleaner
    log("Running data cleaner...")
    try:
        result = subprocess.run(
            [sys.executable, CLEANER_PATH],
            capture_output=True,
            text=True,
            timeout=300  # 5 minutes max
        )
        if result.stdout:
            for line in result.stdout.strip().split("\n"):
                log(f"  [cleaner] {line}")
        log("Cleaner completed successfully")
    except Exception as e:
        log(f"Cleaner crashed: {e}")

    log("Scheduled job finished")
    log("=" * 50)


# ── SCHEDULER SETUP ───────────────────────────────────────────────────────────
def main():
    scheduler = BlockingScheduler(timezone="Asia/Kolkata")

    # ── SCHEDULE CONFIG ───────────────────────────────────────────────────────
    # Default: every day at 2:00 AM IST
    # To change: edit hour and minute below
    #
    # Examples:
    #   Every day at 2:00 AM  → hour=2,  minute=0
    #   Every day at 6:00 AM  → hour=6,  minute=0
    #   Every 6 hours          → use IntervalTrigger(hours=6) instead
    #   Every Monday at 3 AM  → day_of_week='mon', hour=3, minute=0

    scheduler.add_job(
        run_scrape_job,
        trigger=CronTrigger(
            hour=2,
            minute=0,
            timezone="Asia/Kolkata"
        ),
        id="meesho_scrape",
        name="Meesho daily scrape",
        misfire_grace_time=3600,  # if job misfires (PC was off), run within 1hr
        max_instances=1           # never run two scrapes at the same time
    )

    job = scheduler.get_jobs()[0]
    next_run = getattr(job, "next_run_time", None) or getattr(job, "next_fire_time", None)
    if next_run:
        log(f"Scheduler started. Next run: {next_run.strftime('%Y-%m-%d %H:%M:%S IST')}")
    else:
        log("Scheduler started. Will run daily at 2:00 AM IST.")
    log("Logs saved to: data/scheduler.log")
    log("Press Ctrl+C to stop the scheduler.")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log("Scheduler stopped.")


if __name__ == "__main__":
    main()