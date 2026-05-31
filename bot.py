"""
AASU Seat Monitor Bot — Multi-subscriber edition
Anyone who sends /start to the bot gets alerts.
Subscribers are saved to subscribers.txt so they survive restarts.
"""

import os
import time
import logging
import threading
import requests
from datetime import datetime

# ─────────────────────────────────────────────────────────────────────────────
#  CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────
STUDENT_ID      = os.getenv("STUDENT_ID",      "LcQiM3fWceKCsh2riyU9yw%3D%3D")
SEM_GROUP_ID    = os.getenv("SEM_GROUP_ID",     "xQoPor21LdLgE9Por21LddJxaVD8zXBMvg%3D%3D")
CURR_PLAN_ID    = os.getenv("CURR_PLAN_ID",     "WuUXPcrgIO8N1nBpxrz2sg%3D%3D")
AASU_TOKEN      = os.getenv("AASU_TOKEN",       "PASTE_YOUR_TOKEN_HERE")
SEMESTER_ID     = os.getenv("SEMESTER_ID",      "420")
INSTITUTION     = os.getenv("INSTITUTION",      "1")
TELEGRAM_TOKEN  = os.getenv("TELEGRAM_BOT_TOKEN", "")
POLL_INTERVAL   = int(os.getenv("POLL_INTERVAL", "10"))
OWNER_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID", "")   # always gets alerts even without /start

SUBSCRIBERS_FILE = "subscribers.txt"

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

# ─────────────────────────────────────────────────────────────────────────────
#  SUBSCRIBER MANAGEMENT
# ─────────────────────────────────────────────────────────────────────────────
def load_subscribers() -> set:
    subs = set()
    if OWNER_CHAT_ID:
        subs.add(OWNER_CHAT_ID)
    try:
        with open(SUBSCRIBERS_FILE) as f:
            for line in f:
                line = line.strip()
                if line:
                    subs.add(line)
    except FileNotFoundError:
        pass
    return subs


def save_subscriber(chat_id: str):
    existing = load_subscribers()
    if chat_id not in existing:
        with open(SUBSCRIBERS_FILE, "a") as f:
            f.write(chat_id + "\n")
        log.info(f"New subscriber: {chat_id}  (total: {len(existing)+1})")


def remove_subscriber(chat_id: str):
    subs = load_subscribers()
    subs.discard(chat_id)
    with open(SUBSCRIBERS_FILE, "w") as f:
        for s in subs:
            if s != OWNER_CHAT_ID:
                f.write(s + "\n")
    log.info(f"Unsubscribed: {chat_id}")

# ─────────────────────────────────────────────────────────────────────────────
#  TELEGRAM
# ─────────────────────────────────────────────────────────────────────────────
def send_to(chat_id: str, text: str):
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
            timeout=10,
        )
        if not r.ok:
            log.error(f"Telegram error for {chat_id}: {r.text}")
    except Exception as e:
        log.error(f"Telegram send failed for {chat_id}: {e}")


def broadcast(text: str):
    subs = load_subscribers()
    if not subs:
        log.warning("No subscribers yet")
        return
    for chat_id in subs:
        send_to(chat_id, text)
    log.info(f"Broadcast sent to {len(subs)} subscriber(s)")

# ─────────────────────────────────────────────────────────────────────────────
#  TELEGRAM UPDATE LISTENER  (handles /start and /stop)
# ─────────────────────────────────────────────────────────────────────────────
last_update_id = 0

def poll_telegram_updates():
    global last_update_id
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates",
            params={"offset": last_update_id + 1, "timeout": 5},
            timeout=10,
        )
        if not r.ok:
            return
        updates = r.json().get("result", [])
        for update in updates:
            last_update_id = update["update_id"]
            msg = update.get("message", {})
            chat_id = str(msg.get("chat", {}).get("id", ""))
            text = msg.get("text", "").strip().lower()

            if not chat_id:
                continue

            if text.startswith("/start"):
                save_subscriber(chat_id)
                subs = load_subscribers()
                send_to(chat_id,
                    "✅ <b>Subscribed!</b>\n\n"
                    "You'll get an instant alert whenever a seat opens or closes "
                    "in the AASU summer schedule.\n\n"
                    f"👥 Total subscribers: {len(subs)}\n\n"
                    "Send /stop to unsubscribe."
                )
            elif text.startswith("/stop"):
                remove_subscriber(chat_id)
                send_to(chat_id, "🔕 You've been unsubscribed. Send /start anytime to re-subscribe.")

            elif text.startswith("/status"):
                subs = load_subscribers()
                send_to(chat_id, f"👥 <b>{len(subs)}</b> subscriber(s) currently active.")

    except Exception as e:
        log.error(f"Update poll error: {e}")


