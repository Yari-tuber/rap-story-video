"""「说着吵」这条路：不唱，一句句说出来，只在句尾押韵、砸军鼓。查词、出录音稿、挑录音、对拍、配乐都在这里。

节拍的算法：半小节是一个单位（132 拍时 0.909 秒），军鼓每个半小节响一下。
长句（8–13 字）占两个单位，短句（4–6 字）占一个，每句最后一个字砸在它那一格的军鼓上。「停: 1」就是空一个单位，配乐照走。
"""
import html, json, re, sys
from pathlib import Path
from common import *

O = .02                                  # 第一声军鼓往后让一点点，字才不会抢在鼓前面
GAP = .21                                # 上一句的尾字至少留这么久，下一句才许开口
PAD = "哎，你听我说。"                    # 垫话：配音常把第一个字吞掉，前面垫一句，拼的时候自动切掉
SAME = lambda a, b: a["role"] == b["role"] and a["section"] == b["section"]
bad_name = r'[\\/:*?"<>|]'


# ── 声调 ──────────────────────────────────────────────
WORD = {k: int(v) for k, v in (x.split("=") for x in (
    "看见=4 不见=4 再见=4 难看=4 好看=4 成片=4 大片=4 照片=4 再干=4 能干=4 去干=4 就干=4 悬念=4 照面=4 当面=4 见面=4 全面=4 吃饭=4 "
    "主意=4 生气=4 力气=4 消瘦=4 难受=4 以后=4 等候=4 好处=4 长处=4 到处=4 空白=2 明白=2 得了=3 受不了=3 银行=2 不行=2 一行=2 音乐=4 "
    "快乐=4 睡觉=4 感觉=2 爱好=4 正好=3 只好=3 头发=4 出发=1 答应=4 反应=4 应该=1 重复=4 严重=4 传说=1 自传=4 上当=4 应当=1 恰当=4").split())}
_TN = {}


def tail_tone(text, over=None):
    """句尾那个字读第几声。先看作品目录的 tone.json，再看常见词，再按拼音。轻声记 5。"""
    han = "".join(re.findall(r"[\u4e00-\u9fff]", text))
    if not han or units(text)[-1] != han[-1]:
        return None
    for d in (over or {}, WORD):
        for k in sorted(d, key=len, reverse=True):
            if han.endswith(k):
                return int(d[k])
    try:
        from pypinyin import Style, pinyin
        return int(pinyin(han, style=Style.TONE3, neutral_tone_with_five=True)[-1][0][-1])
    except ImportError:
        if not _TN:
            for k, v in json.loads((Path(__file__).parent / "tones.json").read_text(encoding="utf-8")).items():
                for c in v:
                    _TN[c] = int(k)
        return _TN.get(han[-1])


def _over(work):
    p = Path(work) / "tone.json"
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}


def size(n):
    """占几个半小节：短句 1，长句 2；字数不合适返回 0"""
    return 1 if 4 <= n <= 6 else 2 if 8 <= n <= 13 else 0


def groups(D):
    """同一段里同一个人连着说的几句是一组，一组一口气录完，押同一个音。中间夹一句说白也算断开。"""
    G = []
    for l in D["lines"]:
        if l["kind"] == "rap" and G and G[-1][-1]["kind"] == "rap" and SAME(G[-1][-1], l) and G[-1][-1]["no"] == l["no"] - 1:
            G[-1].append(l)
        else:
            G.append([l])
    return G


