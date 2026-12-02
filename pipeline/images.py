"""Etapa 3: busca imagens livres para cada seção e guarda os créditos.

Ordem de busca para cada imagem pedida no roteiro:
  - source "wikimedia": Wikimedia Commons (só domínio público e Creative Commons), depois Pexels
  - source "pexels":    Pexels, depois Wikimedia Commons
  - source "ai":        procura um arquivo que você gerou (videos/<slug>/images/ai/sXX_Y.png);
                        se não houver, tenta Wikimedia e Pexels com o mesmo texto
Se nada for encontrado, cria um cartão com as cores do canal, para o vídeo nunca travar.
"""
from __future__ import annotations

import csv
import html
import io
import re
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .config import Channel, env

UA = {"User-Agent": "BrazilologyPipeline/0.1 (personal documentary project)"}
OK_LICENSES = ("public domain", "pd", "cc0", "cc by", "cc-by")
GREEN, GOLD, OFFWHITE = (15, 61, 46), (242, 194, 48), (245, 241, 232)


def _strip(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def search_wikimedia(query: str, used: set[str], limit: int = 12) -> dict | None:
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": limit,
        "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 2400,
    }
    try:
        r = requests.get("https://commons.wikimedia.org/w/api.php", params=params,
                         headers=UA, timeout=30)
        pages = (r.json().get("query") or {}).get("pages", {})
    except Exception:
        return None
    for page in sorted(pages.values(), key=lambda p: p.get("index", 99)):
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        lic = _strip(meta.get("LicenseShortName", {}).get("value", "")).lower()
        url = info.get("thumburl") or info.get("url")
        if not url or url in used or info.get("width", 0) < 900:
            continue
        if not lic.startswith(OK_LICENSES):
            continue
        return {
            "url": url, "source": "Wikimedia Commons",
            "title": page.get("title", "").replace("File:", ""),
            "author": _strip(meta.get("Artist", {}).get("value", "")) or "unknown",
            "license": _strip(meta.get("LicenseShortName", {}).get("value", "")),
            "page": info.get("descriptionurl", ""),
        }
    return None


def search_pexels(query: str, used: set[str]) -> dict | None:
    key = env("PEXELS_API_KEY")
    if not key:
        return None
    try:
        r = requests.get("https://api.pexels.com/v1/search",
                         params={"query": query, "orientation": "landscape", "per_page": 8},
                         headers={"Authorization": key, **UA}, timeout=30)
        photos = r.json().get("photos", [])
    except Exception:
        return None
    for p in photos:
        url = p["src"].get("large2x") or p["src"]["original"]
        if url in used:
            continue
        return {"url": url, "source": "Pexels", "title": p.get("alt", ""),
                "author": p.get("photographer", ""), "license": "Pexels License",
                "page": p.get("url", "")}
    return None


def fit_16x9(img: Image.Image, w: int, h: int) -> Image.Image:
    """Corta e redimensiona para 16:9 com uma folga de 10% para o zoom."""
    return ImageOps.fit(img.convert("RGB"), (int(w * 1.1), int(h * 1.1)), Image.LANCZOS)


def placeholder(text: str, w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (int(w * 1.1), int(h * 1.1)), GREEN)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arialbd.ttf", 90)
    except OSError:
        try:
            font = ImageFont.truetype("DejaVuSans-Bold.ttf", 90)
        except OSError:
            font = ImageFont.load_default(size=90)
    words, lines, line = text.upper().split(), [], ""
    for wd in words:
        if len(line) + len(wd) > 22:
            lines.append(line)
            line = ""
        line = f"{line} {wd}".strip()
    lines.append(line)
    y = img.height / 2 - len(lines) * 55
    for ln in lines[:4]:
        tw = d.textlength(ln, font=font)
        d.text(((img.width - tw) / 2, y), ln, fill=GOLD, font=font)
        y += 110
    return img


def fetch(channel: Channel, sections: list[dict], out_dir: Path) -> list[list[Path]]:
    """Baixa as imagens. Devolve, para cada seção, a lista de arquivos prontos (16:9)."""
    w, h = channel["visual"]["width"], channel["visual"]["height"]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ai").mkdir(exist_ok=True)
    used: set[str] = set()
    credits, ai_prompts, result = [], [], []

    for si, sec in enumerate(sections, 1):
        files = []
        for vi, vis in enumerate(sec.get("visuals", []), 1):
            target = out_dir / f"s{si:02d}_{vi}.jpg"
            src, query = vis.get("source", "wikimedia"), vis["query"]
            hit, img = None, None

            if src == "ai":
                mine = next((out_dir / "ai").glob(f"s{si:02d}_{vi}.*"), None)
                if mine:
                    img = Image.open(mine)
                    credits.append([target.name, "AI-generated recreation", query, "-", "-", "-"])
                else:
                    ai_prompts.append(f"s{si:02d}_{vi}: {query}")

            if img is None:
                order = [search_pexels, search_wikimedia] if src == "pexels" else [search_wikimedia, search_pexels]
                for fn in order:
                    hit = fn(query, used)
                    if hit:
                        break
                if hit:
                    try:
                        data = requests.get(hit["url"], headers=UA, timeout=60).content
                        img = Image.open(io.BytesIO(data))
                        used.add(hit["url"])
                        credits.append([target.name, hit["source"], hit["title"], hit["author"],
                                        hit["license"], hit["page"]])
                    except Exception:
                        img = None

            if img is None:
                img = placeholder(sec["heading"], w, h)
                credits.append([target.name, "placeholder", query, "-", "-", "-"])

            fit_16x9(img, w, h).save(target, quality=92)
            files.append(target)
        result.append(files)

    with open(out_dir / "credits.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["file", "source", "title", "author", "license", "page"])
        wr.writerows(credits)
    if ai_prompts:
        (out_dir / "ai" / "PROMPTS.txt").write_text(
            "Gere estas imagens (Gemini ou Microsoft Designer), salve aqui com o nome indicado\n"
            "(ex.: s03_2.png) e rode de novo: python run.py images <slug>\n\n" + "\n".join(ai_prompts),
            encoding="utf-8",
        )
    return result
