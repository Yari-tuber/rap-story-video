"""成片每秒一帧铺成一张图。自动检查查不出来的（字挂错人、画面重复、人变脸），这样一眼就看见。"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from common import *


def look(work, video=None, cols=8, w=360):
    W = Path(work)
    v = Path(video) if video else max((p for p in W.glob("成片*.mp4")), key=lambda p: p.stat().st_mtime, default=None)
    if not v or not v.exists():
        sys.exit("没找到成片，先运行 rap.py film")
    h = w * 9 // 16
    r = ffmpeg("-i", v, "-vf", f"fps=1,scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-", capture_output=True).stdout
    F = np.frombuffer(r, np.uint8).reshape(-1, h, w, 3)
    im = Image.new("RGB", (cols * w, -(-len(F) // cols) * (h + 2)))
    d = ImageDraw.Draw(im)
    for i, f in enumerate(F):
        x, y = i % cols * w, i // cols * (h + 2)
        im.paste(Image.fromarray(f), (x, y))
        d.text((x + 5, y + 4), f"{i}s", fill=(255, 70, 70))
    out = W / "看片.jpg"
    im.save(out, quality=86)
    print(f"{v.name}，{len(F)} 秒 → {out}\n一格一格看：字幕是不是说话那个人的，人有没有变脸，有没有两个镜头长得一样，最后一格收没收干净")
    return 0
