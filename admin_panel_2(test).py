import streamlit as st
import pandas as pd
import plotly.express as px
from sqlmodel import Session, select, text
import os

from database import engine, ChatMessage, LeadDATA, InteractionData, BotStatus, Feedbacks
from state_manager import set_takeover, is_bot_active

# ==========================================
# PAGE CONFIG
# ==========================================
st.set_page_config(page_title="AI Control Panel", page_icon="◆", layout="wide")

# ==========================================
# DESIGN TOKENS
# Palette:
#   --graphite    #1B2027  sidebar / console surfaces
#   --graphite-2  #262D37  sidebar hover / borders
#   --paper       #F6F7F9  main background
#   --card        #FFFFFF  card surfaces
#   --ink         #14181F  primary text
#   --ink-soft    #5B6472  secondary text
#   --teal        #0EA5A0  accent — live / active state
#   --amber       #D97706  accent — attention / human takeover
#   --line        #E4E7EC  hairline borders
# Type:
#   Display: Space Grotesk (headings — technical, not corporate-default)
#   Body:    Inter
#   Data:    JetBrains Mono (session ids, counts, timestamps)
# Signature: a console-style live session queue — monospace ids, a pulsing
# status dot for "AI responding", a solid dot for "Human mode" — read as an
# operations console rather than a marketing dashboard.
# ==========================================
st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');

    html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
    .stApp { background-color: #F6F7F9; }

    h1, h2, h3 {
        font-family: 'Space Grotesk', sans-serif;
        color: #14181F;
        font-weight: 600;
        letter-spacing: -0.01em;
    }

    /* ---- Sidebar: console surface ---- */
    section[data-testid="stSidebar"] {
        background-color: #1B2027;
        border-right: 1px solid #262D37;
    }
    section[data-testid="stSidebar"] * { color: #E7E9EC !important; }
    section[data-testid="stSidebar"] .stRadio label { font-size: 0.92rem; }
    section[data-testid="stSidebar"] hr { border-color: #262D37; }

    /* ---- Metric cards ---- */
    div[data-testid="stMetric"] {
        background-color: #FFFFFF;
        padding: 18px 20px;
        border-radius: 10px;
        border: 1px solid #E4E7EC;
        box-shadow: 0 1px 2px rgba(16,24,40,0.04);
    }
    div[data-testid="stMetricLabel"] {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.72rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #5B6472;
    }
    div[data-testid="stMetricValue"] { color: #14181F; }

    /* ---- Buttons ---- */
    .stButton > button {
        background-color: #14181F;
        color: #FFFFFF;
        border: none;
        border-radius: 8px;
        font-weight: 500;
        padding: 0.5rem 1.1rem;
    }
    .stButton > button:hover { background-color: #0EA5A0; color: #FFFFFF; }

    /* ---- Status pill ---- */
    .status-pill {
        display: inline-flex; align-items: center; gap: 7px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.78rem; font-weight: 500;
        padding: 5px 12px; border-radius: 999px;
    }
    .status-live   { background: #E6F7F6; color: #0B7A76; }
    .status-human  { background: #FDF1E4; color: #B45F06; }
    .status-dot {
        width: 7px; height: 7px; border-radius: 50%; display: inline-block;
    }
    .status-live .status-dot   { background: #0EA5A0; animation: pulse 1.8s ease-in-out infinite; }
    .status-human .status-dot  { background: #D97706; }
    @keyframes pulse {
        0%   { box-shadow: 0 0 0 0 rgba(14,165,160,0.45); }
        70%  { box-shadow: 0 0 0 6px rgba(14,165,160,0); }
        100% { box-shadow: 0 0 0 0 rgba(14,165,160,0); }
    }
    @media (prefers-reduced-motion: reduce) {
        .status-live .status-dot { animation: none; }
    }

    /* ---- Session list ---- */
    .session-id {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.85rem;
        color: #14181F;
    }

    /* ---- Chat container ---- */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        background-color: #FFFFFF;
        border-radius: 10px;
    }

    /* ---- Divider ---- */
    hr { border-color: #E4E7EC; }
    </style>
""", unsafe_allow_html=True)


def status_pill(is_human: bool) -> str:
    if is_human:
        return '<span class="status-pill status-human"><span class="status-dot"></span>Human mode</span>'
    return '<span class="status-pill status-live"><span class="status-dot"></span>AI responding</span>'


# ==========================================
# DB HELPERS
# ==========================================
def get_db_session():
    return Session(engine)


def fetch_data(query):
    with get_db_session() as db:
        return pd.read_sql(query, db.bind)


# ==========================================
# NAVIGATION
# ==========================================
st.sidebar.markdown(
    "<div style='font-family:Space Grotesk,sans-serif; font-size:1.15rem; "
    "font-weight:700; letter-spacing:-0.01em; padding:4px 0 2px 0;'>◆ Control Panel</div>"
    "<div style='font-family:JetBrains Mono,monospace; font-size:0.72rem; "
    "color:#8A93A3; padding-bottom:14px;'>AI AGENT OPERATIONS</div>",
    unsafe_allow_html=True,
)
page = st.sidebar.radio(
    "Navigate",
    ["Overview", "Analytics", "Inbox", "Lead Data"],
    label_visibility="collapsed",
)

st.sidebar.markdown("---")
st.sidebar.markdown(
    '<span class="status-pill status-live"><span class="status-dot"></span>System online</span>',
    unsafe_allow_html=True,
)

# ==========================================
# PAGE: OVERVIEW
# ==========================================
if page == "Overview":
    st.title("Overview")
    st.caption("A snapshot of your AI agent's current performance.")

    with get_db_session() as db:
        total_leads = db.query(LeadDATA).count()
        total_chats = db.query(ChatMessage.session_id).distinct().count()
        active_bots = db.query(BotStatus).filter(BotStatus.is_active == True).count()

    col1, col2, col3 = st.columns(3)
    col1.metric("Captured leads", total_leads)
    col2.metric("Unique conversations", total_chats)
    col3.metric("Agents active", active_bots)

    st.divider()
    st.subheader("Quick actions")
    if st.button("Open Inbox"):
        st.info("Select **Inbox** from the sidebar to view and respond to live conversations.")

# ==========================================
# PAGE: ANALYTICS
# ==========================================
elif page == "Analytics":
    st.title("Analytics")

    time_filter = st.selectbox("Time range", ["Today", "This month", "This year", "All time"])
    st.caption(
        "Time filtering will apply once message timestamps are added to the schema — "
        "currently showing all-time data regardless of selection."
    )

    with get_db_session() as db:
        total_messages = db.query(ChatMessage).count()
        good_feedbacks = db.query(Feedbacks).filter(Feedbacks.category == 'good').count()
        bad_feedbacks = db.query(Feedbacks).filter(Feedbacks.category == 'bad').count()

    c1, c2, c3 = st.columns(3)
    c1.metric("Total messages", total_messages)
    c2.metric("Positive feedback", good_feedbacks)
    c3.metric("Negative feedback", bad_feedbacks)

    st.divider()

    col_chart1, col_chart2 = st.columns(2)

    with col_chart1:
        st.subheader("Gender split")
        df_gender = fetch_data(select(LeadDATA.gender))
        if not df_gender.empty and df_gender['gender'].notna().any():
            fig_gender = px.pie(
                df_gender, names='gender',
                color_discrete_sequence=['#0EA5A0', '#1B2027', '#8A93A3'],
                hole=0.55,
            )
            fig_gender.update_layout(margin=dict(t=10, b=10, l=10, r=10))
            st.plotly_chart(fig_gender, use_container_width=True)
        else:
            st.info("Not enough gender data collected yet.")

    with col_chart2:
        st.subheader("Region split")
        st.caption("Placeholder data — connect a real region field to replace this.")
        dummy_residence = pd.DataFrame({"Region": ["North", "South", "East", "West"], "Count": [40, 25, 20, 15]})
        fig_res = px.bar(dummy_residence, x="Region", y="Count", color_discrete_sequence=['#0EA5A0'])
        fig_res.update_layout(margin=dict(t=10, b=10, l=10, r=10))
        st.plotly_chart(fig_res, use_container_width=True)

    st.subheader("Most engaged users")
    query_top_users = text("""
        SELECT session_id, COUNT(*) as message_count
        FROM chatmessage
        GROUP BY session_id
        ORDER BY message_count DESC LIMIT 5
    """)
    df_top = fetch_data(query_top_users)
    st.dataframe(df_top, use_container_width=True, hide_index=True)

# ==========================================
# PAGE: INBOX
# ==========================================
elif page == "Inbox":
    st.title("Inbox")
    st.caption("Live conversations and manual intervention.")

    with get_db_session() as db:
        sessions = db.exec(select(ChatMessage.session_id).distinct()).fetchall()

    if not sessions:
        st.info("No conversations recorded yet.")
    else:
        col_list, col_chat = st.columns([1, 2])

        with col_list:
            st.markdown("**Active sessions**")
            session_labels = {s: s[:8] for s in sessions}
            selected_session = st.radio(
                "Select a conversation",
                sessions,
                format_func=lambda s: session_labels[s],
                label_visibility="collapsed",
            )

        with col_chat:
            if selected_session:
                st.markdown(f"<span class='session-id'>{selected_session}</span>", unsafe_allow_html=True)

                bot_active = is_bot_active(selected_session)

                toggle_col, status_col = st.columns([3, 1])
                with toggle_col:
                    human_takeover = st.toggle(
                        "Human takeover — disable AI replies",
                        value=not bot_active,
                        key=f"takeover_{selected_session}",
                    )
                    if human_takeover == bot_active:  # state changed this render
                        set_takeover(selected_session, human_takeover)
                        st.rerun()

                with status_col:
                    st.markdown(status_pill(human_takeover), unsafe_allow_html=True)

                st.divider()

                chat_container = st.container(height=400)
                with get_db_session() as db:
                    history = db.exec(
                        select(ChatMessage)
                        .where(ChatMessage.session_id == selected_session)
                        .order_by(ChatMessage.id)  # was ordered by session_id — same value for
                    ).fetchall()               # every row in a session, so order was arbitrary

                with chat_container:
                    for msg in history:
                        role = "assistant" if msg.role in ("ai", "admin") else "user"
                        with st.chat_message(role):
                            if msg.role == "admin":
                                st.caption("Admin")
                            st.write(msg.content)

                if human_takeover:
                    admin_msg = st.chat_input("Type a message to send as the human agent…")
                    if admin_msg:
                        with get_db_session() as db:
                            db.add(ChatMessage(session_id=selected_session, role="admin", content=admin_msg))
                            db.commit()
                        st.rerun()
                else:
                    st.chat_input("Turn on human takeover to reply manually.", disabled=True)

# ==========================================
# PAGE: LEAD DATA
# ==========================================
elif page == "Lead Data":
    st.title("Lead data")
    st.caption("Merged view of customer profiles and their AI interactions.")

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
        def highlight_sentiment(val):
            if pd.isna(val):
                return ''
            try:
                if float(val) < 0:
                    return 'color: #B42318; font-weight: 600'
                elif float(val) > 0.5:
                    return 'color: #0B7A76; font-weight: 600'
            except Exception:
                pass
            return ''

        st.dataframe(
            df_merged.style.map(highlight_sentiment, subset=['sentiment_score']),
            use_container_width=True,
            hide_index=True,
        )

        csv = df_merged.to_csv(index=False).encode('utf-8')
        st.download_button("Download CSV", data=csv, file_name="lead_intelligence.csv", mime="text/csv")
