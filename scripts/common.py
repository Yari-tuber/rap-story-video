"""公用：读歌词、数字数、认韵、排格子、调 ffmpeg、读设置。"""
import json, os, re, shutil, subprocess, sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HOME = Path.home() / ".rap-story-video"
SLOT = 13                       # 每句最后一个字落在第 13 格，也就是一小节里的第二声军鼓
SR = 48000


def need(mod, pip=None):
    try:
        return __import__(mod)
    except ImportError:
        sys.exit(f"缺 Python 包 {pip or mod}，先运行：python -m pip install {pip or mod}")


def cfg(key, default=None):
    for p in (HOME / "config.json", Path.home() / ".math-rap-video" / "config.json"):
        if p.exists():
            try:
                v = json.loads(p.read_text(encoding="utf-8-sig")).get(key)
                if v:
                    return v
            except json.JSONDecodeError:
                pass
    return default


def find_rife(p=None):
    exe = p or cfg("rife") or shutil.which("rife-ncnn-vulkan")
    if not exe or not Path(exe).is_file():
        sys.exit((f"找不到补帧程序：{p}\n" if p else "还没有补帧程序。") + "去 https://github.com/nihui/rife-ncnn-vulkan 的 Releases 下载解压，运行时加 --rife <程序的完整路径>。\n不补也能出片：rap.py film <作品目录> --fps 24")
    return str(exe)


def ffmpeg(*a, **k):
    ff = shutil.which("ffmpeg") or sys.exit("找不到 ffmpeg，先装好再来：https://ffmpeg.org/download.html")
    return subprocess.run([ff, "-y", "-v", "error", *map(str, a)], check=True, **k)


def ffmpeg_err(*a, **k):
    """要读 ffmpeg 打出来的测量结果时用"""
    ff = shutil.which("ffmpeg") or sys.exit("找不到 ffmpeg，先装好再来：https://ffmpeg.org/download.html")
    return subprocess.run([ff, "-hide_banner", "-nostats", *map(str, a)], capture_output=True, **k).stderr.decode("utf-8", "replace")


def load_audio(path, sr=SR, ch=1):
    import numpy as np
    r = ffmpeg("-i", path, "-f", "f32le", "-ar", sr, "-ac", ch, "-", capture_output=True)
    x = np.frombuffer(r.stdout, np.float32).astype(np.float64)
    return x if ch == 1 else x.reshape(-1, ch)


def save_audio(path, x, sr=SR):
    import numpy as np
    x = np.asarray(x, np.float32)
    ch = 1 if x.ndim == 1 else x.shape[1]
    ffmpeg("-f", "f32le", "-ar", sr, "-ac", ch, "-i", "-", path, input=x.tobytes())


# ── 歌词 ──────────────────────────────────────────────
def units(s):
    """拆成要唱的单位：一个汉字一个；大写缩写按字母念（AI = 2 个）；英文单词算一个。"""
    out = []
    for m in re.finditer(r"[\u4e00-\u9fff]|[A-Z]{2,}|[A-Za-z]+|\d", s):
        w = m.group(0)
        out += list(w) if re.fullmatch(r"[A-Z]{2,}", w) else [w]
    return out


