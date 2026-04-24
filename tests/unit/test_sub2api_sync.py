import json

from autoteam import sub2api_sync


class _FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def test_sync_to_sub2api_creates_missing_remote_account(tmp_path, monkeypatch):
    auth_file = tmp_path / "codex-user@example.com-team-1234.json"
    auth_file.write_text(
        json.dumps(
            {
                "type": "codex",
                "access_token": "access-1",
                "refresh_token": "refresh-1",
                "id_token": "header.payload.sig",
                "account_id": "acct-1",
                "email": "user@example.com",
                "expired": "2026-04-24T00:00:00Z",
                "last_refresh": "2026-04-23T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    requests_seen = []

    def fake_request(method, url, headers=None, params=None, json=None, timeout=None):
        requests_seen.append((method, url, headers or {}, params or {}, json))
        if method == "GET":
            return _FakeResponse(payload={"code": 0, "message": "success", "data": {"items": [], "pages": 1}})
        if method == "POST":
            return _FakeResponse(
                payload={"code": 0, "message": "success", "data": {"id": 88, "credentials": json["credentials"]}}
            )
        raise AssertionError(f"unexpected method: {method}")

    monkeypatch.setattr(sub2api_sync, "SUB2API_URL", "http://sub2api.local")
    monkeypatch.setattr(sub2api_sync, "SUB2API_ADMIN_KEY", "admin-test")
    monkeypatch.setattr(
        sub2api_sync,
        "load_accounts",
        lambda: [{"email": "user@example.com", "status": "active", "auth_file": str(auth_file)}],
    )
    monkeypatch.setattr(sub2api_sync.requests, "request", fake_request)
    monkeypatch.setattr(
        sub2api_sync,
        "_bundle_from_auth_data",
        lambda auth_data, fallback_name="": {
            "access_token": auth_data["access_token"],
            "refresh_token": auth_data["refresh_token"],
            "id_token": auth_data["id_token"],
            "account_id": auth_data["account_id"],
            "email": auth_data["email"],
            "plan_type": "team",
            "expired": 1770000000,
            "last_refresh_ts": 1769900000,
        },
    )

    result = sub2api_sync.sync_to_sub2api()

    assert result == {"created": 1, "updated": 0, "unchanged": 0, "skipped": 0, "total": 1}
    create_call = requests_seen[-1]
    assert create_call[0] == "POST"
    assert create_call[1] == "http://sub2api.local/api/v1/admin/accounts"
    assert create_call[2]["x-api-key"] == "admin-test"
    assert create_call[4]["platform"] == "openai"
    assert create_call[4]["type"] == "oauth"
    assert create_call[4]["credentials"]["chatgpt_account_id"] == "acct-1"
    assert create_call[4]["credentials"]["refresh_token"] == "refresh-1"
    list_call = requests_seen[0]
    assert list_call[0] == "GET"
    assert "privacy_mode" not in list_call[3]


def test_sync_to_sub2api_updates_existing_remote_account_without_dropping_extra_credentials(tmp_path, monkeypatch):
    auth_file = tmp_path / "codex-user@example.com-team-1234.json"
    auth_file.write_text(
        json.dumps(
            {
                "type": "codex",
                "access_token": "access-2",
                "refresh_token": "",
                "id_token": "header.payload.sig",
                "account_id": "acct-2",
                "email": "user@example.com",
                "expired": "2026-04-24T00:00:00Z",
                "last_refresh": "2026-04-23T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    requests_seen = []
    existing_account = {
        "id": 9,
        "credentials": {
            "email": "user@example.com",
            "chatgpt_account_id": "acct-2",
            "refresh_token": "remote-refresh",
            "privacy_mode": "disabled",
        },
    }

    def fake_request(method, url, headers=None, params=None, json=None, timeout=None):
        requests_seen.append((method, url, headers or {}, params or {}, json))
        if method == "GET":
            return _FakeResponse(
                payload={"code": 0, "message": "success", "data": {"items": [existing_account], "pages": 1}}
            )
        if method == "PUT":
            return _FakeResponse(
                payload={"code": 0, "message": "success", "data": {"id": 9, "credentials": json["credentials"]}}
            )
        raise AssertionError(f"unexpected method: {method}")

    monkeypatch.setattr(sub2api_sync, "SUB2API_URL", "http://sub2api.local")
    monkeypatch.setattr(sub2api_sync, "SUB2API_ADMIN_KEY", "admin-test")
    monkeypatch.setattr(
        sub2api_sync,
        "load_accounts",
        lambda: [{"email": "user@example.com", "status": "active", "auth_file": str(auth_file)}],
    )
    monkeypatch.setattr(sub2api_sync.requests, "request", fake_request)
    monkeypatch.setattr(
        sub2api_sync,
        "_bundle_from_auth_data",
        lambda auth_data, fallback_name="": {
            "access_token": auth_data["access_token"],
            "refresh_token": auth_data["refresh_token"],
            "id_token": auth_data["id_token"],
            "account_id": auth_data["account_id"],
            "email": auth_data["email"],
            "plan_type": "team",
            "expired": 1770000000,
            "last_refresh_ts": 1769900000,
        },
    )

    result = sub2api_sync.sync_to_sub2api()

    assert result == {"created": 0, "updated": 1, "unchanged": 0, "skipped": 0, "total": 1}
    update_call = requests_seen[-1]
    assert update_call[0] == "PUT"
    assert update_call[1] == "http://sub2api.local/api/v1/admin/accounts/9"
    assert update_call[4]["credentials"]["access_token"] == "access-2"
    assert update_call[4]["credentials"]["refresh_token"] == "remote-refresh"
    assert update_call[4]["credentials"]["privacy_mode"] == "disabled"


def test_find_remote_account_prefers_email_over_shared_account_id():
    remote_accounts = [
        {
            "id": 47,
            "updated_at": "2026-04-23T16:00:00+08:00",
            "credentials": {
                "email": "other@example.com",
                "chatgpt_account_id": "acct-shared",
            },
        },
        {
            "id": 49,
            "updated_at": "2026-04-23T16:05:00+08:00",
            "credentials": {
                "email": "target@example.com",
                "chatgpt_account_id": "acct-shared",
            },
        },
    ]

    match = sub2api_sync._find_remote_account(
        remote_accounts,
        {"email": "target@example.com", "account_id": "acct-shared"},
    )

    assert match["id"] == 49
