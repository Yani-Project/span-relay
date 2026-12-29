# Span Relay

> **Codex 的统一本地模型入口：只配置一个 provider，就能在多个上游模型之间切换。**

Span Relay 是一个面向 Codex 的本地优先模型网关。Codex 只认识一个名为 `Span Relay` 的服务商；上游服务商地址、API Key、模型目录和路由规则都集中保存在本机管理台，由 Span Relay 根据当前 Codex 模型把请求转发到对应上游。

你可以把 DeepSeek、腾讯模型、其他兼容 Responses API 的第三方服务，以及通过本机客户端登录的 WorkBuddy 模型放进同一个 Codex 模型菜单。切换模型时不再需要改写 Codex 的多套 `model_provider`，也不需要把第三方密钥写进 Codex 配置。

```text
Codex（桌面端 / CLI）
  │  唯一 provider：span_relay
  ▼
Span Relay 本机模型入口（127.0.0.1）
  ├─ DeepSeek 模型 → DeepSeek Responses API
  ├─ 腾讯模型     → 腾讯模型 Responses API
  ├─ 其他模型     → 其他兼容 Responses API 的服务
  └─ WorkBuddy   → 本机 WorkBuddy 客户端桥接
```

## 核心特性

| 能力 | 说明 |
| --- | --- |
| 一个 Codex 入口 | Codex 只保留 `span_relay` 一个 provider，所有可用模型都出现在同一个模型菜单中。 |
| 多上游按模型路由 | 每个上游独立配置 Base URL、API Key 和模型；请求按 Codex 模型标识转发到对应上游。 |
| 本地可视化管理台 | 在浏览器或 macOS 原生窗口中管理服务商、模型、默认模型、额度和自动调度。 |
| 用量与调用明细 | 统计调用次数、Token、耗时和成功率，并按日期、模型筛选；可查看实际请求与返回 Body。 |
| Token 额度保护 | 为单个模型设置本地 Token 额度，耗尽后自动停用，避免继续消耗上游额度。 |
| 自动调度 | 按顺序尝试已启用的候选模型，本地或上游额度不足时切换到下一个。 |
| 本地优先与密钥隔离 | 服务只监听 `127.0.0.1`，第三方密钥保存在本机私有状态，不会回显到页面或写入 Codex provider 配置。 |
| macOS 桌面体验 | 提供原生窗口、菜单栏今日用量、后台驻留、跨进程单实例锁、开机自启动和四语言界面。 |

> 详细的图文操作说明（含界面截图、常见问题和卸载恢复）请见 **[Span Relay 使用说明](<docs/Span Relay使用说明.md>)**。

## 使用前须知

- Span Relay 负责按模型路由并转发 Responses API 请求，不会把 Chat Completions 请求转换成 Responses；第三方上游地址必须以 `/responses` 结尾，并使用标准 `Authorization: Bearer <API Key>` 鉴权。
- Span Relay 进程必须持续运行，Codex 才能通过它调用模型；停止进程后模型入口不可用。
- 当前上游协议范围为 Responses API，并通过本机桥接器适配 WorkBuddy 的 Chat Completions 接口。
- 当前桌面安装包面向 Apple Silicon（`arm64`）、macOS 11 及以上，使用本机临时签名，未做 Apple Developer ID 公证。
- 本机状态中会保存第三方 API Key，用量账本中可能包含完整提示词、工具输出和模型回复；不要把私有数据目录、配置导出文件或用量数据库上传到公开位置。

## 快速开始

### 从源码运行

要求 Python 3.9 或更高版本，命令行版不依赖任何第三方包。

```bash
git clone https://github.com/Yani-Project/span-relay.git
cd span-relay
python3 -m span_relay
```

启动后会自动打开本机管理台，并同时运行两个仅限本机访问的服务：

- 管理台：`http://127.0.0.1:8765/`
- Codex 模型入口：`http://127.0.0.1:8787/v1`，实际响应接口为 `/v1/responses`

默认端口被占用时会顺序尝试后续端口。转发端口确定后，管理台和生成的 Codex 配置都会使用实际地址。启动终端必须保持运行；按 `Ctrl+C` 会同时停止管理台和模型转发服务。

