"""Etapa 5: monta o vídeo longo com FFmpeg.

Cada imagem vira um clipe com zoom ou deslocamento suave (efeito Ken Burns).
Depois junta os clipes, a narração, a música (opcional) e as legendas.
"""
from __future__ import annotations

import random
import subprocess
from pathlib import Path

from .config import ROOT, Channel


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    subprocess.run(cmd, check=True, cwd=cwd)


def _motion(kind: str, zoom: float, frames: int) -> str:
    if kind == "in":
        z = f"1+({zoom}-1)*on/{frames}"
        x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif kind == "out":
        z = f"{zoom}-({zoom}-1)*on/{frames}"
        x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif kind == "right":
        z = f"{zoom}"
        x, y = f"(iw-iw/zoom)*on/{frames}", "ih/2-(ih/zoom/2)"
    else:  # left
        z = f"{zoom}"
        x, y = f"(iw-iw/zoom)*(1-on/{frames})", "ih/2-(ih/zoom/2)"
    return f"z='{z}':x='{x}':y='{y}'"


def make_clip(img: Path, seconds: float, out: Path, channel: Channel, kind: str) -> Path:
    v = channel["visual"]
    fps, w, h = v["fps"], v["width"], v["height"]
    frames = max(int(round(seconds * fps)), 1)
    vf = (
        f"scale=iw*2:-1:flags=lanczos,"
        f"zoompan={_motion(kind, v['zoom'], frames)}:d={frames}:s={w}x{h}:fps={fps},"
        f"format=yuv420p"
    )
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(img), "-vf", vf,
          "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
          "-r", str(fps), str(out)])
    return out


def build_video(channel: Channel, images: list[list[Path]], durations: list[float],
                vdir: Path, narration: Path, subs: Path) -> Path:
    clips_dir = vdir / "clips"
    clips_dir.mkdir(exist_ok=True)
    kinds = ["in", "right", "out", "left"]
    rnd = random.Random(42)
    clip_paths = []
    for si, (imgs, dur) in enumerate(zip(images, durations), 1):
        imgs = imgs or []
        # garante pelo menos ~2,5 s por imagem
        n = max(1, min(len(imgs), int(dur // 2.5)))
        imgs = imgs[:n]
        per = dur / n
        for ii, img in enumerate(imgs, 1):
            out = clips_dir / f"s{si:02d}_{ii}.mp4"
            make_clip(img, per, out, channel, rnd.choice(kinds))
            clip_paths.append(out)

    listfile = clips_dir / "list.txt"
    listfile.write_text("".join(f"file '{p.name}'\n" for p in clip_paths), encoding="utf-8")
    silent = vdir / "video_silent.mp4"
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
          "-c", "copy", str(silent.resolve())], cwd=clips_dir)

    music = next(iter(sorted((ROOT / "music").glob("*.mp3"))), None)
    final = vdir / "final.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", silent.name, "-i", narration.name]
    if music:
        vol = channel["visual"].get("music_volume", 0.08)
        cmd += ["-stream_loop", "-1", "-i", str(music.resolve())]
        afilter = f"[2:a]volume={vol}[m];[1:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]"
        cmd += ["-filter_complex", afilter, "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-map", "0:v", "-map", "1:a"]
    # legendas com caminho relativo (evita problemas com C:\ no Windows)
    cmd += ["-vf", f"ass={subs.name}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-shortest", final.name]
    _run(cmd, cwd=vdir)
    return final
