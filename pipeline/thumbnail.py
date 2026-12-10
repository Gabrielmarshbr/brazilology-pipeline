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


def make(photo: Path, text: str, out: Path, side: str = "left") -> Path:
    img = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    img = ImageOps.fit(img, (W, H), Image.LANCZOS, centering=(0.5, 0.4))
    # imagem mais dramática: contraste, cor e nitidez
    img = ImageEnhance.Contrast(img).enhance(1.25)
    img = ImageEnhance.Color(img).enhance(1.2)
    img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=80))
    # sombra do lado do texto, para ler em tela de celular
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for x in range(W):
        f = (1 - x / (W * 0.75)) if side == "left" else (x - W * 0.25) / (W * 0.75)
        sd.line([(x, 0), (x, H)], fill=int(215 * max(0.0, min(1.0, f))))
    img = Image.composite(Image.new("RGB", (W, H), (8, 8, 10)), img, shade)

    d = ImageDraw.Draw(img)
    words = text.upper().split()
    size = 150
    while size > 70:
        font = _font(size)
        lines = _wrap(words, font, int(W * 0.56), d)
        if len(lines) <= 3 and all(d.textlength(l, font=font) <= W * 0.58 for l in lines):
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


def build(data: dict, vdir: Path) -> list[Path]:
    """Três opções com fotos diferentes do próprio vídeo."""
    text = data.get("thumbnail_text") or (data.get("title_options") or [data.get("topic", "")])[0]
    imgdir = vdir / "images"
    topic = (data.get("topic") or "").split(":")[0].lower()
    key = topic.replace("â", "a").replace("ã", "a").split()[0] if topic else ""
    rows = list(csv.reader(open(imgdir / "credits.csv", encoding="utf-8")))[1:] if (imgdir / "credits.csv").exists() else []
    queries = {f"s{si:02d}_{vi}": v["query"].lower()
               for si, s in enumerate(data["sections"], 1) for vi, v in enumerate(s.get("visuals", []), 1)}
    photos = []
    for r in rows:
        f = imgdir / r[0]
        if f.suffix.lower() != ".jpg" or not f.exists() or r[1] == "placeholder":
            continue
        tag = (Image.open(f).info.get("comment") or b"").decode(errors="ignore")
        if tag == "contained":
            continue  # retratos em pé ficam ruins esticados
        score = 2 if key and key in queries.get(f.stem, "") else 0
        photos.append((score, f))
    photos = [f for _, f in sorted(photos, key=lambda x: -x[0])][:3]
    out_dir = vdir / "thumbnails"
    out_dir.mkdir(exist_ok=True)
    return [make(p, text, out_dir / f"thumb_{i}.jpg", "left" if i % 2 else "right")
            for i, p in enumerate(photos, 1)]