def schedule(D, dur=None, bpm=None):
    """排时间：每句的尾字落在哪一声军鼓、最早什么时候能开口。dur[no] = 真实录音里这句自然要多久。"""
    H = 120 / (bpm or D["bpm"])
    dur, P, h, now, beat, tail = dur or {}, {}, 0, 0.0, False, 0.0
    for l in D["lines"]:
        n = len(units(l["text"]))
        d = dur.get(l["no"], n * (.145 if l["kind"] == "rap" else .2) + (0 if l["kind"] == "rap" else .3))
        if l["kind"] != "rap":
            a = now + (.12 if l["no"] == 0 else .38)
            P[l["no"]] = dict(a=a, d=d)
            now, beat = a + d, False
            continue
        k = size(len(units(l["text"]))) or 2
        if not beat:                     # 说完话再进鼓：从整小节的军鼓上落第一句
            h = int(np_ceil((now + .15 + d - O) / H))
            h += h % 2
            free = now + .15
        else:
            h += k + D["lines"][l["no"] - 1].get("rest", 0)
            free = tail + (.45 if D["lines"][l["no"] - 1].get("rest") else GAP)
        tail = O + h * H
        P[l["no"]] = dict(tail=tail, free=free, h=h)
        now, beat = tail + .28, True
    return P, now, H


