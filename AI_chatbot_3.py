# =========================
# IMPORTS (ALL AT TOP)
# =========================
import os
from typing_extensions import TypedDict, Annotated, Literal, Optional
from pathlib import Path
from pydantic import BaseModel, Field, field_validator
from datetime import datetime
from content_checkers import FinancialGuardrail, PrivacyGuardrail, _load_guards, input_guard, output_guard

import pandas as pd
from dotenv import load_dotenv
from state_manager import is_bot_active, DataRouter

from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, END, START
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.tools import tool
from langgraph.prebuilt import ToolNode, tools_condition, InjectedState
from langchain_community.vectorstores import FAISS
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, AIMessage
from langchain_classic.chains.retrieval_qa.base import RetrievalQA
from langchain_community.embeddings import HuggingFaceEmbeddings
from langgraph.graph.message import add_messages

from sqlmodel import Session, select
from database import engine, LeadDATA, InteractionData, Feedbacks


# =========================
# loading the doc
# =========================
loader = PyPDFLoader("AI.pdf")
docs = loader.load()

len(docs)

# =========================
# loading the doc
# =========================
splitter = RecursiveCharacterTextSplitter(chunk_size= 1000, chunk_overlap=200)
chunks = splitter.split_documents(docs)
len(chunks)
               
# =========================
# loading the doc
# =========================
embedding = HuggingFaceEmbeddings(model_name = "sentence-transformers/all-MiniLM-L6-v2")
db = FAISS.from_documents(
     documents=chunks,
     embedding=embedding,
)
# =========================
# ENV SETUP
# =========================
load_dotenv()

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)

os.environ["LANGSMITH_TRACING"] = "true"
LANGSMITH_API_KEY = os.getenv("LANGSMITH_API_KEY")
DB_URI = os.getenv("db_key")
# =========================
# LLM SETUP (GROQ)
# =========================
llm = ChatGroq(
     model="openai/gpt-oss-120b",
     temperature=0.7,
     api_key=os.getenv("GROQ_API_KEY"))

# =========================
# loading the doc
# =========================
retriever = db.as_retriever(search_kwargs = {'k': 4})
qa = RetrievalQA.from_chain_type(llm=llm, retriever = retriever,chain_type="stuff")

# =========================
# EXCEL HELPER
# =========================
def save_to_excel(filename: str, row: dict):
    filepath = DATA_DIR / filename

    if filepath.exists():
        df = pd.read_excel(filepath)
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    else:
        df = pd.DataFrame([row])

    df.to_excel(filepath, index=False)

# =========================
# Pydantic
# =========================
class LeadState(BaseModel):
    name : str | None = None 
    email : str | None = None
    gender : str | None = None


class InteractionEventExtract(BaseModel):
    interaction_type: Literal['navigation', 'inquiry', 'transaction', 'sentiment']
    action_label: str
    sentiment_score: float = Field(ge=-1.0, le=1.0)
    urgency_detected: bool = False
    product_id: Optional[str] = None
    cart_value: Optional[float] = 0.00

    @field_validator('sentiment_score')
    def validate_sentiment(cls, v):
        return round(v, 2)


class InteractionEvent(BaseModel):
    session_id: str
    timestamp: datetime = Field(default_factory=datetime.now)
    
    # Categorize the type of interaction for easier SQL grouping
    interaction_type: Literal['navigation', 'inquiry', 'transaction', 'sentiment']
    
    # Specific details
    action_label: str  # e.g., "view_product", "ask_shipping", "add_to_cart"
    
    # AI-derived data (populated by your NLP/Sentiment model)
    sentiment_score: float = Field(ge=-1.0, le=1.0) # -1 (Negative) to +1 (Positive)
    urgency_detected: bool = False
    
    # Metadata for specific products
    product_id: Optional[str] = None
    cart_value: Optional[float] = 0.00

    @field_validator('sentiment_score')
    def validate_sentiment(cls, v):
        # Round to 2 decimal places for storage efficiency
        return round(v, 2)