第一次使用的推荐顺序：

1. 在“服务商”页面添加上游名称、完整的 Responses API 地址和 API Key，并添加模型。
2. 在“模型”页面打开模型开关，等待最小请求的开启检测通过。
3. 点击页面顶部的“保存并应用桥配置至 Codex”，然后完全退出并重新打开 Codex。

可选的启动参数：

```bash
python3 -m span_relay \
  --codex-home /path/to/codex-home \
  --port 8765 \
  --relay-port 8787 \
  --no-open
```

旧的 `python3 -m codex_model_manager` 入口仍然兼容。

### macOS 桌面应用

macOS 桌面版内置 Python、WebKit 原生窗口和管理台静态资源，日常使用不要求本机安装 Python、PyInstaller 或打开终端。源码仓库不提交二进制安装包；维护者本地打包后会在 `dist/` 生成当前版本的 Apple Silicon 安装包：

- `Span Relay-0.17.15-macOS-arm64.dmg`：推荐使用。打开后将 `Span Relay.app` 拖入“应用程序”。
- `Span Relay-0.17.15-macOS-arm64.zip`：解压后得到 `Span Relay.app`。

安装后请只从 `/Applications/Span Relay.app` 启动。`dist/` 不保留解包后的 `.app` 副本，避免 macOS 将工作区构建产物和已安装应用同时收录，导致启动台/Spotlight 出现多个 Span Relay 图标。

- 双击应用后会启动本地管理台和转发服务，并直接显示原生窗口。
- 点击窗口关闭按钮后应用会隐藏到后台继续运行，本地转发服务保持可用；点击 macOS 顶部菜单栏中的 Span Relay 图标可重新打开主窗口或退出应用，按 `⌘Q` 会完全退出并停止后台服务。
- 应用使用跨进程单实例锁：重复打开时只会唤醒已有主窗口，不会新增后台图标或第二套监听端口；新版本首次启动时会清理同 Bundle ID 的旧残留实例。
- macOS 顶部菜单栏使用 AI 风格图标，实时显示今日模型调用次数和 Tokens 消耗数量，每 2 秒自动刷新。
- 在“设置 → 系统设置”中可开启“开机自启动”，通过当前用户的 macOS LaunchAgent 在登录后自动启动应用。
- 如果检测到命令行版 Span Relay 已在运行，应用会直接打开现有管理台，不会启动第二套端口。
- 应用和命令行版共用 `~/.codex` 与 `~/.config/codex-model-manager` 数据，模型、密钥、额度和用量记录保持一致。
- **首次打开可能要放行一次**：当前应用使用本机临时签名（`adhoc`），没有 Apple Developer ID 签名和公证。其他电脑从网络下载后可能被 Gatekeeper 拦截，可在“系统设置 → 隐私与安全性”里点击“仍要打开”；较旧的 macOS 也可以右键应用选择“打开”。这与缺少运行环境无关，是系统对未公证应用的安全提示。应用已经内置运行所需环境，不需要另外安装 Python、Node 或开发工具。
- 当前构建为 Apple Silicon `arm64`，最低支持 macOS 11；Intel Mac 和 Windows 无法直接运行该安装包。

## 确认 Span Relay 是否正常

健康检测只检查管理台和本机转发线程是否正常响应，不访问任何第三方模型接口，也不消耗上游额度。最简命令：

```bash
python3 -m span_relay --health-check
```

正常时会退出 0，并返回类似：

```json
{
  "reachable": true,
  "healthy": true,
  "status_code": 200,
  "latency_ms": 2,
  "version": "0.17.15",
  "message": "Span Relay 本机转发服务正常"
}
```

也可以直接访问 `http://127.0.0.1:8787/healthz`。管理台侧边栏不再常驻显示服务状态、地址或检测按钮。

Codex 客户端的提供商检测与这里的健康检测不是一回事：Codex 会发起一次模型推理，因此仍可能因某个上游额度耗尽、模型下线或网络问题失败；即使上游失败，只要 Span Relay 本机和转发端口正常，健康检测仍会成功。

