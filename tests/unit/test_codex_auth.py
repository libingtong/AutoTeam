from types import SimpleNamespace

from autoteam import codex_auth


def test_normalize_phone_input_for_thailand_strips_country_code():
    assert codex_auth._normalize_phone_input("+66 80 314 5636", 52) == "803145636"
    assert codex_auth._normalize_phone_input("66803145636", 52) == "803145636"
    assert codex_auth._normalize_phone_input("0829815467", 52) == "829815467"


def test_sms_verification_session_tracks_seen_messages_and_reactivation():
    class FakeClient:
        poll_timeout = 1
        poll_interval = 0

        def __init__(self):
            self.finished = []
            self.current_activation = "a1"

        def get_all_sms(self, activation_id):
            if activation_id == "a1":
                return [
                    {"id": "sms-1", "code": "111111", "date": "2026-04-21T10:00:00Z"},
                    {"id": "sms-2", "code": "222222", "date": "2026-04-21T10:05:00Z"},
                ]
            if activation_id == "a2":
                return [
                    {"id": "sms-1", "code": "111111", "date": "2026-04-21T10:00:00Z"},
                    {"id": "sms-2", "code": "222222", "date": "2026-04-21T10:05:00Z"},
                    {"id": "sms-3", "code": "333333", "date": "2026-04-21T10:10:00Z"},
                ]
            return []

        def finish_activation(self, activation_id):
            self.finished.append(activation_id)

        def reactivate(self, activation_id):
            assert activation_id == "a1"
            return {"activation_id": "a2", "phone_number": "66803145636"}

    activation = SimpleNamespace(
        activation_id="a1",
        phone_number="66803145636",
        service="dr",
        country=52,
    )
    client = FakeClient()
    session = codex_auth._SmsVerificationSession(client, activation)

    sms = session.wait_for_next_sms(timeout_seconds=1, poll_interval=0)
    assert sms["id"] == "sms-2"

    session.confirm_success()
    assert client.finished == ["a1"]
    assert session.completed_uses == 1
    assert "sms-2" in session.seen_sms_ids

    session.reactivate()
    assert session.activation_id == "a2"
    assert "sms-3" in session.seen_sms_ids
    assert session.pending_sms is None


def test_find_phone_input_accepts_text_input_with_phone_hints():
    class FakeLocator:
        def __init__(self, attrs):
            self.attrs = attrs
            self.first = self

        def all(self):
            return [self]

        def is_visible(self, timeout=0):
            return True

        def get_attribute(self, name):
            return self.attrs.get(name)

        def evaluate(self, _script):
            return {
                "tag": self.attrs.get("tag", "input"),
                "contentEditable": False,
                "disabled": False,
                "readOnly": False,
            }

    class FakeFrame:
        def __init__(self, mapping):
            self.mapping = mapping

        def locator(self, selector):
            if selector in self.mapping:
                return FakeLocator(self.mapping[selector])
            raise RuntimeError("selector not found")

    frame = FakeFrame(
        {
            'input:not([type="hidden"]):not([type="submit"]):not([type="password"]):not([type="email"])': {
                "type": "text",
                "name": "__reservedForPhoneNumberInput_tel",
                "autocomplete": "tel",
                "placeholder": "电话号码",
                "aria-label": "国家号码",
            }
        }
    )
    page = SimpleNamespace(main_frame=frame, frames=[], url="https://auth.openai.com/phone-verification")

    locator = codex_auth._find_phone_input(page, timeout=10)

    assert locator is not None


def test_find_phone_input_rejects_link_nodes():
    class FakeLocator:
        def __init__(self, attrs):
            self.attrs = attrs
            self.first = self

        def all(self):
            return [self]

        def is_visible(self, timeout=0):
            return True

        def get_attribute(self, name):
            return self.attrs.get(name)

        def evaluate(self, _script):
            return {
                "tag": self.attrs.get("tag", "a"),
                "contentEditable": False,
                "disabled": False,
                "readOnly": False,
            }

    class FakeFrame:
        def locator(self, selector):
            return FakeLocator({"tag": "a"})

    page = SimpleNamespace(main_frame=FakeFrame(), frames=[], url="https://auth.openai.com/phone-verification")

    locator = codex_auth._find_phone_input(page, timeout=10)

    assert locator is None


def test_select_country_returns_true_when_target_country_already_selected():
    automation = codex_auth._PhoneVerificationAutomation(email="user@example.com")

    class FakePage:
        pass

    page = FakePage()
    automation._selected_country_text = lambda _page: "泰国 (+66)"

    assert automation._select_country(page, 52) is True


def test_select_country_via_native_select_returns_true_when_option_matches():
    automation = codex_auth._PhoneVerificationAutomation(email="user@example.com")

    class FakePage:
        def evaluate(self, _script, _params):
            return "泰国 (+66)"

    assert automation._select_country_via_native_select(FakePage(), 52) is True


def test_phone_input_candidate_score_prefers_tel_input():
    tel_score = codex_auth._phone_input_candidate_score(
        {
            "type": "tel",
            "name": "__reservedForPhoneNumberInput_tel",
            "autocomplete": "tel",
            "placeholder": "电话号码",
            "aria-label": "国家号码",
        }
    )
    text_score = codex_auth._phone_input_candidate_score(
        {
            "type": "text",
            "name": "",
            "autocomplete": "",
            "placeholder": "",
            "aria-label": "",
        }
    )

    assert tel_score > text_score


def test_set_phone_input_value_prefers_dom_setter():
    automation = codex_auth._PhoneVerificationAutomation(email="user@example.com")
    calls = []

    class FakeLocator:
        def click(self):
            calls.append("click")

        def evaluate(self, _script, value):
            calls.append(("evaluate", value))

        def fill(self, value):
            calls.append(("fill", value))

    locator = FakeLocator()

    assert automation._set_phone_input_value(locator, "961867983") is True
    assert calls == ["click", ("evaluate", "961867983")]


def test_phone_verification_code_page_rejects_email_verification(monkeypatch):
    page = SimpleNamespace(url="https://auth.openai.com/email-verification")
    monkeypatch.setattr(codex_auth, "_page_body_text", lambda _page, timeout=1500: "检查您的收件箱 重新发送电子邮件")
    monkeypatch.setattr(codex_auth, "_is_otp_input_visible", lambda _page, timeout=500: True)

    assert codex_auth._is_phone_verification_code_page(page) is False


def test_phone_verification_code_page_accepts_add_phone_sms_page(monkeypatch):
    page = SimpleNamespace(url="https://auth.openai.com/add-phone")
    monkeypatch.setattr(codex_auth, "_page_body_text", lambda _page, timeout=1500: "查看你的手机 重新发送短信 WhatsApp")
    monkeypatch.setattr(codex_auth, "_is_otp_input_visible", lambda _page, timeout=500: True)

    assert codex_auth._is_phone_verification_code_page(page) is True
