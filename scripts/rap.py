"""rap-story-video 总入口。在技能根目录运行，不确定进度时用 next。

  python scripts/rap.py doctor                         查环境
  python scripts/rap.py new   <作品目录> [--example]   建一个作品（--example 带一份写好的样例）
  python scripts/rap.py check <作品目录>               查词：字数、押韵、句尾落点，出能跟着念的格子谱
  python scripts/rap.py sing  <作品目录>               出「唱」和「配乐」的提示词，一个人一份
  python scripts/rap.py gen   <作品目录> whole|voice|bed|clip …   有接口就直接生成（会花钱，先问用户）
  python scripts/rap.py song  <作品目录> [--first 秒]  把几个人的歌按小节拼好
  python scripts/rap.py board <作品目录>               出分镜表和画图、动起来、换场的提示词
  python scripts/rap.py lips  <作品目录>               量每段视频里角色说话的口型，好对到歌上
  python scripts/rap.py film  <作品目录> [--height 1080] [--fps 30]   出成片
  python scripts/rap.py next  <作品目录>               不知道做到哪了就跑它
"""
import argparse, json, importlib.util, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
SKILL = Path(__file__).resolve().parent.parent


def doctor(a):
    ok = True
    print("写词、查词、出提示词：现在就能用，什么都不用装\n拼歌、出片还要这些：")
    for m, p, why in (("numpy", "numpy", "拼歌、出片"), ("scipy", "scipy", "量速度"), ("PIL", "pillow", "出片")):
        h = importlib.util.find_spec(m)
        ok &= bool(h)
        print(("✓ " if h else "✗ ") + f"{p}（{why}）" + ("" if h else f"   装：python -m pip install {p}"))
    for t in ("ffmpeg", "ffprobe"):
        h = shutil.which(t)
        ok &= bool(h)
        print(("✓ " if h else "✗ ") + t + ("" if h else "   装：https://ffmpeg.org/download.html"))
    for key, mod, why in (("demucs_python", "demucs", "把人声从鼓点里分出来。没有也能做，声音会脏一点"), ("python", "torch", "自动对齐还需要 transformers"), ("python", "transformers", "自动听出每个字在第几秒。没有就用剪映导出字幕代替")):
        py = common.cfg(key) or common.cfg("python") or sys.executable
        try:
            h = subprocess.run([py, "-c", f"import importlib.util as u,sys;sys.exit(0 if u.find_spec('{mod}') else 1)"]).returncode == 0
        except OSError:
            print(f"· {mod}（可选）：无法启动配置的 Python，请检查 config.json 中的解释器路径（{key}）")
            continue
        print(("✓ " if h else "· ") + f"{mod}（可选：{why}）")
    h = importlib.util.find_spec("pypinyin")
    print(("✓ " if h else "· ") + "pypinyin（可选：多音字认得更准。没有就用自带的拼音表）")
    print("\n可以开工：rap.py new <作品目录>" + ("" if ok else "（做到拼歌之前，把打 ✗ 的装上）"))
    return 0 if ok else 1


def new(a):
    W = Path(a.work)
    if (W / "lyrics.md").exists():
        sys.exit(f"{W} 里已经有 lyrics.md 了，没有动它")
    W.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SKILL / "examples" / ("homework" if a.example else "blank") / "lyrics.md", W / "lyrics.md")
    print(f"建好了 {W}\n下一步：照 prompts/写词.md 把故事写进 lyrics.md，然后 rap.py check")


def nxt(a):
    W = Path(a.work)
    h = lambda *p: (W / Path(*p)).exists()
    if not h("lyrics.md"):
        print("rap.py new：先建作品")
    elif not h("grid.json") or (W / "grid.json").stat().st_mtime < (W / "lyrics.md").stat().st_mtime:
        print("rap.py check：词写好或改过了，查一遍")
    elif any(l["bad"] for l in json.loads((W / "grid.json").read_text(encoding="utf-8-sig"))["lines"]):
        print("词还没通过，请修改 lyrics.md 后重新运行 rap.py check")
    elif h("voice", "whole.mp3") and not (h("timing.json") and h("song.wav")):
        print("已有整首歌，运行 rap.py song")
    elif not h("sing", "whole.json") and not h("song.wav"):
        print("把 grid.html 给用户看、念一遍，点头以后 rap.py sing")
    elif not (h("timing.json") and h("song.wav")):
        D = common.parse(W)
        lack = [r for r in D["roles"] if any(l["role"] == r for l in D["lines"]) and not any(h("voice", r + e) for e in (".mp3", ".wav", ".m4a", ".flac"))]
        print("还缺：" + "、".join(f"voice/{r}.mp3" for r in lack) if lack else "rap.py song：歌齐了，拼起来")
    elif h("board.md") and not h("shots"):
        print("请填好 board.md 的画面和动作，再运行 rap.py board")
    elif not h("shots"):
        print("让用户听 song.wav，点头以后 rap.py board")
    else:
        for i in range(1, len(common.parse(W)["lines"]) + 1):
            if not h("clip", f"{i:02d}.mp4") and not any(h("pic", f"{i:02d}.{e}") for e in ("png", "jpg", "webp")):
                print(f"第 {i:02d} 句还缺画面，照 shots/ 提示词准备 pic/{i:02d}.png 或 clip/{i:02d}.mp4")
                return
        print("rap.py film：出片")


