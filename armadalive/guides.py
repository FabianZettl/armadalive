"""Game guides to read on the bottom screen while the game runs on the top one.

Two sources: the Steam Community guides of the Steam game in front (Steam's public pages, no account or key), and your own
files in a folder per game (~/Documents/Guides/<game>/: PDF, Markdown, text, HTML, pictures, and links to web pages in .url,
.webloc or links.txt files). Everything is turned into plain blocks of text, headings and pictures that QML shows in a list:
no web engine, nothing that reads the controller, so the game keeps it. Fetching and parsing run on one worker thread at the
lowest CPU priority, and every guide read once stays readable offline, at the place where you stopped.
"""
import gc, hashlib, html, http.client, json, os, re, shutil, threading, time, queue, urllib.parse, urllib.request, weakref
from html.parser import HTMLParser

from PySide6.QtCore import (Property, QAbstractListModel, QByteArray, QModelIndex, QObject, QTimer, QUrl, Qt, Signal, Slot)

from . import persistence

CACHE = os.path.expanduser("~/.cache/armadalive/guides")
STATE = os.path.expanduser("~/.config/armadalive/guides.json")
USER_AGENT = "Mozilla/5.0 (X11; Linux aarch64) ArmadaLive"   # some sites refuse a bare app name
PAGE_LIMIT = 6 * 1024 * 1024          # one guide or web page
IMAGE_LIMIT = 8 * 1024 * 1024         # one picture
GUIDE_IMAGES = 250                    # pictures kept per guide
CACHE_LIMIT = 400 * 1024 * 1024       # all guides together; the least recently read ones go first
LIST_MAX_AGE = 3 * 86400              # Steam's guide list for a game
BLOCK_CHARS = 5000                    # a text block is split near this size, so the list only lays out what is on screen
LIST_URL = "https://steamcommunity.com/app/%s/guides/?browsefilter=toprated&requiredtags%%5B%%5D=%s&l=%s"
GUIDE_URL = "https://steamcommunity.com/sharedfiles/filedetails/?id=%s&l=%s"
TEXT_FILES = {".txt": "txt", ".md": "md", ".markdown": "md", ".html": "html", ".htm": "html"}
IMAGE_FILES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
LINK_FILES = {".url", ".webloc"}
SPOILER = 'style="SPOILER"'           # QML swaps this for hidden or shown colours


def guides_root():
    root = os.environ.get("ARMADALIVE_GUIDES_DIR")
    if root:
        return root
    documents = os.path.expanduser("~/Documents")
    try:
        with open(os.path.expanduser("~/.config/user-dirs.dirs")) as fh:
            found = re.search(r'^XDG_DOCUMENTS_DIR="([^"]+)"', fh.read(), re.M)
        if found:
            documents = found[1].replace("$HOME", os.path.expanduser("~"))
    except OSError:
        pass
    return os.path.join(documents, "Guides")


def _plain(text):
    return re.sub(r"[^a-z0-9]+", "", (text or "").casefold())


def _bare_title(title):
    """A game's title without region, version and tags: "Chrono Trigger (USA) [!]" -> "Chrono Trigger"."""
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", title or "").strip()


def folder_name(title):
    """The folder name the Guides page offers for a game: its title, safe as a file name."""
    name = re.sub(r'[\x00-\x1f/\\:*?"<>|]+', " ", _bare_title(title) or title or "").strip(" .")
    return re.sub(r"\s+", " ", name)[:80] or "Game"


def steam_appid(key):
    found = re.fullmatch(r"steam/(\d+)", key or "")
    return found[1] if found and int(found[1]) < 2 ** 31 else ""


def _lowest_priority():
    """This thread only: nice 19 and the idle scheduler, so a running game never waits for a guide."""
    tid = threading.get_native_id()
    try:
        os.setpriority(os.PRIO_PROCESS, tid, 19)
    except (OSError, AttributeError):
        pass
    try:
        os.sched_setscheduler(tid, os.SCHED_IDLE, os.sched_param(0))
    except (OSError, AttributeError):
        pass


def _language():
    return "german" if os.environ.get("LANG", "").startswith("de") else "english"


def fetch(url, limit=PAGE_LIMIT, timeout=15):
    """(bytes, content type) of a web address, or raise OSError; never more than `limit` bytes."""
    if not re.match(r"https?://", url or "", re.I):
        raise OSError("not a web address")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en;q=0.8"})
    deadline = time.monotonic() + timeout * 2
    payload = bytearray()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            kind = response.headers.get("Content-Type", "")
            while time.monotonic() < deadline:
                chunk = response.read1(65536)
                if not chunk:
                    return bytes(payload), kind
                payload.extend(chunk)
                if len(payload) > limit:
                    raise OSError("too large")
    except (http.client.HTTPException, ValueError) as error:
        raise OSError(str(error)) from error
    raise OSError("too slow")


def _decode(data, kind=""):
    charset = re.search(r"charset=([\w-]+)", kind or "", re.I)
    for encoding in ([charset[1]] if charset else []) + ["utf-8"]:
        try:
            return data.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("cp1252", "replace")


# ---------------------------------------------------------------------------------------------------------------------------
# HTML -> blocks

VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "param", "track"}
SKIP = {"script", "style", "noscript", "iframe", "svg", "form", "button", "select", "textarea", "template", "object", "video",
        "audio", "canvas", "head", "title"}
WEB_SKIP = {"nav", "header", "footer", "aside"}
INLINE = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u", "ins": "u", "s": "s", "strike": "s", "del": "s",
          "code": "code", "tt": "code", "kbd": "code", "sub": "sub", "sup": "sup", "small": "small", "big": "big"}
