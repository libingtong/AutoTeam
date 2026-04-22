"""邮箱资产存储与批量导入解析。"""

import json
import time
from pathlib import Path
from typing import Any

from autoteam.textio import read_text, write_text

PROJECT_ROOT = Path(__file__).parent.parent.parent
MAILBOXES_FILE = PROJECT_ROOT / "mailboxes.json"
MAILBOX_SECRETS_FILE = PROJECT_ROOT / "mailbox_secrets.json"

MAILBOX_STATUS_UNVERIFIED = "unverified"
MAILBOX_STATUS_VALID = "valid"
MAILBOX_STATUS_INVALID = "invalid"


def _normalized_email(value: str | None) -> str:
    return (value or "").strip().lower()


def _is_valid_email(value: str) -> bool:
    value = _normalized_email(value)
    if not value or "@" not in value:
        return False
    local, _, domain = value.partition("@")
    return bool(local and domain and "." in domain and " " not in value)


def _load_json(path: Path, default):
    if path.exists():
        text = read_text(path).strip()
        if text:
            return json.loads(text)
    return default


def _save_json(path: Path, data):
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False))


def load_mailbox_records() -> list[dict[str, Any]]:
    return _load_json(MAILBOXES_FILE, [])


def load_mailbox_secrets() -> dict[str, dict[str, Any]]:
    return _load_json(MAILBOX_SECRETS_FILE, {})


def save_mailbox_records(records: list[dict[str, Any]]):
    ordered = sorted(records, key=lambda item: (_normalized_email(item.get("email")), item.get("created_at", 0)))
    _save_json(MAILBOXES_FILE, ordered)


def save_mailbox_secrets(secrets: dict[str, dict[str, Any]]):
    ordered = {key: secrets[key] for key in sorted(secrets)}
    _save_json(MAILBOX_SECRETS_FILE, ordered)


def _secret_fields(mailbox: dict[str, Any]) -> dict[str, Any]:
    return {
        "password": mailbox.get("password", ""),
        "oauth_token": mailbox.get("oauth_token", ""),
        "client_secret": mailbox.get("client_secret", ""),
    }


def _public_fields(mailbox: dict[str, Any]) -> dict[str, Any]:
    return {
        "email": _normalized_email(mailbox.get("email")),
        "provider": (mailbox.get("provider") or "outlook").strip().lower() or "outlook",
        "client_id": str(mailbox.get("client_id") or "").strip(),
        "tenant_id": str(mailbox.get("tenant_id") or "common").strip() or "common",
        "status": mailbox.get("status") or MAILBOX_STATUS_UNVERIFIED,
        "source": mailbox.get("source") or "manual",
        "created_at": mailbox.get("created_at"),
        "updated_at": mailbox.get("updated_at"),
        "last_checked_at": mailbox.get("last_checked_at"),
        "last_valid_at": mailbox.get("last_valid_at"),
        "last_error": mailbox.get("last_error"),
        "last_code": mailbox.get("last_code"),
        "last_code_at": mailbox.get("last_code_at"),
    }


def list_mailboxes(include_secrets: bool = False) -> list[dict[str, Any]]:
    records = load_mailbox_records()
    secrets = load_mailbox_secrets() if include_secrets else {}
    merged = []
    for record in records:
        item = dict(record)
        if include_secrets:
            item.update(secrets.get(_normalized_email(record.get("email")), {}))
        merged.append(item)
    return merged


def find_mailbox(email: str, include_secrets: bool = False) -> dict[str, Any] | None:
    target = _normalized_email(email)
    for mailbox in list_mailboxes(include_secrets=include_secrets):
        if _normalized_email(mailbox.get("email")) == target:
            return mailbox
    return None


def upsert_mailbox(mailbox: dict[str, Any], *, overwrite_existing: bool = True) -> tuple[dict[str, Any], str]:
    email = _normalized_email(mailbox.get("email"))
    if not _is_valid_email(email):
        raise ValueError("邮箱格式无效")

    now = time.time()
    records = load_mailbox_records()
    secrets = load_mailbox_secrets()

    existing_index = None
    existing_record = None
    for index, record in enumerate(records):
        if _normalized_email(record.get("email")) == email:
            existing_index = index
            existing_record = record
            break

    if existing_record and not overwrite_existing:
        raise ValueError(f"邮箱已存在: {email}")

    public = _public_fields(mailbox)
    public["email"] = email
    public["updated_at"] = now
    if existing_record:
        public["created_at"] = existing_record.get("created_at") or public.get("created_at") or now
        merged_record = dict(existing_record)
        merged_record.update({k: v for k, v in public.items() if v is not None})
        records[existing_index] = merged_record
        action = "updated"
    else:
        public["created_at"] = public.get("created_at") or now
        records.append(public)
        action = "created"

    secret_payload = _secret_fields(mailbox)
    existing_secret = secrets.get(email, {})
    existing_secret.update({k: v for k, v in secret_payload.items() if v is not None})
    secrets[email] = existing_secret

    save_mailbox_records(records)
    save_mailbox_secrets(secrets)
    return find_mailbox(email, include_secrets=True), action


