import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from sqlmodel import Session, select, text
from database import engine, ChatMessage, LeadDATA, InteractionData, BotStatus, Feedbacks
from state_manager import set_takeover, is_bot_active

# ==========================================
# PREMIUM LIGHT SAAS DESIGN (WHITE & ROSE)
# ==========================================
st.set_page_config(page_title="AI Command Center", page_icon="💎", layout="wide")

st.markdown("""
    <style>
    .stApp { background-color: #FFFFFF !important; }
    .block-container { padding: 1rem 3rem !important; max-width: 98% !important; }
    
    /* Premium Sidebar */
    [data-testid="stSidebar"] {
        background-color: #F8FAFC !important;
        border-right: 1px solid #E2E8F0;
    }

    /* ASTONISHING KPI CARDS */
    .executive-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        padding: 1.5rem;
        border-radius: 12px;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05);
        border-top: 4px solid #E11D48;
    }
    .card-label { color: #64748B; font-size: 0.8rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; }
    .card-value { color: #0F172A; font-size: 2.2rem; font-weight: 800; }
    
    /* Typography */
    h1 { color: #0F172A !important; font-weight: 800 !important; letter-spacing: -0.02em !important; }
    h2 { color: #1E293B !important; font-weight: 700 !important; }

    /* Tables */
    .stDataFrame { border: 1px solid #E2E8F0 !important; border-radius: 10px !important; }
    </style>
""", unsafe_allow_html=True)

# Fixed SQL Helper (Handles Case Sensitivity)
def get_df(query):
    with Session(engine) as session:
        return pd.read_sql(text(query), session.bind)

# ==========================================
# SIDEBAR
# ==========================================
with st.sidebar:
    st.markdown("<h1 style='color:#E11D48 !important; font-size: 1.5rem !important;'>EXECUTIVE AI</h1>", unsafe_allow_html=True)
    st.write("---")
    menu = st.radio("DASHBOARD", ["🚀 Operations", "📈 Intelligence", "💬 Support Inbox", "📁 CRM Central"])
    st.write("---")
    st.caption("SYSTEM STATUS: NOMINAL ✅")

# ==========================================
# PAGE: OPERATIONS (The Command Center)
# ==========================================
if menu == "🚀 Operations":
    st.title("System Health & Live Ops")
    
    # 1. NEW FEATURE: Dynamic Revenue & Lead Snapshot
    with Session(engine) as session:
        total_leads = session.exec(LeadDATA).count()
        sessions = session.exec(ChatMessage.session_id).distinct().count()
        rev_list = session.exec(select(InteractionData.cart_value)).fetchall()
        total_rev = sum([v for v in rev_list if v])
        urgent_count = session.exec(InteractionData).filter(InteractionData.urgency_detected == True).count()

    k1, k2, k3, k4 = st.columns(4)
    with k1: st.markdown(f'<div class="executive-card"><div class="card-label">Total Revenue</div><div class="card-value">${total_rev:,.0f}</div></div>', unsafe_allow_html=True)
    with k2: st.markdown(f'<div class="executive-card"><div class="card-label">Converted Leads</div><div class="card-value">{total_leads}</div></div>', unsafe_allow_html=True)
    with k3: st.markdown(f'<div class="executive-card"><div class="card-label">Active Sessions</div><div class="card-value">{sessions}</div></div>', unsafe_allow_html=True)
    with k4: st.markdown(f'<div class="executive-card" style="border-top-color:#F59E0B;"><div class="card-label">Urgent Alerts</div><div class="card-value">{urgent_count}</div></div>', unsafe_allow_html=True)

    st.write("---")
    
    # 2. NEW FEATURE: Automated Intervention Queue
    st.subheader("🚨 Priority Intervention Queue")
    st.caption("AI-flagged sessions requiring immediate human attention based on sentiment or high cart value.")
    
    # Logic: Show sessions with negative sentiment OR high cart value
    queue_df = get_df("""
        SELECT session_id, action_label, sentiment_score, cart_value, urgency_detected 
        FROM interactiondata 
        WHERE urgency_detected = true OR sentiment_score < -0.3 OR cart_value > 50
        ORDER BY number DESC LIMIT 5
    """)
    if not queue_df.empty:
        st.dataframe(queue_df, use_container_width=True, hide_index=True)
    else:
        st.success("All conversations are currently stable.")

    # 3. NEW FEATURE: Feedback Sentiment Wall
    st.subheader("📣 Live Customer Voice")
    # FIX: Using double quotes for "Review" column
    feed_df = get_df('SELECT category, "Review" FROM feedbacks ORDER BY number DESC LIMIT 3')
    f_cols = st.columns(3)
    for i, (_, row) in enumerate(feed_df.iterrows()):
        with f_cols[i]:
            border_color = "#10B981" if row['category'] == 'good' else "#EF4444"
            st.markdown(f"""
                <div style="padding:15px; border-left:5px solid {border_color}; background:#F8FAFC; border-radius:8px;">
                    <strong style="color:{border_color}">{row['category'].upper()}</strong><br>
                    <small>{row['Review']}</small>
                </div>
            """, unsafe_allow_html=True)

# ==========================================
# PAGE: INTELLIGENCE (Advanced Data)
# ==========================================
elif menu == "📈 Intelligence":
    st.title("Market Intelligence")
    
    # 4. NEW FEATURE: Lead Temperature Grading
    st.subheader("🔥 Lead Temperature Grading")
    intel_df = get_df("""
        SELECT l.name, l.email, i.sentiment_score, i.cart_value, i.urgency_detected 
        FROM leaddata l 
        JOIN interactiondata i ON l.session_id = i.session_id
    """)
    
    if not intel_df.empty:
        def get_temp(row):
            if row['cart_value'] > 100 or row['urgency_detected']: return "🔥 Hot (Ready to Buy)"
            if row['sentiment_score'] > 0.4: return "☀️ Warm (Engaged)"
            return "❄️ Cold"
        
        intel_df['Grade'] = intel_df.apply(get_temp, axis=1)
        st.dataframe(intel_df, column_config={
            "cart_value": st.column_config.ProgressColumn("Buying Power", min_value=0, max_value=500, format="$%f"),
            "sentiment_score": st.column_config.NumberColumn("Mood", format="%.2f")
        }, use_container_width=True, hide_index=True)

    # 5. Visuals - Re-designed for high density
    st.write("---")
    g1, g2 = st.columns(2)
    with g1:
        st.subheader("Audience Split")
        gender_df = get_df("SELECT gender, count(*) as count FROM leaddata GROUP BY gender")
        fig = px.pie(gender_df, values='count', names='gender', hole=0.7, color_discrete_sequence=['#E11D48', '#FB7185', '#FFF1F2'])
        fig.update_layout(margin=dict(t=0, b=0, l=0, r=0), showlegend=False)
        st.plotly_chart(fig, use_container_width=True)
    with g2:
        st.subheader("Interaction Intent Trends")
        intent_df = get_df("SELECT action_label, count(*) as count FROM interactiondata GROUP BY action_label LIMIT 5")
        fig_bar = px.bar(intent_df, x='action_label', y='count', color_discrete_sequence=['#E11D48'])
        fig_bar.update_layout(xaxis_title=None, yaxis_title=None)
        st.plotly_chart(fig_bar, use_container_width=True)

# ==========================================
# PAGE: LIVE INBOX
# ==========================================
elif menu == "💬 Support Inbox":
    st.title("Communications Hub")
    
    with Session(engine) as session:
        sessions = session.exec(select(ChatMessage.session_id).distinct()).fetchall()
    
    if sessions:
        list_c, chat_c = st.columns([1, 3])
        with list_c:
            selected_id = st.radio("Recent Chats", sessions)
        
        with chat_c:
            # 6. NEW FEATURE: AI Takeover Toggle
            bot_active = is_bot_active(selected_id)
            status_color = "green" if bot_active else "red"
            st.markdown(f"**Current Mode:** <span style='color:{status_color}'>{'🤖 AI ACTIVE' if bot_active else '👤 HUMAN CONTROL'}</span>", unsafe_allow_html=True)
            
            if st.button("🔄 Toggle Human Takeover"):
                set_takeover(selected_id, bot_active)
                st.rerun()
            
            # Chat Container
            chat_box = st.container(height=500, border=True)
            with Session(engine) as session:
                msgs = session.exec(select(ChatMessage).where(ChatMessage.session_id == selected_id).order_by(ChatMessage.session_id)).fetchall()
                for m in msgs:
                    with chat_box.chat_message(m.role):
                        st.write(m.content)
            
            # 7. NEW FEATURE: Direct Reply
            if not bot_active:
                reply = st.chat_input("Write a manual message...")
                if reply:
                    with Session(engine) as session:
                        session.add(ChatMessage(session_id=selected_id, role="admin", content=reply))
                        session.commit()
                    st.rerun()

# ==========================================
# PAGE: CRM CENTRAL
# ==========================================
elif menu == "📁 CRM Central":
    st.title("Unified Lead Intelligence")
    
    # 8. NEW FEATURE: Multi-Table Join View
    crm_query = """
    SELECT l.name, l.email, i.interaction_type, i.action_label, i.cart_value, i.sentiment_score
    FROM leaddata l
    LEFT JOIN interactiondata i ON l.session_id = i.session_id
    """
    crm_df = get_df(crm_query)
    
    # 9. NEW FEATURE: Search Bar
    search = st.text_input("🔍 Search CRM (Name, Email, or Intent)")
    if search:
        crm_df = crm_df[crm_df.astype(str).apply(lambda x: x.str.contains(search, case=False)).any(axis=1)]
    
    st.dataframe(crm_df, use_container_width=True, hide_index=True)
    
    # 10. NEW FEATURE: Bulk Export
    csv = crm_df.to_csv(index=False).encode('utf-8')
    st.download_button("📥 Export CSV", data=csv, file_name="ai_crm_export.csv", mime="text/csv")