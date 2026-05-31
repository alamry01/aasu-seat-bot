# AASU Seat Monitor Bot 🎓

Polls the AASU registration system every 10 seconds and sends you a **Telegram message** the moment a seat opens in your target section.

---

## Quick Setup

### 1. Find the exact API endpoint (one-time step)

The bot needs the correct API URL. To find it:

1. Open Chrome → go to `aasu.creatrixcampus.com`
2. Log in and go to the course registration page
3. Open **DevTools** (F12) → **Network** tab → filter by **Fetch/XHR**
4. Click on a course to expand its sections
5. Look for a request to `aasubackend.creatrixcampus.com` that returns section data
6. Copy that URL into `bot.py` → replace the `API_URL` variable

Also check the JSON response shape so you can adjust the key names in `get_available_seats()`.

### 2. Set up Telegram notifications (free)

1. Open Telegram → search **@BotFather** → send `/newbot`
2. Follow prompts → copy the **bot token**
3. Open Telegram → search **@userinfobot** → start it → copy your **chat ID**
4. Add both to your `.env` file

### 3. Configure & run locally

```bash
# Clone / copy files into a folder
cd seat-bot

# Install dependencies
pip install -r requirements.txt

# Copy and edit config
cp .env.example .env
# Edit .env with your token, section, Telegram credentials

# Run
python bot.py
```

---

## Deploy to Railway (free cloud hosting)

1. Push this folder to a **GitHub repo**
2. Go to [railway.app](https://railway.app) → New Project → Deploy from GitHub
3. Add environment variables in Railway's dashboard (same as `.env`)
4. Deploy — it runs 24/7 for free

### Alternative: Render.com

1. Push to GitHub
2. New Web Service on [render.com](https://render.com)
3. Build command: `pip install -r requirements.txt`
4. Start command: `python bot.py`
5. Add env vars in the dashboard

---

## ⚠️ Token Expiry

Your `AASU_TOKEN` is a **session token** — it expires when your browser session ends (usually a few hours to a day).

When it expires the bot will get 401/403 errors. To refresh:
1. Log back in to `aasu.creatrixcampus.com`
2. Open DevTools → Network → copy the new `token:` header value
3. Update `AASU_TOKEN` in your Railway/Render environment variables

---

## Adjusting for the actual API response

Once you find the real endpoint, check the JSON shape. Open the response in DevTools and look for:
- The array of sections (adjust the path in `fetch_sections()`)
- The key for available seats (adjust `get_available_seats()`)
- The key for section code (adjust `get_section_code()`)

The comments in `bot.py` show exactly where to make these changes.