## Codex 只看到一个服务商

点击“保存并应用”后，Codex 配置固定写入：

```toml
model_provider = "span_relay"

[model_providers.span_relay]
name = "Span Relay"
base_url = "http://127.0.0.1:8787/v1"
wire_api = "responses"
```

顶层 `model` 只是 Codex 的默认模型。只有同时满足“测试通过”和“已启用”的模型才会写入同一个 `models.json`，所以：

- 顶层 `model` 和 `models.json` 的 `slug`、`display_name` 使用同一个 Codex 模型标识，格式为 `「服务商名称」模型名称(模态类型)`。
- 在 Codex 中切换模型不会切换服务商。
- 修改默认模型时，`[model_providers.span_relay]` 内容保持不变。
- 第三方上游域名和 API Key 不会进入 Codex 的 provider 配置。
- Span Relay 进程不在运行时，Codex 无法调用任何模型。

## 后台能配置什么

管理台可以维护多个第三方服务商：

- 第三方服务商名称。
- 上游 Base URL。
- 上游 API Key，只返回掩码；支持替换和明确移除。
- 每个服务商下的多个模型。

每个模型分别设置：

- **模型标识**：全局唯一，作为上游 API 的 `model` 参数，例如 `deepseek-flash`。
- **模型名称**：用于生成 Codex 模型标识的模型名称。Codex 模型标识和显示名称固定为 `「服务商名称」模型名称(模态类型)`，例如 `「DeepSeek」DeepSeek-V3(纯文本)`；该组合值也是 Codex 模型目录里的 `slug`。
- 上下文窗口和模态类型：`纯文本` 或 `图文`。
- **Token 可用额度**：留空表示不限；填写非负整数后，按当前周期内该模型实际返回的 `total_tokens` 扣减。剩余为 0 时标记为“无额度”。
- 是否启用，以及是否设为 Codex 的默认模型。

Span Relay 收到 `/v1/responses` 请求后，会用请求中的 Codex 模型标识找到对应第三方服务商和模型，把上游请求的 `model` 改写为后台填写的“模型标识”值，再附带该服务商保存的 API Key 转发请求。Codex 模型标识与上游 `model` 参数不会混用。普通 JSON、SSE 流式响应和工具调用内容都会透明转发。

## 模型消耗统计

管理台新增“用量统计”页面，按模型累计实际经 Span Relay 转发到上游的请求：

- 调用次数、成功和失败次数。
- 输入 Token、其中缓存命中的 Token。
- 输出 Token、其中推理 Token。
- 总 Token、每次请求耗时和最近调用时间。
- 支持按开始日期和结束日期筛选，也可快捷选择今天（默认）、近 7 天、近 30 天或全部。
- 两张每日柱状图分别展示“API 请求次数”和“Tokens”消耗，鼠标悬停柱体可查看具体日期、次数或 Token 数量。
- 日期按浏览器所在本地时区的自然日统计；所选区间内没有调用的日期会自动补 0，保证柱状图时间轴连续。
- 点击“清空统计”并确认后会删除全部历史用量记录，汇总和图表立即归零，之后的新调用重新开始累计；本地模型额度已用量和上游无额度状态不会重置。
- 最近调用提供“查看对话”，以接口调试视图并排展示发给上游的请求 Body 和上游返回的 Body。

普通 JSON 响应从响应体的 `usage` 读取；SSE 流式响应从最终事件（例如 `response.completed`）里的 `usage` 读取。兼容 Responses API 的 `input_tokens` / `output_tokens` 和旧式 `prompt_tokens` / `completion_tokens` 字段。

统计口径：

