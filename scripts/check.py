"""查词：字数、押韵、换人换韵、句尾落在第几格。出 grid.html（能照着鼓点念的格子谱）和 grid.json。"""
import html, json, sys
from pathlib import Path
from common import parse, units, finals, near, layout, SLOT, SAY

COL = {"a": "#C8664F", "an": "#4F7396", "ang": "#B98A2F", "i": "#5E8C61", "ai": "#A8628A", "ao": "#8A6BB0", "ou": "#3F8E8C",
       "en": "#6C7FB5", "eng": "#7A8B3C", "ong": "#B5703C", "u": "#6B6F78", "o": "#A05A5A", "e": "#5A8FA0", "ie": "#90743F",
       "ei": "#7C5E94", "ü": "#4E8B75", "zi": "#7F9A52", "er": "#777"}
name = lambda r: SAY.get(r, r)


def check(work):
    D = parse(work)
    if D["mode"] == "talk":
        import talk
        return talk.check(work, D)
    must, tip, rows = [], [], []
    rap = [l for l in D["lines"] if l["kind"] == "rap"]
    if len(rap) < 2:
        sys.exit("至少写两句说唱词，再来查")
    dens = density(rap)
    for l in D["lines"]:
        l["n"], l["rhyme"], l["grid"] = len(units(l["text"])), finals(l["text"])[-1], layout(l["text"])
        l["bad"], l["last"] = [], units(l["text"])[-1]
    for i, l in enumerate(rap):
        k = l["no"] + 1
        if l["n"] > SLOT:
            l["bad"].append(f"{l['n']} 个字，多了 {l['n'] - SLOT} 个，句尾会晚 {l['n'] - SLOT} 格")
        elif l["n"] < 9:
            l["bad"].append(f"只有 {l['n']} 个字，太空")
        elif l["n"] < 12:
            tip.append(f"第 {k} 句 {l['n']} 个字，偏少。12、13 个最稳，填不满就多留一拍停顿")
        if l["rhyme"] is None:
            l["bad"].append("句尾是英文或数字，认不出韵，换成汉字收尾")
        p = rap[i - 1] if i else None
        if p and p["rhyme"] == l["rhyme"] and p["last"] == l["last"] and p["role"] == l["role"]:
            l["bad"].append(f"和上一句都用「{l['last']}」收尾，同一个字不算押韵")
    # 一段 = 同一个段落里，同一个人连着唱的几句
    runs = []
    for l in rap:
        if runs and runs[-1][-1]["role"] == l["role"] and runs[-1][-1]["section"] == l["section"]:
            runs[-1].append(l)
        else:
            runs.append([l])
    for r in runs:
        if len(r) == 1:
            half = [f for f in finals(_half(r[0]["text"])) if f] if _half(r[0]["text"]) else []
            back = [q for q in runs if q is not r and q[0]["role"] == r[0]["role"] and near(q[0]["rhyme"] or "", r[0]["rhyme"] or "?")]
            if not back and not (half and near(half[-1], r[0]["rhyme"] or "?")):
                r[0]["bad"].append("这个人只唱这一句，没有别的句子跟它押。加一句，或者让前半句也押上")
            continue
        base = max((x["rhyme"] for x in r if x["rhyme"]), key=lambda q: sum(x["rhyme"] == q for x in r), default=None)
        for x in r:
            if x["rhyme"] and x["rhyme"] != base:
                if near(x["rhyme"], base):
                    tip.append(f"第 {x['no'] + 1} 句「{x['last']}」押 {name(x['rhyme'])}，这段押 {name(base)}，是近韵。能听，换个更准的更好")
                else:
                    x["bad"].append(f"「{x['last']}」是 {name(x['rhyme'])}，这一段押的是 {name(base)}，没押上")
    for a, b in zip(runs, runs[1:]):
        if a[0]["role"] != b[0]["role"] and a[-1]["rhyme"] == b[0]["rhyme"]:
            tip.append(f"第 {b[0]['no'] + 1} 句换人了，韵没换（都押 {name(b[0]['rhyme'])}）。换个韵，观众一听就知道换人说话")
    for l in rap:
        must += [f"第 {l['no'] + 1} 句（{l['role']}）{b}：{l['text']}" for b in l["bad"]]
    bar = 240 / D["bpm"]
    print(f"《{D['title']}》 {len(rap)} 句唱，{D['bars']} 小节，{D['bpm']:g} 拍，约 {D['bars'] * bar:.0f} 秒（不算说白）\n")
    for l in D["lines"]:
        if l["kind"] != "rap":
            print(f"{l['no'] + 1:>2}  {l['role']}（{'喊' if l['kind'] == 'shout' else '说'}）{l['text']}")
        else:
            print(f"{l['no'] + 1:>2}  {'✗' if l['bad'] else '✓'} {l['n']:>2} 字  句尾第 {l['grid'][-1][1]} 格  押 {name(l['rhyme'] or '?')}\t{l['role']}：{l['text']}")
    print()
    print(f"押韵密度：半句也押上 {dens[0]:.0%}，两个字一起押 {dens[1]:.0%}，同一个韵最长连押 {dens[2]} 个半句")
    if dens[0] < .7:
        tip.append("前半句的最后一个字也押上，听着才密。现在押上的半句不到七成")
    if dens[1] < .2:
        tip.append("两个字一起押的太少（开饭 / 排班、读书 / 糊涂）。很火的那几条有一两成，多一点更过瘾")
    for m in must:
        print("✗ 要改：" + m)
    for m in tip:
        print("· 建议：" + m)
    out = Path(work)
    (out / "grid.json").write_text(json.dumps(dict(title=D["title"], bpm=D["bpm"], lines=[{k: l[k] for k in ("no", "role", "kind", "text", "bar", "n", "rhyme", "grid", "bad")} for l in D["lines"]]), ensure_ascii=False, indent=1), encoding="utf-8")
    page(out / "grid.html", D)
    print(f"\n格子谱：{out / 'grid.html'}（双击打开，点「跟着鼓点念」）")
    print("结论：" + (f"✗ 还有 {len(must)} 处要改，改完 lyrics.md 再查一遍" if must else "✓ 通过。把格子谱给用户看，他念一遍、点了头，再运行：rap.py sing"))
    return 1 if must else 0


