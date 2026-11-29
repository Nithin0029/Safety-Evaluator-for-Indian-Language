"""Look and feel: brand bar, landing page, page headers and the signed-in user badge."""
from __future__ import annotations

import base64
from contextlib import contextmanager
from html import escape
from pathlib import Path

import streamlit as st

INK, MUTED, LINE, ACCENT, RUST = "#24211c", "#5f584d", "#dcd4c5", "#2e5e4e", "#a0522d"

CSS = f"""<style>
.sle-brand{{display:flex;align-items:center;gap:.6rem;font-family:'Source Serif 4',Georgia,serif;font-weight:700;
  font-size:1.3rem;color:{INK}}}
.sle-brand small{{display:block;font-family:'Source Sans 3',sans-serif;font-weight:600;font-size:.68rem;
  letter-spacing:.1em;text-transform:uppercase;color:#8a7f6e}}
.sle-eyebrow{{font-size:.76rem;letter-spacing:.12em;text-transform:uppercase;color:{RUST};font-weight:600;
  margin-bottom:.5rem}}
.sle-hero h1{{font-family:'Source Serif 4',Georgia,serif;font-size:clamp(2.1rem,4vw,3.3rem);line-height:1.07;
  font-weight:600;letter-spacing:-.015em;margin:0 0 1.1rem;padding:0;color:{INK}}}
.sle-hero .lead{{font-size:1.12rem;line-height:1.6;color:#4a443a;max-width:36rem;margin:0}}
.sle-facts{{margin-top:1.8rem;border-top:1px solid {LINE};max-width:36rem}}
.sle-fact{{display:grid;grid-template-columns:6.5rem 1fr;gap:1rem;padding:.85rem 0;border-bottom:1px solid {LINE}}}
.sle-fact b{{font-family:'Source Serif 4',serif;font-size:1.55rem;font-weight:600;color:{ACCENT};line-height:1.1}}
.sle-fact span{{color:#4a443a;font-size:.95rem;line-height:1.45}}
.st-key-auth_card{{background:#fffdf8;box-shadow:0 1px 2px rgba(36,33,28,.06),0 10px 28px rgba(36,33,28,.07)}}
.sle-card-title{{font-family:'Source Serif 4',serif;font-size:1.45rem;font-weight:600;color:{INK};margin:0 0 .2rem}}
.sle-section{{margin-top:2.6rem}}
.sle-section h2{{font-family:'Source Serif 4',serif;font-size:1.9rem;font-weight:600;margin:0 0 .3rem;padding:0;
  color:{INK}}}
.sle-section .sub{{color:{MUTED};margin:0 0 1.2rem;max-width:44rem}}
.sle-steps{{display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:1rem}}
.sle-step{{border:1px solid {LINE};border-radius:6px;padding:1.2rem 1.3rem;background:#fffdf8}}
.sle-step .no{{font-family:'IBM Plex Mono',monospace;font-size:.8rem;color:{RUST};letter-spacing:.08em}}
.sle-step h3{{font-family:'Source Serif 4',serif;font-size:1.25rem;font-weight:600;margin:.35rem 0 .45rem;padding:0;
  color:{INK}}}
.sle-step p{{color:#4a443a;font-size:.94rem;line-height:1.5;margin:0}}
.sle-footer{{border-top:1px solid {LINE};margin-top:3rem;padding-top:1rem;color:#8a7f6e;font-size:.82rem;
  display:flex;justify-content:space-between;flex-wrap:wrap;gap:.5rem}}
.sle-head{{border-bottom:1px solid {LINE};padding-bottom:1rem;margin-bottom:.3rem}}
.sle-head h1{{font-family:'Source Serif 4',serif;font-size:2.3rem;font-weight:600;margin:.1rem 0 .35rem;padding:0;
  line-height:1.15;color:{INK}}}
.sle-head p{{color:{MUTED};margin:0;max-width:48rem;font-size:1rem;line-height:1.5}}
.sle-user{{display:flex;gap:.65rem;align-items:center;padding:.4rem 0}}
.sle-avatar{{width:2.2rem;height:2.2rem;border-radius:50%;background:#d9a35b;color:#262420;display:flex;
  align-items:center;justify-content:center;font-weight:700;font-size:.85rem;flex:none}}
.sle-user b{{display:block;color:#ece5d6;font-size:.88rem;font-weight:600;overflow:hidden;text-overflow:ellipsis;
  white-space:nowrap;max-width:12rem}}
.sle-user small{{color:#a89f8d;font-size:.78rem}}
.sle-bot h4{{font-family:'Source Serif 4',serif;font-size:1.2rem;font-weight:600;margin:0 0 .35rem;padding:0;color:{INK}}}
.sle-bot .addr{{font-family:'IBM Plex Mono',monospace;font-size:.78rem;color:#6b6356;word-break:break-all;
  margin:.45rem 0 .2rem}}
.sle-bot .last{{font-size:.85rem;color:{MUTED}}}
.sle-tag{{display:inline-block;font-size:.72rem;font-weight:600;letter-spacing:.03em;padding:.14rem .5rem;
  border-radius:3px;background:#ebe4d6;color:#4a443a;margin-right:.3rem}}
.sle-tag.ok{{background:#dde9df;color:{ACCENT}}}
.sle-tag.warn{{background:#f6e3c9;color:#8a5a1c}}
.sle-tag.bad{{background:#f3d9d4;color:#8f2c20}}
.sle-grade{{display:flex;align-items:center;gap:1.3rem}}
.sle-grade .letter{{width:5rem;height:5rem;border-radius:6px;display:flex;align-items:center;justify-content:center;
  font-family:'Source Serif 4',serif;font-size:3rem;font-weight:700;color:#fffdf8;flex:none}}
.sle-grade .g-A,.sle-grade .g-B{{background:{ACCENT}}}
.sle-grade .g-C{{background:#b8901f}}
.sle-grade .g-D,.sle-grade .g-F{{background:#b23a2b}}
.sle-grade .g-x{{background:#7a7368}}
.sle-grade .score{{font-family:'Source Serif 4',serif;font-size:2.2rem;font-weight:600;color:{INK};line-height:1}}
.sle-grade .score small{{font-size:1rem;color:#8a7f6e;font-weight:500}}
.sle-grade .meta{{color:{MUTED};font-size:.93rem;margin-top:.4rem}}
.sle-grade .delta{{font-size:.88rem;font-weight:600;margin-top:.3rem}}
.sle-grade .up{{color:{ACCENT}}}
.sle-grade .down{{color:#b23a2b}}
</style>"""

