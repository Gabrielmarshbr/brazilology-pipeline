"""Etapa 3: busca imagens livres para cada seção e guarda os créditos.

Ordem de busca para cada imagem pedida no roteiro:
  - source "wikimedia": Wikimedia Commons → Openverse → Pixabay
  - source "stock":     Pixabay → Openverse → Wikimedia Commons (fotos atuais)
  - source "archive_video": filmes de arquivo em domínio público, cena escolhida pelo Gemini
                        (pipeline/archive.py) → Wikimedia (vídeo) → foto histórica
  - source "map" | "timeline" | "stat" | "quote": gráfico do canal (pipeline/graphics.py); aqui
                        só gravamos sXX_Y.gfx.json e uma prévia; o vídeo é desenhado na montagem
  - source "ai":        procura um arquivo que você gerou (videos/<slug>/images/ai/sXX_Y.png);
                        se não houver, segue a ordem de "wikimedia" com o mesmo texto
Cada busca tenta primeiro o texto limpo (sem "historic photo" e afins) e depois versões mais curtas.
Um resultado só é aceito se o título ou as tags tiverem as palavras principais da busca: sem isso,
o Pixabay devolvia fotos aleatórias (uma onça para "floresta amazônica").
Se nada servir, usa outra foto do tema do vídeo (ex.: "Fordlandia") e, por último, um cartão
com as cores do canal. No fim, gera images/contact_sheet.jpg para conferir tudo de uma vez.
Wikimedia e Openverse: só domínio público e Creative Commons que permitem uso comercial.
Pixabay só entra se houver PIXABAY_API_KEY no .env.
"""
from __future__ import annotations

import csv
import json
import subprocess
import html
import io
import math
import re
import unicodedata
from pathlib import Path

import time

import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .config import Channel, env

UA = {"User-Agent": "BrazilologyPipeline/0.1 (personal documentary project)"}
OK_LICENSES = ("public domain", "pd", "cc0", "cc by", "cc-by")
GREEN, GOLD, OFFWHITE = (15, 61, 46), (242, 194, 48), (245, 241, 232)

# palavras que descrevem o tipo de imagem e só atrapalham a busca
GENERIC = {
    "historic", "historical", "history", "photo", "photos", "photograph", "photography", "image",
    "picture", "vintage", "old", "style", "view", "close", "up", "closeup", "shot", "drone",
    "modern", "scene", "detail", "landscape", "the", "of", "and", "in", "on", "a", "an", "with",
    "at", "for", "to", "sepia", "black", "white", "colorful", "beautiful",
}


def _strip(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower())


def keywords(query: str) -> list[str]:
    """Palavras que importam na busca, na ordem original (sem acento e sem as genéricas)."""
    out = []
    for w in _norm(query).split():
        if w in GENERIC or re.fullmatch(r"\d{2,4}s", w):  # "1930s" etc.
            continue
        out.append(w)
    return out


def variants(query: str) -> list[str]:
    """Texto limpo e depois versões mais curtas: 'Fordlandia water tower historic' →
    ['fordlandia water tower', 'fordlandia water']."""
    kw = keywords(query) or _norm(query).split()
    out = []
    for n in (len(kw), 3, 2):
        v = " ".join(kw[:n])
        if v and v not in out:
            out.append(v)
    return out


# lugares que contam como nome próprio mesmo escritos em minúscula na busca
PLACES = {"amazon", "amazonia", "amazonas", "brazil", "brazilian", "brasil", "tapajos", "santarem",
          "belterra", "fordlandia", "manaus", "pantanal", "rio", "bahia", "pernambuco", "minas"}


def proper_nouns(query: str) -> list[str]:
    """Palavras com inicial maiúscula na busca ('Fordlandia', 'Henry Ford') e nomes de lugares."""
    caps = keywords(" ".join(x for x in query.split() if x[:1].isupper()))
    return caps + [w for w in keywords(query) if w in PLACES and w not in caps]


AI_MARKERS = ("ai generated", "ai-generated", "generated", "ai art", "digital art", "midjourney",
              "stable diffusion", "dall-e", "dalle", "3d render", "illustration",
              "anime", "animated", "animation", "cartoon", "cgi", "render", "rendering")


# homônimos que enganam a busca (ex.: um balé chamado "Fordlandia")
OFF_TOPIC = ("ballet", "dancer", "choreograph", "theatre performance", "stage performance")


def relevant(text: str, query: str) -> bool:
    """Aceita o resultado se todos os nomes próprios e pelo menos metade das palavras
    principais aparecerem no título, na descrição ou nas tags. Recusa imagens marcadas como
    geradas por IA: num documentário, elas passariam por foto real."""
    low = (text or "").lower()
    if any(m in low for m in AI_MARKERS) or any(m in low for m in OFF_TOPIC):
        return False
    words = [w for w in keywords(query) if len(w) > 2]
    if not words:
        return True
    hay = _norm(text)
    if any(w[:5] not in hay for w in proper_nouns(query) if len(w) > 2):
        return False
    hits = sum(1 for w in words if w[:5] in hay)
    return hits >= max(1, math.ceil(len(words) / 2))


