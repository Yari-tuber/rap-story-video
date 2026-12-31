"""把每个人单独唱的几首，按小节拼到配乐上。每句最后一个字压到第 13 格。出 song.wav 和 timing.json。"""
import json, os, re, subprocess, sys
from difflib import SequenceMatcher
from pathlib import Path
import numpy as np
from common import *


def split(work, name):
    """人声和鼓分开（用 demucs）。没装就直接用原声。"""
    W = Path(work)
    src = next((W / "voice" / f"{name}{e}" for e in (".mp3", ".wav", ".m4a", ".flac") if (W / "voice" / f"{name}{e}").exists()), None)
    if not src:
        return None, None, None
    out = W / "voice" / "分轨" / "htdemucs" / name
    if not (out / "vocals.wav").exists() or (out / "vocals.wav").stat().st_mtime < src.stat().st_mtime:
        py = cfg("demucs_python") or cfg("python") or sys.executable
        for dev in ([], ["-d", "cpu"]):                  # 显卡被占满就换 CPU 再来一次
            r = subprocess.run([py, "-m", "demucs", "-n", "htdemucs", *dev, "-o", str(W / "voice" / "分轨"), str(src)], capture_output=True, text=True, encoding="utf-8", errors="replace")
            if not r.returncode:
                break
        if r.returncode:
            print(f"  · {name}：没分出人声（没装 demucs？），直接用原声，底下的鼓会混进来")
            return src, src, src
    return src, out / "vocals.wav", out / "drums.wav"


