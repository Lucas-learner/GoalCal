# GoalCal Web 生产维护手册

更新：2026-12-01。正式入口 https://goalcal.zhang.sarl。生产已迁至 Google Cloud，以下本机 launchd 配置保留用于回退参考。

## 当前云端生产

日常发布在 Mac 的项目目录执行 `make publish`。命令测试 Python 与前端、构建前端、打包当前工作区的代码及依赖清单，并上传到云端独立发布目录。未提交的修改也会发布，执行前请查看 `git status`。可先执行 `.venv/bin/python deploy/cloud.py publish --prepare-only` 完成测试和打包。

发布会先安装新版本独立依赖，再短暂停止 Nginx、应用和备份任务，创建数据库快照、执行迁移、切换 systemd 发布路径。新版本本机健康检查通过后恢复公网访问。迁移或启动失败时，在恢复公网前还原数据库快照与旧服务配置。公网恢复后的验收失败会报错并保留当前版本，避免回滚覆盖已接收的新写入。服务和每日备份始终指向同一发布版本。发布日志输出的快照路径应保留。

登录服务器执行 `make server`，退出执行 `exit`。默认先尝试直连 SSH，失败后尝试本机 `127.0.0.1:7897` 代理。强制直连为 `.venv/bin/python deploy/cloud.py ssh --connection direct`，强制代理为 `.venv/bin/python deploy/cloud.py ssh --connection proxy`。公网网站运行独立于此管理连接。

云端常用命令为 `sudo systemctl status goalcal-trial`、`sudo journalctl -u goalcal-trial -n 100 --no-pager`、`sudo systemctl restart goalcal-trial`。SSH 私钥保存在本机 `var/cloud/google/ssh`，应单独安全备份。也可在 Google Cloud 控制台的实例页面使用浏览器 SSH。

- Google Cloud 项目 `goalcal-trial`，实例 `goalcal-trial`，可用区 `us-west1-b`，公网 IP `136.69.187.27`。配置为 e2-micro、10 GB 标准持久磁盘。
- 正式域名使用 DNS-only A 记录直连云端 Nginx。HTTPS 使用 Let's Encrypt，certbot 定时续期并 reload Nginx。测试域名 `goalcal-cloud.zhang.sarl` 重定向至正式域名。
- 当前发布为 `/opt/goalcal-releases/20261130T194522Z-5653517`。首次迁移版本保留在 `/opt/goalcal-trial`。后续发布由命令更新应用与备份任务的 systemd drop-in，保留当前及前一个发布目录。生产环境文件为 `/etc/goalcal-trial.env`，数据库和凭据密钥位于 `/var/lib/goalcal-trial`。
- `goalcal-trial.service` 由 systemd 自动启动、失败重启。`goalcal-backup.timer` 每天北京时间 03:15 执行数据库备份，保留 14 天。证书和系统盘需随服务器恢复流程一起核对。
- 本机忽略目录 `var/cloud/google` 保存 SSH 密钥、known_hosts 及迁移后异地备份。登录用户为 `goalcaltest`。异地副本目前为迁移后手动保存，日常自动备份保存在云端同一系统盘。
- 本机三个 `local.goalcal-v2.*` LaunchAgent 已停用自动启动，应用已停止写入。迁移前一致快照位于 `var/production/backups/pre-cloud-migration-20261130T193551242222Z.db`。云端开始接收写入后，回退前必须先停云端写入并取回最新数据库和加密密钥，防止回退丢失新数据。
- 验收已通过数据库完整性、10 个用户数量核对、2 条日历连接凭据解密、HTTPS 登录、登录后 API 和一次实际 AI 请求。日历远端双向同步及邮件实际投递仍需按使用情况验证。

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

模板中的数据库路径必须改为本机绝对路径。`GOALCAL_ROOT_APP=1` 使首页进入新版，`GOALCAL_OPEN_REGISTRATION=1` 开放邮箱注册。关闭公开注册后，使用邀请码或本机管理员创建账号。AI 开关、模型与密钥显式配置；不输出或提交真实环境文件。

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

生产主机直连 Cloudflare 边缘 TCP 7844 超时时，可在 `.env.production` 设置 `GOALCAL_TUNNEL_EDGE_PROXY_PORT=7897`，让隧道经本机已有的 HTTP CONNECT 代理出站。监督器只监听 loopback，将 Cloudflare HTTP/2 连接转发给代理，TLS 校验仍由 cloudflared 执行。使用此配置时，公网访问依赖该代理运行。恢复直连时，移除变量并重新启动隧道 LaunchAgent。

Cloudflare 隧道监督器每 30 秒请求本机 `127.0.0.1:20241/ready`（仅 loopback，不经过系统代理）。Cloudflare Tunnel 有可用连接时返回 HTTP 200，没有可用连接时返回 HTTP 503。连续 180 秒未就绪或探测失败时，监督器先停止隧道子进程，再退出交由 launchd KeepAlive 重启。首次探测在启动 30 秒后执行，因此冷启动最早约 210 秒才会触发重启；每次重启都有完整宽限期。一次就绪探测成功即清零故障计时。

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
