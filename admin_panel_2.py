import streamlit as st
import pandas as pd
import plotly.express as px
from sqlmodel import Session, select, text
from datetime import datetime, timedelta
import os

# Import your existing DB and models
from database import engine, ChatMessage, LeadDATA, InteractionData, BotStatus, Feedbacks
from state_manager import set_takeover, is_bot_active

# ==========================================
# PAGE CONFIG & THEME (White & Gradient Red)
# ==========================================
st.set_page_config(page_title="AI Control Panel", page_icon="🎛️", layout="wide")

st.markdown("""
    <style>
    /* Professional White and Red Gradient Theme */
    .stApp {
        background-color: #FAFAFA;
    }
    .css-1d391kg {  /* Sidebar */
        background: linear-gradient(180deg, #ffffff 0%, #fff1f1 100%);
        border-right: 2px solid #ffeaea;
    }
    h1, h2, h3 {
        color: #b91c1c; /* Deep Red */
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
    }
    .stMetric {
        background-color: white;
        padding: 15px;
        border-radius: 10px;
        box-shadow: 0 4px 6px rgba(0,0,0,0.05);
        border-top: 4px solid #ef4444;
    }
    .chat-container {
        border-radius: 10px;
        padding: 10px;
        background-color: white;
        box-shadow: 0 4px 6px rgba(0,0,0,0.05);
    }
    </style>
""", unsafe_allow_html=True)

# ==========================================
# DATABASE HELPER FUNCTIONS
# ==========================================
def get_db_session():
    return Session(engine)

def fetch_data(query):
    with get_db_session() as db:
        return pd.read_sql(query, db.bind)

# ==========================================
# NAVIGATION
# ==========================================
st.sidebar.image("https://cdn-icons-png.flaticon.com/512/4712/4712139.png", width=80) # Placeholder Logo
st.sidebar.title("Admin Menu")
page = st.sidebar.radio("Navigate", ["🏠 Home", "📊 Dashboard", "💬 Inbox", "📁 Lead & Interaction Data"])

st.sidebar.markdown("---")
st.sidebar.info("System Status: **Online** 🟢")

# ==========================================
# PAGE: HOME
# ==========================================
if page == "🏠 Home":
    st.title("Welcome to the Control Panel")
    st.markdown("Here is a quick overview of your AI Agent's performance.")
    
    with get_db_session() as db:
        total_leads = db.query(LeadDATA).count()
        total_chats = db.query(ChatMessage.session_id).distinct().count()
        active_bots = db.query(BotStatus).filter(BotStatus.is_active == True).count()
        
    col1, col2, col3 = st.columns(3)
    col1.metric("Total Captured Leads", total_leads, "+ Recent")
    col2.metric("Total Unique Chats", total_chats)
    col3.metric("AI Agents Active", active_bots)
    
    st.divider()
# FIND THIS PART IN YOUR admin_panel.py:
    st.markdown("### Quick Actions")
    if st.button("Go to Inbox to monitor ongoing chats ➔"):
        st.info("Please select '💬 Inbox' from the sidebar menu on the left to start chatting!")

# ==========================================
# PAGE: DASHBOARD
# ==========================================
elif page == "📊 Dashboard":
    st.title("Analytics Dashboard")
    
    # Time Filter
    time_filter = st.selectbox("Filter Data By Time", ["Today", "This Month", "This Year", "All Time"])
    
    # Date logic (Assuming you add timestamps to ChatMessage later, currently using full DB for demo)
    # KPIs
    with get_db_session() as db:
        total_messages = db.query(ChatMessage).count()
        # Fallback to Excel if Feedbacks table is empty, but querying DB for best practice
        good_feedbacks = db.query(Feedbacks).filter(Feedbacks.category == 'good').count()
        bad_feedbacks = db.query(Feedbacks).filter(Feedbacks.category == 'bad').count()
        
    c1, c2, c3 = st.columns(3)
    c1.metric("Total Chat Messages", total_messages)
    c2.metric("Good Feedbacks", good_feedbacks)
    c3.metric("Bad Feedbacks", bad_feedbacks)
    
    st.divider()
    
    # Visuals
    col_chart1, col_chart2 = st.columns(2)
    
    with col_chart1:
        st.subheader("Gender Division")
        df_gender = fetch_data(select(LeadDATA.gender))
        if not df_gender.empty and df_gender['gender'].notna().any():
            fig_gender = px.pie(df_gender, names='gender', color_discrete_sequence=['#ef4444', '#fca5a5', '#7f1d1d'])
            st.plotly_chart(fig_gender, use_container_width=True)
        else:
            st.info("Not enough gender data collected yet.")
            
    with col_chart2:
        st.subheader("Residence Division (Coming Soon Inshallah)")
        # Dummy data for demonstration as requested
        dummy_residence = pd.DataFrame({"Region": ["North", "South", "East", "West"], "Count": [40, 25, 20, 15]})
        fig_res = px.bar(dummy_residence, x="Region", y="Count", color_discrete_sequence=['#ef4444'])
        st.plotly_chart(fig_res, use_container_width=True)

    # Top Users Table
    st.subheader("Top Engaged Users")
    query_top_users = text("""
        SELECT session_id, COUNT(*) as message_count 
        FROM chatmessage 
        GROUP BY session_id 
        ORDER BY message_count DESC LIMIT 5
    """)
    df_top = fetch_data(query_top_users)
    st.dataframe(df_top, use_container_width=True, hide_index=True)

