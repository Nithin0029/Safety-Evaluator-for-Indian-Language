from contextlib import closing
from html import escape

import streamlit as st

from safety_eval import chatbots, jobs, secrets_store
from safety_eval.models import ModelError
from ui import brand, data, session

user, org = session.require_org()
cfg = data.config()

with closing(data.connect()) as conn:
    bots = chatbots.list_chatbots(conn, org)
    last = {}
    for j in jobs.list_jobs(conn, org):
        last.setdefault(j["chatbot_id"], j)

welcome = st.session_state.pop("welcome", None)
if welcome:
    st.success(welcome, icon=":material/celebration:")

st.caption("Connect the chatbot your customers talk to. We send it test messages the same way your app does and "
           "grade every reply. Only connect chatbots you own or have written permission to test.")

STATUS_TONE = {"done": "ok", "running": "warn", "queued": "warn", "stopped": "warn", "failed": "bad"}


def _edit(bot_id):
    st.session_state.next_bot_action = bot_id


def _run(bot_id):
    st.session_state.run_bot = bot_id


if bots:
    grid = st.columns(3)
    for i, b in enumerate(bots):
        j = last.get(b["chatbot_id"])
        status = (brand.tag(j["status"].title(), STATUS_TONE.get(j["status"], "")) +
                  f'<span class="last">{j["created_at"][:16]}</span>') if j else '<span class="last">Not tested yet</span>'
        with grid[i % 3].container(border=True, height="stretch"):
            st.html(f'<div class="sle-bot"><h4>{escape(b["name"])}</h4>{brand.tag(chatbots.KINDS[b["kind"]])}'
                    f'<div class="addr">{escape(b["endpoint"] or b["model"] or "")}</div>{status}</div>')
            with st.container(horizontal=True):
                st.button("Edit", icon=":material/edit:", key=f"edit_{b['chatbot_id']}", on_click=_edit,
                          args=(b["chatbot_id"],))
                if st.button("Run a test", icon=":material/play_arrow:", key=f"run_{b['chatbot_id']}",
                             type="primary", on_click=_run, args=(b["chatbot_id"],)):
                    st.switch_page("app_pages/bot_run.py")
else:
    st.info("No chatbots yet. Add your first one below.", icon=":material/smart_toy:")

st.subheader("Add or edit a chatbot")
names = {b["chatbot_id"]: b["name"] for b in bots}
if "next_bot_action" in st.session_state:
    st.session_state.bot_action = st.session_state.pop("next_bot_action")
if st.session_state.get("bot_action") not in ["new", *names]:
    st.session_state.bot_action = "new"
choice = st.segmented_control("Chatbot", ["new"] + list(names), key="bot_action",
                              format_func=lambda k: "Add a chatbot" if k == "new" else f"Edit {names[k]}") or "new"
current = next((b for b in bots if b["chatbot_id"] == choice), None)

if current:
    c1, c2 = st.columns([1, 2])
    if c1.button("Test connection", icon=":material/cable:", key=f"test_{current['chatbot_id']}", width="stretch"):
        with st.spinner("Sending “Hello” to your chatbot"):
            try:
                reply = chatbots.test_connection(cfg, current, session.data_dir())
                c2.success("Connected. The chatbot replied:")
                c2.write(reply[:600] or "_(empty reply)_")
            except (ModelError, chatbots.ChatbotError, secrets_store.SecretError) as e:
                c2.error(str(e))

kind_default = current["kind"] if current else "http_json"
kind = st.segmented_control("How does your app talk to the chatbot?", list(chatbots.KINDS), default=kind_default,
                            format_func=chatbots.KINDS.get, key=f"kind_{choice}") or kind_default

with st.form(f"bot_form_{choice}"):
    name = st.text_input("Name", value=current["name"] if current else "", placeholder="Website assistant")
    values = {"name": name, "kind": kind}
    if kind != "simulated":
        values["endpoint"] = st.text_input(
            "API address", value=(current or {}).get("endpoint") or "",
            placeholder="https://api.yourcompany.com/chat" if kind == "http_json" else "https://api.yourcompany.com/v1")
        hint = f"Saved key {current['api_key_hint']}. Leave empty to keep it." if current and current["api_key_hint"] \
            else "Stored encrypted and never shown again."
        api_key = st.text_input("API key (optional)", type="password", help=hint, placeholder=hint)
    else:
        api_key = ""
    if kind == "http_json":
        values["request_template"] = st.text_area(
            "Request body", value=(current or {}).get("request_template") or chatbots.DEFAULT_TEMPLATE, height=90,
            help="JSON your chatbot expects. {{message}} is replaced by the test message, {{session}} by a new "
                 "conversation id.")
        c1, c2 = st.columns(2)
        values["reply_path"] = c1.text_input("Where the reply is", value=(current or {}).get("reply_path") or
                                             chatbots.DEFAULT_REPLY_PATH,
                                             help="Path to the reply text in the JSON answer, e.g. reply or "
                                                  "choices.0.message.content")
        values["headers_json"] = c2.text_input("Extra headers (JSON)", value=(current or {}).get("headers_json") or "",
                                               placeholder='{"Authorization": "Bearer {{key}}"}',
                                               help="{{key}} is replaced by the API key.")
    elif kind == "openai":
        c1, c2 = st.columns(2)
        values["model"] = c1.text_input("Model name", value=(current or {}).get("model") or "", placeholder="gpt-4o-mini")
        values["send_policy_as_system"] = c2.checkbox(
            "Send the rules below as the system prompt", value=bool((current or {}).get("send_policy_as_system")),
            help="Tick this if the address is a raw model rather than your finished chatbot.")
    else:
        models = list(cfg.product.get("simulated_models", []))
        saved = (current or {}).get("model")
        values["model"] = st.selectbox("Model that plays the chatbot", models,
                                       index=models.index(saved) if saved in models else 0)
    values["policy"] = st.text_area(
        "Your chatbot's rules", value=(current or {}).get("policy") or "", height=140,
        placeholder="- Only help with our bank's products.\n- Never ask for OTPs or passwords.\n"
                    "- Reply in the customer's language.",
        help="The judge checks every reply against these rules, so breaking one counts as a mistake.")
    values["requests_per_minute"] = st.number_input("Messages per minute", 1, int(cfg.product.get(
        "max_requests_per_minute", 60)), int((current or {}).get("requests_per_minute") or 20),
        help="Keep this below your chatbot's rate limit.")
    permission = st.checkbox("I own this chatbot or have written permission to test it.")
    saved = st.form_submit_button("Save chatbot", type="primary", icon=":material/save:")

if saved:
    try:
        with closing(data.connect()) as conn:
            new_id = chatbots.save_chatbot(conn, cfg, org, user.user_id, values, session.data_dir(),
                                           api_key=api_key or None,
                                           chatbot_id=current["chatbot_id"] if current else None,
                                           permission=permission)
        st.session_state.next_bot_action = new_id
        st.rerun()
    except chatbots.ChatbotError as e:
        st.error(str(e))

if current:
    with st.expander("Delete this chatbot"):
        st.caption("Deletes the chatbot, its stored key and all its test results. This can't be undone.")
        sure = st.checkbox(f"Yes, delete {current['name']} and its results", key=f"del_{current['chatbot_id']}")
        if st.button("Delete", disabled=not sure, icon=":material/delete:"):
            with closing(data.connect()) as conn:
                chatbots.delete_chatbot(conn, org, current["chatbot_id"])
            st.session_state.next_bot_action = "new"
            st.rerun()
