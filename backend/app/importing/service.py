"""Bounded public imports and evidence-checked activity extraction."""
import hashlib
import io
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import stat
import threading
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, unquote, urlsplit
import uuid
import zipfile

from .dates import conflicts, extract_dates
from .fetch import BoundedFetcher, Budget, FetchError, safe_url
from .inventory import inspect
from .models import Body, DateClaim, Gap, ImportReport, ImportResource
from .browser import PublicWechatBrowser, BrowserCapture, article_url
from .activity import ActivityGenerator, activity_state
from .image_text import ImageText, ImageTextReader, OCR_TIMEOUT
from .classification import classify_notice

MAX_RESOURCES = 100
MAX_MEMBERS = 32
MAX_MEMBER_BYTES = 12 * 1024 * 1024
MAX_ARCHIVE_BYTES = 24 * 1024 * 1024
MAX_TEXT = 200_000
MAX_REPORTS = 2000
MAX_REPORT_BYTES = 2 * 1024 * 1024
MAX_JOURNAL_BYTES = 256 * 1024 * 1024
logger = logging.getLogger(__name__)


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(content):
    return hashlib.sha256(content).hexdigest()


def resource_id(url, archive_member=None):
    return sha(json.dumps([url, archive_member], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))[:32]


def decode(content):
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("gb18030", errors="replace")


def resource_kind(url, tag="", content_type=""):
    parsed = urlsplit(url)
    suffix = Path(unquote(parsed.path)).suffix.lower().lstrip(".")
    query = parse_qs(parsed.query)
    wechat_video = (tag == "iframe" and parsed.hostname == "mp.weixin.qq.com"
                    and parsed.path == "/mp/readtemplate"
                    and query.get("t") == ["pages/video_player_tmpl"]
                    and query.get("action") == ["mpvideo"])
    if tag in ("img", "image") or content_type.startswith("image/") or suffix in ("png", "jpg", "jpeg", "gif", "webp", "svg", "bmp"):
        return "image"
    if wechat_video or tag in ("video", "mp-video", "mp-common-video", "source") or content_type.startswith("video/") or suffix in ("mp4", "m3u8", "webm"):
        return "video"
    if tag == "track" or suffix in ("vtt", "srt"):
        return "subtitle"
    if tag == "audio" or content_type.startswith("audio/"):
        return "audio"
    if suffix in ("pdf", "zip", "rar", "doc", "xls", "docx", "xlsx", "ppt", "pptx", "txt"):
        return suffix
    if "application/pdf" in content_type:
        return "pdf"
    if "text/html" in content_type:
        return "link"
    return "link" if not suffix or suffix in ("htm", "html", "php", "aspx") else suffix


def selected_inventory(html, url):
    from app.collection.university import profile_for_url,body_inventory
    profile=profile_for_url(url)
    if profile:return body_inventory(html,url,profile)
    selectors = (({"root_id": "js_content"}, "#js_content"), ({"block_plugin": "entity_field:node:body"}, '[data-block-plugin-id="entity_field:node:body"]'), ({"body_class": "field--name-body"}, ".field--name-body"), ({"body_class": "v_news_content"}, ".v_news_content"), ({"root_id": "vsb_content"}, "#vsb_content"), ({"root_id": "article_content"}, "#article_content"), ({"body_class": "article-content"}, ".article-content"))
    parsed=urlsplit(url)
    if parsed.hostname=='sece.sysu.edu.cn' and re.fullmatch(r'/(?:[a-z][a-z0-9_-]*/)+\d+\.htm', parsed.path):
        selectors += (({"body_class":"cont"}, ".cont"),)
    for kwargs, selector in selectors:
        result = inspect(html, url, **kwargs)
        if result["body_found"]:
            return result, selector
    return inspect(html, url, root_id="__missing_notice__"), None