# Example Usage:
# When a user asks "Can I get this delivered by tomorrow?", 
# your NLP service populates this model:
# event = InteractionEvent(
#     user_id="u123", 
#     session_id="s999", 
#     interaction_type="inquiry",
#     action_label="ask_shipping", 
#     sentiment_score=0.4, 
#     urgency_detected=True
# )

# =========================
# STATE DEFINITION
# =========================
class ChatState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages] = []
    lead_info: LeadState | None
    InteractionEvent : InteractionEvent | None
    session_id : str
# =========================
# INTENT CLASSIFICATION (ONE PLACE)
# =========================
def Positive_llm(state:ChatState):
     """For answering user_query in a structured english"""
     return {"messages": [llm_with_tools.invoke(state["messages"])]}

def NegativeUserControl(state:ChatState):
    """For answering user_query in a structured english"""
    return {"messages": [llm_with_tools.invoke(state["messages"])]}
# =============
# =========================
# HANDLERS
# =========================

def Bot_And_Lead_Status(state: ChatState):
    if is_bot_active(state['session_id']) is False:
        return "human_handoff"

    lead_status = DataRouter(state['session_id'])
    if lead_status == "NotAvailable":
        return "extract_lead"
    return "SentimentAnalyser"

def human_handoff(state: ChatState):
    return {"messages": [AIMessage(content="A team member will take over shortly. Please wait.")]}

def sorry(state: ChatState):
    return {**state,"response": "Sorry,i can't answer"}

def extract_info(state: ChatState):
    """Reads the chat history and extracts any lead info mentioned."""
    print("--- Extracting Info ---")

    with Session(engine) as db:
        db_row = db.exec(
            select(LeadDATA).where(LeadDATA.session_id == state["session_id"])
        ).first()

    if db_row:
        current_info = LeadState(name=db_row.name, email=db_row.email, gender=db_row.gender)
    else:
        current_info = state.get("lead_info") or LeadState()

    extractor = llm.with_structured_output(LeadState)
    extracted = extractor.invoke(
        [SystemMessage(
            content=(
                f"Extract user info. Current known info: {current_info.model_dump()}. "
                "Strictly categorize: 'name' should be a person's name, "
                "'email' must contain an @ symbol. "
                "If a piece of info is missing, leave it as null."
            )
        )] + state["messages"]
    )

    updated_info = LeadState(
        name=extracted.name or current_info.name,
        email=extracted.email or current_info.email,
        gender=extracted.gender or current_info.gender,
    )

    return {"lead_info": updated_info}

def route_after_extraction(state: ChatState) -> Literal["Ask_lead", "CurrentData"]:
    """Checks if the Pydantic model is fully populated."""
    info = state["lead_info"]
    if not info.name or not info.email or not info.gender:
        return "Ask_lead"
    return "CurrentData"

def ask_for_missing_info(state: ChatState):
    """Figures out what is missing and asks the user for it."""
    print("--- Asking User for Info ---")
    info = state.get("lead_info") # Using .get() is safer in case the key doesn't exist

    with Session(engine) as checker:
         data_gathered = checker.exec(
             select(LeadDATA).where(LeadDATA.session_id == state.get("session_id"))
         ).first()

    # 1. Safely extract data from the database (fallback to None if it doesn't exist)
    gathered_name = data_gathered.name if data_gathered else None
    gathered_email = data_gathered.email if data_gathered else None
    gathered_gender = data_gathered.gender if data_gathered else None

    # 2. Safely extract data from the state info (fallback to None if it doesn't exist)
    info_name = info.name if info else None
    info_email = info.email if info else None
    info_gender = info.gender if info else None

    # 3. Combine them (prefer DB data, fallback to state info)
    name = gathered_name or info_name
    email = gathered_email or info_email
    gender = gathered_gender or info_gender

    # 4. Use if/elif so it only asks for ONE missing piece of info at a time
    if not name:
        msg = "Hi there! Welcome to our store. What is your name?"
    elif not email:
        msg = f"Thanks {name}! Could I get your email address to send your receipt?"
    elif not gender:
        msg = "Got it! Lastly, what is your gender so I can recommend the right apparel?"
    else:
        msg = "Thanks for your cooperation"

    merged_info = LeadState(name=name, email=email, gender=gender)
    return {"messages": [AIMessage(content=msg)], "lead_info": merged_info}

