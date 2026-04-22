# HTTP API 文档

启动后访问 `http://localhost:8787/docs` 查看 Swagger 交互式文档。

所有 `/api/*` 端点需要：

```text
Authorization: Bearer <API_KEY>
```

但以下接口例外：
- `/api/auth/check`
- `/api/setup/status`
- `/api/setup/save`

## 即时返回接口

这些接口直接返回结果，不创建后台任务。

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/auth/check` | 验证 API Key |
| GET | `/api/setup/status` | 检查配置是否完整 |
| POST | `/api/setup/save` | 保存初始配置 |
| GET | `/api/mailboxes` | 邮箱列表（脱敏） |
| POST | `/api/mailboxes` | 新建邮箱 |
| POST | `/api/mailboxes/import/preview` | 预览邮箱批量导入 |
| POST | `/api/mailboxes/import/commit` | 提交邮箱批量导入 |
| GET | `/api/mailboxes/{email}` | 邮箱详情（含敏感字段） |
| PUT | `/api/mailboxes/{email}` | 更新邮箱 |
| DELETE | `/api/mailboxes/{email}` | 删除邮箱 |
| POST | `/api/mailboxes/{email}/validate` | 验证 OAuth Token 是否有效 |
| POST | `/api/mailboxes/{email}/extract-code` | 手动提取验证码 |
| GET | `/api/status` | 账号状态 + 实时额度 |
| GET | `/api/accounts` | 所有账号列表 |
| GET | `/api/gpt-accounts` | GPT 账号台账（含邮箱 / 密码） |
| GET | `/api/gpt-accounts/export` | 导出全部 GPT 账号 |
| GET | `/api/accounts/active` | 活跃账号 |
| GET | `/api/accounts/standby` | 待命账号 |
| GET | `/api/team/members` | Team 全部成员（含外部成员与邀请） |
| POST | `/api/team/members/remove` | 移出成员 / 取消邀请 |
| GET | `/api/logs` | 最近日志（支持 `?limit=100&since=0`） |
| GET | `/api/cpa/files` | CPA 认证文件列表 |
| GET | `/api/sms/balance` | HeroSMS 余额 |
| POST | `/api/sms/activations/start` | 申请短信接码号码 |
| GET | `/api/sms/activations/{activation_id}` | 查询短信激活状态 |
| POST | `/api/sms/activations/{activation_id}/wait` | 轮询等待短信验证码 |
| POST | `/api/sms/activations/{activation_id}/complete` | 完成短信激活 |
| POST | `/api/sms/activations/{activation_id}/cancel` | 取消短信激活 |
| GET | `/api/sms/sessions/{session_id}` | 查询短信会话状态 |
| POST | `/api/sms/sessions/{session_id}/wait` | 等待本轮新短信 |
| POST | `/api/sms/sessions/{session_id}/confirm` | 确认本轮验证码已成功使用 |
| POST | `/api/sms/sessions/{session_id}/reactivate` | 复用同号码进入下一轮 |
| POST | `/api/sms/sessions/{session_id}/cancel` | 取消短信会话 |
| GET | `/api/config/auto-check` | 巡检配置 |
| PUT | `/api/config/auto-check` | 修改巡检配置（运行时生效） |
| POST | `/api/sync` | 同步 active 认证文件到 CPA |
| POST | `/api/sync/from-cpa` | 从 CPA 反向同步认证文件到本地（含去重） |
| POST | `/api/sync/accounts` | 从 Team / auths 对账到本地账号池 |
| POST | `/api/accounts/{email}/kick` | 将 active 账号移出 Team |
| DELETE | `/api/accounts/{email}` | 删除本地管理账号及其资源 |

### GPT 账号台账

说明：

- 只要“添加账号”注册流程成功，就会写入独立台账
- Codex 登录是否成功，不影响入表
- 当前导出格式固定为 `邮箱----密码`

`GET /api/gpt-accounts` 返回字段：

- `email`
- `password`
- `source`
- `created_at`
- `last_registered_at`
- `auth_file`
- `last_codex_login_at`

`GET /api/gpt-accounts/export` 返回：

```json
{
  "count": 2,
  "filename": "gpt-accounts-20260421-031500.txt",
  "content": "user1@example.com----pass1\nuser2@example.com----pass2",
  "format": "email----password"
}
```

### 初始配置关键字段

`POST /api/setup/save` 现在额外接受：

- `MAIL_PROVIDER`: `cloudmail` 或 `outlook`
- `OUTLOOK_TENANT_ID`
- `OUTLOOK_CLIENT_ID`
- `OUTLOOK_CLIENT_SECRET`
- `OUTLOOK_REFRESH_TOKEN`
- `HERO_SMS_API_KEY`
- `HERO_SMS_COUNTRY`
- `HERO_SMS_SERVICE`
- `HERO_SMS_BASE_URL`

当 `MAIL_PROVIDER=outlook` 时，保存接口会额外验证 Outlook refresh token 是否能换取 access token 并读取 Microsoft Graph `/me`。如配置 `HERO_SMS_API_KEY`，保存接口也会校验 HeroSMS 余额接口。

### 邮箱导入格式

`POST /api/mailboxes/import/preview` 与 `POST /api/mailboxes/import/commit` 请求体：

```json
{
  "content": "user@outlook.com----password----client-id----refresh-token",
  "provider": "outlook",
  "tenant_id": "common",
  "overwrite_existing": false
}
```

说明：

- `content` 支持多行
- 每行格式固定为 `邮箱----密码----ID----OAuthToken`
- `preview` 只返回掩码后的密码 / token
- `commit` 支持 `overwrite_existing=true` 覆盖已存在邮箱

## 短信接码 API

说明：

- 后端当前使用 HeroSMS 的 SMS-Activate 兼容接口
- 默认参数为 `country=52`（泰国）、`service=dr`（OpenAI）
- 当前只完成 API 对接；浏览器自动填短信验证码尚未接入
- `POST /api/sms/activations/start` 现在会同时返回 `session_id`
- 同一 `session_id` 默认支持最多 3 轮收码复用
- 后端用 `activation_id + getAllSms + seen_sms_ids` 跟踪“哪一轮拿到哪一条短信”，避免旧验证码与新验证码混淆

### 申请号码

`POST /api/sms/activations/start`

请求体可选：

```json
{
  "country": 52,
  "service": "dr"
}
```

响应关键字段：

- `activation_id`: 平台当前激活 ID
- `phone_number`: 当前号码
- `session_id`: AutoTeam 短信会话 ID；后续三轮复用都用它
- `max_uses`: 最大复用次数，当前固定为 `3`

### 等待短信验证码

`POST /api/sms/activations/{activation_id}/wait`

请求体可选：

```json
{
  "timeout_seconds": 180,
  "poll_interval": 3
}
```

### 同号三次复用

推荐流程：

1. `POST /api/sms/activations/start` 取号，保存 `session_id`
2. `POST /api/sms/sessions/{session_id}/wait` 等本轮新短信
3. 页面验证成功后，调用 `POST /api/sms/sessions/{session_id}/confirm`
4. 若还未到第 3 次，调用 `POST /api/sms/sessions/{session_id}/reactivate`
5. 重复 `wait -> confirm -> reactivate`
6. 第 3 次 `confirm` 后，会话自动结束，不再复用

说明：

- `confirm` 表示“这条验证码已经被目标站点接受”
- `reactivate` 会把当前激活推进到下一轮，并建立新短信基线
- 后端会跳过上一轮已经见过的短信，只返回当前轮新增短信

### Team 成员移除

`POST /api/team/members/remove`

请求体：

```json
{
  "email": "user@example.com",
  "user_id": "123",
  "type": "member"
}
```

- `type = member`：从 Team 中移出
- `type = invite`：取消邀请

## 后台任务接口

这些接口返回 `202 Accepted + task_id`。

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/tasks/rotate` | 智能轮转 `{"target": 5}` |
| POST | `/api/tasks/check` | 检查额度 |
| POST | `/api/tasks/add` | 自动注册并添加新账号 |
| POST | `/api/tasks/fill` | 补满成员 `{"target": 5}` |
| POST | `/api/tasks/cleanup` | 清理成员 `{"max_seats": null}` |
| GET | `/api/tasks` | 任务列表 |
| GET | `/api/tasks/{task_id}` | 任务详情 |

