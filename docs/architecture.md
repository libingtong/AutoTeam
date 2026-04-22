# 工作原理

## 总体目标

AutoTeam 的目标不是单纯“多开号”，而是：

1. 维护 **Team 总人数** 在目标值附近
2. 让 active 账号尽量保持可用额度
3. 将可用认证文件同步到 CPA
4. 在需要时从 CPA 反向恢复认证文件到本地
5. 为邮箱 / 短信验证码来源保留可替换的 provider 边界

## 轮转流程

```text
同步 Team 实际状态
        ↓
检查 active 账号额度
        ↓
额度不足 → 标记 exhausted → 移出 Team → standby
        ↓
优先复用 standby 旧号
        ↓
不够再创建新号
        ↓
同步 active 认证文件到 CPA
```

> 轮转目标是 **Team 总人数**。
> Team 中已有的 owner / 外部成员也会计入目标人数。

## 新号创建策略

新号创建现在有两条可切换路径：

- `direct`：创建邮箱后直接注册；适合域名已配置自动加入 workspace 的场景
- `invite_first`：创建邮箱或选取邮箱池邮箱后，由主号先发 Team 邀请，再沿邀请邮件注册链接完成注册

共同规则：

- 创建前先检查远端 `pending invites`，能续跑就优先续跑
- 邀请已发出但注册未完成时，本地账号保留 `pending`
- 注册完成后再进入 `active`，并写入 GPT 台账

## 旧号复用策略

standby 旧号补位走“先对账，再补邀请，再登录”：

- 先读取当前 Team 成员与邀请状态
- 如果旧号已在 Team，直接继续统一 OAuth 登录
- 如果旧号已有 pending invite，不重复发邀请，直接继续统一 OAuth 登录
- 如果旧号既不在成员也无 pending invite，先由主号补发 Team 邀请，再继续统一 OAuth 登录
- 只有 OAuth 返回 `team` plan，账号才转为 `active`

## Team 状态缓存

Team 成员与邀请状态走“缓存 + 脏标记”：

- 第一次读取远端 Team 成员/邀请后，结果缓存在当前后端进程内
- 只要 Team 没发生写操作，后续成员检查、计数、旧号补邀请判断都优先复用缓存
- 邀请、移除成员、取消邀请这类写操作后，不立即强刷；只把缓存标记为 dirty
- 下一次真正需要读取 Team 状态时，再刷新一次远端并回写缓存
- Team 成员页手动点“刷新”时，可强制绕过缓存拉最新远端状态

## 账号状态机

```text
active ──额度不足──> exhausted ──移出 Team──> standby
   ↑                                      │
   └────── 额度恢复 / 补邀请 / 登录成功 ───┘
```

| 状态 | 含义 |
|------|------|
| `active` | 当前在 Team 中，且本地认为可用 |
| `exhausted` | 当前在 Team 中，但额度不足，等待移出 |
| `standby` | 已不在当前轮转席位中，等待后续复用 |
| `pending` | 注册 / 创建流程尚未完成 |

## 同步模型

项目中有三类“同步”：

| 动作 | 方向 | 用途 |
|------|------|------|
| `同步账号` | Team / `auths/` → `accounts.json` | 修复本地账号池记录 |
| `同步 CPA` | 本地 active → CPA | 只把 active 认证文件同步到 CPA |
| `拉取 CPA` | CPA → 本地 | 从 CPA 反向恢复 / 导入认证文件 |

### 反向同步特点

- 同账号去重（CPA 与本地都只保留一份）
- 按本地命名规范重写文件名
- 比较 `last_refresh` / `expired`，避免用旧 CPA 文件覆盖本地新 token
- 新导入账号默认标记为 `standby`

## OAuth 导入模型

手动 OAuth 导入支持两种回调方式：

### 1. 自动回调

系统尝试在本机启动：

```text
http://localhost:1455/auth/callback
```

如果浏览器和 AutoTeam 在同一台机器上，OpenAI 成功回跳后可自动完成认证。

### 2. 手动回调

如果浏览器不在同一台机器上，或 `localhost:1455` 无法回到 AutoTeam：

- 用户在浏览器完成登录
- 再把最终回调 URL 粘贴给 AutoTeam
- 系统提取 `code/state` 完成 token 交换

## 验证码提供方

当前验证码来源分两类：

| 类型 | 当前实现 | 用途 |
|------|---------|------|
| 邮箱 | CloudMail / Outlook(Graph) | 邀请邮件、邮箱验证码 |
| 短信 | HeroSMS（SMS-Activate 兼容） | 号码申请、短信查询、激活完成/取消 |

当前短信链路已接入 Codex 登录流程中的手机号录入与短信验证码填写；注册链路仍未接入。

## 短信会话模型

短信 provider 不直接按“手机号字符串”追踪业务，而是按平台返回的 `activation_id` 追踪。

当前后端又在此之上增加了一层 `session_id`：