def density(rap):
    """半句押上的比例、双押的比例、同一个韵最长连几个半句。"""
    import re
    H = [f for l in rap for x in re.split(r"[，,。！!？?；;：:\s]+", l["text"]) if len(f := finals(x)) > 1]
    e, two = [f[-1] for f in H], [tuple(f[-2:]) for f in H]
    ok = [any(e[i] and e[j] and near(e[i], e[j]) for j in (i - 1, i + 1) if 0 <= j < len(e)) for i in range(len(e))]
    db = [None not in two[i] and any(two[i] == two[j] for j in range(max(0, i - 3), min(len(two), i + 4)) if j != i) for i in range(len(two))]
    if not H:
        return 0, 0, 0
    best = run = 1
    for a, b in zip(e, e[1:]):
        run = run + 1 if a and b and near(a, b) else 1
        best = max(best, run)
    return sum(ok) / len(ok), sum(db) / len(db), best


def _half(t):
    import re
    s = [x for x in re.split(r"[，,。！!？?；;：:\s]+", t) if x]
    return s[-2] if len(s) > 1 else ""


def page(path, D):
    rows, last = [], None
    for l in D["lines"]:
        if l["section"] != last:
            last = l["section"]
            rows.append(f'<div class="sec">{html.escape(last)}</div>')
        who = f'<div class="who">{html.escape(l["role"])}</div>'
        if l["kind"] != "rap":
            rows.append(f'<div class="row talk" data-at="{"" if l["bar"] is None else l["bar"] * 16}">{who}<div class="line">{html.escape(l["text"])}<i>{"喊出来，占一小节" if l["kind"] == "shout" else "音乐停了再说"}</i></div></div>')
            continue
        at = {k: (u, e) for u, k, e in l["grid"]}
        c = COL.get(l["rhyme"], "#777")
        cells = "".join(f'<b class="{"d " if k in (5, 13) else ""}{"end" if k in at and at[k][1] else ""}" data-k="{k}">{html.escape(at[k][0]) if k in at else ""}</b>' for k in range(1, max(16, max(at)) + 1))
        note = "；".join(l["bad"])
        rows.append(f'<div class="row{" bad" if l["bad"] else ""}" style="--c:{c}" data-at="{l["bar"] * 16}">{who}<div class="cells">{cells}</div><div class="tag">押 {html.escape(l["rhyme"] or "?")}<span>{l["n"]} 字</span></div>{f"<p>{html.escape(note)}</p>" if note else ""}</div>')
    _write(path, D, D["bars"], rows, "一行是一小节，一个字占一格。<em>金色两格是军鼓</em>，每句最后一个字要落在第二声军鼓上。颜色一样，就是押同一个韵。")


