# GoalCal Web 生产维护手册

更新：2026-11-30。正式入口 https://goalcal.zhang.sarl。源码工作区为 `/Users/macmini/projects/GoalCal`，应用与备份任务从已验证的发布目录启动。旧版 ngrok 和 `local.goalcal.*` 已退役。

## 实例与路径

| 项目 | 当前配置 |
|---|---|
| 网关 | `127.0.0.1:8521`，Starlette/Uvicorn，同进程 API + React 静态文件 |
| 公网 | Cloudflare Tunnel，指定域名转发 8521；其他域名 404 |
| 环境文件 | 仓库根目录 `.env.production`，权限 600 |
| 数据库 | `var/production/goalcal.db`，schema 17，SQLite WAL |
| 日志 / 备份 | `var/production/logs/` / `var/production/backups/` |
| 当前发布 | `var/releases/admin-email-display-v17-20261130/`，包含源码、`frontend/dist/` 和 `SHA256SUMS` |
| 后台服务 | `local.goalcal-v2.app`、`.tunnel`、`.backup` |
| 健康检查 | `http://127.0.0.1:8521/_goalcal/health` |

生产只启动 Web 网关，不再启动 Streamlit。`/_stcore/health` 已不适用。新健康接口同时检查数据库 schema 和前端 HTML 存在，故障返回 503；仍需实际页面和 API 验证。

## 环境与首次部署

```sh
cd /Users/macmini/projects/GoalCal
python3.12 -m venv .venv
make install
make frontend
cp .env.production.example .env.production  # 仅首次配置；已有生产环境不要覆盖
chmod 600 .env.production
export GOALCAL_ENV_FILE="$PWD/.env.production"
.venv/bin/python -m goalcal.admin migrate
```

模板中的数据库路径必须改为本机绝对路径。`GOALCAL_ROOT_APP=1` 使首页进入新版，`GOALCAL_OPEN_REGISTRATION=1` 开放邮箱注册。关闭公开注册后，使用邀请码或本机管理员创建账号。`GOALCAL_LEGACY_UI=0` 禁止旧路由；正常 service 命令强制关闭兼容 UI。AI 开关、模型与密钥显式配置；不输出或提交真实环境文件。

当前已有生产数据，日常升级不重新创建数据库，不从旧 v6 库覆盖新库。

macOS 账号登录和服务器 AI 已启用。应用 LaunchAgent 设置 `GOALCAL_DESKTOP_AI_ENABLED=1`、`GOALCAL_DESKTOP_AI_DAILY_LIMIT=30` 和 `GOALCAL_DESKTOP_AI_TOTAL_DAILY_LIMIT=300`，优先于生产环境文件中的同名值。继续使用既有的生产模型配置。发布时验证了实际 Mac 打包后端的公网登录和退出，以及通过公网 HTTPS 调用生产模型和撤销令牌。

## Cloudflare 与 launchd

Cloudflare Tunnel 的凭据留在主机原凭据目录，不进入 Git。以下命令只生成配置，不安装服务：

```sh
.venv/bin/python deploy/generate.py \
  --domain goalcal.zhang.sarl --tunnel-id YOUR-TUNNEL-UUID \
  --credentials "$HOME/.cloudflared/YOUR-TUNNEL-UUID.json" \
  --gateway-port 8521 --label-prefix local.goalcal-v2 \
  --env-file "$PWD/.env.production" --output-dir "$PWD/deploy/generated" \
  --python "$PWD/.venv/bin/python" --protocol http2
cloudflared tunnel --config "$PWD/deploy/generated/cloudflared.yml" ingress validate
```

`--gateway-port` 必须与环境文件 `GOALCAL_GATEWAY_PORT` 一致。生成器默认将三个服务的 `WorkingDirectory` 指向源码工作区。安装前，从仓库根目录执行以下命令，将应用与备份任务指向本次已验证的发布目录。示例使用上表的当前发布，升级时替换为新目录。

```sh
release_dir="$PWD/var/releases/admin-email-display-v17-20261130"
for service in app backup; do
  plist="$PWD/deploy/generated/local.goalcal-v2.$service.plist"
  /usr/libexec/PlistBuddy -c "Set :WorkingDirectory $release_dir" "$plist"
  /usr/libexec/PlistBuddy -c "Print :WorkingDirectory" "$plist"
done
```

核对两行输出都指向包含 `goalcal/`、`frontend/dist/index.html` 和 `frontend/dist/intro.html` 的发布目录，隧道仍使用源码工作区。确认后把三个 plist 安装到 `~/Library/LaunchAgents/`；首次加载使用 `launchctl bootstrap gui/$(id -u) <plist绝对路径>`。服务名称保留 `local.goalcal-v2`，防止与已退役的 V1 标签混淆。

应用/隧道异常自动重启；备份登录加载时和每天 03:15 运行，保留 14 天 daily 备份。用户退出 macOS、断电、断网仍会影响可用性。隧道只绑定网关的 loopback 端口。