STRUCTURE = {"ul", "ol", "li", "table", "tr", "td", "th", "blockquote", "p", "dl", "dt", "dd", "thead", "tbody"}
CLASS_TAGS = {"bb_table": "table", "bb_table_tr": "tr", "bb_table_td": "td", "bb_table_th": "th", "bb_blockquote": "blockquote",
              "bb_ul": "ul", "bb_ol": "ol", "bb_strike": "s", "bb_u": "u"}
NOISE = {"sharedFilePreviewYouTubeVideo", "bb_link_host", "guideSubSectionSelection",       # Steam's video embeds and link hosts
         "mw-editsection", "mw-jump-link", "navbox", "noprint", "reference", "shortdescription", "mw-cite-backlink",
         "printfooter", "catlinks", "sr-only", "visually-hidden", "screen-reader-text"}    # wikis and screen-reader-only text
HEADING = {"h1": 1, "h2": 2, "h3": 3, "h4": 3, "h5": 3, "h6": 3, "bb_h1": 1, "bb_h2": 2, "bb_h3": 3, "subSectionTitle": 1}


class _Blocks(HTMLParser):
    """Keeps the readable part of a page: headings, pictures and text in the small HTML subset Qt's rich text shows.

    capture(tag, attrs) says where the content starts (None: everywhere); the content ends where that element ends."""

    def __init__(self, base="", capture=None, web=False):
        super().__init__(convert_charrefs=True)
        self.base, self.capture, self.web = base, capture, web
        self.blocks = []
        self._buf = []                         # rich text of the block being built
        self._open = []                        # (tag, opening text) of the output tags open in it
        self._stack = []                       # (tag, role) of every open element
        self._inside = capture is None         # in the captured part
        self._capture_level = 0                # stack height of the captured element
        self._skip = 0
        self._heading = None                   # [level, parts] while in a heading
        self._pre = None                       # parts while in preformatted text
        self._held = None                      # the block being built while a <pre> is read
        self.title = ""
        self._in_title = False

    # roles: "skip", "heading", "pre", "link", "br" (ends a line), an output tag, or "" (nothing)
    def _role(self, tag, attrs):
        for name in (attrs.get("class") or "").split():
            if name in HEADING:
                return "heading", HEADING[name]
            if name == "bb_code":
                return "pre", None
            if name == "bb_spoiler":
                return "spoiler", None
            if name in CLASS_TAGS:
                return CLASS_TAGS[name], None
            if name in NOISE:
                return "skip", None
        if tag in SKIP or (self.web and tag in WEB_SKIP) or attrs.get("aria-hidden") == "true":
            return "skip", None
        if tag in HEADING:
            return "heading", HEADING[tag]
        if tag == "pre":
            return "pre", None
        if tag == "a":
            return "link", None
        if tag in INLINE:
            return INLINE[tag], None
        if tag in STRUCTURE:
            return tag, None
        if tag in ("div", "section", "article", "main", "center", "figure", "figcaption"):
            return "br", None
        return "", None

    def handle_starttag(self, tag, attrs):
        attrs = dict((k, v or "") for k, v in attrs)
        if tag == "title" and not self.title:
            self._in_title = True
        if not self._inside:
            if self.capture is None or tag in VOID or not self.capture(tag, attrs):
                return
            self._inside = True
            self._capture_level = len(self._stack) + 1
        if tag in VOID:
            if not self._skip:
                self._void(tag, attrs)
            return
        if tag in ("li", "p", "tr", "td", "th", "dt", "dd") and self._stack and self._stack[-1][0] == tag:
            self.handle_endtag(tag)   # <li>one<li>two: the second item ends the first
        role, value = self._role(tag, attrs)
        if self._skip or role == "skip":
            self._skip += 1
            self._stack.append((tag, "skip"))
            return
        self._stack.append((tag, role))
        if self._heading is not None or self._pre is not None:
            return
        if role == "heading":
            self._flush()
            self._heading = [value, []]
        elif role == "pre":
            self._flush()
            self._held, self._buf, self._pre = self._buf, [], []
        elif role == "spoiler":
            self._push("span", f"<span {SPOILER}>")
        elif role == "link":
            href = urllib.parse.urljoin(self.base, attrs.get("href", ""))
            self._push("a", '<a href="%s">' % html.escape(href if re.match(r"https?://", href) else "#", quote=True))
        elif role == "br":
            self._line()
        elif role:
            self._push(role, f"<{role}>")

    def handle_endtag(self, tag):
        if self._in_title and tag == "title":
            self._in_title = False
        if not self._inside or tag in VOID or not any(t == tag for t, _ in self._stack):
            return   # a stray end tag closes nothing
        while self._stack:
            t, role = self._stack.pop()
            self._close(role)
            if t == tag:
                break
        if self.capture is not None and len(self._stack) < self._capture_level:
            self._flush()
            self._inside = False
            self._stack.clear()

    def _close(self, role):
        if role == "skip":
            self._skip -= 1
            return
        if self._skip:
            return
        if self._heading is not None:
            if role == "heading":
                level, parts = self._heading
                self._heading = None
                text = re.sub(r"\s+", " ", "".join(parts)).strip()
                if text:
                    self.blocks.append(dict(kind="h", level=level, text=text))
            return
        if self._pre is not None:
            if role == "pre":
                text = "".join(self._pre).strip("\n")
                self._pre, self._buf, self._held = None, self._held or [], None
                if text.strip():
                    self.blocks.extend(dict(kind="pre", text=chunk) for chunk in _chunk_lines(text))
            return
        if role == "br":
            self._line()
        elif role in ("spoiler", "link") or role in INLINE.values() or role in STRUCTURE or role in CLASS_TAGS.values():
            name = {"spoiler": "span", "link": "a"}.get(role, role)
            for i in range(len(self._open) - 1, -1, -1):
                if self._open[i][0] == name:
                    del self._open[i]
                    self._buf.append(f"</{name}>")
                    break

    def _push(self, name, opening):
        self._open.append((name, opening))
        self._buf.append(opening)

    def _void(self, tag, attrs):
        if tag == "br":
            if self._heading is not None:
                self._heading[1].append(" ")
            elif self._pre is not None:
                self._pre.append("\n")
            else:
                self._buf.append("<br>")
        elif self._heading is not None or self._pre is not None:
            return
        elif tag == "hr":
            self._flush()
            self.blocks.append(dict(kind="hr"))
        elif tag == "img":
            src = attrs.get("src") or attrs.get("data-src") or ""
            classes = attrs.get("class", "")
            if "emoticon" in classes or not src or src.startswith("data:"):
                return
            try:
                if any(0 < int(attrs.get(side) or 0) <= 32 for side in ("width", "height")):
                    return   # icons, spacers and counters
            except ValueError:
                pass
            src = urllib.parse.urljoin(self.base, src)
            if re.match(r"(https?|file)://", src):
                self._flush()
                self.blocks.append(dict(kind="img", src=src, size="thumb" if "sizeThumb" in classes else "full"))

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if not self._inside or self._skip:
            return
        if self._heading is not None:
            self._heading[1].append(data)
        elif self._pre is not None:
            self._pre.append(data)
        else:
            text = re.sub(r"\s+", " ", data)
            if not text.strip() and (not self._buf or self._buf[-1].endswith(" ")):
                return
            for piece in _pieces(text, BLOCK_CHARS // 2):
                self._buf.append(html.escape(piece, quote=False))
                if sum(map(len, self._buf)) > BLOCK_CHARS and not any(name == "table" for name, _ in self._open):
                    self._flush()

    def _line(self):
        if self._buf and not "".join(self._buf[-2:]).rstrip().endswith("<br>"):
            self._buf.append("<br>")

    def _flush(self):
        """End the text block being built. Tags still open are closed here and opened again in the next block."""
        text = "".join(self._buf) + "".join(f"</{name}>" for name, _ in reversed(self._open))
        for _ in range(3):   # tags left empty where a picture or a split was (a linked picture leaves an empty link)
            text = re.sub(r"<(\w+)(\s[^>]*)?>(\s|<br>)*</\1>", lambda m: " " if m[0].strip() != m[0] else "", text)
        text = re.sub(r"\s*<br>\s*", "<br>", text)
        text = re.sub(r"(<br>){3,}", "<br><br>", text)
        text = re.sub(r"^(\s|<br>)+|(\s|<br>)+$", "", text)
        if re.sub(r"<[^>]+>", "", text).strip():
            self.blocks.append(dict(kind="text", text=text, spoiler=f"<span {SPOILER}>" in text))
        self._buf = [opening for _, opening in self._open]

    def close(self):
        super().close()
        while self._stack:
            self._close(self._stack.pop()[1])
        self._flush()


def _pieces(text, size):
    """Text in pieces of at most `size` characters, cut after a space where there is one."""
    while len(text) > size:
        cut = text.rfind(" ", 0, size) + 1 or size
        yield text[:cut]
        text = text[cut:]
    if text:
        yield text


def _chunk_lines(text, lines=40):
    """Long plain text in pieces of about `lines` lines, cut at blank lines where there are some."""
    rows = text.split("\n")
    out, start = [], 0
    while start < len(rows):
        end = min(len(rows), start + lines)
        if end < len(rows):
            blank = max((i for i in range(start + lines // 2, end) if not rows[i].strip()), default=None)
            if blank is not None:
                end = blank + 1
        chunk = "\n".join(rows[start:end]).strip("\n")
        if chunk.strip():
            out.append(chunk)
        start = end
    return out


def html_blocks(text, base="", capture=None, web=False):
    parser = _Blocks(base, capture, web)
    parser.feed(text)
    parser.close()
    return parser.blocks, html.unescape(parser.title).strip()


def _steam_image(src):
    """Steam's pictures come in the size the screen needs (it resizes them itself)."""
    if "steamusercontent.com/ugc/" in src and "imw=" not in src:
        return src.split("?")[0] + "?imw=1280&ima=fit&impolicy=Letterbox"
    return src


def steam_guide(page):
    """{title, author, blocks} of a Steam Community guide page."""
    def capture(tag, attrs):
        return tag == "div" and "subSections" in (attrs.get("class") or "").split()
    blocks, _ = html_blocks(page, "https://steamcommunity.com/", capture)
    for block in blocks:
        if block["kind"] == "img":
            block["src"] = _steam_image(block["src"])
    title = re.search(r'<div class="workshopItemTitle">(.*?)</div>', page, re.S)
    author = re.search(r'<div class="guideAuthors">(.*?)</div>', page, re.S)
    intro = re.search(r'<div class="guideTopDescription"[^>]*>(.*?)</div>', page, re.S)
    clean = lambda m: html.unescape(re.sub(r"<[^>]+>|\s+", " ", m[1])).strip() if m else ""
    head = [dict(kind="text", text=html.escape(clean(intro), quote=False), spoiler=False)] if clean(intro) else []
    return dict(title=clean(title), author=re.sub(r"^(By|Von)\s+", "", clean(author)), blocks=head + blocks)


def steam_list(page):
    """[{id, title, desc, author, rating, preview}] of Steam's guide list page for a game, best rated first."""
    out, seen = [], set()
    for item in re.finditer(r'<div[^>]*class="workshopItemCollectionContainer".*?SharedFileBindMouseHover\(\s*"[^"]*",\s*\w+,\s*(\{.*?\})\s*\);',
                            page, re.S):
        block = item[0]
        try:
            data = json.loads(item[1])
        except ValueError:
            continue
        gid = str(data.get("id", ""))
        if not gid.isdigit() or gid in seen:
            continue
        seen.add(gid)
        stars = re.search(r"/(\d)-star\.png", block)
        author = re.search(r'workshopItemAuthorName">(.*?)</span>', block, re.S)
        preview = re.search(r'class="workshopItemPreviewImage[^"]*" src="([^"]+)"', block)
        out.append(dict(id="steam:" + gid, title=html.unescape(str(data.get("title", ""))).strip() or gid,
                        desc=html.unescape(str(data.get("description", ""))).strip()[:200],
                        author=html.unescape(re.sub(r"<[^>]+>", "", author[1])).strip() if author else "",
                        rating=int(stars[1]) if stars else 0, preview=html.unescape(preview[1]) if preview else "", kind="steam"))
    return out


def fetch_steam_list(appid, pause=1.5):
    """Steam's best rated guides for a game in the interface language (German ones first, then English ones).

    Steam now and then answers with the page but without a single guide in it (seen on the Thor for DREDGE, which has hundreds):
    such an answer is asked for once more after a short pause, and an empty result is never kept (see _list_job)."""
    out = []
    for tag in (["German"] if _language() == "german" else []) + ["English"]:
        for attempt in range(2):
            data, ctype = fetch(LIST_URL % (appid, tag, _language()))
            found = steam_list(_decode(data, ctype))
            if found:
                break
            if attempt == 0:
                time.sleep(pause)
        known = {g["id"] for g in out}
        out += [g for g in found if g["id"] not in known]
        if len(out) >= 10:
            break
    return out


def web_page(data, kind, url):
    """A web page's readable part: its <article> or <main> if it has one, else the body without menus, headers and footers."""
    text = _decode(data, kind)
    if re.search(r"<article[\s>]", text, re.I):
        capture = lambda tag, attrs: tag == "article"
    elif re.search(r"<main[\s>]", text, re.I) or re.search(r'role="main"', text):
        capture = lambda tag, attrs: tag == "main" or attrs.get("role") == "main"
    elif re.search(r'<pre[^>]+id="faqtext"', text):     # GameFAQs' plain-text FAQs
        capture = lambda tag, attrs: tag == "pre" and attrs.get("id") == "faqtext"
    else:
        capture = lambda tag, attrs: tag == "body"
    blocks, title = html_blocks(text, url, capture, web=True)
    if not blocks:
        blocks, title = html_blocks(text, url, None, web=True)
    return dict(title=title or urllib.parse.urlsplit(url).netloc, author=urllib.parse.urlsplit(url).netloc, blocks=blocks)


def text_blocks(text):
    text = text.replace("\r\n", "\n").replace("\t", "    ")
    return [dict(kind="pre", text=chunk) for chunk in _chunk_lines(text)]


def markdown_blocks(text):
    """Markdown split at its headings (they become the contents list), and long sections at blank lines."""
    out, part, fence = [], [], False

    def flush():
        body = "\n".join(part).strip("\n")
        part.clear()
        if body.strip():
            for chunk in _chunk_lines(body, 60) if len(body) > BLOCK_CHARS else [body]:
                out.append(dict(kind="md", text=chunk))

    for line in text.replace("\r\n", "\n").split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        heading = None if fence else re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if heading:
            flush()
            out.append(dict(kind="h", level=min(3, len(heading[1])), text=heading[2]))
        else:
            part.append(line)
    flush()
    return out


def read_link_file(path):
    """The web address in a .url (Windows) or .webloc (macOS) file."""
    try:
        with open(path, errors="replace") as fh:
            text = fh.read(65536)
    except OSError:
        return ""
    found = re.search(r"^URL=(\S+)", text, re.M) or re.search(r"<string>(https?://[^<]+)</string>", text)
    return html.unescape(found[1]).strip() if found else ""


# ---------------------------------------------------------------------------------------------------------------------------
# which guides a game has

def game_folders(title, appid="", root=None):
    """Folders in the guides folder that belong to this game: named like it (case, spaces and punctuation ignored, region tags
    too) or after its Steam app id."""
    root = root or guides_root()
    want = {_plain(title), _plain(_bare_title(title))} - {""}
    found = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return found
    for name in names:
        path = os.path.join(root, name)
        if os.path.isdir(path) and (_plain(name) in want or _plain(_bare_title(name)) in want or (appid and name == appid)):
            found.append(path)
    return found


def _entry(path, title=None):
    ext = os.path.splitext(path)[1].lower()
    name = title or os.path.splitext(os.path.basename(path))[0]
    if ext == ".pdf":
        return dict(id="file:" + path, title=name, kind="pdf")
    if ext in TEXT_FILES:
        return dict(id="file:" + path, title=name, kind=TEXT_FILES[ext])
    if ext in IMAGE_FILES:
        return dict(id="file:" + path, title=name, kind="image")
    if ext in LINK_FILES:
        url = read_link_file(path)
        return dict(id="url:" + url, title=name, kind="url", desc=url) if url else None
    return None


def local_guides(title, appid="", root=None):
    """[{id, title, kind}] of the guide files for a game, also files right in the guides folder that are named like it."""
    root = root or guides_root()
    out = []
    want = _plain(_bare_title(title))
    for folder in game_folders(title, appid, root):
        for here, dirs, files in os.walk(folder):
            dirs.sort()
            for name in sorted(files):
                path = os.path.join(here, name)
                if name.startswith("."):
                    continue
                if name.lower() == "links.txt":
                    try:
                        with open(path, errors="replace") as fh:
                            lines = fh.read(65536).splitlines()
                    except OSError:
                        continue
                    for line in lines:
                        url = line.strip()
                        label, _, rest = url.partition(" http")
                        if rest:
                            label, url = label.strip(" -:|"), "http" + rest
                        steam = re.match(r"https?://steamcommunity\.com/sharedfiles/filedetails/\?(?:.*&)?id=(\d+)", url)
                        if steam:       # a Steam guide is read as one (and kept like the ones in the Steam list)
                            out.append(dict(id="steam:" + steam[1], title=label if rest else "Steam guide " + steam[1], kind="steam", desc=url))
                        elif re.match(r"https?://\S+$", url):
                            out.append(dict(id="url:" + url, title=label if rest else urllib.parse.urlsplit(url).netloc + urllib.parse.urlsplit(url).path.rstrip("/"),
                                            kind="url", desc=url))
                    continue
                entry = _entry(path)
                if entry:
                    out.append(entry)
    try:
        loose = sorted(os.listdir(root)) if want else []
    except OSError:
        loose = []
    for name in loose:
        path = os.path.join(root, name)
        if os.path.isfile(path) and want and _plain(os.path.splitext(name)[0]).startswith(want):
            entry = _entry(path)
            if entry:
                out.append(entry)
    seen, unique = set(), []
    for entry in out:
        if entry["id"] not in seen:
            seen.add(entry["id"])
            unique.append(entry)
    return unique


# ---------------------------------------------------------------------------------------------------------------------------
# the cache

def _guide_dir(gid):
    return os.path.join(CACHE, hashlib.sha1(gid.encode()).hexdigest()[:20])


def _read_cached(path):
    try:
        with open(path, "rb") as fh:
            return json.loads(fh.read(PAGE_LIMIT * 2))
    except (OSError, ValueError, RecursionError):
        return None


def cached_doc(gid):
    doc = _read_cached(os.path.join(_guide_dir(gid), "doc.json"))
    return doc if isinstance(doc, dict) and isinstance(doc.get("blocks"), list) else None


def _save_doc(gid, doc):
    persistence.write_json(os.path.join(_guide_dir(gid), "doc.json"), doc)


def is_saved(gid):
    return os.path.exists(os.path.join(_guide_dir(gid), "doc.json"))


def _image_file(gid, src):
    ext = os.path.splitext(urllib.parse.urlsplit(src).path)[1].lower()
    return os.path.join(_guide_dir(gid), "img", hashlib.sha1(src.encode()).hexdigest()[:20] + (ext if ext in IMAGE_FILES else ".img"))


def _image_size(path):
    from PySide6.QtGui import QImageReader
    size = QImageReader(path).size()
    return (size.width(), size.height()) if size.isValid() else (0, 0)


def prune(keep=(), limit=CACHE_LIMIT):
    """Remove the least recently read guides until the cache fits `limit` (the guides in `keep` stay)."""
    try:
        entries = []
        for name in os.listdir(CACHE):
            folder = os.path.join(CACHE, name)
            if not os.path.isdir(folder):
                continue
            size = sum(os.path.getsize(os.path.join(here, f)) for here, _, files in os.walk(folder) for f in files)
            entries.append((os.path.getmtime(folder), size, folder))
    except OSError:
        return
    total = sum(size for _, size, _ in entries)
    keep = {_guide_dir(g) for g in keep}
    for _, size, folder in sorted(entries):
        if total <= limit:
            break
        if folder not in keep:
            shutil.rmtree(folder, ignore_errors=True)
            total -= size


def load(gid, refresh=False):
    """{title, author, kind, blocks | pdf, base} of a guide, from the cache when it was read before (unless `refresh`)."""
    kind, _, where = gid.partition(":")
    if kind == "file":
        ext = os.path.splitext(where)[1].lower()
        name = os.path.splitext(os.path.basename(where))[0]
        base = QUrl.fromLocalFile(os.path.dirname(where) + "/").toString()
        if ext == ".pdf":
            return dict(title=name, kind="pdf", pdf=QUrl.fromLocalFile(where).toString(), blocks=[])
        if ext in IMAGE_FILES:
            return dict(title=name, kind="image", blocks=[dict(kind="img", src=QUrl.fromLocalFile(where).toString(), size="full")])
        with open(where, "rb") as fh:
            data = fh.read(PAGE_LIMIT + 1)
        if len(data) > PAGE_LIMIT:
            raise OSError("too large")
        text = _decode(data)
        if TEXT_FILES.get(ext) == "md":
            return dict(title=name, kind="md", base=base, blocks=markdown_blocks(text))
        if TEXT_FILES.get(ext) == "html":
            blocks, title = html_blocks(text, base, (lambda tag, attrs: tag == "body") if re.search(r"<body[\s>]", text, re.I) else None, web=True)
            return dict(title=title or name, kind="html", base=base, blocks=blocks)
        return dict(title=name, kind="txt", blocks=text_blocks(text))
    doc = None if refresh else cached_doc(gid)
    if doc is not None:
        try:
            os.utime(_guide_dir(gid))
        except OSError:
            pass
        return doc
    if kind == "steam" and where.isdigit():
        data, ctype = fetch(GUIDE_URL % (where, _language()))
        doc = dict(steam_guide(_decode(data, ctype)), kind="steam", url=GUIDE_URL % (where, _language()))
        if not doc["blocks"]:
            raise OSError("empty")
    elif kind == "url":
        data, ctype = fetch(where)
        if "pdf" in ctype.lower() or data[:5] == b"%PDF-":
            path = os.path.join(_guide_dir(gid), "guide.pdf")
            persistence.write_bytes(path, data)
            doc = dict(title=os.path.basename(urllib.parse.urlsplit(where).path) or where, kind="pdf", pdf=QUrl.fromLocalFile(path).toString(), blocks=[])
        elif "text/plain" in ctype.lower():
            doc = dict(title=urllib.parse.urlsplit(where).netloc, kind="txt", blocks=text_blocks(_decode(data, ctype)))
        else:
            doc = dict(web_page(data, ctype, where), kind="web")
        doc["url"] = where
    else:
        raise OSError("unknown guide")
    doc["saved"] = time.time()
    _save_doc(gid, doc)
    return doc


def download_images(gid, doc, cancelled, on_image):
    """Keep the pictures of a fetched guide for offline reading; on_image(index, file url, width, height) for each one."""
    count, changed = 0, False
    for i, block in enumerate(doc.get("blocks", [])):
        if cancelled():
            break
        if block.get("kind") != "img" or block.get("local") or not re.match(r"https?://", block.get("src", "")):
            continue
        count += 1
        if count > GUIDE_IMAGES:
            break
        path = _image_file(gid, block["src"])
        if not os.path.exists(path):
            try:
                data, _ = fetch(block["src"], IMAGE_LIMIT, timeout=10)
                persistence.write_bytes(path, data)
            except OSError:
                continue
        width, height = _image_size(path)
        if not width:
            continue
        block.update(local=QUrl.fromLocalFile(path).toString(), w=width, h=height)
        changed = True
        on_image(i, block["local"], width, height)
    if changed:
        try:
            _save_doc(gid, doc)
        except OSError:
            pass


def plain_text(block):
    return html.unescape(re.sub(r"<[^>]+>", " ", block.get("text", "")))


# ---------------------------------------------------------------------------------------------------------------------------
# for QML

class Blocks(QAbstractListModel):
    """The blocks of the open guide. Roles: kind, text, src (a kept picture, else the web address), level, size, spoiler, w, h."""
    ROLES = ("kind", "text", "src", "level", "size", "spoiler", "w", "h")

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = []

    def roleNames(self):
        return {Qt.ItemDataRole.UserRole + i: QByteArray(name.encode()) for i, name in enumerate(self.ROLES)}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        row = self._rows[index.row()]
        name = self.ROLES[role - Qt.ItemDataRole.UserRole] if 0 <= role - Qt.ItemDataRole.UserRole < len(self.ROLES) else ""
        if name == "src":
            return row.get("local") or row.get("src", "")
        if name in ("level", "w", "h"):
            return int(row.get(name) or 0)
        if name == "spoiler":
            return bool(row.get("spoiler"))
        return row.get(name, "")

    def reset(self, rows):
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def image(self, row, url, width, height):
        if 0 <= row < len(self._rows):
            self._rows[row].update(local=url, w=width, h=height)
            index = self.index(row, 0)
            self.dataChanged.emit(index, index)

    def rows(self):
        return self._rows


def _valid_state(data):
    return isinstance(data, dict)


class _Relay(QObject):
    """Runs what the worker hands in on the thread that made it (the interface thread). It lives as long as the program, so the
    worker never holds the page's backend: that is only ever destroyed on its own thread."""
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(self._run, Qt.ConnectionType.QueuedConnection)

    @Slot(object)
    def _run(self, fn):
        fn()


_RELAY = None
_JOBS = queue.Queue()            # lists and guides
_PICTURES = queue.Queue()        # pictures kept for offline reading: on their own thread, so a list never waits for them
_THREADS = {}


_GC = dict(jobs=0, enabled=True)


def _collect_here():
    """On the interface thread, once the worker is idle: let Python collect garbage again, and do it now, here."""
    if _GC["jobs"] == 0 and _GC["enabled"] and not gc.isenabled():
        gc.enable()
        gc.collect()


def _work(jobs):
    _lowest_priority()
    while True:
        job = jobs.get()
        # Parsing makes lots of garbage, and Python collects it in the thread that happens to allocate. A Qt object caught in a
        # reference cycle would then be destroyed on this thread, which Qt does not allow. So the collector waits while a job
        # runs and collects on the interface thread afterwards.
        if _GC["jobs"] == 0:
            _GC["enabled"] = gc.isenabled()
        _GC["jobs"] += 1
        gc.disable()
        try:
            job()
        except Exception:   # a guide that cannot be read must never take the thread down
            pass
        finally:
            jobs.task_done()
            _GC["jobs"] -= 1
            try:
                _RELAY.call.emit(_collect_here)
            except RuntimeError:
                pass


def _submit(job, jobs=_JOBS):
    """Worker threads at the lowest priority (one for lists and guides, one for pictures); a newer request makes older jobs
    return early."""
    thread = _THREADS.get(id(jobs))
    if thread is None or not thread.is_alive():
        thread = _THREADS[id(jobs)] = threading.Thread(target=_work, args=(jobs,), daemon=True,
                                                       name="armadalive-guides" if jobs is _JOBS else "armadalive-guide-pictures")
        thread.start()
    jobs.put(job)


def _deliver(owner, name, *args):
    """Call owner.name(*args) on the interface thread, if the owner still exists then."""
    def run():
        target = owner()
        if target is not None:
            getattr(target, name)(*args)
    try:
        _RELAY.call.emit(run)
    except RuntimeError:
        pass   # the program is ending


def _mark(found):
    return [dict(g, saved=is_saved(g["id"])) for g in found]


def _list_job(owner, generations, generation, key, title, appid, force=False):
    def job():
        if generations["list"] != generation:
            return
        root = guides_root()
        folders = game_folders(title, appid, root)
        folder = folders[0] if folders else os.path.join(root, folder_name(title))
        local = [dict(e, saved=True) for e in local_guides(title, appid, root)]
        for entry in local:
            if entry["kind"] in ("url", "steam"):
                entry["saved"] = is_saved(entry["id"])
                kept = cached_doc(entry["id"]) if entry["saved"] and re.fullmatch(r"[\d ]*|Steam guide \d+|[\w.-]+\.\w+/?\S*", entry["title"]) else None
                if kept and kept.get("title"):
                    entry["title"] = kept["title"]       # a link's bare name gives way to the guide's own title once it was read
        result = dict(local=local, folder=folder, folderExists=os.path.isdir(folder))
        if not appid:
            _deliver(owner, "_list_ready", generation, dict(result, steam=[], steamState=""))
            return
        steam, fresh = [], False
        cached = _read_cached(os.path.join(CACHE, f"list-{appid}.json"))
        if isinstance(cached, dict) and isinstance(cached.get("guides"), list):
            steam = cached["guides"]
            fresh = bool(steam) and not force and time.time() - cached.get("t", 0) < LIST_MAX_AGE   # an empty list is never fresh
        _deliver(owner, "_list_ready", generation, dict(result, steam=_mark(steam), steamState="ok" if steam else "loading"))
        if fresh or generations["list"] != generation:
            return
        try:
            found = fetch_steam_list(appid)
            if found:
                steam = found
                persistence.write_json(os.path.join(CACHE, f"list-{appid}.json"), dict(t=time.time(), guides=steam))
            state = "ok" if steam else "empty"
        except OSError:
            state = "ok" if steam else "offline"
        _deliver(owner, "_list_ready", generation, dict(result, steam=_mark(steam), steamState=state))
    return job


def _read_job(owner, generations, generation, gid, title, refresh):
    def job():
        if generations["doc"] != generation:
            return
        try:
            doc = load(gid, refresh)
        except (OSError, ValueError, RecursionError):
            _deliver(owner, "_doc_ready", generation, dict(id=gid, state="error", title=title))
            return
        _deliver(owner, "_doc_ready", generation, dict(doc, id=gid, state="ok"))
        if any(b.get("kind") == "img" and not b.get("local") and re.match(r"https?://", b.get("src", "")) for b in doc["blocks"]):
            def pictures():
                if generations["doc"] != generation:
                    return
                download_images(gid, doc, lambda: generations["doc"] != generation,
                                lambda i, url, w, h: _deliver(owner, "_picture_ready", generation, i, url, w, h))
                prune(keep=(gid,))
            _submit(pictures, _PICTURES)
    return job


class Guides(QObject):
    """The Guides page: which guides the game in front has, and the one being read."""
    changed = Signal()          # the list
    docChanged = Signal()
    fontChanged = Signal()

    def __init__(self):
        super().__init__()
        global _RELAY
        if _RELAY is None:
            _RELAY = _Relay()
        self._game = ("", "", "")             # key, title, appid
        self._list = dict(local=[], steam=[], steamState="", folder="", folderExists=False, last="")
        self._doc = dict(id="", state="")
        self._blocks = Blocks(self)
        self._generations = dict(doc=0, list=0)   # read by the worker: a newer request makes its older jobs stop
        saved = persistence.read_json(STATE, _valid_state, {})
        self._state = dict(positions=saved.get("positions") if isinstance(saved.get("positions"), dict) else {},
                           last=saved.get("last") if isinstance(saved.get("last"), dict) else {},
                           font=saved.get("font") if isinstance(saved.get("font"), int) else 16)
        self._save_timer = QTimer(self, singleShot=True, interval=2000)
        self._save_timer.timeout.connect(self._save)

    # -- the list ----------------------------------------------------------------------------------------------------------
    @Property("QVariant", notify=changed)
    def list(self):
        return self._list

    @Property("QVariant", notify=docChanged)
    def doc(self):
        return self._doc

    @Property(QObject, constant=True)
    def blocks(self):
        return self._blocks

    @Property(int, notify=fontChanged)
    def fontSize(self):
        return self._state["font"]

    @Property(str, constant=True)
    def root(self):
        return guides_root()

    def _put_away(self):
        self._generations["doc"] += 1
        self._doc = dict(id="", state="")
        self._blocks.reset([])
        self.docChanged.emit()

    @Slot(str, str)
    def show(self, key, title):
        """The Guides page shows the game `key`: list its guides (again, whenever the page comes back)."""
        appid = steam_appid(key)
        if (key, title, appid) != self._game:
            self._game = (key, title, appid)
            self._list = dict(local=[], steam=[], steamState="loading" if appid else "", folder="", folderExists=False,
                              last=self._state["last"].get(key, ""))
            self.changed.emit()
            if self._doc.get("id"):
                self._put_away()
        if not self._doc.get("id") and self._state["last"].get(key):
            self._read(self._state["last"][key], False)      # back where you were
        self._list_again()

    def _list_again(self, force=False):
        key, title, appid = self._game
        self._generations["list"] += 1
        _submit(_list_job(weakref.ref(self), self._generations, self._generations["list"], key, title, appid, force))

    @Slot()
    def refreshLocal(self):
        """A guide was filed (guideinbox.py): list the game's files again, without asking Steam."""
        if self._game[0]:
            self._list_again()

    @Slot()
    def refreshList(self):
        """Try again: ask Steam for the list now, whatever is kept."""
        if self._game[0]:
            self._list = dict(self._list, steamState="loading" if self._game[2] else "")
            self.changed.emit()
            self._list_again(force=True)

    def _list_ready(self, generation, result):
        if generation != self._generations["list"]:
            return
        result["last"] = self._state["last"].get(self._game[0], "")
        positions = self._state["positions"]
        for entry in result["local"] + result["steam"]:
            entry["progress"] = (positions.get(entry["id"]) or {}).get("progress", 0)
        self._list = result
        self.changed.emit()

    @Slot(result=str)
    def makeFolder(self):
        """Create the game's folder in the guides folder, so files can be put there; its path."""
        folder = self._list.get("folder") or os.path.join(guides_root(), folder_name(self._game[1]))
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            return ""
        self._list = dict(self._list, folderExists=True)
        self.changed.emit()
        return folder

    # -- reading -----------------------------------------------------------------------------------------------------------
    @Slot(str)
    def open(self, gid):
        self._read(gid, False)

    @Slot()
    def reload(self):
        if self._doc.get("id"):
            self._read(self._doc["id"], True)

    def _read(self, gid, refresh):
        if not gid:
            return
        self._generations["doc"] += 1
        key = self._game[0]
        if key and self._state["last"].get(key) != gid:
            self._state["last"][key] = gid
            self._save_later()
        title = next((e["title"] for e in self._list.get("local", []) + self._list.get("steam", []) if e["id"] == gid), "")
        self._doc = dict(id=gid, state="loading", title=title)
        self._blocks.reset([])
        self.docChanged.emit()
        _submit(_read_job(weakref.ref(self), self._generations, self._generations["doc"], gid, title, refresh))

    def _doc_ready(self, generation, doc):
        if generation != self._generations["doc"]:
            return
        rows = doc.pop("blocks", [])
        position = self._state["positions"].get(doc["id"]) or {}
        toc = [dict(index=i, title=b["text"], level=b.get("level", 1)) for i, b in enumerate(rows) if b.get("kind") == "h"]
        self._doc = dict(doc, toc=toc, count=len(rows), index=position.get("index", 0), offset=position.get("offset", 0),
                         page=position.get("page", 0))
        self._blocks.reset(rows)
        self.docChanged.emit()

    def _picture_ready(self, generation, row, url, width, height):
        if generation == self._generations["doc"]:
            self._blocks.image(row, url, width, height)

    @Slot()
    def close(self):
        """Back to the list: the guide is put away (its place is kept)."""
        self._put_away()
        key = self._game[0]
        if key and self._state["last"].pop(key, None) is not None:
            self._save_later()
        if self._game[0]:
            self.show(*self._game[:2])

    @Slot(str, int, int, int)
    def keepPlace(self, gid, index, offset, page):
        """Remember where a guide is being read: the block at the top of the view and how far it is scrolled into it (PDF: the page)."""
        if not gid:
            return
        count = max(1, self._doc.get("count", 0) if self._doc.get("id") == gid else 1)
        progress = round(100 * min(1.0, (index + 1) / count)) if self._doc.get("kind") != "pdf" else 0
        place = dict(index=max(0, index), offset=max(0, offset), page=max(0, page), progress=progress, t=int(time.time()))
        if (self._state["positions"].get(gid) or {}).get("index") == place["index"] and \
           (self._state["positions"].get(gid) or {}).get("offset") == place["offset"] and \
           (self._state["positions"].get(gid) or {}).get("page") == place["page"]:
            return
        self._state["positions"][gid] = place
        if len(self._state["positions"]) > 500:
            oldest = sorted(self._state["positions"].items(), key=lambda kv: (kv[1] or {}).get("t", 0))[:100]
            for k, _ in oldest:
                self._state["positions"].pop(k, None)
        self._save_later()

    @Slot(int)
    def setFontSize(self, size):
        size = max(11, min(28, size))
        if size != self._state["font"]:
            self._state["font"] = size
            self._save_later()
            self.fontChanged.emit()

    @Slot(str, int, result=int)
    def find(self, text, start):
        """The next block from `start` on (round the end, back to the top) that contains `text`, or -1."""
        want = (text or "").strip().casefold()
        rows = self._blocks.rows()
        if not want or not rows:
            return -1
        for step in range(len(rows)):
            i = (start + step) % len(rows)
            if want in plain_text(rows[i]).casefold():
                return i
        return -1

    @Slot(str, result=str)
    def guideLink(self, url):
        """A link in a guide that goes to another Steam guide opens it here; every other link stays put (no browser). The id, or ""."""
        found = re.match(r"https?://steamcommunity\.com/sharedfiles/filedetails/\?(?:.*&)?id=(\d+)", url or "")
        return "steam:" + found[1] if found else ""

    def _save_later(self):
        self._save_timer.start()

    @Slot()
    def _save(self):
        try:
            persistence.write_json(STATE, self._state)
        except OSError:
            pass

    @Slot()
    def flush(self):
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save()
