"""HTTPS GET only; DNS answers are checked and the selected IP is pinned to TLS."""
from dataclasses import dataclass, field
import http.client
import ipaddress
import socket
import ssl
import time
import threading
import gzip
import io
import zlib
from urllib.parse import quote, urljoin, urlsplit, urlunsplit


MEDIA_HOSTS = frozenset({"mp.weixin.qq.com", "mmbiz.qpic.cn", "mmbiz.qlogo.cn", "res.wx.qq.com", "wx.qlogo.cn", "mpvideo.qpic.cn", "wxsnsdy.wxs.qq.com", "wxsnsdythumb.wxs.qq.com"})


class FetchError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def safe_url(url: str) -> str:
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower()
        allowed = host == "sysu.edu.cn" or host.endswith(".sysu.edu.cn") or host in MEDIA_HOSTS or host in {"news.scut.edu.cn", "www2.scut.edu.cn"}
        if (not isinstance(url, str) or len(url) > 4096 or any(ord(c) <= 32 for c in url)
                or "\\" in url or p.scheme != "https" or not allowed or p.username is not None
                or p.password is not None or p.port not in (None, 443)):
            raise ValueError
        return urlunsplit(("https", host, quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~"), quote(p.query, safe="%/:?@!$&'()*+,;=-._~"), ""))
    except (ValueError, TypeError, AttributeError):
        raise FetchError("url_blocked", "仅允许无凭据的公开高校及列明媒体 HTTPS 网址") from None


@dataclass
class Budget:
    max_bytes: int = 40 * 1024 * 1024
    max_requests: int = 48
    max_file: int = 12 * 1024 * 1024
    max_seconds: float = 90
    bytes: int = 0
    requests: int = 0
    started: float = field(default_factory=time.monotonic)

    def check(self):
        if time.monotonic() - self.started > self.max_seconds:
            raise FetchError("time_limit", "导入已达到总读取时限")

    def request(self):
        self.check()
        self.requests += 1
        if self.requests > self.max_requests:
            raise FetchError("request_limit", "导入已达到请求数量限制")

    def consume(self, size):
        self.check()
        self.bytes += size
        if self.bytes > self.max_bytes:
            raise FetchError("byte_limit", "导入已达到累计体积限制")


@dataclass
class FetchResult:
    url: str
    content: bytes
    content_type: str


_dns_slots = threading.BoundedSemaphore(2)


def resolve(host):
    if not _dns_slots.acquire(blocking=False):
        raise FetchError("dns_busy", "公开域名解析暂忙，请稍后重试")
    done, result = threading.Event(), []
    def lookup():
        try:
            result.extend(item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except OSError:
            pass
        finally:
            _dns_slots.release()
            done.set()
    threading.Thread(target=lookup, daemon=True).start()
    if not done.wait(5):
        raise FetchError("dns_timeout", "公开域名解析超时")
    return list(dict.fromkeys(result))


def transport(url, ip, limit, timeout):
    deadline = time.monotonic() + timeout
    p = urlsplit(url)
    connection = http.client.HTTPSConnection(p.hostname, 443, timeout=timeout, context=ssl.create_default_context())
    # Never resolve again after validation; TLS still authenticates the original hostname.
    raw = socket.create_connection((ip, 443), timeout=timeout)
    try:
        connection.sock = connection._context.wrap_socket(raw, server_hostname=p.hostname)
        connection.request("GET", urlunsplit(("", "", p.path or "/", p.query, "")), headers={
            "User-Agent": "CampusPilot-PublicNoticeReader/1.0", "Accept-Encoding": "identity", "Accept": "*/*"})
        response = connection.getresponse()
        headers = {k.lower(): v for k, v in response.getheaders()}
        if response.status in (301, 302, 303, 307, 308):
            return response.status, headers, b""
        if headers.get("content-length", "").isdigit() and int(headers["content-length"]) > limit:
            raise FetchError("file_limit", "资源超过单文件或累计体积限制")
        chunks, size = [], 0
        while size <= limit:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise FetchError("fetch_timeout", "公开资源读取超过单次时限")
            if connection.sock:
                connection.sock.settimeout(remaining)
            chunk = response.read1(min(65536, limit + 1 - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        return response.status, headers, b"".join(chunks)
    finally:
        connection.close()
        raw.close()


class BoundedFetcher:
    def __init__(self, *, resolver=resolve, transport=transport):
        self.resolver = resolver
        self.transport = transport

    def fetch(self, url, budget):
        for _ in range(5):
            url = safe_url(url)
            budget.request()
            try:
                addresses = self.resolver(urlsplit(url).hostname)
                if not addresses or any(not public_ip(ip) for ip in addresses):
                    raise FetchError("private_address", "公开资源解析为非公开地址，已拒绝读取")
                limit = min(budget.max_file, budget.max_bytes - budget.bytes)
                status, headers, content = self.transport(url, addresses[0], limit, min(12, max(1, budget.max_seconds - (time.monotonic() - budget.started))))
                budget.consume(len(content))
                if len(content) > limit:
                    raise FetchError("file_limit", "资源超过单文件或累计体积限制")
                if status in (301, 302, 303, 307, 308):
                    url = urljoin(url, headers.get("location", ""))
                    continue
                if status != 200:
                    raise FetchError("http_failed", "公开资源返回非成功状态")
                encoding = headers.get("content-encoding", "identity").strip().lower() or "identity"
                if encoding != "identity":
                    # Account raw bytes and bounded entity bytes separately; no
                    # compressed response can bypass file or aggregate budgets.
                    content = decode_entity(content, encoding, min(budget.max_file, budget.max_bytes - budget.bytes))
                    budget.consume(len(content))
                return FetchResult(url, content, headers.get("content-type", "application/octet-stream"))
            except FetchError:
                raise
            except Exception:
                raise FetchError("fetch_failed", "公开资源读取失败或超时") from None
        raise FetchError("redirect_limit", "资源重定向次数超限")


def public_ip(value):
    ip = ipaddress.ip_address(value)
    return (ip.is_global and not ip.is_multicast and not ip.is_unspecified and not ip.is_reserved
            and not ip.is_loopback and not ip.is_link_local and not ip.is_private)


def decode_entity(content, encoding, limit):
    if encoding not in ("gzip", "deflate"):
        raise FetchError("encoding_unsupported", "资源使用了不支持的压缩传输")
    try:
        if encoding == "gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(content)) as stream:
                decoded = stream.read(limit + 1)
        else:
            try:
                decoder = zlib.decompressobj()
                decoded = decoder.decompress(content, limit + 1)
            except zlib.error:
                # Some public servers send the raw RFC1951 variant as deflate.
                decoder = zlib.decompressobj(-zlib.MAX_WBITS)
                decoded = decoder.decompress(content, limit + 1)
            if len(decoded) <= limit and (not decoder.eof or decoder.unused_data):
                raise ValueError
        if len(decoded) > limit:
            raise FetchError("file_limit", "压缩资源解码后超过单文件或累计体积限制")
        return decoded
    except FetchError:
        raise
    except (OSError, EOFError, zlib.error, ValueError):
        raise FetchError("content_decode_failed", "压缩资源损坏或无法安全解码") from None