def np_ceil(x):
    return int(-(-x // 1))


# ── 查词 ──────────────────────────────────────────────
def check(work, D):
    from check import page_talk, name
    must, tip, over = [], [], _over(work)
    rap = [l for l in D["lines"] if l["kind"] == "rap"]
    if len(rap) < 2:
        sys.exit("至少写两句押韵的词，再来查")
    for l in D["lines"]:
        l["n"], l["rhyme"], l["last"], l["bad"] = len(units(l["text"])), finals(l["text"])[-1], units(l["text"])[-1], []
        l["tone"], l["size"] = tail_tone(l["text"], over), size(len(units(l["text"])))
    for l in rap:
        if not l["size"]:
            l["bad"].append(f"{l['n']} 个字，两头不靠。短句 4–6 个字，长句 8–13 个字" if l["n"] < 14 else f"{l['n']} 个字，念不完。最多 13 个")
        elif l["n"] == 6:
            tip.append(f"第 {l['no'] + 1} 句 6 个字挤在半小节里，念着赶。5 个以内最舒服")
        elif l["n"] == 13:
            tip.append(f"第 {l['no'] + 1} 句 13 个字，念着赶。10、11 个最像人在说话")
        if l["rhyme"] is None:
            l["bad"].append("句尾是英文或数字，认不出韵，换成汉字收尾")
        elif l["tone"] == 5:
            l["bad"].append(f"「{l['last']}」是轻声，砸不响。换个有声调的字收尾")
    runs = []
    for l in rap:
        if runs and SAME(runs[-1][-1], l):
            runs[-1].append(l)
        else:
            runs.append([l])
    key = lambda l: (l["rhyme"], l["tone"])
    say = lambda k: f"{name(k[0] or '?')}{'一二三四轻'[k[1] - 1] + '声' if k[1] else ''}"
    for r in runs:
        ks = [key(l) for l in r if l["rhyme"] and l["tone"] != 5]
        if not ks:
            continue
        base = max(ks, key=ks.count)
        if len(r) == 1 and not any(key(x) == base for q in runs if q is not r and q[0]["role"] == r[0]["role"] for x in q):
            r[0]["bad"].append("这个人这一段只有一句，没有别的句子跟它押。再加一句")
        for a, l in zip([None] + r, r):
            if l["tone"] == 5:                       # 轻声已经报过了，换掉它再看押没押上
                pass
            elif l["rhyme"] and l["rhyme"] != base[0]:
                l["bad"].append(f"「{l['last']}」押 {say(key(l))}，这一段押的是 {say(base)}，没押上")
            elif l["rhyme"] and l["tone"] != base[1]:
                l["bad"].append(f"「{l['last']}」是{'一二三四'[(l['tone'] or 1) - 1]}声，这一段都是{'一二三四轻'[base[1] - 1]}声。声调不一样，听着就没押上")
            if a and a["last"] == l["last"]:
                l["bad"].append(f"和上一句都用「{l['last']}」收尾，同一个字不算押韵")
    for g in groups(D):                              # 短句要成对，不然后面长句的重音会挪半小节
        run = 0
        for l in [x for x in g if x["kind"] == "rap"] + [None]:
            if l is not None and l["size"] == 1:
                run += 1 + l.get("rest", 0)
                continue
            if run % 2 and l is not None:
                tip.append(f"第 {l['no'] + 1} 句前面的短句是单数，它的重音会挪半小节。短句成对写，或者加一行「停: 1」")
            run = 0
    for l in rap:
        must += [f"第 {l['no'] + 1} 句（{l['role']}）{b}：{l['text']}" for b in l["bad"]]
    P, end, H = schedule(D)
    print(f"《{D['title']}》 说着吵，{len(rap)} 句押韵、{len(D['lines']) - len(rap)} 句说白，{D['bpm']:g} 拍，约 {end + 1:.0f} 秒\n")
    for l in D["lines"]:
        if l["kind"] != "rap":
            print(f"{l['no'] + 1:>2}  {l['role']}（说）{l['text']}")
        else:
            print(f"{l['no'] + 1:>2}  {'✗' if l['bad'] else '✓'} {l['n']:>2} 字 {'短' if l['size'] == 1 else '长' if l['size'] else '？'}  押 {say(key(l))}\t{l['role']}：{l['text']}" + (f"（停 {l['rest']}）" if l.get("rest") else ""))
    print()
    for m in must:
        print("✗ 要改：" + m)
    for m in tip:
        print("· 建议：" + m)
    print("  声调认错了（多音字），在作品目录写 tone.json 改：{\"难看\": 4}") if any("声" in m for m in must) else None
    W = Path(work)
    (W / "grid.json").write_text(json.dumps(dict(title=D["title"], bpm=D["bpm"], mode="talk", lines=[{k: l.get(k) for k in ("no", "role", "kind", "text", "bar", "n", "rhyme", "tone", "bad")} for l in D["lines"]]), ensure_ascii=False, indent=1), encoding="utf-8")
    page_talk(W / "grid.html", D, P, H)
    print(f"\n格子谱：{W / 'grid.html'}（双击打开，点「跟着鼓点念」）")
    print("结论：" + (f"✗ 还有 {len(must)} 处要改，改完 lyrics.md 再查一遍" if must else "✓ 通过。把格子谱给用户看，他念一遍、点了头，再运行：rap.py say"))
    return 1 if must else 0


# ── 录音稿 ────────────────────────────────────────────
TAG = "[real argument at home, talking fast, natural everyday Mandarin]"


def script(D):
    """每组一份：{id, role, kind, lines, text}。text 就是送去念的那一段，前面带垫话。"""
    out, k = [], {}
    for g in groups(D):
        r = g[0]["role"]
        k[r] = k.get(r, 0) + 1
        body = "\n".join(re.sub(r"[，,。！!？?；;：:、\s]+$", "", l["text"]) + "！" if l["kind"] == "rap" and not re.search(r"[？?]$", l["text"]) else l["text"] for l in g)
        out.append(dict(id=f"{r}-{k[r]}", role=r, kind=g[0]["kind"], lines=[l["no"] for l in g], text=PAD + "\n" + body))
    return out


def say(work):
    D, W = parse(work), Path(work)
    S = W / "say"
    S.mkdir(exist_ok=True)
    G = script(D)
    (S / "组.json").write_text(json.dumps(G, ensure_ascii=False, indent=1), encoding="utf-8")
    sub = _read(W)
    for r, v in D["roles"].items():
        q = [g for g in G if g["role"] == r]
        if not q:
            continue
        t = [f"# {r} 的录音稿", f"嗓子：{v['voice'] or '（没写，去 lyrics.md 补一句）'}", "",
             "一组一口气念完，念 4 遍以上，存成 take/<组名>_1.mp3、_2.mp3……（组名就是下面方括号里的）。",
             "像在家里真吵架那样说，比平时快一点。不要唱，不要一个字一个字踩拍子，不要拖长音。",
             f"每组第一句「{PAD}」是垫话，照念，拼的时候会自动切掉。",
             f"用配音软件的：选一个会演的模型，风格写 {TAG}，或者「在家里真吵架，说得快，日常口语」。", ""]
        for g in q:
            t += [f"[{g['id']}]" + ("（说白，音乐停着，自然说）" if g["kind"] != "rap" else ""), _sub(g["text"], sub), ""]
        (S / f"{r}.txt").write_text("\n".join(t), encoding="utf-8")
        print(f"  {r}：{len(q)} 组 → say/{r}.txt")
    bar, n = 240 / D["bpm"], sum(len(units(g["text"])) for g in G)
    (S / "配乐.txt").write_text(
        f"Instrumental only, no vocals. Exactly {D['bpm']:g} BPM, 4/4, constant tempo, no intro, full groove from the very first downbeat.\n"
        "Tense but playful talk-rap backing: dry punchy kick, crisp cracking snare on beats 2 and 4, driving electric bass, short staccato strings, minor key, sparse. "
        "Leave the middle empty for a talking voice. No melody lead, no risers, no fills, no tempo change, no breakdown.\n"
        f"Length: about {bar * 16:.0f} seconds (16 bars). It will be looped.\n\n"
        f"（贴到出歌网页或配乐工具用。纯音乐，{D['bpm']:g} 拍，军鼓在 2、4 拍，不要前奏，不要人声。存成 voice/bed.mp3。没有也行，会先用自带的鼓。）\n", encoding="utf-8")
    print("  配乐：say/配乐.txt → voice/bed.mp3")
    print(f"\n全部念一遍约 {n} 个字，念 4 遍就是 {n * 4} 个字，按配音服务的字数收费先告诉用户。\n有接口：rap.py gen <作品目录> take <组名> --api elevenlabs --voice <声音编号> --takes 4 --key-file <文件>\n录好放进 take/，再运行 rap.py song")
    return 0


def _takes(W, name):
    return sorted(p for e in ("mp3", "wav", "m4a", "flac") for p in (W / "take").glob(f"{name}_*.{e}"))


def _read(W):
    p = Path(W) / "read.json"
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}


def _sub(t, sub):
    for a, b in sorted(sub.items(), key=lambda x: -len(x[0])):
        if a in t and len(units(a)) != len(units(b)):
            sys.exit(f"read.json 中「{a}」与「{b}」字数不同，替换前后要等长")
        t = t.replace(a, b)
    return t


# ── 挑录音、对拍、混音 ────────────────────────────────
def stretch(x, r):
    """整句快慢（r > 1 变快），不变调。WSOLA：一小片一小片往前挪，挪到波形最像的地方接上。"""
    import numpy as np
    if abs(r - 1) < .012:
        return x.copy()
    H, Wn, S = 600, 1200, 230
    win, n = np.hanning(Wn), int(len(x) / r)
    out, nm = np.zeros(n + Wn * 2), np.zeros(n + Wn * 2)
    x = np.concatenate([np.zeros(Wn * 2), x, np.zeros(Wn * 3)])
    prev = None
    for o in range(0, n, H):
        p = int(o * r) + Wn * 2 - Wn // 2
        if prev is not None:
            ref = x[prev + H:prev + H + Wn]
            c = [(float(np.dot(ref[::4], x[p + d:p + d + Wn][::4])), d) for d in range(-S, S + 1, 10) if 0 <= p + d and p + d + Wn <= len(x)]
            d0 = max(c)[1]
            c = [(float(np.dot(ref, x[p + d:p + d + Wn])), d) for d in range(d0 - 9, d0 + 10, 3) if 0 <= p + d and p + d + Wn <= len(x)]
            p += max(c)[1]
        out[o:o + Wn] += x[p:p + Wn] * win
        nm[o:o + Wn] += win
        prev = p
    return (out / np.maximum(nm, .3))[Wn // 2:Wn // 2 + n]


def _onset(x, t, w=.07):
    """识别给的时刻会差几十毫秒：在附近找声音真正冒出来的那一下。"""
    import numpy as np
    a, b = int(max(0, t - w) * SR), int((t + w) * SR)
    s = x[max(0, a - 960):b + 960]
    if len(s) < 2400:
        return t
    e = np.sqrt(np.convolve(s * s, np.ones(720) / 720, "same")) + 1e-5
    d = np.log(e[480:]) - np.log(e[:-480]) + .25 * e[480:] / e.max()
    k = np.arange(len(d)) / SR + max(0, a - 960) / SR + .004
    m = (k >= t - w) & (k <= t + w)
    return float(k[m][np.argmax(d[m])]) if m.any() else t


def _tail_end(x, t, limit):
    """尾字自然收完的地方：响度掉到峰值以下 26 分贝。最少留 0.2 秒，不许切短。"""
    import numpy as np
    s = x[int(t * SR):int(min(limit, t + .75) * SR)]
    if len(s) < 4800:
        return max(t + .2, min(limit, t + len(s) / SR))
    e = 20 * np.log10(np.sqrt(np.convolve(s ** 2, np.ones(960) / 960, "same")[::240]) + 1e-6)
    i = int(np.argmax(e[:50]))
    z = next((j for j in range(i, len(e)) if e[j] < e[i] - 26), len(e))
    return max(t + .2, t + z * .005)


def lufs(x):
    import numpy as np
    x = np.repeat(x[:, None], 2, 1) if x.ndim == 1 else x
    if len(x) < SR * 1.4:
        x = np.tile(x, (int(np.ceil(SR * 1.5 / max(1, len(x)))), 1))
    r = ffmpeg_err("-f", "f32le", "-ar", SR, "-ac", 2, "-i", "-", "-af", "ebur128=framelog=quiet", "-f", "null", "-", input=x.astype("f4").tobytes())
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r)
    return float(m[-1]) if m else -70.0


def _filter(x, af, ch=1):
    import numpy as np
    r = ffmpeg("-f", "f32le", "-ar", SR, "-ac", ch, "-i", "-", "-af", af, "-f", "f32le", "-ar", SR, "-ac", ch, "-", input=x.astype("f4").tobytes(), capture_output=True)
    y = np.frombuffer(r.stdout, np.float32).astype(np.float64)
    return y if ch == 1 else y.reshape(-1, ch)


def lead(c):
    """一个字真正响的是韵母，声母（笑的 x、庙的 m）先出来一点点。整句早这么一点，让响的那一下落在鼓上。"""
    from common import _table
    p = _table().get(c, ("", ""))[1]
    m = re.match(r"zh|ch|sh|[a-z]", p or "")
    return {"sh": .035, "x": .035, "s": .035, "m": .03, "n": .03, "h": .03, "f": .03, "ch": .03, "q": .03, "c": .03}.get(m.group(0) if m else "", .015)


def song(work, first=None, bed_db=-20.0, use=None, shift=None):
    import numpy as np
    from song import words, tempo, _speed, _drum, _quiet
    W, D = Path(work), parse(work)
    G = script(D)
    sub, T = _read(W), {}
    pick = dict(x.split("=") for x in (use or []))
    move = {int(k) - 1: float(v) for k, v in (x.split("=") for x in (shift or []))}
    # 1. 读录音，量每个字的时刻（没有现成时间的，一次全交给对齐模型）
    todo = []
    for g in G:
        for p in _takes(W, g["id"]):
            if not (W / "take" / f"{p.stem}.words.json").exists() and not (W / "take" / f"{p.stem}.srt").exists():
                tx = W / "take" / f"{p.stem}.sung.txt"
                tx.write_text(_sub(g["text"], sub), encoding="utf-8")
                todo.append(dict(audio=str(p), text=str(tx), out=str(W / "take" / f"{p.stem}.words.json")))
    if len(todo) > 1:
        import subprocess
        print(f"  {len(todo)} 条录音在认字，模型只加载一次…", flush=True)
        q = W / "take" / "清单.json"
        q.write_text(json.dumps(todo, ensure_ascii=False), encoding="utf-8")
        subprocess.run([cfg("python") or sys.executable, str(Path(__file__).parent / "align.py"), "--list", str(q)], capture_output=True)      # 没成的后面会单独再试、报清楚
        q.unlink()
    for g in G:
        fs = _takes(W, g["id"])
        if not fs:
            T[g["id"]] = []
            continue
        want = _sub(g["text"], sub)
        L = [D["lines"][n] for n in g["lines"]]
        n0 = len(units(want)) - sum(len(units(l["text"])) for l in L)
        T[g["id"]] = []
        for p in fs:
            t, lost, lw = words(W, p.stem, p, want, folder="take")
            x = load_audio(p)
            x = x / (np.sqrt((x[np.abs(x) > .01] ** 2).mean()) + 1e-9) * .1
            i, C = n0, {}
            for l in L:
                n = len(units(l["text"]))
                q = [_onset(x, v) for v in t[i:i + n]]
                for j in range(1, n):
                    q[j] = max(q[j], q[j - 1] + .035)
                C[l["no"]] = dict(t=np.array(q), prev=t[i - 1] if i else -1, next=t[i + n] if i + n < len(t) else len(x) / SR)
                i += n
            T[g["id"]].append(dict(f=p.stem, x=x, C=C, lost=lost))
    miss = [k for k, v in T.items() if not v]
    if miss:
        sys.exit("还缺录音：" + "、".join(f"take/{m}_1.mp3" for m in miss) + "\n照 say/ 里的录音稿录，或者 rap.py gen … take")
    # 2. 说白多长，就占多长；押韵句的自然长度取中位数，用来排第一句从哪一拍进
    dur, of = {}, {}
    for g in G:
        for n in g["lines"]:
            of[n] = g["id"]
            dur[n] = float(np.median([c["C"][n]["t"][-1] - c["C"][n]["t"][0] for c in T[g["id"]]])) + (.32 if D["lines"][n]["kind"] != "rap" else 0)
    for g in G:                                   # 说白：挑中等快慢的那条，或者用户点名的
        if g["kind"] != "rap":
            c = T[g["id"]]
            j = next((k for k, q in enumerate(c) if q["f"] == pick.get(str(g["lines"][0] + 1))), None)
            n = g["lines"][0]
            j = j if j is not None else min(range(len(c)), key=lambda k: abs(c[k]["C"][n]["t"][-1] - c[k]["C"][n]["t"][0] + .32 - dur[n]))
            g["take"], dur[n] = c[j], float(c[j]["C"][n]["t"][-1] - c[j]["C"][n]["t"][0]) + .32
    P, end, H = schedule(D, dur)
    d0 = 0                                        # 上一句的尾字提前了多少，这一句就能早那么多开口
    for l in D["lines"]:
        n = l["no"]
        d = move.get(n, 0) - (lead(units(l["text"])[-1]) if l["kind"] == "rap" else 0)
        P[n]["tail" if l["kind"] == "rap" else "a"] += d
        if l["kind"] == "rap":
            P[n]["free"] += d0
        d0 = d if l["kind"] == "rap" else 0
    # 3. 押韵句：尾字钉在军鼓上，往前自然说；一组尽量用同一遍录音，语气才连得上
    best = {}
    for g in G:
        if g["kind"] != "rap":
            continue
        cost = []
        for c in T[g["id"]]:
            row = []
            for n in g["lines"]:
                t, p = c["C"][n]["t"], P[n]
                r = max(1.0, (t[-1] - t[0]) / max(.2, p["tail"] - p["free"]))
                a = p["tail"] - (t[-1] - t[0]) / r
                six = H / 8
                hd = [a + (t[k] - t[0]) / r for k in _heads(D["lines"][n]["text"])]
                off = np.mean([abs((v - O) / six - round((v - O) / six)) for v in hd]) if hd else 0
                room = c["C"][n]["next"] - t[-1]
                row.append((6 * abs(np.log(r / 1.02)) + 14 * max(0, np.log(r / 1.3)) + off * 1.2 + 6 * max(0, .24 - room) / .1, r))
            cost.append(row)
        V = [[(q[0][0], None) for q in cost]]
        for i in range(1, len(g["lines"])):
            V.append([min((V[-1][j][0] + (0 if j == k else 1.1) + cost[k][i][0], j) for j in range(len(cost))) for k in range(len(cost))])
        k = min(range(len(cost)), key=lambda z: V[-1][z][0])
        for i in range(len(g["lines"]) - 1, -1, -1):
            n = g["lines"][i]
            f = pick.get(str(n + 1))
            q = next((z for z, c in enumerate(T[g["id"]]) if c["f"] == f), k)
            best[n] = (T[g["id"]][q], cost[q][i][1])
            k = V[i][k][1] if V[i][k][1] is not None else k
    # 4. 摆上去
    N = int((end + 1.6) * SR)
    vox, out, warn, seg = {r: np.zeros(N + SR) for r in D["roles"]}, [], [], {r: [] for r in D["roles"]}
    for l in D["lines"]:
        n = l["no"]
        g = next(g for g in G if n in g["lines"])
        c, r = best[n] if l["kind"] == "rap" else (g["take"], 1.0)
        x, q = c["x"], c["C"][n]
        t = q["t"]
        v0 = np.sqrt((x[int(t[0] * SR):int((t[-1] + .15) * SR)] ** 2).mean()) + 1e-6
        a = _quiet(x, max(0, t[0] - .015), max(0, t[0] - .2, q["prev"] + .1), v0)      # 从开口处往前找到安静的地方再下刀，第一个字才不会被吃掉
        z = _tail_end(x, t[-1], q["next"] - .03)
        y = stretch(x[int(a * SR):int(z * SR)], r)
        at = (P[n]["tail"] - (t[-1] - a) / r) if l["kind"] == "rap" else P[n]["a"]
        m, e = min(len(y) // 4, int(.01 * SR)), min(len(y) // 3, int(.05 * SR))
        y[:m] *= np.linspace(0, 1, m)
        y[-e:] *= np.cos(np.linspace(0, np.pi / 2, e)) ** 2
        i = int(max(0, at) * SR)
        y = y[:N - i]
        seg[l["role"]].append((i, y))
        ch = [round(float(at + (v - a) / r), 3) for v in t]
        out.append(dict(no=n, role=l["role"], kind=l["kind"], text=l["text"], bar=l["bar"], chars=[dict(c=u, t=v) for u, v in zip(units(l["text"]), ch)], slot=None))
        if l["kind"] == "rap":
            print(f"  第 {n + 1:>2} 句 {c['f']}  快慢 {r:.2f} 倍  尾字 {1000 * (len(y) / SR - (t[-1] - a) / r):.0f} 毫秒  {l['role']}：{l['text']}")
            if r > 1.35:
                warn.append(f"第 {n + 1} 句要加快到 {r:.2f} 倍才放得下，会像赶着念。删一两个字，前一句后面加「停: 1」，或者再录几遍快一点的")
    for r, S in seg.items():                      # 逐句找平：每句往这个人的中位响度靠一点
        if not S:
            continue
        lv = [20 * np.log10(np.sqrt((y ** 2).mean()) + 1e-6) for _, y in S]
        for (i, y), v in zip(S, lv):
            vox[r][i:i + len(y)] += y * 10 ** (np.clip(np.median(lv) - v, -2.5, 2.5) * .75 / 20)
    V = np.zeros(N)
    for r, v in vox.items():
        if seg[r]:
            v = _filter(v[:N], "highpass=f=95,acompressor=threshold=-20dB:ratio=2.2:attack=8:release=120")
            v = np.pad(v, (0, max(0, N - len(v))))[:N]
            V += v * 10 ** ((-18 - lufs(v[np.abs(v) > 2e-3])) / 20)
    save_audio(W / "take" / "人声.wav", V)
    # 5. 配乐：押韵的地方走，说白的地方停，笑点才落得下来
    bed = next((W / "voice" / f"bed{e}" for e in (".mp3", ".wav", ".m4a") if (W / "voice" / f"bed{e}").exists()), None)
    if bed:
        b, sn = tempo(bed, D["bpm"])
        k = D["bpm"] / b if abs(D["bpm"] / b - 1) < .03 else 1
        y = load_audio(bed, ch=2) if abs(k - 1) < .0015 else _speed(bed, k, 2)
        sn = (first if first is not None else sn / k)
        print(f"  配乐：{b:.2f} 拍，第一声军鼓在 {sn:.2f} 秒。听着鼓没砸在尾字上，加 --first <第一声军鼓的秒数> 重跑")
        s0 = sn + H - O                                   # 时间 0 对应配乐的哪一刻：0 号落点是一小节里的第二声军鼓
        L = int((len(y) / SR - s0 - .6) // (H * 8)) * 8
        if L < 8:
            sys.exit(f"配乐太短，至少要 {H * 8 + s0 + 1:.0f} 秒（四小节以上）")
        L, x = int(round(L * H * SR)), int(.03 * SR)
        y, B = y[int(s0 * SR):], np.zeros((N + SR, 2))
        for i in range(0, N, L):                          # 整四小节地接着放，接缝淡 30 毫秒
            s = y[:L + x].copy()
            s[:x] *= np.linspace(0, 1, x)[:, None] if i else 1
            s[L:] *= np.linspace(1, 0, len(s) - L)[:, None]
            s = s[:len(B) - i]
            B[i:i + len(s)] += s
        B = B[:N]
    else:
        print("  · 没有 voice/bed.mp3，先用自带的鼓当底")
        d = _drum(N + 4 * SR, D["bpm"], 0, int(N / SR / (H * 2)) + 2)
        B = np.repeat(d[int((H * 1.5 - O) * SR):][:N, None], 2, 1)
    on, runs = np.zeros(N), []
    for a, l in zip([None] + out, out):
        if l["kind"] == "rap":
            if a and a["kind"] == "rap":
                runs[-1][1] = l["chars"][-1]["t"]
            else:
                runs.append([l["chars"][0]["t"], l["chars"][-1]["t"]])
    for a, z in runs:
        i, j, f = max(0, int((a - .1) * SR)), min(N, int((z + .42) * SR)), int(.22 * SR)
        g = np.zeros(N)
        g[i:j] = 1
        g[i:i + 480] = np.linspace(0, 1, 480)
        g[j - f:j] *= np.cos(np.linspace(0, np.pi / 2, f)) ** 2
        on = np.maximum(on, g)
    B = _filter(B, "equalizer=f=2300:t=q:w=.9:g=-3.5", 2)[:N]
    B = np.pad(B, ((0, N - len(B)), (0, 0))) * on[:, None]
    e = np.sqrt(np.convolve(V ** 2, np.ones(4800) / 4800, "same"))
    duck = 1 - .16 * np.clip(e / (np.percentile(e[e > 1e-4], 70) + 1e-9), 0, 1)
    mix = np.repeat(V[:, None], 2, 1) + B * duck[:, None] * 10 ** ((bed_db - lufs(B[on > .5])) / 20)
    up = -14 - lufs(mix)
    for _ in range(3):                                    # 拉到 -14 LUFS，限幅吃掉多少再补回来
        y = _filter(mix, f"volume={up:.2f}dB,alimiter=limit=.87:attack=3:release=50:level=0:latency=1", 2)
        g = lufs(y)
        if abs(g + 14) < .15:
            break
        up += -14 - g
    save_audio(W / "song.wav", y)
    json.dump(dict(bpm=D["bpm"], bar=2 * H, mode="talk", start=0, stop=round(end, 3), end=round(N / SR, 3), lines=out), open(W / "timing.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    rs = [best[n][1] for n in best]
    print(f"\n拼好了：{W / 'song.wav'}（{N / SR:.1f} 秒）。快慢中位 {np.median(rs):.2f} 倍、最大 {max(rs):.2f} 倍")
    for q in warn:
        print("✗ " + q)
    print("从头听一遍：有没有念错字、第一个字有没有被吞、尾字是不是和军鼓一起响。\n哪一句不满意：换一条录音 --use 3=男主-1_2；尾字比鼓晚了就往前挪 --shift 3=-0.1（可以写好几个，下次重跑要带上）\n下一步：rap.py board 出分镜")
    return 1 if warn else 0


def _heads(text):
    """每个小短语开头是第几个字：这些字落在十六分音符的格子上，听着才合拍。"""
    s = [len(units(x)) for x in re.split(r"[，,。！!？?；;：:、\s]+", text) if units(x)]
    return [sum(s[:i]) for i in range(1, len(s))]
