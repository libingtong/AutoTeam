"""同步本地 active Codex/OpenAI OAuth 认证到 Sub2API admin accounts。"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

import requests

from autoteam.accounts import STATUS_ACTIVE, load_accounts
from autoteam.config import SUB2API_ADMIN_KEY, SUB2API_URL
from autoteam.cpa_sync import _bundle_from_auth_data

logger = logging.getLogger(__name__)

_TIMEOUT = 15
_PAGE_SIZE = 200


def _base_url() -> str:
    return (SUB2API_URL or "").rstrip("/")


def _headers(idempotency_key: str | None = None) -> dict[str, str]:
    headers = {"x-api-key": (SUB2API_ADMIN_KEY or "").strip()}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _format_error(resp: requests.Response) -> str:
    try:
        payload = resp.json()
    except Exception:
        payload = None
    if isinstance(payload, dict):
        return payload.get("message") or payload.get("reason") or payload.get("detail") or resp.text[:200]
    return resp.text[:200]


def _request(
    method: str,
    path: str,
    *,
    params: dict | None = None,
    body: dict | None = None,
    idempotency_key: str | None = None,
):
    url = f"{_base_url()}{path}"
    headers = _headers(idempotency_key=idempotency_key)
    if body is not None:
        headers["Content-Type"] = "application/json"
    resp = requests.request(method, url, headers=headers, params=params, json=body, timeout=_TIMEOUT)
    if resp.status_code >= 400:
        raise RuntimeError(f"Sub2API 请求失败: {resp.status_code} {_format_error(resp)}")
    try:
        payload = resp.json()
    except Exception:
        return None
    if isinstance(payload, dict) and "data" in payload:
        return payload.get("data")
    return payload


def _format_rfc3339(ts: float | int | None) -> str:
    value = float(ts or 0)
    if value <= 0:
        value = time.time() + 3600
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(value))


def _build_credentials(bundle: dict) -> dict[str, str]:
    credentials = {
        "access_token": bundle.get("access_token", ""),
        "expires_at": _format_rfc3339(bundle.get("expired")),
    }
    optional_fields = {
        "refresh_token": bundle.get("refresh_token", ""),
        "id_token": bundle.get("id_token", ""),
        "email": bundle.get("email", ""),
        "chatgpt_account_id": bundle.get("account_id", ""),
        "plan_type": bundle.get("plan_type", ""),
    }
    for key, value in optional_fields.items():
        if value:
            credentials[key] = value
    return credentials


def _identity_hash(bundle: dict) -> str:
    seed = f"{bundle.get('account_id') or ''}|{(bundle.get('email') or '').lower()}"
    return hashlib.md5(seed.encode("utf-8")).hexdigest()[:12]


def _normalized_remote_credentials(account: dict) -> dict:
    credentials = account.get("credentials")
    return credentials if isinstance(credentials, dict) else {}


def _bundle_identity(bundle: dict) -> tuple[str, str]:
    return (bundle.get("account_id") or "").strip(), (bundle.get("email") or "").strip().lower()


def _remote_sort_key(account: dict) -> tuple[str, int]:
    return ((account.get("updated_at") or account.get("created_at") or ""), int(account.get("id") or 0))


def _find_remote_account(remote_accounts: list[dict], bundle: dict) -> dict | None:
    account_id, email = _bundle_identity(bundle)
    email_matches = []
    account_id_matches = []
    for account in remote_accounts:
        credentials = _normalized_remote_credentials(account)
        remote_account_id = (credentials.get("chatgpt_account_id") or "").strip()
        remote_email = (credentials.get("email") or "").strip().lower()
        if email and remote_email == email:
            email_matches.append(account)
        elif account_id and remote_account_id == account_id:
            account_id_matches.append(account)
    if email_matches:
        return max(email_matches, key=_remote_sort_key)
    if len(account_id_matches) == 1:
        return account_id_matches[0]
    return None


def list_sub2api_accounts() -> list[dict]:
    page = 1
    items: list[dict] = []
    while True:
        data = (
            _request(
                "GET",
                "/api/v1/admin/accounts",
                params={
                    "platform": "openai",
                    "type": "oauth",
                    "page": page,
                    "page_size": _PAGE_SIZE,
                },
            )
            or {}
        )
        items.extend(data.get("items") or [])
        pages = int(data.get("pages") or 1)
        if page >= pages:
            break
        page += 1
    return items


def _load_local_active_bundles() -> tuple[list[dict], int]:
    bundles: dict[tuple[str, str], dict] = {}
    skipped = 0
    for account in load_accounts():
        if account.get("status") != STATUS_ACTIVE:
            continue
        auth_path = Path(account.get("auth_file") or "")
        if not auth_path.exists():
            skipped += 1
            continue
        try:
            auth_data = json.loads(auth_path.read_text(encoding="utf-8"))
        except Exception:
            skipped += 1
            continue
        if auth_data.get("type") != "codex":
            skipped += 1
            continue
        bundle = _bundle_from_auth_data(auth_data, fallback_name=auth_path.name)
        if not bundle.get("access_token"):
            skipped += 1
            continue
        if not bundle.get("email"):
            bundle["email"] = (account.get("email") or "").strip().lower()
        key = _bundle_identity(bundle)
        current = bundles.get(key)
        if current is None or bundle.get("last_refresh_ts", 0) >= current.get("last_refresh_ts", 0):
            bundles[key] = bundle
    return list(bundles.values()), skipped


def sync_to_sub2api() -> dict[str, int]:
    """将本地 active 认证 upsert 到 Sub2API OpenAI OAuth accounts。"""
    if not _base_url():
        raise RuntimeError("缺少 SUB2API_URL，无法同步到 Sub2API")
    if not (SUB2API_ADMIN_KEY or "").strip():
        raise RuntimeError("缺少 SUB2API_ADMIN_KEY，无法同步到 Sub2API")

    local_bundles, skipped = _load_local_active_bundles()
    if not local_bundles:
        logger.info("[Sub2API] 未发现可同步的 active 认证文件")
        return {"created": 0, "updated": 0, "unchanged": 0, "skipped": skipped, "total": 0}

    remote_accounts = list_sub2api_accounts()
    created = 0
    updated = 0
    unchanged = 0

    for bundle in local_bundles:
        remote = _find_remote_account(remote_accounts, bundle)
        credentials = _build_credentials(bundle)
        email = bundle.get("email") or bundle.get("account_id") or "unknown"

        if remote:
            remote_credentials = _normalized_remote_credentials(remote)
            merged = {**remote_credentials, **credentials}
            if merged == remote_credentials:
                unchanged += 1
                continue
            _request(
                "PUT",
                f"/api/v1/admin/accounts/{remote['id']}",
                body={"credentials": merged},
            )
            remote["credentials"] = merged
            updated += 1
            logger.info("[Sub2API] 已更新远端账号: %s -> #%s", email, remote["id"])
            continue

        payload = {
            "name": bundle.get("email") or f"autoteam-{_identity_hash(bundle)}",
            "platform": "openai",
            "type": "oauth",
            "credentials": credentials,
            "concurrency": 1,
        }
        created_account = (
            _request(
                "POST",
                "/api/v1/admin/accounts",
                body=payload,
                idempotency_key=f"autoteam-sub2api-{_identity_hash(bundle)}",
            )
            or {}
        )
        remote_accounts.append(created_account)
        created += 1
        logger.info("[Sub2API] 已创建远端账号: %s -> #%s", email, created_account.get("id"))

    logger.info(
        "[Sub2API] 同步完成: 创建 %d, 更新 %d, 未变化 %d, 跳过 %d",
        created,
        updated,
        unchanged,
        skipped,
    )
    return {
        "created": created,
        "updated": updated,
        "unchanged": unchanged,
        "skipped": skipped,
        "total": len(local_bundles),
    }