- 只统计经过 `/v1/responses` 或 `/responses` 实际转发给上游的 Codex 调用。
- 模型开启时的检测请求会计入用量统计，并显示在最近调用中；健康检测不计入模型消耗统计。
- 上游返回错误或未返回 `usage` 时，仍记录调用次数和结果，但 Token 记为 0，不进行猜测。
- 除模型、服务商、Token 数量、耗时和结果外，还会为新调用保存实际发给上游的请求 Body 和上游返回的原始 Body。普通 JSON 返回会在界面自动格式化，SSE 流式返回保留原始事件流文本。
- 请求和返回 Body 仅保存在本机 `usage.sqlite3`，单次 Body 各最多保存约 100 万字符，超出时会标记为已截断。请求 Body 可能包含完整提示词和工具输出，返回 Body 可能包含上游返回的思考摘要或其他事件；API Key 位于 HTTP Authorization 头，不写入 Body 账本。旧记录没有原始 Body 时，会用已保存的消息和回复生成兼容视图。
- 升级前已经发生的调用不会补录，统计从新版本首次转发请求开始。

## Token 额度与自动调度

### 模型 Token 额度

- 每个第三方模型都可设置“Token 可用额度”，支持 `0` 到 `1000000000000000` 的整数；留空表示不限额度。
- 设置额度或修改额度会开启一个新的额度周期。该周期内，Span Relay 按上游实际返回的 `total_tokens` 扣减；缓存 Token 和推理 Token 已包含在上游总 Token 口径内，不会重复相加。
- 剩余额度为 0 或配置额度本身为 0 时，模型会显示“无额度”。直接调用该模型会在本机返回 HTTP 429 和 `model_quota_exhausted`，不会继续请求上游。
- 在模型配置弹窗点击“重置已用并保存”可为同一个额度开启新周期，已用量从 0 开始，并同时清除“上游无额度”标记。
- 开启模型时的可用性探测不经过转发账本，因此不扣减这里的 Codex 调用额度；本地额度是否耗尽仍按此前真实转发累计的 `quota_counters` 判断。
- 上游响应没有返回 `usage` 时无法准确计算消耗，该次调用只记录次数，不会猜测或扣减 Token。

### 系统默认服务商：自动调度

管理台模型页顶部固定显示系统内置的“系统默认服务商”，里面只有一个“自动调度”模型。它不是第三方连接，也不需要 URL 或 API Key。

- 点击“配置调度”可添加其他服务商中“已启用且测试通过”的模型。
- 调度列表可上移、下移或移除，顺序越靠前越优先调用。
- 每次请求按顺序只调用一个模型。前一个模型成功后立即返回，不会再请求后面的模型。
- 本地 Token 剩余额度为 0、已配置额度为 0，或已经记录“上游无额度”的模型会被跳过，继续尝试下一个。
- 自动调度遇到上游 HTTP 402，或 HTTP 403/429 的错误正文明确表示 `quota`、额度、余额、欠费、后付费、`billing`、`credit` 等费用不足时，会将该模型标记为“上游无额度”并切换下一个。只有费用不足会触发切换；普通鉴权失败、网络错误或其他 HTTP 错误会直接返回。
- “上游无额度”标记保存在 `usage.sqlite3`，重启后仍有效。给该模型充值后，可在模型配置弹窗点击“重置已用并保存”清除标记。
- 图片请求只会选择模态为“图文”的候选模型。
- 只有列表内所有适用模型都无可用额度时，才会停止切换并返回 HTTP 429 `model_quota_exhausted`。
- 自动调度模型的 Codex 标识同样遵循组合格式，例如 `「系统默认服务商」自动调度(图文)`；只要候选中存在图文模型就显示“图文”，否则显示“纯文本”。
- 可以在模型页把“自动调度”设为 Codex 默认模型。实际消耗仍记录在最终被调用的第三方模型上，不会重复计入虚拟模型。

### 当前上游协议范围

第三方上游必须填写完整的 Responses API 地址，例如 `https://api.example.com/v1/responses`。Span Relay 不会自动补全 `/responses`。浏览器输入和服务端保存时会同时校验：

- 只允许 `http://` 或 `https://`。
- 路径必须以 `/responses` 结尾，不能只填写域名、`/v1` 或 `/chat/completions`。
- URL 不能包含账号、密码、查询参数或 `#` 片段。
- URL 不能指向 Span Relay 自身。

旧配置中不完整的 URL 只会保留用于页面展示，不会被静默修改；必须在服务商弹窗中手动改成完整地址后才能测试、保存或应用。Span Relay 当前使用标准 `Authorization: Bearer <API Key>` 调用上游，不负责把 Chat Completions 请求转换成 Responses 请求。

