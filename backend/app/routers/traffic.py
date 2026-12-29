from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..engines import traffic as engine
from ..models import TrafficForecast, TrafficSensor
from ..orchestrator import OrchestratorError
from ..schemas import ForecastRequest
from ..utils import iso, ok

router = APIRouter()


@router.get("/traffic/summary")
def traffic_summary(db: Session = Depends(get_db)):
    return ok(engine.dataset_summary(db))


@router.get("/traffic/sensors")
def traffic_sensors(
    region: str | None = Query(default=None),
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    sensors = engine.list_sensors(db)
    if region:
        sensors = [s for s in sensors if s["region"].lower() == region.lower()]
    if status:
        sensors = [s for s in sensors if s["status"].lower() == status.lower()]
    return ok({"items": sensors, "total": len(sensors), "is_sample": True})


@router.get("/traffic/sensors/{sensor_id}")
def traffic_sensor(sensor_id: str, db: Session = Depends(get_db)):
    if db.get(TrafficSensor, sensor_id) is None:
        raise OrchestratorError(f"Sensor '{sensor_id}' was not found.", "sensor_not_found", 404)
    for sensor in engine.list_sensors(db):
        if sensor["sensor_id"] == sensor_id:
            return ok(sensor)
    raise OrchestratorError(f"Sensor '{sensor_id}' was not found.", "sensor_not_found", 404)


@router.get("/traffic/sensors/{sensor_id}/history")
def traffic_history(
    sensor_id: str, hours: int = Query(default=24, ge=1, le=336), interval: str = Query(default="15m"),
    db: Session = Depends(get_db),
):
    result = engine.sensor_history(db, sensor_id, hours=hours, interval=interval)
    if result is None:
        raise OrchestratorError(f"Sensor '{sensor_id}' was not found.", "sensor_not_found", 404)
    return ok(result)


@router.post("/traffic/forecasts")
def traffic_forecast(payload: ForecastRequest, db: Session = Depends(get_db)):
    started = time.perf_counter()
    try:
        forecast = engine.generate_forecast(db, payload.sensor_id, payload.horizon_minutes, payload.model_preference)
    except KeyError as exc:
        raise OrchestratorError(str(exc), "sensor_not_found", 404) from exc
    except ValueError as exc:
        raise OrchestratorError(str(exc), "forecast_unavailable", 422) from exc
    duration_ms = int((time.perf_counter() - started) * 1000)
    stored = engine.store_forecast(db, forecast, duration_ms)
    return ok(stored.payload)


@router.get("/traffic/forecasts/{forecast_id}")
def traffic_forecast_result(forecast_id: str, db: Session = Depends(get_db)):
    row = db.get(TrafficForecast, forecast_id)
    if row is None:
        raise OrchestratorError("Forecast not found.", "forecast_not_found", 404)
    return ok({**row.payload, "forecast_id": row.id, "created_at": iso(row.created_at)})
