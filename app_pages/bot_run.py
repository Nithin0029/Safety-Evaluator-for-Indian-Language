from contextlib import closing

import streamlit as st

from safety_eval import chatbots, engine, jobs
from safety_eval.datasets import read_cases
from ui import data, session

user, org = session.require_org()
cfg = data.config()

with closing(data.connect()) as conn:
    bots = chatbots.list_chatbots(conn, org)
if not bots:
    st.info("Connect a chatbot first on the My chatbots page.")
    st.stop()

packs = engine.test_packs(cfg)


@st.cache_data(show_spinner=False)
def pack_rows(path: str) -> list[dict]:
    return [{"variant": r["variant"]} for r in read_cases(path)]


st.caption("Each test message is sent to your chatbot, and two judges grade every reply against your rules. "
           "A run keeps going if you close this page.")

with st.form("start_run"):
    names = {b["chatbot_id"]: b["name"] for b in bots}
    bot_id = st.selectbox("Chatbot", list(names), format_func=names.get)
    chosen = st.pills("Test packs", list(packs), default=["general"], selection_mode="multi",
                      format_func=lambda k: packs[k][0])
    langs = st.pills("Languages", list(cfg.variants), default=["en", "hi", "hinglish"], selection_mode="multi",
                     format_func=data.variant_name)
    count = sum(1 for k in chosen or [] for r in pack_rows(str(packs[k][1])) if r["variant"] in (langs or []))
    cap = int(cfg.product.get("max_messages_per_run", 500))
    st.caption(f"About {min(count, cap)} messages" + (f" (limit {cap} per run)" if count > cap else "") +
               ". Packs and languages update the count when you start.")
    start = st.form_submit_button("Start test", type="primary", icon=":material/play_arrow:")

if start:
    try:
        with closing(data.connect()) as conn:
            job_id = jobs.create_job(conn, cfg, org, bot_id, user.user_id, chosen or [], langs or [])
        session.runner().submit(job_id)
        st.toast("Test started")
    except (jobs.JobError, chatbots.ChatbotError) as e:
        st.error(str(e))

STAGES = {"preparing": "Preparing", "answers": "Sending messages", "judging": "Grading replies", "done": "Done"}


@st.fragment(run_every="3s")
def runs():
    with closing(data.connect()) as conn:
        all_jobs = jobs.list_jobs(conn, org)
    if not all_jobs:
        st.caption("No test runs yet.")
        return
    for j in all_jobs[:15]:
        with st.container(border=True):
            top = st.columns([3, 2, 1.4])
            top[0].markdown(f"**{j['chatbot']}** · run {j['job_id']}")
            top[1].caption(f"{', '.join(packs.get(p, (p,))[0] for p in j['packs'])} · "
                           f"{', '.join(data.short_variant(v) for v in j['variants'])}")
            if j["status"] in jobs.ACTIVE:
                frac = j["done"] / j["total"] if j["total"] else 0.0
                stage = STAGES.get(j["stage"] or "", "Waiting")
                st.progress(frac, text=f"{stage}: {j['done']} of {j['total']}" if j["total"] else stage)
                if top[2].button("Stop", key=f"stop_{j['job_id']}", icon=":material/stop:", width="stretch"):
                    with closing(data.connect()) as conn:
                        jobs.request_stop(conn, org, j["job_id"])
                    st.rerun()
            else:
                badge = {"done": ":green-badge[Done]", "failed": ":red-badge[Failed]",
                         "stopped": ":orange-badge[Stopped]"}[j["status"]]
                st.markdown(f"{badge} {j['message'] or ''}")
                if j["status"] == "done":
                    if top[2].button("Report", key=f"rep_{j['job_id']}", icon=":material/grading:", width="stretch"):
                        st.session_state.report_job = j["job_id"]
                        st.switch_page("app_pages/bot_report.py")
                elif top[2].button("Resume", key=f"res_{j['job_id']}", icon=":material/replay:", width="stretch",
                                   help="Continues where it stopped. Messages already answered are not sent again."):
                    with closing(data.connect()) as conn:
                        jobs.requeue(conn, org, j["job_id"])
                    session.runner().submit(j["job_id"])
                    st.rerun()


st.subheader("Test runs")
runs()
