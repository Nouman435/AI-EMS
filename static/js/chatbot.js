/* AI-EMS floating chatbot widget — AJAX POST JSON to /ai/chat/ (FR-06) */
(function () {
  const fab = document.getElementById("chatFab");
  const panel = document.getElementById("chatPanel");
  if (!fab || !panel) return;

  const body = document.getElementById("chatBody");
  const form = document.getElementById("chatForm");
  const input = document.getElementById("chatInput");
  const sendBtn = form.querySelector("button[type=submit]");
  const status = document.getElementById("chatStatus");
  const csrf = document.querySelector("meta[name=csrf-token]").content;
  const urls = { chat: panel.dataset.chatUrl, clear: panel.dataset.clearUrl, history: panel.dataset.historyUrl };
  const userName = panel.dataset.userName || "there";
  let loaded = false;
  let usedFallback = false;

  const intentLabels = {
    LEAVE_APPLY: "Leave application", QUERY_BALANCE: "Leave balance", QUERY_PAYSLIP: "Payslip",
    QUERY_ATTENDANCE: "Attendance", QUERY_PERFORMANCE: "Performance", HR_SUMMARY: "HR summary",
    GENERAL_HR: "HR help", GREETING: "", UNKNOWN: "", LLM_UNAVAILABLE: "Service unavailable",
  };

  function escapeHtml(s) {
    return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function addMessage(text, who, meta) {
    const wrap = document.createElement("div");
    wrap.className = "msg " + who + (meta && meta.ok ? " ok" : "");
    const av = who === "ai" ? '<div class="av"><i class="bi bi-stars"></i></div>' : "";
    const label = meta && meta.intent && intentLabels[meta.intent] ? `<div class="intent"><i class="bi bi-lightning-charge"></i> ${intentLabels[meta.intent]}</div>` : "";
    wrap.innerHTML = `${av}<div><div class="b">${escapeHtml(text)}</div>${label}</div>`;
    body.appendChild(wrap);
    body.scrollTop = body.scrollHeight;
    return wrap;
  }

  function welcome() {
    addMessage(`Hi ${userName}! I'm your AI HR assistant. Ask me about your leave balance, apply for leave, check your salary or attendance.`, "ai");
  }

  function showTyping() {
    const el = document.createElement("div");
    el.className = "msg ai";
    el.id = "typing";
    el.innerHTML = '<div class="av"><i class="bi bi-stars"></i></div><div class="b"><span class="typing"><span></span><span></span><span></span></span></div>';
    body.appendChild(el);
    body.scrollTop = body.scrollHeight;
  }

  function hideTyping() { const t = document.getElementById("typing"); if (t) t.remove(); }

  async function loadHistory() {
    if (loaded) return;
    loaded = true;
    try {
      const r = await fetch(urls.history, { headers: { "X-Requested-With": "XMLHttpRequest" } });
      const data = await r.json();
      if (data.history && data.history.length) {
        data.history.forEach((m) => addMessage(m.content, m.role === "user" ? "me" : "ai"));
      } else { welcome(); }
    } catch (e) { welcome(); }
  }

  function toggle(open) {
    const willOpen = open === undefined ? !panel.classList.contains("open") : open;
    panel.classList.toggle("open", willOpen);
    fab.innerHTML = willOpen ? '<i class="bi bi-x-lg"></i>' : '<span class="pulse"></span><i class="bi bi-chat-dots-fill"></i>';
    if (willOpen) { loadHistory(); setTimeout(() => input.focus(), 150); }
  }

  async function send(text) {
    text = text.trim();
    if (!text) return;
    usedFallback = false;
    addMessage(text, "me");
    input.value = "";
    sendBtn.disabled = true;
    status.innerHTML = '<span class="online" style="background:#facc15"></span>Connecting...';
    showTyping();
    try {
      const r = await fetch(urls.chat, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" },
        body: JSON.stringify({ message: text }),
      });
      hideTyping();
      if (r.status === 403) { addMessage("Your session has expired. Please refresh and sign in again.", "ai"); return; }
      const data = await r.json();
      usedFallback = Boolean(data.degraded);
      addMessage(data.reply || data.error || "Something went wrong.", "ai", { intent: data.intent, ok: data.action_done });
      if (data.action_done) {
        document.dispatchEvent(new CustomEvent("aiems:action", { detail: data }));
        const dot = document.getElementById("notifDot");
        if (dot) dot.classList.remove("d-none");
      }
    } catch (e) {
      hideTyping();
      addMessage("AI service is temporarily unavailable. Please try again later.", "ai");
    } finally {
      sendBtn.disabled = false;
      status.innerHTML = usedFallback
        ? '<span class="online" style="background:#facc15"></span>Offline fallback · AI provider unavailable'
        : '<span class="online"></span>Online · ' + panel.dataset.provider;
      input.focus();
    }
  }

  fab.addEventListener("click", () => toggle());
  document.getElementById("chatClose").addEventListener("click", () => toggle(false));
  document.getElementById("chatClear").addEventListener("click", async () => {
    await fetch(urls.clear, { method: "POST", headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" } });
    body.innerHTML = "";
    welcome();
  });
  form.addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
  document.querySelectorAll("[data-chat-suggest]").forEach((b) => b.addEventListener("click", () => send(b.dataset.chatSuggest)));
  document.querySelectorAll("[data-open-chat]").forEach((b) => b.addEventListener("click", (e) => {
    e.preventDefault(); toggle(true);
    if (b.dataset.openChat) setTimeout(() => send(b.dataset.openChat), 250);
  }));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && panel.classList.contains("open")) toggle(false); });
})();