Cloudflare 隧道监督器每 30 秒读取本机 `127.0.0.1:20241/metrics` 的可用连接数（显式固定 metrics 端口，仅 loopback，不经过系统代理）。连续 180 秒没有可用连接，或探测接口持续失败时，先停止隧道子进程，再退出交由 launchd KeepAlive 重启。首次探测在启动 30 秒后执行，因此冷启动最早约 210 秒才会触发重启；每次重启都有完整宽限期，避免网络未恢复时频繁重启。任一次连接恢复即清零故障计时；部分连接断开但仍有可用连接时不重启。

维护事件写入滚动日志 `var/production/logs/application.log`，搜索 `tunnel_watchdog_` 可查看启动、断线、恢复和自动重启记录。隧道原始输出仍在 `tunnel.log`。此监测处理本机隧道断线，不能在主机关机、退出登录或网络完全中断时保持公网服务，也不替代外部可用性监控。更新监督器代码后执行 `launchctl kickstart -k "gui/$(id -u)/local.goalcal-v2.tunnel"` 即可启用，无需修改 plist 或重启应用。

## 日常命令

```sh
export GOALCAL_ENV_FILE="$PWD/.env.production"
.venv/bin/python -m goalcal.admin backup
.venv/bin/python -m goalcal.admin diagnostics --days 7
.venv/bin/python -m goalcal.admin feedback
.venv/bin/python -m goalcal.admin feedback --id 123
.venv/bin/python -m goalcal.admin feedback --resolve 123
.venv/bin/python -m goalcal.admin reset-password 用户名或邮箱
launchctl print "gui/$(id -u)/local.goalcal-v2.app"
curl -fsS http://127.0.0.1:8521/_goalcal/health
```

不要使用旧 `.env.production` 路径或 `local.goalcal.app` 标签。管理员密码通过终端隐藏输入；会话使用 HttpOnly 同源 Cookie，公开 HTTPS 请求设置 Secure。来源校验和幂等键继续启用。

## 管理后台

后台使用独立页面 `/admin/`。本机可通过 `http://127.0.0.1:8521/admin/` 访问，公网使用 `https://goalcal.zhang.sarl/admin/`。登录后，已配置的管理员也能在 GoalCal 的「设置 → 通用与账号」打开后台。

应用进程同时设置 `GOALCAL_ADMIN_USER_ID` 和 `GOALCAL_ADMIN_EMAIL`，绑定一个已有的正常账号。可用只读 SQLite 查询按邮箱核对 `users.id`。登录时校验该账号的 ID 和邮箱，普通账号直接访问后台返回 403。

后台响应使用 `Cache-Control: private, no-store, no-transform`，避免 Cloudflare 改写用户邮箱。

后台显示注册和登录信息、账号活动统计、日历连接数、最近七天服务器 AI 用量及用户主动提交的反馈。可以设置网页和 macOS 服务器 AI 的每日默认每账号上限、全站上限和单个账号的覆盖值。默认每账号上限和全站上限留空各自表示不限量，全站上限为 0 时暂停该渠道。保存后立即生效，额度按北京时间每日零点重置。macOS 自带 API Key 的请求由用户的供应商计量。

后台使用 Schema `v17` 新增的额度表。首次升级保留原来的 macOS 默认额度和网页的无限额行为。旧版混合 AI 计数仍保留，在新报表单独列出。生产回滚时先核对数据库版本与旧程序兼容性。

## 发布与回滚

1. 根据应用 LaunchAgent 的 `WorkingDirectory` 核对实际运行版本。盘点线上和工作区已经可用的功能，将发布范围与线上版本比较，再构建独立目录并在其中运行 `make test`、`make e2e`。
2. 记录基础提交与产物校验值，在线备份数据库，保留上个版本的源码和构建。涉及 schema 升级时先在备份副本演练。发布旧版本前核对代码与正式库的 schema，避免通过旧代码触发误迁移。
3. 停止应用与定时备份任务，保存最终切换备份。完成迁移后，将应用与备份 LaunchAgent 的 `WorkingDirectory` 都指向新发布目录。
4. 重新加载原标签，检查本机及公网健康、登录页和相关 API。生产环境文件与 Cloudflare 隧道沿用现有配置。
5. 同 schema 回滚使用相应发布目录并保留当前库。跨 schema 回滚需停服并恢复相应备份或使用兼容程序。

恢复命令需要停服：`.venv/bin/python -m goalcal.admin restore /绝对路径/备份.db --app-stopped`。恢复会撤销登录会话；备份之后的数据需另行恢复，不能声称回滚无损保留所有新写入。

后台界面更新沿用 Schema `v17`。切换前备份见发布目录的 `ONLINE_BACKUP`。如需回滚，使用当前发布目录的 `previous-local.goalcal-v2.*.plist` 切回 `var/releases/admin-email-quota-v17-20261130/`。如需退回后台上线前的应用并保留新写入，使用原后台发布目录的 `compatible-local.goalcal-v2.*.plist`，切换到兼容 Schema `v17` 的 `var/releases/desktop-login-ai-v17-compatible-20261130/`。如只暂停某渠道的服务器 AI，在后台将该渠道全站上限设为 0。若 `GOALCAL_CREDENTIAL_KEY` 未显式设置，生产环境使用数据库同目录 `0600` 权限 `.credential_key`。

本次归并的快照、旧数据与旧配置位置见 [整合记录](records/consolidation-2026-11-17.md)。旧数据只归档，不合并进正式新版库。
