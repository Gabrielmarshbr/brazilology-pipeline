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


def events(sections: list[dict], durations: list[float], max_words: int = 6) -> list[tuple]:
    """Lista de (início, fim, texto) para o vídeo inteiro."""
    out, t = [], 0.0
    for sec, dur in zip(sections, durations):
        speak = max(dur - PAUSE, 0.5)
        chunks = _chunks(sec["narration"], max_words)
        total = sum(len(c) for c in chunks) or 1
        cur = t
        for c in chunks:
            d = speak * len(c) / total
            out.append((cur, cur + d, c))
            cur += d
        t += dur
    return out


def write_ass(channel: Channel, evs: list[tuple], target: Path, width: int, height: int,
              fontsize: int, margin_v: int, t0: float = 0.0, t1: float = 1e9) -> Path:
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

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for a, b, text in evs:
        if b <= t0 or a >= t1:
            continue
        lines.append(f"Dialogue: 0,{_ts(max(a, t0) - t0)},{_ts(min(b, t1) - t0)},Main,,0,0,0,,"
                     f"{_highlight(text, gold, base)}")
    target.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return target


def build_ass(channel: Channel, sections: list[dict], durations: list[float], target: Path) -> Path:
    v = channel["visual"]
    return write_ass(channel, events(sections, durations), target, v["width"], v["height"], 64, 90)
