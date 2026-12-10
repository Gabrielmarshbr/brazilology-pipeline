"""Etapa 4: legendas queimadas no vídeo (formato ASS).

Usa o texto exato do roteiro e distribui o tempo de cada seção pelo tamanho de cada trecho.
Como a voz de IA fala num ritmo constante, isso fica bem sincronizado sem precisar transcrever.
Nomes próprios e números aparecem destacados em dourado.
"""
from __future__ import annotations

import re
from pathlib import Path

from .config import Channel

PAUSE = 0.35  # mesmo respiro colocado no fim de cada seção em tts.py


def _ts(sec: float) -> str:
    h, rem = divmod(max(sec, 0), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _chunks(text: str, max_words: int) -> list[str]:
    """Quebra a narração em trechos curtos, respeitando a pontuação."""
    out = []
    for sentence in re.split(r"(?<=[.!?;:])\s+", text.strip()):
        words = sentence.split()
        while words:
            n = max_words
            if len(words) <= max_words + 2:
                n = len(words)
            else:
                for j in range(max_words, 2, -1):  # prefere quebrar depois de vírgula
                    if words[j - 1].endswith(","):
                        n = j
                        break
            out.append(" ".join(words[:n]))
            words = words[n:]
    return [c for c in out if c]


def _highlight(chunk: str, color: str, base: str) -> str:
    words = chunk.split()
    res = []
    for i, w in enumerate(words):
        core = w.strip(".,!?;:\"'()")
        hot = bool(re.search(r"\d", core)) or (i > 0 and core[:1].isupper() and len(core) > 2)
        res.append(f"{{\\c{color}}}{w}{{\\c{base}}}" if hot else w)
    return " ".join(res)


def _timed(text: str, chunks: list[str], tfile: Path) -> list[tuple] | None:
    """Usa o instante real de cada palavra (gravado pela voz Kokoro) para cada pedaço de legenda."""
    import json
    import numpy as np
    try:
        t = json.loads(tfile.read_text(encoding="utf-8"))
    except Exception:
        return None
    if len(t.get("chars", [])) < 3:
        return None
    total_orig = max(len(text), 1)
    out, off = [], 0
    for c in chunks:
        i = text.find(c, off)
        off = i if i >= 0 else off
        start = float(np.interp(off / total_orig * t["total"], t["chars"], t["times"]))
        out.append([start, c])
        off += len(c)
    res = []
    for k, (a, c) in enumerate(out):
        b = out[k + 1][0] if k + 1 < len(out) else t["end"]
        res.append((a, max(b, a + 0.3), c))
    return res


def events(sections: list[dict], durations: list[float], max_words: int = 6,
           timing_dir: Path | None = None) -> list[tuple]:
    """Lista de (início, fim, texto) para o vídeo inteiro."""
    out, t = [], 0.0
    for si, (sec, dur) in enumerate(zip(sections, durations), 1):
        speak = max(dur - PAUSE, 0.5)
        chunks = _chunks(sec["narration"], max_words)
        timed = _timed(sec["narration"], chunks, timing_dir / f"{si:02d}.json") if timing_dir else None
        if timed:
            out += [(t + a, t + min(b, speak), c) for a, b, c in timed]
            t += dur
            continue
        total = sum(len(c) for c in chunks) or 1
        cur = t
        for c in chunks:
            d = speak * len(c) / total
            out.append((cur, cur + d, c))
            cur += d
        t += dur
    return out


def write_ass(channel: Channel, evs: list[tuple], target: Path, width: int, height: int,
              fontsize: int, margin_v: int, t0: float = 0.0, t1: float = 1e9,
              chapters: list[tuple] | None = None) -> Path:
    v = channel["visual"]
    base, gold = v["subtitle_color"], v["highlight_color"]
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,{v['font']},{fontsize},{base},{base},&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,2,80,80,{margin_v},1
Style: Chapter,{v['font']},{int(fontsize * 0.7)},{base},{gold},&H00101010,&H64000000,-1,0,0,0,100,100,2,0,1,3,2,7,90,90,80,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for a, b, text in evs:
        if b <= t0 or a >= t1:
            continue
        lines.append(f"Dialogue: 0,{_ts(max(a, t0) - t0)},{_ts(min(b, t1) - t0)},Main,,0,0,0,,"
                     f"{_highlight(text, gold, base)}")
    for n, (a, title) in enumerate(chapters or [], 2):
        # "02 · TÍTULO" no canto superior esquerdo, entra e sai suavemente
        lines.append(f"Dialogue: 1,{_ts(a + 0.4)},{_ts(a + 4.4)},Chapter,,0,0,0,,"
                     f"{{\\fad(500,500)}}{{\\c{gold}}}{n:02d}{{\\c{base}}}  {title.upper()}")
    target.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return target


def build_ass(channel: Channel, sections: list[dict], durations: list[float], target: Path,
              timing_dir: Path | None = None) -> Path:
    v = channel["visual"]
    starts = [sum(durations[:i]) for i in range(len(durations))]
    chapters = [(starts[i], s["heading"]) for i, s in enumerate(sections) if i > 0]
    return write_ass(channel, events(sections, durations, timing_dir=timing_dir), target,
                     v["width"], v["height"], 64, 90,
                     chapters=chapters)
