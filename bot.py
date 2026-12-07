"""
AASU SIS Seat Monitor Bot
-------------------------
Polls https://sis.aasu.edu.kw/UI/StudentView/EarlySchedule.aspx every few
seconds with the ADMIN's session cookie, reads the "Available Seats" column,
and messages every subscriber whenever any section's seats change.
Subscribers never log in; they just press Start.

Telegram commands
  /start                 subscribe to all seat-change alerts
  /seats CCS230          current seats for a course
  /open                  every section with seats right now
  /stop                  unsubscribe
Admin only (ADMIN_CHAT_ID)
  /cookie <value>        swap in a fresh ASP.NET_SessionId without redeploying
  /status                bot health
"""

import html
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

# ─────────────────────────── config ───────────────────────────
SIS_URL = os.getenv("SIS_URL", "https://sis.aasu.edu.kw/UI/StudentView/EarlySchedule.aspx")
REGISTER_URL = "https://sis.aasu.edu.kw/UI/StudentViewAdmin/STD_CRS_REG_PLN.aspx"
SIS_COOKIE = os.getenv("SIS_COOKIE", "")            # ASP.NET_SessionId value (or "ASP.NET_SessionId=...")
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "")       # your own chat id
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "10"))
EXPIRED_RETRY = int(os.getenv("EXPIRED_RETRY", "30"))
DATA_DIR = os.getenv("DATA_DIR", "./data")
SUBS_FILE = os.path.join(DATA_DIR, "subscribers.json")
TABLE_ID = "ctl00_cntphmaster_grdEarlySchedule"
KW = timezone(timedelta(hours=3))

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("seatbot")

lock = threading.Lock()
state = {}             # key -> section dict
subs = {}              # chat_id(str) -> {}
health = {"last_ok": None, "expired": False, "polls": 0, "errors": 0}


# ─────────────────────────── helpers ──────────────────────────
def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").upper()


def now_kw() -> str:
    return datetime.now(KW).strftime("%Y-%m-%d %H:%M:%S")


def cookie_header(value: str) -> str:
    value = value.strip()
    if value.lower().startswith("cookie:"):
        value = value[7:].strip()
    return value if "=" in value else f"ASP.NET_SessionId={value}"


def load_subs():
    global subs
    try:
        with open(SUBS_FILE) as f:
            subs = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        subs = {}
    if ADMIN_CHAT_ID and ADMIN_CHAT_ID not in subs:
        subs[ADMIN_CHAT_ID] = {}
        save_subs()


def save_subs():
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = SUBS_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(subs, f, indent=2)
    os.replace(tmp, SUBS_FILE)


# ─────────────────────────── telegram ─────────────────────────
def tg(method: str, **params):
    if not BOT_TOKEN:
        log.warning("TELEGRAM_BOT_TOKEN not set; skipping %s", method)
        return None
    try:
        r = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=params, timeout=35)
        return r.json()
    except Exception as e:
        log.warning("Telegram %s failed: %s", method, e)
        return None


def send(chat_id, text):
    for i in range(0, len(text), 4000):  # Telegram limit is 4096
        tg("sendMessage", chat_id=chat_id, text=text[i:i + 4000], parse_mode="HTML",
           disable_web_page_preview=True)


def send_admin(text):
    if ADMIN_CHAT_ID:
        send(ADMIN_CHAT_ID, text)


# ─────────────────────────── scraping ─────────────────────────
class SessionExpired(Exception):
    pass


def parse_schedule(page: str) -> dict:
    """Parse the EarlySchedule grid. Rows with 11 cells start a section;
    rows with 2 cells are extra meeting days (rowspan continuation)."""
    soup = BeautifulSoup(page, "html.parser")
    table = soup.find("table", id=TABLE_ID)
    if table is None:
        raise SessionExpired("schedule table not found (session expired or page changed)")

    sections, last = {}, None
    for tr in table.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        cells = [re.sub(r"\s+", " ", td.get_text(" ", strip=True)).strip() for td in tds]
        if len(cells) == 11:
            code, name, credits, sec, method, day, tm, staff, hall, seats, wait = cells
            key = f"{norm(code)}-{norm(sec)}"
            last = {
                "key": key, "code": norm(code), "section": norm(sec), "name": name,
                "method": method, "meetings": [f"{day[:3]} {tm}"], "staff": staff or "TBA",
                "hall": hall, "seats": int(seats) if seats.isdigit() else 0,
                "wait": int(wait) if wait.isdigit() else 0,
            }
            sections[key] = last
        elif len(cells) == 2 and last is not None:
            last["meetings"].append(f"{cells[0][:3]} {cells[1]}")
    return sections


