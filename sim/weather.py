"""Open-Meteo Historical Weather API client with offline data_cache/ persistence.

Weather data provided by Open-Meteo (https://open-meteo.com/) is licensed under
Creative Commons Attribution 4.0 International (CC BY 4.0), built from ECMWF ERA5 /
ERA5-Land reanalysis and national weather services. No API key is required.
"""

from __future__ import annotations

import hashlib
import json
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Sequence

OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / "data_cache"

HOURLY_VARIABLES: tuple[str, ...] = (
    "temperature_2m",
    "relative_humidity_2m",
    "shortwave_radiation",
    "wind_speed_10m",
    "cloud_cover",
    "dew_point_2m",
)

# India summer window capturing Rajasthan peak rooftop heat stress (April-June).
_SUMMER_START_MM_DD = (4, 1)
_SUMMER_END_MM_DD = (6, 30)


def _to_iso_date(value: str | date) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _cache_file_path(
    cache_dir: Path,
    lat: float,
    lon: float,
    start_date: str,
    end_date: str,
    timezone: str,
) -> Path:
    key_payload = f"{lat:.4f}|{lon:.4f}|{start_date}|{end_date}|{timezone}|{','.join(HOURLY_VARIABLES)}"
    digest = hashlib.sha256(key_payload.encode("utf-8")).hexdigest()[:12]
    safe_tz = timezone.replace("/", "_")
    filename = f"open_meteo_{lat:.3f}_{lon:.3f}_{start_date}_{end_date}_{safe_tz}_{digest}.json"
    return cache_dir / filename


