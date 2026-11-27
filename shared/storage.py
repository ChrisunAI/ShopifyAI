import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
import fcntl

SHOP_DOMAIN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.myshopify\.com\Z")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]*\Z")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def instant(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("时间必须含时区")
    return stamp


def domain(value):
    name = value.strip().rstrip(".").encode("idna").decode().lower()
    if not HOST.fullmatch(name) or len(name) > 253:
        raise ValueError("请输入不含路径的有效域名")
    return name


def public_url(value):
    url = urlsplit(value)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.port not in (None, 443):
        raise ValueError("请使用无凭据的公开 HTTPS URL")
    domain(url.hostname)
    return url


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


class Store:
    def __init__(self, root, shop):
        self.shop = domain(shop)
        if not SHOP_DOMAIN.fullmatch(self.shop):
            raise ValueError("请输入完整的店铺 myshopify.com 域名")
        self.root = Path(root).resolve()
        folder = self.root / self.shop
        if folder.is_symlink():
            raise ValueError("店铺目录不能为符号链接")
        self.path = folder

    def file(self, name):
        item = self.path / name
        resolved = item.resolve()
        if resolved == self.path or not resolved.is_relative_to(self.path) or item.is_absolute() and not item.is_relative_to(self.path):
            raise ValueError("文件必须保存在当前店铺目录内")
        return resolved

    def read(self, name):
        return read_json(self.file(name))

    def text(self, name, data):
        target = self.file(name)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temporary = tempfile.mkstemp(dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def write(self, name, data):
        self.text(name, dump(data))

    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path.mkdir(exist_ok=True, mode=0o700)
        with os.fdopen(os.open(self.file(".lock"), os.O_CREAT | os.O_RDWR, 0o600), "r+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def evidence(self, name):
        item = self.file(name)
        if not item.is_file() or item.stat().st_size == 0:
            raise ValueError(f"缺少证据文件 {name}")
        return name
