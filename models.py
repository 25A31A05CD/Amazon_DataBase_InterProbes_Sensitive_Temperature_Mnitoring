# models.py
from __future__ import annotations
from datetime import datetime
from typing import Literal, Optional
from sqlalchemy import (
    create_engine, Column, String, Float, DateTime, Text, ForeignKey, Integer
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

DB_URL = "sqlite:///dc_thermal.db"

engine = create_engine(DB_URL, future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)
Base = declarative_base()

EquipType = Literal["utility", "ats", "switchgear", "ups", "pdu"]

class Equipment(Base):
    __tablename__ = "equipment"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    type = Column(String, nullable=False)     # EquipType
    location = Column(String, nullable=True)
    threshold_warn = Column(Float, nullable=True)   # °C
    threshold_crit = Column(Float, nullable=True)   # °C
    sensors = relationship("Sensor", back_populates="equipment", cascade="all, delete-orphan")

class Sensor(Base):
    __tablename__ = "sensors"
    id = Column(String, primary_key=True)
    equipment_id = Column(String, ForeignKey("equipment.id"), nullable=False, index=True)
    label = Column(String, nullable=False)
    unit = Column(String, default="°C")
    equipment = relationship("Equipment", back_populates="sensors")

class Reading(Base):
    __tablename__ = "readings"
    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(DateTime, index=True, default=datetime.utcnow, nullable=False)
    sensor_id = Column(String, ForeignKey("sensors.id"), index=True, nullable=False)
    value_c = Column(Float, nullable=False)
    status = Column(String, default="good")
    meta = Column(Text, nullable=True)

def init_db():
    Base.metadata.create_all(engine)
    return engine