def _normalize_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Extract and validate Open-Meteo archive JSON, converting wind speeds to m/s if needed."""
    hourly = raw.get("hourly") or {}
    units = raw.get("hourly_units") or {}
    times = list(hourly.get("time") or [])
    if not times:
        raise ValueError("Open-Meteo response contains no 'hourly.time' entries.")

    n_hours = len(times)
    normalized: dict[str, Any] = {
        "latitude": float(raw.get("latitude", 0.0)),
        "longitude": float(raw.get("longitude", 0.0)),
        "timezone": str(raw.get("timezone", "UTC")),
        "source_attribution": "Open-Meteo Historical Weather API (CC BY 4.0)",
        "time": times,
    }

    wind_unit = str(units.get("wind_speed_10m", "m/s")).lower()
    wind_divisor = 3.6 if "km/h" in wind_unit or "kmh" in wind_unit else 1.0

    for var in HOURLY_VARIABLES:
        series = hourly.get(var)
        if series is None or len(series) != n_hours:
            raise ValueError(f"Open-Meteo response missing or mismatched hourly variable '{var}'.")
        values = []
        for idx, v in enumerate(series):
            if v is None:
                # Reanalysis gaps are rare; raise clearly if the entire series starts/stays null,
                # otherwise reject null entries rather than silently inventing data.
                raise ValueError(f"Weather variable '{var}' has null value at index {idx} ({times[idx]}).")
            val = float(v)
            if var == "wind_speed_10m":
                val = val / wind_divisor
            values.append(val)
        normalized[var] = values

    return normalized


def fetch_hourly_weather(
    lat: float,
    lon: float,
    start_date: str | date,
    end_date: str | date,
    *,
    cache_dir: Path | None = None,
    timezone: str = "Asia/Kolkata",
    allow_network: bool = True,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    """Fetch hourly weather from Open-Meteo historical archive, caching locally in data_cache/.

    If the matching JSON file already exists in ``cache_dir``, it is loaded offline without
    network requests. Set ``allow_network=False`` to enforce offline-only operation.
    """
    start_iso = _to_iso_date(start_date)
    end_iso = _to_iso_date(end_date)
    target_dir = cache_dir or DEFAULT_CACHE_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    cache_path = _cache_file_path(target_dir, lat, lon, start_iso, end_iso, timezone)

    if cache_path.exists():
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        out = _normalize_payload(raw)
        out["cache_hit"] = True
        out["cache_path"] = str(cache_path)
        return out

    if not allow_network:
        raise FileNotFoundError(
            f"Offline weather cache miss: expected cached archive at {cache_path}"
        )

    params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "start_date": start_iso,
        "end_date": end_iso,
        "hourly": ",".join(HOURLY_VARIABLES),
        "wind_speed_unit": "ms",
        "timezone": timezone,
    }
    url = f"{OPEN_METEO_ARCHIVE_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "ChhatThandi/1.0 (CC-BY-4.0 client)"})
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        raw_bytes = resp.read()
    raw = json.loads(raw_bytes.decode("utf-8"))
    out = _normalize_payload(raw)
    cache_path.write_text(json.dumps(raw), encoding="utf-8")
    out["cache_hit"] = False
    out["cache_path"] = str(cache_path)
    return out


def find_hottest_7day_window(weather: dict[str, Any]) -> dict[str, Any]:
    """Select the contiguous 7-day (168-hour) window with highest mean daily max temperature_2m."""
    times: list[str] = list(weather["time"])
    temps: list[float] = list(weather["temperature_2m"])
    if len(times) < 168:
        raise ValueError(f"Need at least 168 hours (7 days) to select a week; got {len(times)}.")

    # Group complete 24-hour calendar days in chronological order.
    days: list[tuple[str, int, int, float]] = []
    idx = 0
    while idx + 24 <= len(times):
        day_label = times[idx][:10]
        end_idx = idx + 24
        # Check same calendar day if timestamps include YYYY-MM-DD
        if all(t[:10] == day_label for t in times[idx:end_idx]):
            day_max = max(temps[idx:end_idx])
            days.append((day_label, idx, end_idx, day_max))
            idx = end_idx
        else:
            # Advance to next day boundary cleanly
            nxt = idx + 1
            while nxt < len(times) and times[nxt][:10] == day_label:
                nxt += 1
            idx = nxt

    if len(days) < 7:
        raise ValueError(f"Need at least 7 complete 24-hour days; found {len(days)}.")

    best_start = 0
    best_mean = float("-inf")
    for d in range(len(days) - 6):
        window_mean = sum(days[d + k][3] for k in range(7)) / 7.0
        if window_mean > best_mean:
            best_mean = window_mean
            best_start = d

    slice_start = days[best_start][1]
    slice_end = days[best_start + 6][2]

    result: dict[str, Any] = {
        "latitude": weather["latitude"],
        "longitude": weather["longitude"],
        "timezone": weather["timezone"],
        "source_attribution": weather.get("source_attribution", "Open-Meteo Historical Weather API (CC BY 4.0)"),
        "start_date": days[best_start][0],
        "end_date": days[best_start + 6][0],
        "mean_daily_max_C": best_mean,
        "daily_max_temps_C": [days[best_start + k][3] for k in range(7)],
        "time": times[slice_start:slice_end],
    }
    for var in HOURLY_VARIABLES:
        result[var] = list(weather[var][slice_start:slice_end])
    return result


def typical_hot_week(
    lat: float,
    lon: float,
    years: int | Sequence[int] = 3,
    *,
    cache_dir: Path | None = None,
    end_year: int | None = None,
    timezone: str = "Asia/Kolkata",
    allow_network: bool = True,
) -> dict[str, Any]:
    """Return the hottest 7-day window by mean daily max temperature across candidate years.

    Args:
        lat: Latitude in decimal degrees.
        lon: Longitude in decimal degrees.
        years: Either integer count of recent summer seasons (ending at ``end_year`` or
            last completed year) or an explicit sequence of calendar years (e.g. [2022, 2023, 2024]).
    """
    if isinstance(years, int):
        if years <= 0:
            raise ValueError(f"years must be positive, got {years}.")
        last_yr = end_year if end_year is not None else (date.today().year - 1)
        year_list = list(range(last_yr - years + 1, last_yr + 1))
    else:
        year_list = [int(y) for y in years]
        if not year_list:
            raise ValueError("years sequence must not be empty.")

    candidates: list[dict[str, Any]] = []
    for yr in year_list:
        start_d = date(yr, _SUMMER_START_MM_DD[0], _SUMMER_START_MM_DD[1])
        end_d = date(yr, _SUMMER_END_MM_DD[0], _SUMMER_END_MM_DD[1])
        weather = fetch_hourly_weather(
            lat,
            lon,
            start_d,
            end_d,
            cache_dir=cache_dir,
            timezone=timezone,
            allow_network=allow_network,
        )
        hot_week = find_hottest_7day_window(weather)
        hot_week["selected_year"] = yr
        candidates.append(hot_week)

    best = max(candidates, key=lambda w: float(w["mean_daily_max_C"]))
    best["candidate_years"] = year_list
    return best