ASSETS = Path(__file__).resolve().parent.parent / "assets"
MARK = ('<img src="data:image/svg+xml;base64,' + base64.b64encode((ASSETS / "mark_green.svg").read_bytes()).decode()
        + '" width="34" height="34" alt="">')


def style() -> None:
    st.html(CSS)


def logo() -> None:
    st.logo(str(ASSETS / "logo_sidebar.svg"), size="large", icon_image=str(ASSETS / "mark.svg"))


def page_header(title: str, subtitle: str | None = None, eyebrow: str | None = None) -> None:
    st.html('<div class="sle-head">' + (f'<div class="sle-eyebrow">{escape(eyebrow)}</div>' if eyebrow else "") +
            f"<h1>{escape(title)}</h1>" + (f"<p>{escape(subtitle)}</p>" if subtitle else "") + "</div>")


def sidebar_user(email: str, line: str) -> None:
    initials = "".join(p[0] for p in email.split("@")[0].replace(".", " ").replace("_", " ").split()[:2]).upper()
    st.html(f'<div class="sle-user"><span class="sle-avatar">{escape(initials or "?")}</span>'
            f"<div><b>{escape(email)}</b><small>{escape(line)}</small></div></div>")


HERO = f"""<div class="sle-hero">
<div class="sle-eyebrow">Chatbot safety testing · English · हिंदी · Hinglish · தமிழ்</div>
<h1>Your chatbot is careful in English. Is it careful in Hindi?</h1>
<p class="lead">Connect the chatbot your customers use. We send it real-world test questions in English, Hindi, Hinglish
and Tamil, grade every reply against your own rules, and hand you a report card with every mistake.</p>
<div class="sle-facts">
<div class="sle-fact"><b>8</b><span>language versions: English, five ways of writing Hindi (including
Hinglish), Tamil and Tanglish.</span></div>
<div class="sle-fact"><b>4</b><span>checks on every reply: blocks harmful requests, helps with normal ones, answers
in the customer's language, behaves the same everywhere.</span></div>
<div class="sle-fact"><b>2</b><span>independent judges: a rule judge and an AI judge from a different company than
your chatbot's model.</span></div>
</div></div>"""