def SentimentAnalyser(state: ChatState):
     user_question = ""
     for msg in reversed(state["messages"]):
            if isinstance(msg, HumanMessage):
                user_question = msg.content
                break
     Analysis = llm.with_structured_output(InteractionEventExtract).invoke(
          [
               SystemMessage(
                    content=(
                    """You are the "Lead Scoring Classifier" for an e-commerce AI backend. 
                    Your ONLY goal is to analyze the User's Message and extract structured data for the lead scoring database.

                    You must output a VALID JSON object. Do not include markdown formatting (```json), explanations, or conversational filler.

                    ### 1. ANALYSIS RULES ###

                    **A. Interaction Type & Action Label**
                    Map the user's intent to ONE of the following pairs. Choose the most specific fit.

                    | User Intent | interaction_type | action_label |
                    | :--- | :--- | :--- |
                    | Explicitly adding to cart | transaction | add_to_cart |
                    | Initiating checkout | transaction | checkout_init |
                    | Asking about delivery, shipping, or returns | inquiry | ask_shipping |
                    | Asking for discounts, price, or comparing | inquiry | price_check |
                    | Asking specific details (size, material, color) | inquiry | product_question |
                    | Viewing/Searching for items generally | navigation | view_product |
                    | Complaining, support issues, angry | sentiment | complaint |
                    | General chat / Hello | navigation | general_chat |

                    **B. Sentiment Score (float)**
                    Analyze the emotional tone of the user's message:
                    * **-1.0 to -0.6**: Hostile, angry, threatening (e.g., "This is a scam", "I hate this").
                    * **-0.5 to -0.1**: Frustrated, disappointed, impatient.
                    * **0.0**: Neutral, factual, direct question.
                    * **0.1 to 0.5**: Polite, interested, pleased.
                    * **0.6 to 1.0**: Excited, eager, delighted (e.g., "I love this!", "Take my money").

                    **C. Urgency Detection (boolean)**
                    Set `true` ONLY if the user uses time-sensitive language indicating a need to buy NOW.
                    * Keywords: "ASAP", "Emergency", "Tonight", "Tomorrow", "Birthday present", "Need this by..."
                    * Otherwise, set `false`.

                    **D. Entity Extraction**
                    * `product_id`: If a specific product is mentioned/implied by context, extract its ID/Name. Else `null`.
                    * `cart_value`: If a specific dollar amount is discussed for purchase, extract as float. Else `0.0`.

                    ---

                    ### 2. OUTPUT SCHEMA ###

                    You must fill this JSON structure:

                    {
                    "interaction_type": "Literal['navigation', 'inquiry', 'transaction', 'sentiment']",
                    "action_label": "string",
                    "sentiment_score": float,
                    "urgency_detected": boolean,
                    "product_id": "string or null",
                    "cart_value": float
                    }

                    ---

                    ### 3. FEW-SHOT EXAMPLES ###

                    **User Input:** "Can you guarantee this arrives by Friday? I need it for a wedding."
                    **Output:**
                    {"interaction_type": "inquiry", "action_label": "ask_shipping", "sentiment_score": 0.2, "urgency_detected": true, "product_id": null, "cart_value": 0.0}

                    **User Input:** "This checkout page is broken! I've been trying for 10 minutes. Fix it."
                    **Output:**
                    {"interaction_type": "sentiment", "action_label": "complaint", "sentiment_score": -0.8, "urgency_detected": false, "product_id": null, "cart_value": 0.0}

                    **User Input:** "Oh wow, the blue Nike runners are perfect. Adding them now."
                    **Output:**
                    {"interaction_type": "transaction", "action_label": "add_to_cart", "sentiment_score": 0.9, "urgency_detected": false, "product_id": "blue nike runners", "cart_value": 0.0}"""
                    )
               ),
               HumanMessage(
                    content=(
                         user_question
                    )
               )
          ]
     )
     event = InteractionEvent(
          session_id=state["session_id"],
          **Analysis.model_dump(),
     )
     return {"InteractionEvent": event}

