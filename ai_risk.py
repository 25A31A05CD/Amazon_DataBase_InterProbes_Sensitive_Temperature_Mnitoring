# ai_risk.py
from __future__ import annotations
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from sqlalchemy import select
from sklearn.ensemble import IsolationForest
from models import SessionLocal, Reading, Sensor

# Try to load Hugging Face Chronos model (optional)
HF_AVAILABLE = False
HF_PIPE = None
try:
    from chronos import ChronosPipeline
    print("⏳ Loading Chronos-T5 model from Hugging Face (this may take a minute)...")
    HF_PIPE = ChronosPipeline.from_pretrained(
        "amazon/chronos-t5-small",   # smaller model = faster inference
        device_map="cpu",
        torch_dtype="auto"
    )
    HF_AVAILABLE = True
    print("✅ Chronos model loaded successfully.")
except Exception as e:
    print("⚠ Could not load Chronos model:", e)
    HF_AVAILABLE = False
    HF_PIPE = None


# -------------------------------------------------------------------
# IsolationForest-based anomaly scorer
# -------------------------------------------------------------------
class RiskScorer:
    """Anomaly detection using IsolationForest with rolling statistical features."""

    def __init__(self):
        self.iforest = IsolationForest(
            n_estimators=256,
            contamination=0.02,
            random_state=7,
            n_jobs=-1,
        )
        self.fitted = False

    def _features(self, series: pd.Series) -> np.ndarray:
        """Extract rolling mean/std/gradient features."""
        if series.empty:
            return np.zeros(9)
        s = series.resample("10S").mean().ffill()
        feats = []
        for win in [6, 18, 72]:  # ≈ 1m, 3m, 12m windows
            w = s.rolling(win, min_periods=max(1, win // 3))
            feats.extend([
                w.mean().iloc[-1],
                w.std().iloc[-1] if not np.isnan(w.std().iloc[-1]) else 0.0,
                (s.diff().rolling(win).mean()).iloc[-1]
            ])
        return np.nan_to_num(np.array(feats), nan=0.0)

    def fit_equipment(self, df_equipment: pd.DataFrame):
        X = []
        for col in df_equipment.columns:
            x = self._features(df_equipment[col].dropna())
            X.append(x)
        if len(X) >= 2:
            self.iforest.fit(np.vstack(X))
            self.fitted = True

    def score_equipment(self, df_equipment: pd.DataFrame) -> float:
        if not self.fitted:
            return 0.0
        X = []
        for col in df_equipment.columns:
            X.append(self._features(df_equipment[col].dropna()))
        X = np.vstack(X) if X else np.zeros((1, 9))
        s = -self.iforest.decision_function(X).mean()
        return float(max(0.0, min(1.0, (s - 0.05) / 0.6)))


# -------------------------------------------------------------------
# Chronos forecast helper
# -------------------------------------------------------------------
def forecast_max_temp(series: pd.Series, prediction_length: int = 60) -> float | None:
    """Forecast the max future temperature using Hugging Face Chronos."""
    if not HF_AVAILABLE or HF_PIPE is None or series.empty:
        return None
    try:
        y = series.values[-1024:].tolist()  # last 1024 points
        preds = HF_PIPE.predict(
            context=y,
            prediction_length=prediction_length,
            num_samples=20
        )
        arr = np.array(preds)  # (num_samples, prediction_length)
        median_max = float(np.median(arr.max(axis=1)))
        return median_max
    except Exception as ex:
        print("⚠ Chronos forecast error:", ex)
        return None


# -------------------------------------------------------------------
# Data loader & main scoring interface
# -------------------------------------------------------------------
def _fetch_equipment_frame(sess: SessionLocal, equipment_id: str, minutes: int) -> pd.DataFrame | None:
    """Pull last N minutes of readings for all sensors on given equipment."""
    end = datetime.utcnow()
    start = end - timedelta(minutes=minutes)
    sensors = sess.execute(select(Sensor).where(Sensor.equipment_id == equipment_id)).scalars().all()
    frames = []
    for sn in sensors:
        rows = (
            sess.query(Reading.ts, Reading.value_c)
            .filter(Reading.sensor_id == sn.id)
            .filter(Reading.ts >= start, Reading.ts <= end)
            .order_by(Reading.ts.asc())
            .all()
        )
        if rows:
            s = pd.Series([r[1] for r in rows], index=pd.to_datetime([r[0] for r in rows]), name=sn.id)
            frames.append(s)
    if not frames:
        return None
    return pd.concat(frames, axis=1).sort_index()


def compute_equipment_risk(equipment_id: str, minutes: int = 30, prediction_length: int = 60, use_hf: bool = True):
    """Compute anomaly risk and (optionally) forecasted future max temperature."""
    sess = SessionLocal()
    df = _fetch_equipment_frame(sess, equipment_id, minutes)
    if df is None or df.empty:
        return {"risk": 0.0, "forecast_max": None, "note": "no-data"}

    # IsolationForest anomaly risk
    scorer = RiskScorer()
    scorer.fit_equipment(df)
    risk = scorer.score_equipment(df)

    # Chronos forecast (optional)
    fmax = forecast_max_temp(df.max(axis=1), prediction_length) if use_hf else None

    return {"risk": risk, "forecast_max": fmax}