"""屏幕捕获模块：优先 mss，回退 Pillow ImageGrab。"""

import base64
import io
from typing import Tuple

from PIL import Image

try:
    import mss
    _HAS_MSS = True
except Exception:
    _HAS_MSS = False


def capture_screen(quality: int = 45, max_width: int = 1280) -> Tuple[str, int, int, int, int]:
    """返回 (base64 JPEG, 传输宽, 传输高, 原始宽, 原始高)"""
    if _HAS_MSS:
        with mss.mss() as sct:
            raw = sct.grab(sct.monitors[1])
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    else:
        from PIL import ImageGrab
        img = ImageGrab.grab()

    orig_w, orig_h = img.size
    disp_w, disp_h = orig_w, orig_h
    if orig_w > max_width:
        ratio = max_width / orig_w
        disp_w, disp_h = max_width, int(orig_h * ratio)
        img = img.resize((disp_w, disp_h), Image.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii"), disp_w, disp_h, orig_w, orig_h