def fetch() -> dict:
    with lock:
        cookie = SIS_COOKIE
    if not cookie:
        raise SessionExpired("SIS_COOKIE is empty")
    headers = {
        "Cookie": cookie_header(cookie),
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Referer": "https://sis.aasu.edu.kw/UI/StudentView/Home.aspx",
        "Accept-Language": "en-US,en;q=0.9",
    }
    r = requests.get(SIS_URL, headers=headers, timeout=20)
    if "EarlySchedule" not in r.url:
        raise SessionExpired(f"redirected to {r.url}")
    r.raise_for_status()
    return parse_schedule(r.text)


# ─────────────────────────── formatting ───────────────────────
def describe(s: dict) -> str:
    return (f"<b>{s['code']}-{s['section']}</b> {html.escape(s['name'])}\n"
            f"   💺 {s['seats']} seats · ⏳ {s['wait']} wait · {s['method']}\n"
            f"   🕐 {html.escape(' / '.join(s['meetings']))}\n"
            f"   👨‍🏫 {html.escape(s['staff'])} · 🏫 {html.escape(s['hall'])}")


# ─────────────────────────── poll loop ────────────────────────
def change_line(s: dict, old) -> str:
    new = s["seats"]
    if old is None:
        icon, delta = "🆕", f"new section · <b>{new}</b> seats"
    elif old == 0 and new > 0:
        icon, delta = "🟢", f"{old} → <b>{new}</b>  OPEN"
    elif new == 0:
        icon, delta = "🔴", f"{old} → <b>0</b>  full"
    elif new > old:
        icon, delta = "📈", f"{old} → <b>{new}</b>"
    else:
        icon, delta = "📉", f"{old} → <b>{new}</b>"
    return (f"{icon} <b>{s['code']}-{s['section']}</b> {html.escape(s['name'])}\n"
            f"     💺 {delta}\n"
            f"     🕐 {html.escape(' / '.join(s['meetings']))} · {html.escape(s['staff'])}")


def send_blocks(chat_id, header: str, blocks: list, footer: str = ""):
    """Send blocks in as few messages as possible without splitting a block."""
    msg = header
    for b in blocks:
        if len(msg) + len(b) + len(footer) > 3800:
            send(chat_id, msg)
            msg = ""
        msg += ("\n\n" if msg else "") + b
    send(chat_id, msg + footer)


def notify_changes(old_state: dict, new_state: dict):
    changes = []
    for key, s in new_state.items():
        prev = old_state.get(key)
        if prev is None or prev["seats"] != s["seats"]:
            old = None if prev is None else prev["seats"]
            log.info("CHANGE %s  %s -> %s", key, old, s["seats"])
            # openings first, then everything else
            rank = 0 if (old == 0 and s["seats"] > 0) or old is None else 1
            changes.append((rank, key, change_line(s, old)))
    if not changes:
        return
    changes.sort()
    opened = sum(1 for r, _, _ in changes if r == 0)
    header = (f"🔔 <b>{len(changes)} seat change{'s' if len(changes) > 1 else ''}</b>"
              + (f" · 🟢 {opened} opened" if opened else "") + f"\n🕒 {now_kw()}")
    footer = f"\n\n👉 <a href=\"{REGISTER_URL}\">Register / Add / Drop</a>"
    with lock:
        chat_ids = list(subs.keys())
    for cid in chat_ids:
        send_blocks(cid, header, [c[2] for c in changes], footer)
        time.sleep(0.05)  # stay under Telegram rate limits


def poll_loop():
    global state
    first = True
    while True:
        try:
            new_state = fetch()
            health["polls"] += 1
            health["last_ok"] = now_kw()
            if health["expired"]:
                health["expired"] = False
                send_admin("✅ SIS session works again — monitoring resumed.")
            if first:
                log.info("Snapshot: %d sections", len(new_state))
                full = sum(1 for s in new_state.values() if s["seats"] == 0)
                send_admin(f"✅ <b>AASU Seat Monitor is live</b>\n👀 {len(new_state)} sections "
                           f"({full} full) · checking every {POLL_INTERVAL}s\n"
                           f"👥 {len(subs)} subscriber(s)")
                first = False
            else:
                notify_changes(state, new_state)
            with lock:
                state = new_state
            if health["polls"] % 6 == 0:
                log.info("heartbeat: poll #%d ok, %d sections", health["polls"], len(new_state))
            time.sleep(POLL_INTERVAL)

        except SessionExpired as e:
            log.warning("Session problem: %s", e)
            if not health["expired"]:
                health["expired"] = True
                send_admin("⚠️ <b>SIS session expired</b>\n\nLog in to sis.aasu.edu.kw, copy the "
                           "<code>ASP.NET_SessionId</code> cookie, and send:\n<code>/cookie YOUR_VALUE</code>")
            time.sleep(EXPIRED_RETRY)
        except Exception as e:
            health["errors"] += 1
            log.warning("Poll error: %s", e)
            time.sleep(min(60, POLL_INTERVAL * 2))


