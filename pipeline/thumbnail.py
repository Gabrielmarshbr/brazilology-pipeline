"""Miniaturas automáticas: 3 opções em videos/<slug>/thumbnails/ (1280x720).

Regras que funcionam no YouTube: uma imagem forte e legível em tamanho pequeno, no máximo 4 palavras
grandes (o "thumbnail_text" do roteiro), alto contraste e um elemento de cor que chama o olho.
A foto vem das imagens do próprio vídeo, de preferência as que mostram o lugar ou a pessoa do tema.
Use como está ou como base no Canva.
"""
from __future__ import annotations

import csv
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

W, H = 1280, 720
GOLD = (242, 194, 48)
WHITE = (248, 244, 236)


def _font(size: int) -> ImageFont.FreeTypeFont:
    dirs = [Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Windows/Fonts", Path("C:/Windows/Fonts")]
    for name in ("Montserrat-Black.ttf", "Montserrat-ExtraBold.ttf", "Montserrat-Bold.ttf", "arialbd.ttf"):
        for d in dirs:
            if (d / name).exists():
                return ImageFont.truetype(str(d / name), size)
    return ImageFont.load_default(size=size)


def _wrap(words: list[str], font, max_w: int, draw) -> list[str]:
    lines, cur = [], []
    for w in words:
        test = " ".join(cur + [w])
        if cur and draw.textlength(test, font=font) > max_w:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    return lines + [" ".join(cur)] if cur else lines


def make(photo: Path, text: str, out: Path, side: str = "left", portrait: Path | None = None) -> Path:
    img = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    img = ImageOps.fit(img, (W, H), Image.LANCZOS, centering=(0.5, 0.4))
    # imagem mais dramática: contraste, cor e nitidez
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.08)
    img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=60))
    # sombra do lado do texto, para ler em tela de celular
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for x in range(W):
        f = (1 - x / (W * 0.75)) if side == "left" else (x - W * 0.25) / (W * 0.75)
        sd.line([(x, 0), (x, H)], fill=int(215 * max(0.0, min(1.0, f))))
    img = Image.composite(Image.new("RGB", (W, H), (8, 8, 10)), img, shade)
    text_w = 0.56
    if portrait:
        lay = _portrait_layer(portrait, side)
        rgba = img.convert("RGBA")
        rgba.alpha_composite(lay, (W - lay.width if side == "left" else 0, 0))
        img = rgba.convert("RGB")
        text_w = 0.50  # o texto fica só na parte livre

    d = ImageDraw.Draw(img)
    words = text.upper().split()
    size = 150
    while size > 70:
        font = _font(size)
        lines = _wrap(words, font, int(W * text_w), d)
        if len(lines) <= 3 and all(d.textlength(l, font=font) <= W * (text_w + 0.02) for l in lines):
            break
        size -= 8
    lh = int(size * 1.05)
    y = (H - lh * len(lines)) // 2
    for i, line in enumerate(lines):
        tw = d.textlength(line, font=font)
        x = 60 if side == "left" else int(W - 60 - tw)
        # a última linha em dourado (o "gancho"), as outras em branco
        color = GOLD if i == len(lines) - 1 else WHITE
        d.text((x + 6, y + 6), line, font=font, fill=(0, 0, 0))
        d.text((x, y), line, font=font, fill=color, stroke_width=4, stroke_fill=(0, 0, 0))
        y += lh
    img.save(out, quality=95)
    return out


def _portrait_layer(photo: Path, side: str) -> Image.Image:
    """O rosto do protagonista num painel do lado oposto ao texto, em preto e branco contrastado,
    com a borda interna sumindo no fundo (sem recorte artificial)."""
    img = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    if (img.info.get("comment") or b"") == b"contained" or img.width / img.height > 1.6:
        # foto montada em 16:9 com fundo desfocado: o retrato está no meio
        cw = int(img.height * 0.78)
        img = img.crop(((img.width - cw) // 2, 0, (img.width + cw) // 2, img.height))
    pw = int(W * 0.46)
    img = ImageOps.fit(img, (pw, H), Image.LANCZOS, centering=(0.5, 0.3))
    img = ImageEnhance.Contrast(ImageOps.grayscale(img).convert("RGB")).enhance(1.35)
    img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=90))
    mask = Image.new("L", (pw, H), 255)
    md = ImageDraw.Draw(mask)
    fade = int(pw * 0.38)
    for i in range(fade):
        x = i if side == "left" else pw - 1 - i  # a borda voltada para o texto some
        md.line([(x, 0), (x, H)], fill=int(255 * (i / fade) ** 1.4))
    layer = Image.new("RGBA", (pw, H))
    layer.paste(img, (0, 0))
    layer.putalpha(mask)
    return layer


