# 配置说明

## `.env` 配置项

首次运行任何命令时会自动进入配置向导；setup 保存时会验证连通性。也可以手动编辑：

```bash
cp .env.example .env
```

| 配置项 | 说明 | 必填 |
|--------|------|------|
| `MAIL_PROVIDER` | 验证码邮箱提供方：`cloudmail` 或 `outlook` | 否（默认 `cloudmail`） |
| `ACCOUNT_CREATE_STRATEGY` | 建号策略：`direct` 或 `invite_first` | 否（默认 `direct`） |
| `CLOUDMAIL_BASE_URL` | CloudMail API 地址 | 是 |
| `CLOUDMAIL_EMAIL` | CloudMail 登录邮箱 | 是 |
| `CLOUDMAIL_PASSWORD` | CloudMail 登录密码 | 是 |
| `CLOUDMAIL_DOMAIN` | 临时邮箱域名（如 `@example.com`） | 是 |
| `OUTLOOK_TENANT_ID` | Outlook / Microsoft Entra tenant，通常填 `common` | 否 |
| `OUTLOOK_CLIENT_ID` | Outlook OAuth 2.0 Client ID | 仅全局 Outlook provider 模式必填 |
| `OUTLOOK_CLIENT_SECRET` | Outlook OAuth 2.0 Client Secret | 否 |
| `OUTLOOK_REFRESH_TOKEN` | Outlook OAuth 2.0 refresh token | 仅全局 Outlook provider 模式必填 |
| `CPA_URL` | CLIProxyAPI 地址 | 是（留空使用默认 `http://127.0.0.1:8317`） |
| `CPA_KEY` | CPA 管理密钥 | 是 |
| `HERO_SMS_API_KEY` | HeroSMS API Key；配置后启用短信接码 | 否 |
| `HERO_SMS_COUNTRY` | HeroSMS 国家代码 | 否（默认 `52`，泰国） |
| `HERO_SMS_SERVICE` | HeroSMS 服务代码 | 否（默认 `dr`，OpenAI） |
| `HERO_SMS_BASE_URL` | HeroSMS API 地址 | 否（默认 `https://hero-sms.com/stubs/handler_api.php`） |
| `HERO_SMS_POLL_INTERVAL` | HeroSMS 轮询间隔（秒） | 否（默认 `3`） |
| `HERO_SMS_POLL_TIMEOUT` | HeroSMS 轮询超时（秒） | 否（默认 `180`） |
| `API_KEY` | Web 面板 / API 鉴权密钥 | 是（首次启动可自动生成） |
| `PLAYWRIGHT_PROXY_URL` | Playwright 浏览器代理 URL，如 `socks5://user:pass@host:port` | 否 |
| `PLAYWRIGHT_PROXY_BYPASS` | Playwright 代理绕过列表，如 `localhost,127.0.0.1` | 否 |
| `AUTO_CHECK_THRESHOLD` | 额度低于此百分比触发轮转 | 否（默认 `10`） |
| `AUTO_CHECK_INTERVAL` | 巡检间隔（秒） | 否（默认 `300`） |
| `AUTO_CHECK_MIN_LOW` | 至少几个账号低于阈值才触发 | 否（默认 `2`） |

## Playwright 代理

AutoTeam 的浏览器流量（ChatGPT 登录、邀请接受、Codex OAuth 等）现在支持单独配置代理。

推荐优先使用一个环境变量：

```dotenv
PLAYWRIGHT_PROXY_URL=socks5://host.docker.internal:1080
PLAYWRIGHT_PROXY_BYPASS=localhost,127.0.0.1
```

如果代理需要认证，也可以直接写进 URL：

```dotenv
PLAYWRIGHT_PROXY_URL=socks5://username:password@host.docker.internal:1080
```

说明：

- `PLAYWRIGHT_PROXY_URL` 会被解析为 Playwright 所需的 `server` / `username` / `password` 字段
- `PLAYWRIGHT_PROXY_BYPASS` 建议至少包含 `localhost,127.0.0.1`，避免本地回调或容器内本地服务误走代理

### 内联注释

`.env` 支持尾部内联注释，例如：

```env
AUTO_CHECK_INTERVAL=300  # 5 分钟
```

Windows / macOS 下也会按 UTF-8 正常读取。

## 验证码邮箱模式

AutoTeam 现在支持两种验证码收取方式：

- `MAIL_PROVIDER=cloudmail`：沿用现有 CloudMail / 域名邮箱方式
- `MAIL_PROVIDER=outlook`：使用 Microsoft OAuth 2.0 refresh token + Graph Inbox 读码

Outlook 模式的最小配置：

```dotenv
MAIL_PROVIDER=outlook
OUTLOOK_TENANT_ID=common
OUTLOOK_CLIENT_ID=your_app_client_id
OUTLOOK_CLIENT_SECRET=
OUTLOOK_REFRESH_TOKEN=your_refresh_token
```