请求不会被主动压缩，转发时也不会把 Codex 发来的客户端 Authorization 透传给第三方服务商。

上游域名同时解析出 IPv4 和 IPv6 时，Span Relay 会优先连接 IPv4；单个地址 3 秒内未建立连接就释放并尝试下一个地址。这样可以避免本机 IPv6 路由不可达时，请求在 TCP 建连阶段一直卡住并让 Codex 长时间显示“思考中”。

WorkBuddy 是例外：它使用本机 WorkBuddy 桌面客户端的当前登录态，通过内置本地桥接器调用 WorkBuddy 的 Chat Completions 接口，再转换为 Responses API。启动时 Span Relay 会自动读取 WorkBuddy 模型目录并同步到服务商和模型列表；该服务商和模型参数为只读，不能手动新增、编辑或移除，但模型可以单独开启或关闭，关闭状态会在后续同步时保留。若 Codex 仍缓存了 WorkBuddy 模型但本机环境不满足（未安装或未登录），Span Relay 会在转发前返回 503 和明确的 WorkBuddy 环境错误，不会继续请求上游。官方 WorkBuddy 客户端升级后，桥接协议可能需要同步调整。

## 页面

管理台参考本机 Codex/ChatGPT 设置页的视觉层级：浅灰左侧设置导航、白色内容区、细分隔线、设置行和右侧开关，配置操作使用独立弹窗。

- 左上品牌区使用本地 AI 模型桥接标识，副标题为“本地 AI 模型桥接”。
- 发布操作只放在“模型”页面顶部的 Codex 配置发布区，不再占用左侧导航或悬浮操作坞；左侧使用 Codex 标识，主按钮为“保存并应用桥配置至 Codex”，并保留恢复原配置。
- 左侧底部提供“环境检测”，自动检测 Codex 桌面端、CLI 以及 WorkBuddy 桌面端的安装位置、版本、登录和运行状态，点击可重新检测；未检测到 WorkBuddy 或未登录时，“同步 WorkBuddy”、服务商入口和 WorkBuddy 模型会置灰并提示未找到相关环境。

### 服务商

- “服务商”页面分为“系统集成服务商”和“自定义第三方服务商”：WorkBuddy 固定在系统集成区并随环境自动同步，其他 Responses API 服务商在自定义区由用户添加和维护。
- 服务商在主页面以设置行显示，点击“配置”后在弹窗中维护名称、API Base URL 和 API Key。
- 服务商弹窗内展示其模型列表，点击“添加模型”或“配置”打开模型配置弹窗。
- 修改 URL、API Key 或模型标识后，相关模型会变为停用并显示“待开启检测”，需要在模型列表中手动开启并重新检测。
- 已登录 WorkBuddy 桌面客户端时，启动会自动增加只读的“WorkBuddy”服务商并同步模型；界面上的“同步 WorkBuddy”可立即重新读取目录，不需要重启 Span Relay。WorkBuddy 服务商和模型参数不允许用户手动修改或删除，但模型可以手动开启；开启时会进行检测，通过后才允许使用。

### 模型

- 主页面以设置行跨所有第三方服务商聚合模型。
- 顶部固定显示“系统默认服务商 / 自动调度”，可配置候选模型及调用顺序。
- 可启用或停用模型；开启模型时会弹窗进行检测，检测通过后开启成功，检测失败则保持关闭。停用模型仍保留在后台上游配置中，但不会写入 Codex 目录。
- 可按全部、已启用、已停用、待测试筛选；尚未通过开启检测的状态显示为“待开启检测”。
- 可用搜索框按模型名称、模型标识或服务商名称过滤，搜索与筛选标签同时生效；统计栏会显示当前匹配数量。
- 可从所有第三方服务商中选择一个已启用模型作为 Codex 默认模型。
- 新保存或配置已变更的模型默认关闭并进入“待开启检测”状态，不会在 Span Relay 启动时自动检测；人工开启模型时才会触发检测。
- 模型行会显示“不限额度”“余 N”“无额度”或“上游无额度”；触顶模型不能设为默认模型。
- 点击“编辑”打开模型配置弹窗。
- 已保存的模型可在编辑弹窗左下角点击“移除模型”；移除时会同步清理默认模型和自动调度引用，历史用量统计保持不变。

