"""Generate the chart locally for visual debugging."""
import datetime, os
from dotenv import load_dotenv
load_dotenv()

import tracker

dates, weights = tracker.fetch_data()
slope, intercept, _ = tracker.linear_regression(dates, weights)
projected_date = tracker.project_goal_date(slope, intercept, tracker.GOAL_WEIGHT)

png = tracker.build_chart(dates, weights, slope, intercept, tracker.GOAL_WEIGHT, projected_date, None)

out = "chart_preview.png"
with open(out, "wb") as f:
    f.write(png)
print(f"Saved: {out}")
os.startfile(out)
