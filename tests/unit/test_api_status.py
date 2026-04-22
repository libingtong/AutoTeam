import json
import sys
from types import SimpleNamespace

import pytest

from autoteam import api
from autoteam.hero_sms import HeroSmsActivation, HeroSmsStatus


def test_get_status_normalizes_main_account_status_from_saved_auth(tmp_path, monkeypatch):
    main_email = "owner@example.com"
    auth_file = tmp_path / "codex-main.json"
    auth_file.write_text(json.dumps({"access_token": "token-main"}), encoding="utf-8")

    monkeypatch.setattr(
        "autoteam.accounts.load_accounts",
        lambda: [
            {
                "email": main_email,
                "status": "exhausted",
                "auth_file": "/app/auths/codex-main.json",
                "last_quota": {
                    "primary_pct": 8,
                    "primary_resets_at": 1710000000,
                    "weekly_pct": 1,
                    "weekly_resets_at": 1710600000,
                },
            }
        ],
    )
    monkeypatch.setattr(api, "_is_main_account_email", lambda email: email == main_email)
    monkeypatch.setattr("autoteam.codex_auth.get_saved_main_auth_file", lambda: str(auth_file))
    monkeypatch.setattr(
        "autoteam.codex_auth.check_codex_quota",
        lambda access_token: (
            "ok",
            {
                "primary_pct": 8,
                "primary_resets_at": 1710000000,
                "weekly_pct": 1,
                "weekly_resets_at": 1710600000,
            },
        ),
    )

    result = api.get_status()

    assert result["quota_cache"][main_email]["primary_pct"] == 8
    assert result["accounts"][0]["is_main_account"] is True
    assert result["accounts"][0]["status"] == "active"
    assert result["summary"] == {
        "active": 1,
        "standby": 0,
        "exhausted": 0,
        "pending": 0,
        "total": 1,
    }


def test_sanitize_account_keeps_exportable_main_account_active_without_live_quota(tmp_path, monkeypatch):
    main_email = "owner@example.com"
    auth_file = tmp_path / "codex-main.json"
    auth_file.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(api, "_is_main_account_email", lambda email: email == main_email)
    monkeypatch.setattr("autoteam.codex_auth.get_saved_main_auth_file", lambda: str(auth_file))

    sanitized = api._sanitize_account(
        {"email": main_email, "status": "exhausted", "auth_file": "/app/auths/missing.json"}
    )

    assert sanitized["is_main_account"] is True
    assert sanitized["status"] == "active"


def test_sanitize_account_detects_plan_type_from_auth_file_name():
    sanitized = api._sanitize_account(
        {
            "email": "user@example.com",
            "status": "standby",
            "auth_file": "/tmp/codex-user@example.com-free-deadbeef.json",
        }
    )

    assert sanitized["plan_type"] == "free"
    assert sanitized["account_type"] == "free"


def test_sanitize_account_auth_file_overrides_stale_plan_type():
    sanitized = api._sanitize_account(
        {
            "email": "user@example.com",
            "status": "active",
            "plan_type": "free",
            "auth_file": "/tmp/codex-user@example.com-team-deadbeef.json",
        }
    )

    assert sanitized["plan_type"] == "team"
    assert sanitized["account_type"] == "team"


def test_sanitize_account_downgrades_free_active_status():
    sanitized = api._sanitize_account(
        {
            "email": "user@example.com",
            "status": "active",
            "plan_type": "free",
        }
    )

    assert sanitized["status"] == "standby"


def test_sanitize_account_downgrades_active_without_auth_type_or_quota():
    sanitized = api._sanitize_account(
        {
            "email": "user@example.com",
            "status": "active",
            "auth_file": None,
            "plan_type": "",
        }
    )

    assert sanitized["status"] == "standby"


def test_sanitize_account_keeps_password_for_dashboard_copy():
    sanitized = api._sanitize_account(
        {
            "email": "user@example.com",
            "password": "secret-123",
            "status": "standby",
        }
    )

    assert sanitized["password"] == "secret-123"


def test_sanitize_account_backfills_password_from_gpt_lookup():
    sanitized = api._sanitize_account(
        {
            "email": "user@example.com",
            "password": "",
            "status": "standby",
        },
        password_lookup={"user@example.com": "ledger-secret"},
    )

    assert sanitized["password"] == "ledger-secret"


