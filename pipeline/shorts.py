"""Etapa 6: cortes verticais (Shorts, TikTok, Reels) a partir do vídeo longo.

Usa as seções marcadas como short_candidate no roteiro. A imagem fica num quadrado
no centro da tela, com fundo desfocado, e as legendas vêm maiores, pensadas para o celular.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from .config import Channel
from .subtitles import events, write_ass


def make_shorts(channel: Channel, sections: list[dict], durations: list[float],
                final: Path, vdir: Path) -> list[Path]:
    cfg = channel["shorts"]
    out_dir = vdir / "shorts"
    out_dir.mkdir(exist_ok=True)
    starts, t = [], 0.0
    for d in durations:
        starts.append(t)
        t += d

    picks = [i for i, s in enumerate(sections) if s.get("short_candidate")]
    if not picks:  # sem marcação: usa seções espalhadas pelo vídeo
        step = max(len(sections) // (cfg["count"] + 1), 1)
        picks = list(range(step, len(sections), step))
    picks = picks[: cfg["count"]]

    silent = (vdir / "video_silent.mp4").resolve()
    narration = (vdir / "narration.wav").resolve()
    evs = events(sections, durations, max_words=4, timing_dir=vdir / "audio")
    outs = []
    for n, i in enumerate(picks, 1):
        start, length, j = starts[i], durations[i], i + 1
        while length < cfg["min_seconds"] and j < len(durations):  # junta com a próxima seção
            length += durations[j]
            j += 1
        length = min(length, cfg["max_seconds"])
        ass = write_ass(channel, evs, out_dir / f"short_{n:02d}.ass", 1080, 1920, 80, 330,
                        t0=start, t1=start + length)
        vf = (
            "[0:v]split[a][b];"
            "[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:5[bg];"
            "[b]crop=ih:ih,scale=1080:1080[fg];"
            f"[bg][fg]overlay=0:380,ass={ass.name},format=yuv420p[v]"
        )
        out = out_dir / f"short_{n:02d}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error",
             "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(silent),
             "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(narration),
             "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
             "-c:a", "aac", "-b:a", "160k", "-shortest", out.name],
            check=True, cwd=out_dir,
        )
        outs.append(out)
    return outs
