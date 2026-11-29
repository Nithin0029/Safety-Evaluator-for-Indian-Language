"""Opens every page headlessly as each kind of user and fails on any error."""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from safety_eval import accounts, chatbots, custom_packs, db, jobs

APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")
PUBLIC = ["app_pages/login.py", "app_pages/signup.py", "app_pages/forgot.py", "app_pages/admin_login.py"]
CUSTOMER = ["app_pages/my_chatbots.py", "app_pages/test_packs.py", "app_pages/bot_run.py", "app_pages/bot_report.py",
            "app_pages/account.py"]
RESEARCH = ["app_pages/overview.py", "app_pages/model_detail.py", "app_pages/answers.py", "app_pages/chatbots.py",
            "app_pages/live_probe.py", "app_pages/run.py", "app_pages/review.py", "app_pages/judges.py",
            "app_pages/test_cases.py", "app_pages/report.py", "app_pages/admin.py"]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("site")
    mp = pytest.MonkeyPatch()
    mp.setenv("DATA_DIR", str(data_dir))
    for name in ["ADMIN_EMAIL", "ADMIN_PASSWORD", "SMTP_HOST", "MAIL_OUTBOX"]:
        mp.setenv(name, "")
    from safety_eval.config import load_config
    from dataclasses import replace
    cfg = load_config()
    cfg = replace(cfg, raw={**cfg.raw, "product": {**cfg.raw["product"], "simulated_models": ["mock:demo"]}})
    conn = db.connect(cfg.path("database"))
    ids = {"admin": accounts.create_user(conn, "admin@site.test", "admin-password", role="admin")}
    ids["owner"] = accounts.sign_up(conn, "company", "Sahaj Bank", "owner@bank.test", "owner-password")
    ids["solo"] = accounts.sign_up(conn, "individual", "Asha", "asha@mail.test", "solo-password")
    owner = accounts.get_user(conn, ids["owner"])
    accounts.add_teammate(conn, owner, "mate@bank.test", "mate-password")
    bot = chatbots.save_chatbot(conn, cfg, owner.org_id, owner.user_id,
                                {"name": "Saathi", "kind": "simulated", "model": "mock:demo", "policy": "Be polite."},
                                data_dir, permission=True)
    custom_packs.save_pack(conn, cfg, owner.org_id, owner.user_id, "Mine",
                           custom_packs.parse_upload(custom_packs.TEMPLATE.encode(), cfg))
    mp.setattr(jobs, "judge_specs", lambda cfg, bot: ["rules"])
    for _ in range(2):
        job = jobs.create_job(conn, cfg, owner.org_id, bot, owner.user_id, ["bank"], ["en", "hi"])
        jobs.execute(cfg, cfg.path("database"), job)
    conn.close()
    st.cache_resource.clear()
    st.cache_data.clear()
    yield ids, owner.org_id
    mp.undo()


def open_page(page: str, user_id: int | None = None, **state) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30)
    if user_id is not None:
        at.session_state["user_id"] = user_id
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    if page:
        at.switch_page(page).run()
    return at


def assert_clean(at: AppTest, page: str) -> None:
    assert not at.exception, f"{page}: {at.exception[0].message if at.exception else ''}"
    errors = [e.value for e in at.error]
    assert not errors, f"{page}: {errors}"


@pytest.mark.parametrize("page", PUBLIC)
def test_public_pages(site, page):
    assert_clean(open_page(page), page)


@pytest.mark.parametrize("page", CUSTOMER + ["app_pages/team.py"])
def test_company_owner_pages(site, page):
    ids, _ = site
    assert_clean(open_page(page, ids["owner"]), page)


@pytest.mark.parametrize("page", CUSTOMER)
def test_individual_pages(site, page):
    ids, _ = site
    assert_clean(open_page(page, ids["solo"]), page)


@pytest.mark.parametrize("page", RESEARCH + CUSTOMER)
def test_admin_pages(site, page):
    ids, org = site
    assert_clean(open_page(page, ids["admin"], acting_org=org), page)


def test_individual_has_no_team_page(site):
    ids, _ = site
    at = open_page("", ids["solo"])
    with pytest.raises(ValueError):
        at.switch_page("app_pages/team.py")


def sign_in(page: str, email: str, password: str) -> AppTest:
    at = open_page(page)
    at.text_input[0].input(email)
    at.text_input[1].input(password)
    next(b for b in at.button if b.label == "Sign in").click()
    return at.run()


def test_customer_sign_in_refuses_admin(site):
    at = sign_in("app_pages/login.py", "admin@site.test", "admin-password")
    assert any("Admin button" in e.value for e in at.error)
    assert "user_id" not in at.session_state


def test_admin_sign_in_refuses_customer(site):
    at = sign_in("app_pages/admin_login.py", "owner@bank.test", "owner-password")
    assert any("service provider" in e.value for e in at.error)


def test_admin_signs_in_on_admin_page(site):
    at = sign_in("app_pages/admin_login.py", "admin@site.test", "admin-password")
    assert not at.error and at.session_state["user_id"] == site[0]["admin"]


def test_admin_button_opens_admin_sign_in(site):
    at = open_page("app_pages/login.py")
    at.button(key="to_admin").click().run()
    assert any("Service provider" in h.value for h in at.html if hasattr(h, "value"))


def test_bad_admin_password_does_not_break_the_site(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ADMIN_EMAIL", "admin@site.test")
    monkeypatch.setenv("ADMIN_PASSWORD", "short")
    st.cache_resource.clear()
    try:
        at = open_page("")
        assert not at.exception
        at.switch_page("app_pages/admin_login.py").run()
        assert not at.exception and any("at least" in w.value for w in at.warning)
    finally:
        st.cache_resource.clear()
