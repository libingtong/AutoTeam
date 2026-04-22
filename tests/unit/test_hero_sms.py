from autoteam.hero_sms import HeroSmsClient, HeroSmsError


class _FakeResponse:
    def __init__(self, text, status_code=200):
        self.text = text
        self.status_code = status_code


class _FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        if not self._responses:
            raise AssertionError("no fake response left")
        return self._responses.pop(0)


def test_hero_sms_client_parses_balance_and_number():
    session = _FakeSession(
        [
            _FakeResponse("ACCESS_BALANCE:12.5"),
            _FakeResponse("ACCESS_NUMBER:123456789:+66999999999"),
        ]
    )
    client = HeroSmsClient(
        api_key="hero-key",
        base_url="https://hero-sms.test/stubs/handler_api.php",
        default_country=52,
        default_service="dr",
        session=session,
    )

    assert client.get_balance() == 12.5

    activation = client.get_number()

    assert activation.activation_id == "123456789"
    assert activation.phone_number == "+66999999999"
    assert activation.country == 52
    assert activation.service == "dr"
    assert session.calls[1]["params"]["country"] == 52
    assert session.calls[1]["params"]["service"] == "dr"


def test_hero_sms_wait_for_code_returns_status_ok():
    session = _FakeSession(
        [
            _FakeResponse("STATUS_WAIT_CODE"),
            _FakeResponse("STATUS_OK:654321"),
        ]
    )
    client = HeroSmsClient(
        api_key="hero-key",
        base_url="https://hero-sms.test/stubs/handler_api.php",
        session=session,
        poll_interval=0,
        poll_timeout=5,
    )

    status = client.wait_for_code("9001", timeout_seconds=2, poll_interval=0)

    assert status.activation_id == "9001"
    assert status.status == "STATUS_OK"
    assert status.code == "654321"
    assert status.has_code is True
    assert status.is_terminal is True


def test_hero_sms_client_raises_on_business_error():
    session = _FakeSession([_FakeResponse('{"title":"BAD_KEY","details":"invalid api key"}', status_code=401)])
    client = HeroSmsClient(api_key="hero-key", session=session)

    try:
        client.get_balance()
    except HeroSmsError as exc:
        assert exc.title == "BAD_KEY"
        assert "invalid api key" in str(exc)
    else:
        raise AssertionError("expected HeroSmsError")


def test_hero_sms_client_supports_reactivate_and_get_all_sms():
    session = _FakeSession(
        [
            _FakeResponse(
                '{"data":[{"id":"3416693217","phoneFrom":"OpenAI","code":"123456","text":"OpenAI code 123456","service":"dr","date":"2026-02-16T12:36:59+03:00","type":"sms"}]}'
            ),
            _FakeResponse(
                '{"activationId":"222","phoneNumber":"66999999999","activationCost":0,"countryCode":52,"canGetAnotherSms":true}'
            ),
            _FakeResponse("", status_code=204),
        ]
    )
    client = HeroSmsClient(api_key="hero-key", session=session)

    messages = client.get_all_sms("111")
    reactivated = client.reactivate("111")
    finish_result = client.finish_activation("222")

    assert messages[0]["id"] == "3416693217"
    assert messages[0]["code"] == "123456"
    assert reactivated["activation_id"] == "222"
    assert reactivated["phone_number"] == "66999999999"
    assert reactivated["can_get_another_sms"] is True
    assert finish_result == "ACCESS_FINISH"
