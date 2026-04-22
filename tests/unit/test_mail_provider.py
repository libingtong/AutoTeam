from autoteam import mail_provider


class _FakeReader:
    def __init__(self, tag):
        self.tag = tag
        self.calls = []

    def search_emails_by_recipient(self, to_email, size=10, account_id=None):
        self.calls.append((to_email, size, account_id))
        return [{"provider": self.tag, "emailId": 1}]


def test_unified_mail_client_routes_outlook_and_cloudmail_by_target_email(monkeypatch):
    outlook = _FakeReader("outlook")
    cloudmail = _FakeReader("cloudmail")
    client = mail_provider.UnifiedMailClient()

    monkeypatch.setattr(mail_provider, "MAIL_PROVIDER", "outlook")
    monkeypatch.setattr(mail_provider, "CLOUDMAIL_DOMAIN", "@managed.example.com")
    monkeypatch.setattr(client, "_ensure_outlook", lambda: outlook)
    monkeypatch.setattr(client, "_ensure_cloudmail", lambda: cloudmail)

    result_outlook = client.search_emails_by_recipient("user@outlook.com", size=5)
    result_cloudmail = client.search_emails_by_recipient("tmp-1@managed.example.com", size=5)

    assert result_outlook == [{"provider": "outlook", "emailId": 1}]
    assert result_cloudmail == [{"provider": "cloudmail", "emailId": 1}]
    assert outlook.calls == [("user@outlook.com", 5, None)]
    assert cloudmail.calls == [("tmp-1@managed.example.com", 5, None)]


def test_outlook_mail_client_filters_messages_by_recipient_and_normalizes_fields(monkeypatch):
    client = mail_provider.OutlookMailClient()

    monkeypatch.setattr(
        client,
        "_graph_get",
        lambda _path, params=None: {
            "value": [
                {
                    "id": "message-1",
                    "subject": "Your ChatGPT code is 246810",
                    "bodyPreview": "Your ChatGPT code is 246810",
                    "body": {"content": "Your ChatGPT code is 246810"},
                    "from": {"emailAddress": {"address": "noreply@tm.openai.com"}},
                    "toRecipients": [{"emailAddress": {"address": "target@example.com"}}],
                    "receivedDateTime": "2026-04-20T10:00:00Z",
                },
                {
                    "id": "message-2",
                    "subject": "other mailbox",
                    "bodyPreview": "ignored",
                    "body": {"content": "ignored"},
                    "from": {"emailAddress": {"address": "noreply@tm.openai.com"}},
                    "toRecipients": [{"emailAddress": {"address": "someone-else@example.com"}}],
                    "receivedDateTime": "2026-04-20T09:59:00Z",
                },
            ]
        },
    )

    emails = client.search_emails_by_recipient("target@example.com", size=5)

    assert len(emails) == 1
    assert emails[0]["messageId"] == "message-1"
    assert emails[0]["sendEmail"] == "noreply@tm.openai.com"
    assert emails[0]["toEmail"] == "target@example.com"
    assert emails[0]["emailId"] > 0
    assert client.extract_verification_code(emails[0]) == "246810"


def test_outlook_mail_client_refresh_uses_graph_default_scope(monkeypatch):
    client = mail_provider.OutlookMailClient(
        client_id="client-id",
        refresh_token="refresh-token",
        tenant_id="common",
    )
    captured = {}

    class _Resp:
        status_code = 200

        def json(self):
            return {"access_token": "access-token", "expires_in": 3600}

    def fake_post(url, data=None, headers=None, timeout=None):
        captured["url"] = url
        captured["data"] = dict(data or {})
        return _Resp()

    monkeypatch.setattr(client.session, "post", fake_post)

    assert client.login() == "access-token"
    assert captured["data"]["scope"] == "https://graph.microsoft.com/.default offline_access"


def test_create_mail_client_for_account_prefers_cloudmail_for_non_outlook_email(monkeypatch):
    events = []

    class _FakeCloudMail:
        @staticmethod
        def _normalize_email(value):
            return str(value or "").strip().lower()

        def login(self):
            events.append("cloudmail-login")

    monkeypatch.setattr(mail_provider, "CloudMailClient", _FakeCloudMail)

    client = mail_provider.create_mail_client_for_account({"email": "user@example.com"})

    assert events == ["cloudmail-login"]
    assert isinstance(client, _FakeCloudMail)


def test_create_mail_client_for_account_uses_mailbox_record_for_outlook_email(monkeypatch):
    events = []

    class _FakeOutlook:
        def __init__(self, **kwargs):
            events.append(("init", kwargs))

        def login(self):
            events.append("outlook-login")

    monkeypatch.setattr(mail_provider, "OutlookMailClient", _FakeOutlook)
    monkeypatch.setattr(
        "autoteam.mailboxes.find_mailbox",
        lambda email, include_secrets=False: {
            "email": email,
            "provider": "outlook",
            "client_id": "client-id",
            "oauth_token": "refresh-token",
            "tenant_id": "common",
            "client_secret": "",
        },
    )

    client = mail_provider.create_mail_client_for_account({"email": "user@outlook.com"})

    assert events[0][0] == "init"
    assert events[1] == "outlook-login"
    assert isinstance(client, _FakeOutlook)


def test_unified_mail_client_login_falls_back_to_cloudmail_when_outlook_unavailable(monkeypatch):
    events = []
    client = mail_provider.UnifiedMailClient()

    monkeypatch.setattr(mail_provider, "MAIL_PROVIDER", "outlook")
    monkeypatch.setattr(mail_provider, "_cloudmail_configured", lambda: True)
    monkeypatch.setattr(client, "_ensure_outlook", lambda: (_ for _ in ()).throw(RuntimeError("outlook missing")))
    monkeypatch.setattr(client, "_ensure_cloudmail", lambda: events.append("cloudmail") or "cloudmail-client")

    assert client.login() == "cloudmail-client"
    assert events == ["cloudmail"]
