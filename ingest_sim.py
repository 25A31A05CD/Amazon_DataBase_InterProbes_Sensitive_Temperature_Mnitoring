# ingest_sim.py
import json, random, time
from datetime import datetime, timezone
from sqlalchemy import select
from models import init_db, SessionLocal, Sensor, Reading

rng = random.Random(42)
init_db()

def baseline_for_equipment(eq_type: str) -> float:
    return {
        "utility": 30.0,
        "ats": 35.0,
        "switchgear": 38.0,
        "ups": 28.0,
        "pdu": 32.0
    }.get(eq_type, 30.0)

def next_tick(cur: float) -> float:
    step = (rng.random() - 0.5) * 0.8  # random walk
    if rng.random() < 0.02:
        step += rng.uniform(3.0, 7.0)  # occasional spike
    return max(10.0, cur + step)

def main():
    sess = SessionLocal()
    sensors = sess.execute(select(Sensor)).scalars().all()
    temps = {}
    for sn in sensors:
        eq_type = sn.equipment.type
        temps[sn.id] = baseline_for_equipment(eq_type) + rng.uniform(-1.0, 1.0)

    print("▶ Simulator running at 1 Hz (Ctrl+C to stop)")
    while True:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        batch = []
        for sn in sensors:
            cur = temps[sn.id]
            cur = next_tick(cur)
            temps[sn.id] = cur
            meta = {"source": "sim", "sensor_label": sn.label, "equipment": sn.equipment.name}
            batch.append(Reading(ts=now, sensor_id=sn.id, value_c=round(cur, 2), status="good", meta=json.dumps(meta)))
        sess.add_all(batch)
        sess.commit()
        time.sleep(1.0)

if __name__ == "__main__":
    main()