def test_post_setup_save_keeps_cpa_url_required_and_generates_api_key(monkeypatch):
    written = {}

    def fake_write_env(key, value):
        written[key] = value

    monkeypatch.setattr("autoteam.setup_wizard._write_env", fake_write_env)
    monkeypatch.setattr("autoteam.setup_wizard._verify_cloudmail", lambda: True)
    monkeypatch.setattr("autoteam.setup_wizard._verify_outlook", lambda: True)
    monkeypatch.setattr("autoteam.setup_wizard._verify_cpa", lambda: True)
    monkeypatch.setattr("autoteam.setup_wizard._verify_hero_sms", lambda: True)
    monkeypatch.setattr("secrets.token_urlsafe", lambda _n: "generated-token")
    monkeypatch.setattr("importlib.reload", lambda module: module)
    monkeypatch.setattr(api, "API_KEY", "")
    monkeypatch.delenv("CPA_URL", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)

    result = api.post_setup_save(
        api.SetupConfig(
            CLOUDMAIL_BASE_URL="http://mail.example.com",
            CLOUDMAIL_EMAIL="admin@example.com",
            CLOUDMAIL_PASSWORD="secret",
            CLOUDMAIL_DOMAIN="@example.com",
            CPA_URL="",
            CPA_KEY="key-1",
            PLAYWRIGHT_PROXY_URL="",
            PLAYWRIGHT_PROXY_BYPASS="",
            API_KEY="",
        )
    )

    assert written["CPA_URL"] == "http://127.0.0.1:8317"
    assert written["API_KEY"] == "generated-token"
    assert result["api_key"] == "generated-token"
    assert api.API_KEY == "generated-token"


def test_post_setup_save_reloads_cpa_sync_module(monkeypatch):
    written = {}
    reloaded_modules = []

    def fake_write_env(key, value):
        written[key] = value

    def fake_reload(module):
        reloaded_modules.append(module.__name__)
        return module

    monkeypatch.setattr("autoteam.setup_wizard._write_env", fake_write_env)
    monkeypatch.setattr("autoteam.setup_wizard._verify_cloudmail", lambda: True)
    monkeypatch.setattr("autoteam.setup_wizard._verify_outlook", lambda: True)
    monkeypatch.setattr("autoteam.setup_wizard._verify_cpa", lambda: True)
    monkeypatch.setattr("autoteam.setup_wizard._verify_hero_sms", lambda: True)
    monkeypatch.setattr("secrets.token_urlsafe", lambda _n: "generated-token")
    monkeypatch.setattr("importlib.reload", fake_reload)
    monkeypatch.setattr(api, "API_KEY", "")

    result = api.post_setup_save(
        api.SetupConfig(
            CLOUDMAIL_BASE_URL="http://mail.example.com",
            CLOUDMAIL_EMAIL="admin@example.com",
            CLOUDMAIL_PASSWORD="secret",
            CLOUDMAIL_DOMAIN="@example.com",
            CPA_URL="http://127.0.0.1:8317",
            CPA_KEY="key-1",
            PLAYWRIGHT_PROXY_URL="",
            PLAYWRIGHT_PROXY_BYPASS="",
            API_KEY="",
        )
    )

    assert result["configured"] is True
    assert "autoteam.config" in reloaded_modules
    assert "autoteam.cloudmail" in reloaded_modules
    assert "autoteam.hero_sms" in reloaded_modules
    assert "autoteam.mail_provider" in reloaded_modules
    assert "autoteam.cpa_sync" in reloaded_modules