### 用量统计

- 展示调用、总 Token、输入 Token 和输出 Token 的汇总卡片。
- 顶部可选择开始日期、结束日期并点击“筛选”，或使用今天、近 7 天、近 30 天、全部快捷键，默认显示今天。
- “API 请求次数”和“Tokens”柱状图按天展示当前日期范围内的数据；鼠标悬停在柱子上会显示对应日期和数量，汇总卡片、模型表格和最近调用使用同一个日期范围。
- “各模型消耗”按服务商和上游模型标识聚合，显示调用次数、输入、输出、总 Token 和最近使用时间。
- “最近调用”显示 HTTP 状态、结果、Token、耗时和请求时间，便于确认失败请求是否产生了消耗。
- 新调用右侧提供“查看对话”按钮，弹窗左侧显示请求 Body，右侧显示返回 Body；普通 JSON 自动缩进，SSE 保持原始流式文本。较早且没有保存正文的记录会显示“无内容”。
- 上游未返回 `usage` 时会标记为“无 usage”；成功后没有任何 Token 记录时应检查上游是否支持在响应或流式最终事件中返回用量。
- 模型配置弹窗会显示“当前周期已用”和“剩余额度”，并可重置已用额度与上游无额度标记。
- “清空统计”不可恢复：只会清除所有调用、Token 和耗时记录，新请求从清空后重新记账；本地模型额度的已用量、剩余额度和“上游无额度”标记都会保留，不会因为清空展示统计而重置额度。

### 设置

- 侧边栏底部提供“设置”入口，点击后进入二级设置页。
- 左侧二级菜单分为“系统 → 系统设置”和“模型配置 → 导出与导入”，两项各自显示独立内容面板。
- 界面语言支持“简体中文”、“繁體中文”、`English` 和“日本語”，修改后立即生效并保存到本机。
- 菜单、按钮、表格、图表提示、弹窗、输入占位符、确认文案、动态状态及常见错误提示都会随语言切换，不会保留未翻译的中文界面文案。
- 系统页面同时显示当前正在运行的 Span Relay 版本号，版本号由后端实时返回。
- “模型配置导出与导入”会打开 macOS 原生“另存为”面板，把带时间戳的 `span-relay-config-*.json` 真正保存到所选位置，不会在应用窗口里预览 JSON；普通浏览器模式仍使用文件下载。清单包含服务商、Base URL、**明文 API Key**、模型、Token 额度、启用状态、默认模型和自动调度顺序；请只保存在可信位置，不要公开分享或提交到代码仓库。
- “导入模型配置”会先校验清单格式并二次确认，然后用文件内容完整替换当前服务商、模型、Key、额度和自动调度；空的 Key 会覆盖成空值，不会沿用旧 Key。导入不会自动应用到 Codex。
- 导入后的模型进入“待开启检测”，额度周期重新开始；需要在模型列表中逐个开启并完成检测，检测通过后才会启用。
- 导入前会把当前状态备份为 `state-before-import.json`，权限为 `0600`；导出和导入操作本身不会清空历史用量统计。

## 模型配置与开启检测

模型配置弹窗不再要求手工发送测试请求，只保留模型标识、名称、上下文窗口、模态类型和 Token 额度等配置。

- 新保存或配置变更的模型默认关闭并进入“待开启检测”状态，不会在 Span Relay 启动时自动检测。
- 人工在模型列表打开模型开关时，会弹出检测窗口并发送最小测试请求。
- 检测通过后模型开启成功；检测失败则开启失败，模型保持关闭。
- 检测使用极小请求（`input: "OK"`、`max_output_tokens: 1`、`reasoning.effort: "none"`）。若不支持关闭思考，会自动移除 `reasoning` 后重试一次。
- 本地 Token 已用量达到额度、额度本身为 0，或上游返回明确的额度/余额/后付费不足错误时，模型自动关闭并标记为“额度用完”。
- 运行过程中某次调用使本地额度归零，或上游返回无额度错误，也会立即关闭该模型。
- 已自动关闭的模型需要先在编辑弹窗重置额度并保存，再在模型列表重新开启并完成检测。
- 检测通过后请在页面顶部点击“保存并应用桥配置至 Codex”，使新的启用状态写入 Codex 模型目录。

