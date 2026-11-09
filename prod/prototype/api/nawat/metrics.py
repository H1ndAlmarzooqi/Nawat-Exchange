"""Prometheus metrics, served by the API at /metrics (inside the Docker network only; Caddy does
not pass it to the browser).

Two kinds:
- HTTP metrics recorded by the API itself (requests, status, duration).
- Service metrics read from PostgreSQL at each scrape. The database is the single source of truth
  for jobs, so one query answers for all four workers without scraping each of them: queue length,
  checks by server and status, time per stage, model time, workers alive, analyst changes per
  release (the production quality signal) and the BM25 drift signal.

The alert rules that use these are in monitoring/prometheus/alerts.yml.
"""

import logging
import time

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from prometheus_client.core import REGISTRY, CounterMetricFamily, GaugeMetricFamily, HistogramMetricFamily
from prometheus_client.registry import Collector

from .db import pool

log = logging.getLogger("nawat.metrics")

HTTP_REQUESTS = Counter("nawat_http_requests_total", "API requests", ["method", "route", "status"])
HTTP_SECONDS = Histogram(
    "nawat_http_request_seconds", "API request duration", ["route"], buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
)

# seconds; the 90 s target sits on a bucket edge so the P95 alert is exact there
STAGE_BUCKETS = (1, 2, 5, 10, 20, 30, 45, 60, 90, 120, 180, 240, 300, 450, 600, 900)
STATUSES = ("queued", "running", "draft", "submitted", "approved", "rejected", "superseded", "cancelled", "failed")
STAGES = {
    "wait": "claimed_at - created_at",
    "step1": "step1_done_at - claimed_at",
    "step2": "step2_done_at - step1_done_at",
    "total": "finished_at - created_at",
}
CHANGE_WINDOW_DAYS = 7
BASELINE_DAYS = 14


def record_request(method: str, route: str, status: int, seconds: float) -> None:
    HTTP_REQUESTS.labels(method, route, str(status)).inc()
    HTTP_SECONDS.labels(route).observe(seconds)