def words(work, name, vocal, text, folder="voice"):
    """每个字第几秒开始。先用现成的 voice/<名>.words.json 或 .srt，没有就用对齐模型。"""
    W = Path(work) / folder
    j = W / f"{name}.words.json"
    if not j.exists() and not (W / f"{name}.srt").exists():
        py = cfg("python") or sys.executable
        tx = W / f"{name}.sung.txt"
        tx.write_text(text, encoding="utf-8")
        r = subprocess.run([py, str(Path(__file__).parent / "align.py"), "--audio", str(vocal), "--text", str(tx), "--out", str(j)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            sys.exit(f"{name}：没有逐字时间。两个办法任选：\n  1. 用剪映或别的工具识别这首歌，导出字幕存成 {folder}/{name}.srt\n  2. 装对齐模型：python -m pip install torch transformers（第一次用会下 1.8 GB）\n对齐程序说：{r.stderr.strip()[-300:]}")
    ev = []
    if j.exists():
        data = json.loads(j.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not isinstance(data.get("words"), list):
            sys.exit(f"{j} 需要包含 words 数组，请检查逐字时间格式")
        for i, w in enumerate(data["words"], 1):
            if not isinstance(w, dict) or not isinstance(w.get("text"), str):
                sys.exit(f"{j} 第 {i} 项缺少文字 text")
            u = units(w["text"])
            a, b = w.get("start_time", w.get("start")), w.get("end_time", w.get("end"))
            if not all(isinstance(t, (int, float)) and np.isfinite(t) for t in (a, b)) or not 0 <= a <= b:
                sys.exit(f"{j} 第 {i} 项请填写有效的 start_time 和 end_time（秒）")
            ev += [(q, a + (b - a) * i / len(u)) for i, q in enumerate(u)]
    else:
        for b in re.split(r"\n\s*\n", (W / f"{name}.srt").read_text(encoding="utf-8-sig").strip()):
            m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)\s*\n([\s\S]+)", b)
            if m:
                g = m.groups()
                a, z = (int(g[k]) * 3600 + int(g[k + 1]) * 60 + int(g[k + 2]) + int(g[k + 3]) / 1000 for k in (0, 4))
                u = units(g[8])
                ev += [(q, a + (z - a) * i / max(1, len(u))) for i, q in enumerate(u)]
    if not ev:
        sys.exit(f"{name}：时间文件里没有可用的字，请检查 words 数组或 SRT 时间轴")
    want = units(text)
    T = [None] * len(want)
    for a, b, m in SequenceMatcher(None, want, [q for q, _ in ev], autojunk=False).get_matching_blocks():
        for i in range(m):
            T[a + i] = ev[b + i][1]
    lost = sum(t is None for t in T)
    ok = [i for i, t in enumerate(T) if t is not None]
    if len(ok) < len(T) * .6:
        sys.exit(f"{name}：唱的和歌词对不上（{len(T)} 个字只对上 {len(ok)} 个）。换一条再来，或者看看是不是唱漏了")
    return list(np.interp(range(len(T)), ok, [T[i] for i in ok])), lost, [want[i] for i, t in enumerate(T) if t is None]


def tempo(drum, bpm):
    """从鼓声里量真实速度和第一声军鼓在哪。"""
    from scipy.signal import stft
    x = load_audio(drum)
    H = 240
    f, t, Z = stft(x, SR, nperseg=1024, noverlap=1024 - H, boundary=None, padded=False)
    M = np.log1p(200 * np.abs(Z))
    fl = lambda a, b: np.maximum(0, np.diff(M[(f >= a) & (f < b)], axis=1, prepend=M[(f >= a) & (f < b)][:, :1])).mean(0)
    K, S = fl(30, 110), fl(1500, 7000)
    e = K / (K.std() + 1e-9) + S / (S.std() + 1e-9)
    e = np.convolve(e, np.ones(3) / 3, "same")
    best = (-1, bpm, 0)
    for b in np.arange(bpm * .97, bpm * 1.03, .02):
        p = 60 / b
        ph = np.arange(48) / 48 * p
        k = np.arange(int((t[-1] - p) / p))
        i = ((ph[:, None] + k * p - t[0]) * SR / H).round().astype(int).clip(0, len(e) - 1)
        s = e[i].mean(1)
        j = int(s.argmax())
        if s[j] > best[0]:
            best = (s[j], b, ph[j])
    _, b, ph = best
    p = 60 / b
    q = np.round((t - ph) / p).astype(int)
    nearby = np.abs((t - ph) / p - q) < .08
    sn = [np.mean(S[nearby & (q % 2 == k)]) for k in (0, 1)]
    return float(b), float(ph + (p if sn[1] > sn[0] else 0))      # 速度，第一声军鼓


def whole(work):
    """整首一次出的歌：不剪不拼，只量每个字的时刻。"""
    W, D = Path(work), parse(work)
    BAR = 240 / D["bpm"]
    sub = json.loads((W / "read.json").read_text(encoding="utf-8-sig")) if (W / "read.json").exists() else {}
    src = W / "voice" / "whole.mp3"
    if any((W / "voice" / f"whole.{ext}").is_file() for ext in ("words.json", "srt")):
        vo = dr = src  # 已有时间，直接量整首节拍，无需启动分轨模型
    else:
        src, vo, dr = split(W, "whole")
    T, lost, lw = words(W, "whole", vo, "\n".join(_sub(l["text"], sub) for l in D["lines"]))
    b, _ = tempo(dr, D["bpm"])
    out, p, ends = [], 0, []
    for l in D["lines"]:
        n = len(units(l["text"]))
        out.append(dict(no=l["no"], role=l["role"], kind=l["kind"], text=l["text"], bar=l["bar"], chars=[dict(c=c, t=round(float(q), 3)) for c, q in zip(units(l["text"]), T[p:p + n])], slot=None))
        if l["kind"] == "rap":
            ends.append((l["no"], T[p + n - 1] - l["bar"] * 240 / b))
        p += n
    m = float(np.median([e for _, e in ends]))
    print(f"  {b:.2f} 拍" + (f"，{lost} 个字没对上：{''.join(lw)}" if lost else "，每个字都对上了"))
    for no, e in ends:
        d = (e - m) / (BAR / 16)
        print(f"  第 {no + 1} 句 韵脚{'准' if abs(d) < 1 else '早' if d < 0 else '晚'}{'' if abs(d) < 1 else f' {abs(d):.1f} 格'}  {D['lines'][no]['role']}：{D['lines'][no]['text']}")
    end = float(len(load_audio(src)) / SR)
    ffmpeg("-i", src, "-af", "loudnorm=I=-14:TP=-1.5:LRA=20,aresample=48000", W / "song.wav")
    json.dump(dict(bpm=b, bar=240 / b, start=0, stop=round(D["bars"] * 240 / b, 3), end=round(end, 3), lines=out), open(W / "timing.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\n好了：{W / 'song.wav'}（{end:.1f} 秒）。从头听一遍：两个人的声音分不分得开，最后几句说白在不在\n下一步：rap.py board 出分镜和画图提示词")
    return 0


def song(work, first=None, bed_db=None, use=None, shift=None):
    W, D = Path(work), parse(work)
    if D["mode"] == "talk":
        import talk
        return talk.song(work, first, -20 if bed_db is None else bed_db, use, shift)
    bed_db = -18.0 if bed_db is None else bed_db
    if (W / "voice" / "whole.mp3").exists():
        return whole(work)
    bpm, BAR = D["bpm"], 240 / D["bpm"]
    O, SIX = .02, BAR / 16
    says = [l for l in D["lines"] if l["kind"] == "say"]
    stop = O + D["bars"] * BAR
    V, miss = {}, []
    sub = json.loads((W / "read.json").read_text(encoding="utf-8-sig")) if (W / "read.json").exists() else {}
    for r in D["roles"]:
        L = [l for l in D["lines"] if l["role"] == r]
        L = [l for k in ("shout", "rap", "say") for l in L if l["kind"] == k]
        if not L:
            continue
        src, vo, dr = split(W, r)
        if not src:
            miss.append(r)
            continue
        T, lost, lw = words(W, r, vo, "\n".join(_sub(l["text"], sub) for l in L))
        b, _ = tempo(dr, bpm)
        k = bpm / b if abs(bpm / b - 1) < .03 else 1
        x = load_audio(vo) if abs(k - 1) < .0015 else _speed(vo, k)
        T = [t / k for t in T]
        p = 0
        for l in L:
            n = len(units(l["text"]))
            q = list(T[p:p + n])
            if l["kind"] != "say":                       # 一句里断开快一秒的，是开头几个字认到上一句去了，贴回后面的字
                for j in range(1, n // 2 + 1):
                    if q[j] - q[j - 1] > .9:
                        q[:j] = [q[j] - .16 * (j - m) for m in range(j)]
            l["t"] = q
            l["prev"], l["next"] = (T[p - 1] if p else -9), (T[p + n] if p + n < len(T) else 1e9)
            p += n
        V[r] = x
        print(f"  {r}：{b:.2f} 拍" + (f"，调到 {bpm:g}" if abs(k - 1) >= .0015 else "") + (f"，{lost} 个字没对上，按前后补的：{''.join(lw)}" if lost else "，每个字都对上了"))
    if miss:
        sys.exit("还缺这几个人的歌：" + "、".join(f"voice/{m}.mp3" for m in miss))
    N = int((stop + sum(2.2 + len(units(l["text"])) * .24 for l in says) + 3.5) * SR)
    vox, out, at, warn = np.zeros(N), [], stop + 1.1, []
    lvl = lambda x, a, z: np.sqrt((x[int(max(0, a) * SR):int(z * SR)] ** 2).mean()) + 1e-6
    for l in D["lines"]:
        x, t = V[l["role"]], l["t"]
        if l["kind"] == "rap":
            sh = O + l["bar"] * BAR + 12 * SIX + .02 - t[-1]             # 最后一个字压到第 13 格
        elif l["kind"] == "shout":
            sh = O + l["bar"] * BAR + 4 * SIX - t[0]
        else:
            sh = at - t[0]
            at += t[-1] - t[0] + 1.5
        v0 = lvl(x, t[0], t[-1] + .2)
        a = _quiet(x, t[0] - .02, max(t[0] - (.1 if l["kind"] == "say" else .25), l["prev"] + .15), v0)
        z = _quiet(x, t[-1] + .2, min(t[-1] + .62, l["next"] - .02), v0)
        s = x[int(max(0, a) * SR):int(z * SR)].copy()
        f, e = int(.012 * SR), min(len(s) // 3, int(.08 * SR))
        s[:f] *= np.linspace(0, 1, f)
        s[-e:] *= np.linspace(1, 0, e)
        i = int(max(0, (a + sh)) * SR)
        m = min(len(s), N - i)
        vox[i:i + m] += s[:m] * .085 / lvl(x, t[0], t[-1] + .2)
        tt = [round(q + sh, 3) for q in t]
        slot = None
        if l["kind"] == "rap":
            head = (tt[0] - O - l["bar"] * BAR) / SIX + 1
            slot = round((tt[-1] - O - l["bar"] * BAR) / SIX + 1, 1)
            if head < -2.2:                      # 提前一两格起唱是正常的，再早就压到上一句的尾巴了
                warn.append(f"第 {l['no'] + 1} 句唱得太慢，开头压到了上一句的尾巴（早了 {1 - head:.1f} 格）。重出这个人的歌，或者删一两个字")
            print(f"  第 {l['no'] + 1} 句 从第 {head:.1f} 格唱到第 {slot} 格  {l['role']}：{l['text']}")
        out.append(dict(no=l["no"], role=l["role"], kind=l["kind"], text=l["text"], bar=l["bar"], chars=[dict(c=c, t=q) for c, q in zip(units(l["text"]), tt)], slot=slot))
    end = max(at + .6, stop + 1.5) if says else stop + 1.8
    N = int((end + 1.2) * SR)
    vox = vox[:N] if len(vox) >= N else np.pad(vox, (0, N - len(vox)))
    save_audio(W / "voice" / "vox.wav", vox)
    bed = next((W / "voice" / f"bed{e}" for e in (".mp3", ".wav", ".m4a") if (W / "voice" / f"bed{e}").exists()), None)
    m = np.zeros((N, 2))
    if bed:
        b, sn = tempo(bed, bpm)
        k = bpm / b if abs(bpm / b - 1) < .03 else 1
        y = load_audio(bed, ch=2) if abs(k - 1) < .0015 else _speed(bed, k, 2)
        ph = first if first is not None else (sn / k - 60 / bpm) % (120 / bpm)     # 军鼓前一拍就是第 1 拍
        if first is None and ph > 60 / bpm * 1.8:
            ph -= 120 / bpm
        y = np.vstack([np.zeros((SR, 2)), y])[int((ph + 1 - O) * SR):]
        c = min(len(y), int(stop * SR) - int(3 * SIX * SR) + int(.12 * SR), N)      # 最后一声鼓响完就停
        m[:c] = y[:c]
        f = int(.1 * SR)
        m[c - f:c] *= np.linspace(1, 0, f)[:, None]
        print(f"  配乐：{b:.2f} 拍，第一拍在 {ph:.2f} 秒。听着差一拍的话，加 --first <秒> 重跑")
        tail = y[int((D['bars'] * BAR + .02) * SR):]
        if len(tail) > SR and says:                                              # 尾和弦放在最后一句后面
            g = tail[int(np.argmax(np.abs(tail).max(1) > np.abs(tail).max() * .3)):][:int(1.7 * SR)]
            i = N - len(g)
            g = g * np.linspace(1, 0, len(g))[:, None] ** 1.3
            m[i:] += g
    else:
        print("  · 没有 voice/bed.mp3，先只放鼓点当底")
        m = np.repeat(_drum(N, bpm, O, D["bars"])[:, None], 2, 1)
    save_audio(W / "voice" / "bedcut.wav", m)
    fc = ("[0]acompressor=threshold=-22dB:ratio=2.6:attack=8:release=110,equalizer=f=250:t=q:w=1:g=-1.5,equalizer=f=4200:t=q:w=.9:g=2,loudnorm=I=-16:TP=-3,aresample=48000,pan=stereo|c0=c0|c1=c0,asplit[v][s];"
          f"[1]equalizer=f=2200:t=q:w=.8:g=-2.5,loudnorm=I={bed_db}:TP=-2:LRA=20,aresample=48000[m];[m][s]sidechaincompress=threshold=0.05:ratio=1.6:attack=12:release=180[d];[v][d]amix=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=20,aresample=48000[o]")
    ffmpeg("-i", W / "voice" / "vox.wav", "-i", W / "voice" / "bedcut.wav", "-filter_complex", fc, "-map", "[o]", W / "song.wav")
    json.dump(dict(bpm=bpm, bar=BAR, start=O, stop=round(stop, 3), end=round(N / SR, 3), lines=out), open(W / "timing.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for q in warn:
        print("✗ " + q)
    print(f"\n拼好了：{W / 'song.wav'}（{N / SR:.1f} 秒）。自己从头听一遍，重点听有没有唱错字、换人的地方接不接得上")
    print("下一步：rap.py board 出分镜和画图提示词")
    return 1 if warn else 0


def _quiet(x, near_, far, lvl):
    """从字边上往外找，声音第一次落下去的那一刻就是下刀的地方。这样不会把上一句的尾巴、换气声带进来。"""
    d = 1 if far > near_ else -1
    n = max(1, int(abs(far - near_) / .01))
    e = []
    for k in range(n + 1):
        c = int(max(0, near_ + d * k * .01) * SR)
        s = x[max(0, c - 480):c + 480]
        e.append(float(np.sqrt((s ** 2).mean())) if len(s) else 0.0)
        if e[-1] < lvl * .07:
            return max(0.0, near_ + d * k * .01)
    return max(0.0, near_ + d * int(np.argmin(e)) * .01)


def _sub(t, sub):
    for a, b in sorted(sub.items(), key=lambda x: -len(x[0])):
        if a in t and len(units(a)) != len(units(b)):
            sys.exit(f"read.json 中「{a}」与「{b}」字数不同，替换前后要等长")
        t = t.replace(a, b)
    return t


def _speed(p, k, ch=1):
    r = ffmpeg("-i", p, "-af", f"atempo={k:.6f}", "-f", "f32le", "-ar", SR, "-ac", ch, "-", capture_output=True)
    x = np.frombuffer(r.stdout, np.float32).astype(np.float64)
    return x if ch == 1 else x.reshape(-1, ch)


def _drum(n, bpm, o, bars):
    y, rng = np.zeros(n), np.random.default_rng(1)
    t = np.arange(int(.22 * SR)) / SR
    k = np.sin(2 * np.pi * (46 * t + 94 / 30 * (1 - np.exp(-30 * t)))) * np.exp(-t * 14)
    s = rng.standard_normal(len(t)) * np.exp(-t * 26) * .5
    for i in range(bars * 16):
        j = int((o + i * 15 / bpm) * SR)
        for q, on in ((k, i % 16 in (0, 7, 10)), (s, i % 16 in (4, 12)), (s[:1400] * .25, i % 2 == 0)):
            if on and j + len(q) < n:
                y[j:j + len(q)] += q
    return y * .5
