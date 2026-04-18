# Weight Tracker Bot

Reads daily bodyweight from a Google Sheet (populated via Google Forms), fits a
7-day linear regression toward your goal weight, and sends a progress chart to
Telegram every morning.

---

## Folder structure

```text
weight_tracker/
├── tracker.py          # main script
├── preview_chart.py    # generates chart_preview.png locally for debugging
├── debug_sheet.py      # dumps the Google Sheet to sheet_dump.csv for inspection
├── credentials.json    # Google service-account key  ← you create this
├── .env                # your secrets                ← you create this
├── .env.example        # template
├── requirements.txt
├── run.bat             # Windows Task Scheduler launcher
└── logs/               # created automatically on first run
```

---

## What it sends

Each day at 10:00 AM the bot sends up to three Telegram messages:

1. **Missing-log reminder** — if no weight was recorded today, a motivational nudge.
2. **Upward-trend warning** — if the 7-day slope is positive and you are above your ideal weight.
3. **Progress chart** with caption.

### Chart contents

- Recorded data points for the last **14 days**
- 7-day rolling average curve
- Horizontal line for the **7-day average as of today**
- 7-day linear trend line (extended 7 days into the future)
- Horizontal goal line
- Faint vertical line marking today

### Caption format

```text
📊 Daily Weight Report — Saturday, 18 Apr 2026

⚖️  Current: 84.7 kg
🎯  Goal: 78.0 kg  (6.7 kg to lose)
📈  Weekly trend (7d): -0.50 kg/week
🗓  Projected goal date: 12 Jun 2026 (55 days)
```

---

## 1 · Google Sheets setup

The script expects a Google Sheet (e.g. exported from Google Forms) with:

| Column A (timestamp) | Column B (weight kg) | Column C (notes, optional) |
| -------------------- | -------------------- | -------------------------- |
| 4/01/2026 17:36:39   | 87                   | Comidas de navidad         |
| 5/01/2026 8:06:42    | 86,55                |                            |

Supported date formats: `YYYY-MM-DD`, `DD/MM/YYYY`, `MM/DD/YYYY`, `DD-MM-YYYY`,
`DD.MM.YYYY`, and Google Forms timestamps (`D/MM/YYYY H:MM:SS`).
Weights can use `.` or `,` as the decimal separator.

### Service account

1. Go to <https://console.cloud.google.com/> and create or reuse a project.
2. Enable the **Google Sheets API** and **Google Drive API**.
3. Go to **IAM & Admin → Service Accounts** → Create a service account.
4. Open the service account → **Keys** tab → **Add Key → Create new key → JSON**.
5. Save the downloaded file as `credentials.json` in this folder.
6. Open your Google Sheet → **Share** → paste the service-account email → **Viewer**.

---

## 2 · Telegram bot

1. Message **@BotFather** on Telegram → `/newbot`.
2. Copy the token → `TELEGRAM_TOKEN` in `.env`.
3. Send `/start` to your new bot.
4. Visit `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser.
5. Find `"chat":{"id":...}` → that number is your `TELEGRAM_CHAT_ID`.

---

## 3 · Configure `.env`

```bash
cp .env.example .env
```

| Key | Description |
| --- | ----------- |
| `SPREADSHEET_ID` | Long ID from your Sheet URL |
| `SHEET_NAME` | Exact tab name (e.g. `Peso`) |
| `DATE_COLUMN` | Column letter for dates (default `A`) |
| `WEIGHT_COLUMN` | Column letter for weights in kg (default `B`) |
| `HEADER_ROWS` | Rows to skip at the top (default `1`) |
| `GOAL_WEIGHT` | Target weight in kg |
| `GOAL_DATE` | Optional hard deadline, e.g. `2026-12-31` |
| `IDEAL_WEIGHT` | Upward-trend warning triggers relative to this |
| `UPTREND_DAYS` | Rolling window for upward-trend detection (default `7`) |
| `TELEGRAM_TOKEN` | Bot token from BotFather |
| `TELEGRAM_CHAT_ID` | Your chat ID |
| `CHART_STYLE` | `dark` (default) or `light` |

---

## 4 · Install and test

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Run once manually
python tracker.py

# Preview the chart locally without sending to Telegram
python preview_chart.py
```

---

## 5 · Automate with Windows Task Scheduler

The included `run.bat` is ready to use. Register the task from an **Administrator** PowerShell:

```powershell
schtasks /Create /TN "WeightTracker" /TR "\"C:\path\to\run.bat\"" /SC DAILY /ST 10:00 /F
schtasks /Change /TN "WeightTracker" /RU "SYSTEM"
```

The second command makes it run even when the screen is locked.
Logs are written to `logs\tracker.log`.