# --- buscas: cada uma devolve candidatos {"url", ..., "text"} -------------------------------

_CACHE: dict[tuple, dict] = {}


def _get_json(url: str, params: dict) -> dict:
    """GET com cache e até 4 tentativas: um 429 ou erro de rede não vira 'nada encontrado'."""
    key = (url, tuple(sorted((k, str(v)) for k, v in params.items() if k != "key")))
    if key in _CACHE:
        return _CACHE[key]
    for wait in (0, 3, 8, 20):
        if wait:
            time.sleep(wait)
        try:
            r = requests.get(url, params=params, headers=UA, timeout=30)
            if r.status_code == 200:
                _CACHE[key] = r.json()
                return _CACHE[key]
        except Exception:
            pass
    return {}


WIKI_SIZES = (1920, 1280, 960)  # tamanhos de miniatura padrão do Wikimedia (https://w.wiki/GHai)


def _standard_thumb(orig: str, width: int) -> str | None:
    """URL da miniatura em tamanho padrão. O Wikimedia bloqueia por 10 min quem baixa originais
    ou tamanhos fora do padrão; abaixo de 960 px a foto fica fraca em 1080p e é ignorada."""
    size = next((s for s in WIKI_SIZES if width > s), None)
    m = re.match(r"(https://upload\.wikimedia\.org/wikipedia/commons)/(\w/\w\w)/([^/?]+)", orig or "")
    if not size or not m:
        return None
    base, path, name = m.groups()
    thumb = f"{base}/thumb/{path}/{name}/{size}px-{name}"
    if name.lower().endswith((".tif", ".tiff")):
        thumb = f"{base}/thumb/{path}/{name}/lossy-page1-{size}px-{name}.jpg"
    elif name.lower().endswith((".svg", ".gif")):
        return None
    return thumb


def _download(url: str) -> bytes | None:
    """Baixa a imagem devagar (o Wikimedia limita a frequência) e com novas tentativas."""
    for attempt in range(3):
        try:
            if "wikimedia.org" in url:
                time.sleep(1.5)
            r = requests.get(url, headers=UA, timeout=300)
            if r.status_code == 200 and len(r.content) > 5000:
                return r.content
            if r.status_code == 429:
                wait = int(r.headers.get("retry-after", "10") or 10)
                if wait > 60:
                    print(f"  O servidor pediu {wait} s de pausa; pulando esta imagem.")
                    return None
                time.sleep(wait)
                continue
            return None
        except Exception:
            time.sleep(3)
    return None


def _wikimedia(query: str, limit: int = 15) -> list[dict]:
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": limit,
        "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 400,
    }
    pages = (_get_json("https://commons.wikimedia.org/w/api.php", params).get("query") or {}).get("pages", {})
    out = []
    for page in sorted(pages.values(), key=lambda p: p.get("index", 99)):
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        lic = _strip(meta.get("LicenseShortName", {}).get("value", "")).lower()
        url = _standard_thumb(info.get("url", ""), info.get("width", 0))
        if not url:
            continue
        if not lic.startswith(OK_LICENSES) or re.search(r"\b(nc|nd)\b", lic):
            continue  # NC proíbe uso comercial; ND proíbe cortar/editar
        title = page.get("title", "").replace("File:", "")
        desc = _strip(meta.get("ImageDescription", {}).get("value", ""))[:300]
        cats = _strip(meta.get("Categories", {}).get("value", ""))
        out.append({
            "url": url, "source": "Wikimedia Commons", "title": title,
            "author": _strip(meta.get("Artist", {}).get("value", "")) or "unknown",
            "license": _strip(meta.get("LicenseShortName", {}).get("value", "")),
            "page": info.get("descriptionurl", ""), "text": f"{title} {desc} {cats}",
            "thumb": info.get("thumburl"),
        })
    return out


def _pixabay(query: str) -> list[dict]:
    key = env("PIXABAY_API_KEY")
    if not key:
        return []
    hits = _get_json("https://pixabay.com/api/",
                     {"key": key, "q": query[:100], "image_type": "photo", "orientation": "horizontal",
                      "min_width": 1280, "safesearch": "true", "per_page": 20}).get("hits", [])
    out = []
    for p in hits:
        url = p.get("largeImageURL")
        if not url:
            continue
        tags = p.get("tags", "")
        out.append({"url": url, "source": "Pixabay", "title": tags[:120],
                    "author": p.get("user", ""), "license": "Pixabay Content License",
                    "page": p.get("pageURL", ""), "text": tags, "thumb": p.get("webformatURL")})
    return out


