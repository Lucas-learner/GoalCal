# 文档索引

当前版本为 React Web + Python API，正式入口 https://goalcal.zhang.sarl。日常开发、使用和维护以本页列出的当前文档及源码为准。

| 文档 | 内容 |
|---|---|
| [项目 README](../README.md) | 品牌介绍、使用形态、当前能力、开发启动与目录结构 |
| [使用与反馈](trial.md) | 邮箱验证码登录、主要操作、安装指引与反馈 |
| [macOS 本机版](macos.md) | 桌面端说明、构建打包、Google OAuth 与托管 AI |
| [生产维护](production.md) | 云端路径、服务、备份、告警、发布与回滚 |
| [系统架构](系统架构图.md) | 组件边界与数据流 |
| [接口契约](接口契约.md) | 当前 API、校验与业务边界 |
| [界面设计](DESIGN.md) | 当前 React 样式与交互 |
| [助手与对话](conversation-redesign.md) | 当前助手线程与领域能力复用 |
| [习惯功能](habits-design.md) | 固定日与周次数习惯的创建、执行与统计边界 |
| [日历同步](calendar-sync.md) | 双向 ICS 订阅架构、原生双向同步与安全边界 |
| [主动提醒](reminders-design.md) | 阶段 0/1 原生日历闹钟、统一提醒引擎、SMTP 选型与后续规划 |
| [待办](TODO.md) | 尚未完成的产品与运维事项 |

[归并记录](records/consolidation-2026-11-17.md) 保存已完成的服务切换与验收证据；[归并前审计](records/version-audit-2026-11-17.md) 是问题发现时的快照，其待办状态已被归并记录取代。

旧版 Streamlit 文档、架构图和迭代设计可在 Git 提交 `5989357` 中查阅。运行 `git ls-tree -r --name-only 5989357 -- docs/archive` 可列出文件。

维护规则：功能变化同步对应当前文档；未完成事项集中到 TODO，已完成事项写入记录；旧版文档通过 Git 历史追溯，纯重复跳转页删除。移动文档时同步相对链接和源码中的文档引用。