def parse(work):
    """lyrics.md → {title,bpm,style,roles:{名:{voice}},lines:[{no,role,kind,text,section,bar}]}"""
    p = Path(work) / "lyrics.md"
    if not p.exists():
        sys.exit(f"找不到 {p}。先运行 rap.py new <作品目录>")
    D = dict(title="", bpm=0.0, style="", mode="sing", roles={}, lines=[], sections=[])
    sec = None
    for raw in p.read_text(encoding="utf-8-sig").splitlines():
        s = raw.strip()
        if s.startswith("# "):
            D["title"] = s[2:].strip()
        elif s.startswith("## "):
            sec = s[3:].strip()
            D["sections"].append(sec)
        elif m := re.match(r"-\s*bpm\s*[:：]\s*(.*)", s, re.I):
            if not re.fullmatch(r"\d+(?:\.\d+)?", m[1]) or not 0 < float(m[1]) < float("inf"):
                sys.exit("lyrics.md 的 bpm 要填正数，例如 - bpm: 92")
            D["bpm"] = float(m.group(1))
        elif m := re.match(r"-\s*唱法\s*[:：]\s*(.+)", s):
            D["mode"] = "talk" if re.search(r"说着|吵", m.group(1)) or m.group(1).strip() == "说" else "sing"
        elif sec and (m := re.match(r"停\s*[:：]\s*(\d+)", s)):
            if D["lines"]:                      # 空几个半小节，配乐照走（只在「说着吵」里有用）
                D["lines"][-1]["rest"] = int(m.group(1))
        elif m := re.match(r"-\s*画风\s*[:：]\s*(.+)", s):
            D["style"] = m.group(1).strip()
        elif m := re.match(r"-\s*角色\s*[:：]\s*([^|｜]+)[|｜]\s*(.+)", s):
            v = [x.strip() for x in re.split(r"[|｜]", m.group(2))]
            D["roles"][m.group(1).strip()] = dict(voice=v[0], look=v[1] if len(v) > 1 else "")
        elif sec and (m := re.match(r"([^:：()（）]{1,10})\s*(?:[(（](.+?)[)）])?\s*[:：]\s*(.+)", s)):
            tag = m.group(2) or ""
            kind = "shout" if "喊" in tag else "say" if "说" in tag else "rap"
            D["lines"].append(dict(no=len(D["lines"]), role=m.group(1).strip(), kind=kind, text=m.group(3).strip(), section=sec))
    if not D["lines"]:
        sys.exit("lyrics.md 里没有读到歌词。写法：先一行「## 段落名」，下面每句写「角色: 前半句，后半句」")
    D["bpm"] = D["bpm"] or (132.0 if D["mode"] == "talk" else 92.0)
    bar = 0
    for l in D["lines"]:            # 喊和唱各占一小节；「说」在音乐停下以后，不占
        if not units(l["text"]):
            sys.exit(f"lyrics.md 第 {l['no'] + 1} 句没有可唱的字，请补写歌词")
        l["bar"] = None if l["kind"] == "say" else bar
        bar += l["kind"] != "say"
        if l["role"] not in D["roles"]:
            D["roles"][l["role"]] = dict(voice="", look="")
    D["bars"] = bar
    for role in D["roles"]:
        if not role or re.search(r'[\\/:*?"<>|]', role) or role.endswith(".") or role.lower() in {"whole", "bed", "score", "vox", "bedcut"}:
            sys.exit(f"角色名「{role}」不能用作独立文件名，请换个名字")
    return D


# ── 押韵 ──────────────────────────────────────────────
_RY = {}
for name, fs in {"a": "a ia ua va", "o": "o uo io", "e": "e", "ie": "ie ve üe ê ue", "ai": "ai uai", "ei": "ei uei",
                 "ao": "ao iao", "ou": "ou iou", "an": "an ian uan van üan", "en": "en in uen vn ün", "ang": "ang iang uang",
                 "eng": "eng ing ueng", "ong": "ong iong", "i": "i", "ü": "v ü", "u": "u", "er": "er"}.items():
    for f in fs.split():
        _RY[f] = name
NEAR = [{"i", "zi", "ü", "er"}, {"en", "eng"}, {"eng", "ong"}, {"o", "e"}, {"an", "ang"}]
SAY = {"zi": "i（知、是、字这一类）"}


_T = {}


def _table():
    """自带的拼音表（pinyin.json，从 pypinyin 导出的 GB2312 汉字）。写词、查词不用装任何东西。"""
    if not _T:
        for k, v in json.loads((Path(__file__).parent / "pinyin.json").read_text(encoding="utf-8-sig")).items():
            n, f = k.split(" ")
            for c in v:
                _T[c] = (f, n)
    return _T


def finals(text):
    """整句一起注音，多音字按上下文。返回每个单位的韵部（英文、数字给 None）。"""
    han = "".join(re.findall(r"[\u4e00-\u9fff]", text))
    try:
        from pypinyin import Style, pinyin
        fs = [x[0] for x in pinyin(han, style=Style.FINALS, strict=True, errors="ignore")]
        ns = [x[0] for x in pinyin(han, style=Style.NORMAL, errors="ignore")]
    except ImportError:                                  # 没装 pypinyin：用自带的拼音表，多音字按最常见的读音
        fs, ns = zip(*(_table().get(c, ("", "")) for c in han)) if han else ((), ())
    it = iter(zip(fs, ns))
    out = []
    for u in units(text):
        if re.fullmatch(r"[\u4e00-\u9fff]", u):
            f, n = next(it)
            out.append("zi" if re.fullmatch(r"(zh|ch|sh|[zcsr])i", n) else _RY.get(f, f) or None)
        else:
            out.append(None)
    return out


def near(a, b):
    return a == b or any({a, b} <= s for s in NEAR)


def layout(text):
    """一句词排进 16 格：最后一个字压在第 13 格，多出来的空格留在逗号那里。返回 [(字, 第几格, 是不是句尾)]"""
    seg = [units(x) for x in re.split(r"[，,。！!？?、；;：:\s…]+", text) if units(x)]
    n = sum(map(len, seg))
    gap = max(0, SLOT - n)
    out, s = [], 1
    for i, g in enumerate(seg):
        if i == len(seg) - 1:
            s = max(s, SLOT - len(g) + 1) if gap else s
        for u in g:
            out.append((u, s, False))
            s += 1
        if i < len(seg) - 2 and gap > 1:
            s += 1
            gap -= 1
    u, k, _ = out[-1]
    out[-1] = (u, k, True)
    return out


def mmss(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"