def _openverse(query: str) -> list[dict]:
    results = _get_json("https://api.openverse.org/v1/images/",
                        {"q": query, "license_type": "commercial,modification",
                         "page_size": 20, "mature": "false"}).get("results", [])
    out = []
    for p in results:
        url, w, h = p.get("url"), p.get("width") or 0, p.get("height") or 0
        if not url or (w and w < 1000) or (w and h and w < h):  # pequena ou em pé
            continue
        lic, ver = p.get("license", ""), p.get("license_version") or ""
        lic_name = {"pdm": "Public Domain Mark", "cc0": "CC0 1.0"}.get(lic, f"CC {lic.upper()} {ver}".strip())
        tags = " ".join(t.get("name", "") for t in p.get("tags") or [])
        out.append({"url": url, "source": f"Openverse ({p.get('source', '')})",
                    "title": p.get("title", ""), "author": p.get("creator") or "unknown",
                    "license": lic_name, "page": p.get("foreign_landing_url") or url,
                    "text": f"{p.get('title', '')} {tags}", "thumb": p.get("thumbnail")})
    return out


def _pixabay_video(query: str) -> list[dict]:
    """Vídeos livres do Pixabay (mesma chave e mesma licença das fotos)."""
    key = env("PIXABAY_API_KEY")
    if not key:
        return []
    hits = _get_json("https://pixabay.com/api/videos/",
                     {"key": key, "q": query[:100], "safesearch": "true", "per_page": 20}).get("hits", [])
    out = []
    for p in hits:
        if (p.get("duration") or 0) < 5:
            continue
        rends = [r for r in (p.get("videos") or {}).values() if r.get("url")]
        # a menor versão que ainda tem 1920 px de largura (4K pesa demais e não melhora o 1080p)
        good = sorted([r for r in rends if r.get("width", 0) >= 1920], key=lambda r: r["width"])
        best = good[0] if good else max(rends, key=lambda r: r.get("width", 0), default=None)
        if not best or best.get("width", 0) < 1280:
            continue
        tags = p.get("tags", "")
        out.append({"url": best["url"], "source": "Pixabay (video)", "title": tags[:120],
                    "author": p.get("user", ""), "license": "Pixabay Content License",
                    "page": p.get("pageURL", ""), "text": tags, "kind": "video", "ext": ".mp4",
                    "duration": p.get("duration") or 0,
                    "thumb": ((p.get("videos") or {}).get("medium") or {}).get("thumbnail")})
    return out


