# rap-story-video

把任何一个故事做成句句押韵的中文说唱短片。Claude Code、Codex、DeepSeek 这类能读文件、能跑命令的 AI 都能用。

**原理就一句：同一个音，每次都落在同一个位置。** 一小节 16 格，一个字占一格，每句最后一个字押韵，并且压在第 13 格的军鼓上。

## 怎么用

把这个文件夹放进你的 AI 工具的 skills 目录。会用 git 的，一条命令：

```sh
# Claude Code
git clone https://github.com/Yari-tuber/rap-story-video ~/.claude/skills/rap-story-video
# Codex
git clone https://github.com/Yari-tuber/rap-story-video ~/.codex/skills/rap-story-video
```

不会用 git：点页面右上角绿色的 Code → Download ZIP，解压后把文件夹改名叫 `rap-story-video`，放进去就行。嫌麻烦，也可以直接把这个网址发给你的 AI，说一句「帮我装上这个 skill」。

装好以后，说一句话：

> 用 rap-story-video，讲讲蚊子为什么专咬我，人和蚊子吵架，剪纸画风。

它会先把词写好、一句句查过，再给你一张能跟着鼓点念的格子谱。你点头，它才往下出歌、出图、出片。

不会装也没关系：打开 `prompts/写词.md`，整段复制给任何一个 AI，就能写出押韵的词。

## 换个故事、换种画风，只改那一句

![水墨、黏土、版画、刺绣，四条都是它做的](examples/four-styles.jpg)

| 你说的那一句 | 写好的词 |
|---|---|
| 让悟空和唐僧吵一架，水墨风格 | `examples/ink-wukong` |
| 让我和猫吵一架，黏土风格 | `examples/clay-cat` |
| 让我和闹钟吵一架，版画风格 | `examples/woodcut-clock` |
| 让我和冰箱吵一架，刺绣风格 | `examples/embroidery-fridge` |

一共备了十一种画风，每种怎么写材质都在 `references/画风.md`。

## 要准备什么

- Python 3.10 以上。**写词、查词、出提示词这几步，装好 Python 就能用，别的什么都不用装**
- 要拼歌、出片，再装：`python -m pip install numpy scipy pillow`；`pypinyin` 可选，装了多音字认得更准
- ffmpeg 和 ffprobe（加入 PATH，出片用 libx264、AAC），系统需有中文字体，也可以给 film 加 `--font "字体文件路径"`
- 可选：`demucs`（把人声分干净）、`torch transformers`（自动听出每个字在第几秒；没有就用剪映导出字幕代替）
- 出歌：海绵音乐、Suno 的网页都行；有 ElevenLabs 或谷歌 AI Studio 的密钥可以自动出
- 出图、动起来：任何画图、图生视频的工具

## 先在本地试跑

在包含本 README 的目录运行。作品单独放在技能目录外，路径带空格时保留引号。

```sh
python scripts/rap.py doctor
python scripts/rap.py new "../我的 试片" --example
python scripts/rap.py check "../我的 试片"
python scripts/rap.py next "../我的 试片"
python scripts/rap.py sing "../我的 试片"
```

打开作品里的 `grid.html` 跟读。`sing` 只写提示词。去掉 `--example` 可新建占位模板，请替换其中两句。样例只带词，配图合集用于参考。

已有与歌词对应的整首歌时，在作品里建 `voice/`，放入 `whole.mp3` 和 `whole.words.json`（或 UTF-8 的 `whole.srt`）。这样可跳过模型下载。逐字格式和完整步骤见 [SKILL.md](SKILL.md)。没有时间文件时，自动对齐和分轨可能下载模型。

```sh
python scripts/rap.py song "../我的 试片"
python scripts/rap.py board "../我的 试片"
# 填好 board.md 的画面和动作，再运行一次
python scripts/rap.py board "../我的 试片"
# 每句准备一张图，依次放到 pic/01.jpg、pic/02.jpg……（喊和说也算）
python scripts/rap.py film "../我的 试片"
```

默认输出作品里的 `成片_1080p.mp4`。同分辨率重跑会覆盖成片，想留旧版请先改名。

## 你要做的三件事

故事你来定，词你念一遍，歌你听一遍。它守得住规矩，判断不了好不好笑。

## 测过什么，没测过什么

- 测过：Windows 11；ElevenLabs `music_v2_5` 整首连唱带配（一男一女分得开，一大一小会混）；谷歌 Lyria 4 一人一首再拼；只有图的成片。
- 没测过：Suno、海绵音乐的网页提示词是照同样的规矩写的，没有逐个平台实测；macOS、Linux 没跑过。

## 来源

- 逐字对齐用 Qwen3-ForcedAligner-0.6B（阿里通义，Apache-2.0）；分人声用 Demucs（Meta，MIT）。
- `scripts/pinyin.json` 是从 pypinyin（MIT）导出的单字拼音表。
- 作者：亚里（Yari-tuber），MIT 许可。
