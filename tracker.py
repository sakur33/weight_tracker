"""
Weight Tracker Bot
------------------
Reads bodyweight data from Google Sheets, computes a linear regression
toward a user-defined goal, generates a progress chart, and sends it
via Telegram.

Run daily via Task Scheduler or cron.
"""

import os
import io
import datetime
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import MultipleLocator
import gspread
from google.oauth2.service_account import Credentials
import requests
from dotenv import load_dotenv

load_dotenv()

# ── Config (all overridable via .env) ────────────────────────────────────────
SPREADSHEET_ID   = os.getenv("SPREADSHEET_ID", "1jq4xA7ZMFkxxtPaVh3R5qM3QUqWfBy8_WEF9eJmh2zM")
SHEET_NAME       = os.getenv("SHEET_NAME", "Sheet1")        # tab name inside the spreadsheet
DATE_COLUMN      = os.getenv("DATE_COLUMN", "A")             # column with dates
WEIGHT_COLUMN    = os.getenv("WEIGHT_COLUMN", "B")           # column with weights (kg)
HEADER_ROWS      = int(os.getenv("HEADER_ROWS", "1"))        # rows to skip at top
GOAL_WEIGHT      = float(os.getenv("GOAL_WEIGHT", "75.0"))   # kg — your target
GOAL_DATE        = os.getenv("GOAL_DATE", "")                # ISO date e.g. 2025-12-31 (optional)
CREDENTIALS_FILE = os.getenv("CREDENTIALS_FILE", "credentials.json")

TELEGRAM_TOKEN   = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

CHART_STYLE      = os.getenv("CHART_STYLE", "dark")          # "dark" or "light"
IDEAL_WEIGHT     = float(os.getenv("IDEAL_WEIGHT", "80.0"))  # kg — comfort ceiling for upward-trend warning
UPTREND_DAYS     = int(os.getenv("UPTREND_DAYS", "7"))       # rolling window to detect an upward trend
# ─────────────────────────────────────────────────────────────────────────────


def fetch_data() -> tuple[list[datetime.date], list[float]]:
    """Pull date + weight columns from Google Sheets."""
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets.readonly",
        "https://www.googleapis.com/auth/drive.readonly",
    ]
    creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=scopes)
    gc    = gspread.authorize(creds)
    ws    = gc.open_by_key(SPREADSHEET_ID).worksheet(SHEET_NAME)

    date_col   = ws.col_values(col_letter_to_index(DATE_COLUMN))[HEADER_ROWS:]
    weight_col = ws.col_values(col_letter_to_index(WEIGHT_COLUMN))[HEADER_ROWS:]

    dates, weights = [], []
    for d, w in zip(date_col, weight_col):
        d, w = d.strip(), w.strip()
        if not d or not w:
            continue
        try:
            dates.append(parse_date(d))
            weights.append(float(w.replace(",", ".")))
        except (ValueError, TypeError):
            continue  # skip malformed rows

    if not dates:
        raise ValueError("No valid data rows found in the sheet.")

    # sort chronologically
    paired = sorted(zip(dates, weights), key=lambda x: x[0])
    dates, weights = zip(*paired)
    return list(dates), list(weights)


def col_letter_to_index(letter: str) -> int:
    """Convert 'A' → 1, 'B' → 2, etc."""
    letter = letter.upper()
    result = 0
    for ch in letter:
        result = result * 26 + (ord(ch) - ord("A") + 1)
    return result


def parse_date(s: str) -> datetime.date:
    """Try several common date formats, stripping time portion if present."""
    s = s.split(" ")[0]  # handles Google Forms timestamps like "4/01/2026 17:36:39"
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Cannot parse date: {s!r}")