def update_mailbox(email: str, updates: dict[str, Any]) -> dict[str, Any]:
    target = _normalized_email(email)
    current = find_mailbox(target, include_secrets=True)
    if not current:
        raise ValueError("邮箱不存在")

    next_email = _normalized_email(updates.get("email")) if updates.get("email") else target
    if not _is_valid_email(next_email):
        raise ValueError("邮箱格式无效")
    if next_email != target and find_mailbox(next_email, include_secrets=False):
        raise ValueError(f"目标邮箱已存在: {next_email}")

    now = time.time()
    records = load_mailbox_records()
    secrets = load_mailbox_secrets()
    public_keys = {
        "provider",
        "client_id",
        "tenant_id",
        "status",
        "source",
        "last_checked_at",
        "last_valid_at",
        "last_error",
        "last_code",
        "last_code_at",
    }
    secret_keys = {"password", "oauth_token", "client_secret"}

    for index, record in enumerate(records):
        if _normalized_email(record.get("email")) != target:
            continue

        merged_public = dict(record)
        for key, value in updates.items():
            if key not in public_keys:
                continue
            merged_public[key] = value
        merged_public["email"] = next_email
        merged_public["updated_at"] = now
        records[index] = merged_public
        break

    current_secret = dict(secrets.get(target, {}))
    for key, value in updates.items():
        if key in secret_keys:
            current_secret[key] = value
    if next_email != target and target in secrets:
        del secrets[target]
    secrets[next_email] = current_secret

    save_mailbox_records(records)
    save_mailbox_secrets(secrets)
    return find_mailbox(next_email, include_secrets=True)


def delete_mailbox(email: str) -> bool:
    target = _normalized_email(email)
    records = load_mailbox_records()
    secrets = load_mailbox_secrets()

    next_records = [record for record in records if _normalized_email(record.get("email")) != target]
    existed = len(next_records) != len(records) or target in secrets

    if target in secrets:
        del secrets[target]

    if existed:
        save_mailbox_records(next_records)
        save_mailbox_secrets(secrets)
    return existed


def parse_mailbox_import_text(content: str, *, provider: str = "outlook", tenant_id: str = "common") -> dict[str, Any]:
    lines = str(content or "").splitlines()
    items = []
    invalid_lines = []
    by_email: dict[str, list[int]] = {}

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line:
            continue

        parts = [part.strip() for part in line.split("----")]
        if len(parts) != 4:
            invalid_lines.append({"line_number": line_number, "line": raw_line, "reason": "字段数不是 4"})
            continue

        email, password, client_id, oauth_token = parts
        if not _is_valid_email(email):
            invalid_lines.append({"line_number": line_number, "line": raw_line, "reason": "邮箱格式无效"})
            continue
        if not password:
            invalid_lines.append({"line_number": line_number, "line": raw_line, "reason": "密码为空"})
            continue
        if not client_id:
            invalid_lines.append({"line_number": line_number, "line": raw_line, "reason": "ID 为空"})
            continue
        if not oauth_token:
            invalid_lines.append({"line_number": line_number, "line": raw_line, "reason": "OAuth Token 为空"})
            continue

        normalized = _normalized_email(email)
        by_email.setdefault(normalized, []).append(line_number)
        items.append(
            {
                "line_number": line_number,
                "email": normalized,
                "password": password,
                "client_id": client_id,
                "oauth_token": oauth_token,
                "provider": provider,
                "tenant_id": tenant_id,
            }
        )

    latest_by_email = {item["email"]: dict(item) for item in items}
    duplicates_in_input = [
        {"email": email, "line_numbers": line_numbers}
        for email, line_numbers in sorted(by_email.items())
        if len(line_numbers) > 1
    ]
    normalized_items = [latest_by_email[email] for email in sorted(latest_by_email)]
    existing_emails = {_normalized_email(item.get("email")) for item in load_mailbox_records()}
    for item in normalized_items:
        item["exists"] = item["email"] in existing_emails
        item["duplicate_in_input"] = len(by_email[item["email"]]) > 1

    return {
        "provider": provider,
        "tenant_id": tenant_id,
        "total_lines": len(lines),
        "valid_count": len(normalized_items),
        "invalid_count": len(invalid_lines),
        "invalid_lines": invalid_lines,
        "duplicates_in_input": duplicates_in_input,
        "mailboxes": normalized_items,
    }
