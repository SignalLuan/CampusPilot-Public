"""Metadata from explicit article headers and dated rows on configured websites."""
import hashlib
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urlsplit


class DatedRows(HTMLParser):
    VOID = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}

    def __init__(self, source, canonical_article):
        super().__init__(convert_charrefs=True)
        self.source, self.canonical_article = source, canonical_article
        self.stack, self.rows, self.fields = [], [], []
        self.values = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag not in self.VOID:
            self.stack.append(tag)
        if tag == 'li':
            self.rows.append({'depth': len(self.stack), 'urls': set(), 'dates': []})
        if not self.rows:
            return
        if tag == 'span' and 'time' in attrs.get('class', '').split():
            self.fields.append({'depth': len(self.stack), 'row': self.rows[-1], 'parts': []})
        if tag == 'a':
            try:
                url = self.canonical_article(attrs.get('href'), self.source)
                if urlsplit(url).hostname == self.source.host:
                    self.rows[-1]['urls'].add(url)
            except (ValueError, TypeError):
                pass

    def handle_data(self, text):
        for field in self.fields:
            field['parts'].append(text)

    def handle_endtag(self, tag):
        if tag not in self.stack:
            return
        index = len(self.stack)-1-self.stack[::-1].index(tag)
        self.stack = self.stack[:index]
        while self.fields and self.fields[-1]['depth'] > len(self.stack):
            field = self.fields.pop()
            field['row']['dates'].append(''.join(field['parts']).strip())
        while self.rows and self.rows[-1]['depth'] > len(self.stack):
            row = self.rows.pop()
            if len(row['urls']) != 1 or not row['dates']:
                continue
            url, = row['urls']
            values = self.values.setdefault(url, set())
            for text in row['dates']:
                try:
                    parsed = date.fromisoformat(text)
                    values.add(text if parsed.isoformat() == text else None)
                except ValueError:
                    values.add(None)


def listing_publications(html, source, canonical_article):
    # This template has no publication date on detail pages. Its .time belongs
    # to the same <li> as the article link; never borrow adjacent rows' dates.
    if source.host != 'sece.sysu.edu.cn':
        return {}
    parser = DatedRows(source, canonical_article)
    parser.feed(html)
    digest = hashlib.sha256(html.encode('utf-8')).hexdigest()
    return {url: {'published_date': next(iter(values)), 'date_text': next(iter(values)),
                  'source_url': source.list_url, 'article_url': url, 'listing_sha256': digest}
            for url, values in parser.values.items() if len(values) == 1 and None not in values}
