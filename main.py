import os
import uuid

from dotenv import load_dotenv
from fastapi import Cookie, FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel
from sqlmodel import select

from AI_chatbot_3 import LeadState, graph
from database import ChatMessage, Session, engine
from state_manager import get_lead_info, is_bot_active, set_takeover

load_dotenv()

app = FastAPI()

origins = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
]
extra_origins = os.getenv("CORS_ORIGINS", "")
if extra_origins:
    origins.extend(o.strip() for o in extra_origins.split(",") if o.strip())

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ADMIN_API_KEY = os.getenv("ADMIN_API_KEY")


@app.get("/")
async def main():
    return {"message": "CORS configured"}


app.mount("/static", StaticFiles(directory="static"), name="static")


class ChatRequest(BaseModel):
    user_message: str


def load_chat_messages(session_id: str) -> list:
    with Session(engine) as db:
        rows = db.exec(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.id)
        ).all()

    messages = []
    for row in rows:
        if row.role == "user":
            messages.append(HumanMessage(content=row.content))
        elif row.role == "ai":
            messages.append(AIMessage(content=row.content))
        # role == "admin" messages are intentionally excluded from the LLM's
        # own history — they are not the bot's words, and feeding them back
        # in as AIMessage corrupts lead extraction and the bot's own context.
    return messages


def last_ai_reply(messages: list) -> str | None:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            return msg.content
    return None


@app.post("/chat")
async def chat_endpoint(
    response: Response,
    payload: ChatRequest,
    session_id: str | None = Cookie(default=None),
):
    if not session_id:
        session_id = str(uuid.uuid4())
        response.set_cookie(
            key="session_id",
            value=session_id,
            samesite="lax",
            secure=False,
            httponly=True,
        )
        print(f"🆕 New User: {session_id}")

    user_message = payload.user_message

    with Session(engine) as db:
        user_row = ChatMessage(session_id=session_id, role="user", content=user_message)
        db.add(user_row)
        db.commit()
        db.refresh(user_row)
        user_message_id = user_row.id

    # --- TAKEOVER CHECK ---
    # If an admin has taken over this session, do NOT run the AI graph at all.
    # The message is already saved so the admin sees it in the panel; the
    # widget picks up the admin's reply via /messages polling below instead
    # of getting an automated response here.
    if not is_bot_active(session_id):
        return {
            "reply": None,
            "reply_id": None,
            "user_message_id": user_message_id,
            "session_id": session_id,
        }

    messages = load_chat_messages(session_id)

    lead_data = get_lead_info(session_id)
    lead_info = LeadState(**lead_data) if lead_data else None

    try:
        result = graph.invoke({
            "messages": messages,
            "InteractionEvent": None,
            "lead_info": lead_info,
            "session_id": session_id,
        })
    except Exception as exc:
        print(f"Graph error: {exc}")
        raise HTTPException(status_code=500, detail=f"Chat processing failed: {exc}")

    print("LANGGRAPH OUTPUT:", result["messages"][-1])

    bot_reply = last_ai_reply(result.get("messages", []))
    if not bot_reply:
        bot_reply = "I'm sorry, I'm having trouble thinking right now."

    if bot_reply:
        with Session(engine) as db:
            ai_row = ChatMessage(session_id=session_id, role="ai", content=bot_reply)
            db.add(ai_row)
            db.commit()
            db.refresh(ai_row)
            reply_id = ai_row.id
    else:
        reply_id = None

    return {
        "reply": bot_reply,
        "reply_id": reply_id,
        "user_message_id": user_message_id,
        "session_id": session_id,
    }


@app.get("/messages/{session_id}")
async def get_messages(session_id: str, since_id: int = 0):
    """
    Polling endpoint for widget.js to pick up messages it didn't get directly
    from /chat — specifically admin replies typed in the panel. Returns any
    message with id > since_id, in order.
    """
    with Session(engine) as db:
        rows = db.exec(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id, ChatMessage.id > since_id)
            .order_by(ChatMessage.id)
        ).all()

    return [
        {"id": row.id, "role": row.role, "content": row.content}
        for row in rows
    ]


@app.post("/admin/takeover")
def admin_takeover(
    session_id: str,
    enable: bool,
    x_admin_key: str | None = Header(default=None),
):
    if ADMIN_API_KEY and x_admin_key != ADMIN_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid admin API key")

    set_takeover(session_id, enable)
    return {"status": "Updated"}


@app.get("/test")
async def test_page():
    return FileResponse("static/index.html")