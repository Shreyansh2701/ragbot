/**
 * GlobalChatbot — Embeddable Chat Widget (Shadow DOM Encapsulated)
 *
 * Single <script> tag integration using a chat-only public widget key:
 *   <script
 *     src="https://YOUR_DOMAIN/widget.js"
 *     data-api-url="https://YOUR_DOMAIN"
 *     data-api-key="wk_YOUR_WIDGET_KEY"
 *     data-title="Chat Assistant"
 *   ></script>
 *
 * Security & Encapsulation:
 *  - Fully rendered inside a Shadow DOM: immune to host CSS bleeding and protects host page styles.
 *  - Uses textContent exclusively for all text rendering (zero innerHTML/XSS).
 *  - Reads chat-only key from data-api-key / data-widget-key.
 */
(function () {
  "use strict";

  // --- Configuration ---
  const scriptTag = document.currentScript;
  const API_URL = (
    scriptTag?.getAttribute("data-api-url") ||
    (scriptTag?.src ? new URL(scriptTag.src).origin : "") ||
    ""
  ).replace(/\/+$/, "");

  // Public, chat-only widget key (prefixed with wk_)
  const WIDGET_KEY =
    scriptTag?.getAttribute("data-api-key") ||
    scriptTag?.getAttribute("data-widget-key") ||
    "";

  const POSITION = scriptTag?.getAttribute("data-position") || "bottom-right";
  const TITLE = scriptTag?.getAttribute("data-title") || "Chat with us";

  // --- Shadow DOM Styles ---
  const STYLES = `
    :host {
      all: initial;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    *, *::before, *::after {
      box-sizing: border-box;
      margin: 0;
      padding: 0;
      font-family: inherit;
    }
    #gcb-widget-container {
      position: fixed;
      ${POSITION === "bottom-left" ? "left: 24px;" : "right: 24px;"}
      bottom: 24px;
      z-index: 2147483647;
    }
    #gcb-toggle-btn {
      width: 60px;
      height: 60px;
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
      width: 26px;
      height: 26px;
      fill: white;
      transition: transform 0.2s;
    }
    #gcb-chat-window {
      display: none;
      position: absolute;
      bottom: 74px;
      ${POSITION === "bottom-left" ? "left: 0;" : "right: 0;"}
      width: 380px;
      max-width: calc(100vw - 32px);
      height: 540px;
      max-height: calc(100vh - 120px);
      border-radius: 20px;
      overflow: hidden;
      box-shadow: 0 20px 48px -8px rgba(0,0,0,0.18), 0 0 0 1px rgba(255,106,0,0.1);
      background: #FFFFFF;
      flex-direction: column;
      animation: gcb-slide-up 0.28s cubic-bezier(0.16, 1, 0.3, 1);
    }
    #gcb-chat-window.open {
      display: flex;
    }
    @keyframes gcb-slide-up {
      from { opacity: 0; transform: translateY(14px) scale(0.97); }
      to { opacity: 1; transform: translateY(0) scale(1); }
    }
    #gcb-header {
      background: linear-gradient(135deg, #FF6A00 0%, #FF5100 100%);
      color: white;
      padding: 14px 18px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      box-shadow: 0 2px 10px rgba(255, 106, 0, 0.2);
    }
    .gcb-header-title {
      font-size: 15px;
      font-weight: 700;
      letter-spacing: -0.2px;
    }
    .gcb-header-status {
      font-size: 11px;
      opacity: 0.9;
      display: flex;
      align-items: center;
      gap: 5px;
      margin-top: 2px;
    }
    .gcb-dot {
      width: 6px;
      height: 6px;
      background: #4ADE80;
      border-radius: 50%;
    }
    #gcb-close-btn {
      background: rgba(255, 255, 255, 0.2);
      border: none;
      color: white;
      width: 30px;
      height: 30px;
      border-radius: 50%;
      font-size: 14px;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: background 0.2s;
    }
    #gcb-close-btn:hover {
      background: rgba(255, 255, 255, 0.35);
    }
    #gcb-messages {
      flex: 1;
      overflow-y: auto;
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
      background: #FDFBF9;
      scroll-behavior: smooth;
    }
    .gcb-msg-row {
      display: flex;
      gap: 8px;
      max-width: 86%;
    }
    .gcb-msg-row.user {
      align-self: flex-end;
      flex-direction: row-reverse;
    }
    .gcb-msg-row.bot {
      align-self: flex-start;
    }
    .gcb-avatar {
      width: 32px;
      height: 32px;
      border-radius: 50%;
      background: #FFEAD9;
      color: #FF6A00;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 13px;
      flex-shrink: 0;
      margin-top: 2px;
    }
    .gcb-msg {
      padding: 9px 14px;
      font-size: 14px;
      line-height: 1.5;
      word-break: break-word;
    }
    .gcb-msg.user {
      background: linear-gradient(135deg, #FF6A00 0%, #FF5100 100%);
      color: #FFFFFF;
      border-radius: 16px 16px 2px 16px;
      box-shadow: 0 3px 10px rgba(255, 106, 0, 0.2);
    }
    .gcb-msg.bot {
      background: #FFFFFF;
      color: #1F2937;
      border: 1px solid #F2ECE4;
      border-radius: 16px 16px 16px 2px;
      box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
    }
    .gcb-msg.system {
      align-self: center;
      background: #FFF7ED;
      color: #C2410C;
      border: 1px dashed #FDBA74;
      border-radius: 12px;
      font-size: 12px;
      padding: 6px 12px;
      text-align: center;
    }
    .gcb-typing {
      align-self: flex-start;
      padding: 10px 14px;
      background: #FFFFFF;
      border: 1px solid #F2ECE4;
      border-radius: 16px 16px 16px 2px;
      box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
      display: inline-flex;
      align-items: center;
      gap: 4px;
    }
    .gcb-typing span {
      display: inline-block;
      width: 6px;
      height: 6px;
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
      padding: 12px 14px;
      border-top: 1px solid #F2ECE4;
      background: #FFFFFF;
      gap: 8px;
    }
    #gcb-input {
      flex: 1;
      border: 1.5px solid #E5E7EB;
      border-radius: 20px;
      padding: 9px 14px;
      font-size: 14px;
      outline: none;
      resize: none;
      min-height: 40px;
      max-height: 80px;
      color: #1F2937;
      background: #FDFBF9;
      transition: border-color 0.2s;
    }
    #gcb-input:focus {
      border-color: #FF6A00;
      background: #FFFFFF;
    }
    #gcb-send-btn {
      width: 40px;
      height: 40px;
      border-radius: 50%;
      border: none;
      background: linear-gradient(135deg, #FF6A00 0%, #FF5100 100%);
      color: white;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      box-shadow: 0 3px 10px rgba(255, 106, 0, 0.25);
      transition: transform 0.15s, opacity 0.2s;
    }
    #gcb-send-btn:hover:not(:disabled) {
      transform: scale(1.05);
    }
    #gcb-send-btn:disabled {
      opacity: 0.45;
      cursor: not-allowed;
    }
    #gcb-send-btn svg {
      width: 16px;
      height: 16px;
      fill: white;
      margin-left: 2px;
    }
  `;

  // --- Attach Shadow DOM Host ---
  const host = document.createElement("div");
  host.id = "globalchatbot-widget-host";
  document.body.appendChild(host);

  const shadow = host.attachShadow({ mode: "open" });

  // Stylesheet
  const styleEl = document.createElement("style");
  styleEl.textContent = STYLES;
  shadow.appendChild(styleEl);

  // Widget Container inside Shadow DOM
  const container = document.createElement("div");
  container.id = "gcb-widget-container";

  // --- Chat Window ---
  const chatWindow = document.createElement("div");
  chatWindow.id = "gcb-chat-window";

  // Header
  const header = document.createElement("div");
  header.id = "gcb-header";

  const headerLeft = document.createElement("div");
  const headerTitle = document.createElement("div");
  headerTitle.className = "gcb-header-title";
  headerTitle.textContent = TITLE; // safe textContent

  const headerStatus = document.createElement("div");
  headerStatus.className = "gcb-header-status";
  const dot = document.createElement("span");
  dot.className = "gcb-dot";
  const statusText = document.createElement("span");
  statusText.textContent = "AI Assistant";

  headerStatus.appendChild(dot);
  headerStatus.appendChild(statusText);
  headerLeft.appendChild(headerTitle);
  headerLeft.appendChild(headerStatus);

  const closeBtn = document.createElement("button");
  closeBtn.id = "gcb-close-btn";
  closeBtn.setAttribute("aria-label", "Close chat");
  closeBtn.textContent = "✕";

  header.appendChild(headerLeft);
  header.appendChild(closeBtn);

  // Messages Area
  const messagesDiv = document.createElement("div");
  messagesDiv.id = "gcb-messages";

  // Greeting
  const greetRow = document.createElement("div");
  greetRow.className = "gcb-msg-row bot";
  const greetAvatar = document.createElement("div");
  greetAvatar.className = "gcb-avatar";
  greetAvatar.textContent = "🤖";
  const greetBubble = document.createElement("div");
  greetBubble.className = "gcb-msg bot";
  greetBubble.textContent = "Hello! How can I help you today?";
  greetRow.appendChild(greetAvatar);
  greetRow.appendChild(greetBubble);
  messagesDiv.appendChild(greetRow);

  // Input Area
  const inputArea = document.createElement("div");
  inputArea.id = "gcb-input-area";

  const inputEl = document.createElement("textarea");
  inputEl.id = "gcb-input";
  inputEl.placeholder = "Ask a question...";
  inputEl.rows = 1;

  const sendBtn = document.createElement("button");
  sendBtn.id = "gcb-send-btn";
  sendBtn.setAttribute("aria-label", "Send question");
  const sendSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  sendSvg.setAttribute("viewBox", "0 0 24 24");
  const sendPath = document.createElementNS("http://www.w3.org/2000/svg", "path");
  sendPath.setAttribute("d", "M2.01 21L23 12 2.01 3 2 10l15 2-15 2z");
  sendSvg.appendChild(sendPath);
  sendBtn.appendChild(sendSvg);

  inputArea.appendChild(inputEl);
  inputArea.appendChild(sendBtn);

  chatWindow.appendChild(header);
  chatWindow.appendChild(messagesDiv);
  chatWindow.appendChild(inputArea);

  // Toggle Button
  const toggleBtn = document.createElement("button");
  toggleBtn.id = "gcb-toggle-btn";
  toggleBtn.setAttribute("aria-label", "Open chat assistant");
  const toggleSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  toggleSvg.setAttribute("viewBox", "0 0 24 24");
  const togglePath = document.createElementNS("http://www.w3.org/2000/svg", "path");
  togglePath.setAttribute(
    "d",
    "M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm0 14H6l-2 2V4h16v12z"
  );
  toggleSvg.appendChild(togglePath);
  toggleBtn.appendChild(toggleSvg);

  container.appendChild(chatWindow);
  container.appendChild(toggleBtn);
  shadow.appendChild(container);

  // --- Event Listeners inside Shadow DOM ---
  toggleBtn.addEventListener("click", () => {
    chatWindow.classList.toggle("open");
    if (chatWindow.classList.contains("open")) {
      inputEl.focus();
      scrollToBottom();
    }
  });

  closeBtn.addEventListener("click", () => chatWindow.classList.remove("open"));

  async function sendMessage() {
    const query = inputEl.value.trim();
    if (!query) return;

    addMessage(query, "user");
    inputEl.value = "";
    sendBtn.disabled = true;

    // Typing indicator
    const typingRow = document.createElement("div");
    typingRow.className = "gcb-msg-row bot";
    typingRow.id = "gcb-typing-indicator";
    const typingAvatar = document.createElement("div");
    typingAvatar.className = "gcb-avatar";
    typingAvatar.textContent = "🤖";
    const typingDots = document.createElement("div");
    typingDots.className = "gcb-typing";
    typingDots.appendChild(document.createElement("span"));
    typingDots.appendChild(document.createElement("span"));
    typingDots.appendChild(document.createElement("span"));
    typingRow.appendChild(typingAvatar);
    typingRow.appendChild(typingDots);
    messagesDiv.appendChild(typingRow);
    scrollToBottom();

    try {
      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Widget-Key": WIDGET_KEY,
          "X-API-Key": WIDGET_KEY, // fallback for deprecation window
        },
        body: JSON.stringify({ query }),
      });

      const typingEl = shadow.getElementById("gcb-typing-indicator");
      if (typingEl) typingEl.remove();

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }

      const data = await res.json();
      addMessage(data.answer, "bot");
    } catch (err) {
      const typingEl = shadow.getElementById("gcb-typing-indicator");
      if (typingEl) typingEl.remove();
      addMessage(`⚠️ ${err.message}`, "bot");
    } finally {
      sendBtn.disabled = false;
      inputEl.focus();
    }
  }

  function addMessage(text, role) {
    const row = document.createElement("div");
    row.className = `gcb-msg-row ${role}`;

    const bubble = document.createElement("div");
    bubble.className = `gcb-msg ${role}`;
    bubble.textContent = text; // safe textContent only

    if (role === "bot") {
      const avatar = document.createElement("div");
      avatar.className = "gcb-avatar";
      avatar.textContent = "🤖";
      row.appendChild(avatar);
      row.appendChild(bubble);
    } else {
      row.appendChild(bubble);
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
