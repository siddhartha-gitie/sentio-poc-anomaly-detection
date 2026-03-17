import json
import math
import os
import re
from datetime import datetime


def _safe_float(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _mean(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return sum(values) / len(values)


def _stddev(values):
    values = [v for v in values if v is not None]
    if len(values) < 2:
        return 0.0
    m = sum(values) / len(values)
    var = sum((v - m) ** 2 for v in values) / (len(values) - 1)
    return math.sqrt(var)


def _parse_date_from_anywhere(filename, obj):
    # Prefer explicit date in JSON if present.
    for key in ("date", "day", "timestamp"):
        if key in obj and isinstance(obj[key], str):
            raw = obj[key].strip()
            for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
                try:
                    return datetime.strptime(raw[:19], fmt).date().isoformat()
                except ValueError:
                    pass

    # Fallback: look for YYYY-MM-DD or YYYYMMDD in filename
    base = os.path.basename(filename)
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", base)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(\d{4})(\d{2})(\d{2})", base)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

    # Last resort: stable sort by filename later.
    return base


def _first_present_number(obj, keys):
    for k in keys:
        if k in obj:
            v = _safe_float(obj.get(k))
            if v is not None:
                return v
    return None


def _extract_gaze(obj):
    # Returns:
    # - gaze_down_score: 0..1 (higher means more downward/avoidant)
    # - eye_contact: bool|None
    gaze_down_score = None
    eye_contact = None

    if "eye_contact" in obj:
        if isinstance(obj["eye_contact"], bool):
            eye_contact = obj["eye_contact"]
        elif isinstance(obj["eye_contact"], (int, float)):
            eye_contact = bool(obj["eye_contact"])
        elif isinstance(obj["eye_contact"], str):
            eye_contact = obj["eye_contact"].strip().lower() in ("true", "1", "yes", "y")

    for k in ("gaze_down_ratio", "downward_gaze_ratio", "gaze_down_score", "down_gaze"):
        v = _safe_float(obj.get(k))
        if v is not None:
            gaze_down_score = max(0.0, min(1.0, v if v <= 1.0 else v / 100.0))
            break

    if gaze_down_score is None and "gaze_direction" in obj and isinstance(obj["gaze_direction"], str):
        s = obj["gaze_direction"].strip().lower()
        if any(w in s for w in ("down", "low", "floor")):
            gaze_down_score = 1.0
        elif any(w in s for w in ("center", "forward", "straight", "up")):
            gaze_down_score = 0.0

    if gaze_down_score is None and eye_contact is not None:
        gaze_down_score = 1.0 if not eye_contact else 0.0

    return gaze_down_score, eye_contact


def load_data(sample_dir="sample_data"):
    if not os.path.isdir(sample_dir):
        raise FileNotFoundError(
            f"Expected a folder named '{sample_dir}' next to solution.py (or pass sample_dir)."
        )

    files = [os.path.join(sample_dir, f) for f in os.listdir(sample_dir) if f.lower().endswith(".json")]
    days = []
    for path in files:
        try:
            with open(path, "r", encoding="utf-8") as f:
                obj = json.load(f)
        except Exception:
            continue

        date = _parse_date_from_anywhere(path, obj)
        wellbeing = _first_present_number(obj, ("wellbeing_score", "wellbeing", "wellbeingScore", "mood_score"))
        social = _first_present_number(obj, ("social_engagement", "social", "social_score", "socialEngagement"))
        energy = _first_present_number(obj, ("energy", "activity", "activity_level", "energy_level", "activityScore"))
        face_detected = obj.get("face_detected", obj.get("person_detected", obj.get("faceDetected")))
        if not isinstance(face_detected, bool):
            if isinstance(face_detected, (int, float)):
                face_detected = bool(face_detected)
            elif isinstance(face_detected, str):
                face_detected = face_detected.strip().lower() in ("true", "1", "yes", "y")
            else:
                face_detected = None

        gaze_down_score, eye_contact = _extract_gaze(obj)

        days.append(
            {
                "date": date,
                "source_file": os.path.basename(path),
                "wellbeing": wellbeing,
                "social": social,
                "energy": energy,
                "gaze_down_score": gaze_down_score,
                "eye_contact": eye_contact,
                "face_detected": face_detected,
                "raw": obj,
            }
        )

    def sort_key(d):
        try:
            return (0, datetime.strptime(d["date"], "%Y-%m-%d").date(), d["source_file"])
        except Exception:
            return (1, d["date"], d["source_file"])

    days.sort(key=sort_key)
    return days


def compute_baseline(days):
    n = min(3, len(days))
    baseline_days = days[:n]

    baseline = {
        "days_used": n,
        "wellbeing_avg": _mean([d["wellbeing"] for d in baseline_days]),
        "social_avg": _mean([d["social"] for d in baseline_days]),
        "energy_avg": _mean([d["energy"] for d in baseline_days]),
        "gaze_down_avg": _mean([d["gaze_down_score"] for d in baseline_days]),
        "wellbeing_stddev": _stddev([d["wellbeing"] for d in baseline_days]),
    }

    relax = baseline["wellbeing_stddev"] is not None and baseline["wellbeing_stddev"] > 15
    baseline["relax_sensitivity"] = bool(relax)
    baseline["drop_factor"] = 1.5 if relax else 1.0
    return baseline


def _add_alert(alerts, date, typ, severity, explanation):
    alerts.append(
        {
            "date": date,
            "type": typ,
            "severity": severity,
            "explanation": explanation.strip(),
        }
    )


def detect_anomalies(days, baseline):
    alerts = []

    wellbeing_avg = baseline.get("wellbeing_avg")
    social_avg = baseline.get("social_avg")
    energy_avg = baseline.get("energy_avg")
    drop_factor = baseline.get("drop_factor", 1.0) or 1.0

    sudden_drop = int(round(20 * drop_factor))
    regression_drop = int(round(15 * drop_factor))
    social_drop = 25  # keep stable; this one can stay simple

    # Sudden drop in wellbeing
    if wellbeing_avg is not None:
        for d in days[baseline["days_used"] :]:
            if d["wellbeing"] is None:
                continue
            if d["wellbeing"] <= wellbeing_avg - sudden_drop:
                _add_alert(
                    alerts,
                    d["date"],
                    "SUDDEN_DROP",
                    "high" if d["wellbeing"] < 35 else "medium",
                    f"Wellbeing dropped sharply compared to baseline (baseline ~{wellbeing_avg:.1f}, today {d['wellbeing']:.1f}).",
                )

    # Wellbeing staying low for 3+ days (<45)
    low_run = 0
    for d in days:
        wb = d["wellbeing"]
        if wb is not None and wb < 45:
            low_run += 1
            if low_run == 3:
                _add_alert(
                    alerts,
                    d["date"],
                    "SUSTAINED_LOW",
                    "high",
                    "Wellbeing has stayed low (below 45) for at least 3 days in a row.",
                )
        else:
            low_run = 0

    # Social withdrawal: social drop + downward/low gaze
    if social_avg is not None:
        for d in days[baseline["days_used"] :]:
            if d["social"] is None:
                continue
            gaze_down = d["gaze_down_score"]
            eye_contact = d["eye_contact"]
            gaze_low = (gaze_down is not None and gaze_down >= 0.6) or (eye_contact is False)
            if d["social"] <= social_avg - social_drop and gaze_low:
                _add_alert(
                    alerts,
                    d["date"],
                    "SOCIAL_WITHDRAWAL",
                    "medium",
                    "Social engagement dipped noticeably and gaze/eye-contact indicators look avoidant.",
                )

    # Spike in energy/activity compared to normal (+40)
    if energy_avg is not None:
        for d in days[baseline["days_used"] :]:
            if d["energy"] is None:
                continue
            if d["energy"] >= energy_avg + 40:
                _add_alert(
                    alerts,
                    d["date"],
                    "HYPERACTIVITY_SPIKE",
                    "medium",
                    f"Energy/activity spiked above typical levels (baseline ~{energy_avg:.1f}, today {d['energy']:.1f}).",
                )

    # Regression: after a few days of improvement, a clear drop happens
    wbs = [d["wellbeing"] for d in days]
    for i in range(3, len(days)):
        today = wbs[i]
        y1, y2, y3 = wbs[i - 1], wbs[i - 2], wbs[i - 3]
        if None in (today, y1, y2, y3):
            continue
        improving = (y3 <= y2 <= y1)
        if improving and (today <= y1 - regression_drop):
            _add_alert(
                alerts,
                days[i]["date"],
                "REGRESSION",
                "medium",
                "After a few days of improvement, wellbeing dropped again in a noticeable way.",
            )

    # Avoiding eye contact for multiple consecutive days (3)
    avoid_run = 0
    for d in days:
        gaze_down = d["gaze_down_score"]
        eye_contact = d["eye_contact"]
        avoiding = (eye_contact is False) or (gaze_down is not None and gaze_down >= 0.7)
        if avoiding:
            avoid_run += 1
            if avoid_run == 3:
                _add_alert(
                    alerts,
                    d["date"],
                    "GAZE_AVOIDANCE",
                    "low",
                    "Gaze/eye-contact signals suggest avoiding eye contact for multiple days in a row.",
                )
        else:
            avoid_run = 0

    # Absence: person not detected for at least 2 days
    absent_run = 0
    for d in days:
        fd = d["face_detected"]
        if fd is False or fd is None:
            absent_run += 1
            if absent_run == 2:
                _add_alert(
                    alerts,
                    d["date"],
                    "ABSENCE_FLAG",
                    "high",
                    "Person was not detected for at least 2 consecutive days.",
                )
        else:
            absent_run = 0

    # Keep feed stable: date then severity-ish
    severity_rank = {"high": 0, "medium": 1, "low": 2}
    alerts.sort(key=lambda a: (a["date"], severity_rank.get(a["severity"], 9), a["type"]))
    return alerts


def write_alert_feed(alerts, out_path="alert_feed.json"):
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(alerts, f, ensure_ascii=False, indent=2)


def generate_html_report(days, alerts, out_path="alert_digest.html"):
    dates = [d["date"] for d in days]
    wbs = [d["wellbeing"] if d["wellbeing"] is not None else 0 for d in days]
    max_wb = max(wbs) if wbs else 1
    max_wb = max(1, max_wb)

    sev_counts = {"high": 0, "medium": 0, "low": 0}
    for a in alerts:
        if a["severity"] in sev_counts:
            sev_counts[a["severity"]] += 1

    alert_items = "\n".join(
        f"<li class='sev {a['severity']}'><span class='date'>{a['date']}</span>"
        f"<span class='type'>{a['type']}</span>"
        f"<span class='exp'>{_escape_html(a['explanation'])}</span></li>"
        for a in alerts
    ) or "<li class='muted'>No alerts detected.</li>"

    rows = []
    for d in days:
        rows.append(
            "<tr>"
            f"<td>{_escape_html(d['date'])}</td>"
            f"<td class='num'>{_fmt(d['wellbeing'])}</td>"
            f"<td class='num'>{_fmt(d['social'])}</td>"
            f"<td class='num'>{_fmt(d['energy'])}</td>"
            f"<td>{_fmt_bool(d['face_detected'])}</td>"
            f"<td>{_fmt_bool(d['eye_contact'])}</td>"
            "</tr>"
        )
    day_rows = "\n".join(rows) or "<tr><td colspan='6' class='muted'>No data loaded.</td></tr>"

    bars = []
    for d in days:
        wb = d["wellbeing"]
        val = wb if wb is not None else 0
        h = int(round((val / max_wb) * 60))  # px
        label = f"{d['date']} — {val:.1f}" if wb is not None else f"{d['date']} — n/a"
        bars.append(f"<div class='bar' title='{_escape_attr(label)}' style='height:{h}px'></div>")
    trend = "".join(bars) or "<div class='muted'>No trend available.</div>"

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Wellbeing Alert Digest</title>
  <style>
    body {{ font-family: system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif; margin: 18px; color: #1b1f23; }}
    h1 {{ font-size: 20px; margin: 0 0 10px; }}
    .sub {{ color: #57606a; margin-bottom: 14px; }}
    .grid {{ display: grid; grid-template-columns: 1fr; gap: 14px; }}
    .card {{ border: 1px solid #d0d7de; border-radius: 10px; padding: 12px 12px; background: #fff; }}
    .counts {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .pill {{ padding: 6px 10px; border-radius: 999px; font-size: 12px; border: 1px solid #d0d7de; background: #f6f8fa; }}
    .pill.high {{ border-color: #ff8182; background: #ffebe9; }}
    .pill.medium {{ border-color: #f7c843; background: #fff8c5; }}
    .pill.low {{ border-color: #6cb6ff; background: #ddf4ff; }}
    ul {{ padding-left: 18px; margin: 8px 0 0; }}
    li {{ margin: 6px 0; line-height: 1.25rem; }}
    li .date {{ display: inline-block; min-width: 92px; color: #57606a; }}
    li .type {{ display: inline-block; min-width: 230px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; }}
    li.sev.high .type {{ color: #cf222e; }}
    li.sev.medium .type {{ color: #9a6700; }}
    li.sev.low .type {{ color: #0550ae; }}
    .muted {{ color: #6e7781; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 8px; border-bottom: 1px solid #d8dee4; text-align: left; }}
    th {{ background: #f6f8fa; position: sticky; top: 0; }}
    td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .trend {{ display: flex; align-items: flex-end; gap: 3px; height: 72px; padding: 6px 6px 2px; border: 1px solid #d0d7de; border-radius: 8px; background: #f6f8fa; overflow-x: auto; }}
    .bar {{ width: 10px; background: #218bff; border-radius: 3px 3px 0 0; opacity: 0.85; }}
    .bar:hover {{ opacity: 1; }}
    .foot {{ margin-top: 10px; color: #6e7781; font-size: 12px; }}
  </style>
</head>
<body>
  <h1>Wellbeing Alert Digest</h1>
  <div class="sub">Offline report generated locally from daily JSON files.</div>

  <div class="grid">
    <div class="card">
      <div class="counts">
        <div class="pill high">High: {sev_counts['high']}</div>
        <div class="pill medium">Medium: {sev_counts['medium']}</div>
        <div class="pill low">Low: {sev_counts['low']}</div>
        <div class="pill">Total alerts: {len(alerts)}</div>
        <div class="pill">Days loaded: {len(days)}</div>
      </div>
      <ul>{alert_items}</ul>
    </div>

    <div class="card">
      <div style="margin-bottom:8px;"><b>Wellbeing trend</b> <span class="muted">(relative bars)</span></div>
      <div class="trend" aria-label="Wellbeing trend bars">{trend}</div>
    </div>

    <div class="card">
      <div style="margin-bottom:8px;"><b>Daily metrics</b></div>
      <div style="max-height: 380px; overflow: auto; border-radius: 8px;">
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Wellbeing</th>
              <th>Social</th>
              <th>Energy</th>
              <th>Face detected</th>
              <th>Eye contact</th>
            </tr>
          </thead>
          <tbody>
            {day_rows}
          </tbody>
        </table>
      </div>
    </div>
  </div>

  <div class="foot">
    Processed in chronological order. Baseline uses first {baseline_note(days)} days (or fewer if not available).
  </div>
</body>
</html>
"""

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)


def baseline_note(days):
    return min(3, len(days))


def _fmt(v):
    if v is None:
        return "—"
    if isinstance(v, (int, float)):
        return f"{v:.1f}"
    return str(v)


def _fmt_bool(v):
    if v is None:
        return "—"
    return "yes" if v else "no"


def _escape_html(s):
    if s is None:
        return ""
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _escape_attr(s):
    return _escape_html(s).replace("'", "&#39;")


def run(sample_dir="sample_data"):
    days = load_data(sample_dir=sample_dir)
    baseline = compute_baseline(days)
    alerts = detect_anomalies(days, baseline)
    write_alert_feed(alerts)
    generate_html_report(days, alerts)
    return days, baseline, alerts


if __name__ == "__main__":
    days, baseline, alerts = run()
    print(f"Loaded {len(days)} days. Baseline used {baseline['days_used']} days.")
    print(f"Alerts: {len(alerts)} (high={sum(1 for a in alerts if a['severity']=='high')}, "
          f"medium={sum(1 for a in alerts if a['severity']=='medium')}, "
          f"low={sum(1 for a in alerts if a['severity']=='low')})")

