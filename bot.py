"""
AASU Seat Monitor Bot
Watches ALL "College requirements" courses from your student schedule.
Alerts via Telegram the moment any section's capacity changes.

API: getstudentschedule — returns your full schedule including all sections
     with capacity, course_section_name, and faculty fields.
"""

import os
import time
import logging
import requests
from datetime import datetime

# ─────────────────────────────────────────────────────────────────────────────
#  CONFIGURATION — fill these in or set as environment variables
# ─────────────────────────────────────────────────────────────────────────────

# Paste the three encoded IDs from the URL you provided:
STUDENT_ID      = os.getenv("STUDENT_ID",      "LcQiM3fWceKCsh2riyU9yw%3D%3D")
SEM_GROUP_ID    = os.getenv("SEM_GROUP_ID",     "xQoPor21LdLgE9Por21LddJxaVD8zXBMvg%3D%3D")
CURR_PLAN_ID    = os.getenv("CURR_PLAN_ID",     "WuUXPcrgIO8N1nBpxrz2sg%3D%3D")

# Session token — from the "token:" request header in DevTools
AASU_TOKEN      = os.getenv("AASU_TOKEN",       "PASTE_YOUR_TOKEN_HERE")

# Semester ID — from the "Semester:" request header (420)
SEMESTER_ID     = os.getenv("SEMESTER_ID",      "420")

# Institution ID — from the "Institution:" request header (1)
INSTITUTION     = os.getenv("INSTITUTION",      "1")

# Telegram — get from @BotFather and @userinfobot
TELEGRAM_TOKEN  = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT   = os.getenv("TELEGRAM_CHAT_ID",   "")

# How often to check in seconds
POLL_INTERVAL   = int(os.getenv("POLL_INTERVAL", "10"))

# ─────────────────────────────────────────────────────────────────────────────

API_URL = (
    f"https://aasubackend.creatrixcampus.com/api/v1/studentcsrschedules/"
    f"getstudentschedule/id/{STUDENT_ID}/"
    f"semgroupid/{SEM_GROUP_ID}/"
    f"currplanid/{CURR_PLAN_ID}"
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


def headers() -> dict:
    return {
        "Accept":           "application/json, text/plain, */*",
        "token":            AASU_TOKEN,
        "Semester":         SEMESTER_ID,
        "Institution":      INSTITUTION,
        "Origin":           "https://aasu.creatrixcampus.com",
        "Referer":          "https://aasu.creatrixcampus.com/",
        "User-Agent":       "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/148.0.0.0 Safari/537.36",
        "Accept-Language":  "en-US,en;q=0.9,ar;q=0.8",
    }


def fetch_schedule() -> list:
    """
    Calls the real endpoint and returns a flat list of course objects.
    The response is a nested structure; we walk it to find every object
    that has a course_section_name field.
    """
    try:
        r = requests.get(API_URL, headers=headers(), timeout=15)
        r.raise_for_status()
        data = r.json()
    except requests.RequestException as e:
        log.error(f"Request failed: {e}")
        return []
    except ValueError:
        log.error("Invalid JSON in response")
        return []

    # Walk whatever structure comes back and collect all dicts
    # that have the fields we care about.
    courses = []
    _walk(data, courses)
    return courses


def _walk(node, out: list):
    """Recursively find all dicts that look like course sections."""
    if isinstance(node, dict):
        if "course_section_name" in node and "capacity" in node:
            out.append(node)
        else:
            for v in node.values():
                _walk(v, out)
    elif isinstance(node, list):
        for item in node:
            _walk(item, out)


def section_key(course: dict) -> str:
    """Unique key for a course section."""
    return str(course.get("course_section_id", course.get("course_section_name", "")))


def capacity_of(course: dict) -> int:
    """Return the capacity as an int, defaulting to -1 if missing/null."""
    val = course.get("capacity")
    try:
        return int(val) if val is not None else -1
    except (TypeError, ValueError):
        return -1


def send_telegram(text: str):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        # No Telegram configured — just print loudly
        print("\n" + "━" * 55)
        print("  🚨  SEAT ALERT  🚨")
        print(text)
        print("━" * 55 + "\n")
        return
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT, "text": text, "parse_mode": "HTML"},
            timeout=10,
        )
        if r.ok:
            log.info("Telegram ✓ notification sent")
        else:
            log.error(f"Telegram error: {r.text}")
    except Exception as e:
        log.error(f"Telegram send failed: {e}")


def build_alert(course: dict, old_cap: int, new_cap: int) -> str:
    name     = course.get("course_section_name", "Unknown")
    faculty  = course.get("faculty", "Unknown instructor")
    total    = course.get("total_capacity", "?")
    now      = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    direction = "📈 OPENED" if new_cap > old_cap else "📉 DECREASED"

    return (
        f"🔔 <b>Seat change detected!</b>\n\n"
        f"📘 Course:     <b>{name}</b>\n"
        f"👨‍🏫 Instructor: <b>{faculty}</b>\n"
        f"💺 Capacity:   <b>{old_cap} → {new_cap}</b>  {direction}\n"
        f"🏫 Total cap:  {total}\n"
        f"🕐 Time:       {now}\n\n"
        f"👉 https://aasu.creatrixcampus.com/"
    )


def main():
    log.info("━" * 50)
    log.info("AASU Seat Monitor started")
    log.info(f"Polling every {POLL_INTERVAL}s")
    log.info("━" * 50)

    # Seed the initial state on first run
    last_state: dict[str, int] = {}
    first_run = True

    while True:
        courses = fetch_schedule()

        if not courses:
            log.warning("No courses returned — check your token or IDs")
            time.sleep(POLL_INTERVAL)
            continue

        if first_run:
            for c in courses:
                last_state[section_key(c)] = capacity_of(c)
                log.info(
                    f"  Tracking  {c.get('course_section_name','?'):20s}  "
                    f"cap={capacity_of(c)}  "
                    f"instructor={c.get('faculty','?')}"
                )
            log.info(f"Tracking {len(last_state)} sections. Watching for changes...")
            first_run = False
        else:
            for c in courses:
                key     = section_key(c)
                new_cap = capacity_of(c)
                old_cap = last_state.get(key, -1)

                if old_cap == -1:
                    # New section appeared
                    last_state[key] = new_cap
                    continue

                if new_cap != old_cap:
                    log.info(
                        f"CHANGE  {c.get('course_section_name','?')}  "
                        f"{old_cap} → {new_cap}"
                    )
                    send_telegram(build_alert(c, old_cap, new_cap))
                    last_state[key] = new_cap

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
