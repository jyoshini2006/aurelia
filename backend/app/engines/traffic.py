"""Traffic Intelligence engine.

The environment has no live traffic feed.  AURELIA therefore seeds a clearly
labelled SIMULATED historical sensor dataset (15-minute intervals for 14 days)
and never presents it as live data.  Forecasts are computed from those stored
observations with a local seasonal-profile model and a chronological holdout.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import func, select

from ..models import TrafficForecast, TrafficObservation, TrafficSensor
from ..utils import iso, new_id

STEP_MINUTES = 15
PERIOD = 96  # one day of 15-minute slots
SAMPLE_DAYS = 14

SENSORS = [
    {"id": "SEN-001", "road_name": "Anna Salai", "region": "Central", "latitude": 13.0604, "longitude": 80.2496, "base_speed": 42.0, "base_volume": 1650.0},
    {"id": "SEN-002", "road_name": "OMR IT Corridor", "region": "South", "latitude": 12.9680, "longitude": 80.2458, "base_speed": 50.0, "base_volume": 1900.0},
    {"id": "SEN-003", "road_name": "Mount Road", "region": "Central", "latitude": 13.0470, "longitude": 80.2570, "base_speed": 38.0, "base_volume": 1750.0},
    {"id": "SEN-004", "road_name": "East Coast Road", "region": "South", "latitude": 12.9165, "longitude": 80.2540, "base_speed": 56.0, "base_volume": 1200.0},
    {"id": "SEN-005", "road_name": "GST Road", "region": "South-West", "latitude": 12.9800, "longitude": 80.1800, "base_speed": 48.0, "base_volume": 1500.0},
    {"id": "SEN-006", "road_name": "Poonamallee High Road", "region": "West", "latitude": 13.0700, "longitude": 80.1900, "base_speed": 40.0, "base_volume": 1450.0},
    {"id": "SEN-007", "road_name": "Inner Ring Road", "region": "West", "latitude": 13.0200, "longitude": 80.1750, "base_speed": 46.0, "base_volume": 1350.0},
    {"id": "SEN-008", "road_name": "Velachery Main Road", "region": "South", "latitude": 12.9790, "longitude": 80.2200, "base_speed": 36.0, "base_volume": 1600.0},
]


def _naive_utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def seed_sample_traffic(db) -> int:
    existing = db.scalar(select(func.count()).select_from(TrafficSensor)) or 0
    if existing >= len(SENSORS):
        return 0
    end = _naive_utcnow().replace(second=0, microsecond=0)
    end = end - timedelta(minutes=end.minute % STEP_MINUTES)
    start = end - timedelta(minutes=STEP_MINUTES * (SAMPLE_DAYS * PERIOD - 1))
    for sensor in SENSORS:
        if db.get(TrafficSensor, sensor["id"]) is None:
            db.add(
                TrafficSensor(
                    id=sensor["id"], road_name=sensor["road_name"], region=sensor["region"],
                    latitude=sensor["latitude"], longitude=sensor["longitude"], status="available", is_sample=True,
                    description="Simulated historical sensor series for AURELIA demonstration; not a live traffic feed and not a real sensor location.",
                )
            )
    db.flush()
    rows = []
    for s_index, sensor in enumerate(SENSORS):
        rng = np.random.default_rng(1000 + s_index)
        n = SAMPLE_DAYS * PERIOD
        for i in range(n):
            ts = start + timedelta(minutes=STEP_MINUTES * i)
            hour = ts.hour + ts.minute / 60.0
            dow = ts.weekday()
            # Bimodal weekday peaks; weekend traffic is lighter and later.
            if dow < 5:
                morning = math.exp(-((hour - 8.6) / 1.25) ** 2)
                evening = math.exp(-((hour - 18.2) / 1.6) ** 2)
                peak = min(1.0, 0.92 * morning + 1.0 * evening)
            else:
                midday = math.exp(-((hour - 13.0) / 2.8) ** 2)
                evening = math.exp(-((hour - 18.7) / 2.0) ** 2)
                peak = 0.40 * midday + 0.55 * evening
            congestion_drop = peak * (sensor["base_speed"] * 0.58)
            daily_wave = 2.4 * math.sin(2 * math.pi * (i / PERIOD) + s_index * 0.4)
            noise = float(rng.normal(0, 1.7))
            speed = sensor["base_speed"] - congestion_drop + daily_wave + noise
            volume = sensor["base_volume"] * (0.32 + 0.68 * peak) + 55 * daily_wave + float(rng.normal(0, 42))
            quality = "ok"
            # Deterministic incidents: a short speed dip on some days.
            incident_slot = (s_index * 37 + (i // PERIOD) * 53) % PERIOD
            if (i % PERIOD) in (incident_slot, (incident_slot + 1) % PERIOD, (incident_slot + 2) % PERIOD) and (i // PERIOD) in (4, 9, 12, 13):
                speed -= 13.0 + 2.0 * s_index
            # A small number of suspect readings and missing records.
            if rng.random() < 0.012:
                quality = "suspect"
                speed += float(rng.normal(0, 9.0))
            if rng.random() < 0.008:
                continue
            speed = float(np.clip(speed, 7.0, 82.0))
            volume = float(np.clip(volume, 60.0, 4200.0))
            rows.append(
                {
                    "sensor_id": sensor["id"], "timestamp": ts, "speed_kmh": round(speed, 2),
                    "volume_vph": round(volume, 1), "quality_flag": quality, "is_sample": True,
                }
            )
    db.bulk_insert_mappings(TrafficObservation, rows)
    db.commit()
    return len(rows)


def _latest_observations(db, offset: int = 0) -> dict[str, TrafficObservation]:
    sub = (
        select(TrafficObservation.sensor_id, func.max(TrafficObservation.timestamp).label("max_ts"))
        .group_by(TrafficObservation.sensor_id)
        .subquery()
    )
    rows = db.execute(
        select(TrafficObservation).join(sub, (TrafficObservation.sensor_id == sub.c.sensor_id) & (TrafficObservation.timestamp == sub.c.max_ts))
    ).scalars().all()
    return {r.sensor_id: r for r in rows}


def _congestion(speed: float) -> str:
    if speed < 20:
        return "severe"
    if speed < 35:
        return "moderate"
    return "free_flow"


def _speed_band(speed: float) -> str:
    if speed < 20:
        return "Heavy congestion"
    if speed < 35:
        return "Slow"
    return "Free flow"


def _history_frame(db, sensor_id: str) -> pd.DataFrame:
    obs = db.execute(
        select(TrafficObservation.timestamp, TrafficObservation.speed_kmh, TrafficObservation.volume_vph, TrafficObservation.quality_flag)
        .where(TrafficObservation.sensor_id == sensor_id)
        .order_by(TrafficObservation.timestamp)
    ).all()
    if not obs:
        return pd.DataFrame(columns=["timestamp", "speed_kmh", "volume_vph", "quality_flag"])
    df = pd.DataFrame(obs, columns=["timestamp", "speed_kmh", "volume_vph", "quality_flag"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df.sort_values("timestamp").reset_index(drop=True)


def _seasonal_profile(prefix: np.ndarray, horizon: int, lookback_days: int = 7, min_history_for_profile: int = PERIOD) -> np.ndarray:
    """Weighted seasonal-profile forecast using only observations in prefix."""
    n = len(prefix)
    out = []
    extended = list(prefix.astype(float))
    for h in range(1, horizon + 1):
        target_idx = n + h - 1
        vals: list[tuple[int, float]] = []
        for d in range(1, lookback_days + 1):
            idx = target_idx - d * PERIOD
            if idx < 0:
                break
            vals.append((d, extended[idx]))
        if vals and target_idx >= min_history_for_profile:
            weights = np.array([1.0 / (0.55 + 0.45 * d) for d, _ in vals], dtype=float)
            values = np.array([v for _, v in vals], dtype=float)
            prediction = float(np.sum(weights * values) / np.sum(weights))
        elif extended:
            tail = extended[-min(len(extended), PERIOD):]
            prediction = float(np.mean(tail))
        else:
            prediction = 0.0
        out.append(prediction)
        extended.append(prediction)
    return np.array(out, dtype=float)


def _forecast_model(history: np.ndarray, horizon: int) -> dict[str, Any]:
    n = len(history)
    if n < 2 * PERIOD + 4:
        raise ValueError("At least two days of 15-minute observations are needed for a reliable traffic forecast.")
    test_len = min(PERIOD, max(4, int(round(n * 0.15))))  # last day, at least 4 slots
    train_end = n - test_len
    y = np.asarray(history, dtype=float)
    # One-step-ahead forecasts on the chronological holdout; each forecast uses only y[:t].
    model_pred = np.array([_seasonal_profile(y[:t], 1)[0] for t in range(train_end, n)])
    baseline_pred = np.array([y[t - PERIOD] if t >= PERIOD else y[t - 1] for t in range(train_end, n)])
    actual = y[train_end:n]
    # Training residuals for the prediction interval (one-step, using only prior data).
    residual_start = max(2 * PERIOD, train_end - 4 * PERIOD)
    train_errors = []
    for t in range(residual_start, train_end, 2):
        train_errors.append(float(y[t] - _seasonal_profile(y[:t], 1)[0]))
    resid_std = float(np.std(train_errors, ddof=1)) if len(train_errors) > 2 else float(np.std(np.diff(y), ddof=1))
    future = _seasonal_profile(y, horizon)
    baseline_future = np.array([y[n + h - 1 - PERIOD] if (n + h - 1 - PERIOD) >= 0 else y[-1] for h in range(1, horizon + 1)], dtype=float)
    z = 1.96
    lower = future - z * resid_std
    upper = future + z * resid_std
    nonzero = np.abs(actual) > 1e-9
    return {
        "model": "weighted seasonal profile (7-day same-slot lookback)",
        "baseline": "seasonal naive (same slot yesterday)",
        "train_end": int(train_end),
        "test_len": int(test_len),
        "holdout_actual": actual,
        "holdout_pred": model_pred,
        "holdout_baseline": baseline_pred,
        "future": future,
        "lower": lower,
        "upper": upper,
        "baseline_future": baseline_future,
        "residual_std": resid_std,
        "mae": float(np.mean(np.abs(actual - model_pred))),
        "rmse": float(math.sqrt(np.mean((actual - model_pred) ** 2))),
        "mape": float(np.mean(np.abs((actual[nonzero] - model_pred[nonzero]) / actual[nonzero])) * 100.0) if np.any(nonzero) else None,
        "baseline_mae": float(np.mean(np.abs(actual - baseline_pred))),
        "baseline_rmse": float(math.sqrt(np.mean((actual - baseline_pred) ** 2))),
        "baseline_mape": float(np.mean(np.abs((actual[nonzero] - baseline_pred[nonzero]) / actual[nonzero])) * 100.0) if np.any(nonzero) else None,
    }


def list_sensors(db) -> list[dict[str, Any]]:
    sensors = db.scalars(select(TrafficSensor).order_by(TrafficSensor.id)).all()
    latest = _latest_observations(db)
    out = []
    for s in sensors:
        frame = _history_frame(db, s.id)
        total = int(len(frame))
        expected = SAMPLE_DAYS * PERIOD
        suspect = int((frame["quality_flag"] == "suspect").sum()) if total else 0
        covered = int(((frame["timestamp"] >= frame["timestamp"].min()).sum())) if total else 0
        # Estimate coverage against a complete 14-day grid ending at the latest timestamp.
        if total:
            span_slots = int(round((frame["timestamp"].max() - frame["timestamp"].min()).total_seconds() / (STEP_MINUTES * 60))) + 1
            coverage = min(100.0, 100.0 * total / max(1, span_slots))
        else:
            coverage = 0.0
        latest_obs = latest.get(s.id)
        avg_speed = float(frame["speed_kmh"].mean()) if total else None
        avg_volume = float(frame["volume_vph"].mean()) if total else None
        out.append(
            {
                "sensor_id": s.id,
                "road_name": s.road_name,
                "region": s.region,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "status": s.status if total >= 2 * PERIOD else "limited_history",
                "is_sample": bool(s.is_sample),
                "description": s.description,
                "latest": None if latest_obs is None else {
                    "timestamp": iso(latest_obs.timestamp),
                    "speed_kmh": round(float(latest_obs.speed_kmh), 1),
                    "volume_vph": round(float(latest_obs.volume_vph), 0),
                    "congestion": _congestion(float(latest_obs.speed_kmh)),
                    "quality_flag": latest_obs.quality_flag,
                },
                "average_speed_kmh": round(avg_speed, 2) if avg_speed is not None else None,
                "average_volume_vph": round(avg_volume, 1) if avg_volume is not None else None,
                "observation_count": total,
                "coverage_pct": round(coverage, 2),
                "suspect_pct": round(100.0 * suspect / max(1, total), 2),
                "data_quality": "good" if coverage >= 95 and suspect / max(1, total) < 0.05 else ("fair" if coverage >= 85 else "limited"),
                "forecast_available": total >= 2 * PERIOD + 4,
                "first_observation": iso(frame["timestamp"].min()) if total else None,
                "last_observation": iso(frame["timestamp"].max()) if total else None,
            }
        )
    return out


def sensor_history(db, sensor_id: str, hours: int = 48, interval: str = "15m") -> dict[str, Any] | None:
    sensor = db.get(TrafficSensor, sensor_id)
    if sensor is None:
        return None
    frame = _history_frame(db, sensor_id)
    if frame.empty:
        return {"sensor_id": sensor_id, "road_name": sensor.road_name, "interval": interval, "items": [], "summary": {}, "is_sample": bool(sensor.is_sample)}
    cutoff = frame["timestamp"].max() - pd.Timedelta(hours=max(1, min(hours, 24 * 14)))
    part = frame[frame["timestamp"] >= cutoff].copy()
    if interval in ("1h", "60m", "hour"):
        part["bucket"] = part["timestamp"].dt.floor("h")
        grouped = part.groupby("bucket").agg(speed_kmh=("speed_kmh", "mean"), volume_vph=("volume_vph", "mean"), count=("speed_kmh", "count")).reset_index()
        items = [
            {"timestamp": iso(pd.Timestamp(r.bucket).to_pydatetime()), "speed_kmh": round(float(r.speed_kmh), 2), "volume_vph": round(float(r.volume_vph), 1), "quality_flag": "ok", "aggregated": True}
            for r in grouped.itertuples()
        ]
    else:
        items = [
            {"timestamp": iso(pd.Timestamp(r.timestamp).to_pydatetime()), "speed_kmh": round(float(r.speed_kmh), 2), "volume_vph": round(float(r.volume_vph), 1), "quality_flag": str(r.quality_flag), "aggregated": False}
            for r in part.itertuples()
        ]
    full = frame
    span_slots = int(round((full["timestamp"].max() - full["timestamp"].min()).total_seconds() / (STEP_MINUTES * 60))) + 1
    summary = {
        "observations": int(len(full)),
        "shown": len(items),
        "coverage_pct": round(min(100.0, 100.0 * len(full) / max(1, span_slots)), 2),
        "suspect_pct": round(100.0 * float((full["quality_flag"] == "suspect").mean()), 2),
        "average_speed_kmh": round(float(full["speed_kmh"].mean()), 2),
        "min_speed_kmh": round(float(full["speed_kmh"].min()), 2),
        "max_speed_kmh": round(float(full["speed_kmh"].max()), 2),
        "average_volume_vph": round(float(full["volume_vph"].mean()), 1),
        "congestion_observations": int((full["speed_kmh"] < 35).sum()),
        "congestion_share_pct": round(100.0 * float((full["speed_kmh"] < 35).mean()), 2),
        "start": iso(full["timestamp"].min()),
        "end": iso(full["timestamp"].max()),
    }
    return {
        "sensor_id": sensor_id, "road_name": sensor.road_name, "region": sensor.region,
        "latitude": sensor.latitude, "longitude": sensor.longitude, "interval": interval,
        "is_sample": bool(sensor.is_sample), "items": items, "summary": summary,
        "quality_note": "Simulated historical sample data. Not live traffic observations.",
    }


def generate_forecast(db, sensor_id: str, horizon_minutes: int, model_preference: str = "automatic") -> dict[str, Any]:
    sensor = db.get(TrafficSensor, sensor_id)
    if sensor is None:
        raise KeyError(f"Sensor '{sensor_id}' was not found.")
    if horizon_minutes not in (15, 30, 60):
        raise ValueError("Forecast horizon must be 15, 30 or 60 minutes.")
    frame = _history_frame(db, sensor_id)
    if len(frame) < 2 * PERIOD + 4:
        raise ValueError("This sensor does not have enough history for a forecast.")
    # Clean modelling series: replace suspect readings with the median of their two neighbours.
    y = frame["speed_kmh"].to_numpy(dtype=float).copy()
    suspect = (frame["quality_flag"] == "suspect").to_numpy()
    for i in np.flatnonzero(suspect):
        left = y[i - 1] if i > 0 else y[i]
        right = y[i + 1] if i + 1 < len(y) else y[i]
        y[i] = float((left + right) / 2.0)
    horizon_steps = horizon_minutes // STEP_MINUTES
    result = _forecast_model(y, horizon_steps)
    last_ts = pd.Timestamp(frame["timestamp"].iloc[-1])
    future_ts = [last_ts + pd.Timedelta(minutes=STEP_MINUTES * (h + 1)) for h in range(horizon_steps)]
    holdout_ts = [pd.Timestamp(t) for t in frame["timestamp"].iloc[result["train_end"]:]]
    hist_window = min(len(frame), PERIOD * 2)
    hist_ts = [pd.Timestamp(t) for t in frame["timestamp"].iloc[-hist_window:]]
    hist_y = [float(v) for v in y[-hist_window:]]
    actual_test = [float(v) for v in result["holdout_actual"]]
    model_test = [float(v) for v in result["holdout_pred"]]
    baseline_test = [float(v) for v in result["holdout_baseline"]]
    future = [float(v) for v in result["future"]]
    lower = [float(max(0.0, v)) for v in result["lower"]]
    upper = [float(v) for v in result["upper"]]
    baseline_future = [float(v) for v in result["baseline_future"]]
    payload = {
        "forecast_id": "",
        "sensor_id": sensor_id,
        "road_name": sensor.road_name,
        "region": sensor.region,
        "horizon_minutes": horizon_minutes,
        "status": "completed",
        "is_sample": True,
        "predicted_speed_kmh": round(future[0], 2),
        "predicted_speed_band": _speed_band(float(future[0])),
        "baseline_speed_kmh": round(baseline_future[0], 2),
        "model": result["model"],
        "baseline": result["baseline"],
        "generated_at": iso(_naive_utcnow().replace(tzinfo=timezone.utc)),
        "generation_time_ms": 0,
        "training_period": {"start": iso(frame["timestamp"].min()), "end": iso(pd.Timestamp(frame["timestamp"].iloc[result["train_end"] - 1]))},
        "test_period": {"start": iso(holdout_ts[0]), "end": iso(holdout_ts[-1]), "slots": result["test_len"]},
        "metrics": {
            "mae": round(result["mae"], 4), "rmse": round(result["rmse"], 4), "mape_pct": round(result["mape"], 4) if result["mape"] is not None else None,
            "baseline_mae": round(result["baseline_mae"], 4), "baseline_rmse": round(result["baseline_rmse"], 4),
            "baseline_mape_pct": round(result["baseline_mape"], 4) if result["baseline_mape"] is not None else None,
            "mae_improvement_pct": round(100.0 * (result["baseline_mae"] - result["mae"]) / max(1e-9, result["baseline_mae"]), 2),
        },
        "data_quality": {
            "observations": int(len(frame)),
            "suspect_pct": round(100.0 * float(suspect.mean()), 2),
            "handling": "Suspect readings are replaced by the mean of adjacent observations before modelling; raw observations remain unchanged.",
        },
        "leakage_checks": [
            "Chronological holdout: the last 24 hours are never used to fit earlier forecasts.",
            "Each holdout prediction uses only observations strictly before it.",
            "Baseline uses only the same slot from the previous day.",
        ],
        "prediction_interval": {"level": 0.95, "lower": round(lower[0], 2), "upper": round(upper[0], 2)},
        "future": [
            {
                "timestamp": iso(t.to_pydatetime()), "horizon_minutes": STEP_MINUTES * (i + 1),
                "predicted_speed_kmh": round(future[i], 2), "lower_95": round(lower[i], 2), "upper_95": round(upper[i], 2),
                "baseline_speed_kmh": round(baseline_future[i], 2), "band": _speed_band(future[i]),
            }
            for i, t in enumerate(future_ts)
        ],
        "chart": {
            "history": [{"timestamp": iso(t.to_pydatetime()), "speed_kmh": round(hist_y[i], 2)} for i, t in enumerate(hist_ts)],
            "holdout_actual": [{"timestamp": iso(t.to_pydatetime()), "speed_kmh": round(actual_test[i], 2)} for i, t in enumerate(holdout_ts)],
            "holdout_predicted": [{"timestamp": iso(t.to_pydatetime()), "speed_kmh": round(model_test[i], 2)} for i, t in enumerate(holdout_ts)],
            "holdout_baseline": [{"timestamp": iso(t.to_pydatetime()), "speed_kmh": round(baseline_test[i], 2)} for i, t in enumerate(holdout_ts)],
            "forecast": [{"timestamp": iso(t.to_pydatetime()), "speed_kmh": round(future[i], 2), "lower": round(lower[i], 2), "upper": round(upper[i], 2)} for i, t in enumerate(future_ts)],
            "baseline_future": [{"timestamp": iso(t.to_pydatetime()), "speed_kmh": round(baseline_future[i], 2)} for i, t in enumerate(future_ts)],
            "forecast_start": iso(future_ts[0].to_pydatetime()),
            "note": "History and holdout are recorded simulated observations. Points after the forecast start are predictions with 95% intervals, not observed values.",
        },
    }
    return payload


def store_forecast(db, payload: dict[str, Any], duration_ms: int) -> TrafficForecast:
    forecast = TrafficForecast(
        id=new_id("trf"), sensor_id=payload["sensor_id"], horizon_minutes=payload["horizon_minutes"],
        status="completed", model_name=payload["model"], payload={**payload, "generation_time_ms": duration_ms},
    )
    forecast.payload["forecast_id"] = forecast.id
    db.add(forecast)
    db.commit()
    db.refresh(forecast)
    return forecast


def dataset_summary(db) -> dict[str, Any]:
    sensors = list_sensors(db)
    latest = [s["latest"] for s in sensors if s["latest"]]
    count = db.scalar(select(func.count()).select_from(TrafficObservation)) or 0
    avg_speed = db.scalar(select(func.avg(TrafficObservation.speed_kmh)))
    avg_vol = db.scalar(select(func.avg(TrafficObservation.volume_vph)))
    congested = sum(1 for o in latest if o["congestion"] in ("moderate", "severe"))
    first = db.scalar(select(func.min(TrafficObservation.timestamp)))
    last = db.scalar(select(func.max(TrafficObservation.timestamp)))
    return {
        "is_sample": True,
        "notice": "Sample traffic dataset: simulated historical 15-minute observations for 8 sensors over 14 days. It is not live traffic.",
        "active_sensors": sum(1 for s in sensors if s["observation_count"] > 0),
        "total_sensors": len(sensors),
        "average_recorded_speed_kmh": round(float(avg_speed), 2) if avg_speed is not None else None,
        "average_traffic_volume_vph": round(float(avg_vol), 1) if avg_vol is not None else None,
        "congestion_observations": congested,
        "congestion_share_pct": round(100.0 * congested / max(1, len(latest)), 2),
        "observation_count": int(count),
        "period_start": iso(first),
        "period_end": iso(last),
        "step_minutes": STEP_MINUTES,
        "note": "'Congestion observations' counts sensors whose latest available recorded speed is below 35 km/h.",
    }
