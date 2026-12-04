"""R475 (docs/WEB_ADDRESS_INPUT.md): the main text of a web page, without a model and without a new dependency (the standard library's `html.parser` only).

  decode(body, header_charset)      bytes to text: BOM, then the header's charset, then the page's own <meta charset>, then UTF-8, then Windows-1252 (never raises)
  extract(html, url)                {"title", "site", "published", "lang", "description", "text", "words", "chars", "headings", "signals"}
  extract_plain(text, url)          the same shape for a text/plain answer

How the main text is found (the "readability" idea, reduced to what we need):
  1. The page becomes a small tree. Whole subtrees that never hold the article are dropped while parsing: scripts, styles, forms, navigation, footers, asides, frames, media,
     and anything HIDDEN (the `hidden` attribute, aria-hidden, display:none, visibility:hidden, zero font size or opacity, screen-reader-only classes). Hidden text is where a
     prompt injection hides; what a reader cannot see is never read.
  2. Every paragraph-like element gives points to its parent and half to its grandparent (length and commas); a candidate loses points for the share of its text that is
     link text and for class or id names such as "comments", "related", "cookie", "newsletter"; <article> and <main> get a bonus. The best candidate wins, and grows to its
     parent while its siblings hold a good part of the text (an article split over several sections).
  3. The winner is written out in reading order: headings as "## ...", paragraphs, list items as "- ...", table rows, code blocks. Blocks that are mostly links, and
     blocks named like comments, sharing, related stories, cookie or sign-up boxes, are skipped.
  4. Title, site, publish date and language come from the page's own metadata (Open Graph, JSON-LD, <time>, <html lang>), each cleaned to plain text.
`signals` says what the page looks like (a password field, a "turn on JavaScript" note, an empty app shell, paywall metadata, "subscribe to keep reading" sentences, a robots
"noai" tag): common/web_source.py turns them into a plain refusal instead of a video made from an error page. Nothing here logs or stores text.
"""
import codecs
import json
import re
import unicodedata
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

MAX_TEXT_CHARS = 300_000        # the same ceiling as an attached document (deck_limits.DOC_MAX_CHARS); a longer page is cut here, the planner reads less anyway
MAX_NODES = 250_000             # a page with more elements than this is cut off (a parser bomb costs a bounded amount of memory)
MAX_DEPTH = 400

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_DROP = {"script", "style", "template", "svg", "canvas", "iframe", "object", "embed", "video", "audio", "picture", "form", "button", "select", "textarea", "nav", "footer", "aside",
         "dialog", "menu", "figure", "map", "math", "head", "noscript"}
_BLOCK = {"p", "div", "section", "article", "main", "header", "ul", "ol", "li", "dl", "dt", "dd", "table", "thead", "tbody", "tfoot", "tr", "td", "th", "pre", "blockquote", "h1", "h2",
          "h3", "h4", "h5", "h6", "hr", "address", "details", "summary", "body", "html", "center", "fieldset", "caption"}
_AUTO_CLOSE_P = _BLOCK - {"body", "html"}
_HEAD = {"h1", "h2", "h3", "h4", "h5", "h6"}
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d])|opacity\s*:\s*0(?![.\d])|(?:^|;)\s*(?:width|height)\s*:\s*0(?:px)?\s*(?:;|$)|"
                           r"text-indent\s*:\s*-\d{3,}|(?:left|top)\s*:\s*-\d{4,}|clip\s*:\s*rect\(\s*0", re.I)
_HIDDEN_CLASS = re.compile(r"(?:^|[\s_-])(sr-only|visually-hidden|visuallyhidden|screen-reader-text|screen-reader|hidden|hide|d-none|invisible|offscreen)(?:$|[\s_])", re.I)
_UNLIKELY = re.compile(r"(?:^|[\s_-])(comments?|disqus|respond|replies|share|sharing|social|related|recommend\w*|promo\w*|newsletter|subscribe|subscription|signup|sign-up|login|cookies?|"
                       r"consent|gdpr|banner|sidebar|breadcrumbs?|pagination|pager|ad|ads|advert\w*|sponsor\w*|popup|modal|overlay|widget|toolbar|masthead|outbrain|taboola|menu|"
                       r"navbar|nav|skip|paywall|meter|tags|taglist|author-bio|byline|dateline|meta|toc|table-of-contents|feedback|rating|reviews?|testimonials?|most-read|trending|popular)(?:$|[\s_-])", re.I)
