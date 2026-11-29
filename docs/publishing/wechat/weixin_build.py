#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Senly 产品功能说明书 -> 微信公众号草稿转换器
输出: weixin_articles.json (articles + 图片占位符), weixin_images.json (base64图片列表)
"""
import json
import re
import sys
from html.parser import HTMLParser

SRC = "Senly_产品功能说明书_无侧栏版.html"

# ---------- 1. 解析 HTML 为树 ----------
VOID = {"img", "br", "col", "hr", "input", "meta", "link", "source", "wbr"}


class Node:
    __slots__ = ("tag", "attrs", "children", "text")

    def __init__(self, tag=None, attrs=None, text=None):
        self.tag = tag          # str=元素, None=文本节点
        self.attrs = attrs or {}
        self.children = []
        self.text = text


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = Node(tag, dict(attrs))
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(Node(text=data))


def parse(html):
    b = TreeBuilder()
    b.feed(html)
    return b.root


def get_classes(node):
    return (node.attrs.get("class") or "").split()


# ---------- 2. 图片收集 ----------
images = []          # [{idx, data, alt}]
img_map = {}         # src指纹 -> 占位符（保证同一图片重复渲染不重复收集）


def img_placeholder(node):
    src = node.attrs.get("src", "")
    m = re.match(r"data:image/(\w+);base64,(.+)", src, re.S)
    if not m:
        return None
    key = hash(m.group(2))
    if key in img_map:
        return img_map[key]
    idx = len(images)
    ph = "%%WXIMG%d%%" % idx
    images.append({"idx": idx, "ext": m.group(1), "data": m.group(2),
                   "alt": node.attrs.get("alt", "")})
    img_map[key] = ph
    return ph


# ---------- 3. 转换 ----------
DROP_TAGS = {"script", "style", "colgroup", "col", "button", "dialog",
             "source", "input"}
DROP_CLASSES = {"skip", "progress", "toolbar", "zoom-hint", "chapter-kicker",
                "actions", "breadcrumb"}

P = "margin:0 0 14px;font-size:15px;line-height:1.85;color:#333;text-align:justify;"


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text_of(node):
    if node.tag is None:
        return node.text
    return "".join(text_of(c) for c in node.children)


def render(node):
    """返回 HTML 字符串（可能为空）"""
    if node.tag is None:
        return esc(node.text) if node.text.strip() != "" or node.text == " " else esc(node.text)

    cls = get_classes(node)
    tag = node.tag
    kids = node.children

    # figure-open 按钮：展开取图片（需在 button 丢弃规则之前）
    if "figure-open" in cls:
        return "".join(render(c) for c in kids)

    if tag in DROP_TAGS:
        return ""

    if any(c in DROP_CLASSES for c in cls):
        return ""

    # --- <img> ---
    if tag == "img":
        ph = img_placeholder(node)
        if ph is None:
            return ""
        w = "width:42%;max-width:180px;" if "hero-ip" in cls else "width:100%;"
        return f'<img src="{ph}" alt="{esc(node.attrs.get("alt",""))}" style="{w}display:block;margin:0 auto 10px;border-radius:6px;"/>'

    # --- 标题 ---
    if tag == "h1":
        inner = "".join(render(c) for c in kids)
        return f'<h1 style="margin:6px 0 10px;font-size:23px;font-weight:700;color:#075d45;text-align:center;line-height:1.4;">{inner}</h1>'
    if tag == "h2":
        inner = "".join(render(c) for c in kids)
        return f'<h2 style="margin:30px 0 4px;font-size:19px;font-weight:700;color:#075d45;line-height:1.4;">{inner}</h2>'
    if tag == "h3":
        inner = "".join(render(c) for c in kids)
        return f'<h3 style="margin:26px 0 10px;font-size:17px;font-weight:700;color:#18211e;border-left:4px solid #8ebf69;padding-left:10px;line-height:1.5;">{inner}</h3>'
    if tag == "h4":
        inner = "".join(render(c) for c in kids)
        return f'<strong style="font-size:14px;color:#18211e;">{inner}</strong>'

    # --- 段落 ---
    if tag == "p":
        inner = "".join(render(c) for c in kids)
        style = P
        if "revision" in cls:
            style = "margin:14px 0;font-size:12px;color:#87988d;line-height:1.7;"
        elif "strap" in cls:
            style = "margin:6px 0 14px;font-size:14px;color:#65716b;line-height:1.8;text-align:center;"
        elif "org" in cls or "eyebrow" in cls:
            style = "margin:0 0 4px;font-size:12px;font-weight:700;letter-spacing:.15em;color:#075d45;text-align:center;"
        return f'<p style="{style}">{inner}</p>'

    # --- 链接 ---
    if tag == "a":
        href = node.attrs.get("href", "")
        inner = "".join(render(c) for c in kids)
        if href.startswith("http"):
            return f'<a href="{esc(href)}" style="color:#075d45;">{inner}</a>'
        return inner  # 相对链接/锚点 -> 纯文本

    # --- 列表 ---
    if tag in ("ul", "ol"):
        inner = "".join(render(c) for c in kids)
        return f'<{tag} style="margin:0 0 14px;padding-left:22px;font-size:15px;line-height:1.85;color:#333;">{inner}</{tag}>'
    if tag == "li":
        return f'<li style="margin:0 0 6px;">{"".join(render(c) for c in kids)}</li>'

    # --- 表格 ---
    if tag == "table":
        inner = "".join(render(c) for c in kids)
        return f'<table style="border-collapse:collapse;width:100%;font-size:13px;margin:14px 0;line-height:1.6;">{inner}</table>'
    if tag == "thead":
        return "".join(render(c) for c in kids)
    if tag == "tbody":
        return "".join(render(c) for c in kids)
    if tag == "tr":
        inner = "".join(render(c) for c in kids)
        bg = "background:#fafcfa;" if "even" in cls else ""
        return f'<tr style="{bg}">{inner}</tr>'
    if tag == "th":
        inner = "".join(render(c) for c in kids)
        return f'<th style="background:#f3f7f4;border:1px solid #dfe7e2;padding:8px 10px;text-align:left;font-weight:600;color:#18211e;white-space:nowrap;">{inner}</th>'
    if tag == "td":
        inner = "".join(render(c) for c in kids)
        return f'<td style="border:1px solid #dfe7e2;padding:8px 10px;color:#333;vertical-align:top;">{inner}</td>'

    # --- figure ---
    if tag == "figure":
        inner = "".join(render(c) for c in kids)
        return f'<figure style="margin:20px 0;">{inner}</figure>'
    if tag == "figcaption":
        inner = "".join(render(c) for c in kids)
        return f'<figcaption style="margin:8px 0 0;font-size:12px;color:#87988d;line-height:1.7;text-align:left;">{inner}</figcaption>'
    if "figure-heading" in cls:
        # 图 01 ｜ 标题
        num, title = "", ""
        for c in kids:
            if c.tag is None:
                continue
            t = text_of(c).strip()
            if "figure-number" in get_classes(c):
                num = t
            elif c.tag == "h4":
                title = t
        label = f'{num} ｜ {title}' if num else title
        return f'<p style="margin:0 0 10px;font-size:13px;font-weight:600;color:#075d45;">{esc(label)}</p>'
    if "figure-source" in cls:
        return f'<span> {esc(text_of(node).strip())}</span>'

    # --- scope-note / 阅读说明 ---
    if "scope-note" in cls:
        inner = "".join(render(c) for c in kids)
        return f'<section style="background:#f3f7f4;border-left:4px solid #075d45;padding:12px 14px;margin:16px 0;font-size:13px;color:#444;line-height:1.75;border-radius:0 8px 8px 0;">{inner}</section>'

    # --- metrics -> 一行数据条 ---
    if "metrics" in cls:
        parts = []
        for d in kids:
            if d.tag != "div":
                continue
            num = txt = ""
            for c in d.children:
                if c.tag == "strong":
                    num = text_of(c).strip()
                elif c.tag == "span":
                    txt = text_of(c).strip()
            if num:
                parts.append(f'<strong style="color:#075d45;">{esc(num)}</strong> {esc(txt)}')
        sep = '<span style="color:#cfdcd4;margin:0 6px;">｜</span>'
        return f'<p style="margin:12px 0;padding:10px 12px;background:#f3f7f4;border-radius:8px;font-size:13px;color:#333;text-align:center;line-height:2;">{sep.join(parts)}</p>'

    # --- details 展开 ---
    if tag == "details":
        return "".join(render(c) for c in kids)
    if tag == "summary":
        inner = "".join(render(c) for c in kids)
        return f'<p style="margin:24px 0 10px;font-size:16px;font-weight:700;color:#075d45;">{inner}</p>'

    # --- hero 结构 ---
    if "hero" in cls:
        return "".join(render(c) for c in kids)
    if "hero-meta" in cls:
        parts = [esc(text_of(c).strip()) for c in kids if text_of(c).strip()]
        return f'<p style="margin:0 0 16px;font-size:12px;color:#87988d;text-align:center;">{" ｜ ".join(parts)}</p>'
    if "edition" in cls:
        return ""
    if "hero-top" in cls or "hero-content" in cls or "hero-text" in cls:
        return "".join(render(c) for c in kids)

    # --- 章节 header ---
    if tag == "header":
        return "".join(render(c) for c in kids)
    if "source-list" in cls:
        out = []
        for d in kids:
            if d.tag != "div":
                continue
            label = txt = ""
            extra = []
            for c in d.children:
                t = text_of(c).strip()
                if c.tag == "b":
                    label = t
                elif c.tag == "a":
                    continue
                elif c.tag == "p":
                    extra.append(t)
                elif t and c.tag is None:
                    txt += " " + t
            line = f'<strong style="color:#18211e;">{esc(label)}</strong>　{esc(txt.strip())}'
            for e in extra:
                line += f'<br/><span style="color:#65716b;">{esc(e)}</span>'
            out.append(f'<p style="{P}">{line}</p>')
        return "".join(out)
    if "index-details" in cls:
        return "".join(render(c) for c in kids)

    # --- footer ---
    if tag == "footer" or "footer" in cls:
        strong, span = "", ""
        for c in kids:
            if c.tag == "strong":
                strong = text_of(c).strip()
            elif c.tag == "span":
                span = text_of(c).strip()
        return (f'<section style="margin:30px 0 10px;padding-top:14px;border-top:1px solid #e0e8e3;'
                f'font-size:12px;color:#87988d;text-align:center;line-height:1.8;">'
                f'<strong style="color:#075d45;font-size:13px;">{esc(strong)}</strong><br/>{esc(span)}</section>')

    # --- 通用容器 ---
    if tag in ("div", "section", "main", "article", "span", "b", "strong",
               "em", "i", "code", "blockquote", "header", "small"):
        inner = "".join(render(c) for c in kids)
        if tag in ("b", "strong"):
            return f'<strong style="color:#18211e;">{inner}</strong>'
        if tag == "span":
            if "figure-number" in cls:
                return f'<strong style="color:#075d45;">{inner}</strong>'
            return inner
        if tag == "code":
            return f'<code style="background:#f3f7f4;padding:1px 5px;border-radius:4px;font-size:13px;">{inner}</code>'
        if tag == "blockquote":
            return f'<blockquote style="margin:14px 0;padding:10px 14px;border-left:4px solid #dcf09b;background:#fafcfa;color:#555;font-size:14px;line-height:1.8;">{inner}</blockquote>'
        return inner

    # --- h2 里的编号 span 等 fallback ---
    return "".join(render(c) for c in kids)


# chapter-head 内的说明 p 处理：先给 chapter-head 的 p 打标记
def fix_chapter_intro(root):
    for sec in iter_tree(root):
        if sec.tag == "section" and "chapter" in get_classes(sec):
            for h in sec.children:
                if h.tag == "header" and "chapter-head" in get_classes(h):
                    for c in h.children:
                        if c.tag == "p":
                            c.attrs["data-intro"] = "1"


def iter_tree(node):
    yield node
    for c in node.children:
        yield from iter_tree(c)


def render_with_intro(node):
    """chapter-head 的 p 转成灰色说明行"""
    if node.tag == "p" and node.attrs.get("data-intro") == "1":
        inner = "".join(render(c) for c in node.children)
        return f'<p style="margin:0 0 18px;font-size:14px;color:#65716b;border-bottom:1px solid #e0e8e3;padding-bottom:14px;line-height:1.7;">{inner}</p>'
    return render(node)


# 打补丁：render 内部递归也应走 render_with_intro
_orig_render = render
def render(node):
    if node.tag == "p" and node.attrs.get("data-intro") == "1":
        inner = "".join(_orig_render(c) for c in node.children)
        return f'<p style="margin:0 0 18px;font-size:14px;color:#65716b;border-bottom:1px solid #e0e8e3;padding-bottom:14px;line-height:1.7;">{inner}</p>'
    return _orig_render(node)


# ---------- 4. 主流程 ----------
def main():
    html = open(SRC, encoding="utf-8").read()
    body = re.search(r"<body[^>]*>(.*)</body>", html, re.S).group(1)
    root = parse(body)
    fix_chapter_intro(root)

    # 顶层结构: a.skip, div.progress, main > div.document > [...]
    doc = None
    for n in root.children:
        if n.tag == "main":
            for m in n.children:
                if m.tag == "div" and "document" in get_classes(m):
                    doc = m
    if doc is None:
        print("未找到 document 容器", file=sys.stderr)
        sys.exit(1)

    # 过滤顶层块
    blocks = []
    for c in doc.children:
        cls = get_classes(c)
        if any(x in cls for x in ("toolbar",)):
            continue
        if c.tag is None and c.text.strip() == "":
            continue
        blocks.append(c)

    # 渲染所有块
    rendered_blocks = []
    for b in blocks:
        h = render(b)
        if h.strip():
            rendered_blocks.append({"block": b, "html": h})

    # ---- 按章拆分 ----
    # 第一篇 = 封面(hero/scope-note) + 第一章；其余章节各一篇；附录单独成篇
    articles_spec = [{"title": "封面", "blocks": []}]
    for b in rendered_blocks:
        bl = b["block"]
        cls = get_classes(bl)
        if bl.tag == "section" and "chapter" in cls:
            h2 = next((x for x in iter_tree(bl) if x.tag == "h2"), None)
            t = re.sub(r"\s+", " ", text_of(h2).strip()) if h2 else "章节"
            current = {"title": t, "blocks": []}
            articles_spec.append(current)
            current["blocks"].append(b)
        else:
            is_tail = any(k in cls for k in ("footer",)) or (
                bl.tag == "section" and any(
                    x.tag == "h2" and ("索引" in text_of(x) or "依据" in text_of(x) or "对照" in text_of(x))
                    for x in iter_tree(bl)))
            if is_tail:
                if "footer" in cls:
                    articles_spec[-1]["blocks"].append(b)
                    continue
                t = "附录"
                for x in iter_tree(bl):
                    if x.tag == "h2":
                        t = re.sub(r"\s+", " ", text_of(x).strip())
                        break
                current = {"title": t, "blocks": []}
                articles_spec.append(current)
                current["blocks"].append(b)
            else:
                articles_spec[-1]["blocks"].append(b)

    # ---- 封面篇合并进第一篇章节 ----
    out_articles = []
    if articles_spec[0]["title"] == "封面" and len(articles_spec) > 1:
        cover_html = "".join(x["html"] for x in articles_spec[0]["blocks"])
        first = articles_spec[1]
        out_articles.append({"title": first["title"],
                             "html": cover_html + "".join(x["html"] for x in first["blocks"])})
        rest = articles_spec[2:]
    else:
        rest = articles_spec
    for a in rest:
        out_articles.append({"title": a["title"],
                             "html": "".join(x["html"] for x in a["blocks"])})

    # ---- 超长文章二次拆分（按公众号图片URL展开后的估算长度） ----
    LIMIT = 19000   # 公众号单篇 content 上限 2 万字符，留安全余量

    def est_len(html):
        return len(html) + 120 * len(re.findall(r"%WXIMG\d+%", html))

    final = []
    for a in out_articles:
        if est_len(a["html"]) <= LIMIT:
            final.append(a)
            continue
        # 该篇的组成块；若整篇只对应一个 section 块，则按其子节点细拆
        blocks_a = [x for x in rendered_blocks if x["html"] and x["html"] in a["html"]]
        sub_blocks = []
        for x in blocks_a:
            bl = x["block"]
            if bl.tag == "section" and "chapter" in get_classes(bl):
                for c in bl.children:
                    h = render(c)
                    if h.strip():
                        sub_blocks.append(h)
            else:
                sub_blocks.append(x["html"])
        chunks, buf, size = [], [], 0
        for h in sub_blocks:
            buf.append(h)
            size += est_len(h)
            if size > LIMIT * 0.85:
                chunks.append("".join(buf))
                buf, size = [], 0
        if buf:
            chunks.append("".join(buf))
        if len(chunks) == 1:
            final.append(a)
            continue
        for i, ch in enumerate(chunks):
            if i > 0:
                ch = (f'<p style="margin:0 0 16px;font-size:13px;font-weight:600;'
                      f'color:#87988d;letter-spacing:.1em;">{esc(a["title"])} · 续</p>' + ch)
            final.append({"title": f'{a["title"]}（{i+1}）', "html": ch})

    # 清理空占位
    final = [a for a in final if a["html"].strip()]

    # ---- 合并到 8 篇以内（公众号单草稿上限）----
    MAX_ART = 8
    while len(final) > MAX_ART:
        # 找相邻两篇合并后最小的组合
        best_i, best_size = 0, None
        for i in range(len(final) - 1):
            s = est_len(final[i]["html"]) + est_len(final[i + 1]["html"])
            if s <= LIMIT and (best_size is None or s < best_size):
                best_i, best_size = i, s
        if best_size is None:   # 没有可合并的组合，交由推送脚本分多个草稿
            break
        a, b2 = final[best_i], final[best_i + 1]
        merged = {
            "title": (a["title"] if not b2["title"].startswith(a["title"].split("（")[0])
                      else a["title"]) + " / " + b2["title"],
            "html": a["html"] + b2["html"],
        }
        # 标题去重简化：若两篇同章拆分（含"（n）"），沿用前者标题
        if "（1）" in a["title"]:
            merged["title"] = re.sub(r"（1）$", "", a["title"]) + "（续）"
        final[best_i:best_i + 2] = [merged]

    json.dump(final, open("weixin_articles.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump(images, open("weixin_images.json", "w", encoding="utf-8"))
    print(f"文章数: {len(final)}  图片数: {len(images)}")
    for i, a in enumerate(final):
        print(f"  [{i}] {a['title']}  估算{est_len(a['html'])}字符")


if __name__ == "__main__":
    main()