def test_post_setup_save_keeps_cloudmail_validation(monkeypatch):
    written = {}

    def fake_write_env(key, value):
        written[key] = value

    monkeypatch.setattr("autoteam.setup_wizard._write_env", fake_write_env)
    monkeypatch.setattr("autoteam.setup_wizard._verify_cloudmail", lambda: False)
    monkeypatch.setattr("autoteam.setup_wizard._verify_outlook", lambda: True)
    monkeypatch.setattr("autoteam.setup_wizard._verify_cpa", lambda: True)
    monkeypatch.setattr("autoteam.setup_wizard._verify_hero_sms", lambda: True)
    monkeypatch.setattr("secrets.token_urlsafe", lambda _n: "generated-token")
    monkeypatch.setattr("importlib.reload", lambda module: module)
    monkeypatch.setattr(api, "API_KEY", "")

    response = api.post_setup_save(
        api.SetupConfig(
            CLOUDMAIL_BASE_URL="http://mail.example.com",
            CLOUDMAIL_EMAIL="admin@example.com",
            CLOUDMAIL_PASSWORD="secret",
            CLOUDMAIL_DOMAIN="@example.com",
            CPA_URL="http://127.0.0.1:8317",
            CPA_KEY="key-1",
            PLAYWRIGHT_PROXY_URL="",
            PLAYWRIGHT_PROXY_BYPASS="",
            API_KEY="",
        )
    )

    assert response.status_code == 400
    assert json.loads(response.body) == {"message": "CloudMail 连接失败", "api_key": "generated-token"}
    assert written["API_KEY"] == "generated-token"


def test_start_server_skips_cloudmail_verification_on_startup(monkeypatch):
    calls = {}

    def fake_check_and_setup(*, interactive, verify_cloudmail):
        calls["check_and_setup"] = {"interactive": interactive, "verify_cloudmail": verify_cloudmail}

    def fake_run(app_obj, host, port, log_level):
        calls["uvicorn_run"] = {
            "app": app_obj,
            "host": host,
            "port": port,
            "log_level": log_level,
        }

    monkeypatch.setattr("autoteam.setup_wizard.check_and_setup", fake_check_and_setup)
    monkeypatch.setattr("autoteam.config.API_KEY", "")
    monkeypatch.setitem(sys.modules, "uvicorn", SimpleNamespace(run=fake_run))

    api.start_server(host="127.0.0.1", port=9001)

    assert calls["check_and_setup"] == {"interactive": True, "verify_cloudmail": False}
    assert calls["uvicorn_run"] == {
        "app": api.app,
        "host": "127.0.0.1",
        "port": 9001,
        "log_level": "info",
    }


def test_get_main_codex_status_auto_finishes_when_auth_code_already_captured(monkeypatch):
    flow = SimpleNamespace(auth_code="captured-code")
    completed = {"status": "completed", "codex": {"in_progress": False, "step": None}}

    monkeypatch.setattr(api, "_main_codex_flow", flow)
    monkeypatch.setattr(api, "_main_codex_step", "code_required")
    monkeypatch.setattr(api, "_finish_main_codex_sync", lambda: completed)

    result = api.get_main_codex_status()

    assert result == {"in_progress": False, "step": None}


def test_get_main_codex_status_auto_finishes_when_callback_page_is_already_reached(monkeypatch):
    flow = SimpleNamespace(auth_code=None, _detect_step=lambda: ("completed", None))
    completed = {"status": "completed", "codex": {"in_progress": False, "step": None}}

    monkeypatch.setattr(api, "_main_codex_flow", flow)
    monkeypatch.setattr(api, "_main_codex_step", "code_required")
    monkeypatch.setattr(api, "_finish_main_codex_sync", lambda: completed)
    monkeypatch.setattr(api._pw_executor, "run", lambda func, *args, **kwargs: func(*args, **kwargs))

    result = api.get_main_codex_status()

    assert result == {"in_progress": False, "step": None}


def test_post_sms_activation_start_returns_activation_payload(monkeypatch):
    class FakeHeroSmsClient:
        def get_number(self, service=None, country=None):
            assert service is None
            assert country is None
            return HeroSmsActivation(
                activation_id="123456789",
                phone_number="+66999999999",
                service="dr",
                country=52,
                raw="ACCESS_NUMBER:123456789:+66999999999",
            )

    monkeypatch.setattr(api, "_hero_sms_client", lambda: FakeHeroSmsClient())

    result = api.post_sms_activation_start()

    assert result["activation_id"] == "123456789"
    assert result["phone_number"] == "+66999999999"
    assert result["country"] == 52