# ─────────────────────────── commands ─────────────────────────
HELP = ("🎓 <b>AASU Seat Monitor</b>\n\n"
        "✅ You're subscribed. You'll get a message every time seats change in any section.\n\n"
        "/seats CCS230 — current seats for a course\n"
        "/open — every section with seats right now\n"
        "/stop — unsubscribe")

ITEM_RE = re.compile(r"([A-Za-z]{2,4})\s*(\d{3})(?:\s*[-\s]\s*(\d{2}[A-Za-z]?)(?![\d]))?")


def parse_items(text: str) -> list:
    """'ccs 230-01a, SWE341' -> ['CCS230-01A', 'SWE341']"""
    out = []
    for code, num, sec in ITEM_RE.findall(text):
        item = f"{code.upper()}{num}" + (f"-{sec.upper()}" if sec else "")
        if item not in out:
            out.append(item)
    return out


def handle(chat_id: str, text: str):
    parts = text.strip().split()
    if not parts:
        return
    cmd = parts[0].split("@")[0].lower()

    if cmd == "/start":
        with lock:
            new = chat_id not in subs
            subs.setdefault(chat_id, {})
            save_subs()
        send(chat_id, HELP)
        if new and chat_id != ADMIN_CHAT_ID:
            send_admin(f"👤 New subscriber · total {len(subs)}")

    elif cmd == "/stop":
        with lock:
            subs.pop(chat_id, None)
            save_subs()
        send(chat_id, "👋 Unsubscribed. Send /start any time.")

    elif cmd == "/seats":
        items = parse_items(" ".join(parts[1:]))
        if not items:
            return send(chat_id, "Usage: <code>/seats CCS230</code>")
        with lock:
            snap = dict(state)
        hits = [s for a in items for s in snap.values()
                if (a == s["key"] if "-" in a else a == s["code"])]
        if hits:
            send_blocks(chat_id, "", [describe(s) for s in hits])
        else:
            send(chat_id, "Nothing found for that course.")

    elif cmd == "/open":
        with lock:
            snap = dict(state)
        hits = sorted((s for s in snap.values() if s["seats"] > 0), key=lambda s: s["key"])
        lines = [f"<b>{s['key']}</b> · {s['seats']}" for s in hits]
        send_blocks(chat_id, f"🟢 <b>{len(hits)} sections with seats</b>", ["\n".join(lines[i:i+60]) for i in range(0, len(lines), 60)])

    elif cmd == "/cookie":
        if chat_id != ADMIN_CHAT_ID:
            return send(chat_id, "Admin only.")
        raw = " ".join(parts[1:]).strip()
        if not raw:
            return send(chat_id, "Usage: <code>/cookie ASP.NET_SessionId_value</code>")
        global SIS_COOKIE
        with lock:
            SIS_COOKIE = raw
        send(chat_id, "🍪 Cookie updated — checking on the next poll.")

    elif cmd == "/status":
        if chat_id != ADMIN_CHAT_ID:
            return send(chat_id, HELP)
        with lock:
            n_subs, n_sec = len(subs), len(state)
        send(chat_id, f"🩺 <b>Status</b>\nLast OK poll: {health['last_ok']}\n"
                      f"Session expired: {health['expired']}\nPolls: {health['polls']} · "
                      f"errors: {health['errors']}\nSections: {n_sec} · subscribers: {n_subs}")
    else:
        send(chat_id, HELP)


def telegram_loop():
    offset = None
    while True:
        res = tg("getUpdates", timeout=30, offset=offset, allowed_updates=["message"])
        if not res or not res.get("ok"):
            time.sleep(5)
            continue
        for upd in res["result"]:
            offset = upd["update_id"] + 1
            msg = upd.get("message") or {}
            if "text" in msg:
                try:
                    handle(str(msg["chat"]["id"]), msg["text"])
                except Exception as e:
                    log.warning("command error: %s", e)


# ─────────────────────────── main ─────────────────────────────
def main():
    if not BOT_TOKEN:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN")
    load_subs()
    log.info("Starting. Admin=%s, subscribers=%d, interval=%ss", ADMIN_CHAT_ID, len(subs), POLL_INTERVAL)
    threading.Thread(target=telegram_loop, daemon=True).start()
    poll_loop()


if __name__ == "__main__":
    main()
