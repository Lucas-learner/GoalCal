# GoalCal Web 生产维护手册

更新：2026-12-16（`v0.2.1`）。正式入口 https://goalcal.zhang.sarl，部署在 Google Cloud。

## 云端基础设施与路径

| 项目 | 当前配置 |
|---|---|
| 云主机 | Google Cloud 项目 `goalcal-trial`，实例 `goalcal-trial`，可用区 `us-west1-b`，公网 IP `136.69.187.27`（e2-micro / 10 GB 标准持久磁盘） |
| 域名与 HTTPS | Cloudflare DNS-only A 记录直连云端 Nginx；Let's Encrypt 证书由 certbot 定时续期并 reload Nginx；测试域名 `goalcal-cloud.zhang.sarl` 重定向至正式域名 |
| 网关 | `127.0.0.1:8521`，Starlette/Uvicorn 单进程同源提供 React 静态文件（含官网 `intro.html`、应用 `index.html`、`manifest.webmanifest`）与 `/api/v1` |
| 发布目录 | `/opt/goalcal-releases/<UTC时间戳>-<commit>`，由 `make publish` 原子更新 systemd drop-in，自动保留当前与前一个发布目录（首次迁移目录保留在 `/opt/goalcal-trial`） |
| 环境文件 | `/etc/goalcal-trial.env`（不进入 Git，权限 `600`） |
| 数据与密钥 | `/var/lib/goalcal-trial/goalcal.db`（SQLite WAL，`schema 18`），凭据密钥同目录 `0600` 权限 `.credential_key` |
| 系统服务 | `goalcal-trial.service`（失败自动重启）、`goalcal-backup.timer`（每天北京时间 03:15 在线备份，保留 14 天） |
| 健康检查 | `http://127.0.0.1:8521/_goalcal/health`（检查数据库 schema 与前端 HTML，正常 `200`，异常 `503`） |

## 日常发布

在 Mac 仓库根目录执行 `make publish`（底层调用 `deploy/cloud.py publish`）：

1. 运行 `make test`（Python 回归测试 + 前端单元测试、TypeScript 检查与生产构建）。
2. 打包当前工作区的 `goalcal/`、`frontend/dist/` 与 `requirements.lock`（**未提交修改也会发布**，执行前请先核对 `git status`）。如需只测不发，可运行 `.venv/bin/python deploy/cloud.py publish --prepare-only`。
3. 上传至云端并在独立发布目录安装依赖；随后短暂停止 Nginx、应用与备份任务，创建数据库快照、执行事务迁移、切换应用与备份任务的 systemd drop-in 路径。
4. 本机健康检查通过后恢复公网访问。若迁移或启动失败，恢复公网前自动回滚数据库快照与旧服务配置；公网恢复后的验收失败则报错并保留当前版本，避免回滚覆盖已接收的新写入。发布日志输出的快照路径应妥善记录。

## 登录服务器与常用运维命令

在 Mac 执行 `make server` 登录云端主机（登录用户 `goalcaltest`，默认优先直连 SSH，失败后自动回退本机代理 `127.0.0.1:7897`；可加 `--connection direct` 或 `--connection proxy` 强制指定）。SSH 私钥、known_hosts 与部署目标配置保存在本机被忽略目录 `var/cloud/google/`，应单独安全备份；也可在 Google Cloud 控制台使用浏览器 SSH。

云端常用服务命令：

```sh
sudo systemctl status goalcal-trial
sudo journalctl -u goalcal-trial -n 100 --no-pager
sudo systemctl restart goalcal-trial
curl -fsS http://127.0.0.1:8521/_goalcal/health
```

在云端当前发布目录下运行管理员 CLI（需先导出 `GOALCAL_ENV_FILE=/etc/goalcal-trial.env`）：

```sh
.venv/bin/python -m goalcal.admin backup
.venv/bin/python -m goalcal.admin diagnostics --days 7
.venv/bin/python -m goalcal.admin feedback
.venv/bin/python -m goalcal.admin feedback --id 123
.venv/bin/python -m goalcal.admin feedback --resolve 123
```