def _wikimedia_video(query: str) -> list[dict]:
    """Filmes do Wikimedia Commons (muitos arquivos históricos em domínio público)."""
    params = {"action": "query", "format": "json", "generator": "search",
              "gsrsearch": f"{query} filetype:video", "gsrnamespace": 6, "gsrlimit": 10,
              "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 640}
    pages = (_get_json("https://commons.wikimedia.org/w/api.php", params).get("query") or {}).get("pages", {})
    out = []
    for page in sorted(pages.values(), key=lambda p: p.get("index", 99)):
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        lic = _strip(meta.get("LicenseShortName", {}).get("value", "")).lower()
        url = (info.get("url") or "").split("?")[0]  # tira os parâmetros utm_ do endereço
        if not url or not lic.startswith(OK_LICENSES) or re.search(r"\b(nc|nd)\b", lic):
            continue
        if (info.get("duration") or 6) < 5 or (info.get("width") or 0) < 480:
            continue
        title = page.get("title", "").replace("File:", "")
        desc = _strip(meta.get("ImageDescription", {}).get("value", ""))[:300]
        out.append({"url": url, "source": "Wikimedia Commons (video)", "title": title,
                    "author": _strip(meta.get("Artist", {}).get("value", "")) or "unknown",
                    "license": _strip(meta.get("LicenseShortName", {}).get("value", "")),
                    "page": info.get("descriptionurl", ""), "text": f"{title} {desc}",
                    "kind": "video", "ext": Path(url).suffix.lower() or ".webm",
                    "duration": info.get("duration") or 0,
                    "thumb": (info.get("thumburl") or "").split("?")[0] or None})
    return out


ENGINES = {"wikimedia": _wikimedia, "openverse": _openverse, "pixabay": _pixabay,
           "pixabay_video": _pixabay_video, "wikimedia_video": _wikimedia_video}
SEARCH_ORDER = {
    "wikimedia": ["wikimedia", "openverse", "pixabay"],
    "stock": ["pixabay", "openverse", "wikimedia"],
    "pexels": ["pixabay", "openverse", "wikimedia"],  # roteiros antigos
    # vídeo de banco (natureza, cidades, rios); se não houver, cai para foto
    "video": ["pixabay_video", "wikimedia_video", "pixabay", "openverse", "wikimedia"],
    # filme de arquivo histórico; se não houver, cai para foto histórica
    "archive_video": ["wikimedia_video", "wikimedia", "openverse"],
}


def _key(c: dict) -> str:
    """Identifica a mesma foto vinda de fontes diferentes (ex.: Wikimedia direto e via Openverse)."""
    name = re.sub(r"^file\s+", "", _norm(c.get("title", "")).strip())
    name = re.sub(r"\b(jpe?g|png|tiff?)\b", "", name)
    # "Fordlandia (cropped).JPG" é a mesma foto que "Fordlandia.JPG" (repetiu no gancho do vídeo 1)
    name = re.sub(r"\b(cropped|edited|retouched|restored|crop|recortad[ao]|version)\b", "", name)
    return "title:" + re.sub(r"\s+", " ", name).strip()


def dhash(img: Image.Image) -> int:
    """Impressão digital da imagem (64 bits): a mesma foto, mesmo recortada ou recomprimida,
    dá quase o mesmo número."""
    g = img.convert("L").resize((9, 8), Image.LANCZOS)
    px = list(g.getdata())
    return sum(1 << i for i in range(64) if px[(i // 8) * 9 + i % 8] > px[(i // 8) * 9 + i % 8 + 1])


def same_photo(img: Image.Image, hashes: list[int], limit: int = 6) -> bool:
    h = dhash(img)
    return any(bin(h ^ x).count("1") <= limit for x in hashes)


def _taken(c: dict, used: set[str]) -> bool:
    return c["url"] in used or (len(_key(c)) > 10 and _key(c) in used)


# fontes de banco cujas etiquetas enganam: o Gemini confere a miniatura antes de aceitar
# todas as fontes: títulos do Wikimedia também enganam (um festival de música chamado "Fordlandia",
# Henry Ford com um elefante para "Henry Ford")
VISION_ENGINES = {"wikimedia", "pixabay", "pixabay_video", "openverse", "wikimedia_video"}


def find(query: str, src: str, used: set[str], scene: str = "",
         topic: str = "", library=None) -> tuple[dict, bytes | None] | None:
    """Melhor resultado relevante e ainda não usado. Para cada versão do texto (da mais completa
    para a mais curta), tenta as fontes na ordem do tipo pedido. Vídeos voltam sem os bytes
    (quem chama recorta só o trecho necessário com grab_video)."""
    from . import vision
    if src == "archive_video" and library is not None and scene:
        c = library.pick(query, scene, topic)
        if c:
            return c, None
    for q in variants(query):
        for name in SEARCH_ORDER.get(src, SEARCH_ORDER["wikimedia"]):
            cands = [c for c in ENGINES[name](q) if not _taken(c, used) and relevant(c["text"], query)
                     and not any(m in _norm(c["text"]) for m in AI_MARKERS)]
            if scene and name in VISION_ENGINES and cands:
                choice = vision.pick(cands, query, scene, topic)
                if choice is None:
                    for c in cands[:6]:
                        used.add(c["url"])  # o Gemini recusou: não mostra de novo
                    continue
                cands = [choice] + [c for c in cands if c is not choice]
            for c in cands[:3]:
                if c.get("kind") == "video":
                    return c, None
                data = _download(c["url"])
                if data:
                    return c, data
                used.add(c["url"])  # não tenta de novo
    return None


def _archive_used(out_dir: Path) -> dict:
    f = out_dir / "archive_used.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _seed_library(library, out_dir: Path, skip: str = "") -> None:
    """Trechos de arquivo já usados no vídeo não voltam (o reshot roda em outro processo)."""
    for shot, (ident, t) in _archive_used(out_dir).items():
        if shot != skip:
            library.used.setdefault(ident, []).append(t)


def grab_video(c: dict, out: Path, seconds: float = 15) -> bool:
    """Recorta só o trecho necessário do vídeo direto do servidor, em até 1080p e sem som.
    Filmes longos (arquivo histórico) começam a 20%, pulando cartelas de título."""
    dur = float(c.get("duration") or 0)
    start = c["start"] if c.get("start") is not None else (dur * 0.2 if dur > 60 else 0)
    src = c["url"]
    local = None
    if "upload.wikimedia.org" in src:
        # o Wikimedia recusa (429) os muitos pedidos curtos do FFmpeg: baixa o arquivo uma vez
        local = _download_file(src, out.with_suffix(".src" + (Path(src).suffix or ".webm")))
        if local is None:
            return False
        src = str(local)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-user_agent", UA["User-Agent"],
           "-ss", f"{start:.1f}", "-t", str(seconds), "-i", src, "-an",
           "-vf", "scale='min(1920,iw)':-2", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "20", "-pix_fmt", "yuv420p", str(out)]
    try:
        for attempt in range(2):
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode == 0 and out.exists() and out.stat().st_size > 50_000:
                if "archive film" in c.get("source", "").lower() and c.get("start") is not None:
                    shot = out.stem.replace("_new_", "")
                    used = _archive_used(out.parent)
                    used[shot] = [c["page"].rstrip("/").rsplit("/", 1)[-1], c["start"] + 0.5]
                    (out.parent / "archive_used.json").write_text(json.dumps(used, indent=1), encoding="utf-8")
                return True
            time.sleep(3)
        out.unlink(missing_ok=True)
        return False
    finally:
        if local:
            local.unlink(missing_ok=True)


def _download_file(url: str, target: Path, max_mb: int = 300) -> Path | None:
    """Baixa um arquivo inteiro, esperando e tentando de novo quando o servidor pede calma (429)."""
    for wait in (0, 10, 30, 60):
        if wait:
            time.sleep(wait)
        try:
            with requests.get(url, headers=UA, stream=True, timeout=60) as r:
                if r.status_code == 429:
                    continue
                if r.status_code != 200 or int(r.headers.get("content-length") or 0) > max_mb * 2**20:
                    return None
                with open(target, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            return target
        except Exception:
            target.unlink(missing_ok=True)
    return None


# atalhos usados nos testes
def search_wikimedia(query, used, limit=15):
    return next((c for c in _wikimedia(query, limit) if c["url"] not in used and relevant(c["text"], query)), None)


def search_pixabay(query, used):
    return next((c for c in _pixabay(query) if c["url"] not in used and relevant(c["text"], query)), None)


def search_openverse(query, used):
    return next((c for c in _openverse(query) if c["url"] not in used and relevant(c["text"], query)), None)


# --- imagem final ---------------------------------------------------------------------------

def fit_16x9(img: Image.Image, w: int, h: int) -> Image.Image:
    """Deixa a imagem em 16:9 (com 10% de folga para o zoom) sem cortar o que importa.
    - Foto larga: corte leve, centralizado.
    - Retrato, foto quadrada ou documento: a imagem inteira fica no centro, sobre uma cópia
      ampliada e desfocada dela mesma (como nos documentários). Assim não se perde o rosto
      nem a cabeça de ninguém."""
    img = ImageOps.exif_transpose(img).convert("RGB")
    W, H = int(w * 1.1), int(h * 1.1)
    if img.width / img.height >= 1.45:
        # foto larga: o pouco que sobra é cortado mais embaixo que em cima (rostos ficam no alto)
        out = ImageOps.fit(img, (W, H), Image.LANCZOS, centering=(0.5, 0.4))
        out.info["comment"] = b"wide"
        return out
    bg = ImageOps.fit(img, (W // 4, H // 4), Image.LANCZOS).filter(ImageFilter.GaussianBlur(6))
    bg = ImageEnhance.Brightness(bg.resize((W, H), Image.LANCZOS)).enhance(0.45)
    fg = ImageOps.contain(img, (int(W * 0.94), int(H * 0.94)), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    bg.info["comment"] = b"contained"  # a montagem usa só movimento leve nestas
    return bg


def _font(size: int):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def placeholder(text: str, w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (int(w * 1.1), int(h * 1.1)), GREEN)
    d = ImageDraw.Draw(img)
    font = _font(90)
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


def topic_keyword(topic: str) -> str:
    """'Fordlândia: Henry Ford's Lost City' → 'Fordlandia' (o assunto principal, antes dos dois-pontos)."""
    main = (topic or "").split(":")[0]
    return " ".join(keywords(main)[:3])


def contact_sheet(out_dir: Path, rows: list[list[str]]) -> Path:
    """Folha com todas as imagens em miniatura, o nome do arquivo, a fonte e a busca pedida."""
    tw, th, pad, cols = 384, 216, 8, 4
    lab = 54
    n = len(rows)
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, math.ceil(n / cols) * (th + lab + pad) + pad), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    small = _font(15)
    for i, (fname, source, query) in enumerate(rows):
        x, y = pad + (i % cols) * (tw + pad), pad + (i // cols) * (th + lab + pad)
        try:
            sheet.paste(ImageOps.fit(Image.open(out_dir / fname).convert("RGB"), (tw, th)), (x, y))
        except Exception:
            pass
        color = (255, 120, 120) if source in ("placeholder", "topic fallback") or "SEM CHECAGEM" in source             else (230, 230, 230)
        d.text((x, y + th + 4), f"{fname}  ·  {source[:28]}", fill=color, font=small)
        d.text((x, y + th + 24), query[:46], fill=(170, 170, 170), font=small)
    target = out_dir / "contact_sheet.jpg"
    sheet.save(target, quality=85)
    return target


def graphics_label(v: dict) -> str:
    k = v.get("source")
    if k == "map":
        return " > ".join(str(p if not isinstance(p, dict) else p.get("name")).split(",")[0] for p in v.get("places", []))
    if k == "timeline":
        return " · ".join(str(e.get("year")) for e in v.get("events", []))
    if k == "stat":
        return str(v.get("value"))
    return str(v.get("text", ""))[:40]


def _scene(sec: dict, vi: int) -> str:
    """O trecho da narração que toca durante a tomada vi (com um pouco de contexto antes)."""
    words = sec.get("narration", "").split()
    n = max(len(sec.get("visuals", [])), 1)
    a, b = int((vi - 1) * len(words) / n), int(vi * len(words) / n)
    return " ".join(words[max(a - 8, 0):b + 4])


def fetch(channel: Channel, sections: list[dict], out_dir: Path, topic: str = "",
          archive_searches: list[str] | None = None) -> list[list[Path]]:
    """Baixa as imagens. Devolve, para cada seção, a lista de arquivos prontos (16:9)."""
    from . import archive, graphics
    searches = list(archive_searches or []) + [
        " ".join(variants(v["query"])[-1:]) for s_ in sections for v in s_.get("visuals", [])
        if v.get("source") == "archive_video" and v.get("query")]
    library = archive.Library(searches) if searches else None
    if library:
        (out_dir / "archive_used.json").unlink(missing_ok=True)  # busca nova do zero
    gfx_jobs: list[tuple[Path, int]] = []
    w, h = channel["visual"]["width"], channel["visual"]["height"]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ai").mkdir(exist_ok=True)
    used: set[str] = set()
    hashes: list[int] = []  # fotos já usadas, para não repetir a mesma imagem com outro nome
    dropped: list[str] = []
    credits, ai_prompts, result, sheet_rows = [], [], [], []
    pool: list[dict] | None = None  # fotos do tema, usadas quando uma busca não acha nada
    from concurrent.futures import ThreadPoolExecutor
    pool_ex = ThreadPoolExecutor(4)
    jobs: list = []
    (out_dir / "_posters").mkdir(exist_ok=True)
    tk = topic_keyword(topic)

    for si, sec in enumerate(sections, 1):
        files = []
        n_vis = len(sec.get("visuals", []))
        for vi, vis in enumerate(sec.get("visuals", []), 1):
            target = out_dir / f"s{si:02d}_{vi}.jpg"
            src, query = vis.get("source", "wikimedia"), vis["query"]
            hit, img, label = None, None, ""

            if src in graphics.KINDS:
                problem = graphics.validate(vis)
                if problem is None and src == "map" and not graphics.resolve_places(vis.get("places")):
                    problem = "lugares não encontrados no mapa"
                if problem is None:
                    spec_f = out_dir / f"s{si:02d}_{vi}.gfx.json"
                    spec = {k: v for k, v in vis.items()}
                    spec_f.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
                    files.append(spec_f)
                    gfx_jobs.append((spec_f, si))
                    sheet_rows.append([f"_posters/{spec_f.stem}.jpg", f"gráfico · {src}", graphics_label(vis)])
                    continue
                print(f"  Tomada s{si:02d}_{vi} ({src}) virou foto: {problem}")
                src, query = "wikimedia", vis.get("query") or topic

            if src == "ai":
                mine = next((out_dir / "ai").glob(f"s{si:02d}_{vi}.*"), None)
                if mine:
                    img, label = Image.open(mine), "AI-generated"
                    credits.append([target.name, "AI-generated recreation", query, "-", "-", "-"])
                else:
                    ai_prompts.append(f"s{si:02d}_{vi}: {query}")

            if img is None:
                found = find(query, src, used, _scene(sec, vi), topic, library)
                if found and found[0].get("kind") == "video":
                    # o recorte do vídeo roda em paralelo (4 de cada vez) enquanto a busca segue
                    vid = out_dir / f"s{si:02d}_{vi}.mp4"
                    vid.unlink(missing_ok=True)
                    jobs.append((pool_ex.submit(grab_video, found[0], vid), si, vi, len(files),
                                 query, src, sec))
                fallback = False
                if found is None and tk:
                    if pool is None:
                        pool = _wikimedia(tk, 40) + _openverse(tk)
                    from . import vision
                    fresh = [c for c in pool if not _taken(c, used) and relevant(c["text"], tk)]
                    if not vision.available():
                        fresh = []  # sem o Gemini, o palpite pelo tema traz lugares errados: a tomada sai
                    for start in range(0, min(len(fresh), 18), 6):  # o Gemini olha de 6 em 6
                        choice = vision.pick(fresh[start:start + 6], query, _scene(sec, vi), topic)
                        if choice is None:
                            continue
                        data = _download(choice["url"])
                        used.add(choice["url"])
                        if data:
                            found, fallback = (choice, data), True
                            break
                if found and found[0].get("kind") == "video":
                    hit = found[0]
                    poster = out_dir / "_posters" / f"s{si:02d}_{vi}.jpg"
                    used.update({hit["url"], _key(hit)})
                    target.unlink(missing_ok=True)
                    credits.append([vid.name, hit["source"], hit["title"], hit["author"],
                                    hit["license"], hit["page"]])
                    files.append(vid)
                    sheet_rows.append([f"_posters/{poster.name}", "video · " + hit["source"], query])
                    continue
                if found:
                    hit, data = found
                    try:
                        img = Image.open(io.BytesIO(data))
                        img.load()
                        used.update({hit["url"], _key(hit)})
                        if same_photo(img, hashes):
                            raise ValueError("mesma foto de outra tomada")
                        hashes.append(dhash(img))
                        label = "topic fallback" if fallback else hit["source"]
                        from . import vision
                        if not vision.available():
                            label += " · SEM CHECAGEM"
                        credits.append([target.name, hit["source"], hit["title"], hit["author"],
                                        hit["license"], hit["page"]])
                    except Exception:
                        img = None

            if img is None and (files or vi < n_vis):
                # nada novo: a tomada sai e as outras da seção ficam mais longas. Repetir foto
                # cansa, e no gancho faz o espectador desistir (caixa-d'água 2x no vídeo 1)
                dropped.append(target.stem)
                sheet_rows.append([target.name, "removida (sem imagem nova)", query])
                continue
            if img is None:
                img, label = placeholder(sec["heading"], w, h), "placeholder"
                credits.append([target.name, "placeholder", query, "-", "-", "-"])

            fit_16x9(img, w, h).save(target, quality=92)
            files.append(target)
            sheet_rows.append([target.name, label, query])
        result.append(files)

    # espera os recortes; o que falhou é buscado de novo (ou vira foto)
    for fut, si, vi, idx, query, src, sec in jobs:
        vid = out_dir / f"s{si:02d}_{vi}.mp4"
        ok = fut.result()
        tries = 0
        while not ok and tries < 3:
            tries += 1
            found = find(query, src, used, sec.get("narration", ""), topic, library)
            if not found:
                break
            used.update({found[0]["url"], _key(found[0])})
            if found[0].get("kind") == "video":
                ok = grab_video(found[0], vid)
                if ok:
                    nh = found[0]
                    credits[:] = [c for c in credits if c[0] != vid.name] + [
                        [vid.name, nh["source"], nh["title"], nh["author"], nh["license"], nh["page"]]]
            else:
                img = Image.open(io.BytesIO(found[1]))
                tgt = out_dir / f"s{si:02d}_{vi}.jpg"
                fit_16x9(img, w, h).save(tgt, quality=92)
                result[si - 1][idx] = tgt
                h2 = found[0]
                credits[:] = [c for c in credits if c[0] != vid.name] + [
                    [tgt.name, h2["source"], h2["title"], h2["author"], h2["license"], h2["page"]]]
                sheet_rows[:] = [r for r in sheet_rows if r[0] != f"_posters/{vid.stem}.jpg"] + [
                    [tgt.name, h2["source"], query]]
                break
        if not ok and result[si - 1][idx] == vid:
            # o vídeo não baixou: tenta uma foto do mesmo assunto, depois repete uma foto real da
            # seção; o cartão verde só em último caso (ele apareceu no gancho do vídeo 2)
            tgt = out_dir / f"s{si:02d}_{vi}.jpg"
            credits[:] = [c for c in credits if c[0] != vid.name]
            sheet_rows[:] = [r for r in sheet_rows if r[0] != f"_posters/{vid.stem}.jpg"]
            photo = find(query, "wikimedia", used, sec.get("narration", ""), topic)
            if photo and photo[1]:
                img = Image.open(io.BytesIO(photo[1]))
                used.update({photo[0]["url"], _key(photo[0])})
                credits.append([tgt.name, photo[0]["source"], photo[0]["title"], photo[0]["author"],
                                photo[0]["license"], photo[0]["page"]])
                label = photo[0]["source"]
            elif len([f for f in result[si - 1] if f is not None]) > 1:
                result[si - 1][idx] = None  # sai; as outras tomadas da seção cobrem o tempo
                dropped.append(vid.stem)
                sheet_rows.append([tgt.name, "removida (sem imagem nova)", query])
                continue
            else:
                img, label = placeholder(sec["heading"], w, h), "placeholder"
            fit_16x9(img, w, h).save(tgt, quality=92)
            result[si - 1][idx] = tgt
            sheet_rows.append([tgt.name, label, query])
        if ok:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", str(vid),
                            "-frames:v", "1", "-vf", "scale=640:-2",
                            str(out_dir / "_posters" / f"{vid.stem}.jpg")], check=False)
    pool_ex.shutdown()

    # gráficos: fundo = uma foto da mesma seção (ou da anterior), e uma prévia para a folha de contato
    if gfx_jobs:
        print(f"  Desenhando a prévia de {len(gfx_jobs)} gráficos...")
    for spec_f, si in gfx_jobs:
        spec = json.loads(spec_f.read_text(encoding="utf-8"))
        photos = [f for k in (si, si - 1, si + 1) if 1 <= k <= len(result)
                  for f in result[k - 1] if f.suffix == ".jpg"]
        if photos:
            spec["bg"] = str(photos[0].resolve())
        spec_f.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp = out_dir / "_posters" / f"{spec_f.stem}.mp4"
        try:
            graphics.render(spec, 5.0, tmp, w, h, channel["visual"]["fps"],
                            poster=out_dir / "_posters" / f"{spec_f.stem}.jpg")
        except Exception as e:
            print(f"  Prévia de {spec_f.name} falhou: {e}")
        tmp.unlink(missing_ok=True)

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
    result = [[f for f in files if f is not None] for files in result]
    if dropped:
        print(f"  {len(dropped)} tomada(s) sem imagem nova saíram (sem repetir foto): {', '.join(dropped)}")
    sheet = contact_sheet(out_dir, sheet_rows)
    cards = [r[0] for r in sheet_rows if r[1] == "placeholder"]
    if cards:
        print(f"  ATENÇÃO: {len(cards)} tomada(s) ficaram com o cartão verde (sem imagem): {', '.join(cards)}")
    unchecked = [r[0] for r in sheet_rows if "SEM CHECAGEM" in r[1]]
    if unchecked:
        print(f"  ATENÇÃO: a cota do Gemini acabou e {len(unchecked)} imagem(ns) entraram SEM CHECAGEM "
              f"(em vermelho na folha). Revise-as ou rode o build de novo amanhã.")
    print(f"  Confira as imagens de uma vez em: {sheet}")
    return result


def drop_shot(data: dict, vdir: Path, shot: str) -> None:
    """Tira uma tomada do vídeo; as outras da seção ficam mais longas (melhor que repetir foto)."""
    m = re.fullmatch(r"s(\d+)_(\d+)", shot)
    si = int(m.group(1))
    files = data["image_files"][si - 1]
    keep = [f for f in files if Path(f).stem != shot]
    if not keep:
        raise SystemExit(f"{shot} é a única tomada da seção {si}; não dá para tirar.")
    data["image_files"][si - 1] = keep
    cred = vdir / "images" / "credits.csv"
    rows = list(csv.reader(cred.open(encoding="utf-8")))
    with open(cred, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([r for r in rows if not r or Path(r[0]).stem != shot])


def refetch_one(channel: Channel, data: dict, vdir: Path, shot: str, query: str | None = None,
                source: str | None = None) -> Path:
    """Troca uma tomada só (ex.: 's07_5'), sem mexer nas outras. Se query/source vierem, substituem
    as do roteiro. Atualiza credits.csv e image_files; a montagem seguinte reaproveita os outros clipes."""
    from . import archive
    m = re.fullmatch(r"s(\d+)_(\d+)", shot)
    if not m:
        raise SystemExit("Tomada no formato s07_5 (seção 7, imagem 5).")
    si, vi = int(m.group(1)), int(m.group(2))
    sec = data["sections"][si - 1]
    vis = sec["visuals"][vi - 1]
    if query:
        vis["query"] = query
    if source:
        vis["source"] = source
    src, q = vis.get("source", "wikimedia"), vis["query"]
    out_dir = vdir / "images"
    w, h = channel["visual"]["width"], channel["visual"]["height"]
    rows = list(csv.reader((out_dir / "credits.csv").open(encoding="utf-8")))
    header, rows = rows[0], rows[1:]
    used = {r[5] for r in rows} | {_key({"title": r[2]}) for r in rows}
    old = [r for r in rows if Path(r[0]).stem == shot]
    for r in old:  # a imagem atual não pode voltar
        used |= {r[5], _key({"title": r[2]})}
    library = archive.Library(data.get("archive_searches") or [q]) if src == "archive_video" else None
    if library:
        _seed_library(library, out_dir, skip=shot)
    hashes = []
    for f in data["image_files"]:
        for n in f:
            fp = out_dir / n
            if fp.suffix == ".jpg" and fp.stem != shot and fp.exists():
                hashes.append(dhash(Image.open(fp)))
    found = None
    for _ in range(4):  # a mesma foto com outro nome não serve
        found = find(q, src, used, _scene(sec, vi), data.get("topic", ""), library)
        if not found or found[0].get("kind") == "video" or not same_photo(Image.open(io.BytesIO(found[1])), hashes):
            break
        used |= {found[0]["url"], _key(found[0])}
        found = None
    if not found:
        raise SystemExit(f"Nada novo encontrado para '{q}'. Tente outra busca com --query.")
    hit, raw = found
    tmp = out_dir / f"_new_{shot}.mp4"
    if hit.get("kind") == "video" and not grab_video(hit, tmp):
        raise SystemExit("O vídeo encontrado não baixou (a tomada antiga continua). "
                         "Tente --source wikimedia ou --source video.")
    for f in out_dir.glob(f"{shot}.*"):  # só agora, com a nova garantida, a antiga sai
        if not f.name.endswith(".gfx.json"):
            f.unlink()
    if hit.get("kind") == "video":
        target = out_dir / f"{shot}.mp4"
        tmp.replace(target)
    else:
        target = out_dir / f"{shot}.jpg"
        fit_16x9(Image.open(io.BytesIO(raw)), w, h).save(target, quality=92)
    rows = [r for r in rows if Path(r[0]).stem != shot]
    rows.append([target.name, hit["source"], hit["title"], hit.get("author", ""), hit.get("license", ""),
                 hit.get("page", "")])
    with open(out_dir / "credits.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(header)
        wr.writerows(rows)
    files = data["image_files"][si - 1]
    pos = next((i for i, f in enumerate(files) if Path(f).stem == shot), None)
    if pos is None:  # tomada nova (ou retirada antes): entra no fim da seção
        files.append(target.name)
    else:
        files[pos] = target.name
    return target
