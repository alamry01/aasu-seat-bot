# AASU Seat Monitor Bot 🎓

Checks the AASU SIS Early Schedule (`sis.aasu.edu.kw`) every 10 seconds and sends a Telegram message to every subscriber whenever seats change in any section.

Subscribers never log in. They open the bot and press **Start**. Only the admin's SIS session cookie is used.

## Telegram commands

| Command | Who | What |
|---|---|---|
| `/start` | anyone | subscribe to all seat-change alerts |
| `/stop` | anyone | unsubscribe |
| `/seats CCS230` | anyone | current seats for a course |
| `/open` | anyone | every section with seats right now |
| `/cookie <value>` | admin | replace an expired SIS session cookie, no redeploy |
| `/status` | admin | bot health |

## Railway variables

| Variable | Value |
|---|---|
| `TELEGRAM_BOT_TOKEN` | from @BotFather |
| `ADMIN_CHAT_ID` | your id from @userinfobot |
| `SIS_COOKIE` | `ASP.NET_SessionId` from sis.aasu.edu.kw (DevTools → Application → Cookies) |
| `POLL_INTERVAL` | optional, default `10` |
| `DATA_DIR` | optional; a Railway volume path (e.g. `/data`) so subscribers survive redeploys |

Never commit tokens or cookies. Keep them in Railway variables only.

## When the session expires

The bot messages the admin. Log in to SIS, copy the new `ASP.NET_SessionId`, and send `/cookie <value>` to the bot.