class ImportService:
    def __init__(self, root, *, fetcher=None, reviews=None, reviews_path=None, browser_reader=None,
                 activity_generator=None, image_reader=None,recover_running=True):
        self.root = Path(root)
        self.fetcher = fetcher or BoundedFetcher()
        self.browser_reader = browser_reader or PublicWechatBrowser()
        self.activity_generator = activity_generator or ActivityGenerator()
        self.image_reader = image_reader or ImageTextReader()
        self.reviews, self.reviews_path = reviews, reviews_path
        self.lock = threading.RLock()
        self.active = set()
        self.reports = {}
        self._sizes = {}
        self._startup_capacity = False
        if self.root.exists():
            scanned = 0
            for path in self.root.iterdir():
                scanned += 1
                if scanned > MAX_REPORTS * 3:
                    self._startup_capacity = True
                    break
                if not re.fullmatch(r"[0-9a-f]{32}\.json", path.name) or path.is_symlink():
                    continue
                try:
                    size = path.stat().st_size
                    self._sizes[path.stem] = size
                    if len(self._sizes) > MAX_REPORTS or sum(self._sizes.values()) > MAX_JOURNAL_BYTES:
                        self._startup_capacity = True
                        break
                    if size > MAX_REPORT_BYTES:
                        continue
                    report = ImportReport.model_validate_json(path.read_text(encoding="utf-8"))
                    if report.id != path.stem:
                        continue
                    if recover_running and report.status == "running":
                        report.status = "interrupted"
                        report.notes.append("上次进程结束时任务未完成；请重新导入。")
                        if report.activity is not None and report.activity.status == "pending":
                            report.activity = activity_state("failed", "上次服务进程结束，活动报告生成已中断；未自动重试，请重新导入。")
                        self._save(report)
                    self.reports[report.id] = report
                except (ValueError, OSError):
                    continue
        self._next_sequence = max((report.created_seq for report in self.reports.values()
                                   if report.created_seq is not None), default=0) + 1

    def reload_saved(self):
        fresh=ImportService(self.root,fetcher=self.fetcher,reviews=self.reviews,reviews_path=self.reviews_path,browser_reader=self.browser_reader,activity_generator=self.activity_generator,image_reader=self.image_reader)
        with self.lock:
            self.reports=fresh.reports;self._sizes=fresh._sizes;self._startup_capacity=fresh._startup_capacity
            self._next_sequence=fresh._next_sequence

    @staticmethod
    def _journal_bytes(report):
        value = report.model_dump(mode='json')
        if report.owner_id is not None:
            value['owner_id'] = report.owner_id
        return json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')

    def _save(self, report):
        self.root.mkdir(parents=True, exist_ok=True)
        report.updated_at = now()
        payload = self._journal_bytes(report)
        if len(payload) > MAX_REPORT_BYTES:
            # Retain the saved link and terminal truth, never a permanently running record.
            report = ImportReport(id=report.id, status="failed", source_url=report.source_url,
                                  created_at=report.created_at, created_seq=report.created_seq,
                                  version_fingerprint=report.version_fingerprint, updated_at=now(),
                                  owner_id=report.owner_id, origin=report.origin,
                                  body=Body(status="failed", reason="报告超过存储大小限制；详细内容未保存"),
                                  gaps=[Gap(resource_id=None, code="report_size_limit", description="报告超过单条大小限制；导入已终止，请缩小来源范围")],
                                  notes=["原详细报告未保存，不能据此声称完成核读。"])
            payload = self._journal_bytes(report)
        previous = self._sizes.get(report.id, 0)
        if (len(payload) > MAX_REPORT_BYTES or sum(self._sizes.values()) - previous + len(payload) > MAX_JOURNAL_BYTES
                or report.id not in self._sizes and len(self._sizes) >= MAX_REPORTS):
            raise FetchError("storage_capacity", "本机导入报告存储已达到容量限制；未删除已有记录")
        temp = self.root / (report.id + "." + uuid.uuid4().hex + ".tmp")
        published = False
        try:
            with temp.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            for attempt in range(6):
                try:
                    os.replace(temp, self.root / (report.id + ".json"))
                    published = True
                    break
                except PermissionError as exc:
                    # Windows readers can temporarily prevent atomic replacement.
                    # Retry only publication of these same bytes, never extraction/model work.
                    if os.name != "nt" or getattr(exc, "winerror", None) not in (5, 32):
                        raise
                    if attempt == 5:
                        logger.warning("Report publication failed after 6 attempts (winerror=%s)", exc.winerror)
                        raise
                    time.sleep(0.01 * 2 ** attempt)  # At most 0.31 seconds total waiting.
        finally:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                if published:
                    raise
                # A source reader may also deny deletion; preserve the original save error.
                logger.warning("Unpublished report temporary file could not be removed")
        self.reports[report.id] = report.model_copy(deep=True)
        self._sizes[report.id] = len(payload)

    def create(self, url, *, queued=False, origin='manual', version_fingerprint=None, owner_id=None):
        url = safe_url(url)
        if owner_id is not None and (not isinstance(owner_id, str) or not re.fullmatch(r'[a-f0-9]{32}', owner_id) or origin != 'manual'):
            raise ValueError('invalid_import_owner')
        with self.lock:
            if not queued and len(self.active) >= 2:
                raise FetchError("busy", "最多同时进行两个导入，请稍后重试")
            if (self._startup_capacity or len(self._sizes) >= MAX_REPORTS
                    or sum(self._sizes.values()) + (len(self.active) + 1) * MAX_REPORT_BYTES > MAX_JOURNAL_BYTES):
                raise FetchError("storage_capacity", "本机导入报告存储已达到容量限制；未删除已有记录")
            # Reserved before saving so a failed write can only leave a gap, never a duplicate order.
            sequence = self._next_sequence
            self._next_sequence = sequence + 1
            report = ImportReport(id=uuid.uuid4().hex, status="queued", source_url=url, created_seq=sequence, version_fingerprint=version_fingerprint, created_at=now(), updated_at=now(),origin=origin,owner_id=owner_id)
            self._save(report)
            if not queued:self.active.add(report.id)
            return report.model_copy(deep=True)

    def get(self, report_id):
        if not re.fullmatch(r"[0-9a-f]{32}", report_id):
            return None
        with self.lock:
            value = self.reports.get(report_id)
            return value.model_copy(deep=True) if value else None

    def history(self, owner_id=None, offset=0, limit=20):
        """Read manual-report summaries for one owner without changing journal state."""
        if (type(offset) is not int or not 0 <= offset <= 2000
                or type(limit) is not int or not 1 <= limit <= 50):
            raise ValueError('invalid_history_bounds')
        if owner_id is not None and (not isinstance(owner_id, str) or not re.fullmatch(r'[a-f0-9]{32}', owner_id)):
            raise ValueError('invalid_import_owner')
        with self.lock:
            reports = [report for report in self.reports.values()
                       if report.origin == 'manual' and report.owner_id == owner_id]
            # Legacy journals without a sequence precede all sequenced records.
            reports.sort(key=lambda report: (report.created_seq is not None, report.created_seq or 0,
                                             report.created_at, report.id), reverse=True)
            items = []
            for report in reports[offset:offset + limit]:
                title = (report.activity.title if report.activity else None) or report.body.title
                items.append({'id': report.id, 'source_url': report.source_url[:4096],
                              'title': title[:500] if title else None, 'status': report.status,
                              'activity_status': report.activity.status if report.activity else None,
                              'created_at': report.created_at, 'updated_at': report.updated_at})
            return {'items': items, 'total': len(reports), 'offset': offset, 'limit': limit}

    def latest(self, url, *, public_only=False):
        with self.lock:
            candidates = [r for r in self.reports.values() if r.source_url == url and r.owner_id is None
                          and (not public_only or r.origin == 'automatic')]
            # Reports saved before the sequence existed are older than every sequenced report.
            return max(candidates, key=lambda r: (r.created_seq is not None, r.created_seq or 0, r.created_at)).model_copy(deep=True) if candidates else None

    def _review(self, url):
        registry = self.reviews
        if registry is None and self.reviews_path and Path(self.reviews_path).is_file():
            try:
                registry = json.loads(Path(self.reviews_path).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                registry = None
        if not isinstance(registry, dict) or registry.get("schema_version") != 1:
            return None
        return next((source for source in registry.get("sources", []) if source.get("source_url") == url), None)

    @staticmethod
    def gap(report, resource, code, description):
        report.gaps.append(Gap(resource_id=resource.id if resource else None, code=code, description=description))
        if resource:
            resource.gap = description

    def _apply_review(self, report, resource, review):
        if not review or not resource.sha256:
            return
        matches = [item for item in review.get("resources", []) if item.get("url") == resource.url and item.get("archive_member") == resource.archive_member]
        exact = next((item for item in matches if item.get("sha256") == resource.sha256), None)
        if exact and exact.get("status") in ("reviewed", "decorative", "not_relevant") and exact.get("method") and exact.get("scope"):
            partial = exact["status"] == "reviewed" and (exact["method"] == "ai_text_review" or resource.read_state == "unsupported")
            if not partial:
                resource.read_state = exact["status"]
            resource.read_scope = exact["scope"]
            resource.review_method = exact["method"]
            resource.pages_total = exact.get("pages_total") or resource.pages_total
            resource.pages_read = exact.get("pages_read")
            if not partial:
                resource.gap = None
                report.gaps[:] = [g for g in report.gaps if g.resource_id != resource.id]
            for item in review.get("date_claims", []):
                if item.get("source_url") == resource.url and item.get("resource_id") == resource.id:
                    try:
                        claim = DateClaim.model_validate(item)
                        claim.resource_id = resource.id
                        report.date_claims.append(claim)
                    except ValueError:
                        pass
        elif matches:
            self.gap(report, resource, "review_hash_changed", "资源内容哈希已改变，旧核读记录不再适用")

    def _text(self, report, resource, text):
        resource.read_state = "text_extracted"
        resource.text_excerpt = text[:2000]
        resource.read_scope = "已提取文本；未核验版式或图示"
        report.date_claims.extend(extract_dates(text[:MAX_TEXT], resource.url, resource.id, resource.archive_member or "resource text"))
        self.gap(report, resource, "semantic_review_pending", "已提取文本，尚待核读内容与图示")

    def _archive(self, report, parent, content, budget, review, image_jobs):
        try:
            archive = zipfile.ZipFile(io.BytesIO(content))
            entries = archive.infolist()
            if len(entries) > MAX_MEMBERS:
                raise FetchError("archive_limit", "归档成员超过32项限制")
            total = 0
            for item in entries:
                if item.is_dir():
                    continue
                if len(report.resources) >= MAX_RESOURCES:
                    raise FetchError("resource_limit", "资源清单超过100项限制")
                member = ImportResource(id=resource_id(parent.url, item.filename), url=parent.url, kind=resource_kind(item.filename), scope="attachment", parent_id=parent.id, archive_member=item.filename)
                report.resources.append(member)
                name = PurePosixPath(item.filename.replace("\\", "/"))
                if name.is_absolute() or ".." in name.parts or ":" in item.filename or stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1:
                    member.read_state = "blocked"
                    self.gap(report, member, "unsafe_archive_member", "拒绝路径穿越、绝对路径、链接或加密归档成员")
                    continue
                total += item.file_size
                if item.file_size > MAX_MEMBER_BYTES or total > MAX_ARCHIVE_BYTES or item.file_size > max(1, item.compress_size) * 100:
                    member.read_state = "blocked"
                    self.gap(report, member, "archive_limit", "归档成员体积或压缩比超限")
                    continue
                budget.check()
                with archive.open(item) as stream:
                    data = stream.read(MAX_MEMBER_BYTES + 1)
                if len(data) > MAX_MEMBER_BYTES:
                    raise FetchError("archive_limit", "归档成员体积超限")
                self._process(report, member, data, "", budget, review, nested=True, image_jobs=image_jobs)
            parent.read_scope = "已逐项检查 ZIP 成员清单及受限内容；未写出归档路径"
        except FetchError:
            raise
        except Exception:
            raise FetchError("archive_failed", "归档读取失败；未解压到文件系统") from None

    def _process(self, report, resource, content, content_type, budget, review, *, nested=False, image_jobs=None):
        if resource.kind == "video":
            self._exclude_video(report, resource)
            return
        resource.sha256 = sha(content)
        resource.read_state = "fetched"
        resource.read_scope = "仅取得文件字节"
        resource.kind = resource_kind(resource.archive_member or resource.url, resource.kind, content_type)
        kind = resource.kind
        if kind == "pdf":
            try:
                from pypdf import PdfReader
                reader = PdfReader(io.BytesIO(content))
                resource.pages_total = len(reader.pages)
                if reader.is_encrypted or resource.pages_total > 80:
                    raise ValueError
                text, count = [], 0
                for page in reader.pages:
                    budget.check()
                    piece = (page.extract_text() or "")[:20000]
                    text.append(piece)
                    count += len(piece)
                    if count > MAX_TEXT:
                        self.gap(report, resource, "text_limit", "PDF文本超过提取上限，后续内容未读取")
                        break
                self._text(report, resource, "\n".join(text))
                resource.read_scope = "PDF逐页文本提取；图示未逐页视觉核验"
                resource.pages_read = 0
            except Exception:
                resource.read_state = "failed"
                self.gap(report, resource, "pdf_failed", "PDF加密、超限或无法提取；图示未核验")
        elif kind == "zip" and not nested:
            self._archive(report, resource, content, budget, review, image_jobs)
        elif kind == "rar" and not nested:
            from .archives import native_members
            for item in native_members(content, budget.check):
                if len(report.resources) >= MAX_RESOURCES:
                    raise FetchError("resource_limit", "资源清单超过100项限制")
                member = ImportResource(id=resource_id(resource.url, item.name), url=resource.url, kind=resource_kind(item.name), scope="attachment", parent_id=resource.id, archive_member=item.name)
                report.resources.append(member)
                if item.gap:
                    member.read_state = "blocked"
                    self.gap(report, member, "unsafe_archive_member", item.gap)
                else:
                    self._process(report, member, item.content, "", budget, review, nested=True, image_jobs=image_jobs)
            resource.read_scope = "已逐项检查RAR成员及受限内容；未写出归档路径"
        elif kind in ("txt", "subtitle"):
            self._text(report, resource, decode(content)[:MAX_TEXT])
        elif kind == "link":
            inventory, selector = selected_inventory(decode(content), resource.url)
            if selector and inventory["text"]:
                self._text(report, resource, inventory["text"][:MAX_TEXT])
                resource.read_scope = "仅关联页面正文文本；未递归读取其媒体或后续链接"
            else:
                self.gap(report, resource, "linked_page_unread", "关联页面未识别公告正文；未递归访问后续链接")
        elif kind == "image":
            self.gap(report, resource, "media_review_pending", "已取得图片，尚待识别文字；未完成视觉核验")
            if image_jobs is not None and len(image_jobs) < 24 and sum(len(job[1]) for job in image_jobs) + len(content) <= 40 * 1024 * 1024:
                image_jobs.append((resource, content, content_type))
            else:
                self.gap(report, resource, "ocr_limit", "图片数量或累计体积超过自动文字识别范围")
        elif kind in ("video", "audio"):
            self.gap(report, resource, "media_review_pending", "仅取得媒体字节，未观看或视觉核读")
        else:
            resource.read_state = "unsupported"
            self.gap(report, resource, "unsupported_format", "当前不支持该格式的内容解析（包括旧版DOC/XLS与嵌套归档）")
        self._apply_review(report, resource, review)

    def _read_images(self, report, jobs, review):
        # Reserve the entire bounded child lifetime within the separate 90s phase.
        started = time.monotonic()
        for resource, content, content_type in jobs:
            if time.monotonic() - started >= 90 - OCR_TIMEOUT:
                self.gap(report, resource, "ocr_time_limit", "图片文字识别达到本次独立时限；此图尚未识别")
                continue
            try:
                result = self.image_reader.read(content, content_type)
            except Exception:
                result = ImageText("", "failed", "图片文字识别失败")
            if result.status == "text" and result.text.strip():
                resource.ocr_text = result.text[:50_000]
                resource.content_role = "text"
                resource.text_excerpt = resource.ocr_text[:2000]
                resource.read_state = "text_extracted"
                resource.read_scope = "已识别图片文字，可能存在OCR误差；不代表图示、二维码或版式已核验"
                report.date_claims.extend(extract_dates(resource.ocr_text, resource.url, resource.id, "image OCR"))
                report.gaps[:] = [g for g in report.gaps if not (g.resource_id == resource.id and g.code == "media_review_pending")]
                self.gap(report, resource, "ocr_review_pending", "已识别图片文字，文字准确性与图示含义仍需核验")
            elif result.status == "no_text":
                resource.ocr_text = ""
                resource.content_role = "unknown"
                resource.read_scope = "未识别到文字；不据此认定为装饰或无业务含义，可前往原图查看"
                report.gaps[:] = [g for g in report.gaps if not (g.resource_id == resource.id and g.code == "media_review_pending")]
                self.gap(report, resource, "image_visual_review_pending", "图片未识别到文字，图示或其他业务信息仍待视觉核验；不能据此认定为装饰")
            else:
                self.gap(report, resource, "ocr_" + ("unavailable" if result.status == "unavailable" else "failed"),
                         "本机图片文字识别不可用，图片内容尚未读取" if result.status == "unavailable" else "图片文字识别失败，图片内容尚未读取")
            # Preserve exact-hash manual/visual review receipts after OCR updates.
            self._apply_review(report, resource, review)

    def _source(self, report, budget):
        if article_url(report.source_url) and getattr(self.browser_reader,'prefer_direct',False):
            return self.browser_reader.read(report.source_url,budget)
        result, error = None, None
        try:
            result = self.fetcher.fetch(report.source_url, budget)
        except FetchError as caught:
            error = caught
        if article_url(report.source_url):
            inventory = selected_inventory(decode(result.content), result.url)[0] if result else None
            if not inventory or not inventory["body_found"] or not inventory["text"] or "captcha" in result.url.lower():
                # Network/security and aggregate-limit failures must not be
                # turned into a less constrained browser request.
                if error and error.code not in ("fetch_failed", "fetch_timeout", "http_failed", "content_decode_failed", "encoding_unsupported"):
                    raise error
                try:
                    result = self.browser_reader.read(report.source_url, budget)
                except FetchError as browser_error:
                    self.gap(report, None, browser_error.code, str(browser_error))
                    if result is None:
                        raise browser_error
        if result is None:
            raise error
        return result

    def run(self, report_id, *, initial_capture=None):
        report = self.get(report_id)
        if not report or report.status != "queued":
            return
        with self.lock:self.active.add(report_id)
        budget = Budget()
        image_jobs = []
        review = self._review(report.source_url)
        try:
            report.status = "running"
            with self.lock:
                self._save(report)
            result = initial_capture if initial_capture is not None else self._source(report, budget)
            html = decode(result.content)
            inventory, selector = selected_inventory(html, result.url)
            has_body = bool(selector and inventory["text"])
            if isinstance(result, BrowserCapture):
                report.notes.append("正文由项目隔离自动浏览器读取公开文章DOM；未导入个人登录或用户Cookie。资源继续由受限HTTP读取器检查，浏览器快照不代表图片或附件已核读。")
            if "captcha" in result.url.lower() or (not has_body and re.search(r"验证码|访问过于频繁|环境异常|complete.{0,15}captcha|请先登录", html[:30000], re.I)):
                report.body = Body(status="blocked", reason="来源要求验证码、登录或访问验证；未读取公告正文")
                self.gap(report, None, "access_challenge", report.body.reason)
            elif "html" not in result.content_type.lower():
                report.body = Body(status="failed", reason="来源不是可识别的HTML公告页面")
                self.gap(report, None, "body_unavailable", report.body.reason)
            else:
                text = inventory["text"][:MAX_TEXT]
                if not text or not selector:
                    report.body = Body(status="failed", selector=selector,
                                       acquisition_method=("automated_public_browser" if isinstance(result, BrowserCapture) else "bounded_http") if selector else None,
                                       reason="正文区域未提供可提取文字；保留图片供文字识别" if selector else "未识别公告正文区域；仍保留页面资源清单")
                    self.gap(report, None, "body_unavailable", report.body.reason)
                else:
                    report.body = Body(status="read", text=text, sha256=sha(text.encode()), selector=selector,
                                       acquisition_method="automated_public_browser" if isinstance(result, BrowserCapture) else "bounded_http",
                                       title=getattr(result, "title", None), author=getattr(result, "author", None),
                                       published_at=getattr(result, "published_at", None))
                    report.date_claims.extend(extract_dates(text, report.source_url, None, "body"))
                    if review and review.get("body_text_sha256") == report.body.sha256:
                        for item in review.get("date_claims", []):
                            if item.get("resource_id") is None and item.get("source_url") == report.source_url:
                                try:
                                    report.date_claims.append(DateClaim.model_validate(item))
                                except ValueError:
                                    pass
                    elif review and review.get("body_text_sha256"):
                        self.gap(report, None, "body_review_hash_changed", "正文内容哈希已改变，旧正文核读日期不再适用")
                    report.classification = classify_notice(report.body.title,text)
                    if review and review.get("classification") == "historical_report":
                        report.classification = "historical_report"
                    if len(inventory["text"]) > MAX_TEXT:
                        self.gap(report, None, "body_text_limit", "正文超过20万字符；后续文本未保留")
                self._inventory(report, inventory)
                for resource in report.resources[:]:
                    if resource.kind == "video":
                        self._exclude_video(report, resource)
                        continue
                    if resource.scope == "page" and resource.kind == "link":
                        resource.read_state = "discovered"
                        resource.read_scope = "正文范围外页面链接，仅登记，不计本次正文/附件核读缺口"
                        resource.gap = None
                        continue
                    if resource.read_state == "blocked":
                        continue
                    try:
                        safe_url(resource.url)
                        fetched = self.fetcher.fetch(resource.url, budget)
                        self._process(report, resource, fetched.content, fetched.content_type, budget, review, image_jobs=image_jobs)
                    except FetchError as error:
                        resource.read_state = "blocked" if error.code in ("url_blocked", "private_address", "request_limit", "byte_limit", "file_limit", "time_limit") else "failed"
                        self.gap(report, resource, error.code, str(error))
                    except Exception:
                        resource.read_state = "failed"
                        self.gap(report, resource, "resource_failed", "资源解析失败；其他资源继续检查")
            self._read_images(report, image_jobs, review)
            report.date_conflicts = conflicts(report.date_claims)
            report.coverage_status = "body_unavailable" if report.body.status != "read" else "needs_review" if report.gaps else "reviewed_scope"
            report.notes.extend(["检查仅覆盖本次发现与允许读取的资源；full_read_verified始终为false。", "本机后台任务并非可靠Worker；重启会标记未完成任务为interrupted。"])
            report.activity = activity_state("pending")
            with self.lock:
                self._save(report)
            try:
                report.activity = self.activity_generator.generate(report)
            except Exception:
                report.activity = activity_state("failed", "自动活动报告生成失败；已保留正文和读取结果。")
            report.status = "finished"
        except FetchError as error:
            report.status = "failed"
            report.body = Body(status="blocked" if error.code in ("url_blocked", "private_address") else "failed", reason=str(error))
            self.gap(report, None, error.code, str(error))
        except Exception:
            report.status = "failed"
            report.body = Body(status="failed", reason="导入失败，请稍后重新尝试")
            self.gap(report, None, "import_failed", report.body.reason)
        finally:
            if report.activity is None:
                report.activity = activity_state("unavailable", "正文或导入处理未成功，未生成自动活动报告。")
            with self.lock:
                try:
                    self._save(report)
                finally:
                    self.active.discard(report_id)

    @staticmethod
    def _exclude_video(report, resource):
        resource.read_state = "discovered"
        resource.read_scope = "视频不在本次核读范围，可前往原文查看"
        resource.gap = None
        note = "按用户要求，视频不在本次核读范围，仅登记，不获取、不播放；可前往原文查看。"
        if note not in report.notes:
            report.notes.append(note)

    def _inventory(self, report, inventory):
        inside = {(item.get("url"), item.get("kind", "link")) for item in inventory["media"] + inventory["links"]}
        seen = set()
        for item in inventory["media"] + inventory["links"] + inventory["page_media"] + inventory["page_links"]:
            url = item.get("url")
            tag = item.get("kind", "link")
            url = url or report.source_url + "#unresolved-media-" + str(len(report.resources))
            key = url.split("#")[0] if item.get("url") else url
            if key in seen or key == report.source_url:
                continue
            seen.add(key)
            if len(report.resources) >= MAX_RESOURCES:
                self.gap(report, None, "resource_limit", "资源超过100项清单限制，后续资源未处理")
                break
            kind = resource_kind(url, tag)
            scope = "body" if (item.get("url"), tag) in inside else "attachment" if kind in ("pdf", "zip", "rar", "doc", "xls", "docx", "xlsx", "txt", "ppt", "pptx") else "page"
            resource = ImportResource(id=resource_id(url), url=url, kind=kind, scope=scope)
            report.resources.append(resource)
            if not item.get("url") and kind != "video":
                resource.read_state = "blocked"
                self.gap(report, resource, "media_url_missing", "发现媒体标签但来源未提供可匿名读取的媒体网址；未观看视频")
