"""Validated private image bytes. Call storage mutations inside BEGIN IMMEDIATE."""
import base64
import binascii
import hashlib
import io
import json
import re
import uuid
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

IMAGE_BYTES=4*1024*1024
IMAGE_PIXELS=24_000_000
ACCOUNT_STORAGE_BYTES=100*1024*1024
GLOBAL_STORAGE_BYTES=512*1024*1024
MESSAGE_BODY_BYTES=18*1024*1024
DEFAULT_QUESTION='请帮我分析这些图片。'
FORMATS={'JPEG':'image/jpeg','PNG':'image/png','WEBP':'image/webp'}


class ImageError(ValueError):
    def __init__(self,code,status=422):
        self.code,self.status=code,status
        super().__init__(code)


def normalize(items):
    if items is None:return [],'[]'
    if not isinstance(items,list) or len(items)>3:raise ImageError('invalid_images')
    normalized=[];signature=[]
    for item in items:
        if not isinstance(item,dict) or set(item)!={'name','data_url'}:raise ImageError('invalid_images')
        name,url=item['name'],item['data_url']
        if not isinstance(name,str) or not name.strip() or len(name)>200 or any(ord(c)<32 for c in name):raise ImageError('invalid_image_name')
        if not isinstance(url,str):raise ImageError('invalid_image_data')
        match=re.fullmatch(r'data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/]*={0,2})',url)
        if match is None:raise ImageError('invalid_image_data')
        if len(match[2])>4*((IMAGE_BYTES+2)//3):raise ImageError('image_too_large',413)
        try:data=base64.b64decode(match[2],validate=True)
        except (ValueError,binascii.Error):raise ImageError('invalid_image_data') from None
        if len(data)>IMAGE_BYTES:raise ImageError('image_too_large',413)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error',Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as probe:
                    content_type=FORMATS.get(probe.format)
                    if content_type!=match[1]:raise ImageError('invalid_image_type')
                    if probe.width*probe.height>IMAGE_PIXELS:raise ImageError('image_dimensions_too_large',413)
                    if getattr(probe,'is_animated',False) or getattr(probe,'n_frames',1)!=1:raise ImageError('animated_image_not_supported')
                    probe.verify()
                with Image.open(io.BytesIO(data)) as decoded:
                    decoded.load();oriented=ImageOps.exif_transpose(decoded)
                    # Fresh pixel buffers strip EXIF, XMP, ICC and text metadata.
                    mode='RGBA' if 'A' in oriented.getbands() or 'transparency' in oriented.info else 'RGB'
                    converted=oriented.convert(mode);clean=Image.new(mode,converted.size);clean.paste(converted)
                    output=io.BytesIO();format={v:k for k,v in FORMATS.items()}[content_type]
                    clean.save(output,format=format,**({'quality':90} if format in ('JPEG','WEBP') else {}))
                    result=output.getvalue()
                    if len(result)>IMAGE_BYTES:raise ImageError('normalized_image_too_large',413)
                    normalized.append(dict(name=name,content_type=content_type,width=clean.width,height=clean.height,byte_size=len(result),data=result))
        except ImageError:raise
        except (UnidentifiedImageError,OSError,ValueError,SyntaxError,Image.DecompressionBombError,Image.DecompressionBombWarning):
            raise ImageError('invalid_image_data') from None
        signature.append(dict(name=name,sha256=hashlib.sha256(data).hexdigest()))
    return normalized,json.dumps(signature,sort_keys=True,separators=(',',':'))


def install(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS assistant_images(
        id TEXT PRIMARY KEY,turn_id TEXT NOT NULL REFERENCES assistant_turns(id) ON DELETE CASCADE,
        position INTEGER NOT NULL,name TEXT NOT NULL,content_type TEXT NOT NULL,
        width INTEGER NOT NULL,height INTEGER NOT NULL,byte_size INTEGER NOT NULL,data BLOB NOT NULL,
        UNIQUE(turn_id,position));
        CREATE INDEX IF NOT EXISTS assistant_images_turn ON assistant_images(turn_id);''')


def store(db,owner,turn_id,items):
    added=sum(item['byte_size'] for item in items)
    if not added:return
    account=db.execute('SELECT coalesce(sum(i.byte_size),0) FROM assistant_images i JOIN assistant_turns t ON t.id=i.turn_id JOIN assistant_conversations c ON c.id=t.conversation_id WHERE c.owner_id=?',(owner,)).fetchone()[0]
    total=db.execute('SELECT coalesce(sum(byte_size),0) FROM assistant_images').fetchone()[0]
    if account+added>ACCOUNT_STORAGE_BYTES:raise ImageError('account_image_storage_limit',413)
    if total+added>GLOBAL_STORAGE_BYTES:raise ImageError('global_image_storage_limit',413)
    for position,item in enumerate(items):
        db.execute('INSERT INTO assistant_images(id,turn_id,position,name,content_type,width,height,byte_size,data) VALUES(?,?,?,?,?,?,?,?,?)',
            (uuid.uuid4().hex,turn_id,position,item['name'],item['content_type'],item['width'],item['height'],item['byte_size'],item['data']))


def metadata(db,turn):
    return [dict(id=row['id'],name=row['name'],content_type=row['content_type'],width=row['width'],height=row['height'],byte_size=row['byte_size'],
        href=f"/api/assistant/conversations/{turn['conversation_id']}/images/{row['id']}")
        for row in db.execute('SELECT id,name,content_type,width,height,byte_size FROM assistant_images WHERE turn_id=? ORDER BY position',(turn['id'],))]


def context(db,turn_id,*,limit=3):
    if type(limit) is not int or not 0<=limit<=3:raise ValueError('invalid_image_context_limit')
    if not limit:return []
    return [dict(name=row['name'],content_type=row['content_type'],width=row['width'],height=row['height'],byte_size=row['byte_size'],
        data_url=f"data:{row['content_type']};base64,"+base64.b64encode(row['data']).decode('ascii'))
        for row in db.execute('SELECT * FROM assistant_images WHERE turn_id=? ORDER BY position LIMIT ?',(turn_id,limit))]
