"""Etapa 5: monta o vídeo longo com FFmpeg.

Cada imagem vira um clipe com zoom ou deslocamento suave (efeito Ken Burns); cada gráfico
(sXX_Y.gfx.json) é desenhado por pipeline/graphics.py.
Depois junta os clipes, a narração, a trilha automática (pipeline/music.py) e as legendas.
"""
from __future__ import annotations

import random
import subprocess
from pathlib import Path

from .config import ROOT, Channel
from .music import LOUDNORM, mix_filter as music_mix_filter


def remix_audio(channel: Channel, vdir: Path) -> Path:
    """Troca só o áudio do final.mp4 (narração + música), sem renderizar a imagem de novo: ~1 min."""
    final, tmp = vdir / "final.mp4", vdir / "final_tmp.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", final.name, "-i", "narration.wav"]
    bed = vdir / "music_bed.wav"
    if bed.exists():
        vol = channel["visual"].get("music_volume", 0.12)
        cmd += ["-i", bed.name, "-filter_complex", music_mix_filter("[1:a]", "[2:a]", vol),
                "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-filter_complex", f"[1:a]{LOUDNORM}[a]", "-map", "0:v", "-map", "[a]"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", tmp.name]
    _run(cmd, cwd=vdir)
    tmp.replace(final)
    return final


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    subprocess.run(cmd, check=True, cwd=cwd)


KINDS = ["in", "out", "pan_r", "pan_l", "tilt_d", "tilt_u", "in_tl", "in_tr", "diag"]


def _motion(kind: str, zoom: float, frames: int) -> str:
    """Movimento de câmera com aceleração suave (começa devagar, acelera, desacelera)."""
    f = max(frames - 1, 1)
    e = f"((on/{f})*(on/{f})*(3-2*(on/{f})))"  # curva suave de 0 a 1
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    mx, my = "(iw-iw/zoom)", "(ih-ih/zoom)"
    Z = max(zoom, 1.10)  # movimentos laterais precisam de folga para andar
    if kind == "in":
        z, x, y = f"1+({zoom}-1)*{e}", cx, cy
    elif kind == "out":
        z, x, y = f"{zoom}-({zoom}-1)*{e}", cx, cy
    elif kind == "pan_r":
        z, x, y = f"{Z}", f"{mx}*{e}", cy
    elif kind == "pan_l":
        z, x, y = f"{Z}", f"{mx}*(1-{e})", cy
    elif kind == "tilt_d":
        z, x, y = f"{Z}", cx, f"{my}*{e}"
    elif kind == "tilt_u":
        z, x, y = f"{Z}", cx, f"{my}*(1-{e})"
    elif kind == "in_tl":  # aproxima em direção ao terço superior esquerdo
        z, x, y = f"1+({zoom}-1)*{e}", f"{mx}*0.3", f"{my}*0.3"
    elif kind == "in_tr":
        z, x, y = f"1+({zoom}-1)*{e}", f"{mx}*0.7", f"{my}*0.3"
    else:  # diag: leve aproximação andando na diagonal
        z, x, y = f"1.04+({Z}-1.04)*{e}", f"{mx}*{e}", f"{my}*(1-{e})*0.6"
    return f"z='{z}':x='{x}':y='{y}'"


def _fades(fin: float, fout: float, frames: int, fps: int) -> str:
    """Descida rápida ao preto nas trocas de capítulo."""
    s = ""
    if fin:
        s += f",fade=t=in:st=0:d={fin}"
    if fout:
        s += f",fade=t=out:st={max(frames / fps - fout, 0):.3f}:d={fout}"
    return s


# fotos largas: sem "descer" a imagem (cortaria cabeças); fotos inteiras: só aproximar/afastar de leve
WIDE_KINDS = ["in", "out", "pan_r", "pan_l", "tilt_u", "in_tl", "in_tr", "diag"]
CONTAINED_KINDS = ["in", "out"]


def framing(img: Path) -> str:
    """'video', 'contained' (foto inteira sobre fundo desfocado) ou 'wide' (foto que ocupa a tela)."""
    if img.suffix.lower() in (".mp4", ".webm", ".mov", ".json"):
        return "video"
    from PIL import Image, ImageFilter, ImageStat
    im = Image.open(img)
    tag = (im.info.get("comment") or b"").decode(errors="ignore")
    if tag in ("contained", "wide"):
        return tag
    # imagens antigas sem a marca: faixas laterais muito lisas e escuras = fundo desfocado
    g = im.convert("L").resize((480, 270))
    edges = g.filter(ImageFilter.FIND_EDGES)
    side = ImageStat.Stat(edges.crop((0, 0, 14, 270))).mean[0] + ImageStat.Stat(edges.crop((466, 0, 480, 270))).mean[0]
    mid = ImageStat.Stat(edges.crop((160, 0, 320, 270))).mean[0] * 2
    return "contained" if side < 0.15 * mid and ImageStat.Stat(g.crop((0, 0, 14, 270))).mean[0] < 110 else "wide"


def make_clip(img: Path, seconds: float, out: Path, channel: Channel, kind: str,
              zoom: float | None = None, fade_in: float = 0, fade_out: float = 0) -> Path:
    v = channel["visual"]
    fps, w, h = v["fps"], v["width"], v["height"]
    frames = max(int(round(seconds * fps)), 1)
    zoom = zoom or v["zoom"]
    if img.suffix.lower() == ".json":
        # gráfico do canal (mapa, linha do tempo, número, citação): desenhado na duração exata
        import json
        from . import graphics
        spec = json.loads(img.read_text(encoding="utf-8"))
        graphics.render(spec, frames / fps, out, w, h, fps, fade_in=fade_in, fade_out=fade_out)
        return out
    if img.suffix.lower() in (".mp4", ".webm", ".mov"):
        # vídeo: corta no tempo da cena, enquadra em 16:9, sem som (a trilha é a narração + música);
        # se o vídeo for mais curto que a cena, ele repete
        vf = (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},"
              f"fps={fps},format=yuv420p{_fades(fade_in, fade_out, frames, fps)}")
        # filme longo (arquivo histórico): começa a 20% da duração, pulando cartelas de título
        total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                      "-of", "csv=p=0", str(img)], capture_output=True, text=True
                                     ).stdout.strip() or 0)
        start = total * 0.2 if total > 60 else 0
        _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-stream_loop", "-1",
              "-i", str(img), "-vf", vf,
              "-frames:v", str(frames), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
              "-r", str(fps), str(out)])
        return out
    vf = (
        # imagem bem maior que a tela antes do zoom: elimina o tremido do efeito
        f"scale={w * 3}:-2:flags=lanczos,"
        f"zoompan={_motion(kind, zoom, frames)}:d={frames}:s={w}x{h}:fps={fps},"
        f"format=yuv420p{_fades(fade_in, fade_out, frames, fps)}"
    )
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(img), "-vf", vf,
          "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
          "-r", str(fps), str(out)])
    return out