# ==========================================
# PAGE: INBOX (CHATS + INTERVENTION)
# ==========================================
elif page == "💬 Inbox":
    st.title("Live Inbox & Intervention")
    
    with get_db_session() as db:
        # Get all unique sessions
        sessions = db.exec(select(ChatMessage.session_id).distinct()).fetchall()
    
    if not sessions:
        st.info("No chats recorded yet.")
    else:
        col_list, col_chat = st.columns([1, 2])
        
        with col_list:
            st.subheader("Active Sessions")
            selected_session = st.radio("Select a user to view:", sessions)
            
        with col_chat:
            if selected_session:
                st.subheader(f"Chat: `{selected_session[:8]}...`")
                
                # --- BOT TOGGLE (Admin Takeover) ---
                bot_active = is_bot_active(selected_session)
                
                toggle_col, status_col = st.columns([3, 1])
                with toggle_col:
                    # If admin takeover is ON, bot is OFF.
                    human_takeover = st.toggle("Human Takeover (Disable AI)", value=not bot_active)
                    if human_takeover == bot_active: # If state changed
                        set_takeover(selected_session, human_takeover)
                        st.rerun()
                        
                with status_col:
                    if not human_takeover:
                        st.success("🤖 AI Responding")
                    else:
                        st.warning("🧑‍💻 Human Mode")
                
                st.divider()
                
                # --- CHAT HISTORY ---
                chat_container = st.container(height=400)
                with get_db_session() as db:
                    history = db.exec(select(ChatMessage).where(ChatMessage.session_id == selected_session).order_by(ChatMessage.session_id)).fetchall()
                    
                with chat_container:
                    for msg in history:
                        with st.chat_message(msg.role):
                            st.write(msg.content)
                            
                # --- ADMIN REPLY INPUT ---
                if human_takeover:
                    admin_msg = st.chat_input("Type your message here to intervene...")
                    if admin_msg:
                        with get_db_session() as db:
                            # Save admin message
                            db.add(ChatMessage(session_id=selected_session, role="admin", content=admin_msg))
                            db.commit()
                        st.rerun()
                else:
                    st.chat_input("Turn on 'Human Takeover' to reply.", disabled=True)

# ==========================================
# PAGE: LEAD & INTERACTION DATA
# ==========================================
elif page == "📁 Lead & Interaction Data":
    st.title("Lead Intelligence")
    st.markdown("Merged view of customer profiles and their AI interactions.")
    
    # Custom SQL Query joining Leads and Interactions
    merged_query = text("""
        SELECT 
            l.session_id,
            l.name, 
            l.email, 
            l.gender,
            i.interaction_type,
            i.action_label,
            i.sentiment_score,
            i.urgency_detected,
            i.product_id
        FROM leaddata l
        LEFT JOIN interactiondata i ON l.session_id = i.session_id
        ORDER BY l.session_id DESC
    """)
    
    df_merged = fetch_data(merged_query)
    
    if df_merged.empty:
        st.info("No lead data gathered yet.")
    else:
        # Style the dataframe: highlight negative sentiment
        def highlight_sentiment(val):
            if pd.isna(val): return ''
            try:
                if float(val) < 0: return 'color: red; font-weight: bold'
                elif float(val) > 0.5: return 'color: green'
            except:
                pass
            return ''

        st.dataframe(
            df_merged.style.map(highlight_sentiment, subset=['sentiment_score']),
            use_container_width=True,
            hide_index=True
        )
        
        # Export option
        csv = df_merged.to_csv(index=False).encode('utf-8')
        st.download_button("Download CSV", data=csv, file_name="lead_intelligence.csv", mime="text/csv")