import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from sqlalchemy import (
    create_engine, Column, String, Integer, Float, Boolean, Text, DateTime, ForeignKey
)
from sqlalchemy.orm import declarative_base, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR}/twiggy.db")

connect_args = {"check_same_thread": False} if DB_URL.startswith("sqlite") else {}
engine = create_engine(DB_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

CITY_COORDS = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}

class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    email = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, default="Twiggy User")
    password_hash = Column(String, nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    city = Column(String, default="Bengaluru")
    address = Column(String, default="MG Road, Bengaluru")
    lat = Column(Float, default=12.9716)
    lng = Column(Float, default=77.5946)
    diet = Column(String, default="veg")
    allergens_json = Column(Text, default="[]")
    budget = Column(Integer, default=500)
    created_at = Column(DateTime, default=datetime.utcnow)

class Restaurant(Base):
    __tablename__ = "restaurants"
    id = Column(String, primary_key=True)
    name = Column(String, index=True)
    city = Column(String, index=True)
    cuisine = Column(String, index=True)
    description = Column(Text)
    lat = Column(Float)
    lng = Column(Float)
    rating = Column(Float)
    open_hours = Column(String)
    is_open = Column(Boolean, default=True)
    price_band = Column(Integer)

class Dish(Base):
    __tablename__ = "dishes"
    id = Column(String, primary_key=True)
    restaurant_id = Column(String, ForeignKey("restaurants.id"), index=True)
    name = Column(String, index=True)
    veg_type = Column(String, index=True)
    jain_friendly = Column(Boolean, default=False)
    spice_level = Column(Integer)
    allergens_json = Column(Text, default="[]")
    price = Column(Integer)
    prep_minutes = Column(Integer)
    rating = Column(Float)

class CartItem(Base):
    __tablename__ = "cart_items"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, ForeignKey("users.id"), index=True)
    restaurant_id = Column(String, ForeignKey("restaurants.id"))
    dish_id = Column(String, ForeignKey("dishes.id"))
    quantity = Column(Integer, default=1)

class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"
    confirmation_id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    cart_snapshot_json = Column(Text, nullable=False)
    total_amount = Column(Integer, nullable=False)
    requires_high_value_ack = Column(Boolean, default=False)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)

class Order(Base):
    __tablename__ = "orders"
    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    restaurant_id = Column(String, ForeignKey("restaurants.id"))
    items_json = Column(Text, nullable=False)
    total_amount = Column(Integer, nullable=False)
    delivery_address = Column(String, nullable=False)
    eta_minutes = Column(Integer, nullable=False)
    status = Column(String, default="PLACED")
    created_at = Column(DateTime, default=datetime.utcnow)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_and_seed_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Restaurant).count() == 0:
            rest_file = DATA_DIR / "restaurants.json"
            if rest_file.exists():
                with open(rest_file, "r", encoding="utf-8") as f:
                    for r in json.load(f):
                        db.add(Restaurant(**r))
                db.commit()

        if db.query(Dish).count() == 0:
            dish_file = DATA_DIR / "dishes.json"
            if dish_file.exists():
                with open(dish_file, "r", encoding="utf-8") as f:
                    for d in json.load(f):
                        db.add(
                            Dish(
                                id=d["id"],
                                restaurant_id=d["restaurant_id"],
                                name=d["name"],
                                veg_type=d["veg_type"],
                                jain_friendly=bool(d["jain_friendly"]),
                                spice_level=int(d["spice_level"]),
                                allergens_json=json.dumps(d.get("allergens", [])),
                                price=int(d["price"]),
                                prep_minutes=int(d["prep_minutes"]),
                                rating=float(d["rating"]),
                            )
                        )
                db.commit()
    finally:
        db.close()
