"""HeroSMS（SMS-Activate 兼容）接码客户端。"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

import requests

from autoteam.config import (
    HERO_SMS_API_KEY,
    HERO_SMS_BASE_URL,
    HERO_SMS_COUNTRY,
    HERO_SMS_POLL_INTERVAL,
    HERO_SMS_POLL_TIMEOUT,
    HERO_SMS_SERVICE,
)

logger = logging.getLogger(__name__)

_STATUS_OK = "STATUS_OK"
_TERMINAL_STATUSES = {_STATUS_OK, "STATUS_CANCEL"}


class HeroSmsError(RuntimeError):
    """HeroSMS API 返回的业务错误。"""

    def __init__(self, title: str, details: str = ""):
        self.title = str(title or "HERO_SMS_ERROR")
        self.details = str(details or "")
        message = self.title if not self.details else f"{self.title}: {self.details}"
        super().__init__(message)


@dataclass
class HeroSmsActivation:
    activation_id: str
    phone_number: str
    service: str
    country: int
    raw: str


@dataclass
class HeroSmsStatus:
    activation_id: str
    status: str
    code: str | None
    detail: str | None
    raw: str

    @property
    def is_terminal(self) -> bool:
        return self.status in _TERMINAL_STATUSES

    @property
    def has_code(self) -> bool:
        return bool(self.code)


def _coerce_bool(value) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes"}:
        return True
    if text in {"0", "false", "no"}:
        return False
    return None


class HeroSmsClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        default_country: int | None = None,
        default_service: str | None = None,
        poll_interval: int | None = None,
        poll_timeout: int | None = None,
        session: requests.Session | None = None,
    ):
        self.api_key = (api_key or HERO_SMS_API_KEY).strip()
        if not self.api_key:
            raise HeroSmsError("HERO_SMS_NOT_CONFIGURED", "未配置 HERO_SMS_API_KEY")

        self.base_url = (base_url or HERO_SMS_BASE_URL).strip()
        self.default_country = int(default_country or HERO_SMS_COUNTRY)
        self.default_service = (default_service or HERO_SMS_SERVICE).strip()
        self.poll_interval = int(poll_interval or HERO_SMS_POLL_INTERVAL)
        self.poll_timeout = int(poll_timeout or HERO_SMS_POLL_TIMEOUT)
        self.session = session or requests.Session()

    @staticmethod
    def _decode_response_payload(response: requests.Response):
        text = response.text.strip()
        if not text:
            return ""

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    @staticmethod
    def _raise_for_payload(payload):
        if isinstance(payload, dict):
            if payload.get("title"):
                raise HeroSmsError(payload.get("title", "HERO_SMS_ERROR"), payload.get("details", ""))
            if payload.get("status") == "error":
                raise HeroSmsError(payload.get("message", "HERO_SMS_ERROR"), payload.get("details", ""))

    def _request(self, action: str, **params):
        query = {"api_key": self.api_key, "action": action}
        for key, value in params.items():
            if value is None or value == "":
                continue
            query[key] = value

        response = self.session.get(self.base_url, params=query, timeout=15)
        payload = self._decode_response_payload(response)

        if response.status_code >= 400:
            if isinstance(payload, str):
                raise HeroSmsError(f"HTTP_{response.status_code}", payload)
            self._raise_for_payload(payload)
            raise HeroSmsError(f"HTTP_{response.status_code}")

        self._raise_for_payload(payload)
        return payload

    @staticmethod
    def _ensure_string_response(payload, fallback_title: str) -> str:
        if isinstance(payload, str):
            return payload.strip()
        raise HeroSmsError(fallback_title, f"unexpected payload: {payload!r}")

    @staticmethod
    def _parse_status(activation_id: str, raw: str) -> HeroSmsStatus:
        status, _, detail = raw.partition(":")
        detail = detail or None
        code = detail if status == _STATUS_OK else None
        return HeroSmsStatus(
            activation_id=str(activation_id),
            status=status,
            code=code,
            detail=detail,
            raw=raw,
        )

    @staticmethod
    def _normalize_activation_object(payload, fallback_activation_id: str | None = None):
        if not isinstance(payload, dict):
            raise HeroSmsError("HERO_SMS_ACTIVATION_ERROR", f"unexpected payload: {payload!r}")

        activation_id = str(payload.get("activationId") or fallback_activation_id or "")
        if not activation_id:
            raise HeroSmsError("HERO_SMS_ACTIVATION_ERROR", f"missing activationId: {payload!r}")

        country_code = payload.get("countryCode")
        return {
            "activation_id": activation_id,
            "phone_number": str(payload.get("phoneNumber") or ""),
            "country": int(country_code) if country_code not in (None, "") else None,
            "activation_cost": payload.get("activationCost"),
            "can_get_another_sms": _coerce_bool(payload.get("canGetAnotherSms")),
            "activation_time": payload.get("activationTime"),
            "activation_end_time": payload.get("activationEndTime"),
            "activation_operator": payload.get("activationOperator"),
            "raw": payload,
        }

    def get_balance(self) -> float:
        raw = self._ensure_string_response(self._request("getBalance"), "HERO_SMS_BALANCE_ERROR")
        if not raw.startswith("ACCESS_BALANCE:"):
            raise HeroSmsError("HERO_SMS_BALANCE_ERROR", raw)
        return float(raw.split(":", 1)[1])

    def get_number(self, service: str | None = None, country: int | None = None) -> HeroSmsActivation:
        resolved_service = (service or self.default_service).strip()
        resolved_country = int(country or self.default_country)
        raw = self._ensure_string_response(
            self._request("getNumber", service=resolved_service, country=resolved_country),
            "HERO_SMS_NUMBER_ERROR",
        )
        if not raw.startswith("ACCESS_NUMBER:"):
            raise HeroSmsError("HERO_SMS_NUMBER_ERROR", raw)
        _prefix, activation_id, phone_number = raw.split(":", 2)
        return HeroSmsActivation(
            activation_id=activation_id,
            phone_number=phone_number,
            service=resolved_service,
            country=resolved_country,
            raw=raw,
        )

    def get_status(self, activation_id: str) -> HeroSmsStatus:
        raw = self._ensure_string_response(self._request("getStatus", id=activation_id), "HERO_SMS_STATUS_ERROR")
        return self._parse_status(activation_id, raw)

    def get_all_sms(self, activation_id: str, size: int = 100, page: int = 1) -> list[dict]:
        payload = self._request("getAllSms", id=activation_id, size=size, page=page)
        if not isinstance(payload, dict):
            raise HeroSmsError("HERO_SMS_ALL_SMS_ERROR", f"unexpected payload: {payload!r}")
        data = payload.get("data") or []
        if not isinstance(data, list):
            raise HeroSmsError("HERO_SMS_ALL_SMS_ERROR", f"unexpected sms list: {payload!r}")
        return data

    def wait_for_code(
        self,
        activation_id: str,
        timeout_seconds: int | None = None,
        poll_interval: int | None = None,
    ) -> HeroSmsStatus:
        timeout_seconds = int(timeout_seconds or self.poll_timeout)
        poll_interval = int(poll_interval or self.poll_interval)
        deadline = time.time() + timeout_seconds
        last_status = self.get_status(activation_id)

        while time.time() < deadline:
            if last_status.has_code or last_status.is_terminal:
                return last_status
            time.sleep(poll_interval)
            last_status = self.get_status(activation_id)

        return last_status

    def set_status(self, activation_id: str, status: int) -> str:
        return self._ensure_string_response(
            self._request("setStatus", id=activation_id, status=status),
            "HERO_SMS_SET_STATUS_ERROR",
        )

    def finish_activation(self, activation_id: str) -> str:
        self._request("finishActivation", id=activation_id)
        return "ACCESS_FINISH"

    def complete_activation(self, activation_id: str) -> str:
        return self.set_status(activation_id, 6)

    def cancel_activation(self, activation_id: str) -> str:
        return self.set_status(activation_id, 8)

    def request_retry(self, activation_id: str) -> str:
        return self.set_status(activation_id, 3)

    def reactivate(self, activation_id: str) -> dict:
        payload = self._request("reactivate", id=activation_id)
        return self._normalize_activation_object(payload, fallback_activation_id=activation_id)
