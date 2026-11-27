"""Bounded source hints for offline HTML artifacts, never an aesthetic verdict."""
import re
from html.parser import HTMLParser
from importlib.resources import files

GUIDE = files('lodestar.web').joinpath('html-design.md').read_text(encoding='utf-8')

BRIEF = ("HTML design: use a consistent small set of CSS tokens, a clear title/body/caption hierarchy, "
         "16-18px readable body type and restrained spacing. For long notes use a compact sidebar TOC on desktop "
         "and a collapsed TOC on mobile; show substantive content in the first screen. Avoid emoji headings, "
         "equal-weight card grids and decorative buttons. Use actual inline SVG/CSS diagrams, not Mermaid source. "
         "Keep the document self-contained, responsive at 390px, keyboard usable, and free of external dependencies. Diagram labels must stay legible on phones (use a locally scrollable diagram rather than shrinking text below 12px). Collapsed navigation must remove hidden links from keyboard focus using native details, hidden or inert, with an accessible expanded state. The opaque-origin sandbox has no localStorage or parent access; keep state in the page. "
         "Preserve supplied content and evidence; do not invent facts. Choose one suitable design and implement it "
         "directly rather than comparing many alternatives. workspace_info(artifact_format=html) offers the full guide. Deliver the saved file briefly, without an implementation checklist or unperformed browser-validation claims.")



class _Document(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.viewport = False
        self.remote = False
        self.mermaid = False
        self.styles = []
        self.in_style = False
        self.ids = set()
        self.anchors = []
        self.duplicate_ids = False
        self.unnamed_images = False
        self.buttons = []
        self.in_button = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id'):
            self.duplicate_ids |= attrs['id'] in self.ids
            self.ids.add(attrs['id'])
        if tag=='img' and 'alt' not in attrs:self.unnamed_images=True
        if tag=='button':
            self.in_button=True
            self.buttons.append(bool(attrs.get('aria-label') or attrs.get('aria-labelledby') or attrs.get('title')))
        if tag == 'meta' and (attrs.get('name') or '').lower() == 'viewport':
            self.viewport = bool(attrs.get('content'))
        if tag == 'style': self.in_style = True
        if 'mermaid' in (attrs.get('class') or '').split(): self.mermaid = True
        if tag == 'a' and (attrs.get('href') or '').startswith('#'):
            self.anchors.append(attrs['href'][1:])
        resources = {'script': ('src',), 'img': ('src', 'srcset'), 'link': ('href',),
                     'iframe': ('src',), 'video': ('src', 'poster'), 'audio': ('src',),
                     'source': ('src', 'srcset'), 'image': ('href', 'xlink:href'),
                     'use': ('href', 'xlink:href')}
        if tag == 'link' and not set((attrs.get('rel') or '').lower().split()) & {'stylesheet', 'icon', 'preload', 'modulepreload', 'manifest'}:
            return
        for key in resources.get(tag, ()):
            value = (attrs.get(key) or '').strip()
            if value and not value.lower().startswith(('data:', '#')):
                self.remote = True
        if attrs.get('style'): self.styles.append(attrs['style'])

    def handle_endtag(self, tag):
        if tag == 'style': self.in_style = False
        if tag == 'button': self.in_button = False

    def handle_data(self, data):
        if self.in_style: self.styles.append(data)
        if self.in_button and data.strip():self.buttons[-1]=True


def review(source):
    document = _Document()
    parse_failed = False
    try:
        document.feed(source)
        document.close()
    except (AssertionError, ValueError):
        parse_failed = True
    css = re.sub(r'/\*.*?\*/', '', '\n'.join(document.styles), flags=re.S)
    warnings = []
    def add(code, message): warnings.append({'code': code, 'message': message})
    urls = re.findall(r'url\(\s*[\"\']?([^\)\"\']+)', css, re.I)
    if parse_failed:
        add('invalid_markup', 'HTML 标记无法完整检查，请核对文档结构。')
    if document.remote or re.search(r'@import\b', css, re.I) or any(not u.strip().lower().startswith(('data:', '#')) for u in urls):
        add('blocked_resources', '预览禁止外部或相对路径资源；图片、字体、CSS、脚本应内联或使用 data:。来源超链接可以保留。')
    if document.mermaid:
        add('diagram_source', '检测到 Mermaid 容器；预览不会自动渲染它。若用于展示图示，请改成内联 SVG/CSS 图，而不是直接显示源码。')
    if document.duplicate_ids:
        add('duplicate_ids','存在重复 id，目录或交互可能定位到错误元素。')
    if document.unnamed_images:
        add('image_description','部分图片缺少 alt，请为内容图片添加说明，装饰图片使用空 alt。')
    if any(not named for named in document.buttons):
        add('unnamed_button','部分按钮缺少文本或可访问名称，请补充 aria-label。')
    if not document.viewport:
        add('missing_viewport', '缺少有效 viewport，移动端可能按桌面宽度缩放。')
    if any(not target or target not in document.ids for target in document.anchors):
        add('broken_anchor', '存在空锚点或找不到目标的页内链接；请检查目录和按钮。')
    return {'method': 'static', 'warnings': warnings,
            'note': '有限源码检查；未运行页面，不证明布局、交互、无障碍或内容准确性通过。'}