def test_post_sms_activation_wait_returns_status(monkeypatch):
    class FakeHeroSmsClient:
        def wait_for_code(self, activation_id, timeout_seconds=None, poll_interval=None):
            assert activation_id == "9001"
            assert timeout_seconds == 30
            assert poll_interval == 2
            return HeroSmsStatus(
                activation_id="9001",
                status="STATUS_OK",
                code="123456",
                detail="123456",
                raw="STATUS_OK:123456",
            )

    monkeypatch.setattr(api, "_hero_sms_client", lambda: FakeHeroSmsClient())

    result = api.post_sms_activation_wait("9001", api.SmsActivationWaitParams(timeout_seconds=30, poll_interval=2))

    assert result["status"] == "STATUS_OK"
    assert result["code"] == "123456"


def test_sms_session_supports_three_round_reuse(monkeypatch):
    api._sms_sessions.clear()

    class FakeHeroSmsClient:
        def __init__(self):
            self.activation_reads = {"100": 0, "101": 0, "102": 0}

        def get_number(self, service=None, country=None):
            return HeroSmsActivation(
                activation_id="100",
                phone_number="+66999999999",
                service=service or "dr",
                country=country or 52,
                raw="ACCESS_NUMBER:100:+66999999999",
            )

        def get_all_sms(self, activation_id, size=100, page=1):
            del size, page
            self.activation_reads[activation_id] += 1
            if activation_id == "100":
                return [{"id": "sms-1", "code": "111111", "text": "code 111111", "date": "2026-04-21T10:00:00Z"}]
            if activation_id == "101":
                if self.activation_reads[activation_id] == 1:
                    return []
                return [{"id": "sms-2", "code": "222222", "text": "code 222222", "date": "2026-04-21T10:05:00Z"}]
            if activation_id == "102":
                if self.activation_reads[activation_id] == 1:
                    return []
                return [{"id": "sms-3", "code": "333333", "text": "code 333333", "date": "2026-04-21T10:10:00Z"}]
            return []

        def finish_activation(self, activation_id):
            return f"FINISHED:{activation_id}"

        def reactivate(self, activation_id):
            mapping = {
                "100": {"activation_id": "101", "phone_number": "+66999999999"},
                "101": {"activation_id": "102", "phone_number": "+66999999999"},
            }
            return mapping[activation_id]

        poll_timeout = 10
        poll_interval = 0

    fake_client = FakeHeroSmsClient()
    monkeypatch.setattr(api, "_hero_sms_client", lambda: fake_client)
    monkeypatch.setattr("autoteam.api.time.sleep", lambda _n: None)

    started = api.post_sms_activation_start()
    session_id = started["session_id"]

    first_sms = api.post_sms_session_wait(session_id, api.SmsActivationWaitParams(timeout_seconds=1, poll_interval=0))
    assert first_sms["code"] == "111111"

    confirmed = api.post_sms_session_confirm(session_id)
    assert confirmed["completed_uses"] == 1
    assert confirmed["state"] == "ready_reactivate"

    reactivated = api.post_sms_session_reactivate(session_id)
    assert reactivated["activation_id"] == "101"
    assert reactivated["round_index"] == 2

    second_sms = api.post_sms_session_wait(session_id, api.SmsActivationWaitParams(timeout_seconds=1, poll_interval=0))
    assert second_sms["code"] == "222222"
    api.post_sms_session_confirm(session_id)
    api.post_sms_session_reactivate(session_id)

    third_sms = api.post_sms_session_wait(session_id, api.SmsActivationWaitParams(timeout_seconds=1, poll_interval=0))
    assert third_sms["code"] == "333333"

    finished = api.post_sms_session_confirm(session_id)
    assert finished["completed_uses"] == 3
    assert finished["state"] == "completed"


