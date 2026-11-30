# GoalCal macOS 本机版

首版以 Apple Silicon Mac 为目标，应用最低部署版本为 macOS 14。打开 DMG，把 GoalCal 拖到「应用程序」后启动。应用内置前端和本地后端，使用时无需安装 Python、Node.js 或注册 GoalCal 账号。

- 今天、目标、习惯、日历和排期保存在 `~/Library/Application Support/GoalCal/goalcal.db`。替换应用时继续使用同一份本机数据。
- 首次启动会打开 AI 设置，提示填入 OpenAI 兼容服务的 Base URL、模型名称和自己的 API Key。连接测试通过后保存并进入应用，也可以选择「先使用基础功能」，稍后从「设置 → AI 模型」配置。服务需支持 Chat Completions 和 JSON 模式。本机推理服务可以使用环回地址，例如 `http://127.0.0.1:11434/v1`。
- API Key 加密保存在应用支持目录。使用 AI 时，相关提示和内容会发送到用户配置的供应商。移除配置后，GoalCal 继续使用规则和模板。
- 也可以用现有的 GoalCal 账号登录，使用服务器提供的 AI。个人 Key 和服务器 AI 可以在「设置 → AI 模型」切换。服务器不可用、登录过期或当日额度用完时，应用会提示并尝试使用已保存的个人配置。
- 本机版使用独立资料库。GoalCal 登录用于服务器 AI，业务数据跨设备同步待实现。Google Calendar 和 iCloud / CalDAV 连接同步日历事件，目标、习惯、签到与助手历史仍在本机。日历轮询在应用运行期间执行，本机版也没有固定的公开订阅地址。

## 构建测试安装包

构建机需有部署目标为 macOS 14 或更早的 Python 3.12、Node.js 22.12+ 和 Apple 命令行开发工具。已有前端依赖时可跳过 `npm ci`。

```sh
python3.12 -m venv var/macos/venv
var/macos/venv/bin/python -m pip install -r deploy/macos/requirements.txt
npm --prefix frontend ci
PYTHON=var/macos/venv/bin/python bash deploy/macos/build.sh
```

构建脚本验证应用代码签名，在隔离的临时目录测试本机启动、鉴权、AI 调用和重启持久化，生成 `var/macos/release/GoalCal-<版本>-macos-arm64.dmg` 和对应的 SHA-256 文件。GitHub Actions 的 **Build GoalCal for macOS** 可以手动运行并下载同类测试产物。

## 分发到 GitHub Releases

当前分发包保留临时签名（adhoc），不做 Developer ID 签名与公证——开发者账号尚未申请。这是预期行为：用户首次打开会看到「无法验证开发者」提示，需在 系统设置 → 隐私与安全性 中点「仍要打开」。向用户分发时应附带这一句说明。后续 release 包继续保持这一形态，直到具备 Developer ID Application 签名证书和公证凭据；届时在构建机上设置 `GOALCAL_SIGN_IDENTITY` 与 `GOALCAL_NOTARY_PROFILE`，用同一脚本生成签名、公证并装订票据后的 DMG 即可，无需改脚本。DMG 和 SHA-256 上传到对应版本的 GitHub Release。版本来自 `goalcal/__init__.py`。 [Apple 公证文档](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution/)

### Google Calendar

在 Google Cloud 的 GoalCal 项目中启用 Calendar API，创建类型为 **Desktop app** 的 OAuth 客户端。下载该客户端的 JSON，把路径作为构建时环境变量 `GOALCAL_GOOGLE_DESKTOP_CLIENT_FILE` 传给打包脚本。应用运行时也可读取本机应用支持目录中的 `google-desktop-oauth.json`，方便开发测试。上线前按 Google 要求发布并审核 OAuth 应用。用户点击「连接 Google 日历」后在系统浏览器授权，授权成功后回到 GoalCal 即可看到连接。应用运行期间进行双向轮询同步。 [Google 桌面 OAuth 文档](https://developers.google.com/identity/protocols/oauth2/native-app)

```sh
GOALCAL_GOOGLE_DESKTOP_CLIENT_FILE=/absolute/path/to/desktop-client.json \
  PYTHON=var/macos/venv/bin/python bash deploy/macos/build.sh
```

### 服务器 AI

在 `goalcal.zhang.sarl` 部署包含桌面账号端点的后端后，使用服务器现有的 `LLM_API_KEY`、`LLM_BASE_URL` 和 `LLM_MODEL`，设置 `LLM_ENABLED=true` 及 `GOALCAL_DESKTOP_AI_ENABLED=1` 开启。默认每个账号每天 30 请求，服务端全体桌面账号每天合计 300 请求。分别用 `GOALCAL_DESKTOP_AI_DAILY_LIMIT` 和 `GOALCAL_DESKTOP_AI_TOTAL_DAILY_LIMIT` 调整。桌面端仅收到限用途的会话令牌，GoalCal 账号目前用于服务器 AI，业务数据仍保存在本机。

## 后续同步

希望手机浏览器或 Web 版也使用同一份数据时，可以增加可选的 GoalCal 登录与账号同步；用户首次登录时授权导入已有本机资料。面向 Apple 设备时，可以接入用户的 iCloud 私有数据库，同步目标、习惯、日程与执行记录。两种方式都应同步业务记录和删除状态，并处理离线编辑冲突。API Key 继续按设备保存。避免把正在使用的 SQLite 文件放进 iCloud Drive 直接做跨设备同步。