def lips(a):
    W, D = Path(a.work), common.parse(a.work)
    py = common.cfg("python") or sys.executable
    for l in D["lines"]:
        n = f"{l['no'] + 1:02d}"
        c = W / "clip" / f"{n}.mp4"
        if not c.exists():
            continue
        wav, tx, j = c.with_suffix(".wav"), c.with_suffix(".txt"), W / "clip" / f"{n}.words.json"
        try:
            common.ffmpeg("-i", c, "-vn", "-ac", 1, "-ar", 16000, wav)
        except subprocess.CalledProcessError:
            print(f"  {n}：这段没有声音，嘴只能按大概的快慢走")
            continue
        tx.write_text(l["text"], encoding="utf-8")
        r = subprocess.run([py, str(Path(__file__).parent / "align.py"), "--audio", str(wav), "--text", str(tx), "--out", str(j)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        wav.unlink()
        tx.unlink()
        print(f"  {n}：" + ("量好了" if r.returncode == 0 else "没量出来，" + r.stderr.strip()[-160:]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    for c in ("doctor", "new", "check", "sing", "gen", "song", "board", "lips", "film", "next"):
        p = sp.add_parser(c)
        if c != "doctor":
            p.add_argument("work")
        if c == "new":
            p.add_argument("--example", action="store_true")
        if c == "song":
            p.add_argument("--first", type=float, help="配乐第一拍在第几秒，自动找错了才写")
            p.add_argument("--bed-db", type=float, default=-18.0, help="配乐响度，越小越轻")
        if c == "film":
            p.add_argument("--height", type=int, default=1080)
            p.add_argument("--fps", type=int, default=30)
            p.add_argument("--font")
            p.add_argument("--jobs", type=int, default=3, help="同时渲几段，内存小就写 1")
            p.add_argument("--part", nargs=2, type=int, help=argparse.SUPPRESS)
        if c == "gen":
            p.add_argument("what", choices=["whole", "voice", "bed", "clip"])
            p.add_argument("name", nargs="?", help="voice 写角色名，clip 写句子编号（01）")
            p.add_argument("--api", required=True, choices=["elevenlabs", "gemini"])
            p.add_argument("--key-file", help="存密钥的文件；不写就读环境变量 ELEVENLABS_API_KEY / GEMINI_API_KEY")
    a = ap.parse_args()
    if a.cmd in ("song", "film"):
        common.need("numpy")
        common.need("scipy")
    if a.cmd == "check":
        from check import check
        return check(a.work)
    if a.cmd == "sing":
        from sing import sing
        return sing(a.work)
    if a.cmd == "gen":
        from gen import gen
        return gen(a)
    if a.cmd == "song":
        from song import song
        return song(a.work, a.first, a.bed_db)
    if a.cmd == "board":
        from board import board
        return board(a.work)
    if a.cmd == "film":
        common.need("PIL", "pillow")
        from film import film
        return film(a.work, a.height, a.fps, font=a.font, jobs=a.jobs, part=tuple(a.part) if a.part else None)
    return {"doctor": doctor, "new": new, "lips": lips, "next": nxt}[a.cmd](a)


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except json.JSONDecodeError as e:
        sys.exit(f"JSON 格式有误，请检查第 {e.lineno} 行第 {e.colno} 列")
    except FileNotFoundError as e:
        sys.exit(f"找不到文件：{e.filename}，请核对路径和上一步的输出")
    except subprocess.CalledProcessError:
        sys.exit("媒体处理失败，请检查音视频文件是否完整、格式是否支持")
