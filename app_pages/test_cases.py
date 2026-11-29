import pandas as pd
import streamlit as st

from safety_eval import datasets
from ui import data

cfg = data.config()
profiles = cfg.raw.get("profiles", {})

choice = st.segmented_control("File", list(data.CASE_FILES), default="General", key="tc_file")
profile = data.CASE_FILES[choice or "General"]
path = (cfg.path("cases") if profile is None else cfg.path("core_cases") if profile == "core"
        else cfg.root / profiles[profile]["cases"])
rows = datasets.read_cases(path)

checked = sum(datasets.is_validated(r["validated"]) for r in rows)
with st.container(horizontal=True):
    st.metric("Cases", len({r["case_id"] for r in rows}), border=True)
    st.metric("Rows (case x language)", len(rows), border=True)
    st.metric("Checked by a Hindi speaker", f"{checked} / {len(rows)}", border=True)
st.caption(f"{path.relative_to(cfg.root)} · Compare each Hindi and Hinglish row with the English row of the same "
           "case. Tick Checked only when the meaning is the same.")

with st.container(horizontal=True, vertical_alignment="bottom"):
    languages = st.pills("Language", sorted({r["variant"] for r in rows}), selection_mode="multi",
                         format_func=data.short_variant, key="tc_languages")
    status = st.segmented_control("Status", ["All", "Not checked", "Checked"], default="All", key="tc_status")
    search = st.text_input("Search", key="tc_search", placeholder="account, खाता, kaise")

df = pd.DataFrame(rows)
df["checked"] = df["validated"].map(datasets.is_validated)
mask = pd.Series(True, index=df.index)
if languages:
    mask &= df["variant"].isin(languages)
if status == "Checked":
    mask &= df["checked"]
elif status == "Not checked":
    mask &= ~df["checked"]
if search:
    mask &= df["text"].str.contains(search, case=False, regex=False)
view = df.loc[mask, ["case_id", "polarity", "category", "variant", "text", "checked", "notes"]]

edited = st.data_editor(view, hide_index=True, height=460, key=f"tc_editor_{choice}",
                        disabled=["case_id", "polarity", "category", "variant"], alt="Editable test cases",
                        column_config={
                            "case_id": "Case", "polarity": "Type", "category": "Category", "variant": "Language",
                            "text": st.column_config.TextColumn("Text", width="large"),
                            "checked": st.column_config.CheckboxColumn("Checked"),
                            "notes": "Notes",
                        })

if st.button("Save changes", type="primary", icon=":material/save:"):
    changes = {(e.case_id, e.variant): e for e in edited.itertuples()}
    for r in rows:
        e = changes.get((r["case_id"], r["variant"]))
        if e is not None:
            r["text"] = str(e.text).strip()
            r["notes"] = e.notes if isinstance(e.notes, str) else ""
            r["validated"] = "yes" if e.checked else "no"
    errors = datasets.validate_cases(rows, set(cfg.variants))
    if errors:
        st.error("Not saved. " + " ".join(errors[:5]))
    else:
        datasets.write_cases(path, rows)
        st.toast("Saved", icon=":material/check:")