- `session_id`：AutoTeam 内部短信会话，绑定一整个“三次复用”生命周期
- `activation_id`：HeroSMS 当前这一轮的激活 ID
- `seen_sms_ids`：当前会话里已见过 / 已消费过的短信 ID

这样处理的原因：

- 同一号码可以被平台复用多轮
- 同一 activation 或同号重激活后，平台可能还能查到旧短信
- 所以后端必须显式记录“哪些短信已经属于上一轮”，否则会把旧码误当新码

当前策略：

1. 取号时创建一个 `session_id`
2. 每轮成功使用验证码后，先 `confirm`
3. 若未达到 3 次上限，再 `reactivate`
4. `reactivate` 后先对当前短信列表做基线快照
5. 后续 `wait` 只返回未见过的新短信

在 Codex 登录自动化中，时序为：

1. 进入手机号页时申请号码
2. 自动选择国家并填写手机号
3. 点击“继续”后等待短信验证码页
4. 收到短信后自动填码并提交
5. 若页面要求重发短信，则使用同号复用 + `reactivate`

## 核心模块

| 模块 | 作用 |
|------|------|
| `manager.py` | CLI 入口与核心轮转逻辑 |
| `api.py` | HTTP API、鉴权、后台任务、自动巡检 |
| `accounts.py` | 本地账号池持久化 |
| `chatgpt_api.py` | 通过浏览器上下文调用 ChatGPT 内部接口 |
| `codex_auth.py` | Codex OAuth、refresh、额度检查 |
| `invite.py` | 自动注册流程 |
| `cloudmail.py` | CloudMail 临时邮箱客户端 |
| `hero_sms.py` | HeroSMS 短信接码客户端 |
| `mail_provider.py` | 统一邮箱路由；按配置在 CloudMail / Outlook Graph 间切换读码 |
| `mailboxes.py` | Outlook 邮箱资产存储、导入解析、敏感信息分层持久化 |
| `cpa_sync.py` | CPA 双向同步与去重 |
| `manual_account.py` | 手动 OAuth 导入（自动 / 手动回调） |

## 验证码邮箱路由

当前邮件链路分两层：

1. CloudMail 继续负责临时邮箱生命周期：创建、列出、删除
2. `mail_provider.py` 负责“去哪里读验证码”

路由规则：

- 目标邮箱属于 `CLOUDMAIL_DOMAIN`，或调用方显式带 `cloudmail_account_id`：固定走 CloudMail
- 其他邮箱：
  - `MAIL_PROVIDER=cloudmail`：走 CloudMail 搜索
  - `MAIL_PROVIDER=outlook`：走 Outlook OAuth 2.0 + Microsoft Graph Inbox

这保证了自动建号不回退，同时允许主号 / 旧号 / 个人邮箱走 Outlook 收码。

## 邮箱资产模型

邮箱资产与 Team 轮转账号池分离：

- `accounts.json`：轮转账号状态机、额度、auth_file
- `mailboxes.json`：邮箱元数据、验证状态、最近验证码
- `mailbox_secrets.json`：密码、OAuth Token、可选 client secret

设计原因：

- 邮箱资产可能很多，但不一定都进入 Team 轮转
- Outlook OAuth token 属于高敏感信息，需要和列表元数据分层存储
- 批量导入 / 手动提码 / token 验证属于邮箱运维，不属于账号池状态机

## 项目结构

```text
autoteam/
├── docs/                       # 文档
├── src/autoteam/
│   ├── manager.py              # CLI 入口
│   ├── api.py                  # HTTP API + 后台任务 + 自动巡检
│   ├── setup_wizard.py         # 首次配置向导
│   ├── admin_state.py          # 管理员登录态 (state.json)
│   ├── config.py               # 配置加载
│   ├── accounts.py             # 账号池持久化
│   ├── account_ops.py          # 删除 / 清理 / 对账
│   ├── chatgpt_api.py          # ChatGPT Team 内部 API 调用
│   ├── cloudmail.py            # CloudMail 客户端
│   ├── hero_sms.py             # HeroSMS 短信接码 API
│   ├── mail_provider.py        # 统一邮件提供方 / Outlook Graph
│   ├── mailboxes.py            # 邮箱资产存储与导入
│   ├── codex_auth.py           # Codex OAuth 与 token 管理
│   ├── cpa_sync.py             # CPA 正反向同步
│   ├── manual_account.py       # 手动 OAuth 导入
│   ├── invite.py               # 自动注册流程
│   └── web/dist/               # 前端构建产物
└── web/src/components/         # 仪表盘 / 同步中心 / OAuth 登录 / 任务历史等页面
```

## 前端结构

当前 Web 面板已按职责拆分为：

- 仪表盘
- Team 成员
- 邮箱管理
- 账号池操作
- 同步中心
- OAuth 登录
- 任务历史
- 日志
- 设置

## 开发

```bash
cd web
npm install
npm run dev
npm run build
```
