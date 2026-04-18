"""Quick script to download sheet contents for local inspection."""
import os, csv
import gspread
from google.oauth2.service_account import Credentials
from dotenv import load_dotenv

load_dotenv()

SPREADSHEET_ID   = os.getenv("SPREADSHEET_ID", "1jq4xA7ZMFkxxtPaVh3R5qM3QUqWfBy8_WEF9eJmh2zM")
SHEET_NAME       = os.getenv("SHEET_NAME", "Sheet1")
CREDENTIALS_FILE = os.getenv("CREDENTIALS_FILE", "credentials.json")

scopes = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]
creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=scopes)
gc    = gspread.authorize(creds)

spreadsheet = gc.open_by_key(SPREADSHEET_ID)
print("Available tabs:", [ws.title for ws in spreadsheet.worksheets()])

ws   = spreadsheet.worksheet(SHEET_NAME)
rows = ws.get_all_values()

print(f"\nTotal rows (including header): {len(rows)}")
print(f"First 5 rows:")
for i, row in enumerate(rows[:5]):
    print(f"  [{i}] {row}")

out = "sheet_dump.csv"
with open(out, "w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(rows)
print(f"\nFull sheet saved to: {out}")
