"""视频模型出的片子补到 60 帧，而且不一顿一顿。

二维画风的片子，文件写着 24 帧，多半是「一格画两帧」：一帧动、一帧不动。直接补到 60 帧就成了动一下停一下。
这里先挑出真正新画的帧，再按每张画出现的时刻补；真停住的地方照样停。东西一下子跳很远、补出来会化成一团雾的，
改成干脆地跳过去：四周没动就只换那一小块，四周也在大动就整格换（只换小块会把脸撕开）。

补帧用 RIFE（https://github.com/nihui/rife-ncnn-vulkan，MIT）：下载解压，在 ~/.rap-story-video/config.json 写
{"rife": "<rife-ncnn-vulkan 程序的完整路径>"}，或者运行时加 --rife <路径>。要有能跑 Vulkan 的显卡。
"""
import json, os, shutil, subprocess, sys
from pathlib import Path
import numpy as np
from common import *
from film import sources, cut_times, shots, timing, smooth_key, warp

Z = 20                                       # 两张画之间切 20 份，够细，60 帧才走得匀


def _probe(p):
    r = subprocess.run([shutil.which("ffprobe"), "-v", "error", "-select_streams", "v", "-show_entries", "stream=r_frame_rate,duration", "-of", "json", str(p)], capture_output=True, text=True)
    s = json.loads(r.stdout)["streams"][0]
    a, b = s["r_frame_rate"].split("/")
    return float(a) / float(b), float(s.get("duration") or 0)


def fresh(p, x0, x1):
    """第 x0–x1 帧里，哪些是真正新画的"""
    r = ffmpeg("-i", p, "-vf", f"select='between(n,{x0},{x1})',scale=640:360:flags=area,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-", capture_output=True)
    g = np.frombuffer(r.stdout, np.uint8).reshape(-1, 360, 640).astype(np.int16)
    d = np.r_[99, (np.abs(g[1:] - g[:-1]) > 10).mean((1, 2)) * 100]
    n = len(d)
    P = lambda i: d[i - 1] if i > 1 else (d[i + 1] if i + 1 < n else 0)
    X = lambda i: d[i + 1] if i + 1 < n else P(i)
    return [i for i in range(n) if i == 0 or d[i] > .02 and not (d[i] < 1.6 and d[i] < .3 * max(P(i), X(i))) and not d[i] < .5 * min(P(i), X(i))], n


def one(clip, T, out, rife, model):
    """clip 里 T 这些时刻的画面，存成 out/00000.jpg …。返回 (原来几帧, 真正新画几帧, 修掉化雾几帧)"""
    fps, dur = _probe(clip)
    x0, x1 = max(0, int(min(T) * fps) - 2), int(max(T) * fps) + 4
    keep, n = fresh(clip, x0, x1)
    hold = max(3, round(fps / 6))
    K = [(x0 + keep[0], keep[0])]
    for i in keep[1:]:
        if x0 + i - K[-1][0] > hold:         # 真的停住了：停到新画出现前两格再动
            K.append((x0 + i - 2, K[-1][1]))
        K.append((x0 + i, i))
    lo = max([j for j, k in enumerate(K) if k[0] / fps <= min(T) + 1e-6] or [0])
    hi = min([j for j, k in enumerate(K) if k[0] / fps >= max(T) - 1e-6] or [len(K) - 1])
    K = K[lo:hi + 1] if hi > lo else K[max(0, hi - 1):hi + 1]
    if len(K) < 2:
        K = K * 2
    w = out.parent / f"_{out.name}"
    shutil.rmtree(w, ignore_errors=True)
    for d in ("k", "i", "r"):
        (w / d).mkdir(parents=True)
    ffmpeg("-i", clip, "-vf", f"select='between(n,{x0},{x1})'", "-fps_mode", "passthrough", "-q:v", 1, "-qmin", 1, "-start_number", 0, w / "k" / "%05d.jpg")
    for j, (_, i) in enumerate(K):
        shutil.copyfile(w / "k" / f"{i:05d}.jpg", w / "i" / f"{j:05d}.jpg")
    r = subprocess.run([rife, "-i", str(w / "i"), "-o", str(w / "r"), "-m", str(model), "-n", str(len(K) * Z), "-f", "%05d.jpg"], capture_output=True, text=True, errors="replace")
    if r.returncode or not any((w / "r").iterdir()):
        sys.exit(f"补帧程序没跑起来：{r.stderr.strip()[-300:]}")
    kt, Q = [k[0] / fps for k in K], []
    for t in T:
        p = round(float(np.interp(t, kt, range(len(kt)))) * Z) / Z
        a = min(int(p), len(K) - 1)
        Q.append((a, min(a + 1, len(K) - 1), p - a))
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    fixed = _place(K, Q, w, out)
    shutil.rmtree(w)
    return n, len(keep), fixed