def _write(path, D, bars, rows, how):
    t = (Path(__file__).parent / "grid.tpl.html").read_text(encoding="utf-8-sig")
    path.write_text(t.replace("%TITLE%", html.escape(D["title"])).replace("%HOW%", how).replace("%BPM%", f'{D["bpm"]:g}').replace("%BARS%", str(bars)).replace("%ROWS%", "\n".join(rows)), encoding="utf-8")


def page_talk(path, D, P, H):
    """说着吵的格子谱：短句半小节、长句一小节，尾字砸在金色那一格。说白处音乐停，练习时跳过去。"""
    rows, last, at = [], None, 0
    for l in D["lines"]:
        if l["section"] != last:
            last = l["section"]
            rows.append(f'<div class="sec">{html.escape(last)}</div>')
        who = f'<div class="who">{html.escape(l["role"])}</div>'
        if l["kind"] != "rap":
            at += at // 8 % 2 * 8                       # 说完话从整小节再进
            rows.append(f'<div class="row talk" data-at="">{who}<div class="line">{html.escape(l["text"])}<i>音乐停了再说</i></div></div>')
            continue
        n, u = 8 * (l["size"] or 2), units(l["text"])
        end = n - 3                                     # 尾字在最后那声军鼓上
        cells = {end - i: c for i, c in enumerate(reversed(u))}
        lead = max(0, 1 - min(cells))                   # 字多的，开头几个字要抢在前一格里说
        c = COL.get(l["rhyme"], "#777")
        box = "".join(f'<b class="{"d " if k % 8 == 5 else ""}{"end" if k == end else ""}" data-k="{k}">{html.escape(cells.get(k, "")) if k > 1 or not lead else html.escape("".join(cells[j] for j in range(1 - lead, 2)))}</b>' for k in range(1, n + 1))
        note = "；".join(l["bad"])
        tone = "一二三四轻"[l["tone"] - 1] + "声" if l["tone"] else ""
        rows.append(f'<div class="row{" bad" if l["bad"] else ""}{" short" if n == 8 else ""}" style="--c:{c}" data-at="{at}">{who}<div class="cells">{box}</div><div class="tag">{html.escape(l["rhyme"] or "?")} {tone}<span>{l["n"]} 字</span></div>{f"<p>{html.escape(note)}</p>" if note else ""}</div>')
        at += n + 8 * l.get("rest", 0)
    _write(path, D, (at + 15) // 16, rows, "长句一行一小节，短句半小节。<em>金色格是军鼓</em>，每句最后一个字砸在上面，前面的字按平常说话的快慢说，不用一格一格卡。颜色一样，就是同一个韵、同一个声调。")