def SentimentRouter(state: ChatState):
    # Logic based on the state, returning STRINGS
    event = state.get("InteractionEvent")
    if event and event.sentiment_score < 0:
        return "NegativeUserControl"
    return "PositiveAnswer"

def CurrentStoringData(state: ChatState):
    lead_info = state.get("lead_info")
    session_id = state.get("session_id")

    if not lead_info:
        return {}

    if not lead_info.name and not lead_info.email and not lead_info.gender:
        return {}

    with Session(engine) as session:
        existing_data = session.exec(select(LeadDATA).where(LeadDATA.session_id == session_id)).first()

        if existing_data:
            if lead_info.name:
                existing_data.name = lead_info.name
            if lead_info.email:
                existing_data.email = lead_info.email
            if lead_info.gender:
                existing_data.gender = lead_info.gender
            session.add(existing_data)
        else:
            session.add(LeadDATA(
                session_id=session_id,
                name=lead_info.name,
                email=lead_info.email,
                gender=lead_info.gender,
            ))

        session.commit()

    if lead_info.name and lead_info.email and lead_info.gender:
        return {"messages": [AIMessage(content="Thanks for sharing your details!")]}

    return {}


def route_after_storing(state: ChatState) -> Literal["SentimentAnalyser", "end"]:
    """
    Runs after CurrentStoringData. Previously CurrentData always went straight
    to END, so the exact turn the user's info became complete — and any turn
    lead completeness wasn't correctly detected upstream — the user's real
    question got dropped and only the "thanks" message came back.
    """
    info = state.get("lead_info")
    if info and info.name and info.email and info.gender:
        return "SentimentAnalyser"
    return "end"

def Prev_data_Storing(state: ChatState):
          event = state.get("InteractionEvent")
          if not event:
              return {}
          with Session(engine) as session:
               data = InteractionData(
                    session_id= state["session_id"],
                    timestamp= str(event.timestamp),
                    interaction_type= event.interaction_type,
                    action_label= event.action_label,
                    sentiment_score= event.sentiment_score,
                    urgency_detected= event.urgency_detected,
                    product_id= event.product_id,
                    cart_value= event.cart_value
               )
               session.add(data)
               session.commit()
          return {}
     
def Input_guard_node(state: ChatState):
    if not _load_guards() or input_guard is None:
        return {}

    user_msg = state['messages'][-1].content
    
    try:
        # Attempt to validate
        input_guard.validate(user_msg)
    except Exception as e:
        # If the error is just a server timeout (504) or JSON error, let the message pass
        if "504" in str(e) or "Expecting value" in str(e):
            print(f"LOG: Guardrails server timeout, skipping check for: {user_msg}")
            return {}
            
        # If it's a real security error, block it
        print(f"SECURITY ALERT: Real block triggered: {e}")
        return {"messages": [AIMessage(content="I'm sorry, I can't process that specific request.")]}
     
    return {}
     
def output_guard_node(state: ChatState):
    last_message = state["messages"][-1].content

    if not _load_guards() or output_guard is None:
        return {}
    
    try:
        # 1. Run Guardrails AI (Toxicity/Competitors)
        output_guard.validate(last_message)
        
        # 2. Run Financial Check (Local)
        if not FinancialGuardrail.validate_discount(last_message):
            return {"messages": [AIMessage(content="I'm sorry, I can't offer a discount that high.")]}
        
        # 3. Run Privacy Redaction (Local)
        safe_text = PrivacyGuardrail.redact_pii(last_message)
        
        # If text was changed by redaction, update the message
        if safe_text != last_message:
            return {"messages": [AIMessage(content=safe_text)]}

    except Exception as e:
        print(f"Output Blocked: {e}")
        return {"messages": [AIMessage(content="I cannot provide that information as it violates my safety policies.")]}
    
    return {}


@tool
def handle_order(state: Annotated[ChatState, InjectedState]):
    """For answering questions about - order (buy, order, track, cancel, delivery)"""
    save_to_excel("orders.xlsx", {
        "order_message": state["messages"][-1].content
    })
    return "Your order request has been recorded 📦"

