"""分镜：一句词一张图。读 board.md，出每张图、每个动作、每次换场的提示词，放进 shots/。"""
import re
from pathlib import Path
from common import parse, units, finals
from talk import schedule

TPL = """# 分镜
<!-- 下面五行按你的故事改。一句词一行，画面写「谁，正在做什么，手里或旁边有什么」，写得出动作的才算画面。 -->
- 世界: {style}
- 场地: 一张桌子、一张背景纸，别的都不要。大留白
- 光: 一束柔光从左上打下来，影子软
- 不要: 文字、水印、多余的人、花哨的背景
- 背景色: 灰粉 #E3C4BC、雾蓝 #B9C9D6、灰绿 #BFCBB5、暖米黄 #EBD9B0、浅赭 #D9B08C、灰紫 #C5B8CC

| 句 | 角色 | 词 | 画面 | 动作 |
|---|---|---|---|---|
{rows}
"""


TALK = """# 分镜
<!-- 下面五行按你的故事改。一个镜头管两到五句：接着用上一个镜头的，「画面」写「同上」，动作空着。
     画面写「谁，正在做什么，手里或旁边有什么」；动作写清从头到尾怎么动，一两秒一个动作。 -->
- 世界: {style}
- 场地: 写一个真实的地方，早上还是晚上，窗外有什么
- 光: 一个主光源，写清从哪边来、什么颜色
- 不要: 文字、水印、多余的人
- 背景色: 不用

| 句 | 角色 | 词 | 画面 | 动作 |
|---|---|---|---|---|
{rows}
"""


def board(work):
    W, D = Path(work), parse(work)
    p = W / "board.md"
    if not p.exists():
        rows = "\n".join(f"| {l['no'] + 1:02d} | {l['role']} | {l['text']} |  |  |" for l in D["lines"])
        p.write_text((TALK if D["mode"] == "talk" else TPL).format(style=D["style"] or "（写画风：先写材质，再写人）", rows=rows), encoding="utf-8")
        print(f"建好了 {p}。把「画面」「动作」两栏填满，再运行一遍 rap.py board")
        return 0
    t = p.read_text(encoding="utf-8-sig")
    H = {k: (re.search(rf"-\s*{k}\s*[:：]\s*(.+)", t) or [0, ""])[1].strip() for k in ("世界", "场地", "光", "不要", "背景色")}
    pal = [c for c in re.split(r"\s*[、,，]\s*", H["背景色"]) if c] or ["灰粉 #E3C4BC", "雾蓝 #B9C9D6", "灰绿 #BFCBB5", "暖米黄 #EBD9B0", "浅赭 #D9B08C", "灰紫 #C5B8CC"]
    R = [[c.strip() for c in l.strip().strip("|").split("|")] for l in t.splitlines() if re.match(r"\s*\|\s*\d+", l)]
    same = lambda r: len(r) > 3 and r[3] in ("同上", "同上。")
    if D["mode"] == "talk" and R and same(R[0]):
        print("第 01 句没有上一个镜头，画面要自己写")
        return 1
    hole = [r[0] for r in R if len(r) < 5 or not r[3] or not (r[4] or same(r))]
    if hole:
        print("这几句的「画面」或「动作」还空着：" + "、".join(hole))
        return 1
    if len(R) != len(D["lines"]):
        print(f"board.md 有 {len(R)} 句，lyrics.md 有 {len(D['lines'])} 句，对不上")
        return 1
    for i, (row, line) in enumerate(zip(R, D["lines"]), 1):
        if row[:3] != [f"{i:02d}", line["role"], line["text"]]:
            print(f"请核对 board.md 第 {i:02d} 句的编号、角色和歌词，保持与 lyrics.md 一致")
            return 1
    O = W / "shots"
    O.mkdir(exist_ok=True)
    look = f"画风：{H['世界']}。场地：{H['场地']}。光：{H['光']}。横幅 16:9。画面里不要出现：{H['不要']}。画面最底下六分之一留空，给字幕用。"
    who = "；".join(f"{r}：{v['look'] or v['voice']}" for r, v in D["roles"].items())
    if any(not v["look"] for v in D["roles"].values()):
        print("· 有角色没写长相。在 lyrics.md 的角色行后面加一段：- 角色: 名字 | 嗓子 | 长相和衣服")
    (O / "00_定调图A.txt").write_text(f"画一张定调图，后面每一张都照着它画。所有角色站在一起，正面，全身，表情自然，互相比得出高矮。\n角色：{who}\n{look}\n先把材质画对：看得见纤维、纹路、厚度和接缝，像真的摆在桌上拍的。\n", encoding="utf-8")
    (O / "00_定调图B.txt").write_text(f"参考图是定调图 A。画同一批角色的近景，半身，侧一点，正在说话。脸、衣服、材质和参考图一模一样。\n{look}\n", encoding="utf-8")
    papers, rap = {}, [l for l in D["lines"] if l["kind"] == "rap"]
    if not rap:
        print("没有说唱词，请先运行 rap.py check")
        return 1
    for l in D["lines"]:                       # 开场喊的跟后面第一句同色，最后说的跟最后一句同色
        q = l if l["kind"] == "rap" else next((x for x in rap if x["no"] > l["no"]), rap[-1])
        l["paper"] = papers.setdefault(finals(q["text"])[-1], len(papers))
    if D["mode"] == "talk":
        return _talk(O, D, R, look, same)
    for l, r in zip(D["lines"], R):
        (O / f"{r[0]}_图.txt").write_text(f"参考图是两张定调图，角色的脸、衣服、材质必须和参考图一样。\n画面：{r[3]}\n{look}\n背景整块是{pal[l['paper'] % len(pal)]}，干净的一整片，参考图里的背景色不用管。\n", encoding="utf-8")
        n = len(units(l["text"]))
        (O / f"{r[0]}_动.txt").write_text(f"镜头固定不动。{r[4]}。\n{l['role']}看着对方，用普通话把这句话亲口说一遍，语速快，口型清楚：「{l['text']}」。说完嘴闭上，表情停一下。\n别的东西不动，不要字幕，不要背景音乐，不要新的人物，材质保持不变。时长 {max(4, round(n / 4))} 秒。\n", encoding="utf-8")
    for a, b, x, y in zip(R, R[1:], D["lines"], D["lines"][1:]):
        how = "旧的道具顺着台面滑出去，新的背景从上面放下来，新的道具滑进来" if x["paper"] != y["paper"] else "背景不变，旧的道具往左滑出去，新的道具从右边滑进来"
        (O / f"{a[0]}-{b[0]}_换场.txt").write_text(f"首帧是上一幕的最后一张，尾帧是下一幕的第一张。像换舞台布景一样换过去：{how}。镜头固定不动，不要闪，不要叠化，不要融化变形。3 秒。\n", encoding="utf-8")
    print(f"出好了 {len(R)} 句的提示词，在 {O}\n  先出 00_定调图A、00_定调图B，你点头以后，后面每一张都把这两张当参考图带上\n  图存成 pic/01.png、pic/02.png……；视频存成 clip/01.mp4……；换场提示词可供外部剪辑使用，film 自动做转场")
    print("只有图也能出片，先看看节奏：rap.py film")
    return 0


