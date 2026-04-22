import time

from autoteam import accounts


def test_add_and_update_account_persists_data(tmp_path, monkeypatch):
    accounts_file = tmp_path / "accounts.json"
    monkeypatch.setattr(accounts, "ACCOUNTS_FILE", accounts_file)
    monkeypatch.setattr(accounts, "get_admin_email", lambda: "")

    accounts.add_account("user@example.com", "secret", cloudmail_account_id=123)
    created = accounts.load_accounts()

    assert len(created) == 1
    assert created[0]["email"] == "user@example.com"
    assert created[0]["cloudmail_account_id"] == 123
    assert created[0]["status"] == accounts.STATUS_PENDING

    updated = accounts.update_account("user@example.com", status=accounts.STATUS_ACTIVE, auth_file="auth.json")

    assert updated["status"] == accounts.STATUS_ACTIVE
    assert updated["auth_file"] == "auth.json"
    assert accounts.load_accounts()[0]["auth_file"] == "auth.json"


def test_get_active_accounts_excludes_main_account(tmp_path, monkeypatch):
    accounts_file = tmp_path / "accounts.json"
    monkeypatch.setattr(accounts, "ACCOUNTS_FILE", accounts_file)
    monkeypatch.setattr(accounts, "get_admin_email", lambda: "owner@example.com")

    accounts.save_accounts(
        [
            {"email": "owner@example.com", "status": accounts.STATUS_ACTIVE},
            {"email": "member@example.com", "status": accounts.STATUS_ACTIVE},
            {"email": "standby@example.com", "status": accounts.STATUS_STANDBY},
        ]
    )

    active = accounts.get_active_accounts()

    assert [item["email"] for item in active] == ["member@example.com"]


def test_get_standby_accounts_orders_recovered_first_and_skips_main_account(tmp_path, monkeypatch):
    accounts_file = tmp_path / "accounts.json"
    monkeypatch.setattr(accounts, "ACCOUNTS_FILE", accounts_file)
    monkeypatch.setattr(accounts, "get_admin_email", lambda: "owner@example.com")

    now = time.time()
    accounts.save_accounts(
        [
            {
                "email": "owner@example.com",
                "status": accounts.STATUS_STANDBY,
                "quota_resets_at": None,
                "quota_exhausted_at": None,
            },
            {
                "email": "ready@example.com",
                "status": accounts.STATUS_STANDBY,
                "quota_resets_at": now - 60,
                "quota_exhausted_at": now - 120,
            },
            {
                "email": "later@example.com",
                "status": accounts.STATUS_STANDBY,
                "quota_resets_at": now + 600,
                "quota_exhausted_at": now - 30,
            },
            {
                "email": "always@example.com",
                "status": accounts.STATUS_STANDBY,
                "quota_resets_at": None,
                "quota_exhausted_at": None,
            },
        ]
    )

    standby = accounts.get_standby_accounts()

    assert [item["email"] for item in standby] == [
        "always@example.com",
        "ready@example.com",
        "later@example.com",
    ]
    assert standby[0]["_quota_recovered"] is True
    assert standby[1]["_quota_recovered"] is True
    assert standby[2]["_quota_recovered"] is False
    assert accounts.get_next_reusable_account()["email"] == "always@example.com"


def test_record_gpt_account_persists_separate_ledger_and_export(tmp_path, monkeypatch):
    gpt_accounts_file = tmp_path / "gpt_accounts.json"
    monkeypatch.setattr(accounts, "GPT_ACCOUNTS_FILE", gpt_accounts_file)

    accounts.record_gpt_account("user@example.com", "secret", source="direct_register")

    created = accounts.load_gpt_accounts()

    assert created == [
        {
            "email": "user@example.com",
            "password": "secret",
            "source": "direct_register",
            "created_at": created[0]["created_at"],
            "last_registered_at": created[0]["last_registered_at"],
            "auth_file": None,
            "last_codex_login_at": None,
        }
    ]
    assert accounts.export_gpt_accounts_text() == "user@example.com----secret"


def test_record_gpt_account_blank_password_does_not_overwrite_existing_password(tmp_path, monkeypatch):
    gpt_accounts_file = tmp_path / "gpt_accounts.json"
    monkeypatch.setattr(accounts, "GPT_ACCOUNTS_FILE", gpt_accounts_file)

    accounts.record_gpt_account("user@example.com", "secret", source="direct_register")
    accounts.record_gpt_account(
        "user@example.com",
        "",
        source="manual_oauth",
        auth_file="/tmp/auth.json",
        codex_login_at=123.0,
    )

    saved = accounts.load_gpt_accounts()

    assert len(saved) == 1
    assert saved[0]["password"] == "secret"
    assert saved[0]["source"] == "manual_oauth"
    assert saved[0]["auth_file"] == "/tmp/auth.json"
    assert saved[0]["last_codex_login_at"] == 123.0