def linear_regression(dates: list[datetime.date], weights: list[float]):
    """Return slope (kg/day), intercept (kg at day 0), and ordinal day array."""
    x = np.array([d.toordinal() for d in dates], dtype=float)
    y = np.array(weights, dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    return slope, intercept, x


def project_goal_date(slope: float, intercept: float, goal: float) -> datetime.date | None:
    """Estimate when the regression line hits the goal weight."""
    if slope == 0:
        return None
    ordinal = (goal - intercept) / slope
    try:
        return datetime.date.fromordinal(int(ordinal))
    except (ValueError, OverflowError):
        return None


def build_chart(
    dates: list[datetime.date],
    weights: list[float],
    slope: float,
    intercept: float,
    goal_weight: float,
    projected_date: datetime.date | None,
    goal_date: datetime.date | None,
) -> bytes:
    """Render the progress chart and return PNG bytes."""

    dark = CHART_STYLE == "dark"
    bg      = "#1a1a2e" if dark else "#f8f9fa"
    fg      = "#e0e0e0" if dark else "#212529"
    grid_c  = "#2e2e4e" if dark else "#dee2e6"
    dot_c   = "#00d4ff" if dark else "#0d6efd"
    line_c  = "#ff6b6b" if dark else "#dc3545"
    goal_c  = "#ffd166" if dark else "#fd7e14"
    proj_c  = "#06d6a0" if dark else "#198754"

    fig, ax = plt.subplots(figsize=(10, 5.5))
    fig.patch.set_facecolor(bg)
    ax.set_facecolor(bg)

    # ── fixed 3-week window: 14 days back, 7 days forward ────────────────────
    today      = datetime.date.today()
    win_start  = today - datetime.timedelta(days=14)
    win_end    = today + datetime.timedelta(days=7)
    ax.set_xlim(win_start, win_end)

    # ── y-axis: goal at bottom, max visible data at top ──────────────────────
    visible_w = [w for d, w in zip(dates, weights) if win_start <= d <= win_end]
    y_top = max(visible_w) if visible_w else goal_weight + 5
    pad = max(0.3, (y_top - goal_weight) * 0.08)
    ax.set_ylim(goal_weight - pad, y_top + pad)

    # ── actual data points ────────────────────────────────────────────────────
    ax.scatter(dates, weights, color=dot_c, s=40, zorder=5, label="Recorded weight")

    # 7-day rolling average (if enough data)
    if len(weights) >= 7:
        w_arr = np.array(weights)
        roll  = np.convolve(w_arr, np.ones(7) / 7, mode="valid")
        roll_dates = dates[6:]
        ax.plot(roll_dates, roll, color=dot_c, linewidth=1.4, alpha=0.5, label="7-day avg")

    # ── horizontal line: 7-day average value as of today ─────────────────────
    cutoff7_avg = today - datetime.timedelta(days=7)
    last7_w = [w for d, w in zip(dates, weights) if d >= cutoff7_avg]
    if last7_w:
        avg7 = sum(last7_w) / len(last7_w)
        ax.axhline(avg7, color=dot_c, linewidth=1.2, linestyle="--", alpha=0.7,
                   label=f"7d avg: {avg7:.1f} kg")

    # ── 7-day regression line ─────────────────────────────────────────────────
    cutoff7 = today - datetime.timedelta(days=7)
    recent = [(d, w) for d, w in zip(dates, weights) if d >= cutoff7]
    if len(recent) >= 2:
        rx = np.array([d.toordinal() for d, _ in recent], dtype=float)
        ry = np.array([w for _, w in recent], dtype=float)
        slope7, intercept7 = np.polyfit(rx, ry, 1)
    else:
        slope7, intercept7 = slope, intercept
    x_fit = np.array([win_start.toordinal(), win_end.toordinal()], dtype=float)
    y_fit = slope7 * x_fit + intercept7
    d_fit = [datetime.date.fromordinal(int(o)) for o in x_fit]
    ax.plot(d_fit, y_fit, color=line_c, linewidth=2, linestyle="--", label="7-day trend", zorder=4)

    # ── goal line ─────────────────────────────────────────────────────────────
    ax.axhline(goal_weight, color=goal_c, linewidth=1.5, linestyle=":", label=f"Goal: {goal_weight} kg")

    # ── projected intersection (only if within the visible window) ────────────
    if projected_date and win_start < projected_date < win_end:
        ax.axvline(projected_date, color=proj_c, linewidth=1.2, linestyle="-.", alpha=0.8)
        ax.annotate(
            f"~{projected_date.strftime('%d %b %Y')}",
            xy=(projected_date, goal_weight),
            xytext=(8, 10),
            textcoords="offset points",
            color=proj_c,
            fontsize=8.5,
            fontweight="bold",
        )

    # ── optional hard goal date (only if in window) ───────────────────────────
    if goal_date and win_start < goal_date < win_end:
        ax.axvline(goal_date, color=goal_c, linewidth=1.2, linestyle="-.", alpha=0.6)
        ax.annotate(
            f"Target: {goal_date.strftime('%d %b %Y')}",
            xy=(goal_date, ax.get_ylim()[1] if ax.get_ylim()[1] != 1 else goal_weight + 1),
            xytext=(6, -14),
            textcoords="offset points",
            color=goal_c,
            fontsize=10,
        )

    # ── today marker ─────────────────────────────────────────────────────────
    ax.axvline(today, color=fg, linewidth=1, linestyle=":", alpha=0.4)

    # ── formatting ────────────────────────────────────────────────────────────
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=2))
    plt.setp(ax.xaxis.get_majorticklabels(), rotation=35, ha="right", fontsize=10)

    ax.yaxis.set_minor_locator(MultipleLocator(0.5))
    ax.set_ylabel("Weight (kg)", color=fg, fontsize=12)
    ax.set_xlabel("Date", color=fg, fontsize=12)
    ax.tick_params(colors=fg, which="both")
    for spine in ax.spines.values():
        spine.set_edgecolor(grid_c)
    ax.grid(True, color=grid_c, linewidth=0.6, which="major")
    ax.grid(True, color=grid_c, linewidth=0.3, which="minor", alpha=0.4)

    current = weights[-1]
    delta   = current - goal_weight
    trend_str = f"{slope * 7:+.2f} kg/week"
    title = (
        f"Weight Progress  •  Current: {current:.1f} kg  •  "
        f"To goal: {delta:+.1f} kg  •  Trend: {trend_str}"
    )
    ax.set_title(title, color=fg, fontsize=12, pad=12)

    legend = ax.legend(fontsize=11, facecolor=bg, edgecolor=grid_c, labelcolor=fg)

    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor=bg)
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def send_telegram(image_bytes: bytes, caption: str) -> None:
    """Send a photo to Telegram."""
    url  = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendPhoto"
    data = {"chat_id": TELEGRAM_CHAT_ID, "caption": caption, "parse_mode": "Markdown"}
    files = {"photo": ("chart.png", image_bytes, "image/png")}
    r = requests.post(url, data=data, files=files, timeout=30)
    r.raise_for_status()


