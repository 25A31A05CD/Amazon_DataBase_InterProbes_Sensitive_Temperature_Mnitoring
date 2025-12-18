# app.py
import time
import streamlit as st
import pandas as pd
from sqlalchemy import select
from datetime import datetime, timedelta
from models import init_db, SessionLocal, Equipment, Sensor, Reading
from ai_risk import compute_equipment_risk

st.set_page_config(page_title="DC Thermal BMS", layout="wide")
init_db()

def get_session():
    # new session per rerun to avoid stale connections
    return SessionLocal()

@st.cache_data(ttl=15)
def list_equipment():
    sess = get_session()
    eqs = sess.execute(select(Equipment)).scalars().all()
    return [
        dict(id=e.id, name=e.name, type=e.type, location=e.location,
             warn=e.threshold_warn, crit=e.threshold_crit)
        for e in eqs
    ]

def load_readings(sensor_ids, minutes=30):
    sess = get_session()
    end = datetime.utcnow()
    start = end - timedelta(minutes=minutes)
    rows = (
        sess.query(Reading.sensor_id, Reading.ts, Reading.value_c)
        .filter(Reading.sensor_id.in_(sensor_ids))
        .filter(Reading.ts >= start, Reading.ts <= end)
        .order_by(Reading.ts.asc())
        .all()
    )
    if not rows:
        return pd.DataFrame(columns=["ts", "sensor_id", "value_c"])
    df = pd.DataFrame(rows, columns=["sensor_id", "ts", "value_c"])
    return df

st.title("🏢 DC Thermal Monitoring — BMS View")
st.caption("Utility | ATS | Switchgear | UPS | PDU — live temps, thresholds, anomaly risk, and Chronos forecast")

colA, colB = st.columns([2, 1])
with colB:
    st.subheader("Controls")
    window_min = st.slider("Trend window (minutes)", 5, 120, 30, 5)
    refresh = st.slider("Auto-refresh (seconds)", 2, 30, 5, 1)
    use_hf = st.toggle("Use Hugging Face Forecast (if available)", value=True)
    horizon = st.select_slider("Forecast horizon (steps)", options=[30, 60, 120], value=60)
    st.divider()

with colA:
    st.subheader("Equipment Overview")
    eqs = list_equipment()
    types = {}
    for e in eqs:
        types.setdefault(e["type"], 0)
        types[e["type"]] += 1
    st.write("Counts:", ", ".join([f"{k}:{v}" for k,v in types.items()]))

st.divider()

sess = get_session()
for e in eqs:
    sensors = sess.execute(select(Sensor).where(Sensor.equipment_id == e["id"])).scalars().all()
    sids = [s.id for s in sensors]
    df = load_readings(sids, minutes=window_min)

    with st.container(border=True):
        top = st.columns([2, 2, 1, 1, 1])
        with top[0]:
            st.markdown(f"{e['name']}**  \nType: {e['type']} • Loc: {e['location']}")

        latest_max = float("nan")
        if not df.empty:
            latest = df.sort_values("ts").groupby("sensor_id").tail(1)
            latest_max = float(latest["value_c"].max())
        with top[1]:
            st.metric("Max Temp (latest)", f"{latest_max:.2f} °C" if df is not None and not df.empty else "—")

        with top[2]:
            st.metric("Warn", f"{e['warn'] or '-'} °C")
        with top[3]:
            st.metric("Crit", f"{e['crit'] or '-'} °C")

        risk_info = compute_equipment_risk(e["id"], minutes=window_min, prediction_length=horizon, use_hf=use_hf)
        risk = float(risk_info.get("risk", 0.0))
        rcolor = "🟢"
        if risk > 0.66: rcolor = "🔴"
        elif risk > 0.33: rcolor = "🟠"
        with top[4]:
            st.metric("Failure Risk (0-1)", f"{risk:.2f}", help="IsolationForest anomaly score")

        # Trend chart
        if not df.empty:
            pvt = df.pivot_table(index="ts", columns="sensor_id", values="value_c").ffill()
            st.line_chart(pvt, height=220, use_container_width=True)
        else:
            st.info("No data yet. Start the simulator: python ingest_sim.py")

        # Threshold alerts (current)
        if df is not None and not df.empty and e["crit"] is not None and latest_max >= e["crit"]:
            st.error(f"Critical exceeded! Max latest: {latest_max:.2f} °C (≥ {e['crit']} °C)")
        elif df is not None and not df.empty and e["warn"] is not None and latest_max >= e["warn"]:
            st.warning(f"Warning: high temperature. Max latest: {latest_max:.2f} °C (≥ {e['warn']} °C)")

        # Forecast result
        fmax = risk_info.get("forecast_max")
        if use_hf and fmax is not None:
            st.caption(f"Chronos forecasted max (next {horizon} steps): *{fmax:.2f} °C*")
            if e["crit"] is not None and fmax >= e["crit"]:
                st.error("⚠ Forecast exceeds CRITICAL threshold in horizon!")
            elif e["warn"] is not None and fmax >= e["warn"]:
                st.warning("⚠ Forecast crosses WARNING threshold in horizon.")

st.toast("Auto-refreshing…", icon="⏱")
time.sleep(refresh)
st.rerun()