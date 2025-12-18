# seed_registry.py
import uuid
from models import SessionLocal, init_db, Equipment, Sensor

init_db()
s = SessionLocal()

def add_equipment(equip_type: str, name: str, location: str, warn: float, crit: float):
    eid = str(uuid.uuid4())
    eq = Equipment(
        id=eid, name=name, type=equip_type, location=location,
        threshold_warn=warn, threshold_crit=crit
    )
    s.add(eq)
    # 3 sensors per equipment (inlet/outlet/busbar)
    for lab in ["inlet", "outlet", "busbar"]:
        sid = str(uuid.uuid4())
        s.add(Sensor(id=sid, equipment_id=eid, label=lab))
    return eid

if __name__ == "__main__":
    add_equipment("utility", "Utility-Mains-A", "Room-1", 45.0, 55.0)
    add_equipment("ats", "ATS-1", "Room-1", 50.0, 60.0)
    add_equipment("switchgear", "SWGR-1", "Room-1", 55.0, 65.0)
    add_equipment("ups", "UPS-1", "Battery-Room", 35.0, 45.0)
    add_equipment("pdu", "PDU-1", "White-Space-Row-A", 40.0, 50.0)
    s.commit()
    print("✅ Seeded equipment & sensors.")