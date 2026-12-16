# GoalCal 待办清单（TODO）

> 更新日期：2026-12-16
> 当前已上线版本：`v0.2.1`（`goalcal.zhang.sarl` / Google Cloud `goalcal-trial` / Schema `v18`）

---

## 一、待推进事项

- [ ] **提醒阶段 2 — Service Worker + VAPID Web Push 实时推送**（详见 [主动提醒设计](reminders-design.md)）
  - 先观察阶段 0 & 1 实际使用效果后再定；`manifest.webmanifest` 与 Safari 主屏幕/程序坞安装引导已上线，后续补充 Service Worker、`push_subscriptions`、外部日历冲突实时预警与块结束轻签到。
- [ ] **macOS 本机版云端业务数据同步与 Apple 公证分发**（详见 [macOS 本机版](macos.md)）
  - 评估可选云端账号数据同步或 iCloud 私有库方案，以及申请 Developer ID 证书后的签名公证流程。

---

## 二、近期已完成里程碑

- [x] **邮箱验证码（OTP）无密码登录与注册 + 飞书异常告警 + Safari 安装引导（v0.2.1 / Schema `v18`）**
  - Web 端与 macOS 托管 AI 登录统一切换为邮箱一次性验证码（`login_codes`、防枚举限流与每日发信保护上限 `GOALCAL_OTP_DAILY_LIMIT`），移除密码找回入口。
  - 新增 `goalcal/alerts.py` 飞书自定义机器人异常告警（SMTP / LLM / 500 / 后台协程失败冷却去重推送）。
  - 新增 `manifest.webmanifest`、`SafariInstallGuide.tsx` 主屏幕/程序坞安装指引及设置页「关于」入口；官网同步更新三形态对比与 FAQ。
- [x] **首次使用引导（Onboarding Tour）与可编辑昵称（v0.2.0）**
  - 新增四幕非阻塞新手引导（[frontend/src/onboarding/](../frontend/src/onboarding/)），`done`/`dismissed` 状态落库跨设备同步，支持在设置页「重新观看」及随时编辑账号昵称。
- [x] **归档目标与习惯批量删除及同步事件清理（v0.1.8–v0.1.9）**
  - 支持在「设置 → 已归档」多选批量删除已归档目标与习惯，并安全级联清理已同步的外部日历事件。
- [x] **习惯视图统一与周习惯日历拖拽排期（v0.1.6–v0.1.7）**
  - 统一固定日与每周弹性次数习惯的卡片与管理布局，并支持周习惯直接在日历视图拖拽排期。
- [x] **云端迁移（Google Cloud）与精简旧栈**
  - 生产迁至 Google Cloud（Nginx + Let's Encrypt + systemd + `make publish` 一键原子发布），彻底移除旧版 Streamlit 与 ngrok 代码。
- [x] **macOS 本机版、托管 AI 额度与独立管理后台（`/admin/` / Schema `v17`）**
  - 上线 Apple Silicon macOS 本机版打包与桌面端 Google OAuth / 托管 AI；上线 `/admin/` 管理员控制台，支持查看用户统计、反馈与配置 Web / 桌面端分渠道及单账号 AI 每日额度。
- [x] **中英文公开官网介绍页（`/`）**
  - 在 [frontend/src/intro/](../frontend/src/intro/) 与 [auth_proxy.py](../goalcal/auth_proxy.py) 实现独立构建入口（`frontend/intro.html`，不加载应用 API 或 FullCalendar）：匿名访问 `/` 展示中英文真实产品截图官网，已登录用户自动跳转 `/app/`。
- [x] **多目标全局每周平衡排期（Phase 1 / Schema `v16`）**
  - 上线确定性周排期引擎（[weekly_planner.py](../goalcal/domain/weekly_planner.py)）、`web_weekly_plans`、日历周视图幽灵块预览与批量采纳/一键撤销。
- [x] **AI 拆解 / 重规划长耗时阶段提示**
  - 新增 [AiProgressHint.tsx](../frontend/src/components/AiProgressHint.tsx) 组件，接入目标校准/拆解/重生成与助手对话。
- [x] **ICS 双向订阅同步与原生双向读写同步（V2.0–V2.2 / Schema `v13`）**
  - 实现 Apple iCloud / CalDAV、Google Calendar 原生双向同步、通用双向 `.ics` 订阅、来源配色/全天策略/排期避让与同步冲突一键重排，详见 [日历同步设计](calendar-sync.md)。
- [x] **主动提醒阶段 0 & 1 与网页端时区切换（Schema `v14`）**
  - 上线原生日历闹钟（`VALARM` / Google `reminders` + 深链）、`notification_outbox`、5 条反内疚节奏规则、Resend SMTP 邮件摘要与设置页 IANA 时区选择器，详见 [主动提醒设计](reminders-design.md)。

历史归并记录与旧实例下线证据见 [归并记录](records/consolidation-2026-11-17.md)。