def _src_tag(img: Path) -> str:
    return f"{img.resolve()}|{img.stat().st_mtime_ns}"


def _reusable(out: Path, img: Path, seconds: float) -> bool:
    """Reaproveita o clipe se ele é mais novo que a imagem e tem a mesma duração (render rápido
    depois de trocar só algumas imagens)."""
    if not out.exists() or out.stat().st_mtime < img.stat().st_mtime:
        return False
    # o clipe guarda qual imagem o gerou: mudar a ordem das tomadas não pode trazer o clipe de outra
    src = out.with_suffix(".src")
    if not src.exists() or src.read_text(encoding="utf-8") != _src_tag(img):
        return False
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        str(out)], capture_output=True, text=True)
    try:
        return abs(float(r.stdout.strip()) - seconds) < 0.05
    except ValueError:
        return False


def build_video(channel: Channel, images: list[list[Path]], durations: list[float],
                vdir: Path, narration: Path, subs: Path) -> Path:
    clips_dir = vdir / "clips"
    clips_dir.mkdir(exist_ok=True)
    rnd = random.Random(vdir.name)  # mesma sequência para o mesmo vídeo
    last = None
    clip_paths = []
    for si, (imgs, dur) in enumerate(zip(images, durations), 1):
        imgs = imgs or []
        # garante pelo menos ~2,5 s por imagem
        n = max(1, min(len(imgs), int(dur // 2.5)))
        imgs = imgs[:n]
        per = dur / n
        for ii, img in enumerate(imgs, 1):
            out = clips_dir / f"s{si:02d}_{ii}.mp4"
            # movimento diferente do anterior e intensidade variada, sem tirar nada da tela
            fr = framing(img)
            if fr == "contained":
                kind, zoom = rnd.choice(CONTAINED_KINDS), round(rnd.uniform(1.03, 1.05), 3)
            else:
                kind = rnd.choice([k for k in WIDE_KINDS if k != last])
                zoom = round(rnd.uniform(1.06, 1.12), 3)
            last = kind
            fin = 0.3 if ii == 1 and si > 1 else 0
            fout = 0.3 if ii == len(imgs) and si < len(images) else 0
            if _reusable(out, img, per):
                clip_paths.append(out)  # clipe já feito com esta imagem e esta duração
                continue
            make_clip(img, per, out, channel, kind, zoom=zoom, fade_in=fin, fade_out=fout)
            out.with_suffix(".src").write_text(_src_tag(img), encoding="utf-8")
            clip_paths.append(out)

    listfile = clips_dir / "list.txt"
    listfile.write_text("".join(f"file '{p.name}'\n" for p in clip_paths), encoding="utf-8")
    silent = vdir / "video_silent.mp4"
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
          "-c", "copy", str(silent.resolve())], cwd=clips_dir)

    final = vdir / "final.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", silent.name, "-i", narration.name]
    bed = vdir / "music_bed.wav"
    if bed.exists():
        vol = channel["visual"].get("music_volume", 0.12)
        cmd += ["-i", bed.name, "-filter_complex", music_mix_filter("[1:a]", "[2:a]", vol),
                "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-filter_complex", f"[1:a]{LOUDNORM}[a]", "-map", "0:v", "-map", "[a]"]
    # legendas com caminho relativo (evita problemas com C:\ no Windows)
    # cor uniforme para fontes diferentes + vinheta leve, depois as legendas
    grade = "eq=contrast=1.06:saturation=1.08:gamma=0.98,vignette=angle=PI/5"
    cmd += ["-vf", f"{grade},ass={subs.name}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-shortest", final.name]
    _run(cmd, cwd=vdir)
    return final
