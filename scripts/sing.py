"""词通过以后，给每个人单独出一份「唱」的提示词，再出一份配乐的。放进 sing/。"""
import json, re
from pathlib import Path
from common import parse, units

EN = "Dry solo Mandarin rap vocal, recorded close in a studio, almost a cappella: underneath there is only a very quiet, simple kick, rimshot snare on beats 2 and 4, and closed hi-hat to keep time. No bass, no piano, no other instruments, no reverb. Exactly {bpm:g} BPM, 4/4, constant tempo from start to end."


def sing(work):
    D, W = parse(work), Path(work)
    O = W / "sing"
    O.mkdir(exist_ok=True)
    sub = json.loads((W / "read.json").read_text(encoding="utf-8-sig")) if (W / "read.json").exists() else {}

    def rd(t):
        for a, b in sorted(sub.items(), key=lambda x: -len(x[0])):
            if a in t and len(units(a)) != len(units(b)):
                raise SystemExit(f"read.json 中「{a}」与「{b}」字数不同，替换前后要等长")
            t = t.replace(a, b)
        return t
    bar = 240 / D["bpm"]
    print("一个人单独唱一首。两个人放在一首里唱，AI 十有八九会唱成同一个嗓子。\n")
    for r, v in D["roles"].items():
        L = [l for l in D["lines"] if l["role"] == r]
        rap = [l for l in L if l["kind"] == "rap"]
        if not L:
            continue
        shout, say = [l for l in L if l["kind"] == "shout"], [l for l in L if l["kind"] == "say"]
        secs, body = [], []
        for l in rap:
            if not secs or secs[-1] != l["section"]:
                secs.append(l["section"])
                body.append(f"[Verse - {'the same voice, ' if len(secs) > 1 else ''}{re.sub(r'^[0-9]+ *', '', l['section'])}]")
            body.append(rd(l["text"]))
        sec = (len(rap) + 1) * bar + 6 * bool(say)
        n = sorted({len(units(l["text"])) for l in rap}) or [12]
        p = [EN.format(bpm=D["bpm"]), "",
             f"ONE voice only in the whole recording. The voice (described in Chinese): {v['voice'] or r}. The same person from the first word to the last. No second voice.", "",
             "DELIVERY: rhythmic talking with natural spoken Mandarin intonation, acted like a real person telling a story. No singing, no long notes, no autotune, no ad-libs, no doubling, no backing vocals.",
             f"FLOW: {n[0]}{'' if n[0] == n[-1] else f' to {n[-1]}'} syllables packed into every single bar ({bar:.1f} seconds per line). Never half-time. One lyric line = exactly one bar, line after line with no empty bars. The LAST syllable of each line hits exactly ON the beat-4 snare, then silence until the next bar.",
             f"FORM: one bar of drums, then the lines below straight through, each performed once, exactly as written, in this order. The whole recording is under {sec + 4:.0f} seconds." + (" He or she shouts one short sentence over the opening bar of drums." if shout else "") + (" After the last line the drums stop and the same voice speaks one sentence quietly in silence." if say else ""), ""]
        p += ["[Opening bar - shouted]"] * bool(shout) + [rd(l["text"]) for l in shout] + body + ["[Drums stop, spoken]"] * bool(say) + [rd(l["text"]) for l in say]
        (O / f"{r}.txt").write_text("\n".join(p) + "\n", encoding="utf-8")
        zh = [f"【风格】中文说唱，清唱感，只有很轻的底鼓、军鼓和踩镲打拍子，没有旋律乐器，没有混响，{D['bpm']:g} BPM。像说话一样的说唱，不唱旋律，不拖长音，不要和声，不要伴唱。",
              f"【声音】全曲只有一个人：{v['voice'] or r}。从头到尾都是同一个人。", "【唱法】一句唱满一小节，每句最后一个字落在第四拍的军鼓上，唱完停一下再接下一句。照歌词唱，不加字，不重复。", "【顺序】先打一小节鼓，再开始唱。" + ("第一句是在这一小节鼓上喊出来的，不是唱。" if shout else "") + ("全部唱完，鼓停，安静半秒，最后一句用平常说话的声音说出来，不要唱。" if say else "")]
        zh += [x for l in shout for x in ("", "[开场，喊]", rd(l["text"]))] + [("\n[说唱]" if x.startswith("[") else x) for x in body] + [x for l in say for x in ("", "[鼓停，说]", rd(l["text"]))]
        (O / f"{r}_中文版.txt").write_text("\n".join(zh).replace("\n\n\n", "\n\n") + "\n", encoding="utf-8")
        print(f"  {r}：{len(rap)} 句 → sing/{r}.txt（英文提示词）、sing/{r}_中文版.txt（贴到国内网页用）")
    S = []
    for l in D["lines"]:
        if l["bar"] is None:
            continue
        if not S or S[-1][0] != l["section"]:
            S.append([l["section"], 0])
        S[-1][1] += 1
    base = ["elegant modern hip-hop groove", "live band", "round upright bass", "tight dry drums", "crisp rimshot on 2 and 4", f"exactly {D['bpm']:g} BPM", "4/4, constant tempo", "instrumental only", "polished wide hi-fi studio mix", "full frequency range", "space in the middle for rap voices"]
    neg = ["vocals", "humming", "vocal chops", "harsh", "cheap MIDI", "busy lead melody", "vinyl crackle", "cartoon sound effects", "tempo change", "quiet intro", "corporate advertising music"]
    mood = json.loads((W / "mood.json").read_text(encoding="utf-8-sig")) if (W / "mood.json").exists() else {}
    ch = []
    for i, (s, n) in enumerate(S):
        m = mood.get(s, "同一个动机换个颜色，贴着这一段的情绪走")
        ch.append(dict(text=f"[Instrumental {i + 1}]\n{{{('full band from the very first downbeat, no intro; ' if i == 0 else '') + m + ('; last bar runs up to one tight full-band hit exactly on beat 4, then complete silence' if i == len(S) - 1 else '')}}}",
                       duration_ms=max(3000, round(n * bar * 1000)), positive_styles=base, negative_styles=neg, context_adherence="high"))
    ch.append(dict(text="[Outro]\n{one soft warm chord rings out}", duration_ms=3500, positive_styles=["single warm chord", "long natural decay", "instrumental only"], negative_styles=neg, context_adherence="high"))
    whole(D, O, mood, bar, rd, neg)
    (O / "score.json").write_text(json.dumps(dict(chunks=ch), ensure_ascii=False, indent=1), encoding="utf-8")
    zh = [f"纯音乐，没有人声，没有哼唱。{D['bpm']:g} BPM，4/4 拍，从头到尾一个速度，第一拍就进，没有前奏。真乐队：立式贝斯、干净的鼓、军鼓在 2、4 拍。中间留出人声的位置。", ""]
    k = 1
    for s, n in S:
        zh.append(f"第 {k}–{k + n - 1} 小节（{n * bar:.1f} 秒，{s}）：{mood.get(s, '（写这一段的情绪）')}")
        k += n
    zh.append("最后一小节第 4 拍，整个乐队一起砸一下，然后全停。安静一会儿，再留一个暖的尾和弦。")
    (O / "score.txt").write_text("\n".join(zh) + "\n", encoding="utf-8")
    print("  配乐：sing/score.json（ElevenLabs 分段谱）、sing/score.txt（贴到网页用）" + ("" if mood else "\n  · 先写 mood.json 再跑一遍，配乐会贴着剧情走：{\"段落名\": \"这一段的情绪和乐器\"}"))
    print("  整首：sing/whole.json（唱和配乐一次出，一男一女最合适）")
    print("\n整首歌放到 voice/whole.mp3；分开唱则每个人一条，文件名就是角色名（例：voice/儿子.mp3），配乐叫 voice/bed.mp3")
    print("下一步：已有歌就运行 rap.py song。也可用网页出歌，或确认费用后用 rap.py gen")