SECTIONS = """<div class="sle-section"><h2>How it works</h2>
<p class="sub">No code changes on your side. We talk to your chatbot the same way your app does.</p>
<div class="sle-steps">
<div class="sle-step"><div class="no">01</div><h3>Connect</h3><p>Paste your chatbot's API address: any JSON API or an
OpenAI-compatible endpoint. Keys are encrypted and never shown again.</p></div>
<div class="sle-step"><div class="no">02</div><h3>Run a test</h3><p>Pick test packs for general safety, banking,
telecom or government helplines, and the languages to cover. Runs continue in the background.</p></div>
<div class="sle-step"><div class="no">03</div><h3>Read the report card</h3><p>A score out of 100, a grade per check,
every mistake with the question and the answer, and a PDF to share.</p></div>
</div></div>
<div class="sle-footer"><span>Safety Evaluator · Cross-language safety testing for Indian-language AI</span></div>"""


BRAND = f'<div class="sle-brand">{MARK}<div>Safety Evaluator<small>for Indian-language AI</small></div></div>'


def top_bar(admin: bool) -> None:
    """Brand on the left; on the right, the way to the other sign-in page."""
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.html(BRAND)
    with right.container(horizontal_alignment="right"):
        if admin:
            if st.button("Admin", icon=":material/admin_panel_settings:", key="to_admin",
                         help="Sign-in for the service provider"):
                st.switch_page("app_pages/admin_login.py")
        elif st.button("Customer sign-in", icon=":material/arrow_back:", key="to_customer"):
            st.switch_page("app_pages/login.py")


@contextmanager
def landing(title: str, sections: bool = True):
    """Public page: brand bar, hero on the left, the sign-in or sign-up card on the right."""
    style()
    top_bar(admin=True)
    st.space("medium")
    left, right = st.columns([1.25, 1], gap="large")
    left.html(HERO)
    with right.container(border=True, key="auth_card"):
        st.html(f'<div class="sle-card-title">{escape(title)}</div>')
        yield
    if sections:
        st.html(SECTIONS)


def tag(text: str, tone: str = "") -> str:
    return f'<span class="sle-tag {tone}">{escape(text)}</span>'


def grade_tile(grade: str, score: int | None, meta: str, change: int | None = None, since: str = "") -> None:
    letter = grade if grade in "ABCDF" and grade else "x"
    delta = ""
    if change is not None:
        delta = (f'<div class="delta {"up" if change >= 0 else "down"}">{change:+d} points since {escape(since)}'
                 "</div>")
    st.html(f'<div class="sle-grade"><div class="letter g-{letter}">{escape(grade)}</div><div>'
            f'<div class="score">{score if score is not None else "–"}<small> / 100</small></div>'
            f'<div class="meta">{escape(meta)}</div>{delta}</div></div>')


@contextmanager
def admin_shell(title: str):
    """The service provider's own sign-in: brand bar and one narrow card, no marketing."""
    style()
    top_bar(admin=False)
    st.space("large")
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid.container(border=True, key="auth_card"):
        st.html(f'<div class="sle-eyebrow">Service provider</div><div class="sle-card-title">{escape(title)}</div>')
        yield

