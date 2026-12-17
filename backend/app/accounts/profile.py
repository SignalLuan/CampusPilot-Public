"""Account display identity; uploaded avatars never become public media."""
import base64
import binascii
import re
import warnings
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError


class InvalidProfile(ValueError):
    pass


def display_name(value):
    if not isinstance(value, str) or re.search(r'[\x00-\x1f\x7f]', value):
        raise InvalidProfile()
    value = value.strip()
    if not 1 <= len(value) <= 24:
        raise InvalidProfile()
    return value


def avatar_png(value):
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 360000:
        raise InvalidProfile()
    match = re.fullmatch(r'data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)', value)
    if not match:
        raise InvalidProfile()
    try:
        raw = base64.b64decode(match[2], validate=True)
        if not raw or len(raw) > 262144:
            raise InvalidProfile()
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as image:
                if image.format != {'png': 'PNG', 'jpeg': 'JPEG', 'webp': 'WEBP'}[match[1]] or image.width*image.height > 24000000 or getattr(image, 'n_frames', 1) != 1:
                    raise InvalidProfile()
                image = ImageOps.fit(ImageOps.exif_transpose(image).convert('RGBA'), (256, 256), method=Image.Resampling.LANCZOS)
                clean = Image.new('RGB', (256, 256), 'white')
                clean.paste(image, mask=image.getchannel('A'))
                out = BytesIO()
                clean.save(out, format='PNG')
                return out.getvalue()
    except (ValueError, OSError, binascii.Error, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise InvalidProfile() from None
