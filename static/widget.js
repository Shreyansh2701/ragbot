/**
 * GlobalChatbot — Embeddable Chat Widget (Modern Orange Theme)
 * 
 * Drop this single <script> tag on any website to add the chatbot:
 *   <script src="https://YOUR_DOMAIN/widget.js" data-api-key="YOUR_KEY"></script>
 */
(function () {
  "use strict";

  // --- Configuration ---
  const scriptTag = document.currentScript;
  const API_URL = scriptTag?.getAttribute("data-api-url") || (scriptTag?.src ? new URL(scriptTag.src).origin : "") || "";
  const API_KEY = scriptTag?.getAttribute("data-api-key") || "";
  const POSITION = scriptTag?.getAttribute("data-position") || "bottom-right";
  const TITLE = scriptTag?.getAttribute("data-title") || "Chat with us";
  const THEME = scriptTag?.getAttribute("data-theme-color") || "#FF6A00";

  // --- Modern Orange Styles ---
  const STYLES = `
    #gcb-widget-container * {
      box-sizing: border-box;
      margin: 0;
      padding: 0;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    #gcb-widget-container {
      position: fixed;
      ${POSITION === "bottom-left" ? "left: 24px" : "right: 24px"};
      bottom: 24px;
      z-index: 9999999;
    }
    
    #gcb-toggle-btn {
      width: 62px;
      height: 62px;
      border-radius: 50%;
      border: none;
      cursor: pointer;
      background: linear-gradient(135deg, #FF6A00 0%, #FF8533 50%, #FF5100 100%);
      color: white;
      box-shadow: 0 8px 24px rgba(255, 106, 0, 0.38), 0 2px 6px rgba(0,0,0,0.08);
      transition: all 0.25s cubic-bezier(0.34, 1.56, 0.64, 1);
      display: flex;
      align-items: center;
      justify-content: center;
    }
    #gcb-toggle-btn:hover {
      transform: scale(1.08) translateY(-2px);
      box-shadow: 0 12px 28px rgba(255, 106, 0, 0.48), 0 4px 8px rgba(0,0,0,0.1);
    }
    #gcb-toggle-btn svg {
      width: 28px;
      height: 28px;
      fill: white;
      transition: transform 0.2s;
    }
    
    #gcb-chat-window {
      display: none;
      position: absolute;
      bottom: 76px;
      ${POSITION === "bottom-left" ? "left: 0" : "right: 0"};
      width: 390px;
      max-width: calc(100vw - 32px);
      height: 560px;
      max-height: calc(100vh - 120px);
      border-radius: 22px;
      overflow: hidden;
      box-shadow: 0 20px 48px -8px rgba(0,0,0,0.18), 0 0 0 1px rgba(255,106,0,0.08);
      background: #FFFFFF;
      flex-direction: column;
      animation: gcb-slide-up 0.3s cubic-bezier(0.16, 1, 0.3, 1);
    }
    #gcb-chat-window.open {
      display: flex;
    }
    
    @keyframes gcb-slide-up {
      from { opacity: 0; transform: translateY(16px) scale(0.96); }
      to { opacity: 1; transform: translateY(0) scale(1); }
    }
    
    #gcb-header {
      background: linear-gradient(135deg, #FF6A00 0%, #FF5100 100%);
      color: white;
      padding: 16px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      box-shadow: 0 2px 10px rgba(255, 106, 0, 0.2);
    }
    .gcb-header-info {
      display: flex;
      align-items: center;
      gap: 12px;
    }

    .gcb-header-title {
      font-size: 16px;
      font-weight: 700;
      letter-spacing: -0.2px;
      line-height: 1.2;
    }
    .gcb-header-status {
      font-size: 12px;
      opacity: 0.92;
      display: flex;
      align-items: center;
      gap: 6px;
      margin-top: 2px;
    }
    
    #gcb-close-btn {
      background: rgba(255, 255, 255, 0.18);
      border: none;
      color: white;
      width: 32px;
      height: 32px;
      border-radius: 50%;
      font-size: 15px;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: background 0.2s, transform 0.15s;
    }
    #gcb-close-btn:hover {
      background: rgba(255, 255, 255, 0.32);
      transform: scale(1.05);
    }
    
    #gcb-messages {
      flex: 1;
      overflow-y: auto;
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 14px;
      background: #FDFBF9;
      scroll-behavior: smooth;
    }
    
    #gcb-messages::-webkit-scrollbar {
      width: 6px;
    }
    #gcb-messages::-webkit-scrollbar-thumb {
      background: #E5E7EB;
      border-radius: 10px;
    }
    
    .gcb-msg-row {
      display: flex;
      gap: 10px;
      max-width: 86%;
    }
    .gcb-msg-row.user {
      align-self: flex-end;
      flex-direction: row-reverse;
    }
    .gcb-msg-row.bot {
      align-self: flex-start;
    }
    
    .gcb-avatar-small {
      width: 40px;
      height: 40px;
      border-radius: 50%;
      background: #FFEAD9;
      color: #FF6A00;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 14px;
      flex-shrink: 0;
      margin-top: 4px;
    }
    
    .gcb-msg {
      padding: 12px 16px;
      font-size: 14.5px;
      line-height: 1.55;
      word-break: break-word;
    }
    .gcb-msg.user {
      padding: 8px 14px !important;
      background: linear-gradient(135deg, #FF6A00 0%, #FF5100 100%);
      color: #FFFFFF;
      border-radius: 18px 18px 4px 18px;
      box-shadow: 0 4px 12px rgba(255, 106, 0, 0.22);
      font-weight: 500;
    }
    .gcb-msg.bot  {
      padding: 8px 14px !important;
      background: #FFFFFF;
      color: #1F2937;
      border: 1px solid #F2ECE4;
      border-radius: 18px 18px 18px 4px;
      box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
    }
    
    .gcb-typing {
      align-self: flex-start;
      padding: 10px !important;
      background: #FFFFFF;
      border: 1px solid #F2ECE4;
      border-radius: 18px 18px 18px 4px;
      box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
      display: inline-flex;
      align-items: center;
      gap: 5px;
    }
    .gcb-typing span {
      display: inline-block;
      width: 7px;
      height: 7px;
      background: #FF8533;
      border-radius: 50%;
      animation: gcb-bounce 1.3s infinite ease-in-out both;
    }
    .gcb-typing span:nth-child(1) { animation-delay: -0.32s; }
    .gcb-typing span:nth-child(2) { animation-delay: -0.16s; }
    @keyframes gcb-bounce {
      0%, 80%, 100% { transform: scale(0.4); opacity: 0.4; }
      40% { transform: scale(1); opacity: 1; }
    }
    
    #gcb-input-area {
      display: flex;
      align-items: center;
      padding: 12px 16px;
      border-top: 1px solid #F2ECE4;
      background: #FFFFFF;
      gap: 10px;
    }
    #gcb-input {
      flex: 1;
      border: 1.5px solid #E5E7EB;
      border-radius: 22px;
      padding: 11px 16px;
      font-size: 14.5px;
      outline: none;
      resize: none;
      min-height: 44px;
      max-height: 90px;
      font-family: inherit;
      color: #1F2937;
      background: #FDFBF9;
      transition: border-color 0.2s, box-shadow 0.2s;
    }
    #gcb-input:focus {
      border-color: #FF6A00;
      box-shadow: 0 0 0 3px rgba(255, 106, 0, 0.14);
      background: #FFFFFF;
    }
    #gcb-input::placeholder {
      color: #9CA3AF;
    }
    
    #gcb-send-btn {
      width: 44px;
      height: 44px;
      border-radius: 50%;
      border: none;
      background: linear-gradient(135deg, #FF6A00 0%, #FF5100 100%);
      color: white;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      box-shadow: 0 4px 12px rgba(255, 106, 0, 0.28);
      transition: transform 0.15s, opacity 0.2s, box-shadow 0.2s;
    }
    #gcb-send-btn:hover:not(:disabled) {
      transform: scale(1.06);
      box-shadow: 0 6px 16px rgba(255, 106, 0, 0.38);
    }
    #gcb-send-btn:active:not(:disabled) {
      transform: scale(0.96);
    }
    #gcb-send-btn:disabled {
      opacity: 0.45;
      cursor: not-allowed;
      box-shadow: none;
    }
    #gcb-send-btn svg {
      width: 18px;
      height: 18px;
      fill: white;
      margin-left: 2px;
    }
  `;

  // --- Build DOM ---
  const container = document.createElement("div");
  container.id = "gcb-widget-container";

  container.innerHTML = `
    <style>${STYLES}</style>
    <div id="gcb-chat-window">
      <div id="gcb-header">
        <div class="gcb-header-info">
          <div>
            <div class="gcb-header-title">${TITLE}</div>
          </div>
        </div>
        <button id="gcb-close-btn" aria-label="Close">✕</button>
      </div>
      <div id="gcb-messages">
        <div class="gcb-msg-row bot">
          <div class="gcb-avatar-small">🤖</div>
          <div class="gcb-msg bot">Hello! How can I help you today?</div>
        </div>
      </div>
      <div id="gcb-input-area">
        <textarea id="gcb-input" placeholder="Type a message..." rows="1"></textarea>
        <button id="gcb-send-btn" aria-label="Send">
          <svg viewBox="0 0 24 24"><path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"/></svg>
        </button>
      </div>
    </div>
    <button id="gcb-toggle-btn" aria-label="Open chat">
      <svg viewBox="0 0 24 24"><path d="M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm0 14H6l-2 2V4h16v12z"/></svg>
    </button>
  `;

  document.body.appendChild(container);

  // --- References ---
  const chatWindow = document.getElementById("gcb-chat-window");
  const toggleBtn = document.getElementById("gcb-toggle-btn");
  const closeBtn = document.getElementById("gcb-close-btn");
  const messagesDiv = document.getElementById("gcb-messages");
  const inputEl = document.getElementById("gcb-input");
  const sendBtn = document.getElementById("gcb-send-btn");

  // --- Toggle chat ---
  toggleBtn.addEventListener("click", () => {
    chatWindow.classList.toggle("open");
    if (chatWindow.classList.contains("open")) {
      inputEl.focus();
      scrollToBottom();
    }
  });
  closeBtn.addEventListener("click", () => chatWindow.classList.remove("open"));

  // --- Send message ---
  async function sendMessage() {
    const query = inputEl.value.trim();
    if (!query) return;

    addMessage(query, "user");
    inputEl.value = "";
    sendBtn.disabled = true;

    // Show typing indicator
    const typing = document.createElement("div");
    typing.className = "gcb-msg-row bot";
    typing.id = "gcb-current-typing";
    typing.innerHTML = `
      <div class="gcb-avatar-small">🤖</div>
      <div class="gcb-typing"><span></span><span></span><span></span></div>
    `;
    messagesDiv.appendChild(typing);
    scrollToBottom();

    try {
      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": API_KEY,
        },
        body: JSON.stringify({ query }),
      });

      const typingEl = document.getElementById("gcb-current-typing");
      if (typingEl) typingEl.remove();

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }

      const data = await res.json();
      addMessage(data.answer, "bot");
    } catch (err) {
      const typingEl = document.getElementById("gcb-current-typing");
      if (typingEl) typingEl.remove();
      addMessage(`⚠️ ${err.message}`, "bot");
    }

    sendBtn.disabled = false;
    inputEl.focus();
  }

  function addMessage(content, role) {
    const row = document.createElement("div");
    row.className = `gcb-msg-row ${role}`;
    
    if (role === "bot") {
      row.innerHTML = `
        <div class="gcb-avatar-small">🤖</div>
        <div class="gcb-msg bot"></div>
      `;
      row.querySelector(".gcb-msg").textContent = content;
    } else {
      row.innerHTML = `<div class="gcb-msg user"></div>`;
      row.querySelector(".gcb-msg").textContent = content;
    }

    messagesDiv.appendChild(row);
    scrollToBottom();
  }

  function scrollToBottom() {
    messagesDiv.scrollTop = messagesDiv.scrollHeight;
  }

  sendBtn.addEventListener("click", sendMessage);
  inputEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });
})();
