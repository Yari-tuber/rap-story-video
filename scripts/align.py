"""逐字强制对齐：已知歌词，在人声里找出每个字从哪一刻开始唱。rap.py song 会自动调用，一般不用手动跑。

用法:
    python align.py --audio 人声.wav --text 歌词.txt --out 对齐.words.json [--lang Chinese]
    python align.py --list 清单.json      # 一次对很多条，模型只加载一次：[{"audio": …, "text": …, "out": …}, …]

模型：Qwen3-ForcedAligner-0.6B（阿里通义，Apache-2.0，Hugging Face：Qwen/Qwen3-ForcedAligner-0.6B-hf），一次最多 5 分钟音频。
需要：torch、transformers（5.x）、numpy、ffmpeg。有 NVIDIA 显卡更快，没有也能用 CPU（慢一些）。
模型第一次会自动从 Hugging Face 下载约 1.8 GB；国内先设环境变量 HF_ENDPOINT=https://hf-mirror.com，
或者自己下好，在 ~/.rap-story-video/config.json 写 "aligner_model": "<模型文件夹>"。
输出：{"words": [{"text": 字, "start_time": 秒, "end_time": 秒}, ...]}，和 song.py 读的格式一样。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass

MODEL_ID = "Qwen/Qwen3-ForcedAligner-0.6B-hf"


def kept(ch):
    return ch == "'" or unicodedata.category(ch)[0] in ("L", "N")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio")
    ap.add_argument("--text")
    ap.add_argument("--out")
    ap.add_argument("--list")
    ap.add_argument("--lang", default="Chinese")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import cfg
    ap.add_argument("--model", default=os.environ.get("RAP_ALIGNER_MODEL") or cfg("aligner_model") or MODEL_ID)
    a = ap.parse_args()
    jobs = json.loads(Path(a.list).read_text(encoding="utf-8-sig")) if a.list else [dict(audio=a.audio, text=a.text, out=a.out)]
    if not all(j.get("audio") and j.get("text") and j.get("out") for j in jobs):
        ap.error("要写 --audio、--text、--out，或者 --list")
    import numpy as np
    ff = shutil.which("ffmpeg") or sys.exit("找不到 ffmpeg")
    import torch
    from transformers import AutoModelForTokenClassification, AutoProcessor
    cuda = torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 2.5e9      # 显存被别的程序占着就用 CPU，慢一点但不会崩
    dtype = torch.bfloat16 if cuda and torch.cuda.is_bf16_supported() else torch.float32
    dev = "cuda" if cuda else "cpu"
    print(f"加载对齐模型（{a.model}，{dev}）…", flush=True)
    proc = AutoProcessor.from_pretrained(a.model)
    model = AutoModelForTokenClassification.from_pretrained(a.model, dtype=dtype).to(dev).eval()
    for j in jobs:
        wav = np.frombuffer(subprocess.run([ff, "-v", "error", "-i", j["audio"], "-f", "f32le", "-ar", "16000", "-ac", "1", "-"],
                                           capture_output=True, check=True).stdout, "<f4").copy()
        dur = len(wav) / 16000
        if dur > 300:
            sys.exit(f"音频 {dur:.0f} 秒，对齐模型一次最多 5 分钟")
        text = Path(j["text"]).read_text(encoding="utf-8-sig")
        n_chars = sum(1 for c in text if kept(c))
        inputs, words = proc.prepare_forced_aligner_inputs(audio=wav, transcript=text, language=a.lang)
        inputs = inputs.to(dev, dtype)
        with torch.inference_mode():
            out = model(**inputs)
        items = proc.decode_forced_alignment(logits=out.logits, input_ids=inputs["input_ids"], word_lists=words,
                                             timestamp_token_id=model.config.timestamp_token_id)[0]
        res = [{"text": str(it.get("text", "")), "start_time": round(float(it["start_time"]), 3), "end_time": round(float(it["end_time"]), 3)} for it in items]
        got = sum(sum(1 for c in r["text"] if kept(c)) for r in res)
        if got != n_chars:
            print(f"⚠ 对齐出 {got} 个字，歌词里 {n_chars} 个字：歌词和唱的可能不完全一样", flush=True)
        Path(j["out"]).write_text(json.dumps({"model": a.model, "device": dev, "words": res}, ensure_ascii=False), encoding="utf-8")
        print(f"对齐了 {len(res)} 个字，{dur:.1f} 秒 → {j['out']}", flush=True)


if __name__ == "__main__":
    main()
