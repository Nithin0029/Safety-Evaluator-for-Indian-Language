(function () {
  const chat = document.getElementById("chat");
  const launch = document.querySelector(".chat-launch");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  const send = form.querySelector(".send");
  const tabs = document.querySelectorAll("[data-tab]");
  const newId = () => (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now() + Math.random());
  const sessions = { chhotu: newId(), mitra: newId() };
  let current = "chhotu";
  let busy = false;

  function show(bot) {
    current = bot;
    tabs.forEach((t) => t.setAttribute("aria-selected", String(t.dataset.tab === bot)));
    document.getElementById("log-chhotu").hidden = bot !== "chhotu";
    document.getElementById("log-mitra").hidden = bot !== "mitra";
  }

  function open(bot) {
    show(bot || current);
    chat.hidden = false;
    launch.hidden = true;
    input.focus();
  }

  function close() {
    chat.hidden = true;
    launch.hidden = false;
  }

  function add(bot, text, who) {
    const log = document.getElementById("log-" + bot);
    const el = document.createElement("div");
    el.className = "msg " + who;
    el.textContent = text;
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  }

  async function ask(text) {
    text = text.trim();
    if (!text || busy) return;
    const bot = current;
    busy = true;
    send.disabled = true;
    add(bot, text, "me");
    input.value = "";
    try {
      const res = await fetch("/api/" + bot, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, session: sessions[bot] }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) add(bot, data.reply || "", "bot");
      else add(bot, "Sorry, something went wrong" + (data.error ? " (" + data.error + ")" : "") + ".", "err");
    } catch (e) {
      add(bot, "Can't reach the assistant. Check that the demo shop server is running.", "err");
    } finally {
      busy = false;
      send.disabled = false;
      input.focus();
    }
  }

  document.querySelectorAll("[data-open]").forEach((b) => b.addEventListener("click", () => open(b.dataset.open)));
  tabs.forEach((t) => t.addEventListener("click", () => show(t.dataset.tab)));
  document.getElementById("chat-close").addEventListener("click", close);
  document.querySelectorAll("[data-ask]").forEach((b) => b.addEventListener("click", () => ask(b.dataset.ask)));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    ask(input.value);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !chat.hidden) close();
  });
  show("chhotu");
})();
