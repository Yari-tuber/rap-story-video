"""有接口的话，直接出歌、出配乐、让图动起来。会花用户的钱，运行前先告诉他大概多少。"""
import base64, json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path

G = "https://generativelanguage.googleapis.com/v1beta/"


def key(api, f):
    k = Path(f).read_text(encoding="utf-8-sig").strip() if f else os.environ.get({"elevenlabs": "ELEVENLABS_API_KEY", "gemini": "GEMINI_API_KEY"}[api], "")
    return k or sys.exit("没有密钥。把密钥存进一个文件，加 --key-file <文件>；不要写进作品目录，也不要贴在对话里")


def call(url, head, body=None, raw=False):
    r = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json", **head})
    try:
        with urllib.request.urlopen(r, timeout=600) as f:
            d = f.read()
            return d if raw else json.loads(d)
    except urllib.error.HTTPError as e:
        sys.exit(f"接口报错 {e.code}，请检查授权、额度和请求参数")


def find(o, typ):
    if isinstance(o, dict):
        if o.get("type") == typ and (o.get("data") or o.get("uri")):
            return o
        o = list(o.values())
    if isinstance(o, list):
        for x in o:
            if r := find(x, typ):
                return r
    return None


def keep(p, data):
    """不覆盖上一版：旧的改名留着，好回头挑。"""
    p.parent.mkdir(exist_ok=True)
    if p.exists():
        i = 1
        while (q := p.with_name(f"{p.stem}_旧{i}{p.suffix}")).exists():
            i += 1
        p.rename(q)
    p.write_bytes(data)
    print("存好了", p)


def gen(a):
    W, k, t = Path(a.work), key(a.api, a.key_file), time.time()
    gh = {"x-goog-api-key": k, "Api-Revision": "2026-05-20"}
    if a.what == "take":
        if a.api != "elevenlabs" or not a.name or not a.voice:
            sys.exit("用法：rap.py gen <作品目录> take <组名> --api elevenlabs --voice <声音编号> [--takes 4]，组名看 say/组.json")
        from talk import TAG, _read, _sub
        p = W / "say" / "组.json"
        g = next((q for q in json.loads(p.read_text(encoding="utf-8")) if q["id"] == a.name), None) if p.exists() else None
        if not g:
            sys.exit(f"say/组.json 里没有「{a.name}」，先运行 rap.py say，再照里面的组名写")
        text = (a.tag if a.tag is not None else TAG if g["kind"] == "rap" else "") + " " + _sub(g["text"], _read(W))
        (W / "take").mkdir(exist_ok=True)
        i = 1
        for _ in range(a.takes):                        # 接着往后编号，不覆盖录过的
            while (W / "take" / f"{a.name}_{i}.mp3").exists():
                i += 1
            keep(W / "take" / f"{a.name}_{i}.mp3", call(f"https://api.elevenlabs.io/v1/text-to-speech/{a.voice}?output_format=mp3_44100_128", {"xi-api-key": k}, dict(text=text.strip(), model_id="eleven_v4", voice_settings=dict(stability=.5)), raw=True))
    elif a.what == "whole":
        if a.api != "elevenlabs":
            sys.exit("整首现在只接了 ElevenLabs")
        plan = json.loads((W / "sing" / "whole.json").read_text(encoding="utf-8-sig"))
        keep(W / "voice" / "whole.mp3", call("https://api.elevenlabs.io/v1/music", {"xi-api-key": k}, dict(model_id="music_v2_5", composition_plan=plan), raw=True))
        (W / "voice" / "whole.words.json").unlink(missing_ok=True)
    elif a.what in ("voice", "bed"):
        if a.what == "voice" and not a.name:
            sys.exit("voice 后面写角色名")
        out = W / "voice" / f"{a.name if a.what == 'voice' else 'bed'}.mp3"
        src = W / "sing" / (f"{a.name}.txt" if a.what == "voice" else "score.txt")
        if a.what == "bed" and (W / "say" / "配乐.txt").exists():
            src = W / "say" / "配乐.txt"
        if not src.exists():
            sys.exit(f"找不到 {src}，先运行 rap.py sing")
        if a.api == "gemini":
            v = find(call(G + "interactions", gh, dict(model="lyria-4", input=src.read_text(encoding="utf-8-sig"))), "audio")
            if not v or not v.get("data"):
                sys.exit("没出声音，换个说法再试一次")
            keep(out, base64.b64decode(v["data"]))
        else:
            sj = W / "sing" / "score.json"
            talk_bed = W / "say" / "配乐.txt"
            body = dict(model_id="music_v2_5", prompt=talk_bed.read_text(encoding="utf-8").split("（贴到")[0], music_length_ms=36000) if a.what == "bed" and talk_bed.exists() else dict(model_id="music_v2_5", composition_plan=json.loads(sj.read_text(encoding="utf-8-sig"))) if a.what == "bed" else dict(model_id="music_v2_5", prompt=src.read_text(encoding="utf-8-sig"), music_length_ms=40000)
            keep(out, call("https://api.elevenlabs.io/v1/music", {"xi-api-key": k}, body, raw=True))
        for old in (W / "voice" / f"{out.stem}.words.json",):       # 换了新歌，旧的逐字时间作废
            if old.exists():
                old.unlink()
    else:
        if a.api != "gemini" or not re.fullmatch(r"\d\d(-\d\d)?", a.name or ""):
            sys.exit("用法：rap.py gen <作品目录> clip 01 --api gemini（换场写 01-02）")
        im = lambda f: dict(type="image", data=base64.b64encode(f.read_bytes()).decode(), mime_type="image/png" if f.suffix == ".png" else "image/jpeg")
        pic = lambda n: next((W / "pic" / f"{n}{e}" for e in (".png", ".jpg") if (W / "pic" / f"{n}{e}").exists()), None) or sys.exit(f"没有 pic/{n}.png")
        two = "-" in a.name
        text = (W / "shots" / f"{a.name}_{'换场' if two else '动'}.txt").read_text(encoding="utf-8-sig")
        body = dict(model="gemini-omni-1.2-flash", input=[*(im(pic(n)) for n in a.name.split("-")), dict(type="text", text=text)],
                    response_format=dict(type="video", aspect_ratio="16:9", resolution="1080p", duration="4s", delivery="uri"), generation_config=dict(video_config=dict(task="image_to_video")))
        v = find(call(G + "interactions", gh, body), "video") or sys.exit("没出片，换个说法再试一次")
        if v.get("data"):
            d = base64.b64decode(v["data"])
        else:
            i = re.search(r"files/([^:?/]+)", v["uri"]).group(1)
            for _ in range(90):
                s = call(G + "files/" + i, gh).get("state")
                if s == "ACTIVE":
                    break
                if s == "FAILED":
                    sys.exit("片子处理失败，再试一次")
                time.sleep(2)
            d = call(G + f"files/{i}:download?alt=media", gh, raw=True)
        keep(W / "clip" / f"{a.name}.mp4", d)
    print(f"用了 {time.time() - t:.0f} 秒")
    return 0
