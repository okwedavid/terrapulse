"""Open-Meteo adapters: ERA5 reanalysis archive, weather forecast, GloFAS discharge.

Commercial note: the free Open-Meteo tier is NON-COMMERCIAL. The adapter exposes a
``commercial_ready`` flag derived from configuration so a production deployment
cannot mistake licence status.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.providers.base import HttpProvider, ProviderError
from app.providers.source_registry import SOURCES


class HistoricalRainfallProvider(HttpProvider):
    """ERA5 / ERA5-Land daily precipitation - REANALYSIS, not observation, not forecast."""

    source_id = "open_meteo_archive"
    base_url = "https://archive-api.open-meteo.com"
    default_ttl_s = 21600.0  # 6h: ERA5 lags ~5 days, so short TTLs are pointless

    def describe(self) -> dict:
        spec = SOURCES[self.source_id]
        return {"id": spec.id, "name": spec.name, "kind": "reanalysis", "commercial_use": spec.commercial_use}

    def daily(self, lat: float, lon: float, start: date | None = None, end: date | None = None,
              days_back: int = 30) -> dict:
        end = end or (datetime.now(timezone.utc).date() - timedelta(days=5))  # ERA5 lag
        start = start or (end - timedelta(days=days_back))
        if start > end:
            raise ProviderError(self.source_id, "start date after end date")
        payload, cached = self.get_json("/v1/archive", {
            "latitude": round(lat, 4), "longitude": round(lon, 4),
            "start_date": start.isoformat(), "end_date": end.isoformat(),
            "daily": "precipitation_sum,et0_fao_evapotranspiration",
            "timezone": "UTC",
        })
        daily = payload.get("daily") or {}
        precip = [p if p is not None else 0.0 for p in (daily.get("precipitation_sum") or [])]
        dates = daily.get("time") or []
        if not dates:
            raise ProviderError(self.source_id, "no daily records returned")
        total = float(sum(precip))
        wet_days = sum(1 for p in precip if p >= 1.0)
        return {
            "start": dates[0], "end": dates[-1], "n_days": len(dates),
            "precip_mm_daily": list(zip(dates, [round(p, 2) for p in precip], strict=False)),
            "total_mm": round(total, 2),
            "mean_mm_per_day": round(total / len(dates), 2),
            "max_daily_mm": round(max(precip), 2),
            "wet_days_ge_1mm": wet_days,
            "consecutive_wet_days_max": _max_consecutive([p >= 1.0 for p in precip]),
            "et0_total_mm": round(float(sum(daily.get("et0_fao_evapotranspiration") or [0.0])), 2),
            "from_cache": cached, "latency_ms": self.last_latency_ms,
        }

    def antecedent_moisture_index(self, lat: float, lon: float) -> dict:
        """Simple 30-day antecedent precipitation index with a 7-day decay (API30-style).

        This is a transparent, documented heuristic - NOT a soil-moisture model.
        """
        data = self.daily(lat, lon, days_back=30)
        series = [p for _, p in data["precip_mm_daily"]]
        k = 0.9  # daily recession coefficient
        api = 0.0
        for p in reversed(series):  # newest first
            api = p + k * api
        # normalise against a 200 mm reference wet-season cumulative to give 0..1
        return {
            "api30_mm": round(api, 2),
            "normalised": round(min(1.0, api / 200.0), 3),
            "recent_7d_mm": round(sum(series[-7:]), 2),
            "method": "API30 with k=0.9, normalised to 200 mm reference",
        }


class ForecastProvider(HttpProvider):
    source_id = "open_meteo_forecast"
    base_url = "https://api.open-meteo.com"
    default_ttl_s = 900.0

    def describe(self) -> dict:
        spec = SOURCES[self.source_id]
        return {"id": spec.id, "name": spec.name, "kind": "forecast", "commercial_use": spec.commercial_use}

    def precipitation_outlook(self, lat: float, lon: float, hours: int = 72) -> dict:
        payload, cached = self.get_json("/v1/forecast", {
            "latitude": round(lat, 4), "longitude": round(lon, 4),
            "hourly": "precipitation,precipitation_probability",
            "forecast_days": max(1, min(16, hours // 24 + 1)), "timezone": "UTC",
        })
        hourly = payload.get("hourly") or {}
        times = hourly.get("time") or []
        precip = hourly.get("precipitation") or []
        prob = hourly.get("precipitation_probability") or []
        if not times:
            raise ProviderError(self.source_id, "no hourly forecast returned")
        n = min(hours, len(times))
        window_precip = [p or 0.0 for p in precip[:n]]
        return {
            "horizon_hours": n,
            "next_24h_mm": round(float(sum(window_precip[:24])), 2),
            "next_48h_mm": round(float(sum(window_precip[:48])), 2),
            "next_72h_mm": round(float(sum(window_precip[:72])), 2),
            "max_hourly_mm": round(float(max(window_precip)), 2),
            "max_probability_pct": int(max(prob[:n])) if prob[:n] else None,
            "series": [{"t": t, "mm": round(float(p or 0.0), 2)} for t, p in zip(times[:n], precip[:n], strict=False)],
            "from_cache": cached, "latency_ms": self.last_latency_ms,
        }


class RiverDischargeProvider(HttpProvider):
    source_id = "open_meteo_flood"
    base_url = "https://flood-api.open-meteo.com"
    default_ttl_s = 3600.0

    def describe(self) -> dict:
        spec = SOURCES[self.source_id]
        return {"id": spec.id, "name": spec.name, "kind": "forecast", "commercial_use": spec.commercial_use}

    def discharge(self, lat: float, lon: float, past_days: int = 30, forecast_days: int = 7) -> dict:
        payload, cached = self.get_json("/v1/flood", {
            "latitude": round(lat, 4), "longitude": round(lon, 4),
            "daily": "river_discharge,river_discharge_mean,river_discharge_max",
            "past_days": min(92, past_days), "forecast_days": min(16, forecast_days),
        })
        daily = payload.get("daily") or {}
        times = daily.get("time") or []
        if not times:
            raise ProviderError(self.source_id, "no discharge series (location may be outside the river network)")
        dis = daily.get("river_discharge") or []
        valid = [d for d in dis if d is not None]
        hist, fut = [], []
        now = datetime.now(timezone.utc).date()
        for t, d in zip(times, dis, strict=False):
            if d is None:
                continue
            (hist if date.fromisoformat(t) <= now else fut).append({"date": t, "m3s": round(float(d), 2)})
        p90 = None
        if len(valid) >= 5:
            import statistics
            p90 = round(float(statistics.quantiles(valid, n=10)[8]), 2) if len(valid) >= 10 else round(max(valid), 2)
        latest = hist[-1]["m3s"] if hist else (fut[0]["m3s"] if fut else None)
        peak_f = max((f["m3s"] for f in fut), default=None)
        return {
            "history": hist[-past_days:], "forecast": fut,
            "latest_m3s": latest, "forecast_peak_m3s": peak_f,
            "p90_recent_m3s": p90,
            "ratio_to_p90": round(peak_f / p90, 3) if (peak_f and p90) else None,
            "note": "GloFAS large-river discharge; does not represent street-level pluvial flooding.",
            "from_cache": cached, "latency_ms": self.last_latency_ms,
        }


def _max_consecutive(flags: list[bool]) -> int:
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best