def send_telegram_text(text: str) -> None:
    """Send a plain text message to Telegram."""
    url  = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    data = {"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "Markdown"}
    r = requests.post(url, data=data, timeout=30)
    r.raise_for_status()


def logged_today(dates: list[datetime.date]) -> bool:
    """Return True if there is an entry for today."""
    return datetime.date.today() in set(dates)


def days_since_last_log(dates: list[datetime.date]) -> int:
    """How many days since the most recent entry."""
    return (datetime.date.today() - dates[-1]).days


def build_missing_log_reminder(days_missed: int) -> str:
    if days_missed == 1:
        streak = "You skipped yesterday."
    elif days_missed <= 3:
        streak = f"You haven't logged in {days_missed} days."
    else:
        streak = f"It's been *{days_missed} days* since your last entry — that's a long gap."

    return (
        f"⚖️ *Time to weigh in!*\n\n"
        f"{streak}\n\n"
        f"Logging every day keeps you honest with yourself. "
        f"When you skip the scale, it's easy to underestimate portions and let things drift. "
        f"A quick morning weigh-in takes 10 seconds and helps you stay in control of what you eat. "
        f"Don't break the chain — hop on the scale and log it! 💪"
    )


def detect_upward_trend(dates: list[datetime.date], weights: list[float], window: int = 7) -> bool:
    """Return True if the linear slope over the last `window` days is positive."""
    if len(weights) < 3:
        return False
    cutoff = datetime.date.today() - datetime.timedelta(days=window)
    recent = [(d, w) for d, w in zip(dates, weights) if d >= cutoff]
    if len(recent) < 3:
        return False
    x = np.array([d.toordinal() for d, _ in recent], dtype=float)
    y = np.array([w for _, w in recent], dtype=float)
    slope, _ = np.polyfit(x, y, 1)
    return slope > 0


def build_uptrend_warning(weights: list[float], ideal: float) -> str:
    current = weights[-1]
    delta   = current - ideal
    if delta >= 0:
        above = f"You're currently *{delta:.1f} kg above* your ideal weight of {ideal:.0f} kg."
    else:
        above = f"You're *{abs(delta):.1f} kg below* your ideal weight of {ideal:.0f} kg — but the trend is heading up."

    return (
        f"📈 *Heads up — your weight is trending upward*\n\n"
        f"{above}\n\n"
        f"A short upward stretch is normal, but don't let it become a habit. "
        f"Your ideal weight is *{ideal:.0f} kg* — staying close to it makes everything easier: "
        f"energy, sleep, appetite control. "
        f"A few days of mindful eating is usually all it takes to course-correct. "
        f"You've done it before. Don't wait too long to act. 🎯"
    )


def build_caption(
    weights: list[float],
    slope7: float,
    goal_weight: float,
    projected_date: datetime.date | None,
) -> str:
    current   = weights[-1]
    weekly    = slope7 * 7
    remaining = current - goal_weight
    to_go     = f"{abs(remaining):.1f} kg to lose" if remaining > 0 else f"{abs(remaining):.1f} kg below goal"

    lines = [
        f"📊 *Daily Weight Report — {datetime.date.today().strftime('%A, %d %b %Y')}*",
        f"",
        f"⚖️  Current: *{current:.1f} kg*",
        f"🎯  Goal: *{goal_weight:.1f} kg*  ({to_go})",
        f"📈  Weekly trend (7d): *{weekly:+.2f} kg/week*",
    ]
    if projected_date:
        days_left = (projected_date - datetime.date.today()).days
        if days_left > 0:
            lines.append(f"🗓  Projected goal date: *{projected_date.strftime('%d %b %Y')}* ({days_left} days)")
        elif days_left <= 0:
            lines.append(f"🎉  You may have already hit your goal — keep it up!")
    else:
        lines.append("⚠️  Not enough data to project goal date yet.")

    return "\n".join(lines)


def main() -> None:
    print(f"[{datetime.datetime.now():%Y-%m-%d %H:%M}] Running weight tracker...")

    dates, weights = fetch_data()
    print(f"  Loaded {len(dates)} entries ({dates[0]} to {dates[-1]})")

    # ── 1. Missing log reminder ───────────────────────────────────────────────
    missed = days_since_last_log(dates)
    if missed > 0:
        reminder = build_missing_log_reminder(missed)
        send_telegram_text(reminder)
        print(f"  Missing-log reminder sent ({missed} day(s) since last entry)")
        # Still continue to send the chart so the user can see where they left off

    # ── 2. Upward trend warning (sent as a separate message before the chart) ─
    if detect_upward_trend(dates, weights, window=UPTREND_DAYS):
        warning = build_uptrend_warning(weights, IDEAL_WEIGHT)
        send_telegram_text(warning)
        print("  Upward-trend warning sent")

    # ── 3. Regular chart + caption ────────────────────────────────────────────
    slope, intercept, _ = linear_regression(dates, weights)

    cutoff7 = datetime.date.today() - datetime.timedelta(days=7)
    recent7  = [(d, w) for d, w in zip(dates, weights) if d >= cutoff7]
    if len(recent7) >= 2:
        rx = np.array([d.toordinal() for d, _ in recent7], dtype=float)
        ry = np.array([w for _, w in recent7], dtype=float)
        slope7, intercept7 = np.polyfit(rx, ry, 1)
    else:
        slope7, intercept7 = slope, intercept

    projected_date = project_goal_date(slope7, intercept7, GOAL_WEIGHT)

    goal_date = None
    goal_date_str = GOAL_DATE.split("#")[0].strip()  # strip inline .env comments
    if goal_date_str:
        try:
            goal_date = datetime.date.fromisoformat(goal_date_str)
        except ValueError:
            print(f"  Warning: GOAL_DATE={goal_date_str!r} is not a valid ISO date - ignoring.")

    chart_bytes = build_chart(dates, weights, slope, intercept, GOAL_WEIGHT, projected_date, goal_date)
    caption     = build_caption(weights, slope7, GOAL_WEIGHT, projected_date)

    send_telegram(chart_bytes, caption)
    print("  Chart sent via Telegram")


if __name__ == "__main__":
    main()
