"""Declarative frontend extension loader for external themes, branding, and CSP."""
import html
import json
import pathlib
import re
from urllib.parse import urlsplit

CLASS_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_-]{0,63}$')
ATTR_KEY_RE = re.compile(r'^(?:data-[a-z0-9-]+|aria-[a-z0-9-]+|role|title)$')
COLOR_RE = re.compile(r'^[#A-Za-z0-9(),.%\s-]{1,40}$')
ASSET_TYPES = {
    '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.mjs': 'text/javascript; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
    '.ico': 'image/x-icon',
    '.woff2': 'font/woff2',
    '.woff': 'font/woff',
    '.json': 'application/json; charset=utf-8',
}
DEFAULT_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
)


def _validate_origin(origin):
    if not isinstance(origin, str):
        raise ValueError('CSP 来源必须为字符串')
    parsed = urlsplit(origin.strip())
    if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
        raise ValueError(f'CSP 来源格式无效（需为 http(s)://主机[:端口]）: {origin!r}')
    return f'{parsed.scheme}://{parsed.netloc}'


def _validate_url(url, label='资源地址'):
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f'{label}不能为空')
    value = url.strip()
    if any(ch in value for ch in '\r\n\t"\'<>'):
        raise ValueError(f'{label}包含非法字符: {value!r}')
    if value.startswith('/'):
        if value.startswith('//'):
            raise ValueError(f'{label}不允许协议相对路径: {value!r}')
        return value
    parsed = urlsplit(value)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise ValueError(f'{label}仅支持站内路径或 http(s) 地址: {value!r}')
    return value


def _validate_classes(values, label='样式类名'):
    if values is None:
        return []
    if not isinstance(values, list):
        raise ValueError(f'{label}必须为数组')
    result = []
    for item in values:
        if not isinstance(item, str) or not CLASS_RE.fullmatch(item):
            raise ValueError(f'{label}无效: {item!r}')
        if item not in result:
            result.append(item)
    return result


def _parse_scripts(items, default_defer=False):
    if items is None:
        return []
    if not isinstance(items, list):
        raise ValueError('脚本列表必须为数组')
    parsed = []
    for item in items:
        if isinstance(item, str):
            parsed.append(dict(src=_validate_url(item, '脚本地址'), defer=default_defer, async_=False))
        elif isinstance(item, dict):
            parsed.append(dict(
                src=_validate_url(item.get('src'), '脚本地址'),
                defer=bool(item.get('defer', default_defer)),
                async_=bool(item.get('async', False)),
            ))
        else:
            raise ValueError('脚本项必须为字符串或对象')
    return parsed


def _parse_styles(items, default_order='after'):
    if items is None:
        return []
    if not isinstance(items, list):
        raise ValueError('样式列表必须为数组')
    parsed = []
    for item in items:
        if isinstance(item, str):
            parsed.append(dict(href=_validate_url(item, '样式地址'), order=default_order))
        elif isinstance(item, dict):
            order = item.get('order', default_order)
            if order not in ('before', 'after'):
                raise ValueError(f'样式加载顺序仅支持 before 或 after: {order!r}')
            parsed.append(dict(href=_validate_url(item.get('href'), '样式地址'), order=order))
        else:
            raise ValueError('样式项必须为字符串或对象')
    return parsed


def _script_tag(item):
    attrs = [f'src="{html.escape(item["src"], quote=True)}"']
    if item['defer']:
        attrs.append('defer')
    if item['async_']:
        attrs.append('async')
    return f'<script {" ".join(attrs)}></script>'


def _style_tag(item):
    return f'<link rel="stylesheet" href="{html.escape(item["href"], quote=True)}">'