class DatabaseCollector(Collector):
    """Reads the service metrics from PostgreSQL. A failed query is logged and reported through
    nawat_metrics_db_up 0, so the scrape itself never fails."""

    def collect(self):
        up = GaugeMetricFamily("nawat_metrics_db_up", "1 if the metrics queries reached PostgreSQL")
        t0 = time.monotonic()
        try:
            families = list(self._families())
        except Exception:
            log.exception("metrics query failed")
            up.add_metric([], 0)
            yield up
            return
        up.add_metric([], 1)
        yield up
        yield from families
        took = GaugeMetricFamily("nawat_metrics_query_seconds", "Time the metrics queries took")
        took.add_metric([], time.monotonic() - t0)
        yield took

    def _families(self):
        with pool().connection() as c:
            queue = GaugeMetricFamily("nawat_assessments", "Assessments by status", labels=["status"])
            # every status is reported, 0 included: a missing series makes Grafana keep showing the last value
            counts = {s: 0 for s in STATUSES}
            for r in c.execute("SELECT status, count(*) AS n FROM assessment GROUP BY status"):
                counts[r["status"]] = r["n"]
            for status, n in counts.items():
                queue.add_metric([status], n)
            yield queue

            rows = CounterMetricFamily("nawat_checks", "Saved checks by server that answered and status", labels=["server", "status"])
            for r in c.execute("SELECT coalesce(endpoint, 'none') AS server, status, count(*) AS n FROM row_result GROUP BY 1, 2"):
                rows.add_metric([r["server"], r["status"]], r["n"])
            yield rows

            stage = HistogramMetricFamily("nawat_assessment_stage_seconds", "Time per stage of finished assessments", labels=["stage"])
            for name, expr in STAGES.items():
                cols = ", ".join(f"count(*) FILTER (WHERE extract(epoch FROM {expr}) <= {b}) AS b{n}" for n, b in enumerate(STAGE_BUCKETS))
                r = c.execute(
                    f"""SELECT {cols}, count(*) AS n, coalesce(sum(extract(epoch FROM {expr})), 0) AS total
                        FROM assessment WHERE finished_at IS NOT NULL AND {expr.split(" - ")[0]} IS NOT NULL"""
                ).fetchone()
                buckets = [(str(b), r[f"b{n}"]) for n, b in enumerate(STAGE_BUCKETS)] + [("+Inf", r["n"])]
                stage.add_metric([name], buckets, float(r["total"]))
            yield stage

            model = CounterMetricFamily(
                "nawat_model_seconds", "Model call time summed over checks (step 1 + step 2), by server", labels=["server"]
            )
            for r in c.execute(
                """SELECT coalesce(endpoint, 'none') AS server,
                          coalesce(sum(coalesce(step1_ms, 0) + coalesce(step2_ms, 0)), 0) / 1000.0 AS s
                   FROM row_result GROUP BY 1"""
            ):
                model.add_metric([r["server"]], float(r["s"]))
            yield model

            done = CounterMetricFamily("nawat_assessments_finished", "Assessments that reached a draft")
            done.add_metric([], c.execute("SELECT count(*) AS n FROM assessment WHERE finished_at IS NOT NULL").fetchone()["n"])
            yield done

            workers = GaugeMetricFamily("nawat_workers_alive", "Workers that checked in during the last 30 s")
            workers.add_metric(
                [], c.execute("SELECT count(*) AS n FROM worker_heartbeat WHERE seen_at > now() - interval '30 seconds'").fetchone()["n"]
            )
            yield workers

            # production quality signal: share of answers analysts changed, per release, recent vs the release's first weeks
            change = GaugeMetricFamily(
                "nawat_answer_change_ratio", "Share of requirement answers changed by analysts", labels=["release", "window"]
            )
            for r in c.execute(
                f"""WITH a AS (
                      SELECT a.assessment_id, a.release_id, a.created_at, rel.activated_at,
                             jsonb_array_length(v.requirements) AS reqs,
                             (SELECT count(DISTINCT requirement_id) FROM verdict_change vc
                              WHERE vc.assessment_id = a.assessment_id) AS changed
                      FROM assessment a JOIN initiative_version v USING (iv_id) JOIN release rel USING (release_id)
                      WHERE a.finished_at IS NOT NULL)
                    SELECT release_id,
                      sum(changed) FILTER (WHERE created_at > now() - interval '{CHANGE_WINDOW_DAYS} days')::float
                        / nullif(sum(reqs) FILTER (WHERE created_at > now() - interval '{CHANGE_WINDOW_DAYS} days'), 0) AS recent,
                      sum(changed) FILTER (WHERE created_at < coalesce(activated_at, created_at) + interval '{BASELINE_DAYS} days')::float
                        / nullif(sum(reqs) FILTER (
                            WHERE created_at < coalesce(activated_at, created_at) + interval '{BASELINE_DAYS} days'), 0)
                        AS baseline
                    FROM a GROUP BY release_id"""
            ):
                for window in ("recent", "baseline"):
                    if r[window] is not None:
                        change.add_metric([r["release_id"], window], r[window])
            yield change

            drift = HistogramMetricFamily("nawat_bm25_top_score", "BM25 score of the best-matching system, per assessment (drift signal)")
            score_buckets = (1, 2, 4, 6, 8, 10, 12, 15, 20, 30)
            cols = ", ".join(f"count(*) FILTER (WHERE bm25_top_score <= {b}) AS b{n}" for n, b in enumerate(score_buckets))
            r = c.execute(
                f"SELECT {cols}, count(*) AS n, coalesce(sum(bm25_top_score), 0) AS total FROM assessment WHERE bm25_top_score IS NOT NULL"
            ).fetchone()
            drift.add_metric([], [(str(b), r[f"b{n}"]) for n, b in enumerate(score_buckets)] + [("+Inf", r["n"])], float(r["total"]))
            yield drift

            backup = c.execute("SELECT extract(epoch FROM max(taken_at)) AS t, count(*) AS n FROM backup_log").fetchone()
            last = GaugeMetricFamily("nawat_backup_last_success_timestamp_seconds", "When the newest good backup finished (0 = none yet)")
            last.add_metric([], float(backup["t"] or 0))
            yield last

            release = GaugeMetricFamily("nawat_release_active", "1 for the live release", labels=["release"])
            for r in c.execute("SELECT release_id FROM release WHERE status = 'active'"):
                release.add_metric([r["release_id"]], 1)
            yield release


_registered = False


def register() -> None:
    """Add the database collector once per process."""
    global _registered
    if not _registered:
        REGISTRY.register(DatabaseCollector())
        _registered = True


def render() -> tuple[bytes, str]:
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST
