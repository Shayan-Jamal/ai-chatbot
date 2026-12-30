(function() {
    const API_URL = "http://127.0.0.1:8000"; // Update this for production
    const POLL_INTERVAL_MS = 3000;

    // 1. Inject Premium Styles
    const style = document.createElement('style');
    style.innerHTML = `
        #ai-widget-wrapper { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
        #chat-window { 
            display: none; position: fixed; bottom: 90px; right: 20px; 
            width: 350px; height: 500px; background: white; 
            border-radius: 15px; box-shadow: 0 10px 25px rgba(0,0,0,0.1); 
            flex-direction: column; overflow: hidden; border: 1px solid #eee; z-index: 1000;
        }
        #chat-header { background: #0F172A; color: white; padding: 15px; font-weight: bold; display: flex; justify-content: space-between; }
        #chat-messages { flex: 1; padding: 15px; overflow-y: auto; background: #f9fafb; display: flex; flex-direction: column; gap: 10px; }
        .msg { padding: 8px 12px; border-radius: 12px; max-width: 80%; font-size: 14px; }
        .msg.user { background: #E11D48; color: white; align-self: flex-end; }
        .msg.bot { background: white; border: 1px solid #e5e7eb; align-self: flex-start; }
        .msg.admin { background: #fef3c7; border: 1px solid #fde68a; align-self: flex-start; }
        #chat-input-area { padding: 10px; border-top: 1px solid #eee; display: flex; gap: 5px; }
        #userInput { flex: 1; padding: 8px; border: 1px solid #ddd; border-radius: 5px; outline: none; }
        #chat-bubble { 
            position: fixed; bottom: 20px; right: 20px; width: 60px; height: 60px; 
            background: #E11D48; border-radius: 50%; display: flex; align-items: center; 
            justify-content: center; cursor: pointer; box-shadow: 0 4px 10px rgba(0,0,0,0.2); z-index: 1000;
        }
    `;
    document.head.appendChild(style);

    // 2. Create HTML structure
    const wrapper = document.createElement("div");
    wrapper.id = "ai-widget-wrapper";
    wrapper.innerHTML = `
        <div id="chat-window">
            <div id="chat-header"><span>🛍️ AI Assistant</span><span id="close-chat" style="cursor:pointer">&times;</span></div>
            <div id="chat-messages"></div>
            <div id="chat-input-area">
                <input type="text" id="userInput" placeholder="Type a message...">
                <button id="sendBtn" style="background:#E11D48; color:white; border:none; padding:8px 15px; border-radius:5px; cursor:pointer">Send</button>
            </div>
        </div>
        <div id="chat-bubble"><svg width="30" height="30" viewBox="0 0 24 24" fill="white"><path d="M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2z"/></svg></div>
    `;
    document.body.appendChild(wrapper);

    // 3. Logic (No Global Namespace Pollution)
    const win = document.getElementById("chat-window");
    const bubble = document.getElementById("chat-bubble");
    const input = document.getElementById("userInput");
    const messages = document.getElementById("chat-messages");
    const sendBtn = document.getElementById("sendBtn");

    // State the widget needs to remember between events.
    // session_id lives in an httponly cookie, so JS can't read it from
    // document.cookie — instead we cache the value the server hands back
    // in every /chat JSON response, and reuse that for polling.
    let lastSeenId = 0;
    let cachedSessionId = null;
    let pollTimer = null;
    let pollInFlight = false; // prevents overlapping poll requests from double-rendering

    // Every message we've ever rendered, keyed by DB id. This is the actual
    // duplicate guard — relying on lastSeenId/timing alone isn't safe
    // because the direct /chat reply and the background poller can both see
    // the same row before either has recorded it as "already shown".
    const renderedIds = new Set();

    const getSessionIdHint = () => cachedSessionId || "";

    const renderMessageOnce = (id, content, cssClass) => {
        if (id != null) {
            if (renderedIds.has(id)) return;
            renderedIds.add(id);
            lastSeenId = Math.max(lastSeenId, id);
        }
        addMessage(content, cssClass);
    };

    const toggleChat = () => {
        const isOpening = win.style.display === "none" || win.style.display === "";
        win.style.display = isOpening ? "flex" : "none";
        if (isOpening) {
            input.focus();
            startPolling();
        } else {
            stopPolling();
        }
    };

    const addMessage = (text, type) => {
        const div = document.createElement("div");
        div.className = `msg ${type}`;
        div.innerText = text;
        messages.appendChild(div);
        messages.scrollTop = messages.scrollHeight;
    };

    const handleSend = async () => {
        const msg = input.value.trim();
        if (!msg) return;

        addMessage(msg, "user");
        input.value = "";

        try {
            const response = await fetch(`${API_URL}/chat`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                credentials: "include",
                body: JSON.stringify({ user_message: msg }),
            });

            if (!response.ok) {
                if (response.status === 429) {
                    addMessage("I'm getting a lot of requests right now — please try again in a few minutes.", "bot");
                } else {
                    addMessage("Something went wrong. Please try again.", "bot");
                }
                return;
            }

            const data = await response.json();

            // Remember the session_id so polling can use it too.
            cachedSessionId = data.session_id;

            // Mark our own outgoing message id as seen (already shown
            // locally, above) so the poller never re-renders it.
            if (data.user_message_id) renderedIds.add(data.user_message_id);
            if (data.user_message_id) lastSeenId = Math.max(lastSeenId, data.user_message_id);

            if (data.reply) renderMessageOnce(data.reply_id, data.reply, "bot");
            // If data.reply is null, an admin has taken over — nothing to
            // show yet; the poller will pick up their reply shortly.
        } catch (e) {
            addMessage("Connection error. Is the server running?", "bot");
        }
    };

    const pollForNewMessages = async () => {
        const sessionId = getSessionIdHint();
        if (!sessionId) return; // no session yet — nothing to poll for
        if (pollInFlight) return; // a previous poll hasn't finished yet — skip this tick
        pollInFlight = true;

        try {
            const response = await fetch(
                `${API_URL}/messages/${encodeURIComponent(sessionId)}?since_id=${lastSeenId}`,
                { credentials: "include" }
            );
            if (!response.ok) return;

            const rows = await response.json();
            for (const row of rows) {
                if (row.role === "admin") {
                    renderMessageOnce(row.id, row.content, "admin");
                } else if (row.role === "ai") {
                    renderMessageOnce(row.id, row.content, "bot");
                } else {
                    // role === "user": not displayed (already shown locally
                    // when sent), but still mark seen so since_id advances.
                    if (row.id != null) {
                        renderedIds.add(row.id);
                        lastSeenId = Math.max(lastSeenId, row.id);
                    }
                }
            }
        } catch (e) {
            // Silent fail — the next poll tick will retry.
        } finally {
            pollInFlight = false;
        }
    };

    const startPolling = () => {
        if (pollTimer) return;
        pollTimer = setInterval(pollForNewMessages, POLL_INTERVAL_MS);
    };

    const stopPolling = () => {
        if (pollTimer) {
            clearInterval(pollTimer);
            pollTimer = null;
        }
    };

    bubble.addEventListener("click", toggleChat);
    document.getElementById("close-chat").addEventListener("click", toggleChat);
    sendBtn.addEventListener("click", handleSend);
    input.addEventListener("keypress", (e) => { if (e.key === "Enter") handleSend(); });
})();