from typing import Optional

from dotenv import load_dotenv
from sqlmodel import Field, SQLModel, Session, create_engine
import os

load_dotenv()

db_key = os.getenv("db_key")
if not db_key:
    raise RuntimeError("Missing db_key in .env — set your PostgreSQL connection string.")


class BotStatus(SQLModel, table=True):
    session_id: str = Field(primary_key=True)
    is_active: bool = Field(default=True)


class LeadDATA(SQLModel, table=True):
    name: Optional[str]
    email: Optional[str]
    gender: Optional[str]
    session_id: str = Field(primary_key=True)


class InteractionData(SQLModel, table=True):
    number: Optional[int] = Field(default=None, primary_key=True)
    session_id: str
    timestamp: Optional[str]
    interaction_type: Optional[str]
    action_label: Optional[str]
    sentiment_score: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    urgency_detected: bool = False
    product_id: Optional[str] = None
    cart_value: Optional[float] = 0.00


class ChatMessage(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: str
    role: str
    content: str


class CouponData(SQLModel, table=True):
    primary_id: int = Field(primary_key=True)
    Percentage: int
    CouponCode: str


class Feedbacks(SQLModel, table=True):
    number: Optional[int] = Field(default=None, primary_key=True)
    session_id: str
    Review: str
    category: str


engine = create_engine(db_key, pool_pre_ping=True)


def create_db_and_tables():
    SQLModel.metadata.create_all(engine)


create_db_and_tables()
