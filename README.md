# SAMP 智能采样服务（v0.2.0）

面向 SQLite 实时数据库（RTDB）的轻量级历史采样、调度监控、趋势查询与数据治理 Web/Python 服务，涵盖旧版 EMS `sampdef`、`samp`/`autoloadrtdb` 与 `sampview` 的全部能力并扩展生产治理闭环。

## 核心功能

- **监控大屏 (`/dashboard`)**：5 项核心 KPI、周期/定点/触发三路采样流向拓扑、最近 50 次采样耗时与写入趋势图（支持鼠标悬停准星与执行详情浮标）、4 榜单实时切换（实时流水 / 越限告警 / 热点采样点 / 存储 Top），以及顶栏一键全部采样与全局异常红点闭环。
- **多节点边缘汇聚 (`/fleet`)**：在一台中心监控页里并发聚合多台边缘工控机上的 SAMP 运行态、延迟、离线状态、采样故障与未确认越限告警，支持按站区/节点联动筛选、节点连通测试、一键跳转远端站点及跨站远程确认告警。
- **采样定义 (`/definitions`)**：高密度主表管理 + 单点多采集项（一库多表）编辑器 + **整表采样双栏工作台**；支持源库自动发现（`.db` / `.sqlite3` / `.sqlite`）、可折叠目录树、自定义目标目录与库名模板（按年分库 / 前缀 / 单库）、**全表字段 (`*`) 自动跟随源表加列**、可视化过滤条件构造与试跑预览、**越限告警阈值规则表**（多采集项自动显露子表列）、JSON 导入导出、批量操作以及改名/改路径同步迁移历史结果库。
- **调度与运行监控 (`/runtime`)**：统一 `SamplingScheduler` 支持**周期整点对齐**、**按日/按周定点**、**内置/外部数据库标志位触发（自动复位）**与**同步/异步 REST API 触发**；跨进程防双开调度租约与独立 `samp_runtime.db` 持久化；内置 4 页签——运行状态（近 50 次 Sparkline、异常置顶）、执行日志（按状态筛选）、结果库管理（在线透视、VACUUM 压缩、安全清理、**滚动归档与保留期策略**热冷备/试跑/审计记录）、**越限告警**（内置 **通用 JSON / 企业微信 / 钉钉加签 / 飞书卡片 / 邮件 SMTP** 五种告警通知模板与测试推送、按状态/采样点筛选、一键跳曲线复盘）。
- **历史查询 (`/query`)**：交互式 Canvas 2D 多量纲曲线图（**同轴 / 归一化 / 分轨**、滚轮缩放、拖拽平移、`Shift` 拉框放大、十字准星读数、上下限参考线与采样点阈值规则自动联动、高基数表 `Top 24 row_key` 上限保护与数值列直取）、**图+表 / 仅整表 / 仅曲线**三视图、**单时刻快照（主键 B-Tree 跳跃扫描）与对比上一时刻 Diff 高亮**、多子表与多 `row_key` 筛选、SQLite 库内聚合（`avg`/`raw`/`max`/`min`/`last`）、实时自动刷新、高清 PNG 及 **CSV / Excel 多工作表 (`.xlsx`) / Apache Parquet (`.parquet`)** 多格式离线导出。
- **轻量访问控制与离线交付**：可选只读/管理员口令保护（`--admin-password` / `SAMP_ADMIN_PASSWORD` 或顶栏锁按钮在线配置，SQLite 持久化会话重启不断线），值班大屏免登录看图、敏感写操作自动拦检；内置 16 套主题预设（7 浅 + 9 深）与简体中文 / English / Русский 三语实时切换，零外网 CDN 依赖。
- **内置 A4 软件说明书 (`/manual`)**：全书 14 章、内嵌 53 张真实高清操作截图（6 大场景 28 步逐图实战教学），支持在线阅读、离线单文件 HTML（`/manual/download/html`）与 A4 标准打印版 PDF（`/manual/download/pdf`）一键下载。
- **标准 MCP 服务 (`/mcp` & `/api/mcp`)**：面向 AI 助手开放 **Streamable HTTP（推荐，`POST /mcp` / `POST /api/mcp`）** 与 **Stdio（`python -m samp.mcp --transport stdio`）** 双传输接入，支持标准 `initialize`、`tools/list`、`tools/call`、`resources/list`、`resources/read`、`prompts/list`、`prompts/get`；全量 29 个工具均带 `samp_` 模块前缀（支持 `--mcp-tool-prefix` 自定义），严格区分 `[只读]`（18 个）/ `[写操作]`（8 个）/ `[高危写操作]`（3 个）标注，高危删除/清理强制 `confirm=true` 二次确认，并自动衔接管理员口令权限控制。
- **全站 AI 运维控制台弹窗（DeepSeek + 并发 MCP Agent Harness）**：全站 5 页统一提供顶栏「AI 助手」按钮与 `Ctrl+K` 快捷键唤起，支持 **8 方向自由拖拽缩放 / 右侧停靠调宽 / 16 套主题与三语实时联动**、**左侧历史指令检索与删除**、**日志/结果/分屏独立直览页**（复制/打印/新窗口/下载）以及 **底部等候序列排队、`↳ 插入当前` 实时 Steer、撤回编辑与删除**；直接挂载全部 29 个 MCP 工具实现 `deepseek-chat` / `deepseek-reasoner`（R1 思考链）真流式 ReAct 编排、离线降级与 Human-in-the-Loop 高危审批；后端内置 **64 并发线程池 + `client_id:session_id:run_id` 三级隔离**，支撑 **≥50 人独立并发交互零冲突**（`/api/ai/*`）。

