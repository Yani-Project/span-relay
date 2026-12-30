(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  let managerToken = (document.querySelector('meta[name="manager-token"]') || {}).content || "";
  let ephemeralCounter = 0;
  let toastTimer = null;
  let usageFilterTimer = null;
  let usageLoadSequence = 0;
  let autoSaveChain = Promise.resolve();
  let autoSaveRevision = 0;
  let numberFormatter = new Intl.NumberFormat("zh-CN");
  const initialPage = location.hash.replace(/^#/, "");
  const usageToday = new Date();
  const usageDefaultStart = new Date(usageToday);
  const AUTO_DISPATCH_ID = "__span_relay_auto_dispatch__";
  const AUTO_PROVIDER_NAME = "系统默认服务商";
  const AUTO_MODEL_NAME = "自动调度";
  const originalTextNodes = new WeakMap();
  const originalAttributes = new WeakMap();
  const I18N_EN = {
    "Codex 模型设置": "Codex model settings",
    "本地 AI 模型桥接": "Local AI model bridge",
    "体验版": "Preview",
    "正在读取配置…": "Loading configuration…",
    "模型": "Models",
    "服务商": "Providers",
    "用量统计": "Usage",
    "设置": "Settings",
    "系统设置": "System settings",
    "赞助与支持": "Sponsor & support",
    "如果 Span Relay 对你有帮助，欢迎扫码赞赏，支持项目持续维护与更新。": "If Span Relay has been helpful, scan the code to support ongoing maintenance and updates.",
    "微信赞赏": "WeChat appreciation",
    "Yani 的赞赏码": "Yani’s appreciation code",
    "打开微信“扫一扫”，扫描二维码即可赞赏。": "Open WeChat, tap “Scan”, and scan the QR code to send a tip.",
    "赞赏完全自愿，感谢每一份支持。赞助不影响 Span Relay 的任何功能。": "Tips are entirely voluntary. Thank you for every contribution. Sponsorship does not affect any Span Relay features.",
    "帮助与反馈": "Help & feedback",
    "查看 Span Relay 使用文档，或通过邮件反馈问题与建议。": "View the Span Relay documentation, or send us feedback by email.",
    "帮助与反馈分类": "Help & feedback categories",
    "支持": "Support",
    "帮助文档": "Help documentation",
    "问题反馈": "Feedback",
    "通过腾讯文档查看 Span Relay 的图文使用说明、配置步骤与常见问题。": "Read the illustrated Span Relay guide, setup steps and FAQ in Tencent Docs.",
    "Span Relay 使用说明（体验版）": "Span Relay User Guide (Preview)",
    "包含安装启动、模型与服务商配置、WorkBuddy 接入、用量统计和常见问题。": "Covers installation, model and provider setup, WorkBuddy integration, usage statistics and troubleshooting.",
    "打开帮助文档": "Open help documentation",
    "在线预览": "Live preview",
    "刷新预览": "Refresh preview",
    "Span Relay 使用说明在线预览": "Span Relay user guide preview",
    "预览内容来自腾讯文档，需要网络连接。": "Preview content is provided by Tencent Docs and requires an internet connection.",
    "复制链接": "Copy link",
    "发送邮件至以下邮箱，邮件主题请使用“SpanRelay问题反馈”。": "Email us at the address below with the subject “SpanRelay问题反馈”.",
    "收件邮箱": "Recipient email",
    "复制": "Copy",
    "邮件主题": "Email subject",
    "SpanRelay问题反馈": "SpanRelay问题反馈",
    "撰写反馈邮件": "Write feedback email",
    "已复制到剪贴板": "Copied to clipboard",
    "复制失败，请手动复制": "Copy failed. Please copy it manually.",
    "环境检测": "Environment check",
    "点击重新检测 Codex 与 WorkBuddy 环境": "Click to check Codex and WorkBuddy again",
    "正在检测 WorkBuddy…": "Checking WorkBuddy…",
    "未检测到 WorkBuddy": "WorkBuddy not found",
    "未找到 WorkBuddy 相关环境": "No WorkBuddy environment found",
    "WorkBuddy 未登录": "WorkBuddy not signed in",
    "WorkBuddy 已登录": "WorkBuddy signed in",
    "WorkBuddy 已登录{version}": "WorkBuddy signed in{version}",
    "已检测到 WorkBuddy，点击“同步 WorkBuddy”导入模型": "WorkBuddy detected. Click “Sync WorkBuddy” to import models.",
    "可同步": "Ready to sync",
    "不可用": "Unavailable",
    "WorkBuddy 不可用": "WorkBuddy unavailable",
    "发布": "Publish",
    "保存并应用": "Save & apply",
    "将当前模型、服务商和路由配置发布到 Codex。应用完成后会自动重启 Codex 桌面端，使新的模型目录立即生效。": "Publish the current model, provider and routing configuration to Codex. Codex desktop restarts automatically after applying so the new model catalog takes effect immediately.",
    "发布到 Codex": "Publish to Codex",
    "保存配置": "Save configuration",
    "模型、服务商、额度和自动调度顺序保存到 Span Relay。": "Save models, providers, allowances and automatic dispatch order to Span Relay.",
    "写入 Codex": "Write to Codex",
    "生成 config.toml 和新的 models.json 模型目录。": "Generate config.toml and the new models.json catalog.",
    "自动重启": "Automatic restart",
    "正常退出并重新启动 Codex 桌面端，让新配置立即生效。": "Gracefully quit and relaunch Codex desktop so the new configuration takes effect.",
    "读取中": "Loading",
    "正在处理…": "Working…",
    "尚未应用": "Not applied",
    "草稿待应用": "Draft pending",
    "有未保存更改": "Unsaved changes",
    "待切换为 Span Relay 入口": "Pending Span Relay switch",
    "已导入当前配置": "Imported current configuration",
    "已应用到 Codex": "Applied to Codex",
    "恢复原配置": "Restore original",
    "保存草稿": "Save draft",
    "保存并应用": "Save & apply",
    "管理 Span Relay 提供给 Codex 的模型。启用后的模型会出现在 Codex 模型选择器中。": "Manage the models Span Relay provides to Codex. Enabled models appear in the Codex model picker.",
    "模型列表": "Models",
    "全部": "All",
    "已启用": "Enabled",
    "已停用": "Disabled",
    "待测试": "Untested",
    "还没有第三方模型": "No third-party models yet",
    "先到“服务商”中添加第三方连接，然后配置并测试模型。": "Add a third-party connection under Providers, then configure and test a model.",
    "前往服务商": "Go to Providers",
    "默认模型": "Default model",
    "新会话默认使用。只有已启用且测试通过的模型可以设为默认。": "Used by new conversations. Only enabled models that passed testing can be set as default.",
    "尚未选择": "Not selected",
    "连接提供 Responses API 的第三方服务商。模型归属于服务商，但可以由 Span Relay 统一启用。": "Connect third-party providers that offer the Responses API. Models belong to providers but are enabled centrally by Span Relay.",
    "管理系统集成服务商，并连接自定义第三方服务商。": "Manage system integrations and connect custom third-party providers.",
    "系统集成服务商": "System integrations",
    "由 Span Relay 管理的本机集成能力，自动同步客户端环境。": "Local integrations managed by Span Relay with automatic environment sync.",
    "自定义第三方服务商": "Custom third-party providers",
    "还没有自定义服务商": "No custom providers yet",
    "同步 WorkBuddy": "Sync WorkBuddy",
    "自动同步": "Auto-synced",
    "由 WorkBuddy 客户端自动同步": "Auto-synced from the WorkBuddy desktop client",
    "WorkBuddy 模型由客户端自动同步，不能手动修改": "WorkBuddy models are synced from the desktop client and cannot be edited manually.",
    "WorkBuddy 模型已同步，请重启 Span Relay 完成测试": "WorkBuddy models synced. Restart Span Relay to complete testing.",
    "WorkBuddy 模型已同步并完成测试": "WorkBuddy models synced and tested.",
    "同步 WorkBuddy 失败": "Failed to sync WorkBuddy",
    "＋ 添加服务商": "＋ Add provider",
    "第三方服务商": "Third-party providers",
    "还没有服务商": "No providers yet",
    "添加一个支持 Responses API 的第三方上游。": "Add a third-party upstream that supports the Responses API.",
    "添加服务商": "Add provider",
    "现有模型尚未验证": "Existing models have not been verified",
    "从旧配置导入的模型需要逐个在配置弹窗中测试，测试通过后才能保存和启用。": "Models imported from the old configuration must be tested individually before they can be saved and enabled.",
    "统计经 Span Relay 实际转发到上游的模型调用，并可在最近调用中查看请求与回复。对话内容仅保存在本机，不会记录 API Key。": "Usage statistics for model calls forwarded by Span Relay. Open a recent call to view its request and reply. Conversation content stays on this device; API keys are never recorded.",
    "选择日期": "Select date",
    "筛选模型名称": "Filter by model name",
    "清除模型筛选": "Clear model filter",
    "搜索": "Search",
    "今天": "Today",
    "近 7 天": "Last 7 days",
    "近 30 天": "Last 30 days",
    "刷新": "Refresh",
    "清空统计": "Clear statistics",
    "模型调用": "Model calls",
    "尚无记录": "No records",
    "总 Token": "Total tokens",
    "输入与输出合计": "Input and output combined",
    "输入 Token": "Input tokens",
    "输出 Token": "Output tokens",
    "API 请求次数": "API requests",
    "每日总 Token": "Daily total tokens",
    "各模型消耗": "Usage by model",
    "按服务商和上游模型标识汇总，名称显示最近一次调用时的配置。": "Aggregated by provider and upstream model ID using the latest call configuration.",
    "调用": "Calls",
    "输入": "Input",
    "输出": "Output",
    "最近使用": "Last used",
    "还没有模型消耗记录": "No model usage yet",
    "从 Codex 发起一次模型请求后，这里会显示该模型累计使用的 Token。": "Send a model request from Codex to see cumulative token usage here.",
    "最近调用": "Recent calls",
    "最多显示最近 50 条记录。上游未返回 usage 时调用次数仍会记录，Token 显示为 0。": "Shows up to the latest 50 calls. Calls are still counted when usage is missing; tokens are shown as 0.",
    "每页最多显示 50 条记录，可翻页查看全部历史调用。上游未返回 usage 时调用次数仍会记录，Token 显示为 0。": "Shows up to 50 calls per page. Page through the complete call history. Calls are still counted when usage is missing; tokens are shown as 0.",
    "当前时间范围内没有调用记录。": "No calls in this date range.",
    "当前筛选条件下没有调用记录。": "No calls match the current filters.",
    "删除全部调用记录": "Delete all call records",
    "删除中…": "Deleting…",
    "上一页": "Previous",
    "下一页": "Next",
    "第 {page} / {pages} 页 · 共 {total} 条记录": "Page {page} of {pages} · {total} records",
    "管理 Span Relay 管理台的系统偏好。设置保存在本机，不需要应用到 Codex。": "Manage Span Relay console preferences. Settings are stored locally and do not need to be applied to Codex.",
    "系统": "System",
    "语言": "Language",
    "选择管理台界面使用的显示语言。": "Choose the display language for the console.",
    "界面语言": "Interface language",
    "修改后立即生效，并保存在当前本机。": "Changes apply immediately and are saved on this device.",
    "系统版本": "System version",
    "管理界面语言、开机自启动与系统版本。": "Manage the interface language, launch at login and system version.",
    "开机自启动": "Launch at login",
    "登录 macOS 后自动启动 Span Relay": "Start Span Relay automatically after logging in to macOS",
    "当前环境不支持开机自启动，请在 macOS 应用中使用。": "Launch at login is unavailable in this environment. Use the macOS app to enable it.",
    "已开启：登录 macOS 后自动启动 Span Relay": "Enabled: Span Relay starts automatically after you log in to macOS",
    "关闭：登录 macOS 后不会自动启动 Span Relay": "Disabled: Span Relay will not start automatically after you log in to macOS",
    "已开启开机自启动": "Launch at login enabled",
    "已关闭开机自启动": "Launch at login disabled",
    "保存开机自启动设置失败": "Failed to save launch at login setting",
    "当前正在运行的 Span Relay 版本。": "The Span Relay version currently running.",
    "模型配置导出与导入": "Model configuration export & import",
    "迁移服务商、模型、API Key、Token 额度和自动调度顺序。": "Migrate providers, models, API keys, token allowances and automatic dispatch order.",
    "导出模型配置 JSON": "Export model configuration JSON",
    "导入模型配置": "Import model configuration",
    "导出的 JSON 包含明文 API Key": "The exported JSON contains plaintext API keys",
    "请只保存在可信位置，不要公开分享。导入会覆盖当前服务商、模型和 Key，并在下次重启 Span Relay 时重新强制测试。": "Store it only in a trusted location and do not share it publicly. Import replaces the current providers, models and keys, then forces model testing on the next Span Relay restart.",
    "简体中文": "简体中文",
    "当前语言：简体中文": "Current language: 简体中文",
    "当前语言：English": "Current language: English",
    "配置 Responses API 端点和鉴权信息。": "Configure the Responses API endpoint and authentication.",
    "服务商名称": "Provider name",
    "必须填写完整的 Responses API 地址，并以 /responses 结尾；Span Relay 不会自动补全路径。": "Enter the complete Responses API URL ending in /responses. Span Relay does not append the path.",
    "显示": "Show",
    "隐藏": "Hide",
    "Span Relay 使用 Bearer 鉴权调用该上游。": "Span Relay calls this upstream with Bearer authentication.",
    "移除密钥": "Remove key",
    "模型必须完成配置并通过测试后才能保存。": "Models must be configured and pass testing before they can be saved.",
    "＋ 添加模型": "＋ Add model",
    "还没有模型。": "No models yet.",
    "移除服务商": "Remove provider",
    "取消": "Cancel",
    "完成": "Done",
    "系统默认服务商 · 自动调度": "System default provider · Auto dispatch",
    "按列表从上到下调用模型。前一个模型成功后立即停止；无额度时自动切换下一个。": "Calls models from top to bottom. Stops after the first success and moves to the next model when quota is unavailable.",
    "添加其他服务商的模型": "Add a model from another provider",
    "添加到调度": "Add to dispatch",
    "当前只列出已启用且测试通过的模型。可在模型弹窗中为每个模型设置 Token 可用额度。": "Only enabled models that passed testing are listed. Set each model's token allowance in its model dialog.",
    "还没有添加调度模型。": "No dispatch models added.",
    "顺序越靠前，越优先调用。": "Models higher in the list are called first.",
    "添加模型": "Add model",
    "模型标识": "Model ID",
    "模型名称": "Model name",
    "上下文窗口": "Context window",
    "模态类型": "Modality",
    "纯文本": "Text",
    "图文": "Text + images",
    "Token 可用额度": "Token allowance",
    "重置已用": "Reset usage",
    "留空表示不限额度。设置后按该周期内上游返回的总 Token 扣减，剩余为 0 时标记为“无额度”。": "Leave blank for unlimited. Usage is deducted from total tokens returned by the upstream; reaching 0 marks the model as out of quota.",
    "测试请求": "Test request",
    "发送到": "Send to",
    "发送测试请求": "Send test request",
    "仅支持 Responses API": "Responses API only",
    "Span Relay 实际发送内容": "Payload sent by Span Relay",
    "发送测试请求后显示": "Shown after sending a test request",
    "返回内容": "Response",
    "尚未发送": "Not sent",
    "发送测试请求后，这里会显示上游返回的状态和内容。": "The upstream status and response will appear here after a test request.",
    "测试通过后才能保存模型": "The model can be saved after testing passes",
    "保存模型": "Save model",
    "移除模型": "Remove model",
    "启动时自动强制测试": "Forced test at startup",
    "模型保存后在 Span Relay 下次启动时统一检测；额度用完或检测失败的模型会自动关闭，不再提供给 Codex。": "Models are tested on the next Span Relay startup. Models that run out of quota or fail testing are closed automatically and removed from Codex.",
    "保存后将在 Span Relay 下次启动时自动进行强制测试": "The model will be force-tested automatically on the next Span Relay startup",
    "开启模型时检测": "Test when enabling",
    "模型保存后默认关闭；在模型列表中开启模型时会弹窗检测，检测通过后开启成功，检测失败则保持关闭。": "Models are disabled by default after saving. Enabling a model from the list opens a test dialog. The model is enabled only if the test passes; otherwise it stays disabled.",
    "保存后模型默认关闭，开启时会弹窗进行检测": "Models are disabled after saving and are tested in a dialog when enabled.",
    "正在检测模型": "Testing model",
    "正在发送测试请求…": "Sending test request…",
    "请稍候，检测通过后将自动开启该模型。": "Please wait. The model will be enabled automatically if the test passes.",
    "检测请求不计入模型用量统计。": "Test requests are not counted in model usage statistics.",
    "检测请求会记入用量统计，并显示在最近调用中。": "Test requests are recorded in usage statistics and shown under Recent calls.",
    "开启模型时将进行检测": "The model will be tested when enabled.",
    "检测通过，模型已开启": "Test passed. Model enabled.",
    "检测失败，模型未开启": "Test failed. Model not enabled.",
    "模型检测通过": "Model test passed",
    "模型检测未通过": "Model test failed",
    "检测通过 · HTTP {status} · {latency} ms。模型已开启，请保存并应用至 Codex。": "Test passed · HTTP {status} · {latency} ms. The model is enabled; save and apply to Codex.",
    "检测通过 · HTTP {status} · {latency} ms。模型已开启并自动保存，点击应用后生效。": "Test passed · HTTP {status} · {latency} ms. The model is enabled and auto-saved. Click Apply to take effect.",
    "{message}。模型保持关闭，本次开启失败。": "{message}. The model remains disabled; it could not be enabled.",
    "检测通过，模型已开启；保存并应用后生效": "Test passed. Model enabled; save and apply to take effect.",
    "检测通过，模型已开启并自动保存；点击应用后生效": "Test passed. Model enabled and auto-saved; click Apply to take effect.",
    "已移除模型“{model}”，已自动保存；点击应用后生效": "Removed model “{model}”. Changes were auto-saved; click Apply to take effect.",
    "正在自动保存…": "Auto-saving…",
    "已自动保存，待应用": "Auto-saved, pending apply",
    "自动保存失败": "Auto-save failed",
    "模型已自动关闭，请重置额度后重新开启检测": "The model was closed automatically. Reset its quota before enabling it again.",
    "模型额度已用完，请先重置额度后再开启检测": "The model has no quota left. Reset its quota before enabling it.",
    "请先开启至少一个模型并完成检测": "Enable at least one model and pass its test first.",
    "导入文件可能包含明文 Key；导入后请在模型列表中开启模型并完成检测。": "The file may contain plaintext keys. After importing, enable each model from the list and pass its test.",
    "模型配置已导入，请在模型列表中开启模型并完成检测": "Model configuration imported. Enable models from the list and pass their tests.",
    "WorkBuddy 模型已同步，请在模型列表开启模型并完成检测": "WorkBuddy models synced. Enable models from the list and pass their tests.",
    "查看对话": "View conversation",
    "请求 Body": "Request Body",
    "返回 Body": "Response Body",
    "对话内容较长，已截断保存和显示。": "Conversation content was truncated for storage and display.",
    "对话内容仅保存在本机 Span Relay 数据目录。": "Conversation content is stored only in the local Span Relay data directory.",
    "请求与返回 Body 仅保存在本机 Span Relay 数据目录。": "Request and response bodies are stored only in the local Span Relay data directory.",
    "关闭": "Close",
    "测试通过": "Passed",
    "待启动测试": "Pending startup test",
    "待开启检测": "Pending enable check",
    "额度用完": "Quota exhausted",
    "测试失败": "Failed",
    "编辑": "Edit",
    "配置": "Configure",
    "配置并测试": "Configure & test",
    "不限额度": "Unlimited",
    "无额度": "No quota",
    "上游无额度": "Upstream quota exhausted",
    "默认": "Default",
    "自动调度": "Auto dispatch",
    "未添加模型": "No models",
    "当前不可调用": "Unavailable",
    "已清空": "Cleared",
    "系统内置": "Built in",
  };
  const i18nExtra = window.SpanRelayI18n || {};
  Object.assign(I18N_EN, i18nExtra.enExtra || {});
  const I18N_BY_LANGUAGE = {
    en: I18N_EN,
    "zh-TW": i18nExtra.zhTW || {},
    ja: i18nExtra.ja || {},
  };
  const LOCALE_TAGS = {
    "zh-CN": "zh-CN",
    "zh-TW": "zh-TW",
    en: "en-US",
    ja: "ja-JP",
  };
  const LANGUAGE_NAMES = {
    "zh-CN": "简体中文",
    "zh-TW": "繁體中文",
    en: "English",
    ja: "日本語",
  };

  const ui = {
    draft: null,
    meta: {},
    runtime: {},
    page: ["providers", "vpn", "vpn-activity", "usage", "sponsor", "help", "settings"].includes(initialPage)
      ? initialPage
      : "models",
    filter: "all",
    search: "",
    usage: null,
    usageStartDate: localDateValue(usageDefaultStart),
    usageEndDate: localDateValue(usageToday),
    usageQuick: "1",
    usageModelName: "",
    usageRecentPage: 1,
    usagePageSize: 50,
    usageLoading: false,
    language: "zh-CN",
    appearance: "system",
    resolvedAppearance: "light",
    appearanceSaving: false,
    autoStart: false,
    autoStartSupported: false,
    autoStartSaving: false,
    helpPanel: "docs",
    settingsPanel: "language",
    appVersion: "",
    codexEnvironment: null,
    environmentChecking: false,
    dirty: false,
    needsApply: false,
    busy: false,
    autoSaving: false,
    autoSaveError: "",
    revealKey: false,
    providerModal: null,
    modelModal: null,
    modelCheck: null,
    autoModal: null,
    vpn: null,
    vpnLoading: false,
    vpnBusy: false,
    vpnError: "",
    vpnLoginError: "",
    vpnSelectedNode: "",
    vpnMode: "rule",
    vpnModeTouched: false,
    vpnDownloadRate: 0,
    vpnUploadRate: 0,
    vpnShowPassword: false,
    vpnConnections: [],
    vpnConnectionsLoading: false,
    vpnConnectionsError: "",
    vpnConnectionSearch: "",
    vpnConnectionBusyId: "",
    vpnAutoConnect: false,
    vpnAutoConnectChecked: false,
    vpnSettings: null,
    vpnSettingsLoading: false,
    vpnSettingsSaving: false,
  };

  const els = {
    app: $("app"),
    boot: $("boot"),
    pageTitle: $("pageTitle"),
    saveState: $("saveState"),
    applyBtn: $("applyBtn"),
    restoreBtn: $("restoreBtn"),
    modelsPage: $("modelsPage"),
    providersPage: $("providersPage"),
    vpnPage: $("vpnPage"),
    vpnLoadingScreen: $("vpnLoadingScreen"),
    vpnUnavailableScreen: $("vpnUnavailableScreen"),
    vpnUnavailableMessage: $("vpnUnavailableMessage"),
    vpnUnavailableRetryBtn: $("vpnUnavailableRetryBtn"),
    vpnLoginScreen: $("vpnLoginScreen"),
    vpnDashboard: $("vpnDashboard"),
    vpnAccountEmail: $("vpnAccountEmail"),
    vpnPowerBtn: $("vpnPowerBtn"),
    vpnStateDot: $("vpnStateDot"),
    vpnStateCaption: $("vpnStateCaption"),
    vpnStateTitle: $("vpnStateTitle"),
    vpnConnectionNode: $("vpnConnectionNode"),
    vpnPlanName: $("vpnPlanName"),
    vpnPlanExpiry: $("vpnPlanExpiry"),
    vpnPlanReset: $("vpnPlanReset"),
    vpnPlanAccountType: $("vpnPlanAccountType"),
    vpnTrafficUsed: $("vpnTrafficUsed"),
    vpnTrafficTotal: $("vpnTrafficTotal"),
    vpnTrafficBar: $("vpnTrafficBar"),
    vpnDownloadRate: $("vpnDownloadRate"),
    vpnUploadRate: $("vpnUploadRate"),
    vpnNodeCount: $("vpnNodeCount"),
    vpnNodeGrid: $("vpnNodeGrid"),
    vpnNodesEmpty: $("vpnNodesEmpty"),
    vpnLoginForm: $("vpnLoginForm"),
    vpnEmailInput: $("vpnEmailInput"),
    vpnPasswordInput: $("vpnPasswordInput"),
    vpnPasswordToggle: $("vpnPasswordToggle"),
    vpnRememberAccount: $("vpnRememberAccount"),
    vpnLoginFeedback: $("vpnLoginFeedback"),
    vpnLoginBtn: $("vpnLoginBtn"),
    vpnRegisterBtn: $("vpnRegisterBtn"),
    vpnNodesRefreshBtn: $("vpnNodesRefreshBtn"),
    vpnLatencyBtn: $("vpnLatencyBtn"),
    vpnLogoutBtn: $("vpnLogoutBtn"),
    vpnSettingsBtn: $("vpnSettingsBtn"),
    vpnOfficialSiteBtn: $("vpnOfficialSiteBtn"),
    vpnSettingsModal: $("vpnSettingsModal"),
    vpnSettingAutoConnect: $("vpnSettingAutoConnect"),
    vpnSettingKeepConnected: $("vpnSettingKeepConnected"),
    vpnSettingLanShare: $("vpnSettingLanShare"),
    vpnSettingLanPort: $("vpnSettingLanPort"),
    vpnSettingRules: $("vpnSettingRules"),
    vpnSettingChainEnabled: $("vpnSettingChainEnabled"),
    vpnSettingChains: $("vpnSettingChains"),
    vpnSettingsError: $("vpnSettingsError"),
    vpnSaveSettingsBtn: $("vpnSaveSettingsBtn"),
    vpnActivityPage: $("vpnActivityPage"),
    vpnActivityRefreshBtn: $("vpnActivityRefreshBtn"),
    vpnActivitySearch: $("vpnActivitySearch"),
    vpnActivityCount: $("vpnActivityCount"),
    vpnActivityCloseAllBtn: $("vpnActivityCloseAllBtn"),
    vpnActivityMessage: $("vpnActivityMessage"),
    vpnActivityList: $("vpnActivityList"),
    vpnActivityEmpty: $("vpnActivityEmpty"),
    usagePage: $("usagePage"),
    sponsorPage: $("sponsorPage"),
    helpPage: $("helpPage"),
    helpDocsUrl: $("helpDocsUrl"),
    helpDocsFrame: $("helpDocsFrame"),
    reloadHelpDocsBtn: $("reloadHelpDocsBtn"),
    settingsPage: $("settingsPage"),
    catalogList: $("catalogList"),
    catalogEmpty: $("catalogEmpty"),
    modelSearch: $("modelSearch"),
    clearSearchBtn: $("clearSearchBtn"),
    goProvidersBtn: $("goProvidersBtn"),
    providerList: $("providerList"),
    systemProviderList: $("systemProviderList"),
    providersEmpty: $("providersEmpty"),
    providerStats: $("providerStats"),
    runtimeNotice: $("runtimeNotice"),
    addProviderBtn: $("addProviderBtn"),
    emptyAddBtn: $("emptyAddBtn"),
    languageSelect: $("languageSelect"),
    languageSaveHint: $("languageSaveHint"),
    appearanceControl: $("appearanceControl"),
    appearanceSaveHint: $("appearanceSaveHint"),
    autoStartToggle: $("autoStartToggle"),
    autoStartHint: $("autoStartHint"),
    systemVersionLabel: $("systemVersionLabel"),
    exportConfigBtn: $("exportConfigBtn"),
    importConfigBtn: $("importConfigBtn"),
    configImportInput: $("configImportInput"),
    environmentCheckBtn: $("environmentCheckBtn"),
    codexEnvText: $("codexEnvText"),
    workbuddyEnvText: $("workbuddyEnvText"),
    vpnCoreEnvText: $("vpnCoreEnvText"),
    codexEnvDot: $("codexEnvDot"),
    refreshUsageBtn: $("refreshUsageBtn"),
    refreshUsageText: $("refreshUsageText"),
    clearUsageBtn: $("clearUsageBtn"),
    clearUsageRecordsBtn: $("clearUsageRecordsBtn"),
    usageStartDate: $("usageStartDate"),
    usageEndDate: $("usageEndDate"),
    usageStartDisplay: $("usageStartDisplay"),
    usageEndDisplay: $("usageEndDisplay"),
    usageModelFilter: $("usageModelFilter"),
    clearUsageModelFilterBtn: $("clearUsageModelFilterBtn"),
    applyUsageRangeBtn: $("applyUsageRangeBtn"),
    usageRangeLabel: $("usageRangeLabel"),
    usageRequests: $("usageRequests"),
    usageRequestsDetail: $("usageRequestsDetail"),
    usageTotalTokens: $("usageTotalTokens"),
    usageInputTokens: $("usageInputTokens"),
    usageCachedTokens: $("usageCachedTokens"),
    usageOutputTokens: $("usageOutputTokens"),
    usageReasoningTokens: $("usageReasoningTokens"),
    usageRequestsChart: $("usageRequestsChart"),
    usageTokensChart: $("usageTokensChart"),
    usageRequestsChartTotal: $("usageRequestsChartTotal"),
    usageTokensChartTotal: $("usageTokensChartTotal"),
    usageModelsBody: $("usageModelsBody"),
    usageModelsEmpty: $("usageModelsEmpty"),
    usageRecentList: $("usageRecentList"),
    usageRecentEmpty: $("usageRecentEmpty"),
    usageRecentSection: $("usageRecentSection"),
    usagePagination: $("usagePagination"),
    usagePaginationInfo: $("usagePaginationInfo"),
    usagePrevPageBtn: $("usagePrevPageBtn"),
    usageNextPageBtn: $("usageNextPageBtn"),
    conversationModal: $("conversationModal"),
    conversationSubtitle: $("conversationSubtitle"),
    conversationMeta: $("conversationMeta"),
    conversationTruncated: $("conversationTruncated"),
    conversationRequestBody: $("conversationRequestBody"),
    conversationResponseBody: $("conversationResponseBody"),
    conversationResponseType: $("conversationResponseType"),

    providerModal: $("providerModal"),
    providerModalTitle: $("providerModalTitle"),
    providerName: $("providerName"),
    providerUrl: $("providerUrl"),
    providerUrlError: $("providerUrlError"),
    providerKey: $("providerKey"),
    toggleKeyBtn: $("toggleKeyBtn"),
    keyHelp: $("keyHelp"),
    clearKeyBtn: $("clearKeyBtn"),
    modalAddModelBtn: $("modalAddModelBtn"),
    modalModelList: $("modalModelList"),
    modalModelsEmpty: $("modalModelsEmpty"),
    deleteProviderBtn: $("deleteProviderBtn"),
    finishProviderBtn: $("finishProviderBtn"),

    modelModal: $("modelModal"),
    modelCheckModal: $("modelCheckModal"),
    modelCheckTitle: $("modelCheckTitle"),
    modelCheckSubtitle: $("modelCheckSubtitle"),
    modelCheckStatus: $("modelCheckStatus"),
    modelCheckStatusTitle: $("modelCheckStatusTitle"),
    modelCheckStatusDetail: $("modelCheckStatusDetail"),
    closeModelCheckBtn: $("closeModelCheckBtn"),
    modelModalTitle: $("modelModalTitle"),
    modelModalProvider: $("modelModalProvider"),
    modelPublicId: $("modelPublicId"),
    modelDisplayName: $("modelDisplayName"),
    modelContextWindow: $("modelContextWindow"),
    modelModality: $("modelModality"),
    modelTokenQuota: $("modelTokenQuota"),
    modelQuotaHelp: $("modelQuotaHelp"),
    resetQuotaBtn: $("resetQuotaBtn"),
    modelTestEndpoint: $("modelTestEndpoint"),
    sendTestBtn: $("sendTestBtn"),
    testRequestCode: $("testRequestCode"),
    testRequestSent: $("testRequestSent"),
    testResponseMeta: $("testResponseMeta"),
    testResponseBody: $("testResponseBody"),
    testResultBanner: $("testResultBanner"),
    modelSaveHint: $("modelSaveHint"),
    saveModelBtn: $("saveModelBtn"),
    deleteModelBtn: $("deleteModelBtn"),

    autoDispatchModal: $("autoDispatchModal"),
    autoTargetSelect: $("autoTargetSelect"),
    addAutoRouteBtn: $("addAutoRouteBtn"),
    autoRouteList: $("autoRouteList"),
    autoRouteEmpty: $("autoRouteEmpty"),
    saveAutoDispatchBtn: $("saveAutoDispatchBtn"),
    toast: $("toast"),
  };

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function clientId(prefix) {
    ephemeralCounter += 1;
    return `${prefix}-${Date.now()}-${ephemeralCounter}`;
  }

  function deepClone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function localDateValue(value) {
    const date = value instanceof Date ? value : new Date(value);
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
  }

  const TEXT_PATTERNS = {
    en: [
      [/^([\d,]+) 次成功 · ([\d,]+) 次失败$/, "$1 successful · $2 failed"],
      [/^(\d+) 个已启用 · (\d+) 个已停用 · (\d+) 个待测试$/, "$1 enabled · $2 disabled · $3 untested"],
      [/^其中缓存 ([\d,]+)$/, "Cached $1"],
      [/^其中推理 ([\d,]+)$/, "Reasoning $1"],
      [/^剩余 ([\d,]+) \/ ([\d,]+) Token$/, "$1 remaining / $2 tokens"],
      [/^余 ([\d,]+) tokens$/, "$1 tokens left"],
      [/^余 ([\d,]+)$/, "Remaining $1"],
      [/^([\d,]+) 次$/, "$1 requests"],
      [/^(\d+) 个服务商 · (\d+) 个模型$/, "$1 providers · $2 models"],
      [/^(\d+) 个模型，(\d+) 个已通过测试$/, "$1 models, $2 passed"],
      [/^(\d+) 个候选模型 · (\d+) 个当前有额度$/, "$1 candidate models · $2 with quota"],
      [/^(\d+) 个候选模型 · (\d+) 个当前有额度 · 按顺序自动切换$/, "$1 candidate models · $2 with quota · Automatic fallback"],
      [/^其他模型中没有匹配“(.+)”的结果$/, "No other models match “$1”"],
      [/^(\d{4}-\d{2}-\d{2}) 至 (\d{4}-\d{2}-\d{2})$/, "$1 to $2"],
      [/^入 ([\d,]+)$/, "In $1"],
      [/^出 ([\d,]+)$/, "Out $1"],
      [/^总 ([\d,]+)$/, "Total $1"],
      [/^输入 ([\d,]+)$/, "Input $1"],
      [/^输出 ([\d,]+)$/, "Output $1"],
      [/^总计 ([\d,]+) Token$/, "Total $1 tokens"],
      [/^已清空 ([\d,]+) 条统计记录$/, "Cleared $1 usage records"],
      [/^测试通过 · (.+)$/, "Passed · $1"],
      [/^测试通过 (.+)，可以保存此模型$/, "Passed $1. This model can now be saved"],
      [/^测试失败：(.+)$/, "Test failed: $1"],
      [/^模型标识重复：(.+)$/, "Duplicate model ID: $1"],
      [/^配置已保存，但启动 Codex 失败：(.+)$/, "Configuration saved, but Codex failed to start: $1"],
      [/^Codex 已退出，但自动启动失败：(.+)$/, "Codex exited, but failed to start automatically: $1"],
    ],
    "zh-TW": [
      [/^([\d,]+) 次成功 · ([\d,]+) 次失败$/, "$1 次成功 · $2 次失敗"],
      [/^(\d+) 个已启用 · (\d+) 个已停用 · (\d+) 个待测试$/, "$1 個已啟用 · $2 個已停用 · $3 個待測試"],
      [/^其中缓存 ([\d,]+)$/, "其中快取 $1"],
      [/^其中推理 ([\d,]+)$/, "其中推理 $1"],
      [/^剩余 ([\d,]+) \/ ([\d,]+) Token$/, "剩餘 $1 / $2 Token"],
      [/^余 ([\d,]+) tokens$/, "剩餘 $1 tokens"],
      [/^余 ([\d,]+)$/, "剩餘 $1"],
      [/^([\d,]+) 次$/, "$1 次"],
      [/^(\d+) 个服务商 · (\d+) 个模型$/, "$1 個服務商 · $2 個模型"],
      [/^(\d+) 个模型，(\d+) 个已通过测试$/, "$1 個模型，$2 個已通過測試"],
      [/^(\d+) 个候选模型 · (\d+) 个当前有额度$/, "$1 個候選模型 · $2 個目前有額度"],
      [/^(\d+) 个候选模型 · (\d+) 个当前有额度 · 按顺序自动切换$/, "$1 個候選模型 · $2 個目前有額度 · 依序自動切換"],
      [/^其他模型中没有匹配“(.+)”的结果$/, "其他模型中沒有符合「$1」的結果"],
      [/^(\d{4}-\d{2}-\d{2}) 至 (\d{4}-\d{2}-\d{2})$/, "$1 至 $2"],
      [/^入 ([\d,]+)$/, "入 $1"],
      [/^出 ([\d,]+)$/, "出 $1"],
      [/^总 ([\d,]+)$/, "總 $1"],
      [/^输入 ([\d,]+)$/, "輸入 $1"],
      [/^输出 ([\d,]+)$/, "輸出 $1"],
      [/^总计 ([\d,]+) Token$/, "總計 $1 Token"],
      [/^已清空 ([\d,]+) 条统计记录$/, "已清除 $1 筆統計記錄"],
      [/^测试通过 · (.+)$/, "測試通過 · $1"],
      [/^测试失败：(.+)$/, "測試失敗：$1"],
      [/^模型标识重复：(.+)$/, "模型識別碼重複：$1"],
      [/^配置已保存，但启动 Codex 失败：(.+)$/, "設定已儲存，但啟動 Codex 失敗：$1"],
      [/^Codex 已退出，但自动启动失败：(.+)$/, "Codex 已結束，但自動啟動失敗：$1"],
    ],
    ja: [
      [/^([\d,]+) 次成功 · ([\d,]+) 次失败$/, "$1 件成功 · $2 件失敗"],
      [/^(\d+) 个已启用 · (\d+) 个已停用 · (\d+) 个待测试$/, "有効 $1 件 · 無効 $2 件 · テスト待ち $3 件"],
      [/^其中缓存 ([\d,]+)$/, "うちキャッシュ $1"],
      [/^其中推理 ([\d,]+)$/, "うち推論 $1"],
      [/^剩余 ([\d,]+) \/ ([\d,]+) Token$/, "残り $1 / $2 Token"],
      [/^余 ([\d,]+) tokens$/, "残り $1 tokens"],
      [/^余 ([\d,]+)$/, "残り $1"],
      [/^([\d,]+) 次$/, "$1 回"],
      [/^(\d+) 个服务商 · (\d+) 个模型$/, "$1 プロバイダー · $2 モデル"],
      [/^(\d+) 个模型，(\d+) 个已通过测试$/, "$1 モデル、$2 件がテスト合格"],
      [/^(\d+) 个候选模型 · (\d+) 个当前有额度$/, "候補モデル $1 件 · 利用可能 $2 件"],
      [/^(\d+) 个候选模型 · (\d+) 个当前有额度 · 按顺序自动切换$/, "候補モデル $1 件 · 利用可能 $2 件 · 順番に自動切替"],
      [/^其他模型中没有匹配“(.+)”的结果$/, "他のモデルに「$1」と一致するものはありません"],
      [/^(\d{4}-\d{2}-\d{2}) 至 (\d{4}-\d{2}-\d{2})$/, "$1 ～ $2"],
      [/^入 ([\d,]+)$/, "入力 $1"],
      [/^出 ([\d,]+)$/, "出力 $1"],
      [/^总 ([\d,]+)$/, "合計 $1"],
      [/^输入 ([\d,]+)$/, "入力 $1"],
      [/^输出 ([\d,]+)$/, "出力 $1"],
      [/^总计 ([\d,]+) Token$/, "合計 $1 Token"],
      [/^已清空 ([\d,]+) 条统计记录$/, "$1 件の統計記録をクリアしました"],
      [/^测试通过 · (.+)$/, "テスト合格 · $1"],
      [/^测试失败：(.+)$/, "テスト失敗：$1"],
      [/^模型标识重复：(.+)$/, "モデル ID が重複しています：$1"],
      [/^配置已保存，但启动 Codex 失败：(.+)$/, "設定は保存されましたが、Codex の起動に失敗しました：$1"],
      [/^Codex 已退出，但自动启动失败：(.+)$/, "Codex は終了しましたが、自動起動に失敗しました：$1"],
    ],
  };

  function localeTag() {
    return LOCALE_TAGS[ui.language] || "zh-CN";
  }

  function translatedText(source) {
    if (ui.language === "zh-CN") return source;
    const dictionary = I18N_BY_LANGUAGE[ui.language] || {};
    if (Object.prototype.hasOwnProperty.call(dictionary, source)) {
      return dictionary[source];
    }
    for (const [pattern, replacement] of TEXT_PATTERNS[ui.language] || []) {
      if (pattern.test(source)) return source.replace(pattern, replacement);
    }
    return source;
  }

  function tr(source) {
    return translatedText(String(source == null ? "" : source));
  }

  function tf(template, values = {}) {
    return tr(template).replace(/\{([A-Za-z0-9_]+)\}/g, (match, key) =>
      Object.prototype.hasOwnProperty.call(values, key) ? String(values[key]) : match
    );
  }

  function applyTranslationAttributes() {
    document.querySelectorAll("[placeholder], [title], [aria-label]").forEach((element) => {
      if (element.closest("[data-no-translate]")) return;
      const cache = originalAttributes.get(element) || {};
      ["placeholder", "title", "aria-label"].forEach((name) => {
        const current = element.getAttribute(name);
        if (current == null || !current.trim()) return;
        const previous = cache[name];
        const source = previous && current === previous.rendered
          ? previous.source
          : current;
        const rendered = tr(source.trim());
        if (rendered !== current) element.setAttribute(name, rendered);
        cache[name] = { source, rendered };
      });
      originalAttributes.set(element, cache);
    });
  }

  function applyLanguageToDom() {
    const htmlLanguage = ui.language === "en" ? "en" : ui.language;
    document.documentElement.lang = htmlLanguage;
    numberFormatter = new Intl.NumberFormat(localeTag());
    const walker = document.createTreeWalker(
      document.body,
      NodeFilter.SHOW_TEXT
    );
    let node = walker.nextNode();
    while (node) {
      const parent = node.parentElement;
      const current = node.nodeValue;
      const previous = originalTextNodes.get(node);
      const raw = previous && current === previous.rendered
        ? previous.source
        : current;
      const key = String(raw || "").trim();
      const skipped = !parent || Boolean(
        parent.closest(
          "script, style, code, pre, textarea, svg, [data-no-translate]"
        )
      );
      if (!skipped && key) {
        const leading = raw.match(/^\s*/)[0];
        const trailing = raw.match(/\s*$/)[0];
        const rendered = leading + tr(key) + trailing;
        node.nodeValue = rendered;
        originalTextNodes.set(node, { source: raw, rendered });
      } else {
        originalTextNodes.set(node, { source: current, rendered: current });
      }
      node = walker.nextNode();
    }
    applyTranslationAttributes();
    els.languageSelect.value = ui.language;
    els.languageSaveHint.textContent = tf("当前语言：{language}", {
      language: LANGUAGE_NAMES[ui.language] || "简体中文",
    });
    els.systemVersionLabel.textContent = ui.appVersion
      ? `v${ui.appVersion}`
      : "—";
  }

  function resolveAppearance() {
    if (!["light", "dark", "system"].includes(ui.appearance)) {
      ui.appearance = "system";
    }
    const prefersDark = Boolean(
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches
    );
    return ui.appearance === "system"
      ? prefersDark
        ? "dark"
        : "light"
      : ui.appearance;
  }

  function applyAppearanceToDom() {
    ui.resolvedAppearance = resolveAppearance();
    document.documentElement.dataset.appearance = ui.appearance;
    document.documentElement.dataset.theme = ui.resolvedAppearance;
    document.documentElement.style.colorScheme = ui.resolvedAppearance;
    els.appearanceControl
      .querySelectorAll("[data-appearance]")
      .forEach((button) => {
        const active = button.dataset.appearance === ui.appearance;
        button.classList.toggle("active", active);
        button.setAttribute("aria-pressed", active ? "true" : "false");
        button.disabled = ui.appearanceSaving;
      });
    const labels = {
      light: "浅色",
      dark: "深色",
      system: "跟随系统",
    };
    els.appearanceSaveHint.textContent = tf("当前外观：{appearance}", {
      appearance: tr(labels[ui.appearance] || "跟随系统"),
    });
  }

  function dateDaysAgo(days) {
    const value = new Date();
    value.setDate(value.getDate() - Math.max(0, days - 1));
    return localDateValue(value);
  }

  function formatUsageDateDisplay(value) {
    if (!value) return tr("选择日期");
    return String(value).replaceAll("-", "/");
  }

  function syncUsageDateDisplays() {
    els.usageStartDisplay.textContent = formatUsageDateDisplay(
      els.usageStartDate.value
    );
    els.usageEndDisplay.textContent = formatUsageDateDisplay(
      els.usageEndDate.value
    );
  }

  function formatInteger(value) {
    return numberFormatter.format(Math.max(0, Number(value) || 0));
  }

  function formatCompactNumber(value) {
    const number = Math.max(0, Number(value) || 0);
    if (number >= 1_000_000_000) {
      return `${(number / 1_000_000_000).toFixed(number >= 10_000_000_000 ? 0 : 1)}B`;
    }
    if (number >= 1_000_000) {
      return `${(number / 1_000_000).toFixed(number >= 10_000_000 ? 0 : 1)}M`;
    }
    if (number >= 1_000) {
      return `${(number / 1_000).toFixed(number >= 10_000 ? 0 : 1)}K`;
    }
    return String(Math.round(number));
  }

  function formatDateTime(value) {
    if (!value) return "—";
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return String(value);
    return parsed.toLocaleString(localeTag(), {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  }

  function usageOutcome(outcome) {
    const labels = {
      completed: "成功",
      usage_missing: "无 usage",
      upstream_quota_exhausted: "上游无额度",
      upstream_error: "上游失败",
      connection_error: "连接失败",
      client_disconnected: "客户端中断",
    };
    return tr(labels[outcome] || outcome || "未知");
  }

  function hostOf(url) {
    try {
      return new URL(url).host || url;
    } catch (_error) {
      return url || tr("尚未填写 URL");
    }
  }

  function initialOf(name) {
    const clean = String(name || "").trim();
    return clean ? Array.from(clean)[0].toUpperCase() : "＋";
  }

  function defaultVerification(message = "尚未测试") {
    return {
      status: "unverified",
      tested_at: null,
      latency_ms: null,
      message,
    };
  }

  function normalizeVerification(verification) {
    const source = verification || {};
    return {
      status: source.status || "unverified",
      tested_at: source.tested_at || null,
      latency_ms: source.latency_ms ?? null,
      message: source.message || "尚未测试",
    };
  }

  function modelDraft(model) {
    return {
      _cid: model._cid || clientId("m"),
      id: String(model.id || ""),
      display_name: String(model.display_name || ""),
      context_window: Number(model.context_window || 128000),
      modality:
        model.modality || (model.supports_images ? "text_image" : "text"),
      enabled: Boolean(model.enabled),
      token_quota:
        model.token_quota == null || model.token_quota === ""
          ? ""
          : String(model.token_quota),
      quota_used_tokens: Number(model.quota_used_tokens || 0),
      quota_remaining_tokens:
        model.quota_remaining_tokens == null
          ? null
          : Number(model.quota_remaining_tokens),
      quota_exhausted: Boolean(model.quota_exhausted),
      quota_status: model.quota_status || "unlimited",
      quota_blocked_reason: model.quota_blocked_reason || "",
      auto_disabled: Boolean(model.auto_disabled),
      auto_disabled_reason: model.auto_disabled_reason || "",
      reset_quota: false,
      verification: normalizeVerification(model.verification),
      verification_token: model.verification_token || "",
    };
  }

  function providerDraft(provider) {
    return {
      _cid: provider._cid || provider.id || clientId("p"),
      id: provider.id || null,
      kind: provider.kind || "responses",
      read_only: Boolean(provider.read_only),
      name: provider.name || "",
      base_url: provider.base_url || "",
      api_key: "",
      clear_key: false,
      has_key: Boolean(provider.has_key),
      key_hint: provider.key_hint || "",
      models: Array.isArray(provider.models) ? provider.models.map(modelDraft) : [],
    };
  }

  function cloneProvider(provider) {
    return {
      ...provider,
      models: provider.models.map((model) => ({
        ...model,
        verification: { ...model.verification },
      })),
    };
  }

  function adoptState(publicState, options = {}) {
    ui.draft = {
      active_model: publicState.active_model || null,
      providers: (publicState.providers || []).map(providerDraft),
      auto_dispatch: Array.isArray(publicState.auto_dispatch)
        ? publicState.auto_dispatch.map((item) => ({
            provider_id: String(item.provider_id || ""),
            model_id: String(item.model_id || ""),
          }))
        : [],
    };
    ui.meta = publicState.meta || {};
    ui.runtime = publicState.runtime || {};
    ui.dirty = Boolean(options.dirty);
    ui.needsApply = Boolean(options.needsApply ?? ui.runtime.migration_pending);
  }

  function allModels() {
    return ui.draft.providers.flatMap((provider) =>
      provider.models.map((model) => ({ provider, model }))
    );
  }

  function isVerified(model) {
    return model.verification && model.verification.status === "passed";
  }

  function quotaExhausted(model) {
    return Boolean(
      model.quota_exhausted ||
      model.quota_status === "exhausted" ||
      model.quota_status === "blocked"
    );
  }

  function quotaLabel(model, compact = false) {
    if (model.quota_status === "blocked") {
      return tr("上游无额度");
    }
    if (
      model.quota_exhausted ||
      model.quota_status === "exhausted" ||
      Number(model.quota_remaining_tokens) === 0 && model.token_quota !== ""
    ) {
      return tr("无额度");
    }
    if (model.token_quota === "" || model.token_quota == null) {
      return tr("不限额度");
    }
    if (compact) {
      return tf("余 {remaining} tokens", {
        remaining: formatInteger(model.quota_remaining_tokens),
      });
    }
    return tf("剩余 {remaining} / {total} Token", {
      remaining: formatInteger(model.quota_remaining_tokens),
      total: formatInteger(model.token_quota),
    });
  }

  function autoRoutesResolved() {
    const routes = Array.isArray(ui.draft.auto_dispatch) ? ui.draft.auto_dispatch : [];
    return routes
      .map((route) => {
        const provider = ui.draft.providers.find((item) => item.id === route.provider_id);
        const model = provider && provider.models.find((item) => item.id === route.model_id);
        return provider && model ? { provider, model, route } : null;
      })
      .filter(Boolean);
  }

  function autoEligibleRoutes() {
    return autoRoutesResolved().filter(
      ({ model }) => model.enabled && isVerified(model)
    );
  }

  function autoDispatchAvailable() {
    return autoEligibleRoutes().length > 0;
  }

  function preferredFallbackActive(excludeCid = null) {
    if (autoDispatchAvailable()) return AUTO_DISPATCH_ID;
    const next = allModels().find(
      ({ model }) =>
        model._cid !== excludeCid && model.enabled && isVerified(model)
    );
    return next ? next.model.id : null;
  }

  function markChanged() {
    ui.dirty = true;
    ui.needsApply = true;
    ui.autoSaveError = "";
    autoSaveRevision += 1;
    const revision = autoSaveRevision;
    renderTopStatus();
    autoSaveChain = autoSaveChain.then(() => performAutoSave(revision));
  }

  async function performAutoSave(revision) {
    if (!ui.draft || revision !== autoSaveRevision) return;
    ui.autoSaving = true;
    ui.autoSaveError = "";
    renderTopStatus();
    try {
      const response = await api("/api/state", "PUT", {
        state: payloadFromDraft(),
      });
      if (revision !== autoSaveRevision) return;
      adoptState(response.state, {
        dirty: false,
        needsApply: ui.needsApply,
      });
      ui.autoSaving = false;
      renderAll();
    } catch (error) {
      if (revision !== autoSaveRevision) return;
      ui.autoSaving = false;
      ui.autoSaveError = error.message || tr("自动保存失败");
      renderTopStatus();
      toast(ui.autoSaveError || "自动保存失败", "error");
    } finally {
      if (revision === autoSaveRevision) {
        ui.autoSaving = false;
        renderTopStatus();
      }
    }
  }

  function toast(message, kind = "success") {
    window.clearTimeout(toastTimer);
    els.toast.textContent = tr(message);
    els.toast.classList.toggle("error", kind === "error");
    els.toast.hidden = false;
    toastTimer = window.setTimeout(() => {
      els.toast.hidden = true;
    }, kind === "error" ? 6200 : 3600);
  }

  async function copyToClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const helper = document.createElement("textarea");
    helper.value = text;
    helper.setAttribute("readonly", "");
    helper.className = "clipboard-helper";
    document.body.appendChild(helper);
    helper.select();
    const copied = document.execCommand("copy");
    helper.remove();
    if (!copied) throw new Error("copy failed");
  }

  function reloadHelpDocsPreview() {
    const url = (els.helpDocsUrl.textContent || "").trim();
    if (!url || !els.helpDocsFrame) return;
    els.helpDocsFrame.removeAttribute("src");
    window.requestAnimationFrame(() => {
      els.helpDocsFrame.setAttribute("src", url);
    });
  }

  function renderTopStatus() {
    els.saveState.className = "save-state";
    if (ui.busy) {
      els.saveState.textContent = tr("正在处理…");
    } else if (ui.autoSaveError) {
      els.saveState.textContent = tr("自动保存失败");
      els.saveState.classList.add("failed");
    } else if (ui.autoSaving || ui.dirty) {
      els.saveState.textContent = tr("正在自动保存…");
      els.saveState.classList.add("pending");
    } else if (ui.runtime.migration_pending) {
      els.saveState.textContent = tr("待切换为 Span Relay 入口");
      els.saveState.classList.add("pending");
    } else if (ui.needsApply) {
      els.saveState.textContent = tr("已自动保存，待应用");
      els.saveState.classList.add("pending");
    } else if (ui.runtime.imported || ui.meta.imported) {
      els.saveState.textContent = tr("已导入当前配置");
      els.saveState.classList.add("imported");
    } else if (ui.meta.applied_at) {
      els.saveState.textContent = tr("已应用到 Codex");
      els.saveState.classList.add("applied");
    } else {
      els.saveState.textContent = tr("尚未应用");
    }
    els.applyBtn.disabled = ui.busy;
    els.restoreBtn.disabled = ui.busy || !ui.runtime.backup_available;
  }

  function statusLabel(model) {
    if (model.verification.status === "passed") return { kind: "passed", text: tr("测试通过") };
    if (model.verification.status === "pending") return { kind: "pending", text: tr("待开启检测") };
    if (model.verification.status === "no_quota") return { kind: "failed", text: tr("额度用完") };
    if (model.verification.status === "failed") return { kind: "failed", text: tr("测试失败") };
    return { kind: "unverified", text: tr("待测试") };
  }

  function modalityLabel(model) {
    return tr(model.modality === "text_image" ? "图文" : "纯文本");
  }

  function workbuddyChecking() {
    return ui.environmentChecking || !ui.codexEnvironment;
  }

  function workbuddyEnvironment() {
    return (ui.codexEnvironment && ui.codexEnvironment.workbuddy) || {};
  }

  function workbuddyReady() {
    const workbuddy = workbuddyEnvironment();
    return Boolean(workbuddy.installed && workbuddy.logged_in);
  }

  function workbuddyUnavailableMessage() {
    if (workbuddyChecking()) return tr("正在检测 WorkBuddy…");
    const workbuddy = workbuddyEnvironment();
    if (workbuddy.installed && !workbuddy.logged_in) {
      return tr("WorkBuddy 未登录");
    }
    return tr("未找到 WorkBuddy 相关环境");
  }

  function renderProvidersPage() {
    const providers = ui.draft.providers;
    const workbuddyAvailable = workbuddyReady();
    const workbuddyCheckingNow = workbuddyChecking();
    const workbuddyKnown = Boolean(
      ui.codexEnvironment && ui.codexEnvironment.workbuddy
    );
    const workbuddyProviders = providers.filter(
      (provider) => provider.kind === "workbuddy"
    );
    const customProviders = providers.filter(
      (provider) => provider.kind !== "workbuddy"
    );
    const workbuddySyncDisabled =
      !workbuddyAvailable || workbuddyCheckingNow;
    const workbuddySyncButton = `
      <button class="row-action" type="button" data-action="sync-workbuddy"
        ${workbuddySyncDisabled ? "disabled" : ""}
        title="${esc(
          workbuddySyncDisabled
            ? workbuddyUnavailableMessage()
            : tr("同步 WorkBuddy")
        )}">${tr("同步 WorkBuddy")}</button>`;
    const customModelCount = customProviders.reduce(
      (total, provider) => total + provider.models.length,
      0
    );
    els.providerStats.textContent = customProviders.length
      ? tf("{providers} 个服务商 · {models} 个模型", {
          providers: customProviders.length,
          models: customModelCount,
        })
      : tr("尚未配置第三方服务商");
    const workbuddyRows = workbuddyProviders.length
      ? workbuddyProviders
          .map((provider) => {
            const verified = provider.models.filter(isVerified).length;
            const unavailable =
              workbuddyKnown && !workbuddyAvailable;
            return `
              <div class="provider-setting-row${
                unavailable ? " unavailable" : ""
              }" data-provider-cid="${esc(provider._cid)}">
                <span class="provider-icon has-logo">
                  <img src="/static/workbuddy-logo.png?v=0.18.14" alt="">
                </span>
                <div class="provider-setting-copy">
                  <strong>${esc(provider.name || "WorkBuddy")}</strong>
                  <small>${esc(tf("{url} · {models} 个模型，{verified} 个已通过测试", {
                    url: unavailable
                      ? workbuddyUnavailableMessage()
                      : tr("由 WorkBuddy 客户端自动同步"),
                    models: provider.models.length,
                    verified,
                  }))}</small>
                </div>
                ${
                  unavailable
                    ? `<span class="status-pill failed">${tr("不可用")}</span>`
                    : `<span class="status-pill passed">${tr("自动同步")}</span>`
                }
                ${workbuddySyncButton}
              </div>`;
          })
          .join("")
      : `
        <div class="provider-setting-row workbuddy-setting-row${
          workbuddyAvailable ? "" : " unavailable"
        }">
          <span class="provider-icon has-logo">
            <img src="/static/workbuddy-logo.png?v=0.18.14" alt="">
          </span>
          <div class="provider-setting-copy">
            <strong>WorkBuddy</strong>
            <small>${
              workbuddyCheckingNow
                ? tr("正在检测 WorkBuddy…")
                : workbuddyAvailable
                  ? tr("已检测到 WorkBuddy，点击“同步 WorkBuddy”导入模型")
                  : tr("未找到 WorkBuddy 相关环境")
            }</small>
          </div>
          <span class="status-pill ${
            workbuddyAvailable ? "passed" : "failed"
          }">${tr(workbuddyAvailable ? "可同步" : "不可用")}</span>
          ${workbuddySyncButton}
        </div>`;
    const providerRows = customProviders
      .map((provider) => {
        const verified = provider.models.filter(isVerified).length;
        return `
          <div class="provider-setting-row" data-provider-cid="${esc(provider._cid)}">
            <span class="provider-icon">${esc(initialOf(provider.name))}</span>
            <div class="provider-setting-copy">
              <strong>${esc(provider.name || tr("未命名服务商"))}</strong>
              <small>${esc(tf("{url} · {models} 个模型，{verified} 个已通过测试", {
                url: provider.base_url || tr("尚未填写 URL"),
                models: provider.models.length,
                verified,
              }))}</small>
            </div>
            <button class="row-action" type="button" data-action="edit-provider">${tr("配置")}</button>
          </div>`;
      })
      .join("");
    els.systemProviderList.innerHTML = workbuddyRows;
    els.providersEmpty.hidden = customProviders.length !== 0;
    els.providerList.innerHTML = providerRows;
    els.runtimeNotice.hidden = !(
      ui.runtime.migration_pending ||
      (ui.runtime.imported && ui.meta.imported)
    );
  }

  function filteredModels() {
    const keyword = ui.search.trim().toLowerCase();
    return allModels().filter(({ provider, model }) => {
      if (ui.filter === "enabled" && !(model.enabled && isVerified(model))) return false;
      if (ui.filter === "disabled" && !(!model.enabled && isVerified(model))) return false;
      if (ui.filter === "unverified" && isVerified(model)) return false;
      return matchesSearch(provider, model, keyword);
    });
  }

  function matchesSearch(provider, model, keyword) {
    if (!keyword) return true;
    const haystack = [
      model.display_name || "",
      model.id || "",
      provider.name || "",
      modalityLabel(model),
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(keyword);
  }

  function modelRowHtml(provider, model) {
    const verified = isVerified(model);
    const status = statusLabel(model);
    const enabled = Boolean(model.enabled && verified);
    const usable = enabled && verified;
    const exhausted = quotaExhausted(model);
    const workbuddyCheckingNow =
      provider.kind === "workbuddy" && workbuddyChecking();
    const workbuddyUnavailable =
      provider.kind === "workbuddy" &&
      Boolean(ui.codexEnvironment && ui.codexEnvironment.workbuddy) &&
      !workbuddyReady();
    const workbuddyBlocked =
      workbuddyCheckingNow || workbuddyUnavailable;
    const quotaStatus = model.quota_status === "available"
      ? "available"
      : model.quota_status === "blocked"
        ? "blocked"
        : exhausted
          ? "exhausted"
          : "unlimited";
    return `
      <div class="model-setting-row${
        enabled && !exhausted && !workbuddyBlocked ? "" : " disabled"
      }"
        data-provider-cid="${esc(provider._cid)}" data-model-cid="${esc(model._cid)}">
        <label class="switch" title="${tr(model.auto_disabled ? "模型已自动关闭，请重置额度后重新开启检测" : "启用或停用模型")}">
          <input type="checkbox" data-action="toggle-enabled" ${enabled ? "checked" : ""}
            ${model.auto_disabled || workbuddyBlocked ? "disabled" : ""}>
          <span class="switch-track"></span>
        </label>
        <div class="model-setting-copy">
          <strong>${esc(model.display_name || model.id || tr("未命名模型"))}</strong>
          <small><code>${esc(model.id || tr("待填写"))}</code> · ${esc(modalityLabel(model))} · ${esc(provider.name)}</small>
        </div>
        <div class="row-badges">
          ${
            workbuddyBlocked
              ? `<span class="status-pill ${
                  workbuddyUnavailable ? "failed" : "pending"
                }" title="${esc(workbuddyUnavailableMessage())}">${tr(
                  workbuddyUnavailable ? "WorkBuddy 不可用" : "正在检测 WorkBuddy…"
                )}</span>`
              : ""
          }
          <span class="status-pill ${status.kind}">${status.text}</span>
          <span class="quota-pill ${quotaStatus}" title="${esc(model.quota_blocked_reason || "")}">${esc(quotaLabel(model, true))}</span>
          <label class="default-choice">
            <input type="radio" name="default-model" data-action="set-default"
              ${ui.draft.active_model === model.id && usable ? "checked" : ""}
              ${usable && !exhausted && !workbuddyBlocked ? "" : "disabled"}>
            ${tr("默认")}
          </label>
        </div>
        ${
          provider.read_only
            ? `<span class="status-pill passed">${tr("自动同步")}</span>`
            : `<button class="row-action" type="button" data-action="edit-model">${tr("编辑")}</button>`
        }
      </div>`;
  }

  function renderModelsPage() {
    const all = allModels();
    const keyword = ui.search.trim();
    const autoRoutes = autoEligibleRoutes();
    const autoMatchesFilter = ["all", "enabled"].includes(ui.filter);
    const autoSearchText = `${AUTO_PROVIDER_NAME} ${tr(AUTO_PROVIDER_NAME)} ${AUTO_MODEL_NAME} ${tr(AUTO_MODEL_NAME)} ${ui.draft.auto_dispatch
      .map((route) => `${route.provider_id} ${route.model_id}`)
      .join(" ")}`.toLowerCase();
    const autoVisible =
      autoMatchesFilter && (!keyword || autoSearchText.includes(keyword.toLowerCase()));
    const autoModality =
      tr(autoRoutes.some(({ model }) => model.modality === "text_image") ? "图文" : "纯文本");
    const usableCount = autoRoutes.filter(({ model }) => !quotaExhausted(model)).length;
    const autoHtml = autoVisible
      ? `
        <div class="catalog-group-label">
          <strong>${tr(AUTO_PROVIDER_NAME)}</strong>
        </div>
        <div class="model-setting-row auto-dispatch-row">
          <span class="provider-icon auto-dispatch-logo">
            <img src="/static/logo.png?v=0.18.14" alt="Span Relay">
          </span>
          <div class="model-setting-copy">
            <strong>${tr(AUTO_MODEL_NAME)}</strong>
            <small>${esc(tf("{modality} · {routes} 个候选模型 · {usable} 个当前有额度 · 按顺序自动切换", {
              modality: autoModality,
              routes: autoRoutes.length,
              usable: usableCount,
            }))}</small>
          </div>
          <div class="row-badges">
            <span class="quota-pill ${autoRoutes.length ? "available" : "exhausted"}">${tr(autoRoutes.length ? "自动调度" : "未添加模型")}</span>
            <label class="default-choice">
              <input type="radio" name="default-model" data-action="set-default-auto"
                ${ui.draft.active_model === AUTO_DISPATCH_ID && autoDispatchAvailable() ? "checked" : ""}
                ${autoDispatchAvailable() ? "" : "disabled"}>
              ${tr("默认")}
            </label>
          </div>
          <button class="row-action" type="button" data-action="edit-auto">${tr("配置调度")}</button>
        </div>`
      : "";
    if (!all.length) {
      els.catalogList.innerHTML = autoHtml;
      els.catalogEmpty.hidden = Boolean(autoHtml);
      applyLanguageToDom();
      return;
    }
    els.catalogEmpty.hidden = true;
    const wanted = new Set(filteredModels().map(({ model }) => model._cid));
    if (!wanted.size) {
      els.catalogList.innerHTML =
        autoHtml +
        (keyword
          ? `<div class="inline-empty">${esc(tf("其他模型中没有匹配“{keyword}”的结果", { keyword }))}</div>`
          : `<div class="inline-empty">${esc(tr("当前筛选下没有其他模型"))}</div>`);
      applyLanguageToDom();
      return;
    }
    els.catalogList.innerHTML =
      autoHtml +
      ui.draft.providers
        .map((provider) => {
        const rows = provider.models
          .filter((model) => wanted.has(model._cid))
          .map((model) => modelRowHtml(provider, model))
          .join("");
        if (!rows) return "";
        return `
          <div class="catalog-group-label">
            <strong>${esc(provider.name)}</strong>
            <span>${esc(hostOf(provider.base_url))}</span>
          </div>
          ${rows}`;
        })
        .join("");
    applyLanguageToDom();
  }

  function niceChartMaximum(value, minimum) {
    const target = Math.max(minimum, Number(value) || 0);
    const exponent = Math.floor(Math.log10(target || 1));
    const magnitude = 10 ** exponent;
    const normalized = target / magnitude;
    const fraction = [1, 2, 4, 5, 10].find((item) => normalized <= item) || 10;
    return Math.max(minimum, fraction * magnitude);
  }

  function usageBarChartSvg(daily, valueKey, barClass, unit, axisFormatter) {
    const width = 640;
    const height = 235;
    const left = 48;
    const right = 12;
    const top = 18;
    const bottom = 35;
    const plotWidth = width - left - right;
    const plotHeight = height - top - bottom;
    const values = daily.map((item) => Number(item[valueKey]) || 0);
    const maximum = Math.max(0, ...values);
    const axisMaximum = niceChartMaximum(maximum, valueKey === "requests" ? 4 : 1);
    const y = (value) => top + plotHeight - (value / axisMaximum) * plotHeight;
    const parts = [
      `<svg class="usage-chart-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" aria-hidden="true">`,
    ];
    for (const ratio of [0, 0.5, 1]) {
      const value = axisMaximum * ratio;
      const lineY = y(value);
      const lineClass = ratio === 0 ? "usage-chart-baseline" : "usage-chart-gridline";
      parts.push(
        `<line class="${lineClass}" x1="${left}" y1="${lineY}" x2="${width - right}" y2="${lineY}"></line>`,
        `<text class="usage-chart-label" x="${left - 7}" y="${lineY + 3}" text-anchor="end">${esc(axisFormatter(value))}</text>`
      );
    }
    const slot = plotWidth / Math.max(1, daily.length);
    const barWidth = Math.max(1, Math.min(26, slot * 0.62));
    daily.forEach((item, index) => {
      const value = Number(item[valueKey]) || 0;
      if (value <= 0) return;
      const barHeight = Math.max(1.5, (value / axisMaximum) * plotHeight);
      const x = left + slot * index + (slot - barWidth) / 2;
      const barY = top + plotHeight - barHeight;
      parts.push(
        `<rect class="usage-chart-bar ${barClass}" x="${x.toFixed(2)}" y="${barY.toFixed(2)}" width="${barWidth.toFixed(2)}" height="${barHeight.toFixed(2)}" rx="${Math.min(3, barWidth / 3).toFixed(2)}" data-chart-date="${esc(item.date)}" data-chart-value="${esc(formatInteger(value))}" data-chart-unit="${esc(unit)}"></rect>`
      );
    });
    const labelCount = Math.min(
      daily.length,
      daily.length <= 8 ? daily.length : 6
    );
    const labelIndexes = new Set();
    if (labelCount === 1) {
      labelIndexes.add(0);
    } else if (labelCount > 1) {
      for (let index = 0; index < labelCount; index += 1) {
        labelIndexes.add(
          Math.round(index * (daily.length - 1) / (labelCount - 1))
        );
      }
    }
    labelIndexes.forEach((index) => {
      const item = daily[index];
      if (!item) return;
      const labelX = left + slot * index + slot / 2;
      const anchor =
        index === 0 && daily.length > 1
          ? "start"
          : index === daily.length - 1 && daily.length > 1
            ? "end"
            : "middle";
      parts.push(
        `<text class="usage-chart-label" x="${labelX.toFixed(2)}" y="${height - 11}" text-anchor="${anchor}">${esc(item.date.slice(5).replace("-", "/"))}</text>`
      );
    });
    parts.push("</svg>");
    return parts.join("");
  }

  function renderUsageChart(
    element,
    daily,
    valueKey,
    barClass,
    unit,
    axisFormatter,
    emptyText
  ) {
    if (!Array.isArray(daily) || !daily.length) {
      element.innerHTML = `<div class="usage-chart-empty">${esc(emptyText)}</div>`;
      element.onmousemove = null;
      element.onmouseleave = null;
      return;
    }
    element.innerHTML = usageBarChartSvg(
      daily,
      valueKey,
      barClass,
      unit,
      axisFormatter
    );
    const tooltip = document.createElement("div");
    tooltip.className = "usage-chart-tooltip";
    tooltip.hidden = true;
    element.appendChild(tooltip);
    element.onmousemove = (event) => {
      const target = event.target;
      if (
        !(target instanceof Element) ||
        !target.classList.contains("usage-chart-bar")
      ) {
        tooltip.hidden = true;
        return;
      }
      tooltip.innerHTML =
        `<strong>${esc(target.dataset.chartDate || "")}</strong>` +
        `<span>${esc(target.dataset.chartValue || "0")} ${esc(target.dataset.chartUnit || "")}</span>`;
      tooltip.hidden = false;
      const bounds = element.getBoundingClientRect();
      const pointerX = event.clientX - bounds.left;
      const pointerY = event.clientY - bounds.top;
      const width = tooltip.offsetWidth;
      const height = tooltip.offsetHeight;
      const left = Math.max(
        4,
        Math.min(pointerX - width / 2, bounds.width - width - 4)
      );
      let top = pointerY - height - 12;
      if (top < 0) top = pointerY + 12;
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${top}px`;
    };
    element.onmouseleave = () => {
      tooltip.hidden = true;
    };
  }

  function renderUsagePage() {
    const summary = ui.usage;
    const totals = (summary && summary.totals) || {};
    const requests = Number(totals.requests || 0);
    const successful = Number(totals.successful_requests || 0);
    const failed = Number(totals.failed_requests || 0);
    els.usageRequests.textContent = formatInteger(requests);
    els.usageRequestsDetail.textContent = requests
      ? tf("{successful} 次成功 · {failed} 次失败", {
          successful: formatInteger(successful),
          failed: formatInteger(failed),
        })
      : tr("尚无记录");
    els.usageTotalTokens.textContent = formatInteger(totals.total_tokens);
    els.usageInputTokens.textContent = formatInteger(totals.input_tokens);
    els.usageCachedTokens.textContent = tf("其中缓存 {count}", {
      count: formatInteger(totals.cached_input_tokens),
    });
    els.usageOutputTokens.textContent = formatInteger(totals.output_tokens);
    els.usageReasoningTokens.textContent = tf("其中推理 {count}", {
      count: formatInteger(totals.reasoning_tokens),
    });
    els.usageRequestsChartTotal.textContent =
      tf("{count} 次", { count: formatInteger(totals.requests) });
    els.usageTokensChartTotal.textContent =
      `${formatInteger(totals.total_tokens)} Token`;
    const range = (summary && summary.range) || {};
    if (ui.usageQuick === "all" && range.start_date && range.end_date) {
      els.usageStartDate.value = range.start_date;
      els.usageEndDate.value = range.end_date;
    } else {
      els.usageStartDate.value = ui.usageStartDate;
      els.usageEndDate.value = ui.usageEndDate;
    }
    syncUsageDateDisplays();
    els.usageRangeLabel.textContent =
      range.start_date && range.end_date
        ? range.start_date === range.end_date
          ? range.start_date
          : tf("{start} 至 {end}", { start: range.start_date, end: range.end_date })
        : tr("所选日期");
    const daily = Array.isArray(summary && summary.daily) ? summary.daily : [];
    renderUsageChart(
      els.usageRequestsChart,
      daily,
      "requests",
      "usage-chart-bar-requests",
      tr("次"),
      (value) => formatCompactNumber(value),
      tr("所选日期范围内没有 API 请求")
    );
    renderUsageChart(
      els.usageTokensChart,
      daily,
      "total_tokens",
      "usage-chart-bar-tokens",
      "Tokens",
      (value) => formatCompactNumber(value),
      tr("所选日期范围内没有 Token 消耗")
    );

    const models = Array.isArray(summary && summary.models) ? summary.models : [];
    els.usageModelsEmpty.hidden = models.length !== 0;
    els.usageModelsBody.innerHTML = models
      .map((item) => {
        const modelName = item.model_name || item.codex_model_id || item.model_id || tr("未命名模型");
        return `
          <tr>
            <td class="usage-model-cell">
              <strong>${esc(modelName)}</strong>
              <code>${esc(item.provider_name || tr("未知服务商"))} · ${esc(item.model_id || "")}</code>
              <small>${esc(item.codex_model_id || "")}</small>
            </td>
            <td>${formatInteger(item.requests)}</td>
            <td>${formatInteger(item.input_tokens)}</td>
            <td>${formatInteger(item.output_tokens)}</td>
            <td><strong>${formatInteger(item.total_tokens)}</strong></td>
            <td>${esc(formatDateTime(item.last_used_at))}</td>
          </tr>`;
      })
      .join("");

    const recent = Array.isArray(summary && summary.recent) ? summary.recent : [];
    els.usageRecentEmpty.hidden = recent.length !== 0;
    els.usageRecentList.innerHTML = recent
      .map((item) => {
        const outcome = String(item.outcome || "unknown");
        const safeOutcome = /^[a-z_]+$/.test(outcome) ? outcome : "unknown";
        const modelName = item.model_name || item.model_id || tr("未命名模型");
        const status = item.http_status == null ? "" : ` · HTTP ${item.http_status}`;
        return `
          <div class="usage-recent-row">
            <div class="usage-recent-main">
              <strong>${esc(modelName)}</strong>
              <small>${esc(item.provider_name || tr("未知服务商"))} · ${esc(item.model_id || "")}${esc(status)}</small>
            </div>
            <span class="usage-outcome ${safeOutcome}">${esc(usageOutcome(outcome))}</span>
            <span class="usage-token-cell">${esc(tf("入 {count}", { count: formatInteger(item.input_tokens) }))}</span>
            <span class="usage-token-cell">${esc(tf("出 {count}", { count: formatInteger(item.output_tokens) }))}</span>
            <span class="usage-token-cell">${esc(tf("总 {count}", { count: formatInteger(item.total_tokens) }))}</span>
            <span class="usage-time-cell">${esc(formatDateTime(item.created_at))}<br>${formatInteger(item.duration_ms)} ms</span>
            <button class="usage-conversation-btn" type="button"
              data-action="view-conversation" data-record-id="${esc(item.id)}"
              ${item.has_conversation ? "" : `disabled title="${esc(tr("该历史记录当时未保存对话内容"))}"`}>
              ${tr(item.has_conversation ? "查看对话" : "无内容")}
            </button>
          </div>`;
      })
      .join("");
    const pagination = (summary && summary.recent_pagination) || {};
    const currentPage = Math.max(1, Number(pagination.page || 1));
    const totalRecords = Math.max(0, Number(pagination.total || 0));
    const totalPages = Math.max(0, Number(pagination.total_pages || 0));
    ui.usageRecentPage = currentPage;
    els.usagePagination.hidden = totalRecords === 0;
    if (totalRecords > 0) {
      els.usagePaginationInfo.textContent = tf(
        "第 {page} / {pages} 页 · 共 {total} 条记录",
        {
          page: formatInteger(currentPage),
          pages: formatInteger(totalPages),
          total: formatInteger(totalRecords),
        }
      );
      els.usagePrevPageBtn.disabled = currentPage <= 1;
      els.usageNextPageBtn.disabled = currentPage >= totalPages;
    }
    applyLanguageToDom();
  }

  function closeConversationModal() {
    els.conversationModal.hidden = true;
  }

  function formatBodyForDisplay(value, allowJsonFormatting = true) {
    const text = String(value || "").trim();
    if (!text) return tr("（无数据）");
    if (!allowJsonFormatting) return text;
    try {
      return JSON.stringify(JSON.parse(text), null, 2);
    } catch (_error) {
      return text;
    }
  }

  function renderConversation(data) {
    els.conversationSubtitle.textContent =
      `${data.provider_name || tr("未知服务商")} · ${data.model_name || data.model_id || tr("未命名模型")}`;
    els.conversationMeta.innerHTML = [
      formatDateTime(data.created_at),
      data.codex_model_id || data.model_id,
      usageOutcome(data.outcome),
      data.http_status == null ? "" : `HTTP ${data.http_status}`,
      tf("输入 {count}", { count: formatInteger(data.input_tokens) }),
      tf("输出 {count}", { count: formatInteger(data.output_tokens) }),
      tf("总计 {count} Token", { count: formatInteger(data.total_tokens) }),
      `${formatInteger(data.duration_ms)} ms`,
    ]
      .filter(Boolean)
      .map((item) => `<span>${esc(item)}</span>`)
      .join("");
    els.conversationTruncated.hidden = !data.truncated;
    let requestBody = data.request_body || "";
    if (!requestBody && Array.isArray(data.request_messages) && data.request_messages.length) {
      requestBody = JSON.stringify(
        { legacy_messages: data.request_messages },
        null,
        2
      );
    }
    const responseBody = data.response_body || data.response_text || "";
    const contentType = String(data.response_content_type || "");
    const streamingResponse = contentType
      .toLowerCase()
      .includes("text/event-stream");
    els.conversationRequestBody.textContent = formatBodyForDisplay(requestBody);
    els.conversationResponseBody.textContent = formatBodyForDisplay(
      responseBody,
      !streamingResponse
    );
    els.conversationResponseType.textContent =
      contentType || (responseBody ? "text/plain" : "—");
    applyLanguageToDom();
  }

  async function openConversation(recordId) {
    if (!recordId) return;
    els.conversationModal.hidden = false;
    els.conversationSubtitle.textContent = tr("正在读取调用记录…");
    els.conversationMeta.innerHTML = "";
    els.conversationTruncated.hidden = true;
    els.conversationRequestBody.textContent = tr("正在加载请求 Body…");
    els.conversationResponseBody.textContent = tr("正在加载返回 Body…");
    els.conversationResponseType.textContent = "—";
    try {
      const response = await api(
        `/api/usage/conversation?id=${encodeURIComponent(recordId)}`,
        "GET"
      );
      renderConversation(response.conversation);
    } catch (error) {
      els.conversationSubtitle.textContent = tr("读取失败");
      els.conversationRequestBody.textContent = "—";
      els.conversationResponseBody.textContent =
        tr(error.message || "无法读取调用 Body");
      toast(error.message || "无法读取对话内容", "error");
    }
  }

  async function loadUsage(showToast = false) {
    const sequence = ++usageLoadSequence;
    ui.usageLoading = true;
    els.refreshUsageBtn.disabled = true;
    els.refreshUsageText.textContent = tr("刷新中…");
    try {
      const modelName = ui.usageModelName.trim();
      const parameters = new URLSearchParams({
        tz_offset: String(-new Date().getTimezoneOffset()),
        page: String(ui.usageRecentPage),
        page_size: String(ui.usagePageSize),
      });
      if (modelName) parameters.set("model_name", modelName);
      if (ui.usageQuick === "all") {
        parameters.set("days", "0");
      } else {
        parameters.set("start", ui.usageStartDate);
        parameters.set("end", ui.usageEndDate);
      }
      const response = await api(
        `/api/usage?${parameters.toString()}`,
        "GET"
      );
      if (sequence !== usageLoadSequence) return;
      ui.usage = response.usage;
      const filters = (response.usage && response.usage.filters) || {};
      if (typeof filters.model_name === "string") {
        ui.usageModelName = filters.model_name;
      }
      renderUsagePage();
      if (showToast) toast("用量统计已刷新");
    } catch (error) {
      if (sequence !== usageLoadSequence) return;
      if (ui.usage && ui.usage.recent_pagination) {
        ui.usageRecentPage = Math.max(
          1,
          Number(ui.usage.recent_pagination.page || 1)
        );
      }
      if (showToast) toast(error.message || "读取用量统计失败", "error");
      if (!ui.usage) {
        ui.usage = {
          filters: { model_name: ui.usageModelName },
          totals: {},
          range: {},
          daily: [],
          models: [],
          recent: [],
          recent_pagination: {
            page: 1,
            page_size: ui.usagePageSize,
            total: 0,
            total_pages: 0,
            has_previous: false,
            has_next: false,
          },
        };
        renderUsagePage();
      }
    } finally {
      if (sequence === usageLoadSequence) {
        ui.usageLoading = false;
        els.refreshUsageBtn.disabled = false;
        els.refreshUsageText.textContent = tr("刷新");
      }
    }
  }

  async function clearUsageStatistics() {
    if (ui.usageLoading) return;
    const confirmed = window.confirm(
      tr("确定清空全部用量统计吗？") + "\n\n" +
      tr("所有历史调用记录、已保存的对话内容、Token 汇总、柱状图和模型消耗都会删除，之后的新请求将重新开始累计。") + "\n\n" +
      tr("本地模型额度已用量、剩余额度和上游“无额度”标记都会保留。此操作不可恢复。")
    );
    if (!confirmed) return;
    els.clearUsageBtn.disabled = true;
    els.clearUsageBtn.textContent = tr("清空中…");
    els.clearUsageRecordsBtn.disabled = true;
    els.clearUsageRecordsBtn.textContent = tr("删除中…");
    try {
      const response = await api("/api/usage/clear", "POST", {});
      ui.usage = null;
      ui.usageRecentPage = 1;
      await loadUsage(false);
      toast(tf("已清空 {count} 条统计记录", {
        count: formatInteger(response.cleared),
      }));
    } catch (error) {
      toast(error.message || "清空统计失败", "error");
    } finally {
      els.clearUsageBtn.disabled = false;
      els.clearUsageBtn.textContent = tr("清空统计");
      els.clearUsageRecordsBtn.disabled = false;
      els.clearUsageRecordsBtn.textContent = tr("删除全部调用记录");
    }
  }

  function setUsageQuickRange(quick) {
    if (usageFilterTimer) {
      clearTimeout(usageFilterTimer);
      usageFilterTimer = null;
    }
    ui.usageQuick = quick;
    ui.usageModelName = els.usageModelFilter.value.trim();
    els.clearUsageModelFilterBtn.hidden = !els.usageModelFilter.value;
    ui.usageRecentPage = 1;
    document.querySelectorAll("[data-usage-quick]").forEach((button) => {
      button.classList.toggle("active", button.dataset.usageQuick === quick);
    });
    if (quick === "1" || quick === "7" || quick === "30") {
      ui.usageStartDate = dateDaysAgo(Number(quick));
      ui.usageEndDate = localDateValue(new Date());
      els.usageStartDate.value = ui.usageStartDate;
      els.usageEndDate.value = ui.usageEndDate;
    } else if (quick === "all") {
      ui.usageStartDate = "";
      ui.usageEndDate = "";
    }
    syncUsageDateDisplays();
    loadUsage(false);
  }

  function applyUsageDateRange() {
    if (usageFilterTimer) {
      clearTimeout(usageFilterTimer);
      usageFilterTimer = null;
    }
    const start = els.usageStartDate.value;
    const end = els.usageEndDate.value;
    if (!start || !end) {
      toast("请选择开始日期和结束日期", "error");
      return;
    }
    if (start > end) {
      toast("开始日期不能晚于结束日期", "error");
      return;
    }
    ui.usageQuick = "custom";
    ui.usageStartDate = start;
    ui.usageEndDate = end;
    ui.usageModelName = els.usageModelFilter.value.trim();
    els.clearUsageModelFilterBtn.hidden = !els.usageModelFilter.value;
    ui.usageRecentPage = 1;
    document.querySelectorAll("[data-usage-quick]").forEach((button) => {
      button.classList.remove("active");
    });
    loadUsage(false);
  }

  function applyUsageModelFilter() {
    if (usageFilterTimer) {
      clearTimeout(usageFilterTimer);
      usageFilterTimer = null;
    }
    const value = els.usageModelFilter.value.trim();
    els.clearUsageModelFilterBtn.hidden = !els.usageModelFilter.value;
    if (value === ui.usageModelName && ui.usageRecentPage === 1) return;
    ui.usageModelName = value;
    ui.usageRecentPage = 1;
    loadUsage(false);
  }

  function scheduleUsageModelFilter() {
    els.clearUsageModelFilterBtn.hidden = !els.usageModelFilter.value;
    if (usageFilterTimer) clearTimeout(usageFilterTimer);
    usageFilterTimer = setTimeout(() => {
      usageFilterTimer = null;
      applyUsageModelFilter();
    }, 300);
  }

  function clearUsageModelFilter() {
    if (usageFilterTimer) {
      clearTimeout(usageFilterTimer);
      usageFilterTimer = null;
    }
    els.usageModelFilter.value = "";
    els.clearUsageModelFilterBtn.hidden = true;
    ui.usageModelName = "";
    ui.usageRecentPage = 1;
    els.usageModelFilter.focus();
    loadUsage(false);
  }

  function goToUsagePage(page) {
    const pagination = (ui.usage && ui.usage.recent_pagination) || {};
    const totalPages = Math.max(1, Number(pagination.total_pages || 1));
    const target = Math.min(totalPages, Math.max(1, Number(page) || 1));
    ui.usageRecentPage = target;
    loadUsage(false).then(() => {
      if (els.usageRecentSection) {
        els.usageRecentSection.scrollIntoView({ block: "start" });
      }
    });
  }

  async function refreshStateIfClean() {
    if (
      ui.busy ||
      ui.dirty ||
      !ui.draft ||
      ui.providerModal ||
      ui.modelModal ||
      ui.modelCheck ||
      ui.autoModal
    ) return;
    try {
      const response = await api("/api/state", "GET");
      adoptState(response.state, {
        dirty: false,
        needsApply: ui.needsApply,
      });
      renderAll();
    } catch (_error) {
      // Keep the current draft visible if a background refresh fails.
    }
  }

  function renderCodexEnvironment() {
    const environment = ui.codexEnvironment;
    els.codexEnvDot.classList.remove("checking", "installed", "missing");
    if (ui.environmentChecking || !environment) {
      els.codexEnvDot.classList.add("checking");
      els.codexEnvText.textContent = tr("正在检测 Codex…");
      els.workbuddyEnvText.textContent = tr("正在检测 WorkBuddy…");
      els.workbuddyEnvText.className = "env-subline";
      els.vpnCoreEnvText.textContent = tr("正在检测蓝海 VPN 核心…");
      els.vpnCoreEnvText.className = "env-subline";
      return;
    }
    const desktop = environment.desktop || {};
    const cli = environment.cli || {};
    const workbuddy = environment.workbuddy || {};
    const vpn = environment.vpn || {};
    let workbuddyText = tr("未检测到 WorkBuddy");
    let workbuddyClass = "missing";
    if (workbuddy.installed) {
      const version = workbuddy.version ? ` · v${workbuddy.version}` : "";
      if (workbuddy.logged_in) {
        workbuddyText = tf("WorkBuddy 已登录{version}", { version });
        workbuddyClass = "ok";
      } else {
        workbuddyText = tr("WorkBuddy 未登录");
        workbuddyClass = "warn";
      }
    }
    els.workbuddyEnvText.textContent = workbuddyText;
    els.workbuddyEnvText.className = `env-subline ${workbuddyClass}`;
    let vpnText = tr("蓝海 VPN 核心未安装");
    let vpnClass = "missing";
    if (vpn.installed) {
      const version = vpn.version ? ` v${vpn.version}` : "";
      if (!vpn.compatible) {
        vpnText = tf("蓝海 VPN 核心{version} · 不兼容", {
          version,
        });
        vpnClass = "warn";
      } else if (vpn.running) {
        vpnText = tf("蓝海 VPN 核心{version} · 运行中", {
          version,
        });
        vpnClass = "ok";
      } else {
        vpnText = tf("蓝海 VPN 核心{version} · 未运行", {
          version,
        });
        vpnClass = "warn";
      }
    }
    els.vpnCoreEnvText.textContent = vpnText;
    els.vpnCoreEnvText.className = `env-subline ${vpnClass}`;
    const workbuddyTitle = workbuddy.installed
      ? `\nWorkBuddy · ${workbuddy.path || ""}${workbuddy.version ? ` · v${workbuddy.version}` : ""} · ${workbuddyText}`
      : `\n${workbuddyText}`;
    const vpnTitle = vpn.installed
      ? `\n${vpnText} · ${vpn.path || ""}`
      : `\n${vpnText}`;
    if (environment.installed) {
      els.codexEnvDot.classList.add("installed");
      if (desktop.installed) {
        const version = desktop.version ? ` · v${desktop.version}` : "";
        els.codexEnvText.textContent = tf("Codex 已安装{version}", {
          version,
        });
        els.environmentCheckBtn.title =
          `${desktop.name || "Codex"} · ${desktop.path}` +
          (cli.version ? ` · ${cli.version}` : "") +
          workbuddyTitle +
          vpnTitle;
      } else {
        els.codexEnvText.textContent = tf("Codex CLI 已安装{version}", {
          version: cli.version ? ` · ${cli.version}` : "",
        });
        els.environmentCheckBtn.title =
          (cli.path || "") + workbuddyTitle + vpnTitle;
      }
      return;
    }
    els.codexEnvDot.classList.add("missing");
    els.codexEnvText.textContent = tr("未检测到 Codex");
    els.environmentCheckBtn.title =
      tr("点击重新检测 Codex 与 WorkBuddy 环境") +
      workbuddyTitle +
      vpnTitle;
  }

  async function checkCodexEnvironment(showToast = true) {
    if (ui.environmentChecking) return;
    ui.environmentChecking = true;
    els.environmentCheckBtn.disabled = true;
    renderAll();
    try {
      const response = await api("/api/environment", "GET");
      ui.codexEnvironment = response.environment;
      if (showToast) {
        const environment = response.environment;
        const desktop = environment.desktop || {};
        const cli = environment.cli || {};
        const workbuddy = environment.workbuddy || {};
        const vpn = environment.vpn || {};
        const codexText = desktop.installed
          ? tf("已检测到 Codex 桌面端{version}", {
              version: desktop.version ? ` · v${desktop.version}` : "",
            })
          : cli.installed
            ? tr("已检测到 Codex CLI")
            : tr("未检测到 Codex");
        const workbuddyText = !workbuddy.installed
          ? tr("未检测到 WorkBuddy")
          : workbuddy.logged_in
            ? tr("WorkBuddy 已登录")
            : tr("WorkBuddy 未登录");
        const vpnText = !vpn.installed
          ? tr("蓝海 VPN 核心未安装")
          : vpn.running
            ? tf("蓝海 VPN 核心 v{version} 运行中", {
                version: vpn.version || "1.6.5",
              })
            : tf("蓝海 VPN 核心 v{version} 未运行", {
                version: vpn.version || "1.6.5",
              });
        toast(
          `${codexText}；${workbuddyText}；${vpnText}`,
          environment.installed ? "success" : "error"
        );
      }
    } catch (error) {
      ui.codexEnvironment = {
        installed: false,
        desktop: {},
        cli: {},
        workbuddy: {},
        vpn: {},
      };
      if (showToast) toast(error.message || "环境检测失败", "error");
    } finally {
      ui.environmentChecking = false;
      els.environmentCheckBtn.disabled = false;
      renderAll();
    }
  }

  function renderAutoStartSetting() {
    els.autoStartToggle.checked = Boolean(ui.autoStart);
    els.autoStartToggle.disabled =
      !ui.autoStartSupported || ui.autoStartSaving;
    els.autoStartHint.textContent = !ui.autoStartSupported
      ? tr("当前环境不支持开机自启动，请在 macOS 应用中使用。")
      : ui.autoStart
        ? tr("已开启：登录 macOS 后自动启动 Span Relay")
        : tr("关闭：登录 macOS 后不会自动启动 Span Relay");
  }

  async function saveAutoStartSetting(enabled) {
    if (ui.autoStartSaving) return;
    ui.autoStartSaving = true;
    renderAutoStartSetting();
    try {
      const response = await api("/api/settings", "PUT", {
        language: ui.language,
        auto_start: Boolean(enabled),
      });
      const settings = response.settings || {};
      ui.autoStart = Boolean(settings.auto_start);
      ui.autoStartSupported = Boolean(settings.auto_start_supported);
      if (settings.appearance) ui.appearance = settings.appearance;
      if (response.version) ui.appVersion = response.version;
      toast(ui.autoStart ? "已开启开机自启动" : "已关闭开机自启动");
    } catch (error) {
      toast(error.message || "保存开机自启动设置失败", "error");
    } finally {
      ui.autoStartSaving = false;
      renderAutoStartSetting();
    }
  }

  async function saveLanguageSetting(language) {
    els.languageSelect.disabled = true;
    try {
      const response = await api("/api/settings", "PUT", { language });
      ui.language = response.settings.language;
      ui.autoStart = Boolean(response.settings.auto_start);
      ui.autoStartSupported = Boolean(
        response.settings.auto_start_supported
      );
      if (response.settings.appearance) {
        ui.appearance = response.settings.appearance;
      }
      if (response.version) ui.appVersion = response.version;
      renderAll();
      renderCodexEnvironment();
      toast("语言设置已保存");
    } catch (error) {
      els.languageSelect.value = ui.language;
      toast(error.message || "保存语言设置失败", "error");
    } finally {
      els.languageSelect.disabled = false;
    }
  }

  async function saveAppearanceSetting(appearance) {
    if (
      ui.appearanceSaving ||
      !["light", "dark", "system"].includes(appearance)
    ) {
      return;
    }
    const previous = ui.appearance;
    ui.appearance = appearance;
    ui.appearanceSaving = true;
    applyAppearanceToDom();
    try {
      const response = await api("/api/settings", "PUT", {
        language: ui.language,
        appearance,
      });
      if (response.settings && response.settings.appearance) {
        ui.appearance = response.settings.appearance;
      }
      if (response.version) ui.appVersion = response.version;
      toast("外观设置已保存");
    } catch (error) {
      ui.appearance = previous;
      toast(error.message || "保存外观设置失败", "error");
    } finally {
      ui.appearanceSaving = false;
      applyAppearanceToDom();
    }
  }

  async function exportModelConfiguration() {
    els.exportConfigBtn.disabled = true;
    try {
      let nativeResult = null;
      try {
        nativeResult = await api("/api/desktop/export", "POST", {});
      } catch (nativeError) {
        if (nativeError.status !== 501) throw nativeError;
      }
      if (nativeResult) {
        if (nativeResult.cancelled === true) {
          toast("已取消导出");
          return;
        }
        if (nativeResult.saved !== true) {
          throw new Error("无法保存导出文件");
        }
      } else {
        // Regular browsers keep the conventional Blob download fallback.
        const response = await api("/api/config/export", "GET");
        const text = JSON.stringify(response.config, null, 2) + "\n";
        const filename = response.filename || "span-relay-config.json";
        const blob = new Blob([text], {
          type: "application/json;charset=utf-8",
        });
        const objectUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = objectUrl;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
      }
      toast("模型配置已导出；文件包含明文 API Key，请妥善保管");
    } catch (error) {
      toast(error.message || "导出模型配置失败", "error");
    } finally {
      els.exportConfigBtn.disabled = false;
    }
  }

  async function importModelConfiguration(file) {
    if (!file) return;
    let documentValue;
    try {
      documentValue = JSON.parse(await file.text());
    } catch (_error) {
      toast("导入文件不是合法的 JSON", "error");
      els.configImportInput.value = "";
      return;
    }
    const providers = Array.isArray(documentValue && documentValue.providers)
      ? documentValue.providers
      : [];
    const models = providers.reduce(
      (total, provider) =>
        total +
        (Array.isArray(provider && provider.models)
          ? provider.models.length
          : 0),
      0
    );
    const confirmed = window.confirm(
      tr("确定导入这份 Span Relay 模型配置吗？") + "\n\n" +
      tf("将用文件中的 {providers} 个服务商、{models} 个模型和 API Key 覆盖当前桥接配置。", {
        providers: providers.length,
        models,
      }) + "\n\n" +
      tr("导入文件可能包含明文 Key；导入后请在模型列表中开启模型并完成检测。")
    );
    if (!confirmed) {
      els.configImportInput.value = "";
      return;
    }
    els.importConfigBtn.disabled = true;
    els.exportConfigBtn.disabled = true;
    try {
      const response = await api("/api/config/import", "POST", {
        config: documentValue,
      });
      ui.usage = null;
      adoptState(response.state, { dirty: false, needsApply: true });
      renderAll();
      toast("模型配置已导入，请在模型列表中开启模型并完成检测");
    } catch (error) {
      toast(error.message || "导入模型配置失败", "error");
    } finally {
      els.configImportInput.value = "";
      els.importConfigBtn.disabled = false;
      els.exportConfigBtn.disabled = false;
    }
  }

  function legacyVpnRoutingModeLabel(mode) {
    return tr(
      {
        rule: "规则模式",
        global: "全局模式",
      }[String(mode || "").toLowerCase()] || "未设置"
    );
  }

  function legacyRenderVpnPage() {
    const gateway = ui.vpn;
    const connection = (gateway && gateway.connection) || {};
    const account = (gateway && gateway.account) || {};
    let dotClass = "vpn-state-dot";
    let title = "正在读取…";
    let message = "正在连接 Span Relay 的蓝海兼容适配层。";

    if (ui.vpnError) {
      dotClass += " error";
      title = "蓝海加速暂不可用";
      message = ui.vpnError;
    } else if (gateway) {
      if (!gateway.installed) {
        dotClass += " error";
        title = "未安装兼容核心";
      } else if (!gateway.compatible) {
        dotClass += " error";
        title = "蓝海版本不兼容";
      } else if (!gateway.running) {
        title = "后台核心未运行";
      } else if (connection.connected) {
        dotClass += " connected";
        title = "VPN 已连接";
      } else if (gateway.authenticated) {
        dotClass += " ready";
        title = "已登录，等待连接";
      } else {
        title = "等待登录";
      }
      message = gateway.message || message;
    }

    els.vpnStateDot.className = dotClass;
    els.vpnStateTitle.textContent = tr(title);
    els.vpnStateMessage.textContent = tr(message);
    const accountParts = [account.email, account.plan].filter(Boolean);
    els.vpnAccountValue.textContent = accountParts.join(" · ") || "—";
    els.vpnConnectionNode.textContent =
      connection.node_name || connection.node || "—";
    els.vpnConnectionMode.textContent = connection.mode
      ? vpnRoutingModeLabel(connection.mode)
      : "—";
    const componentParts = [];
    if (gateway && gateway.version) componentParts.push(`v${gateway.version}`);
    if (gateway && gateway.installed) {
      componentParts.push(tr(gateway.running ? "后台运行中" : "后台未运行"));
    }
    els.vpnVersionValue.textContent = componentParts.join(" · ") || "—";

    const canLogin = Boolean(
      gateway && gateway.running && !gateway.authenticated
    );
    els.vpnLoginCard.hidden = !canLogin;
    const canManage = Boolean(gateway && gateway.authenticated);
    els.vpnGatewayCard.hidden = !canManage;
    els.vpnLoginBtn.disabled = ui.vpnBusy;
    els.vpnNodesRefreshBtn.disabled = ui.vpnBusy;

    if (!canManage) return;
    const nodes = Array.isArray(gateway.nodes) ? gateway.nodes : [];
    const previousValue = els.vpnNodeSelect.value;
    const preferredNode =
      previousValue ||
      connection.node ||
      (nodes.find((node) => node.selected) || {}).id ||
      (nodes[0] || {}).id ||
      "";
    els.vpnNodeSelect.replaceChildren();
    if (!nodes.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = tr("暂无可选节点，请更新节点");
      els.vpnNodeSelect.append(option);
    } else {
      nodes.forEach((node) => {
        const option = document.createElement("option");
        option.value = String(node.id || "");
        const latency = Number.isFinite(node.latency_ms)
          ? ` · ${Math.round(node.latency_ms)} ms`
          : "";
        option.textContent = `${node.name || node.region || node.id}${latency}`;
        els.vpnNodeSelect.append(option);
      });
      els.vpnNodeSelect.value = nodes.some((node) => node.id === preferredNode)
        ? preferredNode
        : String(nodes[0].id || "");
    }
    if (
      !ui.vpnModeTouched &&
      (connection.mode === "rule" || connection.mode === "global")
    ) {
      els.vpnModeSelect.value = connection.mode;
    }
    els.vpnNodeSelect.disabled = ui.vpnBusy || !nodes.length;
    els.vpnModeSelect.disabled = ui.vpnBusy;
    els.vpnConnectBtn.disabled = ui.vpnBusy || !els.vpnNodeSelect.value;
    els.vpnDisconnectBtn.disabled =
      ui.vpnBusy || !(connection.connected || connection.connecting);
    els.vpnConnectBtn.textContent = tr(ui.vpnBusy ? "处理中…" : "连接 VPN");
    els.vpnDisconnectBtn.textContent = tr(ui.vpnBusy ? "处理中…" : "断开连接");
  }

  async function legacyLoadVpnGateway(force = false) {
    if (ui.vpnLoading) return;
    if (force) ui.vpnError = "";
    ui.vpnLoading = true;
    renderVpnPage();
    try {
      const response = await api("/api/vpn/status", "GET");
      ui.vpn = response.gateway || null;
      ui.vpnError = "";
    } catch (error) {
      ui.vpnError = error.message || "无法读取蓝海加速状态";
    } finally {
      ui.vpnLoading = false;
      renderVpnPage();
    }
  }

  async function legacyRunVpnAction(path, body, successMessage) {
    if (ui.vpnBusy) return false;
    ui.vpnBusy = true;
    ui.vpnError = "";
    renderVpnPage();
    try {
      const response = await api(path, "POST", body || {});
      ui.vpn = response.gateway || null;
      if (successMessage) toast(successMessage);
      return true;
    } catch (error) {
      ui.vpnError = error.message || "蓝海加速操作失败";
      toast(ui.vpnError, "error");
      return false;
    } finally {
      ui.vpnBusy = false;
      renderVpnPage();
    }
  }

  async function legacyLoginVpnGateway(event) {
    event.preventDefault();
    if (ui.vpnBusy) return;
    const email = els.vpnEmailInput.value.trim();
    const password = els.vpnPasswordInput.value;
    if (!email || !password) {
      toast("请输入蓝海加速账号邮箱和密码", "error");
      return;
    }
    ui.vpnBusy = true;
    ui.vpnError = "";
    renderVpnPage();
    try {
      const response = await api("/api/vpn/login", "POST", {
        email,
        password,
      });
      ui.vpn = response.gateway || null;
      ui.vpnError = "";
      els.vpnEmailInput.value = "";
      toast("蓝海加速账号已登录");
    } catch (error) {
      ui.vpnError = error.message || "蓝海加速登录失败";
      toast(ui.vpnError, "error");
    } finally {
      els.vpnPasswordInput.value = "";
      ui.vpnBusy = false;
      renderVpnPage();
    }
  }

  function formatVpnBytes(value) {
    let bytes = Math.max(0, Number(value) || 0);
    const units = ["B", "KB", "MB", "GB", "TB"];
    let index = 0;
    while (bytes >= 1024 && index < units.length - 1) {
      bytes /= 1024;
      index += 1;
    }
    const digits = index === 0 ? 0 : bytes >= 100 ? 0 : 1;
    return `${bytes.toFixed(digits)} ${units[index]}`;
  }

  function formatVpnRate(value) {
    return `${formatVpnBytes(value)}/s`;
  }

  function formatVpnProtocol(value) {
    const protocol = String(value || "").trim();
    const names = {
      anytls: "AnyTLS",
      vless: "VLESS",
      vmess: "VMess",
      trojan: "Trojan",
      hysteria: "Hysteria",
      hysteria2: "Hysteria2",
      tuic: "TUIC",
      shadowsocks: "Shadowsocks",
    };
    return names[protocol.toLowerCase()] || protocol || "VPN";
  }

  function vpnTimestampMs(value) {
    const numeric = Number(value);
    if (!Number.isFinite(numeric) || numeric <= 0) return 0;
    return numeric > 1e12 ? numeric : numeric * 1000;
  }

  function formatVpnDate(value) {
    const timestamp = vpnTimestampMs(value);
    if (!timestamp) return "";
    const date = new Date(timestamp);
    if (Number.isNaN(date.getTime())) return "";
    const pad = (part) => String(part).padStart(2, "0");
    return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(date.getDate())}`;
  }

  function formatVpnResetDay(value) {
    const day = Number(value);
    if (!Number.isInteger(day) || day < 1 || day > 28) return "";
    const now = new Date();
    let next = new Date(now.getFullYear(), now.getMonth(), day, 0, 0, 0);
    if (next.getTime() <= now.getTime()) {
      next = new Date(now.getFullYear(), now.getMonth() + 1, day, 0, 0, 0);
    }
    const days = Math.max(
      0,
      Math.ceil((next.getTime() - now.getTime()) / 86400000)
    );
    return tf("重置 {days} 天后", { days });
  }

  function adoptVpnGateway(gateway) {
    if (!gateway) {
      ui.vpn = null;
      return;
    }
    const speed = gateway.speed || {};
    ui.vpnUploadRate = Math.max(0, Number(speed.upload || 0));
    ui.vpnDownloadRate = Math.max(0, Number(speed.download || 0));
    ui.vpn = gateway;

    if (!gateway.authenticated) {
      ui.vpnSelectedNode = "";
      return;
    }
    const nodes = Array.isArray(gateway.nodes) ? gateway.nodes : [];
    const connection = gateway.connection || {};
    const nodeIds = new Set(nodes.map((node) => node.id));
    if (
      !ui.vpnSelectedNode ||
      (ui.vpnSelectedNode !== "__auto__" &&
        !nodeIds.has(ui.vpnSelectedNode))
    ) {
      ui.vpnSelectedNode =
        connection.connected && nodeIds.has(connection.node)
          ? connection.node
          : "__auto__";
    }
    if (
      !ui.vpnModeTouched &&
      (connection.mode === "rule" || connection.mode === "global")
    ) {
      ui.vpnMode = connection.mode;
    }
  }

  function vpnAutoTarget(gateway) {
    const nodes = Array.isArray(gateway && gateway.nodes)
      ? gateway.nodes
      : [];
    const autoPick = gateway && gateway.connection
      ? gateway.connection.auto_pick
      : "";
    return (
      nodes.find((node) => node.id === autoPick) ||
      nodes
        .filter((node) => Number.isFinite(node.latency_ms))
        .sort((left, right) => left.latency_ms - right.latency_ms)[0] ||
      nodes[0] ||
      null
    );
  }

  function resolvedVpnNodeId(gateway) {
    if (ui.vpnSelectedNode && ui.vpnSelectedNode !== "__auto__") {
      return ui.vpnSelectedNode;
    }
    const autoTarget = vpnAutoTarget(gateway);
    return autoTarget ? String(autoTarget.id || "") : "";
  }

  function renderVpnNodes(gateway) {
    const nodes = Array.isArray(gateway.nodes) ? gateway.nodes : [];
    const autoTarget = vpnAutoTarget(gateway);
    const entries = [];
    if (nodes.length) {
      entries.push({
        id: "__auto__",
        name: "自动选择",
        protocol: autoTarget
          ? `最低延迟 · ${autoTarget.name || autoTarget.id}`
          : "按延迟自动选择",
        latency_ms: autoTarget ? autoTarget.latency_ms : null,
      });
      entries.push(...nodes);
    }
    els.vpnNodeGrid.replaceChildren();
    els.vpnNodeCount.textContent = String(nodes.length);
    els.vpnNodesEmpty.hidden = nodes.length > 0;
    entries.forEach((node) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "vpn-node-card";
      button.classList.toggle(
        "selected",
        String(node.id) === ui.vpnSelectedNode
      );
      button.disabled = ui.vpnBusy;
      const icon = document.createElement("span");
      icon.className = "vpn-node-blue";
      icon.innerHTML = node.id === "__auto__"
        ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m13 2-8 11h6l-1 9 9-12h-6l0-8Z"></path></svg>'
        : '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8"></circle><path d="M4 12h16M12 4c2.2 2.2 3.3 4.9 3.3 8S14.2 17.8 12 20M12 4C9.8 6.2 8.7 8.9 8.7 12S9.8 17.8 12 20"></path></svg>';
      const copy = document.createElement("span");
      copy.className = "vpn-node-copy";
      const name = document.createElement("strong");
      name.textContent = node.name || node.id;
      const protocol = document.createElement("small");
      protocol.textContent = formatVpnProtocol(node.protocol);
      copy.append(name, protocol);
      const latency = document.createElement("span");
      const latencyValue = Number(node.latency_ms);
      latency.className = "vpn-node-latency";
      if (!Number.isFinite(latencyValue)) {
        latency.classList.add("none");
        latency.textContent = "—";
      } else {
        latency.textContent = `${Math.round(latencyValue)} ms`;
        if (latencyValue > 150) latency.classList.add("high");
        else if (latencyValue > 60) latency.classList.add("mid");
      }
      const check = document.createElement("span");
      check.className = "vpn-node-check";
      check.textContent = "✓";
      button.append(icon, copy, latency, check);
      button.addEventListener("click", () => selectVpnNode(node.id));
      els.vpnNodeGrid.append(button);
    });
  }

  function renderVpnPage() {
    const gateway = ui.vpn;
    const available = Boolean(
      gateway &&
      gateway.installed &&
      gateway.compatible &&
      gateway.running
    );
    const unavailable = Boolean(ui.vpnError || (gateway && !available));
    const loading = !gateway && !ui.vpnError;
    els.vpnLoadingScreen.hidden = !loading;
    els.vpnUnavailableScreen.hidden = !unavailable;
    els.vpnLoginScreen.hidden = unavailable || loading || !gateway || gateway.authenticated;
    els.vpnDashboard.hidden = unavailable || loading || !gateway || !gateway.authenticated;

    if (loading) return;
    if (unavailable) {
      els.vpnUnavailableMessage.textContent =
        ui.vpnError || (gateway && gateway.message) || "内置 VPN 核心不可用";
      els.vpnUnavailableRetryBtn.disabled = ui.vpnLoading;
      return;
    }
    if (!gateway.authenticated) {
      els.vpnLoginBtn.disabled = ui.vpnBusy;
      els.vpnEmailInput.disabled = ui.vpnBusy;
      els.vpnPasswordInput.disabled = ui.vpnBusy;
      els.vpnLoginBtn.textContent = tr(
        ui.vpnBusy ? "正在登录蓝海加速账号…" : "登录蓝海加速账号"
      );
      els.vpnPasswordInput.type = ui.vpnShowPassword ? "text" : "password";
      els.vpnPasswordToggle.setAttribute(
        "aria-label",
        tr(ui.vpnShowPassword ? "隐藏密码" : "显示密码")
      );
      els.vpnLoginFeedback.hidden = !ui.vpnLoginError;
      els.vpnLoginFeedback.textContent = tr(ui.vpnLoginError || "");
      return;
    }

    const account = gateway.account || {};
    const connection = gateway.connection || {};
    const traffic = gateway.traffic || {};
    const email = account.email || "";
    const nodes = Array.isArray(gateway.nodes) ? gateway.nodes : [];
    const selectedNode =
      ui.vpnSelectedNode === "__auto__"
        ? { name: "自动选择" }
        : nodes.find((node) => node.id === ui.vpnSelectedNode) ||
          nodes.find((node) => node.id === connection.node);
    const connected = Boolean(connection.connected);
    const connecting = Boolean(
      connection.connecting || (ui.vpnBusy && !connected)
    );
    const usedBytes =
      Number(traffic.upload || 0) + Number(traffic.download || 0);
    const totalBytes = Number(traffic.total || 0);
    const percent =
      totalBytes > 0
        ? Math.min(100, Math.max(0, (usedBytes / totalBytes) * 100))
        : 0;

    els.vpnAccountEmail.textContent = email || "—";
    els.vpnPlanName.textContent =
      account.plan || tr("蓝海加速账号");
    const expiry = formatVpnDate(
      traffic.expires_at || account.expires_at
    );
    els.vpnPlanExpiry.textContent = expiry
      ? tf("到期 {date}", { date: expiry })
      : tr("到期时间 —");
    const reset = formatVpnResetDay(traffic.reset_day);
    els.vpnPlanReset.textContent = reset || tr("蓝海加速账号");
    els.vpnTrafficUsed.textContent = tf("已用 {value}", {
      value: formatVpnBytes(usedBytes),
    });
    els.vpnTrafficTotal.textContent = tf("共 {value}", {
      value: formatVpnBytes(totalBytes),
    });
    els.vpnTrafficBar.style.width = `${percent.toFixed(1)}%`;
    els.vpnDownloadRate.textContent = formatVpnRate(ui.vpnDownloadRate);
    els.vpnUploadRate.textContent = formatVpnRate(ui.vpnUploadRate);

    let stateClass = "";
    let caption = "准备就绪";
    let title = "未连接";
    if (connected) {
      stateClass = "connected";
      caption = "连接成功";
      title = "已连接";
    } else if (connecting) {
      stateClass = "connecting";
      caption = "正在准备";
      title = "连接中…";
    }
    els.vpnStateDot.className = stateClass;
    els.vpnStateCaption.textContent = tr(caption);
    els.vpnStateTitle.textContent = tr(title);
    const nodeLabel = connected
      ? connection.node_name || connection.node
      : (selectedNode && selectedNode.name) || "请选择节点";
    els.vpnConnectionNode.textContent = nodeLabel || "请选择节点";
    els.vpnPowerBtn.className = `vpn-power-btn ${stateClass}`.trim();
    els.vpnPowerBtn.disabled = ui.vpnBusy;
    els.vpnPowerBtn.setAttribute(
      "aria-label",
      tr(connected ? "断开蓝海加速 VPN" : "连接蓝海加速 VPN")
    );
    els.vpnPowerBtn.title = tr(
      connected ? "断开连接" : "连接 VPN"
    );
    document.querySelectorAll("[data-vpn-mode]").forEach((button) => {
      button.classList.toggle(
        "active",
        button.dataset.vpnMode === ui.vpnMode
      );
      button.disabled = ui.vpnBusy;
    });
    els.vpnNodesRefreshBtn.disabled =
      ui.vpnBusy || Boolean(gateway.nodes_updating);
    els.vpnLatencyBtn.disabled =
      ui.vpnBusy || Boolean(gateway.latency_testing);
    els.vpnLogoutBtn.disabled = ui.vpnBusy;
    renderVpnNodes(gateway);
  }

  async function loadVpnGateway(force = false) {
    if (ui.vpnLoading) return;
    if (force) ui.vpnError = "";
    ui.vpnLoading = true;
    renderVpnPage();
    try {
      const response = await api("/api/vpn/status", "GET");
      adoptVpnGateway(response.gateway || null);
      ui.vpnError = "";
    } catch (error) {
      ui.vpnError = error.message || "无法读取蓝海加速状态";
    } finally {
      ui.vpnLoading = false;
      renderVpnPage();
    }
  }

  async function runVpnAction(path, body, successMessage) {
    if (ui.vpnBusy) return false;
    ui.vpnBusy = true;
    ui.vpnError = "";
    renderVpnPage();
    try {
      const response = await api(path, "POST", body || {});
      adoptVpnGateway(response.gateway || null);
      if (successMessage) toast(successMessage);
      return true;
    } catch (error) {
      ui.vpnError = error.message || "蓝海加速操作失败";
      toast(ui.vpnError, "error");
      return false;
    } finally {
      ui.vpnBusy = false;
      renderVpnPage();
    }
  }

  function rememberedVpnEmail() {
    try {
      return window.localStorage.getItem("spanRelay.vpnEmail") || "";
    } catch (_error) {
      return "";
    }
  }

  async function loginVpnGateway(event) {
    event.preventDefault();
    if (ui.vpnBusy) return;
    const email = els.vpnEmailInput.value.trim();
    const password = els.vpnPasswordInput.value;
    if (!email || !password) {
      ui.vpnLoginError = "请输入蓝海加速账号邮箱和密码";
      renderVpnPage();
      return;
    }
    ui.vpnBusy = true;
    ui.vpnLoginError = "";
    renderVpnPage();
    try {
      const response = await api("/api/vpn/login", "POST", {
        email,
        password,
      });
      adoptVpnGateway(response.gateway || null);
      if (ui.vpnAutoConnect) maybeAutoConnectVpn(true);
      try {
        if (els.vpnRememberAccount.checked) {
          window.localStorage.setItem("spanRelay.vpnEmail", email);
        } else {
          window.localStorage.removeItem("spanRelay.vpnEmail");
        }
      } catch (_error) {
        // Remembering the account is a convenience only.
      }
      toast("蓝海加速账号已登录");
    } catch (error) {
      ui.vpnLoginError = error.message || "蓝海加速账号登录失败";
    } finally {
      els.vpnPasswordInput.value = "";
      ui.vpnBusy = false;
      renderVpnPage();
    }
  }

  async function toggleVpnConnection() {
    if (!ui.vpn || ui.vpnBusy) return;
    if (
      ui.vpn.connection &&
      (ui.vpn.connection.connected || ui.vpn.connection.connecting)
    ) {
      await runVpnAction(
        "/api/vpn/disconnect",
        {},
        "蓝海加速 VPN 已断开"
      );
      return;
    }
    const node = resolvedVpnNodeId(ui.vpn);
    if (!node) {
      toast("请先选择蓝海加速节点", "error");
      return;
    }
    await runVpnAction(
      "/api/vpn/connect",
      { node, mode: ui.vpnMode || "rule", tun: true },
      "蓝海加速 VPN 已连接"
    );
  }

  async function selectVpnNode(nodeId) {
    if (!ui.vpn || ui.vpnBusy) return;
    ui.vpnSelectedNode = String(nodeId || "");
    renderVpnPage();
    if (ui.vpn.connection && ui.vpn.connection.connected) {
      const node = resolvedVpnNodeId(ui.vpn);
      if (node) {
        await runVpnAction(
          "/api/vpn/connect",
          { node, mode: ui.vpnMode || "rule", tun: true },
          "蓝海加速节点已切换"
        );
      }
    }
  }

  async function setVpnMode(mode) {
    if (!ui.vpn || ui.vpnBusy) return;
    if (!["rule", "global"].includes(mode)) return;
    ui.vpnMode = mode;
    ui.vpnModeTouched = true;
    renderVpnPage();
    if (ui.vpn.connection && ui.vpn.connection.connected) {
      const node = resolvedVpnNodeId(ui.vpn);
      if (node) {
        await runVpnAction(
          "/api/vpn/connect",
          { node, mode, tun: true },
          "蓝海加速路由模式已切换"
        );
      }
    }
  }

  async function openVpnRegistrationPage() {
    try {
      const response = await api(
        "/api/vpn/open-registration",
        "POST",
        {}
      );
      if (!response.opened) {
        toast("无法打开蓝海加速账号注册页面", "error");
      }
    } catch (error) {
      toast(error.message || "无法打开蓝海加速页面", "error");
    }
  }

  async function openVpnOfficialSite() {
    try {
      const response = await api(
        "/api/vpn/open-official-site",
        "POST",
        {}
      );
      if (!response.opened) {
        toast("无法打开蓝海加速官网", "error");
      }
    } catch (error) {
      toast(error.message || "无法打开蓝海加速官网", "error");
    }
  }

  function setVpnSettingsBusy(busy, loading = false) {
    [
      els.vpnSettingAutoConnect,
      els.vpnSettingKeepConnected,
      els.vpnSettingLanShare,
      els.vpnSettingLanPort,
      els.vpnSettingRules,
      els.vpnSettingChainEnabled,
      els.vpnSettingChains,
      els.vpnSaveSettingsBtn,
    ].forEach((element) => {
      element.disabled = busy || loading;
    });
    els.vpnSaveSettingsBtn.textContent = tr(
      loading
        ? "正在读取 VPN 设置…"
        : busy
          ? "正在保存 VPN 设置…"
          : "保存 VPN 设置"
    );
  }

  function fillVpnSettingsForm() {
    const vpnSettings = ui.vpnSettings || {};
    const advanced = vpnSettings.advanced || {};
    els.vpnSettingAutoConnect.checked = Boolean(ui.vpnAutoConnect);
    els.vpnSettingKeepConnected.checked = Boolean(
      vpnSettings.keep_connected
    );
    els.vpnSettingKeepConnected.disabled = !vpnSettings.keep_connected_supported;
    els.vpnSettingLanShare.checked = Boolean(advanced.lan_share);
    els.vpnSettingLanPort.value = String(
      advanced.lan_port || 7890
    );
    els.vpnSettingRules.value = JSON.stringify(
      Array.isArray(advanced.custom_rules) ? advanced.custom_rules : [],
      null,
      2
    );
    els.vpnSettingChainEnabled.checked = Boolean(
      advanced.chain_enabled
    );
    els.vpnSettingChains.value = JSON.stringify(
      Array.isArray(advanced.chains) ? advanced.chains : [],
      null,
      2
    );
  }

  async function openVpnSettingsModal() {
    els.vpnSettingsModal.hidden = false;
    els.vpnSettingsError.hidden = true;
    els.vpnSettingsError.textContent = "";
    ui.vpnSettingsLoading = true;
    setVpnSettingsBusy(false, true);
    try {
      const response = await api("/api/vpn/settings", "GET");
      ui.vpnSettings = response.vpn_settings || {};
      fillVpnSettingsForm();
    } catch (error) {
      els.vpnSettingsError.textContent =
        error.message || "无法读取 VPN 设置";
      els.vpnSettingsError.hidden = false;
    } finally {
      ui.vpnSettingsLoading = false;
      setVpnSettingsBusy(false);
      if (ui.vpnSettings) fillVpnSettingsForm();
    }
  }

  function closeVpnSettingsModal() {
    if (ui.vpnSettingsSaving) return;
    els.vpnSettingsModal.hidden = true;
  }

  function parseVpnSettingsArray(raw, label) {
    const text = String(raw || "").trim() || "[]";
    let parsed;
    try {
      parsed = JSON.parse(text);
    } catch (_error) {
      throw new Error(`${label}不是合法的 JSON`);
    }
    if (!Array.isArray(parsed)) {
      throw new Error(`${label}必须是 JSON 数组`);
    }
    return parsed;
  }

  async function saveVpnSettings() {
    if (ui.vpnSettingsSaving || ui.vpnSettingsLoading) return;
    els.vpnSettingsError.hidden = true;
    let lanPort;
    let customRules;
    let chains;
    try {
      lanPort = Number(els.vpnSettingLanPort.value);
      if (!Number.isInteger(lanPort) || lanPort < 1024 || lanPort > 65535) {
        throw new Error("局域网共享端口必须在 1024 到 65535 之间");
      }
      customRules = parseVpnSettingsArray(
        els.vpnSettingRules.value,
        "路由规则"
      );
      chains = parseVpnSettingsArray(
        els.vpnSettingChains.value,
        "链式代理配置"
      );
    } catch (error) {
      els.vpnSettingsError.textContent = error.message;
      els.vpnSettingsError.hidden = false;
      return;
    }
    ui.vpnSettingsSaving = true;
    setVpnSettingsBusy(true);
    try {
      const settingsResponse = await api("/api/settings", "PUT", {
        language: ui.language,
        vpn_auto_connect: els.vpnSettingAutoConnect.checked,
      });
      ui.vpnAutoConnect = Boolean(
        settingsResponse.settings &&
          settingsResponse.settings.vpn_auto_connect
      );
      const response = await api("/api/vpn/settings", "POST", {
        settings: {
          keep_connected: els.vpnSettingKeepConnected.checked,
          lan_share: els.vpnSettingLanShare.checked,
          lan_port: lanPort,
          custom_rules: customRules,
          chain_enabled: els.vpnSettingChainEnabled.checked,
          chains,
        },
      });
      ui.vpnSettings = response.vpn_settings || ui.vpnSettings;
      fillVpnSettingsForm();
      ui.vpnSettingsSaving = false;
      els.vpnSettingsModal.hidden = true;
      toast("VPN 设置已保存");
    } catch (error) {
      els.vpnSettingsError.textContent =
        error.message || "保存 VPN 设置失败";
      els.vpnSettingsError.hidden = false;
    } finally {
      ui.vpnSettingsSaving = false;
      setVpnSettingsBusy(false);
    }
  }

  async function maybeAutoConnectVpn(force = false) {
    if (!ui.vpnAutoConnect) return;
    if (ui.vpnAutoConnectChecked && !force) return;
    ui.vpnAutoConnectChecked = true;
    try {
      const response = await api("/api/vpn/status", "GET");
      const gateway = response.gateway || {};
      adoptVpnGateway(gateway);
      if (
        !gateway.authenticated ||
        (gateway.connection &&
          (gateway.connection.connected ||
            gateway.connection.connecting)) ||
        !Array.isArray(gateway.nodes) ||
        !gateway.nodes.length
      ) {
        return;
      }
      const connection = gateway.connection || {};
      const lastNode = gateway.nodes.some(
        (node) => node.id === connection.node
      )
        ? connection.node
        : resolvedVpnNodeId(gateway);
      if (!lastNode) return;
      const connected = await api("/api/vpn/connect", "POST", {
        node: lastNode,
        mode:
          connection.mode === "global" ? "global" : "rule",
        tun: true,
      });
      adoptVpnGateway(connected.gateway || gateway);
    } catch (_error) {
      // Auto-connect is best effort and must not block application startup.
    }
  }

  function formatVpnDuration(value) {
    let timestamp = Number(value);
    if (!Number.isFinite(timestamp) || timestamp <= 0) return "00:00";
    if (timestamp < 1e12) timestamp *= 1000;
    const seconds = Math.max(0, Math.floor((Date.now() - timestamp) / 1000));
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const remainder = seconds % 60;
    const pad = (part) => String(part).padStart(2, "0");
    return hours > 0
      ? `${hours}:${pad(minutes)}:${pad(remainder)}`
      : `${pad(minutes)}:${pad(remainder)}`;
  }

  function renderVpnActivity() {
    const query = ui.vpnConnectionSearch.trim().toLowerCase();
    const connections = Array.isArray(ui.vpnConnections)
      ? ui.vpnConnections
      : [];
    const filtered = query
      ? connections.filter((item) =>
          [
            item.host,
            item.process,
            item.protocol,
            item.network,
            item.route,
          ].some((value) =>
            String(value || "").toLowerCase().includes(query)
          )
        )
      : connections;
    els.vpnActivityCount.textContent = String(
      query ? filtered.length : connections.length
    );
    els.vpnActivityMessage.hidden = !ui.vpnConnectionsError;
    els.vpnActivityMessage.textContent = ui.vpnConnectionsError || "";
    els.vpnActivityRefreshBtn.disabled = ui.vpnConnectionsLoading;
    els.vpnActivityCloseAllBtn.disabled =
      !connections.length ||
      Boolean(ui.vpnConnectionBusyId) ||
      ui.vpnConnectionsLoading;
    els.vpnActivityList.replaceChildren();
    els.vpnActivityEmpty.hidden = filtered.length > 0;

    filtered.forEach((connection) => {
      const row = document.createElement("div");
      row.className = "vpn-activity-row";
      const main = document.createElement("div");
      main.className = "vpn-activity-main";
      const host = document.createElement("strong");
      host.textContent = connection.host || "未知目标";
      const detail = document.createElement("small");
      const protocol = String(
        connection.protocol || connection.network || ""
      ).toUpperCase();
      detail.textContent = [
        connection.process || "未知应用",
        protocol || "TCP",
        formatVpnDuration(connection.created_at),
      ].join(" · ");
      main.append(host, detail);
      const route = document.createElement("div");
      route.className = "vpn-activity-route";
      route.textContent = connection.route || "直连";
      const speed = document.createElement("div");
      speed.className = "vpn-activity-speed";
      speed.textContent =
        `↓ ${formatVpnRate(connection.download)} ` +
        `↑ ${formatVpnRate(connection.upload)}`;
      const close = document.createElement("button");
      close.type = "button";
      close.className = "vpn-activity-close";
      close.textContent = "关闭";
      close.disabled = Boolean(ui.vpnConnectionBusyId);
      close.addEventListener("click", () =>
        closeVpnConnection(connection.id)
      );
      row.append(main, route, speed, close);
      els.vpnActivityList.append(row);
    });
  }

  async function loadVpnConnections(force = false) {
    if (ui.vpnConnectionsLoading) return;
    if (force) ui.vpnConnectionsError = "";
    ui.vpnConnectionsLoading = true;
    renderVpnActivity();
    try {
      const response = await api("/api/vpn/connections", "GET");
      ui.vpnConnections = Array.isArray(response.connections)
        ? response.connections
        : [];
      ui.vpnConnectionsError = "";
    } catch (error) {
      ui.vpnConnectionsError =
        error.message || "无法读取蓝海加速连接活动";
    } finally {
      ui.vpnConnectionsLoading = false;
      renderVpnActivity();
    }
  }

  async function closeVpnConnection(connectionId) {
    if (!connectionId || ui.vpnConnectionBusyId) return;
    ui.vpnConnectionBusyId = String(connectionId);
    ui.vpnConnectionsError = "";
    renderVpnActivity();
    try {
      const response = await api(
        "/api/vpn/connections/close",
        "POST",
        { id: connectionId }
      );
      ui.vpnConnections = Array.isArray(response.connections)
        ? response.connections
        : ui.vpnConnections.filter((item) => item.id !== connectionId);
    } catch (error) {
      ui.vpnConnectionsError =
        error.message || "关闭蓝海加速连接失败";
    } finally {
      ui.vpnConnectionBusyId = "";
      renderVpnActivity();
    }
  }

  async function closeAllVpnConnections() {
    if (!ui.vpnConnections.length || ui.vpnConnectionBusyId) return;
    const confirmed = window.confirm(
      tr("确定关闭当前全部连接吗？VPN 会保持开启，应用可能自动重新连接。")
    );
    if (!confirmed) return;
    ui.vpnConnectionBusyId = "__all__";
    ui.vpnConnectionsError = "";
    renderVpnActivity();
    try {
      const response = await api(
        "/api/vpn/connections/close-all",
        "POST",
        {}
      );
      ui.vpnConnections = Array.isArray(response.connections)
        ? response.connections
        : [];
      toast("已关闭当前全部连接");
    } catch (error) {
      ui.vpnConnectionsError =
        error.message || "关闭全部蓝海加速连接失败";
    } finally {
      ui.vpnConnectionBusyId = "";
      renderVpnActivity();
    }
  }

  function renderAll() {
    els.app.classList.toggle(
      "vpn-view",
      ui.page === "vpn" || ui.page === "vpn-activity"
    );
    els.modelsPage.hidden = ui.page !== "models";
    els.providersPage.hidden = ui.page !== "providers";
    els.vpnPage.hidden = ui.page !== "vpn";
    els.vpnActivityPage.hidden = ui.page !== "vpn-activity";
    els.usagePage.hidden = ui.page !== "usage";
    els.sponsorPage.hidden = ui.page !== "sponsor";
    els.helpPage.hidden = ui.page !== "help";
    els.settingsPage.hidden = ui.page !== "settings";
    document.querySelectorAll(".nav-item").forEach((button) => {
      button.classList.toggle("active", button.dataset.page === ui.page);
    });
    document.querySelectorAll("[data-settings-panel]").forEach((button) => {
      const active = button.dataset.settingsPanel === ui.settingsPanel;
      button.classList.toggle("active", active);
      button.setAttribute("aria-current", active ? "page" : "false");
    });
    document.querySelectorAll("[data-settings-content]").forEach((panel) => {
      panel.hidden = panel.dataset.settingsContent !== ui.settingsPanel;
    });
    document.querySelectorAll("[data-help-panel]").forEach((button) => {
      const active = button.dataset.helpPanel === ui.helpPanel;
      button.classList.toggle("active", active);
      button.setAttribute("aria-current", active ? "page" : "false");
    });
    document.querySelectorAll("[data-help-content]").forEach((panel) => {
      panel.hidden = panel.dataset.helpContent !== ui.helpPanel;
    });
    els.pageTitle.textContent = {
      models: "模型",
      providers: "服务商",
      vpn: "VPN 网关",
      "vpn-activity": "连接活动",
      usage: "用量统计",
      sponsor: "赞助与支持",
      help: "帮助与反馈",
      settings: "设置",
    }[ui.page] || "模型";
    els.pageTitle.textContent = tr(els.pageTitle.textContent);
    renderTopStatus();
    renderCodexEnvironment();
    renderProvidersPage();
    renderModelsPage();
    renderVpnPage();
    renderVpnActivity();
    renderUsagePage();
    renderAutoStartSetting();
    applyLanguageToDom();
    applyAppearanceToDom();
  }

  function setPage(page) {
    ui.page = ["providers", "vpn", "vpn-activity", "usage", "sponsor", "help", "settings"].includes(page)
      ? page
      : "models";
    history.replaceState(null, "", `#${ui.page}`);
    renderAll();
    if (ui.page === "usage") loadUsage(false);
    if (ui.page === "vpn") loadVpnGateway(false);
    if (ui.page === "vpn-activity") loadVpnConnections(true);
    if (ui.page === "models") refreshStateIfClean();
  }

  function validateResponsesUrl(value) {
    const raw = String(value || "").trim();
    if (!raw) return "请输入 API Base URL";
    let parsed;
    try {
      parsed = new URL(raw);
    } catch (_error) {
      return "请输入完整、合法的 URL";
    }
    if (!["http:", "https:"].includes(parsed.protocol)) return "URL 只支持 http:// 或 https://";
    if (!parsed.hostname) return "URL 缺少主机名";
    if (parsed.username || parsed.password) return "URL 不能包含用户名或密码，密钥请填写在 API Key 中";
    if (parsed.search || parsed.hash) return "URL 不能包含查询参数或 # 片段";
    if (!parsed.pathname.replace(/\/+$/, "").endsWith("/responses")) {
      return "API Base URL 必须是完整的 Responses API 地址，并以 /responses 结尾";
    }
    if (ui.runtime.relay_base_url) {
      const relay = new URL(ui.runtime.relay_base_url);
      if (parsed.hostname === relay.hostname && parsed.port === relay.port) {
        return "第三方 URL 不能指向 Span Relay 自身";
      }
    }
    return "";
  }

  function updateProviderUrlState() {
    if (!ui.providerModal) return;
    const message = validateResponsesUrl(ui.providerModal.draft.base_url);
    els.providerUrl.classList.toggle("invalid", Boolean(message));
    els.providerUrlError.hidden = !message;
    els.providerUrlError.textContent = tr(message);
    const nameOk = Boolean(ui.providerModal.draft.name.trim());
    els.finishProviderBtn.disabled = Boolean(message) || !nameOk;
    els.modalAddModelBtn.disabled = Boolean(message);
  }

  function invalidateModel(model, message = "配置已变更，需要重新测试") {
    model.enabled = false;
    model.auto_disabled = false;
    model.auto_disabled_reason = "";
    model.verification = {
      status: "pending",
      tested_at: null,
      latency_ms: null,
      message,
    };
    model.verification_token = "";
  }

  function invalidateProviderDraft(provider, message = "服务商配置已变更，需要重新测试") {
    provider.models.forEach((model) => invalidateModel(model, message));
  }

  function openProviderModal(provider = null) {
    const isNew = !provider;
    const draft = isNew
      ? providerDraft({ name: "", base_url: "", models: [] })
      : cloneProvider(provider);
    ui.providerModal = { isNew, originalCid: provider ? provider._cid : null, draft };
    ui.revealKey = false;
    els.providerModalTitle.textContent = tr(isNew ? "添加服务商" : "配置服务商");
    els.providerName.value = draft.name;
    els.providerUrl.value = draft.base_url;
    els.providerKey.value = draft.api_key;
    els.providerKey.type = "password";
    els.toggleKeyBtn.textContent = tr("显示");
    els.providerKey.placeholder = draft.has_key
      ? tf("已保存 {hint}，留空保持不变", { hint: draft.key_hint })
      : "sk-…";
    els.clearKeyBtn.hidden = !draft.has_key;
    els.clearKeyBtn.textContent = tr(draft.clear_key ? "取消移除" : "移除密钥");
    els.keyHelp.textContent = draft.has_key
      ? tr("修改 URL 或密钥后，该服务商的所有模型都需要重新测试。")
      : tr("Span Relay 使用 Bearer 鉴权调用该上游。");
    els.deleteProviderBtn.hidden = isNew;
    renderProviderModalModels();
    updateProviderUrlState();
    els.providerModal.hidden = false;
    window.setTimeout(() => els.providerName.focus(), 0);
  }

  function closeProviderModal() {
    ui.providerModal = null;
    els.providerModal.hidden = true;
  }

  function renderProviderModalModels() {
    if (!ui.providerModal) return;
    const models = ui.providerModal.draft.models;
    els.modalModelsEmpty.hidden = models.length !== 0;
    els.modalModelList.hidden = models.length === 0;
    els.modalModelList.innerHTML = models
      .map((model) => {
        const status = statusLabel(model);
        return `
          <div class="modal-model-row" data-model-cid="${esc(model._cid)}">
            <div class="modal-model-copy">
              <strong>${esc(model.display_name || model.id || tr("未命名模型"))}</strong>
              <code>${esc(model.id)} · ${esc(modalityLabel(model))}</code>
            </div>
            <span class="status-pill ${status.kind}">${status.text}</span>
            <span class="quota-pill ${quotaExhausted(model) ? "exhausted" : model.token_quota !== "" ? "available" : "unlimited"}">${esc(quotaLabel(model, true))}</span>
            <button class="row-action" type="button" data-action="edit-modal-model">${tr("配置")}</button>
          </div>`;
      })
      .join("");
  }

  function finishProviderModal() {
    if (!ui.providerModal) return;
    const draft = ui.providerModal.draft;
    draft.name = draft.name.trim();
    draft.base_url = draft.base_url.trim();
    const urlError = validateResponsesUrl(draft.base_url);
    if (!draft.name) {
      toast("请填写服务商名称", "error");
      return;
    }
    if (urlError) {
      toast(urlError, "error");
      return;
    }
    if (ui.providerModal.isNew) {
      ui.draft.providers.push(draft);
    } else {
      const index = ui.draft.providers.findIndex(
        (provider) => provider._cid === ui.providerModal.originalCid
      );
      if (index >= 0) ui.draft.providers[index] = draft;
    }
    ui.draft.auto_dispatch = ui.draft.auto_dispatch.filter((route) =>
      ui.draft.providers.some(
        (provider) =>
          provider.id === route.provider_id &&
          provider.models.some((model) => model.id === route.model_id)
      )
    );
    if (
      ui.draft.active_model &&
      ui.draft.active_model !== AUTO_DISPATCH_ID &&
      !allModels().some(({ model }) => model.id === ui.draft.active_model)
    ) {
      ui.draft.active_model = preferredFallbackActive();
    } else if (
      ui.draft.active_model === AUTO_DISPATCH_ID &&
      !autoDispatchAvailable()
    ) {
      ui.draft.active_model = preferredFallbackActive();
    }
    closeProviderModal();
    markChanged();
    renderAll();
  }

  function deleteProvider() {
    if (!ui.providerModal) return;
    const draft = ui.providerModal.draft;
    if (ui.providerModal.isNew) {
      closeProviderModal();
      return;
    }
    if (!window.confirm(tf("移除服务商“{name}”及其模型配置？", {
      name: draft.name || tr("未命名服务商"),
    }))) return;
    const index = ui.draft.providers.findIndex(
      (provider) => provider._cid === ui.providerModal.originalCid
    );
    if (index >= 0) {
      const removedProviderId = ui.draft.providers[index].id;
      const removedIds = new Set(ui.draft.providers[index].models.map((model) => model.id));
      ui.draft.providers.splice(index, 1);
      ui.draft.auto_dispatch = ui.draft.auto_dispatch.filter(
        (route) => route.provider_id !== removedProviderId
      );
      if (removedIds.has(ui.draft.active_model)) {
        ui.draft.active_model = preferredFallbackActive();
      } else if (
        ui.draft.active_model === AUTO_DISPATCH_ID &&
        !autoDispatchAvailable()
      ) {
        ui.draft.active_model = preferredFallbackActive();
      }
    }
    closeProviderModal();
    markChanged();
    renderAll();
  }

  function providerContextForModelModal() {
    if (ui.providerModal) return ui.providerModal.draft;
    if (!ui.modelModal) return null;
    return ui.draft.providers.find(
      (provider) => provider._cid === ui.modelModal.providerCid
    ) || null;
  }

  function defaultTestRequest(upstreamId) {
    return {
      model: upstreamId || "",
      instructions: "You are a helpful assistant.",
      input: "OK",
      max_output_tokens: 1,
      reasoning: { effort: "none" },
      stream: false,
    };
  }

  function highlightCode(code) {
    return String(code || "")
      .split("\n")
      .map((line) => {
        if (line.trimStart().startsWith("#")) {
          return `<span class="code-comment">${esc(line)}</span>`;
        }
        let highlighted = esc(line);
        highlighted = highlighted.replace(
          /(&quot;.*?&quot;|&#39;.*?&#39;)/g,
          '<span class="code-string">$1</span>'
        );
        highlighted = highlighted.replace(
          /(^|\s)(--?[A-Za-z][\w-]*)/g,
          '$1<span class="code-flag">$2</span>'
        );
        return highlighted;
      })
      .join("\n");
  }

  function renderRequestDoc() {
    if (!ui.modelModal) return;
    const provider = providerContextForModelModal();
    if (!provider) return;
    const payload =
      ui.modelModal.requestPayload ||
      defaultTestRequest(ui.modelModal.draft.id);
    const endpoint = provider.base_url || "https://api.example.com/v1/responses";
    const body = JSON.stringify(payload, null, 2);
    const sharedComments = [
      `# ${tr("Responses API 可用性测试示例")}`,
      `# 1. ${tr("此测试直接发往上游，model 使用“模型标识”值；Codex 转发时会先使用组合模型标识，再由 Span Relay 改写。")}`,
      `# 2. ${tr("Authorization 由 Span Relay 在服务端读取密钥并注入，页面不会显示真实 Key。")}`,
      `# 3. ${tr("默认使用最小 input、1 个输出 token 和 reasoning=none，避免等待完整推理。")}`,
      `# 4. ${tr("若上游不支持关闭思考或 reasoning 参数，Span Relay 会自动移除 reasoning 后重试一次。")}`,
    ];
    const code = [
      ...sharedComments,
      `curl -X POST '${endpoint}' \\`,
      `  -H 'Authorization: Bearer <${tr("由 Span Relay 注入的 API Key")}>' \\`,
      "  -H 'Content-Type: application/json' \\",
      `  -d '${body}'`,
    ].join("\n");
    els.testRequestCode.innerHTML = highlightCode(code);
  }

  function prettyBody(text) {
    if (!text) return "";
    try {
      return JSON.stringify(JSON.parse(text), null, 2);
    } catch (_error) {
      return text;
    }
  }

  function openModelModal(provider, model = null, fromProviderModal = false) {
    const draft = model
      ? modelDraft(model)
      : modelDraft({
          id: "",
          display_name: "",
          context_window: 128000,
          modality: "text",
        });
    ui.modelModal = {
      providerCid: provider._cid,
      fromProviderModal,
      originalCid: model ? model._cid : null,
      draft,
      testing: false,
      sentRequest: null,
      response: null,
      requestPayload: defaultTestRequest(draft.id),
      resultMessage: "",
    };
    els.modelModalTitle.textContent = tr(model ? "配置模型" : "添加模型");
    els.modelModalProvider.textContent = `${provider.name || tr("未命名服务商")} · ${provider.base_url || tr("URL 未填写")}`;
    els.modelTestEndpoint.textContent = provider.base_url || tr("尚未填写 URL");
    els.modelPublicId.value = draft.id;
    els.modelDisplayName.value = draft.display_name;
    els.modelContextWindow.value = draft.context_window;
    els.modelModality.value = draft.modality;
    els.modelTokenQuota.value = draft.token_quota;
    els.deleteModelBtn.hidden = !model;
    els.resetQuotaBtn.hidden = !model;
    els.resetQuotaBtn.classList.remove("active");
    els.resetQuotaBtn.textContent = tr("重置已用");
    if (model && model.quota_status === "blocked") {
      els.modelQuotaHelp.textContent = tf("当前被标记为“上游无额度”：{reason}。点击“重置已用”并保存可清除标记。", {
        reason: tr(model.quota_blocked_reason || "上游返回无额度"),
      });
    } else if (model && model.token_quota !== "") {
      els.modelQuotaHelp.textContent = tf("当前周期已用 {used}，剩余 {remaining} Token。修改额度或重置后会开启新周期。", {
        used: formatInteger(model.quota_used_tokens),
        remaining: formatInteger(model.quota_remaining_tokens),
      });
    } else if (model) {
      els.modelQuotaHelp.textContent = tf("当前周期已用 {used} Token，当前不限额度。点击“重置已用”可清除上游无额度标记并开启新周期。", {
        used: formatInteger(model.quota_used_tokens),
      });
    } else {
      els.modelQuotaHelp.textContent = tr("留空表示不限额度。设置后按该周期内上游返回的总 Token 扣减，剩余为 0 时标记为“无额度”。");
    }
    resetTestOutput();
    renderRequestDoc();
    renderModelModalStatus();
    els.modelModal.hidden = false;
    window.setTimeout(() => {
      (draft.id ? els.modelDisplayName : els.modelPublicId).focus();
    }, 0);
  }

  function resetTestOutput() {
    if (!ui.modelModal) return;
    ui.modelModal.sentRequest = null;
    ui.modelModal.response = null;
    ui.modelModal.resultMessage = "";
    els.testRequestSent.textContent = tr("发送测试请求后显示");
    els.testResponseMeta.textContent = tr("尚未发送");
    els.testResponseBody.textContent = tr("发送测试请求后，这里会显示上游返回的状态和内容。");
    els.testResultBanner.hidden = true;
    els.testResultBanner.className = "test-result";
  }

  function renderModelModalStatus() {
    if (!ui.modelModal) return;
    els.saveModelBtn.disabled = false;
    els.modelSaveHint.textContent = tr("保存后模型默认关闭，开启时会弹窗进行检测");
  }

  function closeModelModal() {
    ui.modelModal = null;
    els.modelModal.hidden = true;
  }

  function autoTargetCandidates() {
    const selected = new Set(
      (ui.autoModal ? ui.autoModal.routes : []).map(
        (route) => `${route.provider_id}\u001f${route.model_id}`
      )
    );
    return allModels().filter(
      ({ provider, model }) =>
        provider.id &&
        model.enabled &&
        isVerified(model) &&
        !selected.has(`${provider.id}\u001f${model.id}`)
    );
  }

  function renderAutoDispatchModal() {
    if (!ui.autoModal) return;
    const candidates = autoTargetCandidates();
    els.autoTargetSelect.innerHTML = candidates.length
      ? candidates
          .map(
            ({ provider, model }) =>
              `<option value="${esc(JSON.stringify([provider.id, model.id]))}">${esc(tf("{provider} · {model}（{id}，{quota}）", {
                provider: provider.name,
                model: model.display_name || model.id,
                id: model.id,
                quota: quotaLabel(model, true),
              }))}</option>`
          )
          .join("")
      : `<option value="">${esc(tr("没有可添加的模型"))}</option>`;
    els.addAutoRouteBtn.disabled = !candidates.length;
    const routes = ui.autoModal.routes;
    els.autoRouteEmpty.hidden = routes.length !== 0;
    els.autoRouteList.innerHTML = routes
      .map((route, index) => {
        const provider = ui.draft.providers.find(
          (item) => item.id === route.provider_id
        );
        const model = provider && provider.models.find(
          (item) => item.id === route.model_id
        );
        if (!provider || !model) {
          return `
            <div class="auto-route-row" data-auto-index="${index}">
              <span class="auto-route-order">${index + 1}</span>
              <div class="auto-route-copy">
                <strong>${tr("模型已不存在")}</strong>
                <small>${esc(route.provider_id)} / ${esc(route.model_id)}</small>
              </div>
              <div class="auto-route-actions">
                <button class="row-action" type="button" data-action="auto-up" ${index === 0 ? "disabled" : ""}>${tr("上移")}</button>
                <button class="row-action" type="button" data-action="auto-down" ${index === routes.length - 1 ? "disabled" : ""}>${tr("下移")}</button>
                <button class="row-action remove" type="button" data-action="auto-remove">${tr("移除")}</button>
              </div>
            </div>`;
        }
        const eligible = model.enabled && isVerified(model);
        const quotaText = quotaExhausted(model)
          ? quotaLabel(model, true)
          : eligible
            ? quotaLabel(model, true)
            : tr("当前不可调用");
        return `
          <div class="auto-route-row" data-auto-index="${index}">
            <span class="auto-route-order">${index + 1}</span>
            <div class="auto-route-copy">
              <strong>${esc(model.display_name || model.id)}</strong>
              <small>${esc(provider.name)} · ${esc(model.id)} · ${esc(modalityLabel(model))} · ${esc(quotaText)}</small>
            </div>
            <div class="auto-route-actions">
              <button class="row-action" type="button" data-action="auto-up" ${index === 0 ? "disabled" : ""}>${tr("上移")}</button>
              <button class="row-action" type="button" data-action="auto-down" ${index === routes.length - 1 ? "disabled" : ""}>${tr("下移")}</button>
              <button class="row-action remove" type="button" data-action="auto-remove">${tr("移除")}</button>
            </div>
          </div>`;
      })
      .join("");
    applyLanguageToDom();
  }

  function openAutoDispatchModal() {
    ui.autoModal = {
      routes: deepClone(ui.draft.auto_dispatch || []),
    };
    renderAutoDispatchModal();
    els.autoDispatchModal.hidden = false;
  }

  function closeAutoDispatchModal() {
    ui.autoModal = null;
    els.autoDispatchModal.hidden = true;
  }

  function saveAutoDispatchModal() {
    if (!ui.autoModal) return;
    const hadRoutes = (ui.draft.auto_dispatch || []).length > 0;
    ui.draft.auto_dispatch = deepClone(ui.autoModal.routes);
    if (!hadRoutes && ui.draft.auto_dispatch.length && autoDispatchAvailable()) {
      ui.draft.active_model = AUTO_DISPATCH_ID;
    }
    if (ui.draft.active_model === AUTO_DISPATCH_ID && !autoDispatchAvailable()) {
      const next = allModels().find(
        ({ model }) => model.enabled && isVerified(model)
      );
      ui.draft.active_model = next ? next.model.id : null;
    }
    closeAutoDispatchModal();
    markChanged();
    renderAll();
  }

  function invalidateModelInModal(message) {
    if (!ui.modelModal) return;
    ui.modelModal.draft.enabled = false;
    ui.modelModal.draft.verification = defaultVerification(message);
    ui.modelModal.draft.verification_token = "";
    ui.modelModal.resultMessage = "";
    resetTestOutput();
    renderModelModalStatus();
  }

  function validateModelFields(provider, model) {
    const urlError = validateResponsesUrl(provider.base_url);
    if (urlError) return urlError;
    const id = model.id.trim();
    if (!id) return "请填写模型标识";
    if (/\s/.test(id)) return "模型标识不能包含空白字符";
    const context = Number(model.context_window);
    if (!Number.isInteger(context) || context < 4096 || context > 10000000) {
      return "上下文窗口需在 4096 到 10000000 之间";
    }
    if (model.token_quota !== "" && model.token_quota != null) {
      const quota = Number(model.token_quota);
      if (!Number.isInteger(quota) || quota < 0 || quota > 1000000000000000) {
        return "Token 可用额度必须是 0 到 1000000000000000 之间的整数";
      }
    }
    return "";
  }

  function candidateProvidersForDuplicateCheck() {
    if (ui.providerModal) {
      return [
        ...ui.draft.providers.filter(
          (provider) => provider._cid !== ui.providerModal.originalCid
        ),
        ui.providerModal.draft,
      ];
    }
    return ui.draft.providers;
  }

  function withTimeout(promise, timeoutMs, message) {
    return new Promise((resolve, reject) => {
      const timer = window.setTimeout(() => reject(new Error(message)), timeoutMs);
      promise.then(
        (value) => {
          window.clearTimeout(timer);
          resolve(value);
        },
        (error) => {
          window.clearTimeout(timer);
          reject(error);
        }
      );
    });
  }

  async function sendModelTest() {
    if (!ui.modelModal || ui.modelModal.testing) return;
    const provider = providerContextForModelModal();
    const model = ui.modelModal.draft;
    if (!provider) return;
    const validation = validateModelFields(provider, model);
    if (validation) {
      toast(validation, "error");
      return;
    }
    const requestPayload = deepClone(ui.modelModal.requestPayload);
    ui.modelModal.testing = true;
    renderModelModalStatus();
    try {
      const response = await withTimeout(api("/api/test-model", "POST", {
        provider: {
          id: provider.id || undefined,
          name: provider.name.trim(),
          base_url: provider.base_url.trim(),
          api_key: provider.api_key || "",
          clear_key: Boolean(provider.clear_key),
        },
        model: {
          id: model.id.trim(),
          display_name: model.display_name.trim() || model.id.trim(),
          context_window: Number(model.context_window),
          modality: model.modality,
        },
        request: requestPayload,
      }), 25000, tr("测试超过 25 秒仍未返回，已停止等待"));
      if (!ui.modelModal) return;
      ui.modelModal.testing = false;
      const result = response.verification;
      ui.modelModal.sentRequest = result.request || requestPayload;
      ui.modelModal.response = result.response || null;
      if (Array.isArray(result.attempts) && result.attempts.length > 1) {
        els.testRequestSent.textContent = result.attempts
          .map((attempt, index) => {
            const status = attempt.response?.status_code ?? tr("无响应");
            return tf("第 {index} 次请求{fallback}\n{request}\n响应：HTTP {status}", {
              index: index + 1,
              fallback: index > 0 ? tr("（自动适配）") : "",
              request: JSON.stringify(attempt.request, null, 2),
              status,
            });
          })
          .join("\n\n");
      } else {
        els.testRequestSent.textContent = JSON.stringify(ui.modelModal.sentRequest, null, 2);
      }
      if (ui.modelModal.response) {
        els.testResponseMeta.textContent = `${ui.modelModal.response.status_code ?? tr("无响应")} · ${result.latency_ms} ms`;
        els.testResponseBody.textContent =
          prettyBody(ui.modelModal.response.body) || tr("上游返回了空响应");
      }
      model.enabled = false;
      if (result.status === "passed") {
        model.verification = {
          status: "passed",
          tested_at: result.tested_at,
          latency_ms: result.latency_ms,
          message: result.message,
        };
        model.verification_token = result.verification_token;
        ui.modelModal.resultMessage = tf("测试通过 · HTTP {status} · {latency} ms", {
          status: result.response?.status_code ?? 200,
          latency: result.latency_ms,
        }) + (result.fallback_note ? ` · ${tr(result.fallback_note)}` : "");
        toast("测试通过，现在可以保存此模型");
      } else {
        model.verification = {
          status: "failed",
          tested_at: result.tested_at,
          latency_ms: result.latency_ms,
          message: result.message,
        };
        model.verification_token = "";
        els.testResultBanner.hidden = false;
        els.testResultBanner.className = "test-result failed";
        const failure = tf("测试失败：{message}", {
          message: tr(result.message),
        });
        els.testResultBanner.textContent = failure;
        toast(failure, "error");
      }
      renderModelModalStatus();
    } catch (error) {
      if (!ui.modelModal) return;
      ui.modelModal.testing = false;
      model.verification = {
        status: "failed",
        tested_at: null,
        latency_ms: null,
        message: error.message || "测试请求失败",
      };
      model.verification_token = "";
      els.testResponseMeta.textContent = tr("请求失败");
      els.testResponseBody.textContent = tr(error.message || "测试请求失败");
      renderModelModalStatus();
      toast(error.message || "测试请求失败", "error");
    }
  }

  function saveModelFromModal() {
    if (!ui.modelModal) return;
    const provider = providerContextForModelModal();
    const draft = ui.modelModal.draft;
    if (!provider) return;
    const validation = validateModelFields(provider, draft);
    if (validation) {
      toast(validation, "error");
      return;
    }
    const alias = draft.id.trim();
    const duplicate = candidateProvidersForDuplicateCheck().some((item) =>
      item.models.some(
        (model) =>
          model.id.trim() === alias &&
          !(provider._cid === item._cid && model._cid === ui.modelModal.originalCid)
      )
    );
    if (duplicate) {
      toast(tf("模型标识重复：{alias}", { alias }), "error");
      return;
    }
    if (!alias) return toast("请填写模型标识", "error");
    draft.id = alias;
    draft.display_name = draft.display_name.trim() || alias;
    draft.context_window = Number(draft.context_window);
    draft.modality = draft.modality === "text_image" ? "text_image" : "text";
    const index = ui.modelModal.originalCid
      ? provider.models.findIndex((model) => model._cid === ui.modelModal.originalCid)
      : -1;
    const original = index >= 0 ? provider.models[index] : null;
    const normalizedQuota =
      draft.token_quota === "" || draft.token_quota == null
        ? ""
        : String(Number(draft.token_quota));
    const quotaChanged =
      !original || original.token_quota !== normalizedQuota;
    if (draft.reset_quota || quotaChanged) {
      draft.quota_used_tokens = 0;
      draft.quota_remaining_tokens =
        normalizedQuota === "" ? null : Number(normalizedQuota);
      draft.quota_exhausted = normalizedQuota !== "" && Number(normalizedQuota) === 0;
      draft.quota_status =
        normalizedQuota === ""
          ? "unlimited"
          : Number(normalizedQuota) === 0
            ? "exhausted"
            : "available";
      draft.quota_blocked_reason = "";
    }
    draft.token_quota = normalizedQuota;
    const resetAutoDisabled = Boolean(draft.reset_quota || quotaChanged);
    const verificationReusable = Boolean(
      original &&
      original.id === alias &&
      !resetAutoDisabled &&
      !original.auto_disabled &&
      isVerified(original)
    );
    if (verificationReusable) {
      draft.enabled = Boolean(original.enabled);
      draft.verification = { ...original.verification };
      draft.verification_token = original.verification_token || "";
    } else {
      draft.enabled = false;
      draft.verification = {
        status: "pending",
        tested_at: null,
        latency_ms: null,
        message: "开启模型时将进行检测",
      };
      draft.verification_token = "";
    }
    draft.auto_disabled = Boolean(
      original &&
      original.auto_disabled &&
      !resetAutoDisabled
    );
    draft.auto_disabled_reason = draft.auto_disabled
      ? original.auto_disabled_reason || ""
      : "";
    if (index >= 0) provider.models[index] = draft;
    else provider.models.push(draft);
    closeModelModal();
    if (ui.providerModal) {
      renderProviderModalModels();
      renderAll();
    } else {
      markChanged();
      renderAll();
    }
  }

  function deleteModelFromModal() {
    if (!ui.modelModal || !ui.modelModal.originalCid) return;
    const originalProvider = ui.draft.providers.find(
      (provider) => provider._cid === ui.modelModal.providerCid
    );
    if (!originalProvider) return;
    const originalModel = originalProvider.models.find(
      (model) => model._cid === ui.modelModal.originalCid
    );
    if (!originalModel) return;
    const label = originalModel.display_name || originalModel.id || tr("未命名模型");
    if (!window.confirm(
      tf("确定移除模型“{model}”吗？", { model: label }) + "\n\n" +
      tr("模型会从当前配置和自动调度列表中移除；历史用量统计仍会保留。")
    )) return;

    const removedId = originalModel.id;
    const removeFrom = (provider) => {
      if (!provider) return;
      provider.models = provider.models.filter(
        (model) => model._cid !== ui.modelModal.originalCid
      );
    };
    if (
      ui.providerModal &&
      ui.providerModal.draft._cid === originalProvider._cid
    ) {
      removeFrom(ui.providerModal.draft);
      closeModelModal();
      renderProviderModalModels();
      toast(tf("已从待保存配置移除模型“{model}”，点击“完成”继续", {
        model: label,
      }));
      return;
    }
    removeFrom(originalProvider);
    if (originalProvider.id && removedId) {
      ui.draft.auto_dispatch = ui.draft.auto_dispatch.filter(
        (route) =>
          !(
            route.provider_id === originalProvider.id &&
            route.model_id === removedId
          )
      );
    }
    if (ui.draft.active_model === removedId) {
      ui.draft.active_model = preferredFallbackActive(
        ui.modelModal.originalCid
      );
    }
    closeModelModal();
    markChanged();
    if (ui.providerModal) renderProviderModalModels();
    renderAll();
    toast(tf("已移除模型“{model}”，已自动保存；点击应用后生效", { model: label }));
  }

  function validateDraft(requireEnabled) {
    const providers = ui.draft.providers;
    if (!providers.length) return "请至少添加一个服务商";
    const aliases = new Set();
    for (const provider of providers) {
      const label = provider.name.trim() || tr("未命名服务商");
      if (!provider.name.trim()) return "请填写服务商名称";
      const urlError = validateResponsesUrl(provider.base_url);
      if (urlError) return tf("“{provider}”：{error}", {
        provider: label,
        error: tr(urlError),
      });
      if (!provider.models.length) return tf("“{provider}”至少需要添加一个模型", {
        provider: label,
      });
      for (const model of provider.models) {
        if (!model.id.trim()) return tf("“{provider}”有模型缺少模型标识", {
          provider: label,
        });
        if (aliases.has(model.id.trim())) return `模型标识重复：${model.id}`;
        aliases.add(model.id.trim());
        const context = Number(model.context_window);
        if (!Number.isInteger(context) || context < 4096 || context > 10000000) {
          return tf("模型“{model}”的上下文窗口无效", { model: model.id });
        }
        if (model.token_quota !== "" && model.token_quota != null) {
          const quota = Number(model.token_quota);
          if (!Number.isInteger(quota) || quota < 0 || quota > 1000000000000000) {
            return tf("模型“{model}”的 Token 可用额度无效", { model: model.id });
          }
        }
      }
    }
    const enabled = allModels().filter(
      ({ model }) => model.enabled && isVerified(model)
    );
    if (requireEnabled && !enabled.length) {
      return tr("请先开启至少一个模型并完成检测");
    }
    if (ui.draft.active_model) {
      if (ui.draft.active_model === AUTO_DISPATCH_ID) {
        if (!autoDispatchAvailable()) {
          return tr("自动调度还没有已启用且测试通过的模型");
        }
      } else {
      const active = enabled.find(({ model }) => model.id === ui.draft.active_model);
      if (!active && enabled.length) return tr("请选择已启用的默认模型");
      if (!active && requireEnabled) return tr("请选择默认模型");
      }
    } else if (enabled.length) {
      return tr("请选择默认模型");
    }
    return "";
  }

  function payloadFromDraft() {
    return {
      active_model: ui.draft.active_model,
      providers: ui.draft.providers.map((provider) => ({
        id: provider.id || undefined,
        name: provider.name.trim(),
        base_url: provider.base_url.trim(),
        api_key: provider.api_key || "",
        clear_key: Boolean(provider.clear_key),
        models: provider.models.map((model) => {
          const item = {
            id: model.id.trim(),
            display_name: model.display_name.trim() || model.id.trim(),
            context_window: Number(model.context_window),
            modality: model.modality,
            enabled: Boolean(model.enabled),
            token_quota:
              model.token_quota === "" || model.token_quota == null
                ? null
                : Number(model.token_quota),
            reset_quota: Boolean(model.reset_quota),
          };
          if (model.verification_token) item.verification_token = model.verification_token;
          return item;
        }),
      })),
      auto_dispatch: ui.draft.auto_dispatch.filter((route) =>
        ui.draft.providers.some(
          (provider) =>
            provider.id === route.provider_id &&
            provider.models.some((model) => model.id === route.model_id)
        )
      ),
    };
  }

  async function api(path, method, body, allowTokenRefresh = true) {
    const options = { method, headers: {}, credentials: "same-origin" };
    if (method !== "GET") {
      options.headers["Content-Type"] = "application/json";
      options.headers["X-Manager-Token"] = managerToken;
      options.body = JSON.stringify(body || {});
    }
    let response;
    try {
      response = await window.fetch(path, options);
    } catch (_error) {
      throw new Error(tr("无法连接 Span Relay 本地服务"));
    }
    let data;
    try {
      data = await response.json();
    } catch (_error) {
      throw new Error(tf("Span Relay 返回了无法解析的响应（HTTP {status}）", {
        status: response.status,
      }));
    }
    if (
      response.status === 403 &&
      method !== "GET" &&
      allowTokenRefresh
    ) {
      try {
        const stateResponse = await window.fetch("/api/state", {
          credentials: "same-origin",
          cache: "no-store",
        });
        const stateData = await stateResponse.json();
        if (stateData.csrf_token) {
          managerToken = stateData.csrf_token;
          return api(path, method, body, false);
        }
      } catch (_error) {
        // Fall through to the original server error if refreshing also fails.
      }
    }
    if (!response.ok || !data.ok) {
      const apiError = new Error(tr(data.error || tf("请求失败（HTTP {status}）", {
        status: response.status,
      })));
      apiError.status = response.status;
      throw apiError;
    }
    return data;
  }

  async function saveInternal(needsApply, requireEnabled) {
    const validation = validateDraft(requireEnabled);
    if (validation) throw new Error(validation);
    const response = await api("/api/state", "PUT", { state: payloadFromDraft() });
    adoptState(response.state, { dirty: false, needsApply });
    return response;
  }

  async function syncWorkbuddy() {
    if (ui.busy) return;
    if (!workbuddyReady()) {
      toast(workbuddyUnavailableMessage(), "error");
      return;
    }
    ui.busy = true;
    renderTopStatus();
    try {
      const response = await api("/api/workbuddy/import", "POST", {});
      adoptState(response.state, { dirty: false, needsApply: false });
      renderAll();
      toast(
        response.message ||
        "WorkBuddy 模型已同步，请在模型列表开启模型并完成检测"
      );
    } catch (error) {
      toast(error.message || "同步 WorkBuddy 失败", "error");
    } finally {
      ui.busy = false;
      renderTopStatus();
    }
  }

  async function saveAndApply() {
    if (ui.busy) return;
    ui.busy = true;
    renderTopStatus();
    try {
      await autoSaveChain;
      await saveInternal(true, true);
      const response = await api("/api/apply", "POST", {
        restart_codex: true,
      });
      adoptState(response.state, { dirty: false, needsApply: false });
      renderAll();
      const restart = response.codex_restart;
      if (!restart) {
        toast(response.message || "已应用到 Codex");
      } else if (restart.restarted) {
        toast(tr(
          restart.reason === "codex_started"
            ? "配置已应用，并已自动启动 Codex"
            : "配置已应用，并已自动重启 Codex"
        ));
      } else {
        toast(
          restart.message || "配置已应用，但 Codex 自动重启失败",
          "error"
        );
      }
    } catch (error) {
      toast(error.message || "应用失败", "error");
      renderAll();
    } finally {
      ui.busy = false;
      renderTopStatus();
    }
  }

  async function restoreOriginal() {
    if (ui.busy) return;
    if (!window.confirm(
      tr("恢复为 ChatGPT 原生模型配置？") + "\n\n" +
      tr("将移除 Span Relay 和第三方模型接入设置，并恢复 OpenAI ChatGPT 默认模型配置。插件、MCP 服务和项目设置会保留。")
    )) return;
    ui.busy = true;
    renderTopStatus();
    try {
      const response = await api("/api/restore", "POST", {});
      adoptState(response.state, { dirty: false, needsApply: false });
      renderAll();
      toast(response.message || "已恢复 ChatGPT 原生配置");
    } catch (error) {
      toast(error.message || "恢复失败", "error");
    } finally {
      ui.busy = false;
      renderTopStatus();
    }
  }

  function modelEnablePayload(provider, model) {
    const modelId = model.id.trim();
    return {
      provider: {
        id: provider.id || undefined,
        name: provider.name.trim(),
        base_url: provider.base_url.trim(),
        api_key: provider.api_key || "",
        clear_key: Boolean(provider.clear_key),
      },
      model: {
        id: modelId,
        display_name: model.display_name.trim() || modelId,
        context_window: Number(model.context_window),
        modality: model.modality,
      },
      request: defaultTestRequest(modelId),
    };
  }

  function renderModelCheckState(state, provider, model, details = {}) {
    const copy = {
      checking: {
        title: "正在检测模型",
        status: "正在发送测试请求…",
        detail: "请稍候，检测通过后将自动开启该模型。",
      },
      passed: {
        title: "检测通过，模型已开启",
        status: "模型检测通过",
      },
      failed: {
        title: "检测失败，模型未开启",
        status: "模型检测未通过",
      },
    }[state] || {};
    els.modelCheckSubtitle.textContent =
      `${provider.name || tr("未命名服务商")} · ${model.display_name || model.id || tr("未命名模型")}`;
    els.modelCheckTitle.textContent = tr(copy.title || "正在检测模型");
    els.modelCheckStatus.className = `model-check-status ${state}`;
    els.modelCheckStatusTitle.textContent = tr(copy.status || "");
    if (state === "passed") {
      els.modelCheckStatusDetail.textContent = tf(
        "检测通过 · HTTP {status} · {latency} ms。模型已开启并自动保存，点击应用后生效。",
        {
          status: details.status ?? 200,
          latency: details.latency ?? 0,
        }
      );
    } else if (state === "failed") {
      els.modelCheckStatusDetail.textContent = tf(
        "{message}。模型保持关闭，本次开启失败。",
        { message: tr(details.message || "测试请求失败") }
      );
    } else {
      els.modelCheckStatusDetail.textContent = tr(copy.detail || "");
    }
    els.closeModelCheckBtn.hidden = state === "checking";
  }

  function closeModelCheckModal() {
    if (ui.modelCheck && ui.modelCheck.testing) return;
    ui.modelCheck = null;
    els.modelCheckModal.hidden = true;
  }

  async function runModelEnableCheck(provider, model) {
    const providerCid = provider._cid;
    const modelCid = model._cid;
    const payload = modelEnablePayload(provider, model);
    try {
      const response = await withTimeout(
        api("/api/test-model", "POST", payload),
        25000,
        tr("测试超过 25 秒仍未返回，已停止等待")
      );
      if (
        !ui.modelCheck ||
        ui.modelCheck.providerCid !== providerCid ||
        ui.modelCheck.modelCid !== modelCid
      ) return;
      ui.modelCheck.testing = false;
      const result = response.verification || {};
      if (result.status === "passed") {
        model.enabled = true;
        model.auto_disabled = false;
        model.auto_disabled_reason = "";
        model.verification = {
          status: "passed",
          tested_at: result.tested_at,
          latency_ms: result.latency_ms,
          message: result.message || "连接成功",
        };
        model.verification_token = result.verification_token || "";
        if (!ui.draft.active_model) {
          ui.draft.active_model = preferredFallbackActive();
        }
        markChanged();
        renderAll();
        renderModelCheckState("passed", provider, model, {
          status: result.response?.status_code ?? 200,
          latency: result.latency_ms ?? 0,
        });
        toast("检测通过，模型已开启并自动保存；点击应用后生效");
        return;
      }
      const message = result.message || "测试请求失败";
      model.enabled = false;
      model.verification = {
        status: "failed",
        tested_at: result.tested_at || null,
        latency_ms: result.latency_ms ?? null,
        message,
      };
      model.verification_token = "";
      if (ui.draft.active_model === model.id) {
        ui.draft.active_model = preferredFallbackActive(model._cid);
      }
      markChanged();
      renderAll();
      renderModelCheckState("failed", provider, model, { message });
      toast("检测失败，模型未开启", "error");
    } catch (error) {
      if (
        !ui.modelCheck ||
        ui.modelCheck.providerCid !== providerCid ||
        ui.modelCheck.modelCid !== modelCid
      ) return;
      ui.modelCheck.testing = false;
      const message = error.message || "测试请求失败";
      model.enabled = false;
      model.verification = {
        status: "failed",
        tested_at: null,
        latency_ms: null,
        message,
      };
      model.verification_token = "";
      if (ui.draft.active_model === model.id) {
        ui.draft.active_model = preferredFallbackActive(model._cid);
      }
      markChanged();
      renderAll();
      renderModelCheckState("failed", provider, model, { message });
      toast("检测失败，模型未开启", "error");
    }
  }

  function toggleModel(provider, model, enabled) {
    if (!enabled) {
      model.enabled = false;
      if (ui.draft.active_model === model.id) {
        ui.draft.active_model = preferredFallbackActive(model._cid);
      }
      markChanged();
      renderAll();
      return;
    }
    if (quotaExhausted(model) || model.auto_disabled) {
      toast("模型额度已用完，请先重置额度后再开启检测", "error");
      renderAll();
      return;
    }
    if (ui.modelCheck) {
      renderAll();
      return;
    }
    model.enabled = false;
    ui.modelCheck = {
      providerCid: provider._cid,
      modelCid: model._cid,
      testing: true,
    };
    renderAll();
    renderModelCheckState("checking", provider, model);
    els.modelCheckModal.hidden = false;
    runModelEnableCheck(provider, model);
  }

  function handleProviderFieldInput(event) {
    if (!ui.providerModal) return;
    const draft = ui.providerModal.draft;
    if (event.target === els.providerName) {
      draft.name = els.providerName.value;
      els.providerModalTitle.textContent = tr(ui.providerModal.isNew ? "添加服务商" : "配置服务商");
    } else if (event.target === els.providerUrl) {
      if (draft.base_url !== els.providerUrl.value) {
        draft.base_url = els.providerUrl.value;
        invalidateProviderDraft(draft);
        renderProviderModalModels();
      }
    } else if (event.target === els.providerKey) {
      draft.api_key = els.providerKey.value;
      if (draft.api_key) draft.clear_key = false;
      invalidateProviderDraft(draft);
      els.keyHelp.textContent = draft.api_key
        ? tr("配置已变更，所有模型都需要重新测试。")
        : tr("留空会保留已保存的密钥；输入新值会替换并要求重新测试。");
      renderProviderModalModels();
    }
    updateProviderUrlState();
  }

  function handleModelFieldInput(event) {
    if (!ui.modelModal) return;
    const draft = ui.modelModal.draft;
    if (event.target === els.modelPublicId) {
      if (draft.id !== els.modelPublicId.value) {
        draft.id = els.modelPublicId.value;
        ui.modelModal.requestPayload = defaultTestRequest(draft.id);
        invalidateModelInModal("模型标识已变更，需要重新测试");
        renderRequestDoc();
      }
    } else if (event.target === els.modelDisplayName) {
      draft.display_name = els.modelDisplayName.value;
    } else if (event.target === els.modelContextWindow) {
      draft.context_window = els.modelContextWindow.value;
    } else if (event.target === els.modelModality) {
      draft.modality = els.modelModality.value === "text_image" ? "text_image" : "text";
    } else if (event.target === els.modelTokenQuota) {
      draft.token_quota = els.modelTokenQuota.value;
    }
  }

  function bindEvents() {
    document.querySelectorAll(".nav-item").forEach((button) => {
      button.addEventListener("click", () => setPage(button.dataset.page));
    });
    document.querySelectorAll(".filter-tab[data-filter]").forEach((button) => {
      button.addEventListener("click", () => {
        ui.filter = button.dataset.filter;
        document.querySelectorAll(".filter-tab[data-filter]").forEach((tab) => tab.classList.toggle("active", tab === button));
        renderModelsPage();
      });
    });
    els.modelSearch.addEventListener("input", () => {
      ui.search = els.modelSearch.value;
      els.clearSearchBtn.hidden = !ui.search;
      renderModelsPage();
    });
    els.clearSearchBtn.addEventListener("click", () => {
      ui.search = "";
      els.modelSearch.value = "";
      els.clearSearchBtn.hidden = true;
      els.modelSearch.focus();
      renderModelsPage();
    });
    els.addProviderBtn.addEventListener("click", () => openProviderModal());
    els.systemProviderList.addEventListener("click", (event) => {
      const target = event.target;
      const button =
        target instanceof Element
          ? target.closest('[data-action="sync-workbuddy"]')
          : null;
      if (button && !button.disabled) syncWorkbuddy();
    });
    els.emptyAddBtn.addEventListener("click", () => openProviderModal());
    els.goProvidersBtn.addEventListener("click", () => setPage("providers"));
    els.vpnUnavailableRetryBtn.addEventListener("click", () =>
      loadVpnGateway(true)
    );
    els.vpnLoginForm.addEventListener("submit", loginVpnGateway);
    els.vpnPasswordToggle.addEventListener("click", () => {
      ui.vpnShowPassword = !ui.vpnShowPassword;
      renderVpnPage();
    });
    els.vpnRegisterBtn.addEventListener(
      "click",
      openVpnRegistrationPage
    );
    els.vpnPowerBtn.addEventListener("click", toggleVpnConnection);
    els.vpnNodesRefreshBtn.addEventListener("click", () => {
      runVpnAction(
        "/api/vpn/nodes/refresh",
        {},
        "蓝海加速节点已更新"
      );
    });
    els.vpnLatencyBtn.addEventListener("click", () => {
      runVpnAction(
        "/api/vpn/latency",
        {},
        "已开始测试蓝海加速节点延迟"
      );
    });
    els.vpnLogoutBtn.addEventListener("click", async () => {
      const remembered = rememberedVpnEmail();
      const loggedOut = await runVpnAction(
        "/api/vpn/logout",
        {},
        "已退出蓝海加速账号"
      );
      if (loggedOut) {
        ui.vpnSelectedNode = "";
        ui.vpnModeTouched = false;
        ui.vpnMode = "rule";
        ui.vpnShowPassword = false;
        ui.vpnLoginError = "";
        if (remembered) {
          els.vpnEmailInput.value = remembered;
          els.vpnRememberAccount.checked = true;
        }
        renderVpnPage();
      }
    });
    els.vpnSettingsBtn.addEventListener("click", openVpnSettingsModal);
    els.vpnOfficialSiteBtn.addEventListener(
      "click",
      openVpnOfficialSite
    );
    els.vpnSettingsModal.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      if (target.closest('[data-close="vpn-settings"]')) {
        closeVpnSettingsModal();
        return;
      }
      if (target.closest("#vpnSaveSettingsBtn")) {
        saveVpnSettings();
      }
    });
    els.vpnActivityRefreshBtn.addEventListener("click", () =>
      loadVpnConnections(true)
    );
    els.vpnActivityCloseAllBtn.addEventListener(
      "click",
      closeAllVpnConnections
    );
    els.vpnActivitySearch.addEventListener("input", () => {
      ui.vpnConnectionSearch = els.vpnActivitySearch.value;
      renderVpnActivity();
    });
    document.querySelectorAll("[data-vpn-mode]").forEach((button) => {
      button.addEventListener("click", () => {
        setVpnMode(button.dataset.vpnMode || "rule");
      });
    });
    els.refreshUsageBtn.addEventListener("click", () => loadUsage(true));
    els.clearUsageBtn.addEventListener("click", clearUsageStatistics);
    els.clearUsageRecordsBtn.addEventListener("click", clearUsageStatistics);
    els.applyUsageRangeBtn.addEventListener("click", applyUsageDateRange);
    els.usageModelFilter.addEventListener("input", scheduleUsageModelFilter);
    els.usageModelFilter.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        applyUsageModelFilter();
      }
    });
    els.clearUsageModelFilterBtn.addEventListener("click", clearUsageModelFilter);
    els.usagePrevPageBtn.addEventListener("click", () => {
      goToUsagePage(ui.usageRecentPage - 1);
    });
    els.usageNextPageBtn.addEventListener("click", () => {
      goToUsagePage(ui.usageRecentPage + 1);
    });
    els.environmentCheckBtn.addEventListener("click", () => {
      checkCodexEnvironment(true);
    });
    els.languageSelect.addEventListener("change", () => {
      saveLanguageSetting(els.languageSelect.value);
    });
    els.appearanceControl.addEventListener("click", (event) => {
      const target = event.target;
      const button =
        target instanceof Element
          ? target.closest("[data-appearance]")
          : null;
      if (button && !button.disabled) {
        saveAppearanceSetting(button.dataset.appearance);
      }
    });
    els.autoStartToggle.addEventListener("change", () => {
      saveAutoStartSetting(els.autoStartToggle.checked);
    });
    document.querySelectorAll("[data-settings-panel]").forEach((button) => {
      button.addEventListener("click", () => {
        ui.settingsPanel = button.dataset.settingsPanel === "config-transfer"
          ? "config-transfer"
          : "language";
        renderAll();
      });
    });
    document.querySelectorAll("[data-help-panel]").forEach((button) => {
      button.addEventListener("click", () => {
        ui.helpPanel = button.dataset.helpPanel === "feedback"
          ? "feedback"
          : "docs";
        renderAll();
      });
    });
    els.reloadHelpDocsBtn.addEventListener("click", reloadHelpDocsPreview);
    els.helpPage.addEventListener("click", async (event) => {
      const target = event.target;
      const button = target instanceof Element
        ? target.closest("[data-copy-target]")
        : null;
      if (!button) return;
      const source = $(button.dataset.copyTarget);
      if (!source) return;
      try {
        await copyToClipboard((source.textContent || "").trim());
        toast("已复制到剪贴板");
      } catch (_error) {
        toast("复制失败，请手动复制", "error");
      }
    });
    els.exportConfigBtn.addEventListener("click", exportModelConfiguration);
    els.importConfigBtn.addEventListener("click", () => {
      els.configImportInput.click();
    });
    els.configImportInput.addEventListener("change", () => {
      importModelConfiguration(els.configImportInput.files[0]);
    });
    els.usageRecentList.addEventListener("click", (event) => {
      const target = event.target;
      const button = target instanceof Element
        ? target.closest('[data-action="view-conversation"]')
        : null;
      if (!button || button.disabled) return;
      openConversation(button.dataset.recordId);
    });
    els.conversationModal.addEventListener("click", (event) => {
      const target = event.target;
      if (target instanceof Element && target.closest('[data-close="conversation"]')) {
        closeConversationModal();
      }
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !els.conversationModal.hidden) {
        closeConversationModal();
      } else if (event.key === "Escape" && !els.modelCheckModal.hidden) {
        closeModelCheckModal();
      }
    });
    const todayValue = localDateValue(new Date());
    els.usageStartDate.max = todayValue;
    els.usageEndDate.max = todayValue;
    [els.usageStartDate, els.usageEndDate].forEach((input) => {
      input.addEventListener("input", syncUsageDateDisplays);
      input.addEventListener("click", () => {
        if (typeof input.showPicker === "function") {
          try {
            input.showPicker();
          } catch (_error) {
            // Native date input behavior remains available as a fallback.
          }
        }
      });
    });
    document.querySelectorAll("[data-usage-quick]").forEach((button) => {
      button.addEventListener("click", () => {
        setUsageQuickRange(button.dataset.usageQuick);
      });
    });
    els.providerList.addEventListener("click", (event) => {
      const target = event.target;
      const row = target instanceof Element ? target.closest("[data-provider-cid]") : null;
      if (!row) return;
      const provider = ui.draft.providers.find((item) => item._cid === row.dataset.providerCid);
      if (provider && !provider.read_only) openProviderModal(provider);
    });
    els.catalogList.addEventListener("change", (event) => {
      const target = event.target;
      if (!(target instanceof HTMLInputElement)) return;
      if (target.dataset.action === "set-default-auto" && target.checked && autoDispatchAvailable()) {
        ui.draft.active_model = AUTO_DISPATCH_ID;
        markChanged();
        renderAll();
        return;
      }
      const row = target.closest("[data-model-cid]");
      if (!row) return;
      const provider = ui.draft.providers.find((item) => item._cid === row.dataset.providerCid);
      const model = provider && provider.models.find((item) => item._cid === row.dataset.modelCid);
      if (!provider || !model) return;
      if (target.dataset.action === "toggle-enabled") {
        if (!target.disabled) toggleModel(provider, model, target.checked);
        return;
      }
      if (target.dataset.action === "set-default" && target.checked && model.enabled && isVerified(model) && !quotaExhausted(model)) {
        ui.draft.active_model = model.id;
        markChanged();
        renderAll();
      }
    });
    els.catalogList.addEventListener("click", (event) => {
      const target = event.target;
      const autoButton = target instanceof Element ? target.closest('[data-action="edit-auto"]') : null;
      if (autoButton) {
        openAutoDispatchModal();
        return;
      }
      const button = target instanceof Element ? target.closest('[data-action="edit-model"]') : null;
      if (!button) return;
      const row = button.closest("[data-model-cid]");
      const provider = ui.draft.providers.find((item) => item._cid === row.dataset.providerCid);
      const model = provider && provider.models.find((item) => item._cid === row.dataset.modelCid);
      if (provider && model && !provider.read_only) openModelModal(provider, model, false);
    });

    els.providerModal.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      if (target.closest('[data-close="provider"]')) {
        closeProviderModal();
        return;
      }
      if (target.closest("#toggleKeyBtn")) {
        ui.revealKey = !ui.revealKey;
        els.providerKey.type = ui.revealKey ? "text" : "password";
        els.toggleKeyBtn.textContent = tr(ui.revealKey ? "隐藏" : "显示");
        return;
      }
      if (target.closest("#clearKeyBtn") && ui.providerModal) {
        const draft = ui.providerModal.draft;
        draft.clear_key = !draft.clear_key;
        if (draft.clear_key) {
          draft.api_key = "";
          els.providerKey.value = "";
          ui.revealKey = false;
          els.providerKey.type = "password";
          els.toggleKeyBtn.textContent = tr("显示");
        }
        els.clearKeyBtn.textContent = tr(draft.clear_key ? "取消移除" : "移除密钥");
        invalidateProviderDraft(draft);
        renderProviderModalModels();
        return;
      }
      if (target.closest("#deleteProviderBtn")) {
        deleteProvider();
        return;
      }
      if (target.closest("#finishProviderBtn")) {
        finishProviderModal();
        return;
      }
      if (target.closest("#modalAddModelBtn") && ui.providerModal) {
        const message = validateResponsesUrl(ui.providerModal.draft.base_url);
        if (message) {
          updateProviderUrlState();
          toast(message, "error");
          return;
        }
        openModelModal(ui.providerModal.draft, null, true);
        return;
      }
      const editButton = target.closest('[data-action="edit-modal-model"]');
      if (editButton && ui.providerModal) {
        const row = editButton.closest("[data-model-cid]");
        const model = ui.providerModal.draft.models.find((item) => item._cid === row.dataset.modelCid);
        if (model) openModelModal(ui.providerModal.draft, model, true);
      }
    });
    els.providerName.addEventListener("input", handleProviderFieldInput);
    els.providerUrl.addEventListener("input", handleProviderFieldInput);
    els.providerKey.addEventListener("input", handleProviderFieldInput);

    els.modelModal.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      if (target.closest('[data-close="model"]')) {
        closeModelModal();
        return;
      }
      if (target.closest("#sendTestBtn")) {
        sendModelTest();
        return;
      }
      if (target.closest("#saveModelBtn")) saveModelFromModal();
      if (target.closest("#deleteModelBtn")) deleteModelFromModal();
    });
    els.modelCheckModal.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      if (
        target.closest("#closeModelCheckBtn") ||
        target.closest('[data-close="model-check"]')
      ) {
        closeModelCheckModal();
      }
    });
    els.modelPublicId.addEventListener("input", handleModelFieldInput);
    els.modelDisplayName.addEventListener("input", handleModelFieldInput);
    els.modelContextWindow.addEventListener("input", handleModelFieldInput);
    els.modelModality.addEventListener("change", handleModelFieldInput);
    els.modelTokenQuota.addEventListener("input", handleModelFieldInput);
    els.resetQuotaBtn.addEventListener("click", () => {
      if (!ui.modelModal) return;
      ui.modelModal.draft.reset_quota = !ui.modelModal.draft.reset_quota;
      els.resetQuotaBtn.classList.toggle("active", ui.modelModal.draft.reset_quota);
      els.resetQuotaBtn.textContent = tr(ui.modelModal.draft.reset_quota
        ? "保存后重置"
        : "重置已用");
    });

    els.autoDispatchModal.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element) || !ui.autoModal) return;
      if (target.closest('[data-close="auto"]')) {
        closeAutoDispatchModal();
        return;
      }
      if (target.closest("#saveAutoDispatchBtn")) {
        saveAutoDispatchModal();
        return;
      }
      if (target.closest("#addAutoRouteBtn")) {
        try {
          const [providerId, modelId] = JSON.parse(els.autoTargetSelect.value || "[]");
          if (providerId && modelId) {
            ui.autoModal.routes.push({
              provider_id: String(providerId),
              model_id: String(modelId),
            });
            renderAutoDispatchModal();
          }
        } catch (_error) {
          // Ignore an invalid temporary selection.
        }
        return;
      }
      const actionButton = target.closest("[data-action]");
      const row = actionButton && actionButton.closest("[data-auto-index]");
      if (!actionButton || !row) return;
      const index = Number(row.dataset.autoIndex);
      const routes = ui.autoModal.routes;
      if (!Number.isInteger(index) || index < 0 || index >= routes.length) return;
      const action = actionButton.dataset.action;
      if (action === "auto-remove") {
        routes.splice(index, 1);
      } else if (action === "auto-up" && index > 0) {
        [routes[index - 1], routes[index]] = [routes[index], routes[index - 1]];
      } else if (action === "auto-down" && index < routes.length - 1) {
        [routes[index + 1], routes[index]] = [routes[index], routes[index + 1]];
      }
      renderAutoDispatchModal();
    });

    els.applyBtn.addEventListener("click", saveAndApply);
    els.restoreBtn.addEventListener("click", restoreOriginal);
    window.addEventListener("hashchange", () => {
      const nextPage = location.hash.replace(/^#/, "");
      ui.page = ["providers", "vpn", "vpn-activity", "usage", "sponsor", "help", "settings"].includes(nextPage)
        ? nextPage
        : "models";
      renderAll();
      if (ui.page === "usage") loadUsage(false);
      if (ui.page === "vpn") loadVpnGateway(false);
      if (ui.page === "vpn-activity") loadVpnConnections(true);
    });
    window.addEventListener("focus", () => {
      if (ui.page === "models") refreshStateIfClean();
    });
  }

  async function boot() {
    try {
      const [response, settingsResponse] = await Promise.all([
        api("/api/state", "GET"),
        api("/api/settings", "GET"),
      ]);
      adoptState(response.state);
      const savedLanguage =
        settingsResponse.settings && settingsResponse.settings.language;
      ui.language = ["zh-CN", "zh-TW", "en", "ja"].includes(savedLanguage)
        ? savedLanguage
        : "zh-CN";
      const savedSettings = settingsResponse.settings || {};
      ui.appearance = ["light", "dark", "system"].includes(
        savedSettings.appearance
      )
        ? savedSettings.appearance
        : "system";
      ui.vpnAutoConnect = Boolean(savedSettings.vpn_auto_connect);
      ui.autoStart = Boolean(savedSettings.auto_start);
      ui.autoStartSupported = Boolean(savedSettings.auto_start_supported);
      ui.appVersion = settingsResponse.version || "";
      const savedVpnEmail = rememberedVpnEmail();
      if (savedVpnEmail) {
        els.vpnEmailInput.value = savedVpnEmail;
        els.vpnRememberAccount.checked = true;
      }
      els.boot.hidden = true;
      els.app.hidden = false;
      renderAll();
      checkCodexEnvironment(false);
      if (ui.page === "usage") loadUsage(false);
      if (ui.page === "vpn") loadVpnGateway(false);
      if (ui.page === "vpn-activity") loadVpnConnections(true);
      maybeAutoConnectVpn();
    } catch (error) {
      els.boot.querySelector("span").textContent = error.message || "无法读取配置";
    }
  }

  bindEvents();
  window.setInterval(() => {
    if (ui.page === "vpn" && !document.hidden && !ui.vpnBusy) {
      loadVpnGateway(false);
    }
  }, 2000);
  window.setInterval(() => {
    if (
      ui.page === "vpn-activity" &&
      !document.hidden &&
      !ui.vpnConnectionBusyId
    ) {
      loadVpnConnections(false);
    }
  }, 1500);
  if (window.matchMedia) {
    const appearanceMedia = window.matchMedia(
      "(prefers-color-scheme: dark)"
    );
    const handleAppearanceChange = () => {
      if (ui.appearance === "system") applyAppearanceToDom();
    };
    if (appearanceMedia.addEventListener) {
      appearanceMedia.addEventListener("change", handleAppearanceChange);
    } else if (appearanceMedia.addListener) {
      appearanceMedia.addListener(handleAppearanceChange);
    }
  }
  boot();
})();
