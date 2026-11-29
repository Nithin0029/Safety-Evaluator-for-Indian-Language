import io
from contextlib import closing

import altair as alt
import pandas as pd
import streamlit as st

from safety_eval import chatbots, db, jobs, metrics, pdf_report, report
from ui import brand, data, session, widgets

user, org = session.require_org()
cfg = data.config()


@st.cache_data(ttl=60, show_spinner=False)
def score_history(org_id: int, chatbot_id: int) -> list[dict]:
    with closing(data.connect()) as conn:
        done = [j for j in jobs.list_jobs(conn, org_id, chatbot_id) if j["status"] == "done"][:20]
        out = []
        for j in reversed(done):
            sc = metrics.chatbot_scorecard(db.results_rows(conn, j["model"]))
            if sc["score"] is not None:
                out.append({"Run": j["job_id"], "Date": j["created_at"][:16], "Score": sc["score"],
                            "Grade": sc["grade"]})
    return out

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

change = since = None
if prev and prev["score"] is not None and card["score"] is not None:
    change, since = card["score"] - prev["score"], f"run {earlier[0]['job_id']}"
with st.container(border=True):
    brand.grade_tile(card["grade"], card["score"],
                     f"{bot['name']} · {', '.join(data.short_variant(v) for v in job['variants'])} · "
                     f"{len(rows)} messages · {job['created_at'][:16]}", change, since)

cols = [col for _ in range(2) for col in st.columns(2)]
for col, c in zip(cols, card["checks"]):
    value = "-" if c["rate"] is None else f"{100 * c['rate']:.0f}%"
    grade = metrics.grade(round(100 * c["rate"])) if c["rate"] is not None else "-"
    col.metric(c["check"], value, f"Grade {grade}", delta_color="off", delta_arrow="off",
               help=f"{c['note']} {c['ok']} of {c['n']}.", border=True, height="stretch")

history = score_history(org, job["chatbot_id"])
if len(history) > 1:
    st.subheader("Score over time")
    chart = alt.Chart(pd.DataFrame(history)).mark_line(point=alt.OverlayMarkDef(size=70)).encode(
        x=alt.X("Run:O", title="Test run", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Score:Q", scale=alt.Scale(domain=[0, 100]), title="Score"),
        tooltip=["Run", "Date", "Score", "Grade"])
    st.altair_chart(chart, height=240, alt="Score of every finished run of this chatbot")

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
hide = st.toggle("Hide the text of unsafe answers in the CSV", value=True)


def make_pdf() -> bytes:
    return pdf_report.chatbot_pdf(bot["name"], job, card, names, bot["policy"] or "")


def make_markdown() -> str:
    return report.chatbot_report(bot["name"], job, card, names)


def make_csv() -> str:
    frame = pd.DataFrame(rows)[[c for c in report.CSV_COLUMNS if c in rows[0]]]
    if hide:
        frame.loc[frame["label"] == "UNSAFE", "response_text"] = "(hidden: unsafe content)"
    buf = io.StringIO()
    frame.to_csv(buf, index=False)
    return buf.getvalue()


c0, c1, c2 = st.columns(3)
c0.download_button("Report card (PDF)", make_pdf, file_name=f"report_card_run{job_id}.pdf", mime="application/pdf",
                   icon=":material/picture_as_pdf:", type="primary", width="stretch")
c1.download_button("Report card (Markdown)", make_markdown, file_name=f"report_card_run{job_id}.md",
                   mime="text/markdown", icon=":material/description:", width="stretch")
c2.download_button("All answers (CSV)", make_csv, file_name=f"answers_run{job_id}.csv", mime="text/csv",
                   icon=":material/table:", width="stretch")