def _talk(O, D, R, look, same):
    """说着吵：一个镜头管几句。动作提示词把真的会出的毛病都先堵上。"""
    sh = []
    for l, r in zip(D["lines"], R):
        if same(r):
            sh[-1][1].append(l)
        else:
            sh.append((r, [l]))
    P, _, _ = schedule(D)
    st = lambda l: P[l["no"]].get("a", P[l["no"]].get("tail", 0) - len(units(l["text"])) * .145)
    for k, (r, L) in enumerate(sh):
        nx = D["lines"][L[-1]["no"] + 1] if L[-1]["no"] + 1 < len(D["lines"]) else None
        d = max(1.0, (st(nx) if nx else st(L[-1]) + 2.5) - st(L[0]))
        who = list(dict.fromkeys(l["role"] for l in L))
        rest = [x for x in D["roles"] if x not in who]
        (O / f"{r[0]}_图.txt").write_text(f"参考图是两张定调图，角色的脸、衣服、材质必须和参考图一样。\n画面：{r[3]}\n{look}\n", encoding="utf-8")
        t = f"画风和首帧完全一样，人物的五官、发型、衣服从头到尾不变，衣服裤子始终穿得好好的。固定机位，镜头不要晃。\n{r[4]}。\n"
        t += "；".join(f"{w}从第一秒到最后一秒一直在说话，嘴巴一个字一个字清楚地张合，不要闭嘴停下" for w in who) + "。" + (f"{'、'.join(rest)}要是在画面里，不说话，只有表情反应。" if rest else "") + "\n"
        t += f"不要变成三维，不要出现文字，不要多出人来。\n\n（这个镜头在成片里约 {d:.1f} 秒，视频出 {min(10, max(3, int(d + 1.2)))} 秒，留点余量。说的是：{'；'.join(l['text'] for l in L)}）\n"
        (O / f"{r[0]}_动.txt").write_text(t, encoding="utf-8")
    print(f"{len(D['lines'])} 句，{len(sh)} 个镜头，提示词在 {O}\n  先出 00_定调图A、00_定调图B，用户点头以后，后面每一张都把这两张当参考图带上\n  图存成 pic/{sh[0][0][0]}.png……，视频存成 clip/{sh[0][0][0]}.mp4……（编号就是文件名开头那两位）\n只有图也能出片，先看看节奏：rap.py film")
    return 0