### Codex 仍使用旧模型列表时

Codex 可能尚未重启，界面仍缓存旧模型标识。此时调用已关闭模型不会再被转发到上游，Span Relay 会返回 HTTP 503 和 `model_closed`：

> 模型“……”已关闭：具体原因。如果 Codex 仍显示该模型，说明客户端仍在使用旧模型列表；请切换其他可用模型，或恢复额度并在 Span Relay 中重新开启检测。

这样可以明确区分“模型已关闭”和“Span Relay 没有配置该模型”。

## 保存与恢复

- 模型、服务商、额度和自动调度等操作完成后会自动保存到 Span Relay 的私有状态，不需要手动保存草稿；自动保存不会改动 Codex。
- 只有点击“保存并应用”才会把当前配置写入 Span Relay 接管后的 `~/.codex/config.toml` 和 `~/.codex/models.json`。
- 点击“保存并应用”后，界面会让应用后端自动正常退出并重新启动正在运行的 Codex 桌面端，使新模型目录立即生效；未运行时会自动启动。仅安装 CLI 而没有桌面端时，仍需要在终端重新打开 Codex 会话。
- 首次应用前会备份接管前文件；“恢复 ChatGPT 配置”会移除 Span Relay 与第三方模型路由，删除自定义 `models.json`，恢复 OpenAI ChatGPT 的原生模型配置，而不是把首次备份中的 DeepSeek 配置重新写回 Codex。插件、MCP 服务、项目信任和桌面设置会保留。
- 若 Codex 目录中保留了 DeepSeek 安装脚本的 `backup-deepseek/config.toml`，恢复时会读取其中安装前的原生 `model` 与 `model_reasoning_effort`；没有该备份时则不写模型覆盖，直接使用 ChatGPT 的官方默认模型。

## 写入位置

默认管理：

- `~/.codex/config.toml`
- `~/.codex/models.json`

Span Relay 的状态继续使用原来的私有目录，避免升级后丢失已有服务商：

`~/.config/codex-model-manager`

- `state.json`：第三方服务商、模型路由和密钥，权限为 `0600`
- `state-before-import.json`：最近一次导入模型配置前的自动备份，含明文密钥，权限为 `0600`
- `verification.key`：为模型可用性测试凭据签名的本机随机密钥，权限为 `0600`
- `state-legacy-backup.json`：从旧版多连接状态迁移前保留的完整备份，权限为 `0600`
- `usage.sqlite3`：模型调用、Token 消耗、请求 Body 和返回 Body 账本，权限为 `0600`。其中可能包含完整提示词、工具输出、上游思考摘要和模型回复，不要同步或分享该文件。
- `settings.json`：管理台系统设置（界面语言、开机自启动开关），权限为 `0600`
- `backup-original/`：首次接管前的原始 Codex 文件，权限为 `0700`，备份文件为 `0600`。当前版本恢复时只保留其中与模型无关的设置，不会恢复旧 DeepSeek provider、密钥、模型覆盖或模型目录

可用环境变量 `SPAN_RELAY_HOME` 指定数据目录；旧的 `CODEX_MODEL_MANAGER_HOME` 仍然兼容。

## 配置处理

Span Relay 只重写自己负责的顶层配置和唯一的 `[model_providers.span_relay]` 表。旧版管理台生成的 `[model_providers.codex_manager_*]` 表，以及首次导入时直连 Codex 的旧上游 provider，会在应用时清理。插件、MCP 服务、项目信任等无冲突内容会保留。

如果管理台状态还不存在、但 Codex 正使用一个直接连接第三方的 provider，首次打开会把该地址、密钥和模型目录导入 Span Relay 后台。旧版状态中已经保存的多个第三方连接会一起迁移为 Span Relay 的上游；旧版分开的 Codex 模型标识与上游模型标识会合并，以原来的上游模型标识作为唯一标识。若不同上游存在完全相同的模型标识，迁移只保留第一个，完整旧状态仍在迁移备份中。

