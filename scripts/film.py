"""图或视频 → 成片。每句占一小节，换韵的地方换背景，字幕一行，押韵的字下面画一道线。"""
import json, re, shutil, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from common import *

try:
    import cv2
except ImportError:
    cv2 = None

FONTS = ["C:/Windows/Fonts/msyhbd.ttc", "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"]
ease = lambda x: (lambda q: q * q * q * (q * (q * 6 - 15) + 10))(min(1.0, max(0.0, x)))


def smooth_key(p, a, b, pick):
    return [p.stat().st_size, round(a, 3), round(b, 3), pick]


class Clip:
    """一段视频：先按要的尺寸拆成图，再按时刻取。"""
    def __init__(s, path, size, tmp):
        s.dir = tmp / path.stem
        if not s.dir.exists() or s.dir.stat().st_mtime < path.stat().st_mtime:
            shutil.rmtree(s.dir, ignore_errors=True)
            s.dir.mkdir(parents=True)
            ffmpeg("-i", path, "-vf", f"scale={size[0]}:{size[1]}:force_original_aspect_ratio=increase:flags=lanczos,crop={size[0]}:{size[1]}", "-q:v", "2", s.dir / "%05d.jpg")
        r = subprocess.run([shutil.which("ffprobe"), "-v", "error", "-select_streams", "v", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip().split("/")
        s.fps, s.n, s.last = float(r[0]) / float(r[1] if len(r) > 1 else 1), len(list(s.dir.glob("*.jpg"))), (None, None)
        s.len = s.n / s.fps

    def at(s, t):
        i = int(min(s.n - 1, max(0, t * s.fps + 1e-6)))
        if s.last[0] != i:
            s.last = (i, Image.open(s.dir / f"{i + 1:05d}.jpg").convert("RGB"))
        return s.last[1]


class Still:
    """一张图也能跟着唱走：前半句看全，后半句开口时推近说话的人，韵脚那一下再往前送一点。"""
    def __init__(s, path, size, line, focus, a, b):
        im = Image.open(path).convert("RGB")
        k = max(size[0] / im.width, size[1] / im.height) * 1.34
        s.im, s.size, s.len = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS), size, None
        s.arr = np.asarray(s.im)
        c = line["chars"]
        half = len(units(re.split(r"[，,。！!？?；;：:]", line["text"].strip("！!？?。"))[0]))
        s.a, s.b, s.end = a, b, c[-1]["t"]
        s.push = c[half]["t"] - .06 if half < len(c) else None
        s.f, s.hit = focus, line["kind"] == "rap"

    def at(s, t):
        z = 1.0 + .02 * min(1, max(0, (t - s.a) / (s.b - s.a)))                       # 一直有一点点推
        q = ease((t - s.push) / .5) if s.push else ease((t - s.a) / 1.6) * .5          # 后半句推近
        z += .2 * q
        if s.hit:                                                                      # 韵脚：再往前送一点，不弹回来
            z += .03 * ease((t - s.end + .1) / .36)
        w, h = s.size
        r = 1.34 / z
        cw, ch = w * r, h * r
        x = (s.im.width - cw) / 2 + (s.f[0] - .5) * s.im.width * .3 * q
        y = (s.im.height - ch) / 2 + (s.f[1] - .5) * s.im.height * .3 * q
        x, y = min(max(0, x), s.im.width - cw), min(max(0, y), s.im.height - ch)
        if cv2 is None:
            return s.im.transform((w, h), Image.AFFINE, (r, 0, x, 0, r, y), Image.BICUBIC)
        m = np.float32([[r, 0, x + (r - 1) / 2], [0, r, y + (r - 1) / 2]])                # 有 opencv 就用它，快好几倍
        return Image.fromarray(cv2.warpAffine(s.arr, m, (w, h), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE))


def warp(line, clip, W):
    """片子里角色自己说这句话的每个字，对到歌里那个字的时刻上，嘴就准了。"""
    j = W / "clip" / f"{line['no'] + 1:02d}.words.json"
    if not j.exists():
        return None
    from scipy.interpolate import PchipInterpolator
    ev = [(w.get("start_time", w.get("start"))) for w in json.loads(j.read_text(encoding="utf-8-sig"))["words"]]
    d, s = np.array([c["t"] for c in line["chars"]]), np.array(ev)
    if len(d) != len(s) or len(d) < 4:
        return None
    k = [0] + [i for i in range(2, len(d) - 2, 2)] + [len(d) - 1]
    X, Y = [d[0]], [s[0]]
    for i in k[1:]:
        if d[i] > X[-1] + .05 and s[i] > Y[-1] + .03:
            X.append(d[i])
            Y.append(s[i])
    if len(X) < 2:
        return None
    r = min(1.6, max(.6, (Y[-1] - Y[0]) / (X[-1] - X[0])))
    X, Y = [X[0] - .8] + X + [X[-1] + .8], [Y[0] - .8 * r] + Y + [Y[-1] + .8 * min(r, 1.2)]
    f = PchipInterpolator(X, Y)
    return lambda t: float(np.clip(f(np.clip(t, X[0], X[-1])), 0, clip.len - .02))


def sources(work, J):
    """每句用哪段画面。返回 [(文件, 编号, 从第几句开始)]；没有自己画面的句子接着用上一个镜头（只在「说着吵」里）。"""
    W, P = Path(work), []
    for i, l in enumerate(J["lines"]):
        n = f"{l['no'] + 1:02d}"
        c, p = W / "clip" / f"{n}.mp4", next((W / "pic" / f"{n}{e}" for e in (".png", ".jpg", ".webp") if (W / "pic" / f"{n}{e}").exists()), None)
        if c.exists() or p:
            P.append((c if c.exists() else p, n, i))
        elif P and J.get("mode") == "talk":
            P.append(P[-1])
        else:
            sys.exit(f"第 {n} 句没有画面：要 pic/{n}.png 或者 clip/{n}.mp4")
    return P


def cut_times(J):
    """每句从什么时候开始出画面。唱的那条路藏在换气里；说着吵的就在开口那一刻硬切。"""
    L, cut = J["lines"], [0.0]
    for a, b in zip(L, L[1:]):
        z, s = a["chars"][-1]["t"] + .18, b["chars"][0]["t"]
        cut.append(s - .05 if J.get("mode") == "talk" else max(z + .1, min(s - .06, (z + s) / 2 + .1)))
    return [(cut[i], cut[i + 1] if i + 1 < len(cut) else J["end"]) for i in range(len(L))]


def shots(P, span):
    """同一段画面连着几句的，合成一个镜头：{编号: (文件, 开始, 结束, 第一句)}"""
    S = {}
    for (p, n, i0), (a, b) in zip(P, span):
        S[n] = (p, S[n][1] if n in S else a, b, i0)
    return S


def timing(W, n, line, clip_len, a, b, talk, picks, lips):
    """成片里的时刻 → 这段片子里的时刻。picks（pick.json）写了就照它来。"""
    if n in picks:
        G = picks[n] if isinstance(picks[n][0], list) else [[*picks[n], b - a]]
        w = np.cumsum([0] + [g[2] for g in G]) * (b - a) / sum(g[2] for g in G)

        def f(t):
            t = min(max(t - a, 0), b - a)
            k = min(int(np.searchsorted(w, t, "right")) - 1, len(G) - 1)
            return min(clip_len - .02, G[k][0] + (G[k][1] - G[k][0]) * (t - w[k]) / (w[k + 1] - w[k]))
        return f
    if lips:
        return lips
    if talk:                                    # 尽量原速从头放；不够长才放慢，最慢 0.8 倍
        r = min(1.0, max(.8, (clip_len - .05) / (b - a)))
        return lambda t: min(clip_len - .02, max(0, (t - a) * r))
    return lambda t: min(clip_len - .02, max(0, (t - a + .2) * min(1.35, max(.8, (clip_len - .1) / (b - a + .4)))))


class Smooth:
    """rap.py smooth 补好的帧：一帧对一帧直接放。"""
    def __init__(s, d, size):
        s.dir, s.size, s.m = d, size, json.loads((d / "说明.json").read_text(encoding="utf-8"))
        s.last = (None, None)

    def at(s, q):
        i = min(s.m["n"] - 1, max(0, q - s.m["q0"]))
        if s.last[0] != i:
            im, (w, h) = Image.open(s.dir / f"{i:05d}.jpg").convert("RGB"), s.size
            k = max(w / im.width, h / im.height)
            if im.size != (w, h):
                im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
                x, y = (im.width - w) // 2, (im.height - h) // 2
                im = im.crop((x, y, x + w, y + h))
            s.last = (i, im)
        return s.last[1]


def film(work, height=1080, fps=30, out=None, font=None, jobs=3, part=None):
    W, J, D = Path(work), None, parse(work)
    if not (W / "timing.json").exists():
        sys.exit("还没有 timing.json，先运行 rap.py song")
    if not (W / "grid.json").is_file():
        sys.exit("还没有 grid.json，先运行 rap.py check 查词")
    if not (W / "song.wav").is_file():
        sys.exit("还没有 song.wav，先运行 rap.py song")
    if height < 20 or height % 2 or fps < 1 or jobs < 1:
        sys.exit("高度要填至少 20 的偶数，帧率和并行数要填正整数")
    J = json.loads((W / "timing.json").read_text(encoding="utf-8-sig"))
    G = {l["no"]: l for l in json.loads((W / "grid.json").read_text(encoding="utf-8-sig"))["lines"]}
    if any(l["bad"] for l in G.values()):
        sys.exit("查词还没通过，请修改 lyrics.md 后重新运行 rap.py check")
    signature = lambda lines: [(l["no"], l["role"], l["text"], l["kind"]) for l in lines]
    if not signature(D["lines"]) == signature(G.values()) == signature(J["lines"]):
        sys.exit("歌词、格子谱和逐字时间不一致，请依次重跑 rap.py check 和 rap.py song")
    size = (round(height * 16 / 9 / 2) * 2, height)
    tmp = W / "_帧"
    talk, L = J.get("mode") == "talk", J["lines"]
    rd = lambda f: json.loads((W / f).read_text(encoding="utf-8-sig")) if (W / f).exists() else {}
    foc, picks = rd("focus.json"), rd("pick.json")
    P, span, end = sources(W, J), cut_times(J), J["end"]
    H, own = shots(P, span), {}
    for n, (p, a, b, i0) in H.items():
        if p.suffix != ".mp4":
            own[n] = (Still(p, size, L[i0], foc.get(n, [.5, .45]), a, b), lambda t: t)
            continue
        sm = W / "smooth" / n
        if (sm / "说明.json").exists():
            s = Smooth(sm, size)
            if s.m["fps"] == fps and s.m["key"] == smooth_key(p, a, b, picks.get(n)):
                own[n] = (s, lambda t: round(t * fps))
                continue
            if part is None:
                print(f"· 第 {n} 句补过的帧和现在的时间或帧率对不上，先用原片。重跑 rap.py smooth --fps {fps}")
        s = Clip(p, size, tmp)
        if part is None and talk and n not in picks and s.len < (b - a) * .8 - .1:
            print(f"· 第 {n} 句的片子只有 {s.len:.1f} 秒，这个镜头要 {b - a:.1f} 秒，放慢到八成后面还会停住。重出长一点的，或者中间再加一个镜头")
        own[n] = (s, timing(W, n, L[i0], s.len, a, b, talk, picks, None if talk else warp(L[i0], s, W)))
    S, maps = [own[n][0] for _, n, _ in P], [own[n][1] for _, n, _ in P]
    fp = font or next((f for f in FONTS if Path(f).exists()), None) or sys.exit("找不到中文字体，加 --font <字体文件>")
    try:
        F = ImageFont.truetype(fp, round(height * .05))
    except OSError:
        sys.exit(f"无法打开中文字体 {fp}，请用 --font 指定有效的字体文件")
    fr = W / (out or f"成片_{height}p.mp4")
    vid = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    sub, TR = [_sub(l, G[l["no"]], F, size, talk) for l in L], 0 if talk else .42
    N = max(1, int(np.ceil(end * fps)))
    jobs = min(jobs, N)
    if part is None and jobs > 1:                       # 切成几段同时渲，再无损接起来
        cuts = [round(N * k / jobs) for k in range(jobs + 1)]
        tmpd = W / "_段"
        if tmpd.exists() and any(tmpd.iterdir()):
            sys.exit("作品目录的 _段 文件夹非空，请先改名保留，或加 --jobs 1 直接出片")
        tmpd.mkdir(exist_ok=True)
        ps = [subprocess.Popen([sys.executable, str(Path(__file__).parent / "rap.py"), "film", str(W), "--height", str(height), "--fps", str(fps), "--part", str(a), str(b), *(["--font", font] if font else [])]) for a, b in zip(cuts, cuts[1:])]
        if any([p.wait() for p in ps]):
            sys.exit("有一段没渲出来，看上面的报错")
        (tmpd / "表.txt").write_text("".join(f"file '{a:06d}.mp4'\n" for a in cuts[:-1]), encoding="utf-8")
        ffmpeg("-f", "concat", "-safe", 0, "-i", tmpd / "表.txt", "-i", W / "song.wav", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", fr)
        shutil.rmtree(tmpd)
        print(f"成片：{fr}（{end:.1f} 秒，{size[0]}×{size[1]}，{fps} 帧）")
        return 0
    lo, hi = part or (0, N)
    dst = W / "_段" / f"{lo:06d}.mp4" if part else fr
    ff = subprocess.Popen([shutil.which("ffmpeg"), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-", *([] if part else ["-i", str(W / "song.wav"), "-c:a", "aac", "-b:a", "256k", "-shortest"]), *vid, "-movflags", "+faststart", str(dst)], stdin=subprocess.PIPE)
    rap = [k for k in range(len(L)) if L[k]["kind"] == "rap"]
    paper = [G[L[k if k in rap else next((x for x in rap if x > k), rap[-1])]["no"]]["rhyme"] for k in range(len(L))]
    for q in range(lo, hi):
        t = q / fps
        i = max(k for k in range(len(L)) if span[k][0] <= t + TR / 2 or k == 0)
        im = S[i].at(maps[i](t))
        if TR and i and t < span[i][0] + TR / 2:
            e = ease((t - span[i][0] + TR / 2) / TR)
            old = S[i - 1].at(maps[i - 1](t))
            if paper[i] != paper[i - 1]:      # 换韵：新背景从上面放下来
                y = round(size[1] * e)
                im = _over(old, im, (0, y - size[1]), size, vert=True)
            else:                                                       # 同一个韵：往旁边推过去
                x = round(size[0] * e)
                c = Image.new("RGB", size)
                c.paste(old, (-x, 0))
                c.paste(im, (size[0] - x, 0))
                im = c
        im = im.copy()
        k = max((k for k in range(len(L)) if L[k]["chars"][0]["t"] - .12 <= t), default=None)
        if k is not None:
            stop = min(L[k]["chars"][-1]["t"] + .9, L[k + 1]["chars"][0]["t"] - (.05 if talk else .14) if k + 1 < len(L) else end)      # 换镜头时上一句的字要收掉，不挂到别人脸上
            a = min(ease((t - L[k]["chars"][0]["t"] + .12) / .16), ease((stop - t) / (.06 if talk else .12)))
            if a > 0:
                _draw(im, sub[k], L[k], t, a)
        ff.stdin.write(im.tobytes())
    ff.stdin.close()
    if ff.wait():
        sys.exit("ffmpeg 出片失败")
    if part:
        return 0
    print(f"\n成片：{fr}（{end:.1f} 秒，{size[0]}×{size[1]}，{fps} 帧）")
    return 0


def _over(old, new, at, size, vert):
    c = old.copy()
    y = at[1] + size[1]
    if 0 < y < size[1]:                                 # 纸的下沿投一道软影子
        h = min(int(size[1] * .05), size[1] - y)
        g = Image.fromarray(np.tile((np.linspace(70, 0, max(h, 1)) ** 1).astype(np.uint8)[:, None], (1, size[0])))
        c.paste(Image.new("RGB", (size[0], max(h, 1)), (40, 28, 18)), (0, y), g)
    c.paste(new, at)
    return c


def _sub(l, g, F, size, talk=False):
    """字幕一行，不带标点。唱到哪个字哪个字亮；押韵的字（前半句尾、后半句尾）变成金色。"""
    s = re.sub(r"[，,。！!？?、；;：:…]+", " ", l["text"]).strip()
    f = F
    w = f.getlength(s)
    if w > size[0] * .86:
        f = F.font_variant(size=int(F.size * size[0] * .86 / w))
        w = f.getlength(s)
    x0, C, j, prev = (size[0] - w) / 2, [], -1, ""
    ends = set() if l["kind"] != "rap" else {len(s) - 1} if talk else {m.end() - 1 for m in re.finditer(r"\S+", s)}
    for i, ch in enumerate(s):
        if ch == " ":
            prev = ch
            continue
        if not (re.match(r"[a-z]", ch) and re.match(r"[A-Za-z]", prev or " ")):
            j += 1
        prev = ch
        C.append(dict(c=ch, x=x0 + f.getlength(s[:i]), w=f.getlength(ch), t=l["chars"][min(j, len(l["chars"]) - 1)]["t"], r=i in ends))
    return dict(f=f, y=size[1] * .9, C=C, col=(255, 212, 108))


def _draw(im, s, l, t, a):
    W, H = im.size
    y0 = int(H * .8)
    b = Image.new("RGBA", (W, H - y0), (0, 0, 0, 0))
    d = ImageDraw.Draw(b)
    sw = max(2, H // 270)
    for q in s["C"]:
        k = ease((t - q["t"] + .05) / .1)
        pop = np.sin(min(1, max(0, (t - q["t"] + .05) / .3)) * np.pi) * (.016 if q["r"] else .006) * H      # 唱到的字往上轻轻一跳
        base = s["col"] if q["r"] and k > 0 else (255, 252, 244)
        col = tuple(int(150 + (v - 150) * k) for v in base)
        d.text((q["x"], s["y"] - y0 - pop), q["c"], font=s["f"], fill=col + (255,), anchor="ls", stroke_width=sw, stroke_fill=(38, 28, 20, 240))
        if q["r"] and k > 0:
            r = max(2, H // 260)
            yy = s["y"] - y0 + H * .014
            d.rounded_rectangle((q["x"], yy, q["x"] + max(r * 2, q["w"] * k), yy + r * 2), r, fill=s["col"] + (255,))
    if a < 1:
        b.putalpha(b.getchannel("A").point(lambda v: int(v * a)))
    im.paste(b, (0, y0), b)