def telegram_listener():
    """Runs in background thread, polls for /start and /stop every 3s."""
    log.info("Telegram listener started")
    while True:
        poll_telegram_updates()
        time.sleep(3)

# ─────────────────────────────────────────────────────────────────────────────
#  AASU API
# ─────────────────────────────────────────────────────────────────────────────
def aasu_headers() -> dict:
    return {
        "Accept":          "application/json, text/plain, */*",
        "token":           AASU_TOKEN,
        "Semester":        SEMESTER_ID,
        "Institution":     INSTITUTION,
        "Origin":          "https://aasu.creatrixcampus.com",
        "Referer":         "https://aasu.creatrixcampus.com/",
        "User-Agent":      "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/148.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
    }


def fetch_schedule() -> list:
    try:
        r = requests.get(API_URL, headers=aasu_headers(), timeout=15)
        r.raise_for_status()
        data = r.json()
    except requests.RequestException as e:
        log.error(f"Request failed: {e}")
        return []
    except ValueError:
        log.error("Invalid JSON in response")
        return []
    courses = []
    _walk(data, courses)
    return courses


def _walk(node, out: list):
    if isinstance(node, dict):
        if "course_section_name" in node and "capacity" in node:
            out.append(node)
        else:
            for v in node.values():
                _walk(v, out)
    elif isinstance(node, list):
        for item in node:
            _walk(item, out)


def section_key(c: dict) -> str:
    return str(c.get("course_section_id", c.get("course_section_name", "")))


def capacity_of(c: dict) -> int:
    val = c.get("capacity")
    try:
        return int(val) if val is not None else -1
    except (TypeError, ValueError):
        return -1


def build_alert(c: dict, old_cap: int, new_cap: int) -> str:
    direction = "📈 OPENED" if new_cap > old_cap else "📉 DECREASED"
    return (
        f"🔔 <b>Seat change!</b>\n\n"
        f"📘 Course:     <b>{c.get('course_section_name','?')}</b>\n"
        f"👨‍🏫 Instructor: <b>{c.get('faculty','?')}</b>\n"
        f"💺 Capacity:   <b>{old_cap} → {new_cap}</b>  {direction}\n"
        f"🕐 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        f"👉 https://aasu.creatrixcampus.com/"
    )

# ─────────────────────────────────────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────────────────────────────────────
def main():
    log.info("━" * 50)
    log.info("AASU Seat Monitor started (multi-subscriber)")
    log.info(f"Polling every {POLL_INTERVAL}s")
    log.info("━" * 50)

    # Start Telegram listener in background
    t = threading.Thread(target=telegram_listener, daemon=True)
    t.start()

    last_state: dict[str, int] = {}
    first_run = True

    while True:
        courses = fetch_schedule()

        if not courses:
            log.warning("No courses returned — check your token or IDs")
            time.sleep(POLL_INTERVAL)
            continue

        if first_run:
            open_seats = []
            for c in courses:
                cap = capacity_of(c)
                last_state[section_key(c)] = cap
                log.info(
                    f"  Tracking  {c.get('course_section_name','?'):20s}  "
                    f"cap={cap}  instructor={c.get('faculty','?')}"
                )
                if cap > 0:
                    open_seats.append(c)

            total = len(last_state)
            log.info(f"Tracking {total} sections. Watching for changes...")

            open_lines = ""
            if open_seats:
                open_lines = "\n\n⚠️ <b>Already open right now:</b>\n"
                for c in open_seats:
                    open_lines += (
                        f"  • <b>{c.get('course_section_name','?')}</b> "
                        f"— {capacity_of(c)} seat(s) "
                        f"({c.get('faculty','?')})\n"
                    )
                open_lines += "\n👉 https://aasu.creatrixcampus.com/"

            broadcast(
                f"✅ <b>AASU Seat Monitor is live!</b>\n\n"
                f"👀 Watching <b>{total} sections</b> every {POLL_INTERVAL}s\n"
                f"🔔 You'll be notified instantly on any seat change."
                f"{open_lines}"
            )
            first_run = False

        else:
            for c in courses:
                key     = section_key(c)
                new_cap = capacity_of(c)
                old_cap = last_state.get(key, -1)

                if old_cap == -1:
                    last_state[key] = new_cap
                    continue

                if new_cap != old_cap:
                    log.info(f"CHANGE  {c.get('course_section_name','?')}  {old_cap} → {new_cap}")
                    broadcast(build_alert(c, old_cap, new_cap))
                    last_state[key] = new_cap

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
