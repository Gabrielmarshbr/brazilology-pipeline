"""Etapa 2: narração com voz de IA gratuita (Kokoro local ou Edge TTS).

Gera um WAV por seção em videos/<slug>/audio/ e devolve a duração de cada um.
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
import unicodedata
from pathlib import Path

import numpy as np
import soundfile as sf

from .config import Channel

SAMPLE_RATE = 24000


def _ipa(ps: str) -> str:
    # o Kokoro só conhece o til como acento separado (õ -> o + ̃) e o g fonético (ɡ)
    return unicodedata.normalize("NFD", ps).replace("g", "ɡ").replace("-", " ")


def _spoken(key: str, value: str, found: str, ipa: bool) -> str:
    """O que a voz recebe no lugar de `found` (o trecho do roteiro que casou com `key`)."""
    parts = re.findall(r"/[^/]+/|\S+", value.strip())
    if not any(p.startswith("/") for p in parts):
        return value  # grafia à inglesa (formato antigo)
    expanded = []
    for p in parts:
        expanded += [("/", x) for x in p[1:-1].split()] if p.startswith("/") else [("", p)]
    words = found.split()
    if len(words) != len(expanded):
        raise SystemExit(f"pronunciation.yaml: '{key}' tem {len(words)} palavra(s) e "
                         f"{len(expanded)} pronúncia(s); o número precisa bater.")
    if not ipa:  # Edge TTS não lê fonética: fica a palavra original
        return found
    return " ".join(f"[{w}](/{_ipa(ps)}/)" if kind else w for w, (kind, ps) in zip(words, expanded))


def apply_pronunciation(text: str, table: dict[str, str], ipa: bool = True) -> str:
    """Troca as palavras em português pela pronúncia brasileira (fonética IPA no formato de link
    do Kokoro: [Fordlândia](/fɔɾʤilˈɐ̃ʤjɐ/)). Tudo numa passada só, a frase mais longa primeiro,
    para "Rio de Janeiro" não virar "Rio" + "de" + "Janeiro" trocados duas vezes."""
    if not table:
        return text
    keys = sorted(table, key=len, reverse=True)
    lower = {k.lower(): k for k in keys}
    pat = re.compile(r"(?<![\w\[])(" + "|".join(re.escape(k) for k in keys) + r")(?![\w\]])",
                     re.IGNORECASE)
    def sub(m):
        key = lower[m.group(1).lower()]
        return _spoken(key, str(table[key]), m.group(1), ipa)
    return pat.sub(sub, text)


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
    kokoro = v.get("engine", "kokoro") != "edge"
    texts = [apply_pronunciation(s["narration"], channel.pronunciation, ipa=kokoro) for s in sections]
    if not kokoro:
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