## MCP 接入示例（供 AI 客户端调用）

启动 SAMP Web 后直接复用内置 Streamable HTTP 端点（也可运行 `python -m samp.mcp --print-config` 或访问 `GET /api/mcp/info` 查看实时配置）：

```json
{
  "mcpServers": {
    "samp": {
      "type": "streamable-http",
      "url": "http://127.0.0.1:8877/mcp"
    }
  }
}
```

如需独立进程或强制只读运行：

```powershell
# 独立 Streamable HTTP（仅开放只读工具）
python -m samp.mcp --host 127.0.0.1 --port 8878 --read-only

# 本地 Stdio 管道模式
python -m samp.mcp --transport stdio --root-dir D:\codex\workspace
```

## 快速启动

推荐运行环境：**Python 3.11**（已内置 `.python-version` 与 `requirements.txt`）：

```powershell
# 0. 创建 Python 3.11 虚拟环境并安装依赖（首次）
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps

# 1. 启动 Web 控制台 + 内置自动采样调度（默认监听 127.0.0.1:8877）
.\.venv\Scripts\python.exe -m samp --host 127.0.0.1 --port 8877

# 2. 按需指定工作根目录、并发线程或启用轻量管理员口令（值班大屏默认只读）
.\.venv\Scripts\python.exe -m samp --root-dir D:\codex\workspace --db samp/samp_define.db --source-db source.db --result-dir samp --workers 4 --admin-password your-secret
```

浏览器打开 <http://127.0.0.1:8877/dashboard>（或 `/definitions`、`/runtime`、`/query`、`/manual`、`/docs`）。

### 生产推荐：Web 与后台采样拆进程

```powershell
# 进程 1：仅提供 Web 界面与 REST API（传入 --no-scheduler）
python -m samp --host 0.0.0.0 --port 8877 --root-dir D:\codex\workspace --no-scheduler

# 进程 2：独立后台调度采样进程（共享同一 root-dir 与定义库）
python -m samp.sampler --root-dir D:\codex\workspace --workers 8
```

## 数据存储与 RTDB 互操作

默认工作根目录可通过 `--root-dir` 或环境变量 `SAMP_ROOT_DIR` 修改；业务路径均保存为相对根目录的 POSIX 路径，便于跨环境迁移（可选 `SAMP_ALLOWED_SOURCE_DIRS` 限制源库根目录）。

- **配置库**：`samp_define.db`（存 `samp_define` 采样定义，兼容旧版 RTDB 结构）。
- **运行态与治理库**：`samp_runtime.db`（独立存放调度心跳、执行日志、阈值规则与越限告警、滚动归档策略与审计日志、管理员会话哈希，不污染业务配置库）。
- **结果库**：默认按年分库 `samp/samp_<采样点名>_<年份>.db`，支持自定义目录、前缀、`{year}` 模板或单库 `.db`；同一采样点可挂载多条采集项（一库多表），按源表列类型 `INTEGER`/`REAL`/`TEXT` 保真建列，内置 `(sample_time, row_key)` 联合主键与 `(row_key, sample_time)` 索引，并同步维护 `rtdb_schema_*` 元信息表，支持原生 SQLite 布局的 RTDB 直接打开。

## 过滤条件语法

采样定义的 `filter` 支持白名单安全比较、模糊匹配、判空与集合过滤（后端严格语法校验并转参数化 SQL）：

```text
status=1 and voltage>=200 and code in (10, 20) and unit like 'INV-%' and remark is not null
```

## 测试与文档

内置 `tests/test_samp.py` 共 **41 项** 端到端自动化单元测试（Python 3.11+ 全绿），覆盖存储布局、整表与多采集项、定点与触发调度、跨年曲线与多格式导出、生产治理（归档/越限/5 模板通知/权限）、多节点边缘汇聚、在线说明书下载、MCP（Streamable HTTP / 鉴权 / 只读 / 自定义前缀 / Stdio 子进程）以及 DeepSeek + Harness AI 控制台（含 50 人真并发隔离与 Steer/Cancel）全链路：

```powershell
# 全量 41 项回归测试
.\.venv\Scripts\python.exe -m pytest -q

# 仅跑 MCP 与 DeepSeek AI Harness 相关测试
.\.venv\Scripts\python.exe -m pytest -q tests/test_samp.py -k "mcp or ai_harness"
```

- 在线交互式接口文档：`/docs`
- A4 完整软件说明书（14 章 · 53 图）：[`docs/SAMP软件说明书.html`](docs/SAMP软件说明书.html) / [`docs/SAMP软件说明书.pdf`](docs/SAMP软件说明书.pdf)（Web 端直达 `/manual`）
