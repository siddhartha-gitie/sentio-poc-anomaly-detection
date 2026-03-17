# Wellbeing Alerts (simple rule-based)

Put your daily JSON files in a folder named `sample_data/` (each file = one day), then run:

```bash
python solution.py
```

It generates:

- `alert_feed.json` (machine-readable list of alerts)
- `alert_digest.html` (offline report you can open in a browser)

## Optional API

If you want a minimal endpoint that returns the alert feed:

```bash
pip install flask
python app.py
```

Then open `http://127.0.0.1:5000/get_alerts`.

