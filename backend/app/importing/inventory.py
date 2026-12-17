"""Inventory a saved public notice; never infer full coverage from HTTP success."""
import argparse
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

class NoticeParser(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    def __init__(self, url, root_id=None, body_class=None, block_plugin=None):
        super().__init__(convert_charrefs=True)
        self.url, self.root_id, self.body_class = url, root_id, body_class
        self.block_plugin = block_plugin
        self.depth = 0
        self.stack = []
        self.active = None
        self.skipped = 0
        self.parts, self.media, self.links = [], [], []
        self.page_media, self.page_links = [], []
        self.tables = 0
        self.found = False
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in {"img", "video", "audio", "iframe", "embed", "object", "source", "track", "mp-video", "mp-common-video"}:
            source = a.get("data-src") or a.get("src") or a.get("data")
            self.page_media.append({"kind":tag,"url":urljoin(self.url,source) if source else None,"review_status":"unread"})
        if tag == "a" and a.get("href"):
            self.page_links.append({"url":urljoin(self.url,a["href"]),"review_status":"unread"})
        matches = a.get("data-block-plugin-id") == self.block_plugin if self.block_plugin else a.get("id") == self.root_id if self.root_id else self.body_class in a.get("class", "").split() if self.body_class else tag == "body"
        if matches and self.active is None:
            self.active, self.found = self.depth, True
        if self.active is not None:
            if tag in {"script", "style"}: self.skipped += 1
            if tag in {"p", "div", "section", "li", "tr", "br"}: self.parts.append("\n")
            if tag in {"td", "th"}: self.parts.append("\t")
            if tag == "table": self.tables += 1
            if tag in {"img", "video", "audio", "iframe", "embed", "object", "source", "track", "mp-video", "mp-common-video"}:
                source = a.get("data-src") or a.get("src") or a.get("data")
                self.media.append({"kind":tag,"url":urljoin(self.url, source) if source else None,"review_status":"unread"})
            if tag == "a" and a.get("href"):
                self.links.append({"url":urljoin(self.url,a["href"]),"review_status":"unread"})
        if tag not in self.VOID:
            self.stack.append(tag)
            self.depth = len(self.stack)
    def handle_endtag(self, tag):
        if tag in self.VOID or tag not in self.stack: return
        index = len(self.stack)-1-self.stack[::-1].index(tag)
        self.stack = self.stack[:index]
        self.depth = len(self.stack)
        if tag in {"script", "style"} and self.skipped: self.skipped -= 1
        if self.active is not None and self.depth <= self.active: self.active = None
    def handle_data(self, data):
        if self.active is not None and not self.skipped: self.parts.append(data)

def inspect(html, url, root_id=None, body_class=None, block_plugin=None):
    parser = NoticeParser(url,root_id,body_class,block_plugin)
    parser.feed(html)
    text = "\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip())
    return {"source_url":url,"body_found":parser.found,"text":text,"tables":parser.tables,"media":parser.media,"links":parser.links,
            "page_media":parser.page_media,"page_links":parser.page_links,
            "coverage_status":"needs_review" if parser.found and text else "body_unavailable",
            "semantic_review":"pending","full_read_verified":False}

if __name__ == "__main__":
    p=argparse.ArgumentParser();p.add_argument("html",type=Path);p.add_argument("url");p.add_argument("--root-id");p.add_argument("--body-class");p.add_argument("--block-plugin");p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    report=inspect(args.html.read_text(encoding="utf-8-sig"),args.url,args.root_id,args.body_class,args.block_plugin)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
