from autoteam import api


def test_get_gpt_accounts_returns_sorted_ledger(monkeypatch):
    monkeypatch.setattr(
        "autoteam.accounts.load_gpt_accounts",
        lambda: [
            {
                "email": "older@example.com",
                "password": "older-pass",
                "source": "direct_register",
                "created_at": 1,
                "last_registered_at": 2,
                "auth_file": None,
                "last_codex_login_at": None,
            },
            {
                "email": "newer@example.com",
                "password": "newer-pass",
                "source": "manual_oauth",
                "created_at": 3,
                "last_registered_at": 4,
                "auth_file": "/tmp/auth.json",
                "last_codex_login_at": 5,
            },
        ],
    )

    result = api.get_gpt_accounts()

    assert [item["email"] for item in result] == ["newer@example.com", "older@example.com"]
    assert result[0]["password"] == "newer-pass"
    assert result[0]["auth_file"] == "/tmp/auth.json"


def test_export_gpt_accounts_returns_text_payload(monkeypatch):
    monkeypatch.setattr(
        "autoteam.accounts.load_gpt_accounts",
        lambda: [{"email": "user@example.com", "password": "secret"}],
    )
    monkeypatch.setattr(
        "autoteam.accounts.export_gpt_accounts_text",
        lambda: "user@example.com----secret",
    )

    result = api.export_gpt_accounts()

    assert result["count"] == 1
    assert result["content"] == "user@example.com----secret"
    assert result["format"] == "email----password"
    assert result["filename"].startswith("gpt-accounts-")
