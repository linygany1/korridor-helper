"""Rune pictures, taken from the player's own game files (read-only) on first use.

The game keeps every rune icon as a 512x512 DXT5 texture named RUNE_<NAME> in sharedassets0.assets (pixels in the
.resS stream next to it). They are decoded with Pillow, shrunk and cached as PNG in data/rune_icons/ (game data:
extracted on each machine, never shipped). A rune is matched to its texture by its English item name
(Haste -> RUNE_HASTE, Holy Bash -> RUNE_HOLY-BASH, Lightning -> RUNE_LIGHTING).
"""
import difflib
import os
import re
import struct
import threading

import paths

DIR = os.path.join(paths.ROOT, 'data', 'rune_icons')
SIZE = 128                       # cached size; the overlay scales it down
DXT5 = 12                        # Unity TextureFormat
_lock = threading.Lock()
_textures = None                 # normalised name -> (stream path, offset, size, w, h)
_failed = False


def _norm(s):
    return re.sub(r'[^A-Z0-9]', '', (s or '').upper())


def _scan():
    """Texture2D objects named RUNE_* in sharedassets0.assets: where their pixels are."""
    import gamepath
    import unity_assets as UA
    d = os.path.join(gamepath.find(), 'KORRIDOR_Data')
    f = UA.SerializedFile(os.path.join(d, 'sharedassets0.assets'))
    out = {}
    for o in f.objects:
        if o['cid'] != 28:                       # Texture2D
            continue
        b = f.b[o['start']:o['start'] + o['size']]
        n = struct.unpack_from('<i', b, 0)[0]
        if not 5 < n < 64:
            continue
        name = b[4:4 + n].decode('utf-8', 'replace')
        if not name.startswith('RUNE_') or 'MASK' in name or 'SHAPE' in name:
            continue
        p = (4 + n + 3) // 4 * 4
        w, h = struct.unpack_from('<ii', b, p + 4)
        fmt = struct.unpack_from('<i', b, p + 20)[0]
        # m_StreamData at the end: offset (u64), size (u32), path (string)
        tail = b.rstrip(b'\0')
        k = tail.rfind(b'.resS')
        if fmt != DXT5 or k < 0:
            continue
        # the path's length prefix sits right before it: walk back to find a consistent one
        for ps in range(k - 1, max(0, k - 80), -1):
            plen = struct.unpack_from('<i', b, ps - 4)[0]
            if ps + plen == k + 5:
                off, size = struct.unpack_from('<QI', b, ps - 16)
                out[_norm(name[5:])] = (os.path.join(d, b[ps:ps + plen].decode()), off, size, w, h)
                break
    return out


def _texture_for(rune_id, item_name):
    """By the id first (rune_holyhammer -> RUNE_HOLY-HAMMER, rune_giant -> RUNE_GIANT), then by the English name
    (rune_reload is 'Haste' -> RUNE_HASTE), then the nearest spelling (rune_lightning -> RUNE_LIGHTING)."""
    keys = [_norm(rune_id[5:] if rune_id.startswith('rune_') else rune_id), _norm(item_name)]
    for k in keys:
        if k in _textures:
            return _textures[k]
    for k in keys:
        near = difflib.get_close_matches(k, list(_textures), n=1, cutoff=0.85)
        if near:
            return _textures[near[0]]
    return None


def icon_path(rune_id, item_name):
    """PNG of the rune (cached), or None when it cannot be found. Safe to call often."""
    global _textures, _failed
    path = os.path.join(DIR, rune_id + '.png')
    if os.path.exists(path):
        return path
    if _failed:
        return None
    with _lock:
        if os.path.exists(path):
            return path
        try:
            if _textures is None:
                _textures = _scan()
            t = _texture_for(rune_id, item_name)
            if not t:
                return None
            from PIL import Image
            src, off, size, w, h = t
            with open(src, 'rb') as fh:
                fh.seek(off)
                data = fh.read(size)
            im = Image.frombytes('RGBA', (w, h), data[:w * h], 'bcn', 3).transpose(Image.FLIP_TOP_BOTTOM)
            im = im.resize((SIZE, SIZE), Image.LANCZOS)
            os.makedirs(DIR, exist_ok=True)
            im.save(path)
            return path
        except Exception:
            _failed = True                        # no game files / unknown layout: names only
            return None