## 认证、邮件与异常告警

- **邮箱验证码（OTP）登录与注册**：Web 端与 macOS 托管 AI 登录统一通过邮箱一次性验证码完成（`POST /_goalcal/login-code/send`、`POST /_goalcal/desktop-ai/send-code`）。正式环境使用 Resend SMTP（`smtp.resend.com:465` SSL，发件人 `GoalCal <noreply@goalcal.zhang.sarl>`），并设 `GOALCAL_OTP_DAILY_LIMIT=90` 保护 Resend 免费日额度；会话为 HttpOnly 同源 Cookie（公网 HTTPS 启用 Secure），默认 30 天并支持 24 小时滑动续期。
- **飞书异常告警（`goalcal/alerts.py`）**：在 `/etc/goalcal-trial.env` 配置 `GOALCAL_FEISHU_WEBHOOK_URL`（及可选 `GOALCAL_FEISHU_WEBHOOK_SECRET`、`GOALCAL_ALERT_COOLDOWN_SECONDS`，默认 300 秒去重冷却），当 SMTP 发信失败、LLM 供应商异常、未捕获 500 或后台同步/提醒协程故障时异步推送飞书告警卡片，不阻塞用户请求。
- **托管桌面 AI**：通过 `GOALCAL_DESKTOP_AI_ENABLED=1`、`GOALCAL_DESKTOP_AI_DAILY_LIMIT` 与 `GOALCAL_DESKTOP_AI_TOTAL_DAILY_LIMIT` 控制，使用服务端既有模型配置。

## 管理后台（`/admin/`）

独立入口为 `https://goalcal.zhang.sarl/admin/`（管理员登录后也可从应用内「设置 → 通用与账号」直达）。

- 必须在 `/etc/goalcal-trial.env` 中同时配置 `GOALCAL_ADMIN_USER_ID` 与 `GOALCAL_ADMIN_EMAIL` 绑定已有账号；普通账号访问返回 `403`。
- 后台响应设置 `Cache-Control: private, no-store, no-transform`，避免中间层改写敏感字段。
- 支持查看注册/登录与账号活动统计、日历连接数、最近 7 天服务器 AI 用量及用户反馈，并可实时调整 Web 与 macOS 桌面端的每日默认每账号上限、全站上限及单账号覆盖值（留空表示不限量，全站上限设为 `0` 即暂停该渠道；额度按北京时间每日零点重置）。

## 备份、恢复与回滚

- **同 schema 回滚**：将 `goalcal-trial.service` 与 `goalcal-backup.service` 的 systemd drop-in 切回 `/opt/goalcal-releases/` 中的上一个发布目录并重启服务，保留当前数据库。
- **跨 schema 回滚与数据库恢复**：先停止 Nginx、应用与备份任务，再执行：

```sh
sudo systemctl stop nginx goalcal-trial goalcal-backup.timer
GOALCAL_ENV_FILE=/etc/goalcal-trial.env .venv/bin/python -m goalcal.admin restore /绝对路径/备份.db --app-stopped
```

恢复会撤销既有登录会话；备份之后的新写入需另行核对，不能声称回滚无损保留全部新数据。日常自动备份位于云端同一系统盘，重要变更前建议定期拉回异地副本至本机 `var/cloud/google/`。

---

## 历史参考：迁移前本机架构（已退役）

2026-11-30 迁云前，生产曾运行于本机 Mac + Cloudflare Tunnel + `local.goalcal-v2.{app,tunnel,backup}` LaunchAgent。三个 LaunchAgent 均已停用，不再接收写入；迁移前一致快照留存于 `var/production/backups/pre-cloud-migration-20261130T193551242222Z.db`。如极端情况下需回退至本机，必须先停止云端写入并拉回云端最新数据库与 `.credential_key`，再使用 `deploy/generate.py` 重新生成本机配置。更早期的归并记录见 [consolidation-2026-11-17.md](records/consolidation-2026-11-17.md)。