def _candidates(data: dict, vdir: Path) -> list[Path]:
    """Fotos do vídeo e um quadro do meio de cada vídeo/filme de arquivo."""
    imgdir, cand_dir = vdir / "images", vdir / "thumbnails" / "_cand"
    cand_dir.mkdir(parents=True, exist_ok=True)
    rows = list(csv.reader(open(imgdir / "credits.csv", encoding="utf-8")))[1:] if (imgdir / "credits.csv").exists() else []
    out = []
    for r in rows:
        f = imgdir / r[0]
        if not f.exists() or r[1] in ("placeholder",):
            continue
        if f.suffix.lower() == ".jpg":
            out.append(f)
        elif f.suffix.lower() == ".mp4":
            frame = cand_dir / f"{f.stem}.jpg"
            if not frame.exists():
                import subprocess
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "3", "-i", str(f),
                                "-frames:v", "1", str(frame)], check=False)
            if frame.exists():
                out.append(frame)
    return out


def _contained(p: Path) -> bool:
    try:
        return (Image.open(p).info.get("comment") or b"") == b"contained"
    except Exception:
        return False


def _choose(data: dict, cands: list[Path]) -> tuple[list[Path], Path | None]:
    """O Gemini olha as candidatas numeradas e escolhe 3 fundos fortes e, se houver, o retrato.
    Fotos montadas sobre fundo desfocado só servem como retrato, nunca como fundo."""
    from . import vision
    from .archive import _grid
    cands = cands[:40]
    picks, portrait = [], None
    for start in range(0, len(cands), 20):
        chunk = cands[start:start + 20]
        grid = _grid([(i + 1, p) for i, p in enumerate(chunk)])
        ans = vision.ask([grid], f"""These are numbered stills from a YouTube documentary: "{data.get('topic')}".
Pick images for the video's thumbnail, judged at phone size.
- "backgrounds": up to 3 numbers of the most striking images that clearly show the story's place or
  subject: strong focal point, dramatic light or scale, not cluttered, no text, no maps, no graphics.
- "portrait": the number of a clear, frontal close-up photo of the story's main person, or 0.
Reply JSON: {{"backgrounds": [..], "portrait": 0}}""") or {}
        for n in ans.get("backgrounds", []) or []:
            if isinstance(n, int) and 1 <= n <= len(chunk) and not _contained(chunk[n - 1]):
                picks.append(chunk[n - 1])
        n = ans.get("portrait") or 0
        if portrait is None and isinstance(n, int) and 1 <= n <= len(chunk):
            portrait = chunk[n - 1]
    return picks[:3], portrait


def build(data: dict, vdir: Path) -> list[Path]:
    """Três opções. O Gemini escolhe as imagens mais fortes do vídeo (fotos e quadros de filme);
    se houver um retrato do protagonista, ele entra ao lado do lugar, como nos canais grandes."""
    text = data.get("thumbnail_text") or (data.get("title_options") or [data.get("topic", "")])[0]
    out_dir = vdir / "thumbnails"
    out_dir.mkdir(exist_ok=True)
    cands = _candidates(data, vdir)
    try:
        backs, portrait = _choose(data, cands)
    except Exception as e:
        print(f"  Escolha das miniaturas pelo Gemini falhou ({e}); usando as primeiras fotos.")
        backs, portrait = [], None
    if len(backs) < 3:
        backs += [c for c in cands if not _contained(c) and c not in backs][:3 - len(backs)]
    outs = []
    for i, bg in enumerate(backs, 1):
        side = "left" if i % 2 else "right"
        por = portrait if portrait and portrait != bg and i <= 2 else None
        outs.append(make(bg, text, out_dir / f"thumb_{i}.jpg", side, por))
    return outs