def test_sms_session_ignores_old_messages_after_same_activation_reuse(monkeypatch):
    api._sms_sessions.clear()

    class FakeHeroSmsClient:
        def __init__(self):
            self.reactivated = False
            self.activation_reads = 0

        def get_number(self, service=None, country=None):
            return HeroSmsActivation(
                activation_id="200",
                phone_number="+66999999999",
                service=service or "dr",
                country=country or 52,
                raw="ACCESS_NUMBER:200:+66999999999",
            )

        def get_all_sms(self, activation_id, size=100, page=1):
            del size, page
            assert activation_id == "200"
            self.activation_reads += 1
            messages = [
                {"id": "sms-1", "code": "111111", "text": "first", "date": "2026-04-21T10:00:00Z"},
                {"id": "sms-2", "code": "222222", "text": "second", "date": "2026-04-21T10:05:00Z"},
            ]
            if self.reactivated and self.activation_reads >= 3:
                messages.append({"id": "sms-3", "code": "333333", "text": "third", "date": "2026-04-21T10:10:00Z"})
            return messages

        def finish_activation(self, activation_id):
            return f"FINISHED:{activation_id}"

        def reactivate(self, activation_id):
            self.reactivated = True
            return {"activation_id": activation_id, "phone_number": "+66999999999"}

        poll_timeout = 10
        poll_interval = 0

    fake_client = FakeHeroSmsClient()
    monkeypatch.setattr(api, "_hero_sms_client", lambda: fake_client)
    monkeypatch.setattr("autoteam.api.time.sleep", lambda _n: None)

    session_id = api.post_sms_activation_start()["session_id"]
    first_sms = api.post_sms_session_wait(session_id, api.SmsActivationWaitParams(timeout_seconds=1, poll_interval=0))
    assert first_sms["sms"]["id"] == "sms-2"
    api.post_sms_session_confirm(session_id)
    api.post_sms_session_reactivate(session_id)

    next_sms = api.post_sms_session_wait(session_id, api.SmsActivationWaitParams(timeout_seconds=1, poll_interval=0))
    assert next_sms["sms"]["id"] == "sms-3"


def test_post_admin_login_start_stops_api_when_begin_login_fails(monkeypatch):
    stop_calls = []

    class FakeChatGPTTeamAPI:
        def begin_admin_login(self, email):
            raise RuntimeError("login boom")

        def stop(self):
            stop_calls.append("stopped")

    monkeypatch.setattr("autoteam.chatgpt_api.ChatGPTTeamAPI", FakeChatGPTTeamAPI)
    monkeypatch.setattr(api._pw_executor, "run", lambda func, *args, **kwargs: func(*args, **kwargs))
    if api._playwright_lock.locked():
        api._playwright_lock.release()

    with pytest.raises(api.HTTPException) as exc:
        api.post_admin_login_start(api.AdminEmailParams(email="admin@example.com"))

    assert exc.value.status_code == 400
    assert stop_calls == ["stopped"]
    assert not api._playwright_lock.locked()


def test_post_account_login_uses_account_specific_mail_client(monkeypatch):
    selected_accounts = []
    login_calls = []
    updates = []

    monkeypatch.setattr(
        "autoteam.accounts.load_accounts",
        lambda: [{"email": "user@example.com", "password": "secret", "cloudmail_account_id": 123}],
    )
    monkeypatch.setattr(api, "_is_main_account_email", lambda email: False)
    monkeypatch.setattr(api, "_start_task", lambda command, func, params, *args, **kwargs: {"command": command})
    monkeypatch.setattr(
        "autoteam.mail_provider.create_mail_client_for_account",
        lambda acc: selected_accounts.append(acc["email"]) or object(),
    )
    monkeypatch.setattr(
        "autoteam.codex_auth.login_codex_via_browser",
        lambda email, password, mail_client=None: (
            login_calls.append((email, password, mail_client)) or {"email": email, "plan_type": "free"}
        ),
    )
    monkeypatch.setattr("autoteam.codex_auth.save_auth_file", lambda bundle: "/tmp/auth.json")
    monkeypatch.setattr("autoteam.accounts.update_account", lambda *args, **kwargs: updates.append((args, kwargs)))
    monkeypatch.setattr("autoteam.cpa_sync.sync_to_cpa", lambda: None)

    result = api.post_account_login(api.LoginAccountParams(email="user@example.com"))
    assert result["command"] == "login:user@example.com"

    # 执行 _run 以验证 mail_client 选择逻辑
    run_fn = None

    def capture_start_task(command, func, params, *args, **kwargs):
        nonlocal run_fn
        run_fn = func
        return {"command": command}

    monkeypatch.setattr(api, "_start_task", capture_start_task)
    api.post_account_login(api.LoginAccountParams(email="user@example.com"))
    run_fn()

    assert selected_accounts == ["user@example.com"]
    assert login_calls[0][0] == "user@example.com"
    assert updates[0][0] == ("user@example.com",)
    assert updates[0][1]["plan_type"] == "free"