_LIKELY = re.compile(r"(?:^|[\s_-])(article|body|content|entry|main|post|text|story|blog|prose|markdown|doc|docs|documentation|product|description)(?:$|[\s_-])", re.I)
_SPACE = re.compile(r"[ \t\r\f\v  -   　]+")
_PAYWALL_WORDS = re.compile(
    r"subscribe to (continue|keep) reading|subscribe to read|to continue reading|already a subscriber|subscribers only|for subscribers|become a (member|subscriber) to|"
    r"sign in to (continue|read)|log in to (continue|read)|create a free account to|you have reached your (free )?article limit|this (article|content|story) is (for|reserved for|exclusive to)|"
    r"suscr[ií]bete para (seguir|continuar) leyendo|contenido exclusivo para suscriptores|solo para suscriptores|inicia sesi[oó]n para (seguir|continuar|leer)|ya soy suscriptor|"
    r"hazte (socio|suscriptor) para", re.I)
_BOT_WORDS = re.compile(r"verify (that )?you are (a )?human|checking your browser|are you a robot|unusual traffic|enable cookies to continue|access denied|attention required|"
                        r"captcha|comprueba que eres humano|no eres un robot", re.I)
_JS_WORDS = re.compile(r"(enable|turn on|requires?|need to enable|activate) javascript|javascript (is )?(required|disabled|must be enabled)|without javascript|"
                       r"(activa|habilita|necesitas?) javascript|javascript (est[aá] )?desactivado", re.I)
_SHELL_IDS = {"root", "app", "__next", "__nuxt", "___gatsby", "svelte", "app-root", "react-root", "main-app"}
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_ARTICLE_TYPES = {"article", "newsarticle", "blogposting", "techarticle", "report", "scholarlyarticle", "reportagenewsarticle", "analysisnewsarticle", "opinionnewsarticle", "product",
                  "webpage", "howto", "recipe", "faqpage"}


# ---------------------------------------------------------------------------------------------- bytes to text
def _codec(name: str) -> Optional[str]:
    n = (name or "").strip().strip("\"'").lower()
    if not n or len(n) > 40:
        return None
    if n in ("iso-8859-1", "iso8859-1", "latin1", "latin-1", "ascii", "us-ascii", "ansi_x3.4-1968"):   # what browsers do: these labels mean Windows-1252
        return "cp1252"
    try:
        info = codecs.lookup(n)
    except LookupError:
        return None
    c = info.name.replace("_", "-")
    if not getattr(info, "_is_text_encoding", True) or c in ("utf-7", "unicode-escape", "raw-unicode-escape", "punycode", "idna", "undefined", "mbcs", "oem", "charmap"):
        return None   # codecs that TRANSFORM text (UTF-7 hides markup from a reader, rot13, escapes) are never honoured
    return info.name


