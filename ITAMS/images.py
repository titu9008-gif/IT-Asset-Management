"""Validate and normalise uploaded photos."""
import io

from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PHOTOS_PER_REPORT = 8
MAX_SIDE = 1600
ALLOWED_FORMATS = {'JPEG', 'PNG', 'WEBP', 'GIF'}


class PhotoError(ValueError):
    pass


def process_photo(uploaded):
    """Return JPEG bytes (max 1600px, EXIF orientation applied, metadata such as GPS stripped).
    Raises PhotoError with a user-readable message when the file is not an acceptable image."""
    name = getattr(uploaded, 'name', 'file')
    if uploaded.size > MAX_UPLOAD_BYTES:
        raise PhotoError(f'{name}: larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.')
    try:
        img = Image.open(uploaded)
        if img.format not in ALLOWED_FORMATS:
            raise PhotoError(f'{name}: only JPG, PNG, WEBP or GIF pictures are accepted.')
        img.load()
    except PhotoError:
        raise
    except Exception:  # corrupt files, decompression bombs, non-images
        raise PhotoError(f'{name}: this is not a readable picture.')
    img = ImageOps.exif_transpose(img)
    if img.mode in ('RGBA', 'LA', 'P'):
        img = img.convert('RGBA')
        bg = Image.new('RGB', img.size, (255, 255, 255))
        bg.paste(img, mask=img.getchannel('A'))
        img = bg
    else:
        img = img.convert('RGB')
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=82, optimize=True)
    return out.getvalue()
