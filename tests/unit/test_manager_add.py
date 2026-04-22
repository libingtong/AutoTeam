from types import SimpleNamespace

from autoteam import manager


def test_profile_name_from_email_uses_email_prefix_words():
    assert manager._profile_name_from_email("olivia_davis9179@wenew.club") == "Olivia Davis"
    assert manager._profile_name_from_email("jason.davis-1464@example.com") == "Jason Davis"


def test_random_profile_age_uses_expected_bounds(monkeypatch):
    monkeypatch.setattr(manager.random, "randint", lambda start, end: 33)

    assert manager._random_profile_age() == 33


class _FakeMailClient:
    def create_temp_email(self):
        return 9, "tmp-user@example.com"

    def delete_account(self, _account_id):
        raise AssertionError("should not delete successful account")


class _FakeChatGPT:
    def __init__(self):
        self.browser = True
        self.started = 0
        self.stopped = 0

    def start(self):
        self.browser = True
        self.started += 1

    def stop(self):
        self.browser = False
        self.stopped += 1


def test_create_account_direct_records_gpt_ledger_even_when_codex_login_fails(monkeypatch):
    recorded = []
    updated = []
    added = []

    monkeypatch.setattr("uuid.uuid4", lambda: SimpleNamespace(hex="1234567890abcdef"))
    monkeypatch.setattr(manager, "_register_direct_once", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(manager, "login_codex_via_browser", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        manager,
        "add_account",
        lambda email, password, cloudmail_account_id=None: added.append((email, password, cloudmail_account_id)),
    )
    monkeypatch.setattr(
        manager,
        "record_gpt_account",
        lambda email, password, **kwargs: recorded.append((email, password, kwargs)),
    )
    monkeypatch.setattr(
        manager,
        "update_account",
        lambda email, **kwargs: updated.append((email, kwargs)),
    )

    result = manager.create_account_direct(_FakeMailClient())

    assert result == "tmp-user@example.com"
    assert added == [("tmp-user@example.com", "Tmp_1234567890abcd!A", 9)]
    assert recorded == [
        (
            "tmp-user@example.com",
            "Tmp_1234567890abcd!A",
            {"source": "direct_register"},
        )
    ]
    assert updated == [
        (
            "tmp-user@example.com",
            {"status": manager.STATUS_STANDBY},
        )
    ]


def test_create_account_direct_marks_free_codex_login_as_standby(monkeypatch):
    updated = []

    monkeypatch.setattr("uuid.uuid4", lambda: SimpleNamespace(hex="1234567890abcdef"))
    monkeypatch.setattr(manager, "_register_direct_once", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(
        manager,
        "login_codex_via_browser",
        lambda *_args, **_kwargs: {"email": "tmp-user@example.com", "plan_type": "free"},
    )
    monkeypatch.setattr(manager, "save_auth_file", lambda _bundle: "/tmp/auth.json")
    monkeypatch.setattr(manager, "add_account", lambda *args, **kwargs: None)
    monkeypatch.setattr(manager, "record_gpt_account", lambda *args, **kwargs: None)
    monkeypatch.setattr(manager, "update_account", lambda email, **kwargs: updated.append((email, kwargs)))

    result = manager.create_account_direct(_FakeMailClient())

    assert result == "tmp-user@example.com"
    assert updated[-1] == (
        "tmp-user@example.com",
        {
            "status": manager.STATUS_STANDBY,
            "auth_file": "/tmp/auth.json",
            "plan_type": "free",
            "last_active_at": updated[-1][1]["last_active_at"],
        },
    )


def test_sync_account_states_keeps_free_accounts_out_of_active(monkeypatch):
    saved = {}

    class _FakeChatGPTForSync:
        browser = True

        def _api_fetch(self, method, path):
            assert method == "GET"
            assert path.endswith("/users")
            return {"status": 200, "body": '{"items":[{"email":"free@example.com"}]}'}

    monkeypatch.setattr(manager, "get_chatgpt_account_id", lambda: "acct-1")
    monkeypatch.setattr(
        manager,
        "load_accounts",
        lambda: [{"email": "free@example.com", "status": manager.STATUS_ACTIVE, "plan_type": "free"}],
    )
    monkeypatch.setattr(manager, "save_accounts", lambda accounts: saved.setdefault("accounts", accounts))
    monkeypatch.setattr("autoteam.config.CLOUDMAIL_DOMAIN", "@example.com")

    manager.sync_account_states(chatgpt_api=_FakeChatGPTForSync())

    assert saved["accounts"][0]["status"] == manager.STATUS_STANDBY


def test_sync_account_states_downgrades_active_without_auth_or_type(monkeypatch):
    saved = {}

    class _FakeChatGPTForSync:
        browser = True

        def _api_fetch(self, method, path):
            assert method == "GET"
            assert path.endswith("/users")
            return {"status": 200, "body": '{"items":[{"email":"stale@example.com"}]}'}

    monkeypatch.setattr(manager, "get_chatgpt_account_id", lambda: "acct-1")
    monkeypatch.setattr(
        manager,
        "load_accounts",
        lambda: [{"email": "stale@example.com", "status": manager.STATUS_ACTIVE, "auth_file": None, "plan_type": ""}],
    )
    monkeypatch.setattr(manager, "save_accounts", lambda accounts: saved.setdefault("accounts", accounts))
    monkeypatch.setattr("autoteam.config.CLOUDMAIL_DOMAIN", "@example.com")

    manager.sync_account_states(chatgpt_api=_FakeChatGPTForSync())

    assert saved["accounts"][0]["status"] == manager.STATUS_STANDBY


def test_sync_account_states_reconciles_stale_plan_type_from_auth_file(monkeypatch, tmp_path):
    saved = {}
    auth_file = tmp_path / "codex-user@example.com-team-deadbeef.json"
    auth_file.write_text("{}", encoding="utf-8")

    class _FakeChatGPTForSync:
        browser = True

        def _api_fetch(self, method, path):
            assert method == "GET"
            assert path.endswith("/users")
            return {"status": 200, "body": '{"items":[{"email":"user@example.com"}]}'}

    monkeypatch.setattr(manager, "get_chatgpt_account_id", lambda: "acct-1")
    monkeypatch.setattr(
        manager,
        "load_accounts",
        lambda: [
            {
                "email": "user@example.com",
                "status": manager.STATUS_ACTIVE,
                "plan_type": "free",
                "auth_file": str(auth_file),
            }
        ],
    )
    monkeypatch.setattr(manager, "save_accounts", lambda accounts: saved.setdefault("accounts", accounts))
    monkeypatch.setattr("autoteam.config.CLOUDMAIL_DOMAIN", "@example.com")

    manager.sync_account_states(chatgpt_api=_FakeChatGPTForSync())

    assert saved["accounts"][0]["plan_type"] == "team"


def test_create_account_via_invite_records_gpt_ledger_on_success(monkeypatch):
    chatgpt = _FakeChatGPT()
    recorded = []
    added = []

    monkeypatch.setattr("uuid.uuid4", lambda: SimpleNamespace(hex="1234567890abcdef"))
    monkeypatch.setattr(
        manager,
        "add_account",
        lambda email, password, cloudmail_account_id=None: added.append((email, password, cloudmail_account_id)),
    )
    monkeypatch.setattr(manager, "invite_to_team", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(
        manager, "_wait_for_invite_link", lambda *_args, **_kwargs: "https://chatgpt.com/auth/login?invite=1"
    )
    monkeypatch.setattr(manager, "_complete_registration", lambda *_args, **_kwargs: "tmp-user@example.com")
    monkeypatch.setattr(
        manager,
        "load_accounts",
        lambda: [{"email": "tmp-user@example.com", "auth_file": "auths/codex-user.json"}],
    )
    monkeypatch.setattr(
        manager,
        "record_gpt_account",
        lambda email, password, **kwargs: recorded.append((email, password, kwargs)),
    )

    result = manager.create_account_via_invite(chatgpt, _FakeMailClient())

    assert result == "tmp-user@example.com"
    assert added == [("tmp-user@example.com", "Tmp_1234567890abcd!A", 9)]
    assert recorded[0][0] == "tmp-user@example.com"
    assert recorded[0][1] == "Tmp_1234567890abcd!A"
    assert recorded[0][2]["source"] == "invite_register"
    assert recorded[0][2]["auth_file"] == "auths/codex-user.json"
    assert "codex_login_at" in recorded[0][2]
    assert chatgpt.stopped == 1


def test_generated_default_signup_password_has_minimum_length():
    password = "Tmp_1234567890abcd!A"

    assert len(password) >= 12


def test_create_new_account_uses_outlook_mailbox_pool_before_cloudmail(monkeypatch):
    mailbox = {
        "email": "user@outlook.com",
        "password": "secret",
        "provider": "outlook",
        "client_id": "client-id",
        "oauth_token": "refresh-token",
    }
    events = []

    monkeypatch.setattr(manager, "_get_account_create_strategy", lambda: "direct")
    monkeypatch.setattr(manager, "_check_pending_invites", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(manager, "_use_outlook_mailbox_pool", lambda: True)
    monkeypatch.setattr(manager, "_select_outlook_mailbox_for_signup", lambda: mailbox)
    monkeypatch.setattr(
        manager,
        "create_account_from_mailbox_pool",
        lambda item: events.append(("mailbox-pool", item["email"])) or item["email"],
    )
    monkeypatch.setattr(
        manager,
        "create_account_direct",
        lambda *_args, **_kwargs: events.append(("cloudmail", None)) or None,
    )

    result = manager.create_new_account(chatgpt_api=None, mail_client=None)

    assert result == "user@outlook.com"
    assert events == [("mailbox-pool", "user@outlook.com")]


def test_create_new_account_uses_invite_strategy_before_direct_cloudmail(monkeypatch):
    events = []

    monkeypatch.setattr(manager, "_get_account_create_strategy", lambda: "invite_first")
    monkeypatch.setattr(manager, "_check_pending_invites", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(manager, "_use_outlook_mailbox_pool", lambda: False)
    monkeypatch.setattr(
        manager,
        "create_account_via_invite",
        lambda *_args, **_kwargs: events.append(("invite", None)) or "tmp-user@example.com",
    )
    monkeypatch.setattr(
        manager,
        "create_account_direct",
        lambda *_args, **_kwargs: events.append(("direct", None)) or None,
    )

    result = manager.create_new_account(chatgpt_api=None, mail_client=object())

    assert result == "tmp-user@example.com"
    assert events == [("invite", None)]


def test_create_new_account_invite_first_resumes_pending_without_existing_browser(monkeypatch):
    events = []

    class _FakeChatGPT:
        def __init__(self):
            self.browser = False
            self.started = 0
            self.stopped = 0

        def start(self):
            self.browser = True
            self.started += 1

        def stop(self):
            self.browser = False
            self.stopped += 1

    created = []

    monkeypatch.setattr(manager, "_get_account_create_strategy", lambda: "invite_first")
    monkeypatch.setattr(manager, "_use_outlook_mailbox_pool", lambda: False)
    monkeypatch.setattr(manager, "ChatGPTTeamAPI", lambda: created.append(_FakeChatGPT()) or created[-1])
    monkeypatch.setattr(
        manager,
        "_check_pending_invites",
        lambda api, _mail_client: events.append(("pending", api.browser)) or ["pending@example.com"],
    )
    monkeypatch.setattr(
        manager,
        "create_account_via_invite",
        lambda *_args, **_kwargs: events.append(("invite", None)) or None,
    )

    result = manager.create_new_account(chatgpt_api=None, mail_client=object())

    assert result == "pending@example.com"
    assert events == [("pending", True)]
    assert len(created) == 1
    assert created[0].started == 1
    assert created[0].stopped == 1


def test_create_new_account_uses_outlook_mailbox_pool_invite_strategy(monkeypatch):
    mailbox = {
        "email": "user@outlook.com",
        "password": "secret",
        "provider": "outlook",
        "client_id": "client-id",
        "oauth_token": "refresh-token",
    }
    events = []

    monkeypatch.setattr(manager, "_get_account_create_strategy", lambda: "invite_first")
    monkeypatch.setattr(manager, "_check_pending_invites", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(manager, "_use_outlook_mailbox_pool", lambda: True)
    monkeypatch.setattr(manager, "_select_outlook_mailbox_for_signup", lambda: mailbox)
    monkeypatch.setattr(
        manager,
        "create_account_from_mailbox_pool_via_invite",
        lambda _chatgpt, item: events.append(("mailbox-pool-invite", item["email"])) or item["email"],
    )
    monkeypatch.setattr(
        manager,
        "create_account_from_mailbox_pool",
        lambda item: events.append(("mailbox-pool-direct", item["email"])) or None,
    )

    result = manager.create_new_account(chatgpt_api=None, mail_client=None)

    assert result == "user@outlook.com"
    assert events == [("mailbox-pool-invite", "user@outlook.com")]


def test_create_account_from_mailbox_pool_records_gpt_ledger_even_when_codex_login_fails(monkeypatch):
    mailbox = {
        "email": "user@outlook.com",
        "password": "secret",
        "provider": "outlook",
        "client_id": "client-id",
        "oauth_token": "refresh-token",
    }
    recorded = []
    updated = []
    added = []

    monkeypatch.setattr(manager, "create_mail_client_for_account", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(manager, "_register_direct_once", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(manager, "login_codex_via_browser", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        manager,
        "add_account",
        lambda email, password, cloudmail_account_id=None: added.append((email, password, cloudmail_account_id)),
    )
    monkeypatch.setattr(
        manager,
        "record_gpt_account",
        lambda email, password, **kwargs: recorded.append((email, password, kwargs)),
    )
    monkeypatch.setattr(
        manager,
        "update_account",
        lambda email, **kwargs: updated.append((email, kwargs)),
    )

    result = manager.create_account_from_mailbox_pool(mailbox)

    assert result == "user@outlook.com"
    assert added == [("user@outlook.com", "secret", None)]
    assert recorded == [
        ("user@outlook.com", "secret", {"source": "mailbox_pool"}),
    ]
    assert updated == [
        ("user@outlook.com", {"status": manager.STATUS_STANDBY}),
    ]
