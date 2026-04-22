"""账号池管理 - 持久化存储所有账号状态"""

import json
import re
import time
from pathlib import Path

from autoteam.admin_state import get_admin_email
from autoteam.textio import read_text, write_text

PROJECT_ROOT = Path(__file__).parent.parent.parent
ACCOUNTS_FILE = PROJECT_ROOT / "accounts.json"
GPT_ACCOUNTS_FILE = PROJECT_ROOT / "gpt_accounts.json"

# 账号状态
STATUS_ACTIVE = "active"  # 在 team 中，额度可用
STATUS_EXHAUSTED = "exhausted"  # 在 team 中，额度用完
STATUS_STANDBY = "standby"  # 已移出 team，等待额度恢复
STATUS_PENDING = "pending"  # 已邀请，等待注册完成

_AUTH_FILE_PLAN_TYPE_RE = re.compile(r"-(team|free|plus|pro|unknown)-[0-9a-f]{8}\.json$", re.IGNORECASE)


def _normalized_email(value):
    return (value or "").strip().lower()


def _is_main_account_email(email):
    return bool(_normalized_email(email)) and _normalized_email(email) == _normalized_email(get_admin_email())


def normalize_plan_type(value):
    return (value or "").strip().lower()


def detect_account_plan_type(acc):
    acc = acc or {}
    auth_file = (acc.get("auth_file") or "").strip()
    if auth_file:
        match = _AUTH_FILE_PLAN_TYPE_RE.search(Path(auth_file).name)
        if match:
            return normalize_plan_type(match.group(1))

        try:
            payload = json.loads(read_text(Path(auth_file)))
        except Exception:
            payload = None
        if isinstance(payload, dict):
            plan_type = normalize_plan_type(payload.get("plan_type"))
            if plan_type:
                return plan_type

    return normalize_plan_type(acc.get("plan_type"))


def load_accounts():
    """加载账号列表"""
    return _load_json_list(ACCOUNTS_FILE)


def save_accounts(accounts):
    """保存账号列表"""
    _save_json_list(ACCOUNTS_FILE, accounts)


def load_gpt_accounts():
    """加载 GPT 账号台账。"""
    return _load_json_list(GPT_ACCOUNTS_FILE)


def save_gpt_accounts(accounts):
    """保存 GPT 账号台账。"""
    _save_json_list(GPT_ACCOUNTS_FILE, accounts)


def find_account(accounts, email):
    """按邮箱查找账号"""
    for acc in accounts:
        if acc["email"] == email:
            return acc
    return None


def find_gpt_account(accounts, email):
    """按邮箱查找 GPT 账号台账记录。"""
    email = _normalized_email(email)
    for acc in accounts:
        if _normalized_email(acc.get("email")) == email:
            return acc
    return None


def build_gpt_password_lookup(accounts=None):
    accounts = accounts if accounts is not None else load_gpt_accounts()
    lookup = {}
    for acc in accounts:
        email = _normalized_email(acc.get("email"))
        if not email:
            continue
        password = acc.get("password") or ""
        if password:
            lookup[email] = password
    return lookup


def resolve_account_password(acc, password_lookup=None):
    acc = acc or {}
    password = acc.get("password") or ""
    if password:
        return password

    email = _normalized_email(acc.get("email"))
    if not email:
        return ""

    if password_lookup is None:
        password_lookup = build_gpt_password_lookup()
    return password_lookup.get(email, "")


def add_account(email, password, cloudmail_account_id=None):
    """添加新账号"""
    accounts = load_accounts()
    if find_account(accounts, email):
        return  # 已存在

    accounts.append(
        {
            "email": email,
            "password": password,
            "cloudmail_account_id": cloudmail_account_id,
            "status": STATUS_PENDING,
            "auth_file": None,  # CPA 认证文件路径
            "quota_exhausted_at": None,  # 额度用完的时间
            "quota_resets_at": None,  # 额度恢复时间
            "created_at": time.time(),
            "last_active_at": None,
        }
    )
    save_accounts(accounts)


def record_gpt_account(
    email,
    password,
    *,
    source="direct_register",
    auth_file=None,
    codex_login_at=None,
):
    """写入或更新 GPT 账号台账。"""
    email = _normalized_email(email)
    if not email:
        return None

    accounts = load_gpt_accounts()
    acc = find_gpt_account(accounts, email)
    now = time.time()

    if acc is None:
        acc = {
            "email": email,
            "password": password or "",
            "source": source or "unknown",
            "created_at": now,
            "last_registered_at": now,
            "auth_file": auth_file,
            "last_codex_login_at": codex_login_at,
        }
        accounts.append(acc)
    else:
        acc["email"] = email
        if password not in (None, ""):
            acc["password"] = password
        elif "password" not in acc:
            acc["password"] = ""
        if source:
            acc["source"] = source
        acc["last_registered_at"] = now
        if auth_file is not None:
            acc["auth_file"] = auth_file
        if codex_login_at is not None:
            acc["last_codex_login_at"] = codex_login_at

    save_gpt_accounts(accounts)
    return acc


def update_account(email, **kwargs):
    """更新账号字段"""
    accounts = load_accounts()
    acc = find_account(accounts, email)
    if acc:
        acc.update(kwargs)
        save_accounts(accounts)
    return acc


def get_active_accounts():
    """获取所有活跃账号"""
    return [a for a in load_accounts() if a["status"] == STATUS_ACTIVE and not _is_main_account_email(a.get("email"))]


def get_standby_accounts():
    """获取所有待命账号（已移出 team，可能额度已恢复）"""
    accounts = load_accounts()
    now = time.time()
    standby = []
    for a in accounts:
        if _is_main_account_email(a.get("email")):
            continue
        if a["status"] == STATUS_STANDBY:
            resets_at = a.get("quota_resets_at")
            if resets_at is None:
                # 没有恢复时间 = 不是因为额度用完被移出的，随时可复用
                a["_quota_recovered"] = True
            else:
                # 有恢复时间，看是否已过
                a["_quota_recovered"] = now >= resets_at
            standby.append(a)
    # 已恢复的排前面
    standby.sort(key=lambda x: (not x.get("_quota_recovered", False), x.get("quota_exhausted_at") or 0))
    return standby


def get_next_reusable_account():
    """获取下一个可重用的 standby 账号（优先额度已恢复的）"""
    standby = get_standby_accounts()
    if standby:
        return standby[0]
    return None


def export_gpt_accounts_text():
    """导出 GPT 账号台账，格式：邮箱----密码。"""
    lines = []
    for acc in load_gpt_accounts():
        email = _normalized_email(acc.get("email"))
        if not email:
            continue
        lines.append(f"{email}----{acc.get('password') or ''}")
    return "\n".join(lines)


def _load_json_list(path: Path):
    if path.exists():
        text = read_text(path).strip()
        if text:
            return json.loads(text)
    return []


def _save_json_list(path: Path, items):
    write_text(path, json.dumps(items, indent=2, ensure_ascii=False))
