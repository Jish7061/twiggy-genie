import json
import secrets
import uuid
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from passlib.context import CryptContext

from backend.database import get_db, User, CITY_COORDS

router = APIRouter(prefix="/api", tags=["Auth"])
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

class SignupRequest(BaseModel):
    email: str
    password: str
    name: str = "Twiggy User"
    city: str = "Bengaluru"
    address: str = "MG Road, Bengaluru"
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = 500

class LoginRequest(BaseModel):
    email: str
    password: str

class EvalTokenRequest(BaseModel):
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = 500
    address: str | None = None

def resolve_coords(city: str) -> tuple[float, float]:
    return CITY_COORDS.get(city.lower().strip(), (12.9716, 77.5946))

def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "city": user.city,
        "address": user.address,
        "diet": user.diet,
        "allergens": json.loads(user.allergens_json or "[]"),
        "budget": user.budget,
        "token": user.token,
    }

def get_current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Bearer token")
    token = authorization.split(" ", 1)[1].strip()
    user = db.query(User).filter(User.token == token).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user

@router.post("/auth/signup")
def signup(req: SignupRequest, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == req.email.lower()).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    lat, lng = resolve_coords(req.city)
    user = User(
        email=req.email.lower(),
        name=req.name,
        password_hash=pwd_context.hash(req.password),
        token=f"twg_{secrets.token_urlsafe(24)}",
        city=req.city,
        address=req.address,
        lat=lat,
        lng=lng,
        diet=req.diet.lower(),
        allergens_json=json.dumps([a.lower() for a in req.allergens]),
        budget=req.budget,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return serialize_user(user)

@router.post("/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.lower()).first()
    if not user or not pwd_context.verify(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return serialize_user(user)

@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return serialize_user(user)

@router.post("/eval/token")
def create_eval_token(req: EvalTokenRequest, db: Session = Depends(get_db)):
    lat, lng = resolve_coords(req.city)
    uid = uuid.uuid4().hex[:10]
    token = f"twg_eval_{secrets.token_urlsafe(24)}"
    user = User(
        email=f"eval_{uid}@twiggy.test",
        name=f"Eval User {uid}",
        password_hash="eval_no_password",
        token=token,
        city=req.city,
        address=req.address or f"Central Sector, {req.city}",
        lat=lat,
        lng=lng,
        diet=req.diet.lower(),
        allergens_json=json.dumps([a.lower() for a in req.allergens]),
        budget=req.budget,
    )
    db.add(user)
    db.commit()
    return {"token": token}
