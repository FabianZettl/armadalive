"""Send a guide to the Thor and it lands with the right game.

Anything that arrives in ~/Documents/Guides/Inbox (Taildrop, KDE Connect, a file manager over the network, a script) is filed
under the game in front, or the one played last: files go into its guides folder, web addresses (.url, .webloc, or a small text
file holding one address) into its links.txt. A banner says where it went and offers another game. Files that are not guides
(a photo, an APK) are moved on to ~/Downloads, untouched.

The folder is watched by the system (inotify through QFileSystemWatcher): nothing runs until something arrives.
"""
import os, re, shutil
from PySide6.QtCore import Property, QFileSystemWatcher, QObject, QTimer, Signal, Slot

from . import guides

GUIDE_FILES = {".pdf", ".md", ".markdown", ".txt", ".html", ".htm", ".png", ".jpg", ".jpeg", ".webp", ".gif"}
PARTIAL = (".part", ".partial", ".tmp", ".crdownload", ".download", "~")
SETTLE_MS = 1500          # a file is filed once its size stayed the same for this long


def inbox_dir(root=None):
    return os.path.join(root or guides.guides_root(), "Inbox")


def _unique(path):
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path = f"{base} ({n}){ext}"
        n += 1
    return path


def link_in(path):
    """The web address a dropped file stands for (.url, .webloc, or a short text file that holds only an address), or ""."""
    ext = os.path.splitext(path)[1].lower()
    if ext in guides.LINK_FILES:
        return guides.read_link_file(path)
    if ext in (".txt", "") and os.path.getsize(path) < 4096:
        try:
            with open(path, errors="replace") as fh:
                text = fh.read().strip()
        except OSError:
            return ""
        return text if re.fullmatch(r"https?://\S+", text) else ""
    return ""


def link_title(url, fallback):
    """A short name for a link: a Steam guide's id page says little, so the file name or the address's last part is used."""
    name = os.path.splitext(os.path.basename(fallback))[0]
    if name and not re.fullmatch(r"(shared|link|url|text|clipboard)[\w-]*", name, re.I):
        return name
    parts = [p for p in re.split(r"[/?#=&]", url.split("://", 1)[-1]) if p]
    return " ".join(parts[-1:]) or url


def file_into(path, folder):
    """Put one arrived file into a game's guides folder. ("guide" | "link" | "other", where it ended up)."""
    url = link_in(path)
    if url:
        os.makedirs(folder, exist_ok=True)
        links = os.path.join(folder, "links.txt")
        title = link_title(url, path).replace("\n", " ")
        with open(links, "a") as fh:
            fh.write(f"{title} {url}\n")
        os.unlink(path)
        return "link", links
    if os.path.splitext(path)[1].lower() in GUIDE_FILES:
        os.makedirs(folder, exist_ok=True)
        target = _unique(os.path.join(folder, os.path.basename(path)))
        shutil.move(path, target)
        return "guide", target
    downloads = os.path.expanduser("~/Downloads")
    os.makedirs(downloads, exist_ok=True)
    target = _unique(os.path.join(downloads, os.path.basename(path)))
    shutil.move(path, target)
    return "other", target


def move_link(links, url, folder):
    """Move one line (by its address) from a links.txt to another game's folder."""
    with open(links) as fh:
        lines = fh.read().splitlines()
    keep = [l for l in lines if not l.endswith(" " + url) and l.strip() != url]
    moved = [l for l in lines if l not in keep]
    with open(links, "w") as fh:
        fh.write("".join(l + "\n" for l in keep))
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, "links.txt")
    with open(target, "a") as fh:
        fh.write("".join(l + "\n" for l in moved))
    return target


class GuideInbox(QObject):
    """Files guides that arrive in the inbox; `arrived` carries {name, title, kind, path, url} for the banner."""
    arrived = Signal("QVariant")
    changed = Signal()

    def __init__(self, now_playing=None, history=None, root=None):
        super().__init__()
        self._np, self._history, self._root = now_playing, history, root
        self._sizes = {}
        self._last = None
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(lambda _: self._settle.start())
        self._settle = QTimer(self, singleShot=True, interval=SETTLE_MS)
        self._settle.timeout.connect(self.scan)
        self._watch()

    def _watch(self):
        folder = inbox_dir(self._root)
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            return
        if folder not in self._watcher.directories():
            self._watcher.addPath(folder)
        self._settle.start()      # whatever arrived while ArmadaLive was not running

    @Property(str, constant=True)
    def folder(self):
        return inbox_dir(self._root)

    def target(self):
        """(key, title) of the game a guide is for: the one in front, else the one played last."""
        state = self._np.state if self._np is not None else {}
        if state.get("kind") == "game" and state.get("title"):
            return state.get("key", ""), state["title"]
        if self._history is not None:
            for key, record in self._history.recent(1):
                return key, record.get("title") or key
        return "", ""

    def _folder_for(self, key, title):
        found = guides.game_folders(title, guides.steam_appid(key), self._root or guides.guides_root())
        return found[0] if found else os.path.join(self._root or guides.guides_root(), guides.folder_name(title))

    @Slot()
    def scan(self):
        folder = inbox_dir(self._root)
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return
        waiting = False
        for name in names:
            path = os.path.join(folder, name)
            if name.startswith(".") or name.endswith(PARTIAL) or not os.path.isfile(path):
                continue
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            if self._sizes.get(path) != size:      # still being written: look again in a moment
                self._sizes[path] = size
                waiting = True
                continue
            self._sizes.pop(path, None)
            key, title = self.target()
            if not title:
                continue                           # no game known yet: it waits in the inbox
            try:
                url = link_in(path)
                kind, where = file_into(path, self._folder_for(key, title))
            except OSError:
                continue
            self._last = dict(name=os.path.splitext(name)[0] if kind != "link" else guides_link_name(where, url),
                              title=title if kind != "other" else "", key=key, kind=kind, path=where, url=url)
            self.arrived.emit(self._last)
            self.changed.emit()
        if waiting:
            self._settle.start()

    @Slot(result="QVariant")
    def games(self):
        """[{key, title}] to pick another game from: the one in front and the recently played ones."""
        out, seen = [], set()
        key, title = self.target()
        if title:
            out.append(dict(key=key, title=title))
            seen.add(key)
        for k, record in (self._history.recent(12) if self._history is not None else []):
            if k not in seen and record.get("title"):
                out.append(dict(key=k, title=record["title"]))
                seen.add(k)
        return out

    @Slot(str, str, result=bool)
    def moveTo(self, key, title):
        """Move the guide that arrived last to another game."""
        last = self._last
        if not last or not title or last["kind"] == "other":
            return False
        folder = self._folder_for(key, title)
        try:
            if last["kind"] == "link":
                where = move_link(last["path"], last["url"], folder)
            else:
                where = _unique(os.path.join(folder, os.path.basename(last["path"])))
                os.makedirs(folder, exist_ok=True)
                shutil.move(last["path"], where)
        except OSError:
            return False
        self._last = dict(last, key=key, title=title, path=where)
        self.changed.emit()
        return True


def guides_link_name(links, url):
    try:
        with open(links) as fh:
            for line in fh.read().splitlines()[::-1]:
                if line.endswith(" " + url):
                    return line[: -len(url) - 1]
    except OSError:
        pass
    return url