def decode(body: bytes, header_charset: str = "") -> str:
    """The page as text. A wrong label never fails the read: undecodable bytes become the replacement character."""
    if body[:3] == b"\xef\xbb\xbf":
        return body[3:].decode("utf-8", "replace")
    if body[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return body.decode("utf-16", "replace")
    c = _codec(header_charset)
    if not c:
        m = re.search(rb"<meta[^>]{0,200}charset\s*=\s*[\"']?\s*([A-Za-z0-9._:-]{1,40})", body[:4096], re.I)
        c = _codec(m.group(1).decode("ascii", "replace")) if m else None
    if c and c not in ("utf-16", "utf-16-le", "utf-16-be", "utf-32"):   # a meta tag we could read as ASCII is not UTF-16
        try:
            return body.decode(c, "replace")
        except (LookupError, ValueError):
            pass
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("cp1252", "replace")


def clean_text(text: str) -> str:
    """Plain text for storage: NFC, no control or invisible format characters (zero-width, direction overrides, Unicode "tag" characters: all ways to hide instructions from
    the eye), runs of spaces collapsed, at most one empty line in a row."""
    t = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    t = "".join(ch for ch in t if ch == "\n" or ch == "\t" or (unicodedata.category(ch) not in ("Cc", "Cf", "Co", "Cs", "Cn") or ch in "‌‍"))
    t = "\n".join(_SPACE.sub(" ", ln).strip() for ln in t.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def one_line(text: Any, limit: int = 200) -> str:
    """A metadata value (title, site) as one short plain line: tags, brackets and quotes that could pose as markup are removed."""
    if not isinstance(text, str):
        return ""
    t = clean_text(re.sub(r"<[^>]{0,400}>", " ", text)).replace("\n", " ")
    t = re.sub(r"[<>\[\]{}`\"\\]", "", t)
    t = _SPACE.sub(" ", t).strip()
    return t[:limit].rstrip()


def words_of(text: str) -> int:
    """Words; a text without spaces between words (Chinese, Japanese, Thai) counts two characters as a word, so its length is not read as 'almost nothing'."""
    w = len(text.split())
    cjk = sum(1 for ch in text if "぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" or "฀" <= ch <= "๿" or "가" <= ch <= "힯")
    return w + cjk // 2


# ---------------------------------------------------------------------------------------------- the tree
class _Node:
    __slots__ = ("tag", "attrs", "kids", "parent", "tlen", "llen", "score", "links")

    def __init__(self, tag: str, attrs: Dict[str, str], parent: Optional["_Node"]):
        self.tag, self.attrs, self.kids, self.parent = tag, attrs, [], parent
        self.tlen = self.llen = self.links = 0
        self.score = 0.0

    def label(self) -> str:
        return (self.attrs.get("class", "") + " " + self.attrs.get("id", "")).strip()


def _hidden(tag: str, a: Dict[str, str]) -> bool:
    if "hidden" in a or a.get("aria-hidden", "").strip().lower() == "true":
        return True
    if a.get("style") and _HIDDEN_STYLE.search(a["style"]):
        return True
    return bool(a.get("class") and _HIDDEN_CLASS.search(a["class"]))


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("html", {}, None)
        self.cur = self.root
        self.depth = 0
        self.skip = 0                    # inside a dropped subtree: nesting depth
        self.skip_tag = ""
        self.n = 0
        self.meta: List[Dict[str, str]] = []
        self.title_parts: List[str] = []
        self.in_title = False
        self.ld: List[str] = []
        self.in_ld = False
        self.in_noscript = 0
        self.noscript: List[str] = []
        self.html_lang = ""
        self.times: List[str] = []
        self.password = False
        self.scripts = 0
        self.shell_ids: List[_Node] = []
        self.canonical = ""

    # -- parser events
    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs[:40]}
        if tag == "html" and a.get("lang"):
            self.html_lang = a["lang"]
        if tag == "meta":
            self.meta.append(a)
        elif tag == "link" and "canonical" in a.get("rel", "").lower():
            self.canonical = a.get("href", "")
        elif tag == "title" and not self.skip_tag in ("svg",):
            self.in_title = True
        elif tag == "time" and a.get("datetime"):
            self.times.append(a["datetime"])
        elif tag == "input" and a.get("type", "").lower() == "password":
            self.password = True
        elif tag == "script":
            self.scripts += 1
            self.in_ld = "ld+json" in a.get("type", "").lower()
        if tag == "noscript":
            self.in_noscript += 1
        if self.skip:
            if tag == self.skip_tag and tag not in _VOID:
                self.skip += 1
            return
        if tag in _VOID:
            if tag == "br":
                self.cur.kids.append("\n")
            return
        if tag in _DROP or _hidden(tag, a) or self.n >= MAX_NODES or self.depth >= MAX_DEPTH:
            self.skip, self.skip_tag = 1, tag
            return
        if tag == "header" and not self._inside(("article", "main")):   # the page's own header is navigation; an article's header holds its title and stays
            self.skip, self.skip_tag = 1, tag
            return
        if tag in _AUTO_CLOSE_P:
            self._close_open("p")
        if tag == "li":
            self._close_open("li", stop=("ul", "ol"))
        node = _Node(tag, a, self.cur)
        self.cur.kids.append(node)
        self.cur = node
        self.depth += 1
        self.n += 1
        if a.get("id", "").lower() in _SHELL_IDS or tag in ("app-root",):
            self.shell_ids.append(node)

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        elif tag == "script":
            self.in_ld = False
        elif tag == "noscript":
            self.in_noscript = max(0, self.in_noscript - 1)
        if self.skip:
            if tag == self.skip_tag:
                self.skip -= 1
                if not self.skip:
                    self.skip_tag = ""
            return
        if tag in _VOID:
            return
        n = self.cur
        while n is not None and n is not self.root and n.tag != tag:
            n = n.parent
        if n is None or n is self.root:
            return                        # an end tag with no open start tag
        while self.cur is not n:
            self._up()
        self._up()

    def handle_data(self, data: str) -> None:
        if self.in_title and len(self.title_parts) < 20:
            self.title_parts.append(data)
        if self.in_ld and sum(map(len, self.ld)) < 400_000:
            self.ld.append(data)
        if self.in_noscript and sum(map(len, self.noscript)) < 4000:
            self.noscript.append(data)
        if self.skip or not data:
            return
        self.cur.kids.append(data)

    # -- helpers
    def _up(self) -> None:
        if self.cur.parent is not None:
            self.cur = self.cur.parent
            self.depth -= 1

    def _inside(self, tags: Tuple[str, ...]) -> bool:
        n: Optional[_Node] = self.cur
        while n is not None:
            if n.tag in tags:
                return True
            n = n.parent
        return False

    def _close_open(self, tag: str, stop: Tuple[str, ...] = ()) -> None:
        n: Optional[_Node] = self.cur
        hops = 0
        while n is not None and n is not self.root and hops < 8:
            if n.tag == tag:
                while self.cur is not n:
                    self._up()
                self._up()
                return
            if n.tag in stop or (n.tag in _BLOCK and tag == "p"):
                return
            n, hops = n.parent, hops + 1


def _measure(node: _Node, in_link: bool = False) -> None:
    """Text length, link-text length and link count of every node (iterative: a deep page never hits the recursion limit)."""
    stack: List[Tuple[_Node, bool, int]] = [(node, in_link, 0)]
    while stack:
        n, link, i = stack.pop()
        if i == 0:
            n.tlen = n.llen = n.links = 0
        here = link or n.tag == "a"
        while i < len(n.kids):
            k = n.kids[i]
            i += 1
            if isinstance(k, str):
                ln = len(k.strip())
                n.tlen += ln
                if here:
                    n.llen += ln
            else:
                stack.append((n, link, i))
                stack.append((k, here, 0))
                break
        else:
            if n.tag == "a":
                n.links += 1
            if n.parent is not None:
                n.parent.tlen += n.tlen
                n.parent.llen += n.llen
                n.parent.links += n.links


def _walk(node: _Node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(k for k in reversed(n.kids) if not isinstance(k, str))


def _direct_text(n: _Node) -> int:
    return sum(len(k.strip()) for k in n.kids if isinstance(k, str))


def _unlikely(n: _Node, total: int) -> bool:
    """Named like comments, sharing, related stories, cookie or sign-up boxes, and not the bulk of the page (a <body class="has-sidebar"> is not a sidebar)."""
    if n.tag in ("body", "html", "article", "main"):
        return False
    lab = n.label()
    return bool(lab and _UNLIKELY.search(lab) and not (total and n.tlen > 0.4 * total))


def _inner(n: _Node) -> str:
    out: List[str] = []
    stack: List[Any] = [n]
    while stack:
        k = stack.pop()
        if isinstance(k, str):
            out.append(k)
        else:
            stack.extend(reversed(k.kids))
    return _SPACE.sub(" ", " ".join("".join(out).split())).strip()


def _raw(n: _Node) -> str:
    """The text of a node with its own line breaks and spaces (a code block)."""
    out: List[str] = []
    stack: List[Any] = [n]
    while stack:
        k = stack.pop()
        if isinstance(k, str):
            out.append(k)
        else:
            stack.extend(reversed(k.kids))
    return "".join(out)


def _pick(root: _Node) -> Optional[_Node]:
    total = root.tlen
    cands: Dict[int, _Node] = {}
    for n in _walk(root):
        if n.tag in ("p", "pre", "blockquote", "td", "li", "dd") or (n.tag in ("div", "section") and _direct_text(n) >= 80):
            ln = n.tlen if n.tag != "div" and n.tag != "section" else _direct_text(n)
            if ln < 25:
                continue
            text_commas = sum(k.count(",") + k.count("、") + k.count("،") for k in n.kids if isinstance(k, str))
            s = 1.0 + text_commas + min(ln // 100, 3)
            if n.tag == "li":
                s *= 0.5
            target = n if n.tag in ("div", "section") else n.parent
            for up, share in ((target, 1.0), (target.parent if target is not None else None, 0.5), (target.parent.parent if target is not None and target.parent is not None else None, 0.25)):
                if up is not None:
                    up.score += s * share
                    cands[id(up)] = up
    best, best_s = None, 0.0
    for n in cands.values():
        if _unlikely(n, total) or any(_unlikely(p, total) for p in _parents(n)):
            continue
        s = n.score * (1.0 - (n.llen / n.tlen if n.tlen else 0.0))
        lab = n.label()
        if lab and _LIKELY.search(lab):
            s += 25
        if n.tag == "article":
            s += 30
        elif n.tag == "main" or n.attrs.get("role", "").lower() == "main":
            s += 20
        n.score = s
        if s > best_s:
            best, best_s = n, s
    if best is None:
        return None
    while best.parent is not None and best.parent.tag != "html":   # grow while the siblings hold a good part of the text (an article split over sections)
        sib = sum(k.tlen - k.llen for k in best.parent.kids if not isinstance(k, str) and k is not best and not _unlikely(k, total) and k.tlen and k.llen / k.tlen < 0.5)
        if sib >= 0.3 * max(1, best.tlen - best.llen):
            best = best.parent
        else:
            break
    return best


def _parents(n: _Node):
    p = n.parent
    while p is not None:
        yield p
        p = p.parent


def _render(top: _Node, total: int) -> Tuple[List[str], List[str]]:
    """(blocks in reading order, headings)."""
    blocks: List[str] = []
    heads: List[str] = []
    buf: List[str] = []

    pending = [""]                      # "- " while the first line of a list item has not been written yet

    def flush() -> None:
        t = _SPACE.sub(" ", " ".join("".join(buf).split())).strip()
        buf.clear()
        if t:
            blocks.append(pending[0] + t)
            pending[0] = ""

    def emit(n: _Node, depth: int = 0) -> None:
        if depth > MAX_DEPTH:
            return
        br = False
        for k in n.kids:
            if isinstance(k, str):
                if k == "\n":               # a <br>; two in a row (only spaces between) end the paragraph
                    if br:
                        flush()
                    br = True
                elif k.strip():
                    br = False
                buf.append(k)
                continue
            br = False
            t = k.tag
            if t not in _BLOCK:
                emit(k, depth + 1)          # inline: same paragraph
                continue
            flush()
            if _unlikely(k, total):
                continue
            if t in ("div", "section", "ul", "ol", "table", "dl", "details", "header") and k.tlen and k.llen / k.tlen > 0.5 and (k.links >= 3 or k.tlen < 300):
                continue                     # a block of links: a menu, "related stories", tags
            if t in _HEAD:
                h = _inner(k)
                if h:
                    heads.append(h[:200])
                    blocks.append("## " + h[:300])
            elif t == "pre":
                raw = _raw(k).strip("\n")
                if raw.strip():
                    blocks.append("\n".join(ln.rstrip() for ln in raw.split("\n"))[:6000])
            elif t == "li":
                pending[0] = "- "
                emit(k, depth + 1)
                flush()
                pending[0] = ""
            elif t == "tr":
                cells = [_inner(c) for c in k.kids if not isinstance(c, str) and c.tag in ("td", "th")]
                cells = [c for c in cells if c]
                if cells:
                    blocks.append(" | ".join(cells))
            elif t == "hr":
                continue
            else:
                emit(k, depth + 1)
                flush()
        if depth == 0:
            flush()

    emit(top)
    return blocks, heads


# ---------------------------------------------------------------------------------------------- metadata
def _ld_objects(chunks: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    raw = "".join(chunks).strip()
    if not raw:
        return out
    docs: List[Any] = []
    try:
        docs.append(json.loads(raw))
    except ValueError:
        dec, i = json.JSONDecoder(), 0   # several scripts ran together: read one value after another
        while i < len(raw) and len(docs) < 20:
            m = re.compile(r"[\[{]").search(raw, i)
            if not m:
                break
            try:
                v, end = dec.raw_decode(raw, m.start())
                docs.append(v)
                i = end
            except ValueError:
                i = m.start() + 1
    todo = list(docs)
    while todo and len(out) < 60:
        v = todo.pop(0)
        if isinstance(v, list):
            todo.extend(v[:40])
        elif isinstance(v, dict):
            out.append(v)
            if isinstance(v.get("@graph"), list):
                todo.extend(v["@graph"][:40])
    return out


def _ld_type(o: Dict[str, Any]) -> List[str]:
    t = o.get("@type")
    return [str(x).lower() for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)]


def _iso_date(v: Any) -> str:
    m = _DATE.search(v) if isinstance(v, str) else None
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"{y:04d}-{mo:02d}-{d:02d}" if 1990 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31 else ""


def _lang(v: Any) -> str:
    m = re.match(r"^\s*([A-Za-z]{2,3})(?:[-_][A-Za-z0-9]{2,8})*\s*$", v) if isinstance(v, str) else None
    return m.group(1).lower() if m else ""


def host_of(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _meta(tree: _Tree, *names: str) -> str:
    want = {n.lower() for n in names}
    for a in tree.meta:
        key = (a.get("property") or a.get("name") or a.get("itemprop") or a.get("http-equiv") or "").strip().lower()
        if key in want and a.get("content", "").strip():
            return a["content"].strip()
    return ""


_SEPS = (" | ", " – ", " — ", " - ", " · ", " :: ")
_HOST_WORDS = frozenset({"www", "com", "org", "net", "edu", "gov", "example", "news", "blog", "blogs", "mobile", "amp", "web", "site", "home", "online", "info", "media"})


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _names_site(part: str, site: str, host: str) -> bool:
    """Is this piece of a title the site's own name? It is the site name, or the host names it ("Wikipedia" on en.wikipedia.org, "BBC News" on bbc.co.uk)."""
    sq = _squash(part)
    if not sq:
        return False
    if site and sq == _squash(site):
        return True
    labels = [_squash(x) for x in (host or "").split(".")[:-1] if len(x) >= 3 and x not in _HOST_WORDS]   # never the top-level domain or a generic word ("example", "news")
    bare = re.sub(r"^(?:the|el|la|le|les|los|las|der|die|das|il)(?=[a-z0-9]{4})", "", sq)   # "The Harbour Courier" on harbourcourier.example.org
    return any(lab in (sq, bare) or (len(lab) >= 5 and (sq.startswith(lab) or bare.startswith(lab))) for lab in labels)


def _site_part(title: str, site: str, host: str = "") -> Tuple[str, str]:
    """(the title without its site part, the site part) of "Headline | Site", "Site - Headline"; (title, "") when no head or tail names the site."""
    for sep in _SEPS:
        if sep in title:
            parts = [p.strip() for p in title.split(sep) if p.strip()]
            if len(parts) >= 2:
                for i, rest in ((-1, parts[:-1]), (0, parts[1:])):
                    head = parts[i].split(",")[0].strip()   # "Wikipedia, la enciclopedia libre": the name is "Wikipedia"
                    if _names_site(parts[i], site, host) or _names_site(head, site, host):
                        return sep.join(rest), head if _names_site(head, site, host) else parts[i]
    return title, ""


def _strip_site(title: str, site: str, host: str = "") -> str:
    """"Headline | Site" and "Headline - Site" lose the site part. R493: the part that NAMES the site goes, whatever its length (a Wikipedia page "Honey - Wikipedia" was read
    as "Wikipedia": the longer half was kept); without such a part, a short tail or head that is not most of the title goes, as before."""
    rest, part = _site_part(title, site, host)
    if part:
        return rest
    for sep in _SEPS:
        if sep in title:
            parts = [p.strip() for p in title.split(sep) if p.strip()]
            if len(parts) >= 2:
                longest = max(parts, key=len)
                if len(longest) >= 0.5 * len(title):
                    return longest
    return title


# ---------------------------------------------------------------------------------------------- the two entry points
def extract(html: str, url: str = "") -> Dict[str, Any]:
    tree = _Tree()
    try:
        tree.feed(html)
        tree.close()
    except Exception:   # noqa: BLE001 - a page the parser gives up on is read as far as it got
        pass
    root = tree.root
    _measure(root)
    total = root.tlen
    ld = _ld_objects(tree.ld)
    art = next((o for o in ld if set(_ld_type(o)) & (_ARTICLE_TYPES - {"webpage"})), None) or next((o for o in ld if set(_ld_type(o)) & _ARTICLE_TYPES), None) or {}

    top = _pick(root)
    blocks, heads = _render(top, total) if top is not None else ([], [])
    text = clean_text("\n\n".join(blocks))
    body_ld = art.get("articleBody") if isinstance(art.get("articleBody"), str) else ""
    if body_ld and words_of(body_ld) > 1.5 * words_of(text) and words_of(body_ld) >= 60:   # the page ships its whole text as data and shows less of it as markup
        text = clean_text(re.sub(r"<[^>]{0,400}>", " ", body_ld))
    desc = one_line(_meta(tree, "og:description", "description", "twitter:description") or (art.get("description") if isinstance(art.get("description"), str) else ""), 600)

    host = host_of(url)
    raw_title = one_line(" ".join(tree.title_parts), 300)
    named = _site_part(raw_title, "", host)[1] or _site_part(one_line(_meta(tree, "og:title", "twitter:title"), 200), "", host)[1]   # R493: "Honey - Wikipedia" on en.wikipedia.org names the site
    site = one_line(_meta(tree, "og:site_name", "application-name") or named or ((art.get("publisher") or {}).get("name") if isinstance(art.get("publisher"), dict) else ""), 80) or host
    h1 = next((_inner(n) for n in _walk(top) if n.tag == "h1"), "") if top is not None else ""
    h1 = h1 or next((_inner(n) for n in _walk(root) if n.tag == "h1"), "")
    doc_title = _strip_site(raw_title, site, host)
    title = one_line(_meta(tree, "og:title", "twitter:title"), 200) or one_line(art.get("headline") if isinstance(art.get("headline"), str) else "", 200) or one_line(h1, 200) or doc_title[:200]
    title = _strip_site(title, site, host)
    heads = [h for h in heads if h != title]
    if title and text.startswith("## " + title):   # the headline is the title: not repeated as the first line of the text
        text = text[len("## " + title):].lstrip()

    published = (_iso_date(_meta(tree, "article:published_time", "og:article:published_time", "datepublished", "date", "pubdate", "publishdate", "publish-date", "dc.date", "dc.date.issued",
                                 "dcterms.created", "parsely-pub-date", "sailthru.date", "article.published", "cxenseparse:recs:publishtime"))
                 or _iso_date(art.get("datePublished")) or next((d for d in map(_iso_date, tree.times) if d), ""))
    lang = _lang(tree.html_lang) or _lang(_meta(tree, "content-language")) or _lang(_meta(tree, "og:locale")) or _lang(art.get("inLanguage"))

    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS].rsplit("\n", 1)[0] or text[:MAX_TEXT_CHARS]
    visible = clean_text(_inner(root))
    robots = (_meta(tree, "robots") + "," + _meta(tree, "googlebot")).lower()
    free = art.get("isAccessibleForFree")
    shell = any(n.tlen < 40 for n in tree.shell_ids) and tree.scripts >= 1
    signals = {
        "visible_words": words_of(visible),
        "password_field": tree.password,
        "noscript_js": bool(_JS_WORDS.search(" ".join(tree.noscript))) or bool(_JS_WORDS.search(visible[:3000])),
        "app_shell": bool(shell),
        "paywall_meta": free is False or (isinstance(free, str) and free.strip().lower() == "false"),
        "paywall_words": bool(_PAYWALL_WORDS.search(visible[:60_000])),
        "bot_wall": bool(_BOT_WORDS.search(visible[:3000])) and words_of(visible) < 200,
        "noai": any(x in robots for x in ("noai", "noimageai")),
        "scripts": tree.scripts,
    }
    return {"title": title, "site": site, "published": published, "lang": lang, "description": desc, "text": text, "words": words_of(text), "chars": len(text),
            "headings": heads[:60], "signals": signals}


def extract_plain(text: str, url: str = "") -> Dict[str, Any]:
    t = clean_text(text)[:MAX_TEXT_CHARS]
    first = next((ln for ln in t.split("\n") if ln.strip()), "")
    name = (urlsplit(url).path.rsplit("/", 1)[-1] or host_of(url))[:120]
    title = one_line(first.lstrip("# ").strip(), 120) if 0 < len(first) <= 140 else one_line(name, 120)
    return {"title": title, "site": host_of(url), "published": "", "lang": "", "description": "", "text": t, "words": words_of(t), "chars": len(t), "headings": [],
            "signals": {"visible_words": words_of(t), "password_field": False, "noscript_js": False, "app_shell": False, "paywall_meta": False, "paywall_words": False, "bot_wall": False,
                        "noai": False, "scripts": 0}}
