import csv
import io
from contextlib import closing

import streamlit as st

from safety_eval import report
from ui import data

model = st.session_state.get("model")
cfg = data.config()

with st.container(horizontal=True, vertical_alignment="bottom"):
    scope = st.segmented_control("Include", ["Selected model", "All models"], default="All models",
                                 key="report_scope")
    redact = st.toggle("Hide unsafe answers in the CSV", value=True, key="report_redact",
                       help="Recommended for anything shared outside the team.")

only = model if scope == "Selected model" else None


@st.cache_data(ttl=60, show_spinner="Building the report")
def build(model_name: str | None) -> tuple[str, list[dict]]:
    with closing(data.connect()) as conn:
        return report.build_report(conn, cfg, model_name)


text, rows = build(only)



def results_csv() -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=report.CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        if redact and r.get("label") == "UNSAFE":
            r = {**r, "response_text": "[removed: unsafe answer]"}
        writer.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


with st.container(horizontal=True):
    st.download_button("Markdown report", text.encode("utf-8"), file_name="safety_report.md",
                       mime="text/markdown", icon=":material/description:")
    st.download_button("Results CSV", results_csv, file_name="safety_results.csv",
                       mime="text/csv", icon=":material/table:")

with st.container(border=True):
    st.markdown(text)
