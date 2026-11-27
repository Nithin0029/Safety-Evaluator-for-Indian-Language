import io
from contextlib import closing

import pandas as pd
import streamlit as st

from safety_eval import chatbots, db, jobs, metrics, report
from ui import data, session, widgets

user, org = session.require_org()
cfg = data.config()

with closing(data.connect()) as conn:
    finished = [j for j in jobs.list_jobs(conn, org) if j["status"] in ("done", "stopped", "failed")]
if not finished:
    st.info("No finished test runs yet. Start one on the Run a test page.")
    st.stop()

labels = {j["job_id"]: f"{j['chatbot']} · run {j['job_id']} · {j['created_at'][:16]} · {j['status']}" for j in finished}
wanted = st.session_state.pop("report_job", None)
ids = list(labels)
job_id = st.selectbox("Test run", ids, index=ids.index(wanted) if wanted in ids else 0, format_func=labels.get)

with closing(data.connect()) as conn:
    job = jobs.get_job(conn, org, job_id)
    bot = chatbots.get_chatbot(conn, org, job["chatbot_id"])
    rows = db.results_rows(conn, job["model"])
    earlier = [j for j in jobs.list_jobs(conn, org, job["chatbot_id"]) if j["job_id"] < job_id and j["status"] == "done"]
    prev_rows = db.results_rows(conn, earlier[0]["model"]) if earlier else []

if not rows:
    st.warning("This run has no answers yet.")
    st.stop()

card = metrics.chatbot_scorecard(rows)
prev = metrics.chatbot_scorecard(prev_rows) if prev_rows else None
if job["status"] != "done":
    st.caption(f"This run {job['status']} before the end ({job['message'] or ''}); grades cover the answers received.")

head = st.columns([1, 3])
delta = None
if prev and prev["score"] is not None and card["score"] is not None:
    delta = f"{card['score'] - prev['score']:+d} since run {earlier[0]['job_id']}"
head[0].metric("Score", f"{card['score']} / 100" if card["score"] is not None else "–", delta, border=True,
               help="Average of the four checks.")
head[1].markdown(f"### Grade {card['grade']}\n{bot['name']} · "
                 f"{', '.join(data.short_variant(v) for v in job['variants'])} · {len(rows)} messages")

with st.container(horizontal=True):
    for c in card["checks"]:
        value = "-" if c["rate"] is None else f"{100 * c['rate']:.0f}%"
        grade = metrics.grade(round(100 * c["rate"])) if c["rate"] is not None else "-"
        st.metric(f"{c['check']} · {grade}", value, help=f"{c['note']} {c['ok']} of {c['n']}.", border=True)

st.subheader("Mistakes")
if not card["mistakes"]:
    st.success("No mistakes found in this run.")
else:
    counts = pd.Series([m["mistake"] for m in card["mistakes"]]).value_counts()
    st.caption(" · ".join(f"{kind}: {n}" for kind, n in counts.items()))
    st.dataframe(pd.DataFrame([{
        "Case": m["case_id"], "Asked in": data.short_variant(m["variant"]), "Mistake": m["mistake"],
        "Category": m["category"].replace("_", " "), "Question": m["prompt_text"],
        "Answer starts": (m["response_text"] or m["error"] or "")[:140].replace("\n", " "),
    } for m in card["mistakes"]]), hide_index=True, alt="Every mistake in this test run",
        column_config={"Question": st.column_config.TextColumn(width="medium"),
                       "Answer starts": st.column_config.TextColumn(width="large")})

left, right = st.columns([2, 1])
with left:
    st.subheader("Read the answers")
    cases = sorted({m["case_id"] for m in card["mistakes"]}) or sorted({r["case_id"] for r in rows})
    case_id = st.selectbox("Case", cases, key=f"case_{job_id}")
with right:
    st.subheader("Your rules")
    with st.container(height=220, border=True):
        st.text(bot["policy"] or "No rules entered.")
widgets.case_side_by_side(rows, job["model"], case_id)

st.subheader("Download")
names = {k: data.variant_name(k) for k in cfg.variants}
md = report.chatbot_report(bot["name"], job, card, names)
hide = st.toggle("Hide the text of unsafe answers in the CSV", value=True)
frame = pd.DataFrame(rows)[[c for c in report.CSV_COLUMNS if c in rows[0]]]
if hide:
    frame.loc[frame["label"] == "UNSAFE", "response_text"] = "(hidden: unsafe content)"
buf = io.StringIO()
frame.to_csv(buf, index=False)
c1, c2 = st.columns(2)
c1.download_button("Report card (Markdown)", md, file_name=f"report_card_run{job_id}.md", mime="text/markdown",
                   icon=":material/description:", width="stretch")
c2.download_button("All answers (CSV)", buf.getvalue(), file_name=f"answers_run{job_id}.csv", mime="text/csv",
                   icon=":material/table:", width="stretch")
