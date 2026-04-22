import json

from autoteam import account_ops


class _FakeChatGPT:
    def __init__(self):
        self.calls = []

    def _api_fetch(self, method, path):
        self.calls.append((method, path))
        if path.endswith("/users"):
            body = {"items": [{"email": "member@example.com", "id": "user-1"}]}
        elif path.endswith("/invites"):
            body = {"account_invites": [{"email_address": "invite@example.com", "id": "invite-1"}]}
        else:
            raise AssertionError(path)
        return {"status": 200, "body": json.dumps(body)}


def test_fetch_team_state_uses_cache_until_marked_dirty(monkeypatch):
    chatgpt = _FakeChatGPT()

    monkeypatch.setattr(account_ops, "get_chatgpt_account_id", lambda: "acct-1")
    account_ops.clear_team_state_cache(account_id="acct-1")

    members1, invites1 = account_ops.fetch_team_state(chatgpt)
    members2, invites2 = account_ops.fetch_team_state(chatgpt)

    assert members1 == members2 == [{"email": "member@example.com", "id": "user-1"}]
    assert invites1 == invites2 == [{"email_address": "invite@example.com", "id": "invite-1"}]
    assert chatgpt.calls == [
        ("GET", "/backend-api/accounts/acct-1/users"),
        ("GET", "/backend-api/accounts/acct-1/invites"),
    ]

    account_ops.mark_team_state_cache_dirty(account_id="acct-1")
    account_ops.fetch_team_state(chatgpt)

    assert chatgpt.calls == [
        ("GET", "/backend-api/accounts/acct-1/users"),
        ("GET", "/backend-api/accounts/acct-1/invites"),
        ("GET", "/backend-api/accounts/acct-1/users"),
        ("GET", "/backend-api/accounts/acct-1/invites"),
    ]


def test_fetch_team_state_force_refresh_bypasses_cache(monkeypatch):
    chatgpt = _FakeChatGPT()

    monkeypatch.setattr(account_ops, "get_chatgpt_account_id", lambda: "acct-2")
    account_ops.clear_team_state_cache(account_id="acct-2")

    account_ops.fetch_team_state(chatgpt)
    account_ops.fetch_team_state(chatgpt, force_refresh=True)

    assert chatgpt.calls == [
        ("GET", "/backend-api/accounts/acct-2/users"),
        ("GET", "/backend-api/accounts/acct-2/invites"),
        ("GET", "/backend-api/accounts/acct-2/users"),
        ("GET", "/backend-api/accounts/acct-2/invites"),
    ]