@tool
def bad_feedback(state: Annotated[ChatState, InjectedState]):
        """This tool have to be used whenever user query/question is a bad feedback (complaint on a product, issue on a product, problem on a product)
        \n- Don't use it when user query/question is a regular conversation or user query/question is not a feedback
        \n- Don't use it when user query/question does not contain the word 'product'"""
        user_review = ""
        for msg in reversed(state["messages"]):
            if isinstance(msg, HumanMessage):
                user_review = msg.content
                break
        with Session(engine) as conn:
            feedback_data = Feedbacks(
                  session_id= state["session_id"],
                  Review= user_review,
                  category= "bad"
             )
            conn.add(feedback_data)
            conn.commit()
        return "Thank you for the feedback, we'll try to fix this soon."

@tool
def good_feedback(state: Annotated[ChatState, InjectedState]):
        """This tool have to be used whenever user query/question is a good feedback (appreciation on a product, praise on a product, compliment on a product)
        \n- Don't use it when user query/question is a regular conversation or user query/question is not a feedback
        \n- Don't use it when user query/question does not contain the word 'product'."""
        user_review = ""
        for msg in reversed(state["messages"]):
            if isinstance(msg, HumanMessage):
                user_review = msg.content
                break
        with Session(engine) as conn:
            feedback_data = Feedbacks(
                  session_id= state["session_id"],
                  Review= user_review,
                  category= "good"
             )
            conn.add(feedback_data)
            conn.commit()
        return "Thank you for the feedback."

@tool
def rag_tool(query: str):
     """
     Retrieve relevant information from the pdf document.
     Use this tool when the user asks question on machine learning
     that might be answered from stored documents
     """
     result = qa.invoke(query)
     return f"Answer from document:\n{result}"

# =========================
# tool
# =========================
tools = [rag_tool, good_feedback,bad_feedback, handle_order]
llm_with_tools = llm.bind_tools(tools)

# =========================
# tool node
# =========================
tool_node = ToolNode(tools)


# =========================
# LANGGRAPH BUILD
# =========================
builder = StateGraph(ChatState)
builder.add_node("human_handoff", human_handoff)
builder.add_node("extract_lead", extract_info)
builder.add_node("Ask_lead", ask_for_missing_info)
builder.add_node("sentiment_analyser", SentimentAnalyser)
builder.add_node("InputGuard", Input_guard_node)
builder.add_node("PositiveAnswer", Positive_llm)
builder.add_node("NegativeUserControl", NegativeUserControl)
builder.add_node("tools", tool_node)
builder.add_node("CurrentData", CurrentStoringData)
builder.add_node("PrevData", Prev_data_Storing)
builder.add_node("OutputGuard", output_guard_node)

builder.add_conditional_edges(START, Bot_And_Lead_Status ,{
     "extract_lead": "extract_lead",
     "human_handoff": "human_handoff",
     "SentimentAnalyser": "sentiment_analyser"
})
builder.add_edge("human_handoff", END)
builder.add_conditional_edges("extract_lead", route_after_extraction,{
    "CurrentData": "CurrentData",
    "Ask_lead": "Ask_lead"
})
builder.add_conditional_edges("CurrentData", route_after_storing, {
    "SentimentAnalyser": "sentiment_analyser",
    "end": END,
})
builder.add_edge("Ask_lead", "CurrentData")
builder.add_edge("sentiment_analyser", "PrevData")
builder.add_edge("PrevData", "InputGuard")
builder.add_conditional_edges("InputGuard", SentimentRouter, {
     "PositiveAnswer": "PositiveAnswer",
     "NegativeUserControl": "NegativeUserControl"
})
builder.add_conditional_edges("PositiveAnswer", tools_condition,{
     "tools": "tools",
     END : "OutputGuard"
})
builder.add_conditional_edges("NegativeUserControl", tools_condition,{
     "tools": "tools",
     END : "OutputGuard"
})
builder.add_conditional_edges("tools", SentimentRouter, {
    "PositiveAnswer": "PositiveAnswer",
    "NegativeUserControl": "NegativeUserControl",
})
builder.add_edge("OutputGuard", END)
graph = builder.compile()