class FrontendExtension:
    """Loads optional external frontend branding, stylesheets, scripts, and CSP origins."""

    def __init__(self, config=None, base_dir=None, extra_csp_origins=()):
        self.raw = dict(config or {})
        self.base_dir = pathlib.Path(base_dir).resolve() if base_dir else None
        self.enabled = bool(self.raw or extra_csp_origins)

        origins = []
        for origin in list(self.raw.get('csp_origins') or []) + list(extra_csp_origins or []):
            clean = _validate_origin(origin)
            if clean not in origins:
                origins.append(clean)
        self.csp_origins = tuple(origins)
        self.csp_allow_inline_style = bool(self.raw.get('csp_allow_inline_style', False))
        self.csp_allow_data_uri = bool(self.raw.get('csp_allow_data_uri', False))

        self.title = self.raw.get('title')
        if self.title is not None and (not isinstance(self.title, str) or not self.title.strip()):
            raise ValueError('title 必须为非空字符串')
        self.theme_color = self.raw.get('theme_color')
        if self.theme_color is not None and (not isinstance(self.theme_color, str) or not COLOR_RE.fullmatch(self.theme_color.strip())):
            raise ValueError('theme_color 格式无效')
        self.favicon = _validate_url(self.raw['favicon'], 'favicon') if self.raw.get('favicon') else None

        self.body_classes = _validate_classes(self.raw.get('body_classes'), 'body_classes')
        self.shell_classes = _validate_classes(self.raw.get('shell_classes'), 'shell_classes')
        self.head_scripts = _parse_scripts(self.raw.get('head_scripts'), default_defer=False)
        self.body_scripts = _parse_scripts(self.raw.get('body_scripts'), default_defer=True)

        styles = _parse_styles(self.raw.get('portal_styles'), default_order='before')
        styles.extend(_parse_styles(self.raw.get('head_styles'), default_order='after'))
        self.styles_before = [s for s in styles if s['order'] == 'before']
        self.styles_after = [s for s in styles if s['order'] == 'after']

        self.brand = self._parse_brand(self.raw.get('brand'))
        self.footer = self._parse_footer(self.raw.get('footer'))
        self.header_extra_attrs = self._parse_extra_attrs(self.raw.get('header_extra_attrs'))
        self.apply_to_help = bool(self.raw.get('apply_to_help', False))

        self.assets_dir = None
        if self.raw.get('assets_dir'):
            candidate = pathlib.Path(self.raw['assets_dir'])
            if not candidate.is_absolute() and self.base_dir is not None:
                candidate = self.base_dir / candidate
            self.assets_dir = candidate.resolve()

    @classmethod
    def from_file(cls, path=None, extra_csp_origins=()):
        if not path:
            return cls(None, None, extra_csp_origins=extra_csp_origins)
        file_path = pathlib.Path(path).resolve()
        data = json.loads(file_path.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict):
            raise ValueError('前端扩展配置必须为 JSON 对象')
        return cls(data, base_dir=file_path.parent, extra_csp_origins=extra_csp_origins)

    def _parse_brand(self, brand):
        if brand is None:
            return None
        if not isinstance(brand, dict):
            raise ValueError('brand 必须为对象')
        href = _validate_url(brand.get('href', '/'), 'brand.href')
        logo_src = _validate_url(brand['logo_src'], 'brand.logo_src') if brand.get('logo_src') else ''
        return dict(
            href=href,
            text=str(brand.get('text', '写字台')),
            mark=str(brand.get('mark', '')),
            subtitle=str(brand.get('subtitle', '')),
            logo_src=logo_src,
            aria_label=str(brand.get('aria_label', '')),
            title=str(brand.get('title', '')),
        )

    def _parse_footer(self, footer):
        if footer is None:
            return None
        if not isinstance(footer, dict):
            raise ValueError('footer 必须为对象')
        return dict(left=str(footer.get('left', '')), right=str(footer.get('right', '')))

    def _parse_extra_attrs(self, attrs):
        if attrs is None:
            return {}
        if not isinstance(attrs, dict):
            raise ValueError('header_extra_attrs 必须为对象')
        clean = {}
        for key, value in attrs.items():
            if not isinstance(key, str) or not ATTR_KEY_RE.fullmatch(key):
                raise ValueError(f'header_extra_attrs 属性名不受支持: {key!r}')
            clean[key] = '' if value is None else str(value)
        return clean

    def csp_header(self):
        if not self.csp_origins and not self.csp_allow_inline_style and not self.csp_allow_data_uri:
            return DEFAULT_CSP
        ext = (' ' + ' '.join(self.csp_origins)) if self.csp_origins else ''
        style_extra = (" 'unsafe-inline'" if self.csp_allow_inline_style else '') + ext
        img_extra = (' data:' if self.csp_allow_data_uri else '') + ext
        font_part = ''
        if self.csp_origins or self.csp_allow_data_uri:
            font_part = f" font-src 'self'{' data:' if self.csp_allow_data_uri else ''}{ext};"
        return (
            f"default-src 'self'; "
            f"script-src 'self'{ext}; "
            f"style-src 'self'{style_extra}; "
            f"img-src 'self' blob:{img_extra};{font_part} "
            f"connect-src 'self'{ext}; "
            f"frame-ancestors 'none'; base-uri 'none'"
        )

    def resolve_asset(self, rel_path):
        if not self.assets_dir or not rel_path or rel_path.startswith('/') or '\\' in rel_path:
            return None
        target = (self.assets_dir / rel_path).resolve()
        try:
            target.relative_to(self.assets_dir)
        except ValueError:
            return None
        if not target.is_file():
            return None
        mime = ASSET_TYPES.get(target.suffix.lower())
        if not mime:
            return None
        return target, mime

    def _render_brand_html(self):
        b = self.brand
        attrs = ['class="brand"', 'id="brandLink"', f'href="{html.escape(b["href"], quote=True)}"']
        if b['aria_label']:
            attrs.append(f'aria-label="{html.escape(b["aria_label"], quote=True)}"')
        if b['title']:
            attrs.append(f'title="{html.escape(b["title"], quote=True)}"')
        parts = []
        if b['logo_src']:
            parts.append(f'<img src="{html.escape(b["logo_src"], quote=True)}" alt="">')
        label = html.escape(b['text'])
        if b['mark']:
            label += f'<span class="brand-mark">{html.escape(b["mark"])}</span>'
        if b['logo_src'] or b['mark']:
            parts.append(f'<span>{label}</span>')
        else:
            parts.append(label)
        if b['subtitle']:
            parts.append(f'<span class="brand-subtitle">{html.escape(b["subtitle"])}</span>')
        return f'<a {" ".join(attrs)}>{"".join(parts)}</a>'

    def render_html(self, content, page='index'):
        if not self.raw:
            return content
        if page == 'help' and not self.apply_to_help:
            return content

        early_head = []
        if self.theme_color:
            early_head.append(f'<meta name="theme-color" content="{html.escape(self.theme_color.strip(), quote=True)}">')
        if self.favicon:
            icon_type = ' type="image/svg+xml"' if urlsplit(self.favicon).path.lower().endswith('.svg') else ''
            early_head.append(f'<link rel="icon"{icon_type} href="{html.escape(self.favicon, quote=True)}">')
        early_head.extend(_script_tag(s) for s in self.head_scripts)

        before_styles = [_style_tag(s) for s in self.styles_before]
        after_styles = [_style_tag(s) for s in self.styles_after]
        body_scripts = [_script_tag(s) for s in self.body_scripts]

        out = content
        if page == 'index' and self.title:
            out = re.sub(r'<title>.*?</title>', lambda _: f'<title>{html.escape(self.title)}</title>', out, count=1, flags=re.S)
        out = out.replace('<!-- PLOTTER:HEAD_EARLY -->', ''.join(early_head))
        out = out.replace('<!-- PLOTTER:HEAD_STYLES_BEFORE -->', ''.join(before_styles))
        out = out.replace('<!-- PLOTTER:HEAD_STYLES_AFTER -->', ''.join(after_styles))
        out = out.replace('<!-- PLOTTER:BODY_SCRIPTS -->', ''.join(body_scripts))

        if self.body_classes:
            extra_cls = ' '.join(self.body_classes)
            out = re.sub(
                r'<body(?:\s+class="([^"]*)")?>',
                lambda m: f'<body class="{(m.group(1) + " " if m.group(1) else "")}{extra_cls}">',
                out,
                count=1,
            )
        if page == 'index' and self.shell_classes:
            extra_shell = ' '.join(self.shell_classes)
            out = out.replace('id="pageShell" class="page-shell"', f'id="pageShell" class="page-shell {extra_shell}"', 1)
        if page == 'index' and self.brand:
            out = re.sub(r'<a class="brand" id="brandLink"[^>]*>.*?</a>', lambda _: self._render_brand_html(), out, count=1, flags=re.S)
        if page == 'index' and self.header_extra_attrs:
            extra_attr_str = ''.join(
                f' {k}' if v == '' else f' {k}="{html.escape(v, quote=True)}"'
                for k, v in self.header_extra_attrs.items()
            )
            out = out.replace('id="headerExtraSlot" class="header-extra-slot"', f'id="headerExtraSlot" class="header-extra-slot"{extra_attr_str}', 1)
        if page == 'index' and self.footer:
            left = html.escape(self.footer['left'])
            right = html.escape(self.footer['right'])
            footer_inner = f'<span>{left}</span><span>{right}</span>' if (left and right) else f'<span>{left or right}</span>'
            out = re.sub(
                r'<footer class="site-footer" data-plotter-slot="footer">.*?</footer>',
                lambda _: f'<footer class="site-footer" data-plotter-slot="footer">{footer_inner}</footer>',
                out,
                count=1,
                flags=re.S,
            )
        return out