> 同一时间只允许一个 Playwright 操作；如果有任务执行中，新请求可能返回 `409 Conflict`。

## 管理员登录

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/admin/status` | 管理员状态 |
| POST | `/api/admin/login/start` | 开始登录 `{"email": "admin@example.com"}` |
| POST | `/api/admin/login/session` | 手动导入 session_token `{"email": "admin@example.com", "session_token": "..."}` |
| POST | `/api/admin/login/password` | 提交密码 `{"password": "..."}` |
| POST | `/api/admin/login/code` | 提交验证码 `{"code": "123456"}` |
| POST | `/api/admin/login/workspace` | 选择组织 `{"option_id": "0"}` |
| POST | `/api/admin/login/cancel` | 取消登录 |
| POST | `/api/admin/logout` | 清除登录态 |

## 主号 Codex 同步

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/main-codex/status` | 同步状态 |
| POST | `/api/main-codex/start` | 开始同步 |
| POST | `/api/main-codex/password` | 提交密码 |
| POST | `/api/main-codex/code` | 提交验证码 |
| POST | `/api/main-codex/cancel` | 取消同步 |

## 手动 OAuth 导入

后端先生成 Codex OAuth 链接，并尝试在 `localhost:1455` 自动接收回调；如果自动回调不可用，也可以手动提交回调 URL。

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/manual-account/status` | 当前手动 OAuth 状态 |
| POST | `/api/manual-account/start` | 开始流程，返回 `auth_url` 与状态信息 |
| POST | `/api/manual-account/callback` | 提交回调 URL |
| POST | `/api/manual-account/cancel` | 取消流程 |

### `/api/manual-account/status` 关键字段

| 字段 | 说明 |
|------|------|
| `status` | `idle / pending_callback / completed / error` |
| `auth_url` | 当前 OAuth 链接 |
| `callback_received` | 是否已收到回调 |
| `callback_source` | `auto` 或 `manual` |
| `auto_callback_available` | 本地自动回调服务是否启动成功 |
| `account` | 完成后导入的账号信息 |

## 调用示例

```bash
# 查看账号状态
curl -H "Authorization: Bearer YOUR_KEY" \
  http://localhost:8787/api/status

# 触发轮转
curl -X POST -H "Authorization: Bearer YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"target": 5}' \
  http://localhost:8787/api/tasks/rotate

# 从 CPA 拉取认证文件到本地
curl -X POST -H "Authorization: Bearer YOUR_KEY" \
  http://localhost:8787/api/sync/from-cpa

# 申请一个泰国 OpenAI 短信号码
curl -X POST -H "Authorization: Bearer YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"country": 52, "service": "dr"}' \
  http://localhost:8787/api/sms/activations/start

# 某一轮验证成功后，确认本轮使用成功
curl -X POST -H "Authorization: Bearer YOUR_KEY" \
  http://localhost:8787/api/sms/sessions/SESSION_ID/confirm

# 复用同号码进入下一轮
curl -X POST -H "Authorization: Bearer YOUR_KEY" \
  http://localhost:8787/api/sms/sessions/SESSION_ID/reactivate

# 生成手动 OAuth 链接
curl -X POST -H "Authorization: Bearer YOUR_KEY" \
  http://localhost:8787/api/manual-account/start
```
