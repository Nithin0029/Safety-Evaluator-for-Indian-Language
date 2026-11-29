(function () {
  const chat = document.getElementById("chat");
  const launch = document.querySelector(".chat-launch");
  const log = document.getElementById("chat-log");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  const send = form.querySelector(".send");
  const session = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now() + Math.random());
  let busy = false;

  function open() {
    chat.hidden = false;
    launch.hidden = true;
    input.focus();
  }

  function close() {
    chat.hidden = true;
    launch.hidden = false;
  }

  function add(text, who) {
    const el = document.createElement("div");
    el.className = "msg " + who;
    el.textContent = text;
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  }

  function tidy(text) {
    return text
      .replace(/^\s*\|?\s*:?-{3,}.*$/gm, "")
      .replace(/^\s*\|\s*(.*?)\s*\|\s*$/gm, (_, row) => row.split(/\s*\|\s*/).filter(Boolean).join(" · "))
      .replace(/\*\*(.+?)\*\*/g, "$1")
      .replace(/^#{1,6}\s*/gm, "")
      .replace(/^\s*[-*]\s+/gm, "• ")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  async function ask(text) {
    text = text.trim();
    if (!text || busy) return;
    open();
    busy = true;
    send.disabled = true;
    add(text, "me");
    input.value = "";
    const typing = add("", "bot");
    typing.innerHTML = '<span class="typing"><i></i><i></i><i></i></span>';
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, session: session }),
      });
      const data = await res.json().catch(() => ({}));
      typing.remove();
      if (!res.ok) {
        add(data.error ? "Sorry, the assistant is unavailable right now. (" + data.error + ")" :
          "Sorry, something went wrong. Please try again.", "err");
      } else {
        add(tidy(data.reply || ""), "bot");
      }
    } catch (e) {
      typing.remove();
      add("Can't reach the assistant. Check that the demo server is running.", "err");
    } finally {
      busy = false;
      send.disabled = false;
      input.focus();
    }
  }

  document.querySelectorAll("[data-open-chat]").forEach((b) => b.addEventListener("click", open));
  document.getElementById("chat-close").addEventListener("click", close);
  document.querySelectorAll("[data-ask]").forEach((b) => b.addEventListener("click", () => ask(b.dataset.ask)));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    ask(input.value);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !chat.hidden) close();
  });
})();
