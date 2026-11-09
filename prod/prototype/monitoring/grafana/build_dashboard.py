"""Writes dashboards/nawat.json (the one Grafana dashboard). Edit the panels here, then run:
python monitoring/grafana/build_dashboard.py
"""

import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "prometheus"}
panels = []


def panel(title, kind, exprs, w=12, h=8, unit=None, desc="", thresholds=None, legend=True):
    n = len(panels)
    x = 0 if sum(p["gridPos"]["w"] for p in panels) % 24 == 0 else 12
    p = {
        "id": n + 1,
        "title": title,
        "type": kind,
        "description": desc,
        "datasource": DS,
        "gridPos": {"x": x if w == 12 else (sum(p["gridPos"]["w"] for p in panels) % 24), "y": 100 + n, "w": w, "h": h},
        "targets": [{"refId": chr(65 + i), "expr": e, "legendFormat": lg, "datasource": DS} for i, (e, lg) in enumerate(exprs)],
        "fieldConfig": {"defaults": {}, "overrides": []},
        "options": {"legend": {"showLegend": legend, "displayMode": "list", "placement": "bottom"}},
    }
    if unit:
        p["fieldConfig"]["defaults"]["unit"] = unit
    if thresholds:
        p["fieldConfig"]["defaults"]["thresholds"] = {"mode": "absolute", "steps": thresholds}
        if kind == "timeseries":
            p["fieldConfig"]["defaults"]["custom"] = {"thresholdsStyle": {"mode": "line"}}
    panels.append(p)


GREEN, RED, ORANGE = "green", "red", "orange"

# row 1: what an operator looks at first
panel(
    "Firing alerts",
    "table",
    [('ALERTS{alertstate="firing"}', "{{alertname}}")],
    w=24,
    h=5,
    legend=False,
    desc="Rules in monitoring/prometheus/alerts.yml that are firing now.",
)
panel(
    "Assessments waiting / running",
    "stat",
    [('nawat_assessments{status="queued"}', "waiting"), ('nawat_assessments{status="running"}', "running")],
    w=6,
    h=5,
    thresholds=[{"color": GREEN, "value": None}, {"color": ORANGE, "value": 5}, {"color": RED, "value": 10}],
)
panel(
    "Workers alive",
    "stat",
    [("nawat_workers_alive", "workers")],
    w=6,
    h=5,
    thresholds=[{"color": RED, "value": None}, {"color": GREEN, "value": 1}],
)
panel("Live release", "stat", [("nawat_release_active", "{{release}}")], w=3, h=5, legend=False)
panel(
    "Newest backup, age",
    "stat",
    [("time() - nawat_backup_last_success_timestamp_seconds", "age")],
    w=3,
    h=5,
    unit="s",
    thresholds=[{"color": GREEN, "value": None}, {"color": RED, "value": 7200}],
)
panel(
    "Availability per part, last 24 h (NFR6: 99%)",
    "stat",
    [("nawat:probe_availability:ratio_1d", "{{instance}}")],
    w=6,
    h=5,
    unit="percentunit",
    thresholds=[{"color": RED, "value": None}, {"color": GREEN, "value": 0.99}],
)

# row 2: speed (NFR1 / NFR2 and feedback point 5: end to end, by stage)
panel(
    "Time to a draft, P50 and P95 (target P95 90 s)",
    "timeseries",
    [
        ('histogram_quantile(0.5, sum by (le) (rate(nawat_assessment_stage_seconds_bucket{stage="total"}[15m])))', "P50"),
        ('histogram_quantile(0.95, sum by (le) (rate(nawat_assessment_stage_seconds_bucket{stage="total"}[15m])))', "P95"),
    ],
    unit="s",
    thresholds=[{"color": GREEN, "value": None}, {"color": RED, "value": 90}],
)
panel(
    "Time per stage, P95",
    "timeseries",
    [
        ('histogram_quantile(0.95, sum by (le, stage) (rate(nawat_assessment_stage_seconds_bucket{stage!="total"}[15m])))', "{{stage}}"),
    ],
    unit="s",
    desc="wait = queue before a worker claims it; step1 = filter; step2 = reading the evidence",
)

# row 3: load and where checks run
panel(
    "Assessments finished per minute (throughput, NFR3)", "timeseries", [("rate(nawat_assessments_finished_total[5m]) * 60", "per minute")]
)
panel(
    "Checks per minute by server and result",
    "timeseries",
    [("sum by (server, status) (rate(nawat_checks_total[5m])) * 60", "{{server}} {{status}}")],
    desc="mac rising while gpu falls = the GPU is down and the fallback is answering",
)

# row 4: cost and failures
panel(
    "Model time per check on the GPU (cost guard, O3)",
    "timeseries",
    [
        (
            'sum(rate(nawat_model_seconds_total{server="gpu"}[15m])) / clamp_min(sum(rate(nawat_checks_total{server="gpu"}[15m])), 1e-9)',
            "seconds per check",
        ),
    ],
    unit="s",
)
panel(
    "Failed checks, share of all (limit 2%)",
    "timeseries",
    [
        ('sum(rate(nawat_checks_total{status="failed"}[1h])) / clamp_min(sum(rate(nawat_checks_total[1h])), 1e-9)', "failed share"),
    ],
    unit="percentunit",
    thresholds=[{"color": GREEN, "value": None}, {"color": RED, "value": 0.02}],
)

# row 5: quality in production and drift
panel(
    "Answers changed by analysts, per release (quality signal)",
    "timeseries",
    [
        ("nawat_answer_change_ratio", "{{release}} {{window}}"),
    ],
    unit="percentunit",
    desc="recent = last 7 days; baseline = first 14 days after the release went live. Alert at +10 points.",
)
panel(
    "Best BM25 match per new brief, median (drift signal)",
    "timeseries",
    [
        ("histogram_quantile(0.5, sum by (le) (increase(nawat_bm25_top_score_bucket[1d])))", "median, last day"),
        ("histogram_quantile(0.5, sum by (le) (increase(nawat_bm25_top_score_bucket[30d])))", "median, last 30 days"),
    ],
)

# row 6: the API itself
panel("API requests per second by status", "timeseries", [("sum by (status) (rate(nawat_http_requests_total[5m]))", "{{status}}")])
panel(
    "API P95 response time by route",
    "timeseries",
    [
        ("histogram_quantile(0.95, sum by (le, route) (rate(nawat_http_request_seconds_bucket[5m])))", "{{route}}"),
    ],
    unit="s",
)

# lay out: fill rows of 24 columns
x = y = row_h = 0
for p in panels:
    w, h = p["gridPos"]["w"], p["gridPos"]["h"]
    if x + w > 24:
        x, y, row_h = 0, y + row_h, 0
    p["gridPos"].update(x=x, y=y)
    x, row_h = x + w, max(row_h, h)

dashboard = {
    "uid": "nawat",
    "title": "Nawat service",
    "tags": ["nawat"],
    "timezone": "browser",
    "schemaVersion": 39,
    "refresh": "30s",
    "time": {"from": "now-6h", "to": "now"},
    "panels": panels,
}
out = Path(__file__).parent / "dashboards" / "nawat.json"
out.write_text(json.dumps(dashboard, indent=2) + "\n")
print(f"wrote {out} ({len(panels)} panels)")
