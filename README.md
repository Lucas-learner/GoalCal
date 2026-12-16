<div align="center">
  <a href="https://goalcal.zhang.sarl">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/brand/goalcal-wordmark-light-transparent-1600x520.png" />
      <source media="(prefers-color-scheme: light)" srcset="docs/brand/goalcal-wordmark-dark-transparent-1600x520.png" />
      <img alt="GoalCal" src="docs/brand/goalcal-wordmark-dark-transparent-1600x520.png" width="280" />
    </picture>
  </a>

  <p><strong>让计划适应你的生活节奏 · Plans that adapt to the rhythm of your life</strong></p>
  <p>把长期目标拆解为今天就能开始的一步，落进真实日历空档，并随生活变化持续调整。</p>

  <p>
    <a href="https://goalcal.zhang.sarl">在线体验</a> ·
    <a href="https://github.com/Lucas-learner/GoalCal/releases">macOS 本机版</a> ·
    <a href="docs/macos.md">桌面端说明</a> ·
    <a href="docs/README.md">文档索引</a>
  </p>
</div>

---

## 使用方式

GoalCal 当前版本为 `v0.2.1`（React Web + Python API），提供三种使用形态：

| 形态 | 适用场景 | 数据与 AI |
|---|---|---|
| **Web 在线版**（[goalcal.zhang.sarl](https://goalcal.zhang.sarl)） | 桌面与手机浏览器即开即用，匿名访问 `/` 查看中英文官网介绍，登录后直达 `/app/` | 云端同步，内置托管 AI 服务开箱即用 |
| **添加到主屏幕 / 程序坞** | iPhone / iPad / Mac 通过 Safari「分享 → 添加到主屏幕 / 程序坞」获得独立应用窗口体验（内置安装引导） | 与 Web 在线版共享同一份云端数据 |
| **[macOS 本机版](docs/macos.md)** | 本地离线优先使用，独立桌面应用（[Releases](https://github.com/Lucas-learner/GoalCal/releases)） | 数据本地存储；支持登录云端账号使用托管 AI，也支持自备 AI API Key |

## 核心能力

- **目标澄清与滚动推进**：目标澄清 → 可编辑计划草稿 → 保存与排期；支持阶段进度追踪与滚动补充后续步骤，AI 只输出受校验的建议，所有写入由你确认。
- **可解释排期与执行闭环**：基于可用时段、保护时段、任务间隔与每日上限自动推荐候选时段，支持多目标每周平衡排期、日历直接拖拽、冲突检测与一键重排、开始执行/完成/部分完成/延期签到、恢复与撤销。
- **日常习惯管理**：统一支持固定日与「每周 N 次」弹性习惯，可在今天与日历视图直接拖拽排期、打卡完成、撤销与事后补记；支持归档目标与习惯的批量删除及关联日程清理。
- **全平台日历同步**：支持 Apple iCloud / CalDAV、Google Calendar OAuth 原生双向同步（专属 `GoalCal` 子日历 + Webhook 增量推送）、通用 `.ics` 双向订阅（适配 Apple / Google / Outlook / 飞书等）与一次性 `.ics` 导入；只写专属子日历并避让已有日程，不改动原有日程。
- **主动提醒与复盘**：同步日历携带可配置提前闹钟、预期产出摘要与精准深链；支持早/晚聚焦、灵活习惯周中窗口、目标停滞唤醒与每周 SMTP 邮件复盘，支持切换 IANA 时区。
- **现代体验与运维保障**：今天、目标、习惯、日历、设置五大入口，全局 AI 助手抽屉、首次使用交互式引导（Onboarding Tour）、深浅主题与中英文切换；正式环境采用**邮箱验证码（OTP）登录与注册**，支持自定义昵称；配备独立 `/admin/` 管理后台（用户统计、AI 分渠道/分账号每日额度控制、用户反馈）与飞书异常告警。

> PWA 实时推送等后续规划见 [TODO](docs/TODO.md)。

## 系统架构与核心机制

GoalCal 将 **生成式 AI（只提建议）** 与 **确定性业务核心（日期计算、冲突避让、显式确认与数据写入）** 严格隔离，所有写入均需用户确认且支持一键撤销。

<p align="center">
  <img src="docs/assets/architecture.svg" alt="GoalCal 系统架构与信任边界" width="100%" />
</p>

<details>
<summary>展开查看核心原理图：L1 路由与安全护栏 / 滚动规划与精力排期 / 双向日历同步</summary>

<br/>

**L1 对话三分支路由与双向安全护栏**（模型超时或故障自动降级至确定性规则解析）：

<p align="center">
  <img src="docs/assets/l1-routing.svg" alt="L1 对话三分支路由与双向安全护栏" width="100%" />
</p>

**L2 目标校准、滚动波次规划与零 LLM 昼夜精力排期引擎**：

<p align="center">
  <img src="docs/assets/planning-scheduler.svg" alt="L2 滚动规划与零 LLM 昼夜精力排期引擎" width="100%" />
</p>

**Apple iCloud / Google 日历异步双向同步与防循环机制**：

<p align="center">
  <img src="docs/assets/calendar-sync.svg" alt="异步双向日历同步与防循环机制" width="100%" />
</p>

</details>

## 本地开发

环境要求：Python 3.12、Node.js 20.19+ 或 22.12+。从仓库根目录运行：

```sh
python3.12 -m venv .venv
make install
make frontend
make dev
```

打开 http://127.0.0.1:8517/ 查看官网介绍页；产品应用位于 http://127.0.0.1:8517/app/（本地预览种子账号 `preview` / `GoalCal-preview-2026!`）。预览数据保存在 `var/development/preview.db`，默认关闭真实 AI，自动使用规则/模板，不会接触生产环境或生产库。

- **前端热更新**：保持上述后端运行，在另一终端执行 `cd frontend && npm run dev`，访问 Vite 输出的 `/app/` 地址（默认代理至 8517，可在 `frontend/.env.local` 设置 `GOALCAL_DEV_BACKEND` 覆盖）。
- **启用真实 AI 联调**：显式执行 `.venv/bin/python tools/web_preview.py --llm-env /绝对路径/开发环境文件`。密钥仅保存在被 Git 忽略的环境文件中。
- **空白本地库启动**：复制 `.env.example` 为 `.env` 后运行 `make run`，并用 `.venv/bin/python -m goalcal.admin create-user <用户名>` 创建本地账号。

## 测试与构建

```sh
make test             # Python 回归 + 前端单测、类型检查与生产构建
make e2e              # 自动启动独立临时库，真实浏览器端到端验收
make eval             # 离线规则评测
```

E2E 需要本机 Google Chrome，使用专用 8537 端口，不依赖生产账号、数据或真实 LLM。

## 部署与维护

生产环境部署在 Google Cloud（`make publish` 一键测试、构建、打包并无损切换发布，`make server` 登录服务器，配置位于 `/etc/goalcal-trial.env` 与 `/var/lib/goalcal-trial`），通过 `/_goalcal/health` 检查 Web 就绪状态。

完整资料见 [文档索引](docs/README.md)：
[生产维护](docs/production.md) · [macOS 本机版](docs/macos.md) · [使用与反馈](docs/trial.md) · [系统架构](docs/系统架构图.md) · [接口契约](docs/接口契约.md) · [界面设计](docs/DESIGN.md)

## 代码结构

- `frontend/src/`：React 页面、组件、Onboarding 引导、Safari 安装指引、API 客户端、多语言与主题样式；`frontend/src/intro/` 为独立公开官网（不加载应用 API 或 FullCalendar）；`frontend/e2e/` 为浏览器端到端测试。
- `goalcal/auth.py`、`goalcal/auth_proxy.py`、`goalcal/web/auth_pages.py`：邮箱 OTP 认证页、会话管理、静态前端挂载、OAuth/Webhook、后台轮询与健康检查。
- `goalcal/web/`：API DTO、请求校验、幂等与事务、执行守卫（`guards.py`）、托管 AI 额度（`hosted_ai.py`）、管理后台（`admin_console.py`）及助手编排。
- `goalcal/domain/`、`goalcal/agent.py`、`goalcal/llm/`：领域排期、日历同步、提醒引擎、目标规划与语言理解（LLM 仅输出结构化意图，数据写入由业务层执行）。
- `goalcal/models.py`、`migrations.py`、`storage.py`、`alerts.py`：SQLite schema 18、事务迁移、备份与飞书异常告警。
- `deploy/`：云端发布脚本（`cloud.py` / `cloud_remote.py`）、macOS 打包配置及本机 launchd / Cloudflare 配置生成器；`tools/web_preview.py`：隔离预览入口。
- `docs/brand/`：GoalCal Horizon-G 品牌标志与多配色导出资产。
- `docs/assets/`：深蓝风格系统架构、L1 安全路由、精力排期与双向日历同步矢量图（SVG）。
- `var/`：运行数据、日志与备份，不进入 Git。

> 日历按用户 IANA 时区展示，数据库时间统一存储为 UTC。
