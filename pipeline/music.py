"""Trilha de fundo automática.

Escolhe 2 ou 3 faixas do Kevin MacLeod (incompetech.com, licença CC BY 4.0: pode usar em vídeo
monetizado, com crédito na descrição) de acordo com o clima do vídeo (campo "music_mood" do roteiro),
baixa uma vez para music/library/, junta com transições suaves e devolve um arquivo do tamanho exato
da narração. Se você colocar seus próprios .mp3 na pasta music/, eles têm prioridade.
"""
from __future__ import annotations

import json
import random
import subprocess
import urllib.parse
from pathlib import Path

import requests

from .config import ROOT

BASE = "https://incompetech.com/music/royalty-free/mp3-royaltyfree/"
UA = {"User-Agent": "Mozilla/5.0 (BrazilologyPipeline)"}

# Clima -> faixas. Para trocar ou acrescentar, use o título exato do incompetech.com.
LIBRARY: dict[str, list[str]] = {
    "documentary": ["Long Note Two", "Floating Cities", "Thinking Music", "Investigations",
                    "Comfortable Mystery 4", "Echoes of Time v2"],
    "mystery": ["Lightless Dawn", "Echoes of Time v2", "Hidden Agenda", "Comfortable Mystery 4",
                "Peaceful Desolation", "Spacial Harvest"],
    "epic": ["Impact Prelude", "Crossing the Chasm", "Ascending the Vale", "Despair and Triumph",
             "Sovereign Quarter"],
    "nature": ["Dreams Become Real", "Healing", "Clean Soul", "Meditation Impromptu 02",
               "Gymnopedie No 1"],
    "brazilian": ["Bossa Antigua", "Samba Isobel", "Inspired", "Wholesome", "Heartwarming"],
    "tense": ["Volatile Reaction", "Dark Walk", "Day of Chaos", "Lightless Dawn"],
}
MOODS = list(LIBRARY)
# volume final no padrão do YouTube: -14 LUFS, pico até -1,5 dB
LOUDNORM = "loudnorm=I=-14:TP=-1.5:LRA=11"
LICENSE = ("Licensed under Creative Commons: By Attribution 4.0 License "
           "http://creativecommons.org/licenses/by/4.0/")


def credit_lines(titles: list[str]) -> list[str]:
    """Texto de atribuição no formato que o incompetech pede."""
    return [f'"{t}" Kevin MacLeod (incompetech.com) — {LICENSE}' for t in titles]


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True)
    return float(json.loads(out.stdout)["format"]["duration"])


def _download(title: str) -> Path | None:
    lib = ROOT / "music" / "library"
    lib.mkdir(parents=True, exist_ok=True)
    target = lib / f"{title}.mp3"
    if target.exists() and target.stat().st_size > 100_000:
        return target
    try:
        r = requests.get(BASE + urllib.parse.quote(title) + ".mp3", headers=UA, timeout=120)
        r.raise_for_status()
        if len(r.content) < 100_000:
            return None
        target.write_bytes(r.content)
        return target
    except Exception as e:
        print(f"  Não consegui baixar a música '{title}': {e}")
        return None


def choose(mood: str, slug: str, seconds: float) -> list[tuple[str | None, Path]]:
    """Devolve [(título, arquivo)] que somam pelo menos `seconds`. Título None = música sua."""
    own = sorted((ROOT / "music").glob("*.mp3"))
    if own:
        return [(None, p) for p in own]
    titles = list(LIBRARY.get(mood) or LIBRARY["documentary"])
    random.Random(slug).shuffle(titles)  # mesma escolha toda vez para o mesmo vídeo
    picked, total = [], 0.0
    for t in titles:
        path = _download(t)
        if not path:
            continue
        picked.append((t, path))
        total += _duration(path)
        if total >= seconds + 10 or len(picked) == 3:
            break
    return picked


def make_bed(mood: str, slug: str, seconds: float, out: Path) -> list[str]:
    """Cria `out` (wav) com a trilha do tamanho da narração. Devolve os títulos usados (para os créditos)."""
    tracks = choose(mood, slug, seconds)
    if not tracks:
        return []
    xf = 4  # segundos de transição entre faixas
    # repete a lista de faixas até cobrir a narração inteira
    playlist, total, i = [], 0.0, 0
    while total < seconds + 5 and i < 30:
        t = tracks[i % len(tracks)]
        playlist.append(t)
        total += _duration(t[1]) - (xf if i else 0)
        i += 1
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for _, p in playlist:
        cmd += ["-i", str(p)]
    chain, last = "", "[0:a]"
    for k in range(1, len(playlist)):
        lbl = f"[x{k}]"
        chain += f"{last}[{k}:a]acrossfade=d={xf}:c1=tri:c2=tri{lbl};"
        last = lbl
    fade_out = max(0.0, seconds - 5)
    chain += (f"{last}atrim=0:{seconds:.2f},asetpts=PTS-STARTPTS,"
              f"afade=t=in:d=3,afade=t=out:st={fade_out:.2f}:d=5[bed]")
    cmd += ["-filter_complex", chain, "-map", "[bed]", "-ar", "44100", "-ac", "2", str(out)]
    subprocess.run(cmd, check=True)
    return [t for t, _ in tracks if t]


def mix_filter(voice: str, music: str, volume: float) -> str:
    """Filtro FFmpeg: música baixa que abaixa ainda mais quando a narração fala (ducking)."""
    return (f"{music}volume={volume}[m];"
            f"{voice}asplit=2[v1][v2];"
            f"[m][v2]sidechaincompress=threshold=0.03:ratio=6:attack=30:release=600[duck];"
            f"[v1][duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,{LOUDNORM}[a]")


def _whoosh() -> Path:
    """Gera (uma vez) um 'whoosh' curto a partir de ruído filtrado: sem licença, sem download."""
    out = ROOT / "music" / "library" / "whoosh.wav"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "anoisesrc=d=1.4:c=pink:a=0.9:r=44100",
                        "-af", "highpass=f=250,lowpass=f=2800,afade=t=in:d=1.0:curve=exp,"
                               "afade=t=out:st=1.0:d=0.4,volume=2.5,alimiter=limit=0.9",
                        "-ac", "2", str(out)], check=True)
    return out


def add_whooshes(bed: Path, times: list[float]) -> None:
    """Coloca um whoosh em cada troca de capítulo (o pico cai exatamente na troca)."""
    if not times or not bed.exists():
        return
    w = _whoosh()
    tmp = bed.with_name("music_bed_tmp.wav")
    n = len(times)
    chain = f"[1:a]asplit={n}" + "".join(f"[w{i}]" for i in range(n)) + ";"
    for i, t in enumerate(times):
        ms = max(int((t - 1.0) * 1000), 0)
        chain += f"[w{i}]adelay={ms}|{ms}[d{i}];"
    chain += "[0:a]" + "".join(f"[d{i}]" for i in range(n)) + \
             f"amix=inputs={n + 1}:duration=first:normalize=0,alimiter=limit=0.95[out]"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(bed), "-i", str(w),
                    "-filter_complex", chain, "-map", "[out]", str(tmp)], check=True)
    tmp.replace(bed)
