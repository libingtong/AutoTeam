from autoteam import invite


class _HiddenLocator:
    @property
    def first(self):
        return self

    def is_visible(self, timeout=None):
        return False

    def all(self):
        return []


class _FakePage:
    def __init__(self, url="https://auth.openai.com/log-in-or-create-account"):
        self.url = url

    def goto(self, url, wait_until=None, timeout=None):
        self.url = url

    def locator(self, selector):
        return _HiddenLocator()


def test_detect_invite_register_step_treats_auth_login_as_email():
    page = _FakePage()

    assert invite._detect_invite_register_step(page) == "email"


def test_register_with_invite_stops_when_email_step_is_unknown(monkeypatch):
    events = []

    monkeypatch.setattr(invite, "wait_for_cloudflare", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(invite, "screenshot", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(invite, "find_and_click", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(invite, "find_visible", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        invite,
        "_wait_for_invite_register_step",
        lambda *_args, **_kwargs: "unknown",
    )
    monkeypatch.setattr(
        invite,
        "_capture_invite_step_debug",
        lambda *_args, **_kwargs: events.append("debug") or {"path": "screenshots/debug.json", "payload": {}},
    )
    monkeypatch.setattr(invite.time, "sleep", lambda *_args, **_kwargs: None)

    class _MailClient:
        def search_emails_by_recipient(self, *_args, **_kwargs):
            raise AssertionError("should stop before polling verification email")

    result, password = invite.register_with_invite(
        _FakePage(),
        "https://auth.openai.com/log-in-or-create-account",
        "mia_brown7129@wenew.club",
        _MailClient(),
        password="Tmp_test_password!A",
    )

    assert result is False
    assert password == "Tmp_test_password!A"
    assert events == ["debug"]


def test_log_invite_step_failure_emits_payload(monkeypatch):
    messages = []

    monkeypatch.setattr(
        invite,
        "_capture_invite_step_debug",
        lambda *_args, **_kwargs: {
            "path": "screenshots/debug.json",
            "payload": {
                "url": "https://auth.openai.com/log-in-or-create-account",
                "title": "Log in",
                "body_excerpt": "continue with email",
                "active_element": {"tag": "button"},
                "interactive": [{"tag": "button", "text": "Continue", "attrs": {}}],
            },
        },
    )
    monkeypatch.setattr(invite.logger, "warning", lambda message, payload: messages.append(payload))

    page = _FakePage()
    invite._log_invite_step_failure(page, "reg_03_unknown_email_step", "unable_to_classify", expected_step="email")

    assert len(messages) == 1
    assert '"reason": "unable_to_classify"' in messages[0]
    assert '"debug_path": "screenshots/debug.json"' in messages[0]
    assert '"expected_step": "email"' in messages[0]
