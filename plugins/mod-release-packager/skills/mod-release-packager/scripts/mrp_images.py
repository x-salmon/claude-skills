"""Read PNG and JPEG dimensions from file headers. Standard library only."""
import struct

PNG_SIG = b"\x89PNG\r\n\x1a\n"
_SOF = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def image_info(path):
    """Return (format, width, height) or None when the file is not a readable PNG/JPEG."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(32)
            if head.startswith(PNG_SIG):
                return _png(head)
            if head[:2] == b"\xff\xd8":
                fh.seek(0)
                return _jpeg(fh)
    except OSError:
        return None
    return None


def image_info_bytes(data):
    if data.startswith(PNG_SIG):
        return _png(data[:32])
    if data[:2] == b"\xff\xd8":
        import io
        return _jpeg(io.BytesIO(data))
    return None


def _png(head):
    if len(head) < 24 or head[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", head[16:24])
    return ("png", w, h)


def _jpeg(fh):
    fh.read(2)
    while True:
        b = fh.read(1)
        if not b:
            return None
        if b != b"\xff":
            continue
        marker = fh.read(1)
        while marker == b"\xff":
            marker = fh.read(1)
        if not marker:
            return None
        m = marker[0]
        if m in (0x00, 0x01) or 0xD0 <= m <= 0xD9:
            continue
        seg = fh.read(2)
        if len(seg) < 2:
            return None
        length = struct.unpack(">H", seg)[0]
        if m in _SOF:
            body = fh.read(5)
            if len(body) < 5:
                return None
            _, h, w = struct.unpack(">BHH", body)
            return ("jpeg", w, h)
        fh.seek(length - 2, 1)
