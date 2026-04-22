"""统一邮件提供方：CloudMail + Outlook(Graph)。"""

import base64
import json
import logging
import time
from datetime import datetime, timezone

import requests

from autoteam.cloudmail import CloudMailClient
from autoteam.config import (
    CLOUDMAIL_BASE_URL,
    CLOUDMAIL_DOMAIN,
    CLOUDMAIL_EMAIL,
    CLOUDMAIL_PASSWORD,
    EMAIL_POLL_INTERVAL,
    EMAIL_POLL_TIMEOUT,
    MAIL_PROVIDER,
    OUTLOOK_CLIENT_ID,
    OUTLOOK_CLIENT_SECRET,
    OUTLOOK_REFRESH_TOKEN,
    OUTLOOK_TENANT_ID,
)

logger = logging.getLogger(__name__)

OUTLOOK_SCOPE = "https://graph.microsoft.com/.default offline_access"
OUTLOOK_HOSTED_DOMAINS = {
    "outlook.com",
    "hotmail.com",
    "live.com",
    "msn.com",
    "outlook.jp",
    "outlook.co.jp",
    "hotmail.co.uk",
    "live.cn",
}


def _normalize_email(value):
    return CloudMailClient._normalize_email(value)


def _email_domain(value):
    email = _normalize_email(value)
    return email.rsplit("@", 1)[-1] if "@" in email else ""


def _cloudmail_configured():
    return bool(CLOUDMAIL_BASE_URL and CLOUDMAIL_EMAIL and CLOUDMAIL_PASSWORD and CLOUDMAIL_DOMAIN)


def _outlook_configured():
    return bool(OUTLOOK_CLIENT_ID and OUTLOOK_REFRESH_TOKEN and OUTLOOK_TENANT_ID)


def _prefers_outlook():
    return MAIL_PROVIDER == "outlook"


def _is_outlook_hosted_email(value):
    return _email_domain(value) in OUTLOOK_HOSTED_DOMAINS


