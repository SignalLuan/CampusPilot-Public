"""Prepare immutable, reproducible public text inputs; does not fetch or call models."""
import argparse
import hashlib
import json
import re
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

class HeadingParser(HTMLParser):
    def __init__(self, *, heading_class=None, publication_class=None, publication_exclude_class=None):
        super().__init__(convert_charrefs=True)
        self.in_heading=False
        self.headings=[]
        self.current=[]
        self.visible=[]
        self.skip=0
        self.heading_class, self.publication_class = heading_class, publication_class
        self.publication_exclude_class = publication_exclude_class
        self.stack=[]
    def handle_starttag(self,tag,attrs):
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:
            self.stack.append((tag, dict(attrs).get('class','').split()))
        if tag in {'script','style'}:self.skip+=1
        if tag=='h1' and (not self.heading_class or any(self.heading_class in classes for _, classes in self.stack)):
            self.in_heading=True;self.current=[]
    def handle_endtag(self,tag):
        if tag in {'script','style'} and self.skip:self.skip-=1
        if tag=='h1' and self.in_heading:
            self.headings.append(' '.join(''.join(self.current).split()));self.in_heading=False
        for index in range(len(self.stack)-1,-1,-1):
            if self.stack[index][0]==tag:
                self.stack=self.stack[:index]
                break
    def handle_data(self,text):
        if self.skip:return
        excluded = self.publication_exclude_class and any(self.publication_exclude_class in classes for _, classes in self.stack)
        if not excluded and (not self.publication_class or any(self.publication_class in classes for _, classes in self.stack)):
            self.visible.append(text)
        if self.in_heading:self.current.append(text)

def prepare(html,body,url,*,heading_class=None,publication_class=None,publication_exclude_class=None):
    parsed=urlsplit(url)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('A credential-free public HTTPS source URL is required')
    parser=HeadingParser(heading_class=heading_class,publication_class=publication_class,
                         publication_exclude_class=publication_exclude_class);parser.feed(html)
    titles=list(dict.fromkeys(t for t in parser.headings if t))
    title=titles[0] if len(titles)==1 else None
    dates=set()
    for m in re.finditer(r'(?:发布日期|发布时间|发布于)\s*[:：]?\s*(\d{4})[年/.-](\d{1,2})[月/.-](\d{1,2})', ''.join(parser.visible)):
        try:dates.add(date(*map(int,m.groups())).isoformat())
        except ValueError:pass
    published=next(iter(dates)) if len(dates)==1 else None
    normalized=body.replace('\r\n','\n').replace('\r','\n')
    header=f'原始标题：{title}\n' if title else '原始标题未读取，禁止补写成原文标题。\n'
    if published:header+=f'发布日期：{published}\n'
    text=header+'原始来源：'+url+'\n\n'+normalized
    return {'text':text,'metadata':{'source_url':url,'original_title':title,'published_date':published,
        'annotation_method':'ai_assisted_public_source_preparation','human_review_status':'pending',
        'normalized_html_sha256':hashlib.sha256(html.encode('utf-8')).hexdigest(),
        'coverage':'See explicit reading scope in source.txt; linked content is not implicitly read.'}}

def save(result,target):
    target=Path(target)
    target.mkdir(parents=False,exist_ok=False)
    raw=result['text'].encode('utf-8')
    (target/'source.txt').write_bytes(raw)
    result['metadata']['input_text_sha256']=hashlib.sha256((target/'source.txt').read_bytes()).hexdigest()
    (target/'source_metadata.json').write_bytes(json.dumps(result['metadata'],ensure_ascii=False,indent=2).encode('utf-8'))

if __name__=='__main__':
    cli=argparse.ArgumentParser();cli.add_argument('--html',type=Path,required=True);cli.add_argument('--body',type=Path,required=True);cli.add_argument('--url',required=True);cli.add_argument('--output',type=Path,required=True)
    args=cli.parse_args()
    project=Path(__file__).resolve().parents[1];samples=(project/'data/samples').resolve()
    if args.output.resolve().parent!=samples:raise ValueError('Output must be a new direct child of project data/samples')
    result=prepare(args.html.read_text(encoding='utf-8-sig'),args.body.read_text(encoding='utf-8-sig'),args.url)
    result['metadata']['raw_sha256']=hashlib.sha256(args.html.read_bytes()).hexdigest()
    save(result,args.output)
