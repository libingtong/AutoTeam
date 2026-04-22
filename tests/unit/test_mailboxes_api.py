from autoteam import api, mailboxes


def _configure_store(tmp_path, monkeypatch):
    monkeypatch.setattr(mailboxes, "MAILBOXES_FILE", tmp_path / "mailboxes.json")
    monkeypatch.setattr(mailboxes, "MAILBOX_SECRETS_FILE", tmp_path / "mailbox_secrets.json")


def test_post_mailbox_import_preview_masks_secrets_and_marks_existing(tmp_path, monkeypatch):
    _configure_store(tmp_path, monkeypatch)
    mailboxes.upsert_mailbox(
        {
            "email": "existing@outlook.com",
            "provider": "outlook",
            "password": "oldpass",
            "client_id": "client-old",
            "oauth_token": "old-token-value",
            "tenant_id": "common",
        }
    )

    result = api.post_mailbox_import_preview(
        api.MailboxImportPreviewParams(
            content=(
                "existing@outlook.com----newpass----client-new----refresh-token-new\n"
                "bad-line\n"
                "existing@outlook.com----dup----client-dup----refresh-token-dup\n"
            )
        )
    )

    assert result["valid_count"] == 1
    assert result["invalid_count"] == 1
    assert result["duplicates_in_input"] == [{"email": "existing@outlook.com", "line_numbers": [1, 3]}]
    assert result["mailboxes"][0]["exists"] is True
    assert result["mailboxes"][0]["masked_oauth_token"].startswith("refres")
    assert "oauth_token" not in result["mailboxes"][0]


def test_post_mailbox_import_commit_respects_overwrite_flag(tmp_path, monkeypatch):
    _configure_store(tmp_path, monkeypatch)
    mailboxes.upsert_mailbox(
        {
            "email": "user@outlook.com",
            "provider": "outlook",
            "password": "oldpass",
            "client_id": "client-old",
            "oauth_token": "old-token",
            "tenant_id": "common",
        }
    )

    payload = api.MailboxImportCommitParams(
        content="user@outlook.com----newpass----client-new----new-token",
        overwrite_existing=False,
    )
    skipped = api.post_mailbox_import_commit(payload)
    assert skipped["skipped"] == 1
    assert mailboxes.find_mailbox("user@outlook.com", include_secrets=True)["oauth_token"] == "old-token"

    payload.overwrite_existing = True
    updated = api.post_mailbox_import_commit(payload)
    saved = mailboxes.find_mailbox("user@outlook.com", include_secrets=True)

    assert updated["updated"] == 1
    assert saved["password"] == "newpass"
    assert saved["client_id"] == "client-new"
    assert saved["oauth_token"] == "new-token"


def test_post_mailbox_validate_updates_status(tmp_path, monkeypatch):
    _configure_store(tmp_path, monkeypatch)
    mailboxes.upsert_mailbox(
        {
            "email": "user@outlook.com",
            "provider": "outlook",
            "password": "pass",
            "client_id": "client-id",
            "oauth_token": "refresh-token",
            "tenant_id": "common",
        }
    )

    class _FakeClient:
        def login(self):
            return "access-token"

        def probe_mailbox_access(self):
            return {"ok": True, "count": 0}

        def get_mailbox_profile(self):
            return {"mail": "user@outlook.com", "display_name": "User"}

    monkeypatch.setattr(api, "_outlook_client_for_mailbox", lambda mailbox: _FakeClient())

    result = api.post_mailbox_validate("user@outlook.com")
    saved = mailboxes.find_mailbox("user@outlook.com", include_secrets=True)

    assert result["mailbox"]["status"] == "valid"
    assert saved["status"] == mailboxes.MAILBOX_STATUS_VALID
    assert saved["last_valid_at"] is not None


def test_post_mailbox_validate_succeeds_when_me_profile_falls_back_to_token_claims(tmp_path, monkeypatch):
    _configure_store(tmp_path, monkeypatch)
    mailboxes.upsert_mailbox(
        {
            "email": "user@outlook.com",
            "provider": "outlook",
            "password": "pass",
            "client_id": "client-id",
            "oauth_token": "refresh-token",
            "tenant_id": "common",
        }
    )

    class _FakeClient:
        def login(self):
            return "access-token"

        def probe_mailbox_access(self):
            return {"ok": True, "count": 0}

        def get_mailbox_profile(self):
            return {"mail": "user@outlook.com", "display_name": "", "source": "token_claims"}

    monkeypatch.setattr(api, "_outlook_client_for_mailbox", lambda mailbox: _FakeClient())

    result = api.post_mailbox_validate("user@outlook.com")

    assert result["profile"]["source"] == "token_claims"
    assert result["probe"]["ok"] is True


def test_post_mailbox_extract_code_updates_last_code(tmp_path, monkeypatch):
    _configure_store(tmp_path, monkeypatch)
    mailboxes.upsert_mailbox(
        {
            "email": "user@outlook.com",
            "provider": "outlook",
            "password": "pass",
            "client_id": "client-id",
            "oauth_token": "refresh-token",
            "tenant_id": "common",
        }
    )

    class _FakeClient:
        def list_inbox_emails(self, size=10):
            return [
                {
                    "emailId": 1713600000000,
                    "sendEmail": "noreply@tm.openai.com",
                    "subject": "Your ChatGPT code is 654321",
                    "text": "Your ChatGPT code is 654321",
                    "receivedDateTime": "2026-04-20T12:00:00Z",
                }
            ]

        def extract_verification_code(self, email_data):
            return "654321"

    monkeypatch.setattr(api, "_outlook_client_for_mailbox", lambda mailbox: _FakeClient())
    monkeypatch.setattr(api.time, "time", lambda: 1713600300.0)

    result = api.post_mailbox_extract_code(
        "user@outlook.com",
        api.MailboxExtractParams(sender_keyword="openai", subject_keyword="", within_minutes=30, max_messages=10),
    )
    saved = mailboxes.find_mailbox("user@outlook.com", include_secrets=True)

    assert result["code"] == "654321"
    assert saved["last_code"] == "654321"
    assert saved["status"] == mailboxes.MAILBOX_STATUS_VALID


def test_post_mailbox_extract_code_ignores_recipient_alias_mismatch(tmp_path, monkeypatch):
    _configure_store(tmp_path, monkeypatch)
    mailboxes.upsert_mailbox(
        {
            "email": "user@outlook.com",
            "provider": "outlook",
            "password": "pass",
            "client_id": "client-id",
            "oauth_token": "refresh-token",
            "tenant_id": "common",
        }
    )

    class _FakeClient:
        def list_inbox_emails(self, size=10):
            return [
                {
                    "emailId": 1713600000000,
                    "sendEmail": "noreply@tm.openai.com",
                    "subject": "Your ChatGPT code is 112233",
                    "text": "Your ChatGPT code is 112233",
                    "toEmail": "alias@outlook.com",
                    "toEmails": ["alias@outlook.com"],
                    "receivedDateTime": "2026-04-20T12:00:00Z",
                }
            ]

        def extract_verification_code(self, email_data):
            return "112233"

    monkeypatch.setattr(api, "_outlook_client_for_mailbox", lambda mailbox: _FakeClient())
    monkeypatch.setattr(api.time, "time", lambda: 1713600300.0)

    result = api.post_mailbox_extract_code(
        "user@outlook.com",
        api.MailboxExtractParams(sender_keyword="openai", subject_keyword="", within_minutes=30, max_messages=10),
    )

    assert result["code"] == "112233"