class OutlookMailClient:
    """通过 Microsoft Graph 读取 Outlook 收件箱。"""

    provider_name = "outlook"
    _html_to_visible_text = staticmethod(CloudMailClient._html_to_visible_text)
    _normalize_email = staticmethod(CloudMailClient._normalize_email)

    def __init__(self, *, client_id=None, refresh_token=None, tenant_id=None, client_secret=None):
        self.session = requests.Session()
        self._access_token = ""
        self._access_token_expiry = 0.0
        self.client_id = (client_id or OUTLOOK_CLIENT_ID or "").strip()
        self.refresh_token = (refresh_token or OUTLOOK_REFRESH_TOKEN or "").strip()
        self.tenant_id = (tenant_id or OUTLOOK_TENANT_ID or "common").strip() or "common"
        self.client_secret = (client_secret or OUTLOOK_CLIENT_SECRET or "").strip()

    def _token_url(self):
        tenant = self.tenant_id or "common"
        return f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"

    def _ensure_configured(self):
        missing = []
        if not self.client_id:
            missing.append("OUTLOOK_CLIENT_ID")
        if not self.refresh_token:
            missing.append("OUTLOOK_REFRESH_TOKEN")
        if not self.tenant_id:
            missing.append("OUTLOOK_TENANT_ID")
        if missing:
            raise RuntimeError(f"Outlook 邮箱未配置完整，缺少: {', '.join(missing)}")

    def _refresh_access_token(self):
        self._ensure_configured()

        if self._access_token and time.time() < self._access_token_expiry - 60:
            return self._access_token

        data = {
            "client_id": self.client_id,
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
            "scope": OUTLOOK_SCOPE,
        }
        if self.client_secret:
            data["client_secret"] = self.client_secret

        resp = self.session.post(
            self._token_url(),
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=20,
        )
        if resp.status_code != 200:
            detail = resp.text[:400]
            raise RuntimeError(f"Outlook token 刷新失败: scope={OUTLOOK_SCOPE!r} HTTP {resp.status_code} {detail}")

        payload = resp.json()
        access_token = payload.get("access_token", "")
        if not access_token:
            raise RuntimeError("Outlook token 刷新失败: 响应中缺少 access_token")

        self._access_token = access_token
        self._access_token_expiry = time.time() + int(payload.get("expires_in", 3600))
        return self._access_token

    def _graph_headers(self):
        return {
            "Authorization": f"Bearer {self._refresh_access_token()}",
            "Accept": "application/json",
            "Prefer": 'outlook.body-content-type="text"',
        }

    @staticmethod
    def _parse_jwt_payload(token):
        parts = str(token or "").split(".")
        if len(parts) < 2:
            return {}
        payload = parts[1]
        payload += "=" * (-len(payload) % 4)
        try:
            return json.loads(base64.urlsafe_b64decode(payload))
        except Exception:
            return {}

    def _graph_get(self, path, params=None):
        resp = self.session.get(
            f"https://graph.microsoft.com/v1.0{path}",
            headers=self._graph_headers(),
            params=params,
            timeout=20,
        )
        if resp.status_code != 200:
            detail = resp.text[:400]
            raise RuntimeError(f"Outlook Graph 请求失败: HTTP {resp.status_code} {detail}")
        return resp.json()

    def login(self):
        self._refresh_access_token()
        logger.info("[Outlook] OAuth token 已刷新")
        return self._access_token

    def get_token_claims(self):
        return self._parse_jwt_payload(self._refresh_access_token())

    def get_mailbox_profile(self):
        try:
            data = self._graph_get("/me", params={"$select": "mail,userPrincipalName,displayName"})
            return {
                "mail": data.get("mail") or data.get("userPrincipalName") or "",
                "display_name": data.get("displayName") or "",
                "source": "graph",
            }
        except Exception:
            claims = self.get_token_claims()
            return {
                "mail": claims.get("preferred_username")
                or claims.get("upn")
                or claims.get("email")
                or claims.get("unique_name")
                or "",
                "display_name": claims.get("name") or "",
                "source": "token_claims",
            }

    def probe_mailbox_access(self):
        payload = self.list_inbox_emails(size=1)
        return {
            "ok": True,
            "count": len(payload),
        }

    def _graph_message_to_email(self, message):
        recipients = message.get("toRecipients") or []
        to_addresses = [
            self._normalize_email((item.get("emailAddress") or {}).get("address"))
            for item in recipients
            if isinstance(item, dict)
        ]
        sender = ((message.get("from") or {}).get("emailAddress") or {}).get("address", "")
        content = ((message.get("body") or {}).get("content")) or ""
        text = message.get("bodyPreview") or content
        received = message.get("receivedDateTime") or ""
        email_id = 0
        if received:
            try:
                email_id = int(
                    datetime.fromisoformat(received.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp() * 1000
                )
            except ValueError:
                email_id = 0

        return {
            "emailId": email_id,
            "messageId": message.get("id", ""),
            "sendEmail": sender,
            "subject": message.get("subject", ""),
            "content": content,
            "text": text,
            "receivedDateTime": received,
            "toEmail": to_addresses[0] if to_addresses else "",
            "toEmails": to_addresses,
        }

    def list_inbox_emails(self, size=10):
        payload = self._graph_get(
            "/me/mailFolders/inbox/messages",
            params={
                "$top": max(1, min(int(size or 10), 50)),
                "$orderby": "receivedDateTime desc",
                "$select": "id,subject,bodyPreview,body,from,toRecipients,receivedDateTime",
            },
        )
        return [self._graph_message_to_email(item) for item in payload.get("value", [])]

    def search_emails_by_recipient(self, to_email, size=10, account_id=None):
        del account_id
        emails = self.list_inbox_emails(size=size)
        return self._filter_recipient_matches(emails, to_email)

    def wait_for_email(self, to_email, timeout=None, sender_keyword=None):
        timeout = timeout or EMAIL_POLL_TIMEOUT
        logger.info("[Outlook] 等待邮件到达 %s... (超时 %ds)", to_email, timeout)
        start = time.time()

        while time.time() - start < timeout:
            emails = self.search_emails_by_recipient(to_email)
            for email in emails:
                sender = email.get("sendEmail", "")
                if sender_keyword and sender_keyword.lower() not in sender.lower():
                    continue
                subject = email.get("subject", "")
                logger.info("[Outlook] 收到邮件: %s (from: %s)", subject, sender)
                return email

            elapsed = int(time.time() - start)
            print(f"\r[Outlook] 等待中... ({elapsed}s)", end="", flush=True)
            time.sleep(EMAIL_POLL_INTERVAL)

        print()
        raise TimeoutError("等待 Outlook 邮件超时")

    def create_temp_email(self, prefix=None):
        del prefix
        raise RuntimeError("Outlook 邮箱模式不支持自动创建临时邮箱；请继续使用 CloudMail 创建账号")

    def delete_account(self, account_id):
        del account_id
        raise RuntimeError("Outlook 邮箱模式不支持删除 CloudMail 临时邮箱")

    def extract_verification_code(self, email_data):
        return CloudMailClient.extract_verification_code(self, email_data)

    def extract_invite_link(self, email_data):
        return CloudMailClient.extract_invite_link(self, email_data)

    def _filter_recipient_matches(self, emails, to_email, account_id=None):
        del account_id
        target = self._normalize_email(to_email)
        if not target:
            return emails

        filtered = []
        for email in emails:
            candidates = list(email.get("toEmails") or [])
            if email.get("toEmail"):
                candidates.append(email.get("toEmail"))
            candidate_values = [self._normalize_email(item) for item in candidates if item]
            if candidate_values and target not in candidate_values:
                continue
            filtered.append(email)
        return filtered


class UnifiedMailClient:
    """按配置选择 Outlook 或 CloudMail；CloudMail 临时邮箱能力始终保留。"""

    provider_name = "unified"

    def __init__(self):
        self._cloudmail = None
        self._outlook = None

    def _ensure_cloudmail(self):
        if not _cloudmail_configured():
            raise RuntimeError("CloudMail 未配置完整，无法执行该操作")
        if self._cloudmail is None:
            self._cloudmail = CloudMailClient()
            self._cloudmail.login()
        return self._cloudmail

    def _ensure_outlook(self):
        if not _outlook_configured():
            raise RuntimeError("Outlook 未配置完整，无法执行该操作")
        if self._outlook is None:
            self._outlook = OutlookMailClient()
            self._outlook.login()
        return self._outlook

    def _use_cloudmail_for_email(self, to_email, account_id=None):
        if account_id:
            return True
        target = _normalize_email(to_email)
        domain = _normalize_email(CLOUDMAIL_DOMAIN).lstrip("@")
        return bool(target and domain and target.endswith(f"@{domain}"))

    def login(self):
        if _prefers_outlook():
            try:
                return self._ensure_outlook()
            except Exception as exc:
                if _cloudmail_configured():
                    logger.warning("[邮箱] Outlook 初始化失败，回退到 CloudMail: %s", exc)
                    return self._ensure_cloudmail()
                raise
        return self._ensure_cloudmail()

    def create_temp_email(self, prefix=None):
        return self._ensure_cloudmail().create_temp_email(prefix=prefix)

    def delete_account(self, account_id):
        return self._ensure_cloudmail().delete_account(account_id)

    def wait_for_email(self, to_email, timeout=None, sender_keyword=None):
        client = self._ensure_cloudmail() if self._use_cloudmail_for_email(to_email) else self._primary_reader()
        return client.wait_for_email(to_email, timeout=timeout, sender_keyword=sender_keyword)

    def search_emails_by_recipient(self, to_email, size=10, account_id=None):
        if self._use_cloudmail_for_email(to_email, account_id=account_id):
            return self._ensure_cloudmail().search_emails_by_recipient(to_email, size=size, account_id=account_id)
        return self._primary_reader().search_emails_by_recipient(to_email, size=size, account_id=account_id)

    def _primary_reader(self):
        if _prefers_outlook():
            return self._ensure_outlook()
        return self._ensure_cloudmail()

    def extract_verification_code(self, email_data):
        return CloudMailClient.extract_verification_code(self, email_data)

    def extract_invite_link(self, email_data):
        return CloudMailClient.extract_invite_link(self, email_data)

    _html_to_visible_text = staticmethod(CloudMailClient._html_to_visible_text)
    _normalize_email = staticmethod(CloudMailClient._normalize_email)


def create_mail_client():
    return UnifiedMailClient()


def create_mail_client_for_account(account=None, email=None):
    target_email = _normalize_email(email or (account or {}).get("email"))

    if account and account.get("cloudmail_account_id"):
        client = CloudMailClient()
        client.login()
        logger.info(
            "[邮箱] create_mail_client_for_account -> CloudMail | email=%s reason=cloudmail_account_id",
            target_email or "(unknown)",
        )
        return client

    if target_email and not _is_outlook_hosted_email(target_email):
        client = CloudMailClient()
        client.login()
        logger.info(
            "[邮箱] create_mail_client_for_account -> CloudMail | email=%s reason=non_outlook_host",
            target_email,
        )
        return client

    if target_email:
        try:
            from autoteam.mailboxes import find_mailbox

            mailbox = find_mailbox(target_email, include_secrets=True)
        except Exception:
            mailbox = None

        if mailbox and (mailbox.get("provider") or "").lower() == "outlook":
            client = OutlookMailClient(
                client_id=mailbox.get("client_id"),
                refresh_token=mailbox.get("oauth_token"),
                tenant_id=mailbox.get("tenant_id") or "common",
                client_secret=mailbox.get("client_secret") or "",
            )
            client.login()
            logger.info(
                "[邮箱] create_mail_client_for_account -> Outlook mailbox | email=%s tenant=%s",
                target_email,
                mailbox.get("tenant_id") or "common",
            )
            return client

        if _outlook_configured():
            client = OutlookMailClient()
            client.login()
            logger.info("[邮箱] create_mail_client_for_account -> Outlook global | email=%s", target_email)
            return client

        raise RuntimeError(f"{target_email} 未在邮箱管理中配置 Outlook 凭证，且未配置全局 Outlook 凭证")

    logger.info("[邮箱] create_mail_client_for_account -> unified default")
    return create_mail_client()


def outlook_enabled():
    return _prefers_outlook()


def verify_outlook_credentials():
    client = OutlookMailClient()
    client.login()
    return client.get_mailbox_profile()