说明：

- Outlook 模式只替换“读验证码”这一步；自动创建临时邮箱仍由 CloudMail 负责
- 因此自动注册 / 自动补号场景下，`CLOUDMAIL_*` 仍建议保持可用
- 如果你只使用“邮箱管理”页里的逐邮箱 Outlook token，启动阶段不会强制要求全局 `OUTLOOK_CLIENT_ID / OUTLOOK_REFRESH_TOKEN`
- 首次 `refresh token` 获取可参考用户提供的 Outlook OAuth 参考实现，或自行在 Azure / Microsoft Entra 应用中完成授权

## 建号策略

AutoTeam 现在支持两种新号创建路径：

- `ACCOUNT_CREATE_STRATEGY=direct`：默认模式。直接注册 ChatGPT，依赖域名自动加入 workspace
- `ACCOUNT_CREATE_STRATEGY=invite_first`：主号先发 Team 邀请，再等待邀请邮件并沿邀请链接完成注册

示例：

```dotenv
ACCOUNT_CREATE_STRATEGY=invite_first
```

说明：

- `fill` / `rotate` / `add` 中的新号创建都复用该策略
- `invite_first` 会先尝试续跑已有 pending invite，再主动发起新邀请
- 邀请成功但注册未完成时，本地账号会保留 `pending`，便于后续续跑

## HeroSMS 短信接码

AutoTeam 现已接入 HeroSMS 的 SMS-Activate 兼容接口，供后续注册 / 登录链路复用。

默认值：

```dotenv
HERO_SMS_COUNTRY=52
HERO_SMS_SERVICE=dr
HERO_SMS_BASE_URL=https://hero-sms.com/stubs/handler_api.php
```

说明：

- `52` 对应泰国
- `dr` 对应 OpenAI
- 当前只完成 API 对接；浏览器自动填写短信验证码尚未接入主流程
- 后端默认把一个号码封装成最多 3 次复用的短信会话

最小配置示例：

```dotenv
HERO_SMS_API_KEY=your_hero_sms_key
HERO_SMS_COUNTRY=52
HERO_SMS_SERVICE=dr
```

## 管理员登录态

首次启动后，在 Web 面板「设置」页或命令行完成主号登录：

```bash
uv run autoteam admin-login
uv run autoteam admin-login --email you@example.com
```

系统会自动保存到 `state.json`，包括：
- 邮箱
- session token
- workspace ID
- workspace 名称
- 密码（如果你走的是密码登录）

## 主号 Codex 同步

`main-codex-sync` 用于把管理员主号的 Codex 登录态单独同步到 CPA。

- **前置条件**：先完成 `admin-login`
- **结果文件**：`auths/codex-main-*.json`
- **作用范围**：主号专用，不进入轮转池

```bash
uv run autoteam main-codex-sync
```

## 认证文件格式

兼容 CLIProxyAPI，文件名格式：

```text
codex-{email}-{plan_type}-{hash}.json
```

文件内容示例：

```json
{
  "type": "codex",
  "id_token": "eyJ...",
  "access_token": "eyJ...",
  "refresh_token": "rt_...",
  "account_id": "...",
  "email": "...",
  "expired": "2026-04-20T10:00:00Z",
  "last_refresh": "2026-04-10T10:00:00Z"
}
```

反向同步 (`pull-cpa`) 时，CPA 中下载回来的文件也会被重新整理成这个命名规范。

## 本地数据文件

| 文件 / 目录 | 作用 |
|-------------|------|
| `.env` | 运行配置 |
| `accounts.json` | 本地账号池状态 |
| `gpt_accounts.json` | GPT 账号独立台账（注册成功即记录） |
| `mailboxes.json` | 邮箱元数据、验证状态、最近验证码 |
| `mailbox_secrets.json` | 邮箱密码、OAuth Token、可选 client secret |
| `state.json` | 管理员登录态 |
| `auths/` | 轮转账号与主号的 Codex 认证文件 |
| `screenshots/` | 浏览器自动化调试截图 |

其中：
- `auths/codex-main-*.json` 是主号专用
- `auths/codex-{email}-{plan}-{hash}.json` 是轮转账号
- `gpt_accounts.json` 保留 GPT 账号邮箱 / 密码台账，不随账号池删除流程自动清空
- 从 CPA 反向同步时会自动清理同账号重复文件

## 启动验证

服务启动与 setup 保存的验证策略如下：

- API 服务启动：跳过 CloudMail 连通性验证，避免因邮箱服务暂时不可用而阻塞面板启动
- setup 保存：验证 CloudMail 登录 → 创建测试邮箱 → 删除
- Outlook：refresh token 换 access token → 读取 `/me` 基本信息
- HeroSMS：读取余额接口
- CPA：获取认证文件列表

其中 setup 保存失败会提示具体哪个环节有问题；API 启动时只有 Outlook / HeroSMS / CPA 校验失败会拒绝启动。
