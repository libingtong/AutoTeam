#!/usr/bin/env python3
import autoteam.display  # noqa: F401 — 自动设置虚拟显示器

"""
ChatGPT Team 自动邀请 + 注册工具

完整流程:
1. CloudMail 创建临时邮箱
2. ChatGPT API 发送 Team 邀请
3. CloudMail 收取邀请邮件，提取邀请链接
4. Playwright 打开邀请链接，注册 ChatGPT 账号
5. CloudMail 收取验证码邮件，自动填入
6. 完成注册并加入 workspace

用法:
    python invite.py
"""

import json
import logging
import os
import sys
import time

from playwright.sync_api import sync_playwright

from autoteam.chatgpt_api import ChatGPTTeamAPI
from autoteam.config import get_playwright_launch_options
from autoteam.mail_provider import create_mail_client

logger = logging.getLogger(__name__)

MAIL_TIMEOUT = int(os.environ.get("MAIL_TIMEOUT", "180"))
SCREENSHOT_DIR = "screenshots"
_INVITE_EMAIL_SELECTORS = [
    'input[name="email"]',
    'input[type="email"]',
    'input[placeholder*="email" i]',
    'input[id="email"]',
    "#email-input",
    'input[autocomplete="email"]',
    'input[autocomplete="username"]',
]
_INVITE_PASSWORD_SELECTORS = [
    'input[name="password"]',
    'input[type="password"]',
    'input[id="password"]',
]
_INVITE_CODE_SELECTORS = [
    'input[name="code"]',
    'input[placeholder*="code" i]',
    'input[placeholder*="验证" i]',
    'input[type="text"]',
    'input[inputmode="numeric"]',
]


def screenshot(page, name):
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    path = f"{SCREENSHOT_DIR}/{name}"
    page.screenshot(path=path, full_page=True)
    logger.debug("[截图] %s", path)


def find_and_click(page, selectors, label="元素", timeout=3000):
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.is_visible(timeout=timeout):
                logger.debug("[注册] 找到%s: %s", label, sel)
                loc.click()
                return True
        except Exception:
            continue
    return False


def find_visible(page, selectors, label="元素", timeout=3000):
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.is_visible(timeout=timeout):
                logger.debug("[注册] 找到%s: %s", label, sel)
                return loc
        except Exception:
            continue
    return None


def _page_excerpt(page, limit=240):
    try:
        return page.locator("body").inner_text(timeout=1500)[:limit].replace("\n", " ")
    except Exception:
        return ""