def _place(K, Q, w, out):
    src = lambda i: w / "r" / f"{min(len(K) * Z, round((Q[i][0] + Q[i][2]) * Z) + 1):05d}.jpg"
    try:
        import cv2
    except ImportError:
        for i in range(len(Q)):
            shutil.copyfile(src(i), out / f"{i:05d}.jpg")
        return -1
    rd = lambda p: cv2.imdecode(np.fromfile(str(p), np.uint8), 1)
    sm = lambda z: cv2.resize(z, (640, 360), interpolation=cv2.INTER_AREA).astype(np.float32)
    el = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
    j = fixed = 0
    while j < len(Q):
        a, b, _ = Q[j]
        e = j
        while e < len(Q) and Q[e][:2] == (a, b):
            e += 1
        F, un, pk, mode = [Q[i][2] for i in range(j, e)], np.zeros((360, 640), np.uint8), 0, ""
        if K[a][1] != K[b][1]:
            A, C = rd(w / "i" / f"{a:05d}.jpg"), rd(w / "i" / f"{b:05d}.jpg")
            a4, c4 = sm(A), sm(C)
            D = c4 - a4
            dd = (D * D).sum(2)
            S = [sm(rd(src(i))) for i in range(j, e)]
            for o, f in zip(S, F):           # 夹在前后两张之间、半透明的，就是雾
                if not .25 < f < .75:
                    continue
                t = ((o - a4) * D).sum(2) / np.maximum(dd, 1)
                r = np.sqrt(((o - a4 - t[..., None] * D) ** 2).sum(2))
                g = ((dd > 4900) & (t > .2) & (t < .8) & (r < .3 * np.sqrt(dd))).astype(np.float32)
                k, lab, st, _ = cv2.connectedComponentsWithStats((cv2.blur(g, (15, 15)) > .55).astype(np.uint8))
                m = np.isin(lab, [x for x in range(1, k) if st[x, 4] > 120]).astype(np.uint8)
                un |= m
                pk = max(pk, m.mean() * 100)
            if .35 <= pk <= 8:               # 太小的看不出来；太大的是打闪这类整屏变亮，渐变才对
                m0 = cv2.dilate(un, el(21))
                ring = cv2.dilate(m0, el(9)) > m0
                seam = max([float(np.abs(o - (a4 if f < .5 else c4)).mean(2)[ring].mean()) for o, f in zip(S, F) if .02 < f < .98] or [0])
                mode = "块" if seam < 11 else "整" if pk >= 1.2 else ""
        if mode == "块":
            m = cv2.resize(cv2.GaussianBlur(m0.astype(np.float32), (0, 0), 2.5), (A.shape[1], A.shape[0]))[..., None]
        for i, f in zip(range(j, e), F):
            d = out / f"{i:05d}.jpg"
            if mode == "块":
                cv2.imencode(".jpg", (rd(src(i)) * (1 - m) + (A if f < .5 else C) * m + .5).astype(np.uint8), [1, 97])[1].tofile(str(d))
            elif mode == "整":
                shutil.copyfile(w / "i" / f"{(a if f < .5 else b):05d}.jpg", d)
            else:
                shutil.copyfile(src(i), d)
            fixed += bool(mode)
        j = e
    return fixed


def smooth(work, fps=60, rife=None, only=None):
    W = Path(work)
    if not (W / "timing.json").exists():
        sys.exit("还没有 timing.json，先运行 rap.py song")
    J = json.loads((W / "timing.json").read_text(encoding="utf-8-sig"))
    exe = find_rife(rife)
    model = next((Path(exe).parent / m for m in ("rife-v4.6", "rife-v4") if (Path(exe).parent / m).is_dir()), None) or sys.exit("补帧程序旁边没有 rife-v4.6 模型文件夹，请把整个压缩包解压在一起")
    talk = J.get("mode") == "talk"
    picks = json.loads((W / "pick.json").read_text(encoding="utf-8-sig")) if (W / "pick.json").exists() else {}
    P, span = sources(W, J), cut_times(J)
    TR, todo = 0 if talk else .42, []
    for n, (p, a, b, i0) in shots(P, span).items():
        if p.suffix == ".mp4" and (not only or n in only):
            todo.append((n, p, a, b, i0))
    if not todo:
        sys.exit("没有要补的片子。片子放在 clip/01.mp4 这样的位置")
    for n, p, a, b, i0 in todo:
        d, key = W / "smooth" / n, smooth_key(p, a, b, picks.get(n))
        if (d / "说明.json").exists():
            m = json.loads((d / "说明.json").read_text(encoding="utf-8"))
            if m["key"] == key and m["fps"] == fps:
                print(f"  {n} 补过了")
                continue
        _, ln = _probe(p)
        clip = type("C", (), dict(len=ln))
        f = timing(W, n, J["lines"][i0], ln, a, b, talk, picks, None if talk else warp(J["lines"][i0], clip, W))
        q0, q1 = max(0, int((a - TR / 2) * fps) - 1), int((b + TR / 2) * fps) + 2
        T = [max(0.0, f(q / fps)) for q in range(q0, q1)]
        T = list(np.maximum.accumulate(T))
        tot, new, fix = one(p, T, d, exe, model)
        (d / "说明.json").write_text(json.dumps(dict(fps=fps, q0=q0, n=len(T), key=key), ensure_ascii=False), encoding="utf-8")
        print(f"  {n}  {tot} 帧里真正新画的 {new} 帧 → {len(T)} 帧" + (f"，修掉化雾 {fix} 帧" if fix >= 0 else "（装上 opencv-python 会把化成雾的帧也修掉）"), flush=True)
    print(f"\n补好了。出片时帧率要一样：rap.py film <作品目录> --fps {fps}")
    return 0
