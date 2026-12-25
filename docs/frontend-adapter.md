# 前端主题与门户适配接口

仓库自带的前端默认保持**零外链、严格 CSP、独立暖木纸面风格**。如果你需要将写字台嵌入自有门户（例如接入统一顶栏、多皮肤切换、全局字体/图标库或自定义页脚），无需直接修改仓库源码，只需通过声明式前端扩展配置接入即可。

## 1. 启用方式

启动业务后端时传入 `--frontend-extension`（或设置环境变量 `PLOTTER_FRONTEND_EXTENSION`）：

```powershell
python -m backend.server --frontend-extension .\deploy\frontend-extension.json
```

如仅需额外放行外部静态资源来源，也可单独使用 `--csp-origin`（可重复传参）或环境变量 `PLOTTER_CSP_ORIGINS`（英文逗号分隔）：

```powershell
python -m backend.server --csp-origin https://portal.example.com
```

未配置任何扩展时，响应头保持默认严格 CSP（`default-src 'self'`），页面不加载任何外部资源。

## 2. 扩展配置 JSON 格式

完整示例见 [examples/frontend-extension.example.json](../examples/frontend-extension.example.json)。字段说明如下：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `title` | `string` | 覆盖主页 `<title>` |
| `theme_color` | `string` | 注入 `<meta name="theme-color">` |
| `favicon` | `string` | 注入 `<link rel="icon">`（支持站内路径或 `http(s)` 地址） |
| `body_classes` | `string[]` | 追加到 `<body>` 的样式类名（仅允许字母、数字、`_`、`-`） |
| `shell_classes` | `string[]` | 追加到 `#pageShell` 容器的样式类名 |
| `brand` | `object` | 替换顶栏 `#brandLink`：`href`、`text`、`mark`、`subtitle`、`logo_src`、`aria_label`、`title` |
| `header_extra_attrs` | `object` | 附加到顶栏 `#headerExtraSlot` 的 `data-*` / `aria-*` / `role` / `title` 属性（例如 `{"data-appearance-controls": ""}` 供外部皮肤切换脚本自动挂载） |
| `footer` | `object` | 替换页脚左右文案：`left`、`right` |
| `head_scripts` | `(string \| object)[]` | 注入在 `<head>` 样式前的早期脚本（如防闪烁初始化脚本），对象支持 `src`、`defer`、`async` |
| `portal_styles` | `(string \| object)[]` | 在内置 `/style.css` **之前**加载的门户基础样式 |
| `head_styles` | `(string \| object)[]` | 在内置 `/workbench-access.css` **之后**加载的桥接/覆盖样式（也可通过 `order: "before"` 调整顺序） |
| `body_scripts` | `(string \| object)[]` | 注入在 `</body>` 前的脚本（默认带 `defer`） |
| `assets_dir` | `string` | 本地扩展静态资源目录（相对 JSON 文件路径或绝对路径），以只读方式挂载到 `/ext/<相对路径>`，自动阻止目录穿越并限制安全静态扩展名 |
| `csp_origins` | `string[]` | 放行到 CSP 的外部源列表（如 `["https://portal.example.com"]`），自动应用到 `script-src`、`style-src`、`img-src`、`font-src`、`connect-src` |
| `csp_allow_inline_style` | `boolean` | 为 `true` 时在 `style-src` 中放行 `'unsafe-inline'`（默认 `false`） |
| `csp_allow_data_uri` | `boolean` | 为 `true` 时在 `img-src` 与 `font-src` 中放行 `data:`（默认 `false`） |
| `apply_to_help` | `boolean` | 是否将样式与脚本同样应用到 `/ai-help.html`（默认 `false`） |

> 安全约束：所有文本字段均经 HTML 转义，脚本/样式地址仅允许站内相对路径或 `http(s)` URL，不注入内联 `<script>`，因此无需放宽 `script-src 'unsafe-inline'`。

## 3. DOM 插槽与样式钩子

页面保留以下稳定插槽与容器供外部桥接 CSS / JS 挂载：

- `[data-plotter-slot="header"]`（`<header class="topbar">`）：顶栏容器
  - `#brandLink`：品牌标识与返回门户链接
  - `[data-plotter-slot="header-meta"]`（`.header-right.top-meta`）：状态标签区（含 `#mode`、`#connection`）
  - `#headerExtraSlot`（`[data-plotter-slot="header-extra"]`）：专供外部控件（如主题/明暗切换器）挂载；无内容时自动隐藏
- `[data-plotter-slot="workbench-access"]`（`section.workbench-access`）：多 AI 连接与账户状态面板
- `[data-plotter-slot="shared-documents"]`（`section.shared-docs-card`）：默认展开的「本机共享文档库」独立卡片
- `#pageShell`（`[data-plotter-slot="shell"]`）：正文工作区外层壳体（内含 `.workbench-intro`、`main.plotter-main` 与页脚）
- `[data-plotter-slot="footer"]`（`<footer class="site-footer">`）：页脚容器

常用可覆盖 CSS 变量定义于 `frontend/workbench.css` 与 `frontend/workbench-access.css`：

- `--ink` / `--muted`：主文本与次级文本色
- `--surface` / `--wash`：卡片背景与浅底色
- `--line`：边框分割线色
- `--wood` / `--accent`：强调主色（按钮、标题眉标、左边框高亮）

## 4. 前端 JavaScript 生命周期钩子

`frontend/workbench-access.js` 初始化后会注册只读全局对象 `window.PLOTTER_UI` 并派发事件：

- `window.PLOTTER_UI.version`：接口版本（当前为 `'1'`）
- `window.PLOTTER_UI.slots`：各插槽 DOM 引用（`header`、`headerMeta`、`headerExtra`、`shell`、`workbenchAccess`、`sharedDocuments`、`footer`）
- `window.PLOTTER_UI.getWorkbenchStatus()`：读取当前工作台与账户状态快照
- 事件 `plotter:workbench-ready`：工作台与共享文档卡片挂载完成后触发一次
- 事件 `plotter:workbench-status`：工作台状态刷新渲染后触发，`event.detail` 为最新状态对象

## 5. 反代统一认证头配合

后端默认读取反向代理透传的 `Remote-User` 请求头作为当前登录账户（可通过 `--auth-header` 或 `PLOTTER_AUTH_HEADER` 修改头名称，设为空字符串可关闭）。配合多 AI 并发工作台，前端会自动识别已登录账户，无需手动填名或抢占独占档口。
