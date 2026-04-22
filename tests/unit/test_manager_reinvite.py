import types

from autoteam import accounts, manager


def test_reinvite_account_invites_old_account_before_oauth_login_when_absent(monkeypatch):
    events = []
    updates = []

    monkeypatch.setattr(manager, "fetch_team_state", lambda _chatgpt: ([], []))
    monkeypatch.setattr(
        manager,
        "invite_to_team",
        lambda _chatgpt, email, seat_type="default": events.append(("invite", email, seat_type)) or True,
    )
    monkeypatch.setattr(
        manager,
        "login_codex_via_browser",
        lambda email, password, mail_client=None: (
            events.append(("login", email))
            or {
                "email": email,
                "access_token": "token-1",
                "refresh_token": "refresh-1",
                "plan_type": "team",
            }
        ),
    )
    monkeypatch.setattr(manager, "save_auth_file", lambda bundle: f"/tmp/{bundle['email']}.json")
    monkeypatch.setattr(
        manager,
        "update_account",
        lambda email, **kwargs: updates.append((email, kwargs)),
    )
    monkeypatch.setattr(manager.time, "time", lambda: 1234567890)

    result = manager.reinvite_account(
        types.SimpleNamespace(browser=True, stop=lambda: events.append(("stop", None))),
        None,
        {"email": "tmp-user@example.com", "password": "secret"},
    )

    assert result is True
    assert events == [
        ("invite", "tmp-user@example.com", "default"),
        ("stop", None),
        ("login", "tmp-user@example.com"),
    ]
    assert updates == [
        (
            "tmp-user@example.com",
            {
                "status": accounts.STATUS_ACTIVE,
                "last_active_at": 1234567890,
                "auth_file": "/tmp/tmp-user@example.com.json",
            },
        )
    ]


def test_reinvite_account_skips_invite_when_old_account_already_in_team(monkeypatch):
    updates = []
    events = []

    monkeypatch.setattr(
        manager,
        "fetch_team_state",
        lambda _chatgpt: ([{"email": "tmp-user@example.com"}], []),
    )
    monkeypatch.setattr(
        manager,
        "invite_to_team",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("should not invite existing team member")),
    )
    monkeypatch.setattr(
        manager,
        "login_codex_via_browser",
        lambda email, password, mail_client=None: (
            events.append(("login", email))
            or {
                "email": email,
                "access_token": "token-1",
                "refresh_token": "refresh-1",
                "plan_type": "team",
            }
        ),
    )
    monkeypatch.setattr(manager, "save_auth_file", lambda bundle: f"/tmp/{bundle['email']}.json")
    monkeypatch.setattr(
        manager,
        "update_account",
        lambda email, **kwargs: updates.append((email, kwargs)),
    )
    monkeypatch.setattr(manager.time, "time", lambda: 1234567890)

    result = manager.reinvite_account(
        types.SimpleNamespace(browser=True, stop=lambda: events.append(("stop", None))),
        None,
        {"email": "tmp-user@example.com", "password": ""},
    )

    assert result is True
    assert events == [("stop", None), ("login", "tmp-user@example.com")]
    assert updates == [
        (
            "tmp-user@example.com",
            {
                "status": accounts.STATUS_ACTIVE,
                "last_active_at": 1234567890,
                "auth_file": "/tmp/tmp-user@example.com.json",
            },
        )
    ]


def test_reinvite_account_marks_standby_when_invite_fails(monkeypatch):
    updates = []

    monkeypatch.setattr(manager, "fetch_team_state", lambda _chatgpt: ([], []))
    monkeypatch.setattr(manager, "invite_to_team", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(
        manager,
        "login_codex_via_browser",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("should not login after invite failure")),
    )
    monkeypatch.setattr(
        manager,
        "update_account",
        lambda email, **kwargs: updates.append((email, kwargs)),
    )

    result = manager.reinvite_account(
        types.SimpleNamespace(browser=False),
        None,
        {"email": "tmp-user@example.com", "password": ""},
    )

    assert result is False
    assert updates == [("tmp-user@example.com", {"status": accounts.STATUS_STANDBY})]


def test_reinvite_account_marks_standby_when_oauth_login_returns_non_team(monkeypatch):
    updates = []

    monkeypatch.setattr(manager, "fetch_team_state", lambda _chatgpt: ([{"email": "tmp-user@example.com"}], []))
    monkeypatch.setattr(
        manager,
        "login_codex_via_browser",
        lambda email, password, mail_client=None: {
            "email": email,
            "access_token": "token-1",
            "refresh_token": "refresh-1",
            "plan_type": "free",
        },
    )
    monkeypatch.setattr(
        manager,
        "update_account",
        lambda email, **kwargs: updates.append((email, kwargs)),
    )

    result = manager.reinvite_account(
        types.SimpleNamespace(browser=False),
        None,
        {"email": "tmp-user@example.com", "password": ""},
    )

    assert result is False
    assert updates == [("tmp-user@example.com", {"status": accounts.STATUS_STANDBY})]