应用或恢复后，需要完全退出并重新打开 ChatGPT 桌面端或 Codex CLI。仅关闭窗口不一定结束后台进程。

## 本地安全

- 管理台和模型入口都只绑定 `127.0.0.1`，不能从局域网直接访问。
- 管理类修改接口要求随机管理令牌，并检查 Host 与 Origin。
- 模型配置导出只会按需生成下载文件，普通状态接口仍只返回 Key 是否已保存及末四位提示；导入接口要求管理令牌和同源校验。下载文件与导入前备份都含明文 Key，需按本机私密数据处理。
- 模型入口只接受本机 Host，不向第三方透传客户端的 Authorization。
- 第三方 API Key 不会回传给管理页面；页面只返回是否已保存及末四位提示。
- Codex 当前配置格式不提供系统钥匙串式保存，因此第三方密钥由 Span Relay 以本机明文保存在私有状态中。不要把数据目录同步到公开位置。
- 如果浏览器或本机账户已被他人控制，本机服务无法提供额外隔离。

## 项目结构与开发

源代码以标准库 Python 为主，核心业务、HTTP 服务和命令行入口集中在 `codex_model_manager/`：

| 路径 | 作用 |
| --- | --- |
| `span_relay.py`、`codex_model_manager/__main__.py` | 命令行启动入口 |
| `codex_model_manager/core.py` | 服务商、模型、Codex 配置生成、状态迁移和开启检测 |
| `codex_model_manager/server.py` | 本地管理台 HTTP 服务、API 和配置发布 |
| `codex_model_manager/relay.py` | `/v1/responses` 模型入口、上游转发、SSE 与额度控制 |
| `codex_model_manager/usage.py` | SQLite 用量账本、Token 聚合、额度和上游无额度状态 |
| `codex_model_manager/settings.py`、`startup.py` | 本机设置持久化、单实例锁与 macOS LaunchAgent 自启动 |
| `codex_model_manager/workbuddy.py`、`codex_model_manager/workbuddy_bridge/` | WorkBuddy 环境检测、模型同步和本地 Chat Completions 桥接器 |
| `codex_model_manager/static/` | 管理台前端页面、样式、脚本和多语言文案 |
| `span_relay_mac.py`、`Span Relay.spec`、`packaging/` | macOS 原生窗口、菜单栏、PyInstaller 打包配置与图标资源 |
| `docs/` | 图文使用说明和界面截图 |
| `tests/` | 单元测试与本地 HTTP / 转发集成测试 |

界面与 macOS 应用图标使用同一张自定义 Logo：`packaging/logo-source.png`，管理台静态副本位于 `codex_model_manager/static/logo.png`。“Codex 配置发布”区域使用 OpenAI Codex 桌面端自带的浅色产品图标，原始副本位于 `packaging/codex-logo.png`，管理台静态副本位于 `codex_model_manager/static/codex-logo.png`。

运行全部测试：

```bash
python3 -m unittest discover -s tests -v
```

测试覆盖配置迁移、唯一 Codex provider、模型路由、上游鉴权改写、SSE 流式转发、Responses URL 严格校验、WorkBuddy 模型同步与只读保护、开启检测与用量记账、单实例锁、开机自启动、今日用量筛选、Token 聚合、模型额度周期与重置、自动调度排序、本地及上游额度不足切换、模型配置导出与导入，以及四种界面语言的设置持久化和前端翻译目录完整性。

macOS 桌面打包依赖 PyInstaller、pywebview 和 PyObjC，并且只能在 macOS 上执行；这些是打包依赖，不影响命令行版运行和单元测试。原生入口为 `span_relay_mac.py`，PyInstaller 配置为 `Span Relay.spec`，图标生成脚本位于 `packaging/make_icon.py`。

仓库里的 `codex-deepseek-setup.deepseek.sh` 是上游固定配置脚本的原始快照，没有修改，也不是 Span Relay 的运行依赖。