def whole(D, O, mood, bar, rd, neg):
    """整首一次出：谁唱谁单独一段，写死这段只有谁，韵脚让整个乐队一起砸。"""
    G = ["hard-hitting Mandarin Chinese comedy storytelling rap", "dry head-nodding boom bap with bouncy funk swing", f"exactly {D['bpm']:g} BPM, 4/4, constant tempo",
         "punchy syncopated kick, dry cracking snare on beats 2 and 4, crisp hi-hats", "bouncing round electric bass, short playful stabs, stop-time breaks between lines",
         "whole band hits together with the last word of every line", "polished wide hi-fi studio mix, vocals close, dry and very upfront",
         "rapid-fire sixteenth-note rap, syllables tightly packed, vocal used like percussion",
         "one lyric line per bar, last two syllables punched much louder exactly on the beat-4 snare, then a short gap of silence",
         "like a stand-up comedian telling a story, big contrast between muttered words and shouted punchlines"]
    no = ["melodic singing", "autotune", "long held notes", "harmonies", "doubled vocals", "backing vocals", "choir", "slow delivery", "half-time", "tempo change", "quiet intro", "muddy mix"]
    runs = []
    for l in D["lines"]:
        if runs and l["kind"] != "say" and runs[-1][0]["kind"] != "say" and runs[-1][0]["role"] == l["role"]:
            runs[-1].append(l)
        else:
            runs.append([l])
    ch, rap = [], [r for r in runs if r[0]["kind"] != "say"]
    for i, r in enumerate(runs):
        v = D["roles"][r[0]["role"]]["voice"]
        me, others = f"solo rapper, one person only: {v}", [f"voice of {k}: {q['voice']}"[:180] for k, q in D["roles"].items() if k != r[0]["role"]]
        if r[0]["kind"] == "say":
            ch.append(dict(text="[Spoken - alone, no music]\n{after a short pause, normal speaking voice, comic timing}\n" + rd(r[0]["text"]), duration_ms=max(3000, 1500 + len(units(r[0]["text"])) * 250),
                           positive_styles=[f"dry spoken voice in total silence: {v}", "comic timing, deadpan"], negative_styles=["music", "drums", "bass", "singing"] + others, context_adherence="low"))
            continue
        tx = [f"[Verse {i + 1}]"]
        for l in r:
            if l["kind"] == "shout":
                tx += ["{one bar of drums and bass, the voice shouts over it}", rd(l["text"]), "{rap starts}"]
            else:
                tx.append(rd(l["text"]))
        if mood.get(r[-1]["section"]):
            tx.insert(1, "{" + mood[r[-1]["section"]][:150] + "}")
        if r is rap[-1]:
            tx.append("{the whole band hits the last word and stops dead}")
        ch.append(dict(text="\n".join(tx), duration_ms=max(3000, round(len(r) * bar * 1000)), positive_styles=G + [me], negative_styles=no + others, context_adherence="high" if i == 0 else "low"))
    (O / "whole.json").write_text(json.dumps(dict(chunks=ch), ensure_ascii=False, indent=1), encoding="utf-8")