def _capture_invite_step_debug(page, stage):
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    payload = {
        "stage": stage,
        "url": page.url,
        "body_excerpt": _page_excerpt(page, limit=500),
    }
    try:
        payload = page.evaluate(
            """(stage) => {
                const pick = (el) => {
                    if (!el) return null;
                    const text = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
                    const attrs = {};
                    for (const name of ['type', 'name', 'id', 'placeholder', 'autocomplete', 'role', 'aria-label']) {
                        const value = el.getAttribute && el.getAttribute(name);
                        if (value) attrs[name] = value;
                    }
                    if ('value' in el && typeof el.value === 'string') {
                        attrs.value = el.value;
                    }
                    return {tag: el.tagName.toLowerCase(), text: text.slice(0, 120), attrs};
                };
                return {
                    stage,
                    url: location.href,
                    title: document.title,
                    body_excerpt: (document.body?.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 500),
                    active_element: pick(document.activeElement),
                    interactive: Array.from(document.querySelectorAll('input, button, a, select, textarea'))
                        .slice(0, 30)
                        .map(pick),
                };
            }""",
            stage,
        )
    except Exception as exc:
        payload["error"] = str(exc)

    path = os.path.join(SCREENSHOT_DIR, f"{stage}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    logger.info("[注册] 已记录页面调试信息: %s", path)
    return {"path": path, "payload": payload}


def _log_invite_step_failure(page, stage, reason, **extra):
    debug = _capture_invite_step_debug(page, stage)
    payload = debug.get("payload", {}) if isinstance(debug, dict) else {}
    summary = {
        "stage": stage,
        "reason": reason,
        "url": payload.get("url") or page.url,
        "title": payload.get("title", ""),
        "body_excerpt": payload.get("body_excerpt", ""),
        "active_element": payload.get("active_element"),
        "interactive": (payload.get("interactive") or [])[:12],
        "debug_path": debug.get("path") if isinstance(debug, dict) else "",
    }
    if extra:
        summary["extra"] = extra
    logger.warning("[注册] 步骤失败调试 | payload=%s", json.dumps(summary, ensure_ascii=False))
    return debug


def _detect_invite_register_step(page):
    url = (page.url or "").lower()
    if "email-verification" in url:
        return "code"
    if "about-you" in url:
        return "profile"
    if "create-account/password" in url or url.endswith("/password"):
        return "password"
    if "chatgpt.com" in url and "auth" not in url:
        return "completed"

    try:
        if find_visible(page, _INVITE_PASSWORD_SELECTORS, timeout=300):
            return "password"
    except Exception:
        pass

    try:
        otp_inputs = page.locator('input[maxlength="1"], input[inputmode="numeric"], input[name="code"]').all()
        if otp_inputs:
            return "code"
    except Exception:
        pass

    try:
        if page.locator('input[name="name"], [role="spinbutton"]').first.is_visible(timeout=300):
            return "profile"
    except Exception:
        pass

    try:
        if find_visible(page, _INVITE_EMAIL_SELECTORS, timeout=300):
            return "email"
    except Exception:
        pass

    if "log-in-or-create-account" in url or url.endswith("/auth/login"):
        return "email"
    return "unknown"


def _wait_for_invite_register_step(page, allowed_steps, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        step = _detect_invite_register_step(page)
        if step in allowed_steps:
            return step
        time.sleep(0.5)
    return _detect_invite_register_step(page)


def wait_for_cloudflare(page, max_wait=60):
    for i in range(max_wait // 5):
        html = page.content()[:2000].lower()
        if "verify you are human" not in html and "challenge" not in page.url:
            return True
        logger.info("[注册] 等待 Cloudflare... (%ds)", i * 5)
        time.sleep(5)
    return False


def register_with_invite(page, invite_link, email, mail_client, password=None):
    """用邀请链接注册 ChatGPT 账号并加入 workspace，返回 (success, password)"""

    logger.info("[注册] 打开邀请链接...")
    page.goto(invite_link, wait_until="domcontentloaded", timeout=60000)
    time.sleep(5)
    wait_for_cloudflare(page)
    screenshot(page, "reg_01_invite_page.png")
    logger.info("[注册] 当前 URL: %s", page.url)

    # 可能需要点击 Sign up
    find_and_click(
        page,
        [
            'button:has-text("Sign up")',
            'a:has-text("Sign up")',
            'button:has-text("Create account")',
            'a:has-text("Create account")',
            'button:has-text("注册")',
        ],
        "注册按钮",
        timeout=5000,
    )
    time.sleep(3)
    screenshot(page, "reg_02_signup.png")

    # 输入邮箱
    logger.info("[注册] 输入邮箱: %s", email)
    email_step = _wait_for_invite_register_step(page, {"email", "password", "code", "profile", "completed"}, timeout=10)
    logger.info("[注册] 邮箱步骤检测: %s | URL: %s", email_step, page.url)
    email_input = None

    if email_step == "email":
        email_input = find_visible(page, _INVITE_EMAIL_SELECTORS, "邮箱输入框")
        if not email_input:
            logger.warning("[注册] 邮箱步骤未发现邮箱输入框，停止后续流程 | URL: %s | body=%s", page.url, _page_excerpt(page))
            screenshot(page, "reg_03_missing_email_input.png")
            _log_invite_step_failure(
                page,
                "reg_03_missing_email_input",
                "email_step_without_visible_input",
                expected_step="email",
                attempted_selectors=_INVITE_EMAIL_SELECTORS,
            )
            return False, password

        try:
            current_value = ""
            try:
                current_value = (email_input.input_value(timeout=500) or "").strip()
            except Exception:
                current_value = ""

            if email_input.is_editable(timeout=500):
                email_input.fill(email)
                logger.info("[注册] 邮箱已填入 | before=%s after=%s", current_value, email)
            elif current_value.lower() == email.lower():
                logger.info("[注册] 邮箱框已自动填入且不可编辑: %s", current_value)
            else:
                logger.warning(
                    "[注册] 邮箱框不可编辑且值异常，停止后续流程 | expected=%s actual=%s",
                    email,
                    current_value,
                )
                screenshot(page, "reg_03_invalid_prefilled_email.png")
                _log_invite_step_failure(
                    page,
                    "reg_03_invalid_prefilled_email",
                    "email_input_readonly_with_unexpected_value",
                    expected_email=email,
                    actual_value=current_value,
                )
                return False, password
        except Exception as exc:
            logger.warning("[注册] 填写邮箱失败，停止后续流程: %s", exc)
            screenshot(page, "reg_03_email_fill_failed.png")
            _log_invite_step_failure(
                page,
                "reg_03_email_fill_failed",
                "email_fill_exception",
                error=str(exc),
            )
            return False, password

        time.sleep(1)

        find_and_click(
            page,
            [
                'button:has-text("Continue")',
                'button:has-text("继续")',
                'button[type="submit"]',
            ],
            "继续按钮",
        )
        time.sleep(5)
        screenshot(page, "reg_03_after_email.png")
        next_step = _wait_for_invite_register_step(page, {"email", "password", "code", "profile", "completed"}, timeout=10)
        logger.info("[注册] 提交邮箱后状态: %s | URL: %s", next_step, page.url)
    elif email_step in {"password", "code", "profile", "completed"}:
        logger.info("[注册] 邀请链接已跳过邮箱步骤: %s", email_step)
    else:
        logger.warning("[注册] 无法确认邮箱步骤，停止后续流程 | URL: %s | body=%s", page.url, _page_excerpt(page))
        screenshot(page, "reg_03_unknown_email_step.png")
        _log_invite_step_failure(
            page,
            "reg_03_unknown_email_step",
            "unable_to_classify_step_before_email_submit",
            detected_step=email_step,
        )
        return False, password

    # 可能需要输入密码（注册流程）
    pwd_input = find_visible(
        page,
        _INVITE_PASSWORD_SELECTORS,
        "密码输入框",
        timeout=5000,
    )

    if pwd_input:
        if not password:
            import uuid

            password = f"Tmp_{uuid.uuid4().hex[:14]}!A"
        logger.info("[注册] 设置密码: %s", password)
        pwd_input.fill(password)
        time.sleep(1)

        find_and_click(
            page,
            [
                'button:has-text("Continue")',
                'button:has-text("继续")',
                'button[type="submit"]',
            ],
            "继续按钮",
        )
        time.sleep(5)
        screenshot(page, "reg_04_after_password.png")

    # 等待验证码邮件
    logger.info("[注册] 等待 ChatGPT 发送验证码到 %s...", email)
    verification_code = None
    try:
        # 搜索来自 OpenAI 的验证码邮件（不是邀请邮件）
        start = time.time()
        while time.time() - start < MAIL_TIMEOUT:
            emails = mail_client.search_emails_by_recipient(email, size=10)
            for em in emails:
                subject = em.get("subject", "").lower()
                sender = em.get("sendEmail", "").lower()
                # 跳过邀请邮件，只要验证码邮件
                if "invited" in subject or "invitation" in subject:
                    continue
                if "openai" in sender or "chatgpt" in sender:
                    verification_code = mail_client.extract_verification_code(em)
                    if verification_code:
                        logger.info("[CloudMail] 收到验证码: %s", verification_code)
                        break
            if verification_code:
                break
            elapsed = int(time.time() - start)
            print(f"\r[CloudMail] 等待验证码... ({elapsed}s)", end="", flush=True)
            time.sleep(3)
    except Exception as e:
        logger.error("[注册] 等待验证码异常: %s", e)

    if not verification_code:
        logger.warning("[注册] 未自动获取到验证码")
        screenshot(page, "reg_05_no_code.png")
        return False, password

    # 输入验证码
    logger.info("[注册] 输入验证码: %s", verification_code)
    screenshot(page, "reg_05_before_code.png")

    # 检查是否是多个单字符输入框
    single_inputs = page.locator('input[maxlength="1"]').all()
    if len(single_inputs) >= 4:
        logger.debug("[注册] 检测到 %d 个单字符输入框", len(single_inputs))
        for i, char in enumerate(verification_code):
            if i < len(single_inputs):
                single_inputs[i].fill(char)
                time.sleep(0.2)
    else:
        code_input = find_visible(
            page,
            _INVITE_CODE_SELECTORS,
            "验证码输入框",
        )
        if code_input:
            code_input.fill(verification_code)
        else:
            logger.warning("[注册] 未找到验证码输入框")
            screenshot(page, "reg_05_no_code_input.png")
            return False, password

    time.sleep(1)

    # 点击确认
    find_and_click(
        page,
        [
            'button:has-text("Continue")',
            'button:has-text("Verify")',
            'button:has-text("Submit")',
            'button[type="submit"]',
        ],
        "确认按钮",
    )

    time.sleep(8)
    screenshot(page, "reg_06_after_code.png")
    logger.info("[注册] 当前 URL: %s", page.url)

    # 填写个人信息（全名 + 生日/年龄）
    name_input = find_visible(
        page,
        [
            'input[name="name"]',
            'input[placeholder*="name" i]',
            'input[id="name"]',
            'input[placeholder*="全名" i]',
        ],
        "名字输入框",
        timeout=5000,
    )

    if name_input:
        name_input.fill("User")
        time.sleep(0.5)

    # 自适应：生日日期（spinbutton）或年龄（普通 input）
    filled_age = False
    spinbuttons = page.locator('[role="spinbutton"]').all()
    if len(spinbuttons) >= 3:
        # 类型 A：React Aria DateField（年/月/日 spinbutton）
        try:
            page.locator("text=生日日期").click()
            time.sleep(0.5)
        except Exception:
            pass
        for sb, val in zip(spinbuttons[:3], ["1995", "06", "15"]):
            sb.click(force=True)
            time.sleep(0.2)
            page.keyboard.type(val, delay=80)
            time.sleep(0.3)
        logger.info("[注册] 填入生日: 1995/06/15 (spinbutton)")
        filled_age = True
    else:
        # 类型 B：普通年龄数字输入框
        age_input = find_visible(
            page,
            [
                'input[name="age"]',
                'input[id="age"]',
                'input[placeholder*="age" i]',
                'input[placeholder*="年龄" i]',
                'input[type="number"]',
            ],
            "年龄输入框",
            timeout=3000,
        )
        if age_input:
            age_input.fill("25")
            logger.info("[注册] 填入年龄: 25")
            filled_age = True

    if name_input or filled_age:
        find_and_click(
            page,
            [
                'button:has-text("完成帐户创建")',
                'button:has-text("Complete")',
                'button:has-text("Continue")',
                'button:has-text("Agree")',
                'button[type="submit"]',
            ],
            "完成按钮",
        )
        time.sleep(8)
        screenshot(page, "reg_07_after_profile.png")

    # 可能需要接受条款 / 加入 workspace
    find_and_click(
        page,
        [
            'button:has-text("Accept")',
            'button:has-text("Agree")',
            'button:has-text("Join")',
            'button:has-text("Join workspace")',
            'button:has-text("加入")',
            'button:has-text("Accept invite")',
        ],
        "加入/接受按钮",
        timeout=5000,
    )
    time.sleep(5)
    screenshot(page, "reg_08_final.png")

    # 检查结果
    current_url = page.url
    page_text = page.inner_text("body")[:500].lower()

    if "chatgpt.com" in current_url and "auth" not in current_url:
        logger.info("[注册] 注册成功并已加入 workspace!")
        return True, password
    elif "workspace" in page_text or "welcome" in page_text:
        logger.info("[注册] 已加入 workspace!")
        return True, password
    else:
        logger.warning("[注册] 注册流程可能未完成，请查看截图")
        return False, password


def run():
    mail_client = None
    account_id = None
    chatgpt = None

    try:
        # Step 1: 创建临时邮箱
        mail_client = create_mail_client()
        mail_client.login()
        account_id, email = mail_client.create_temp_email()
        logger.info("[邀请] 临时邮箱: %s", email)

        # Step 2: 发送 Team 邀请
        chatgpt = ChatGPTTeamAPI()
        chatgpt.start()
        status, data = chatgpt.invite_member(email)

        if status != 200:
            logger.error("[邀请] 邀请失败 (HTTP %d)", status)
            return False
        logger.info("[邀请] 邀请已发送")

        # Step 3: 等待邀请邮件
        logger.info("[邀请] 等待邀请邮件...")
        invite_link = None
        try:
            email_data = mail_client.wait_for_email(
                to_email=email,
                timeout=MAIL_TIMEOUT,
                sender_keyword="openai",
            )
            invite_link = mail_client.extract_invite_link(email_data)
        except TimeoutError:
            logger.error("[邀请] 等待邀请邮件超时")
        except Exception as e:
            logger.error("[邀请] 获取邀请邮件失败: %s", e)

        if not invite_link:
            logger.error("[邀请] 未获取到邀请链接")
            return False

        logger.info("[邀请] 邀请链接: %s", invite_link)

        # Step 4: 关闭 ChatGPT API 浏览器，开新浏览器做注册
        chatgpt.stop()
        chatgpt = None

        logger.info("[邀请] 开始注册 ChatGPT 账号")

        with sync_playwright() as p:
            browser = p.chromium.launch(**get_playwright_launch_options())
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
            )
            page = context.new_page()

            result, pwd = register_with_invite(page, invite_link, email, mail_client)

            screenshot(page, "final.png")
            browser.close()

        if result:
            logger.info("[邀请] %s 已注册并加入 ChatGPT Team", email)
        else:
            logger.error("[邀请] 流程未完成，请查看 screenshots/ 目录")

        return result

    finally:
        if chatgpt:
            chatgpt.stop()
        # 不删除临时邮箱，保留账号
        if mail_client and account_id:
            logger.info("[邀请] 临时邮箱保留: %s (accountId=%s)", email, account_id)


def main():
    logger.info("ChatGPT Team 自动邀请 + 注册工具")
    result = run()
    sys.exit(0 if result else 1)


if __name__ == "__main__":
    main()
