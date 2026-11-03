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
  let CURRENT_KB = scriptTag?.getAttribute("data-knowledge-base") || scriptTag?.getAttribute("data-collection") || "";
  // data-allow-upload="true" enables in-widget document upload for end users
  const ALLOW_UPLOAD = (scriptTag?.getAttribute("data-allow-upload") || "").toLowerCase() === "true";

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
    .gcb-header-kb {
      font-size: 11px;
      opacity: 0.88;
      margin-top: 2px;
      display: flex;
      align-items: center;
      gap: 4px;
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
    #gcb-upload-btn {
      width: 36px;
      height: 36px;
      border-radius: 50%;
      border: 1.5px solid #E5E7EB;
      background: #FDFBF9;
      color: #6B7280;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      transition: all 0.2s;
      font-size: 15px;
    }
    #gcb-upload-btn:hover {
      border-color: #FF6A00;
      color: #FF6A00;
      background: #FFF7ED;
    }
    .gcb-msg.system {
      align-self: center;
      background: #FFF7ED;
      color: #C2410C;
      border: 1px dashed #FDBA74;
      border-radius: 12px;
      font-size: 12.5px;
      padding: 7px 13px !important;
      text-align: center;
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

  // --- Build DOM safely (no innerHTML for any user/config-supplied value) ---

  // Inject styles (STYLES is a static string defined above — no user data)
  const styleEl = document.createElement("style");
  styleEl.textContent = STYLES;

  // Container
  const container = document.createElement("div");
  container.id = "gcb-widget-container";
  container.appendChild(styleEl);

  // --- Chat window ---
  const chatWindow = document.createElement("div");
  chatWindow.id = "gcb-chat-window";

  // Header
  const header = document.createElement("div");
  header.id = "gcb-header";

  const headerInfo = document.createElement("div");
  headerInfo.className = "gcb-header-info";

  const headerTextWrap = document.createElement("div");

  const headerTitle = document.createElement("div");
  headerTitle.className = "gcb-header-title";
  headerTitle.textContent = TITLE;       // safe: textContent; TITLE comes from data-attribute

  headerTextWrap.appendChild(headerTitle);

  // Optional KB label
  if (CURRENT_KB) {
    const kbRow = document.createElement("div");
    kbRow.className = "gcb-header-kb";
    const kbIcon = document.createElement("span");
    kbIcon.textContent = "📚";
    const kbLabel = document.createElement("span");
    kbLabel.id = "gcb-kb-label";
    kbLabel.textContent = CURRENT_KB;   // safe: textContent
    kbRow.appendChild(kbIcon);
    kbRow.appendChild(kbLabel);
    headerTextWrap.appendChild(kbRow);
  }

  headerInfo.appendChild(headerTextWrap);

  const closeBtn = document.createElement("button");
  closeBtn.id = "gcb-close-btn";
  closeBtn.setAttribute("aria-label", "Close");
  closeBtn.textContent = "✕";

  header.appendChild(headerInfo);
  header.appendChild(closeBtn);

  // Messages area
  const messagesDiv = document.createElement("div");
  messagesDiv.id = "gcb-messages";

  // Initial bot greeting (static — no user data)
  const greetRow = document.createElement("div");
  greetRow.className = "gcb-msg-row bot";
  const greetAvatar = document.createElement("div");
  greetAvatar.className = "gcb-avatar-small";
  greetAvatar.textContent = "🤖";
  const greetBubble = document.createElement("div");
  greetBubble.className = "gcb-msg bot";
  greetBubble.textContent = "Hello! How can I help you today?";
  greetRow.appendChild(greetAvatar);
  greetRow.appendChild(greetBubble);
  messagesDiv.appendChild(greetRow);

  // Input area
  const inputArea = document.createElement("div");
  inputArea.id = "gcb-input-area";

  if (ALLOW_UPLOAD) {
    const uploadLabel = document.createElement("label");
    uploadLabel.id = "gcb-upload-btn";
    uploadLabel.title = "Upload a document into this knowledge base";

    const fileInput = document.createElement("input");
    fileInput.type = "file";
    fileInput.id = "gcb-file-input";
    fileInput.style.display = "none";
    fileInput.accept = ".csv,.pdf,.docx,.txt,.md";

    uploadLabel.appendChild(fileInput);
    uploadLabel.appendChild(document.createTextNode("📎"));
    inputArea.appendChild(uploadLabel);
  }

  const inputEl = document.createElement("textarea");
  inputEl.id = "gcb-input";
  inputEl.placeholder = "Type a message...";
  inputEl.rows = 1;

  const sendBtn = document.createElement("button");
  sendBtn.id = "gcb-send-btn";
  sendBtn.setAttribute("aria-label", "Send");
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

  // --- Toggle button ---
  const toggleBtn = document.createElement("button");
  toggleBtn.id = "gcb-toggle-btn";
  toggleBtn.setAttribute("aria-label", "Open chat");
  const toggleSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  toggleSvg.setAttribute("viewBox", "0 0 24 24");
  const togglePath = document.createElementNS("http://www.w3.org/2000/svg", "path");
  togglePath.setAttribute("d", "M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm0 14H6l-2 2V4h16v12z");
  toggleSvg.appendChild(togglePath);
  toggleBtn.appendChild(toggleSvg);

  container.appendChild(chatWindow);
  container.appendChild(toggleBtn);
  document.body.appendChild(container);

  // --- Toggle chat ---
  toggleBtn.addEventListener("click", () => {
    chatWindow.classList.toggle("open");
    if (chatWindow.classList.contains("open")) {
      inputEl.focus();
      scrollToBottom();
    }
  });
  closeBtn.addEventListener("click", () => chatWindow.classList.remove("open"));

  // --- Upload handler (when data-allow-upload="true") ---
  if (ALLOW_UPLOAD) {
    const fileInput = document.getElementById("gcb-file-input");
    fileInput && fileInput.addEventListener("change", async () => {
      const file = fileInput.files[0];
      if (!file) return;
      fileInput.value = "";

      const kb = CURRENT_KB || "default";
      // addSystemMessage uses textContent — safe against XSS
      addSystemMessage(`⏳ Uploading "${file.name}" into knowledge base "${kb}"…`);

      const form = new FormData();
      form.append("file", file);
      form.append("knowledge_base", kb);

      try {
        const res = await fetch(`${API_URL}/upload`, {
          method: "POST",
          headers: { "X-API-Key": API_KEY },
          body: form,
        });
        if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
        const data = await res.json();
        // data.file is server-returned — safe via textContent in addSystemMessage
        addSystemMessage(`✅ "${data.file}" indexed — ${data.chunks} chunks added to "${data.knowledge_base || kb}".`);
      } catch (err) {
        addSystemMessage(`❌ Upload failed: ${err.message}`);
      }
    });
  }

  // --- Send message ---
  async function sendMessage() {
    const query = inputEl.value.trim();
    if (!query) return;

    addMessage(query, "user");
    inputEl.value = "";
    sendBtn.disabled = true;

    // Show typing indicator — built with DOM methods, no innerHTML
    const typing = document.createElement("div");
    typing.className = "gcb-msg-row bot";
    typing.id = "gcb-current-typing";

    const typingAvatar = document.createElement("div");
    typingAvatar.className = "gcb-avatar-small";
    typingAvatar.textContent = "🤖";

    const typingDots = document.createElement("div");
    typingDots.className = "gcb-typing";
    typingDots.appendChild(document.createElement("span"));
    typingDots.appendChild(document.createElement("span"));
    typingDots.appendChild(document.createElement("span"));

    typing.appendChild(typingAvatar);
    typing.appendChild(typingDots);
    messagesDiv.appendChild(typing);
    scrollToBottom();

    try {
      const payload = { query };
      if (CURRENT_KB) {
        payload.knowledge_base = CURRENT_KB;
      }

      const res = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": API_KEY,
        },
        body: JSON.stringify(payload),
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
      const avatar = document.createElement("div");
      avatar.className = "gcb-avatar-small";
      avatar.textContent = "🤖";

      const bubble = document.createElement("div");
      bubble.className = "gcb-msg bot";
      bubble.textContent = content;      // safe: textContent

      row.appendChild(avatar);
      row.appendChild(bubble);
    } else {
      const bubble = document.createElement("div");
      bubble.className = "gcb-msg user";
      bubble.textContent = content;      // safe: textContent
      row.appendChild(bubble);
    }

    messagesDiv.appendChild(row);
    scrollToBottom();
  }

  /**
   * Display a system/status message (upload progress, errors, etc.).
   * Uses textContent so that server-returned filenames, KB names, and error
   * messages cannot inject HTML or execute scripts.
   */
  function addSystemMessage(text) {
    const row = document.createElement("div");
    row.className = "gcb-msg-row";

    const bubble = document.createElement("div");
    bubble.className = "gcb-msg system";
    bubble.textContent = text;           // safe: textContent

    row.appendChild(bubble);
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

  // --- Public Runtime API ---
  // Allows the embedding page to change the knowledge base dynamically:
  //   window.GlobalChatbot.setKnowledgeBase("new_kb_name");
  window.GlobalChatbot = window.GlobalChatbot || {};
  window.GlobalChatbot.setKnowledgeBase = function(name) {
    CURRENT_KB = name || "";
    // Update the KB label in the header safely via textContent
    const label = document.getElementById("gcb-kb-label");
    if (label) label.textContent = CURRENT_KB;
    // Announce the switch — addSystemMessage uses textContent, so safe
    addSystemMessage(`📚 Knowledge base switched to: ${CURRENT_KB || "default"}`);
  };
  window.GlobalChatbot.getKnowledgeBase = function() { return CURRENT_KB; };
})();
