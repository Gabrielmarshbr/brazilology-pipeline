"""Etapa 2: narração com voz de IA gratuita (Kokoro local ou Edge TTS).

Gera um WAV por seção em videos/<slug>/audio/ e devolve a duração de cada um.
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from .config import Channel

SAMPLE_RATE = 24000


def apply_pronunciation(text: str, table: dict[str, str]) -> str:
    for word, spoken in sorted(table.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(re.escape(word), spoken, text, flags=re.IGNORECASE)
    return text


def _kokoro(texts: list[str], voice: str, speed: float, out_dir: Path) -> list[Path]:
    from kokoro import KPipeline

    pipe = KPipeline(lang_code="b" if voice.startswith("b") else "a")
    paths = []
    for i, text in enumerate(texts, 1):
        chunks, chars, times, pos, offset = [], [], [], 0, 0.0
        for res in pipe(text, voice=voice, speed=speed):
            a = np.asarray(res.audio) if res.audio is not None else np.zeros(1)
            for tok in res.tokens or []:
                # posição (em letras) e instante em que cada palavra começa: as legendas usam isso
                if tok.start_ts is not None:
                    chars.append(pos)
                    times.append(offset + tok.start_ts)
                pos += len(tok.text) + len(tok.whitespace or "")
            pos += 1
            offset += len(a) / SAMPLE_RATE
            chunks.append(a)
        audio = np.concatenate(chunks) if chunks else np.zeros(1)
        (out_dir / f"{i:02d}.json").write_text(json.dumps(
            {"chars": chars, "times": [round(x, 3) for x in times], "total": pos, "end": round(offset, 3)}))
        pause = np.zeros(int(SAMPLE_RATE * 0.35), dtype=audio.dtype)  # respiro entre seções
        p = out_dir / f"{i:02d}.wav"
        sf.write(p, np.concatenate([audio, pause]), SAMPLE_RATE)
        paths.append(p)
    return paths


def _edge(texts: list[str], voice: str, speed: float, out_dir: Path) -> list[Path]:
    import edge_tts

    rate = f"{int(round((speed - 1) * 100)):+d}%"

    async def one(i, text):
        mp3 = out_dir / f"{i:02d}.mp3"
        await edge_tts.Communicate(text, voice, rate=rate).save(str(mp3))
        wav = out_dir / f"{i:02d}.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-af", "apad=pad_dur=0.35",
             "-ar", str(SAMPLE_RATE), "-ac", "1", str(wav)],
            check=True,
        )
        mp3.unlink(missing_ok=True)
        return wav

    async def all_():
        return [await one(i, t) for i, t in enumerate(texts, 1)]

    return asyncio.run(all_())


def narrate(channel: Channel, sections: list[dict], out_dir: Path) -> list[float]:
    out_dir.mkdir(parents=True, exist_ok=True)
    v = channel["voice"]
    texts = [apply_pronunciation(s["narration"], channel.pronunciation) for s in sections]
    if v.get("engine", "kokoro") == "edge":
        paths = _edge(texts, v["edge_voice"], v.get("speed", 1.0), out_dir)
    else:
        paths = _kokoro(texts, v["kokoro_voice"], v.get("speed", 1.0), out_dir)
    return [sf.info(p).duration for p in paths]


def join_audio(out_dir: Path, target: Path) -> Path:
    """Junta os WAVs das seções num único arquivo de narração."""
    parts = sorted(out_dir.glob("[0-9][0-9].wav"))
    audio = np.concatenate([sf.read(p)[0] for p in parts])
    sf.write(target, audio, SAMPLE_RATE)
    return target
