"""Gráficos animados gerados aqui mesmo (sem banco de imagens): mapa, linha do tempo, número e citação.

Cada gráfico é descrito no roteiro como uma tomada:
  {"source": "map", "places": ["Dearborn, Michigan, USA", "Fordlandia, Para, Brazil"]}
  {"source": "timeline", "events": [{"year": "1928", "label": "Ford buys the land"}, ...]}
  {"source": "stat", "value": "$20 million", "label": "lost by Ford in Brazil"}
  {"source": "quote", "text": "...", "by": "Henry Ford"}

Na busca de imagens (images.py) cada gráfico vira um arquivo sXX_Y.gfx.json com a descrição e uma
prévia em images/_posters/. O vídeo é desenhado na montagem (assemble.py), já com a duração exata
da tomada. Mapas: Natural Earth (domínio público) em channel/assets/geo e posição dos lugares pelo
OpenStreetMap (Nominatim), guardada em cache.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .config import ROOT

GEO = ROOT / "channel" / "assets" / "geo"
UA = {"User-Agent": "BrazilologyPipeline/0.1 (personal documentary project)"}
KINDS = ("map", "timeline", "stat", "quote")

# cores do canal
GREEN, GOLD, OFFWHITE = (15, 61, 46), (242, 194, 48), (245, 241, 232)
OCEAN, LAND, LAND_HI, BORDER, RIVER = (9, 30, 27), (32, 58, 50), (52, 88, 70), (90, 120, 104), (70, 150, 170)


# --- utilidades ------------------------------------------------------------------------------

def _font(size: int, kind: str = "bold") -> ImageFont.FreeTypeFont:
    names = {"bold": ["Montserrat-ExtraBold.ttf", "Montserrat-Bold.ttf", "arialbd.ttf"],
             "black": ["Montserrat-Black.ttf", "Montserrat-ExtraBold.ttf", "arialbd.ttf"],
             "regular": ["Montserrat-Regular.ttf", "arial.ttf"],
             "serif": ["georgiai.ttf", "Georgia Italic.ttf", "DejaVuSerif-Italic.ttf"]}[kind]
    import os
    dirs = ["", "C:/Windows/Fonts/", os.path.expandvars("%LOCALAPPDATA%/Microsoft/Windows/Fonts/")]
    for n in names:
        for path in (d + n for d in dirs):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
    return ImageFont.load_default(size=size)


def ease(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def ease_out(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


def _wrap(text: str, font, width: int) -> list[str]:
    lines, line = [], ""
    for w in text.split():
        test = f"{line} {w}".strip()
        if font.getlength(test) > width and line:
            lines.append(line)
            line = w
        else:
            line = test
    return lines + ([line] if line else [])


@lru_cache(maxsize=4)
def _grain(w: int, h: int) -> Image.Image:
    rng = np.random.default_rng(7)
    n = rng.normal(0, 9, (h // 2, w // 2)).clip(-30, 30) + 128
    return Image.fromarray(n.astype(np.uint8), "L").resize((w, h)).convert("RGB")


def background(w: int, h: int, photo: Path | None = None) -> Image.Image:
    """Fundo escuro do canal: a foto da seção bem desfocada e escura, ou um degradê verde."""
    if photo and Path(photo).exists():
        try:
            im = ImageOps.fit(Image.open(photo).convert("RGB"), (w // 6, h // 6))
            im = im.filter(ImageFilter.GaussianBlur(5)).resize((w, h), Image.BICUBIC)
            im = ImageEnhance.Brightness(ImageEnhance.Color(im).enhance(0.6)).enhance(0.32)
            tint = Image.new("RGB", (w, h), GREEN)
            base = Image.blend(im, tint, 0.35)
        except Exception:
            base = None
    else:
        base = None
    if base is None:
        y, x = np.mgrid[0:h, 0:w]
        d = np.sqrt(((x - w * 0.5) / w) ** 2 + ((y - h * 0.42) / h) ** 2)
        k = (1 - np.clip(d * 1.5, 0, 1))[..., None]
        arr = np.array((6, 22, 18)) * (1 - k) + np.array((24, 70, 54)) * k
        base = Image.fromarray(arr.astype(np.uint8), "RGB")
    base = Image.blend(base, _grain(w, h), 0.06)
    # vinheta
    y, x = np.mgrid[0:h, 0:w]
    v = 1 - 0.55 * np.clip(np.sqrt(((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2) - 0.45, 0, 1)
    return Image.fromarray((np.array(base) * v[..., None]).astype(np.uint8), "RGB")


def _text_layer(text: str, font, fill, shadow: bool = True, spacing: int = 0) -> Image.Image:
    """Texto em uma camada RGBA própria (com sombra suave), para animar com transparência."""
    if spacing:
        widths = [font.getlength(c) + spacing for c in text]
        tw = int(sum(widths))
    else:
        tw = int(font.getlength(text))
    asc, desc = font.getmetrics()
    pad = 24
    layer = Image.new("RGBA", (tw + pad * 2, asc + desc + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def draw(dr, color, off=(0, 0)):
        x = pad + off[0]
        if spacing:
            for c, cw in zip(text, widths):
                dr.text((x, pad + off[1]), c, font=font, fill=color)
                x += cw
        else:
            dr.text((x, pad + off[1]), text, font=font, fill=color)

    if shadow:
        sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        draw(ImageDraw.Draw(sh), (0, 0, 0, 170), (3, 4))
        layer = Image.alpha_composite(layer, sh.filter(ImageFilter.GaussianBlur(6)))
        d = ImageDraw.Draw(layer)
    draw(d, fill)
    return layer


def _paste(frame: Image.Image, layer: Image.Image, xy: tuple[float, float], alpha: float = 1.0,
           anchor: str = "mm") -> None:
    """Cola uma camada RGBA com transparência extra. anchor: mm (centro), lm (esquerda-meio)."""
    if alpha <= 0.01:
        return
    if alpha < 0.99:
        a = layer.getchannel("A").point(lambda v: int(v * alpha))
        layer = layer.copy()
        layer.putalpha(a)
    x, y = xy
    if anchor[0] == "m":
        x -= layer.width / 2
    elif anchor[0] == "r":
        x -= layer.width
    y -= layer.height / 2
    frame.alpha_composite(layer, (int(round(x)), int(round(y))))


class _Writer:
    """Recebe quadros RGB e grava o MP4 pelo FFmpeg (com as descidas ao preto da montagem)."""

    def __init__(self, out: Path, w: int, h: int, fps: int, frames: int, fade_in: float, fade_out: float):
        vf = "format=yuv420p"
        if fade_in:
            vf += f",fade=t=in:st=0:d={fade_in}"
        if fade_out:
            vf += f",fade=t=out:st={max(frames / fps - fade_out, 0):.3f}:d={fade_out}"
        self.p = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-vf", vf, "-frames:v", str(frames),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", str(fps), str(out)],
            stdin=subprocess.PIPE)

    def write(self, frame: Image.Image) -> None:
        self.p.stdin.write(frame.convert("RGB").tobytes())

    def close(self) -> None:
        self.p.stdin.close()
        if self.p.wait() != 0:
            raise RuntimeError("FFmpeg falhou ao gravar o gráfico")


# --- mapa --------------------------------------------------------------------------------------

def _merc(lon, lat):
    lat = np.clip(lat, -85, 85)
    return np.asarray(lon, float), np.degrees(np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)))


def _rings(geom: dict) -> list[list]:
    t, c = geom["type"], geom["coordinates"]
    if t == "Polygon":
        return c
    if t == "MultiPolygon":
        return [r for p in c for r in p]
    if t == "LineString":
        return [c]
    if t == "MultiLineString":
        return c
    return []


@lru_cache(maxsize=None)
def _layer(name: str, admin: str | None = None) -> list[dict]:
    """Carrega uma camada do Natural Earth já projetada (Mercator), com o retângulo de cada parte."""
    f = GEO / f"{name}.geojson"
    if not f.exists():
        return []
    out = []
    for feat in json.loads(f.read_text(encoding="utf-8"))["features"]:
        p = feat["properties"]
        if admin and p.get("admin") != admin:
            continue
        for ring in _rings(feat["geometry"]):
            a = np.asarray(ring, float)
            if len(a) < 2:
                continue
            x, y = _merc(a[:, 0], a[:, 1])
            out.append({"x": x, "y": y, "box": (x.min(), y.min(), x.max(), y.max()), "p": p})
    return out


_GEOCACHE = GEO / "geocode_cache.json"
_last_geo = 0.0


def _name_variants(name: str) -> list[str]:
    """'Tapajos River, Para, Brazil' → também 'Rio Tapajos, Para, Brazil', 'Tapajos, Para, Brazil'
    (o OpenStreetMap usa os nomes em português)."""
    out = [name]
    parts = [p.strip() for p in name.split(",")]
    m = re.match(r"^(.*?)\s+(River|Rio)$", parts[0], re.I)
    if m:
        out.append(", ".join([f"Rio {m.group(1)}"] + parts[1:]))
        out.append(", ".join([m.group(1)] + parts[1:]))
    return list(dict.fromkeys(out))  # nunca só a região: o marcador cairia no lugar errado


def geocode(name: str) -> tuple[float, float] | None:
    """(lon, lat) de um lugar pelo OpenStreetMap; tenta variações do nome antes de desistir."""
    for v in _name_variants(name):
        ll = _geocode_one(v)
        if ll:
            return ll
    return None


def _geocode_one(name: str) -> tuple[float, float] | None:
    """Uma consulta ao OpenStreetMap, com cache (1 consulta por segundo, como pede o serviço)."""
    global _last_geo
    cache = json.loads(_GEOCACHE.read_text(encoding="utf-8")) if _GEOCACHE.exists() else {}
    if name in cache:
        return tuple(cache[name]) if cache[name] else None
    wait = 1.1 - (time.time() - _last_geo)
    if wait > 0:
        time.sleep(wait)
    _last_geo = time.time()
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search", headers=UA, timeout=30,
                         params={"q": name, "format": "json", "limit": 1})
        hit = r.json()[0] if r.status_code == 200 and r.json() else None
    except Exception:
        hit = None
    val = [float(hit["lon"]), float(hit["lat"])] if hit else None
    cache[name] = val
    _GEOCACHE.parent.mkdir(parents=True, exist_ok=True)
    _GEOCACHE.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
    return tuple(val) if val else None


def resolve_places(places: list) -> list[dict]:
    """Aceita nomes ("Belém, Brazil") ou {"name", "lat", "lon"}. Devolve só os que achou."""
    out = []
    for p in places or []:
        if isinstance(p, dict):
            name = p.get("label") or p.get("name", "")
            ll = (p["lon"], p["lat"]) if "lat" in p and "lon" in p else geocode(p.get("name", ""))
        else:
            name, ll = str(p), geocode(str(p))
        if ll:
            label = name.split(",")[0].strip()
            mx, my = _merc(ll[0], ll[1])
            out.append({"label": label, "x": float(mx), "y": float(my)})
    return out


def _bezier(a, b, n=80, bend=0.18):
    """Arco suave de a até b (curvado para o lado, como rotas de documentário)."""
    (x0, y0), (x1, y1) = a, b
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    dx, dy = x1 - x0, y1 - y0
    cx, cy = mx - dy * bend, my + dx * bend
    t = np.linspace(0, 1, n)[:, None]
    pts = (1 - t) ** 2 * np.array([x0, y0]) + 2 * (1 - t) * t * np.array([cx, cy]) + t ** 2 * np.array([x1, y1])
    return pts


def _view_for(points: list[dict], aspect: float) -> tuple[float, float, float]:
    """Centro e largura (em unidades Mercator) que enquadram os pontos com folga."""
    xs, ys = [p["x"] for p in points], [p["y"] for p in points]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    span = max(max(xs) - min(xs), (max(ys) - min(ys)) * aspect, 6.0) * 1.7
    return cx, cy, span


BRAZIL_VIEW = (-53.0, float(_merc(0, -14.5)[1]), 58.0)


RIVER_NAMES = {"Amazonas": "Amazon"}


def _labels_for_view(view, w, h, reserved: list, fonts: dict) -> list[tuple]:
    """Escolhe os nomes de paÃ­ses, estados e rios que cabem na tela sem se sobrepor.
    Devolve (camada, x_merc, y_merc). Feito uma vez por trecho de zoom, para nÃ£o piscar."""
    cx, cy, span = view
    scale = w / span
    ox, oy = w / 2, h * 0.44

    def scr(x, y):
        return (x - cx) * scale + ox, (cy - y) * scale + oy

    cands = []  # (prioridade, texto, estilo, x, y)
    rank_max = 2 if span > 80 else 4 if span > 30 else 6
    seen = set()
    for c in _layer("ne_50m_admin_0_countries"):
        p = c["p"]
        if p.get("LABEL_X") is None or p.get("NAME") in seen or (p.get("LABELRANK") or 9) > rank_max:
            continue
        seen.add(p.get("NAME"))
        lx, ly = _merc(p["LABEL_X"], p["LABEL_Y"])
        cands.append((p.get("LABELRANK", 9), p["NAME"].upper(), "country", float(lx), float(ly)))
    if span < 40:
        seen = set()
        for s in _layer("ne_50m_admin_1_states_provinces", "Brazil"):
            p = s["p"]
            if p.get("name") in seen or p.get("longitude") is None:
                continue
            seen.add(p.get("name"))
            lx, ly = _merc(p["longitude"], p["latitude"])
            cands.append((7, p["name"].upper(), "state", float(lx), float(ly)))
    if span < 45:
        best: dict[str, tuple] = {}
        for r in _layer("ne_10m_rivers_lake_centerlines"):
            name = r["p"].get("name")
            if not name or (r["p"].get("scalerank") or 9) > 6:
                continue
            sx, sy = scr(r["x"], r["y"])
            inside = (sx > w * 0.08) & (sx < w * 0.92) & (sy > h * 0.08) & (sy < h * 0.78)
            if inside.sum() < 4:
                continue
            idx = np.flatnonzero(inside)
            i = idx[len(idx) // 2]
            score = inside.sum()
            if name not in best or score > best[name][0]:
                best[name] = (score, float(r["x"][i]), float(r["y"][i]))
        for name, (score, x, y) in best.items():
            cands.append((3, RIVER_NAMES.get(name, name), "river", x, y))
    cands.sort(key=lambda c: c[0])
    taken = list(reserved)
    out = []
    for _, text, style, x, y in cands:
        sx, sy = scr(x, y)
        if not (w * 0.04 < sx < w * 0.96 and h * 0.05 < sy < h * 0.80):
            continue
        key = (text, style)
        if key not in fonts:
            if style == "country":
                fonts[key] = _text_layer(text, _font(17, "bold"), (215, 228, 218, 120), shadow=False, spacing=4)
            elif style == "state":
                fonts[key] = _text_layer(text, _font(14, "bold"), (190, 210, 198, 85), shadow=False, spacing=3)
            else:
                fonts[key] = _text_layer(text, _font(22, "serif"), (150, 215, 228, 200), shadow=False)
        lay = fonts[key]
        box = (sx - lay.width / 2 + 20, sy - lay.height / 2 + 20, sx + lay.width / 2 - 20, sy + lay.height / 2 - 20)
        if any(not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in taken):
            continue
        taken.append(box)
        out.append((lay, x, y))
    return out


def _draw_base(box, bs: float, span_min: float) -> Image.Image:
    """Desenha a parte do mapa dentro de box (unidades Mercator) com bs pixels por unidade."""
    bx0, by0, bx1, by1 = box
    W, H = int((bx1 - bx0) * bs) + 2, int((by1 - by0) * bs) + 2
    img = Image.new("RGB", (W, H), OCEAN)
    d = ImageDraw.Draw(img)
    q = bs * span_min / 1920  # pixels da base por pixel da tela, no zoom mais prÃ³ximo

    def scr(x, y):
        return list(zip((x - bx0) * bs, (by1 - y) * bs))

    def vis(b):
        return not (b[2] < bx0 or b[0] > bx1 or b[3] < by0 or b[1] > by1)

    for c in _layer("ne_50m_admin_0_countries"):
        if vis(c["box"]):
            fill = LAND_HI if c["p"].get("ADMIN") == "Brazil" else LAND
            d.polygon(scr(c["x"], c["y"]), fill=fill, outline=BORDER, width=max(1, round(q)))
    if span_min < 70:
        for s in _layer("ne_50m_admin_1_states_provinces", "Brazil"):
            if vis(s["box"]):
                d.line(scr(s["x"], s["y"]), fill=(70, 106, 88), width=max(1, round(q)))
    for lk in _layer("ne_50m_lakes"):
        if vis(lk["box"]):
            d.polygon(scr(lk["x"], lk["y"]), fill=OCEAN)
    rank = 3 if span_min > 70 else 5 if span_min > 30 else 7
    rw = max(1, round(q * (1.4 if span_min > 30 else 2.2)))
    for r in _layer("ne_10m_rivers_lake_centerlines"):
        if (r["p"].get("scalerank") or 9) <= rank and vis(r["box"]):
            big = (r["p"].get("scalerank") or 9) <= 2
            d.line(scr(r["x"], r["y"]), fill=RIVER, width=rw + (round(q) if big else 0), joint="curve")
    return img


def render_map(spec: dict, seconds: float, out: Path, w: int, h: int, fps: int,
               fade_in: float = 0, fade_out: float = 0, poster: Path | None = None) -> Path:
    pts = resolve_places(spec.get("places", []))
    if not pts:
        raise ValueError(f"nenhum lugar do mapa foi encontrado: {spec.get('places')}")
    aspect = w / h
    frames = max(int(round(seconds * fps)), 1)
    multi = len(pts) > 1
    anim = min(seconds * 0.8, 4.5 if multi else 3.5)
    if multi:
        cx, cy, span = _view_for(pts, aspect)
        v0, v1 = (cx, cy, span * 1.25), (cx, cy, span * 1.02)
    else:
        p = pts[0]
        v0 = ((BRAZIL_VIEW[0] + p["x"]) / 2, (BRAZIL_VIEW[1] + p["y"]) / 2, BRAZIL_VIEW[2])
        v1 = (p["x"], p["y"], 18.0)

    views = []
    for f in range(frames):
        t = f / fps
        k = ease(t / max(seconds * 0.95, 0.1)) if multi else ease(t / anim)
        views.append((v0[0] + (v1[0] - v0[0]) * k, v0[1] + (v1[1] - v0[1]) * k, v0[2] * (v1[2] / v0[2]) ** k))

    def extent(v):
        cx, cy, span = v
        s = span / w
        return cx - w / 2 * s, cy - (h - h * 0.44) * s, cx + w / 2 * s, cy + h * 0.44 * s

    # trechos de zoom: cada um usa uma base desenhada uma vez sÃ³
    groups, cur = [], [0]
    for i in range(1, frames):
        spans = [views[j][2] for j in cur] + [views[i][2]]
        if max(spans) / min(spans) > 1.5:
            groups.append(cur)
            cur = [i]
        else:
            cur.append(i)
    groups.append(cur)

    # lado do nome de cada lugar, decidido na vista final (sem sobrepor outros lugares)
    pf = _font(34, "bold")
    place_layers = [_text_layer(p["label"], pf, OFFWHITE + (255,)) for p in pts]
    fcx, fcy, fspan = views[-1]
    fs = w / fspan
    spos = [((p["x"] - fcx) * fs + w / 2, (fcy - p["y"]) * fs + h * 0.44) for p in pts]
    sides, reserved = [], []
    for i, (sx, sy) in enumerate(spos):
        lay = place_layers[i]
        lw, lh = lay.width - 30, lay.height - 30
        for side in ("r", "l", "t", "b"):
            if side == "r":
                b = (sx + 22, sy - lh / 2, sx + 22 + lw, sy + lh / 2)
            elif side == "l":
                b = (sx - 22 - lw, sy - lh / 2, sx - 22, sy + lh / 2)
            elif side == "t":
                b = (sx - lw / 2, sy - 30 - lh, sx + lw / 2, sy - 30)
            else:
                b = (sx - lw / 2, sy + 30, sx + lw / 2, sy + 30 + lh)
            dots = [(x - 16, y - 16, x + 16, y + 16) for j, (x, y) in enumerate(spos) if j != i]
            clash = any(not (b[2] < o[0] or b[0] > o[2] or b[3] < o[1] or b[1] > o[3]) for o in reserved + dots)
            if not clash and 20 < b[0] and b[2] < w - 20 and 20 < b[1] and b[3] < h - 20:
                break
        sides.append(side)
        reserved.append(b)
        reserved.append((sx - 18, sy - 18, sx + 18, sy + 18))

    routes = [_bezier((a["x"], a["y"]), (b["x"], b["y"])) for a, b in zip(pts, pts[1:])]
    fonts: dict = {}
    writer = _Writer(out, w, h, fps, frames, fade_in, fade_out)
    poster_frame = None
    SS = 2
    for g in groups:
        span_min = min(views[i][2] for i in g)
        boxes = [extent(views[i]) for i in g]
        box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        bs = w * 1.25 / span_min  # pouca sobra: o recorte por quadro fica rápido
        base = _draw_base(box, bs, span_min)
        mid = views[g[len(g) // 2]]
        labels = _labels_for_view(mid, w, h, reserved, fonts)
        for f in g:
            t = f / fps
            cx, cy, span = views[f]
            scale = w / span
            l, top = (cx - w / 2 / scale - box[0]) * bs, (box[3] - (cy + h * 0.44 / scale)) * bs
            r, bot = l + w / scale * bs, top + h / scale * bs
            frame = base.transform((w, h), Image.EXTENT, (l, top, r, bot), Image.BILINEAR).convert("RGBA")

            def scr(x, y, k=1):
                return ((np.asarray(x) - cx) * scale + w / 2) * k, ((cy - np.asarray(y)) * scale + h * 0.44) * k

            for lay, x, y in labels:
                sx, sy = scr(x, y)
                _paste(frame, lay, (float(sx), float(sy)))
            # rotas e marcadores desenhados em 2x e reduzidos (bordas lisas)
            ov = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            n_routes = len(routes)
            seg_t = (t - 0.5) / max(anim - 0.5, 0.1) * n_routes
            appears = []
            for i in range(len(pts)):
                if not n_routes:
                    a = ease_out((t - anim * 0.75) / 0.6)
                elif i == 0:
                    a = ease_out((t - 0.1) / 0.4)
                else:
                    a = ease_out((seg_t - i + 0.05) * 3)
                appears.append(a)
            for i, rt in enumerate(routes):
                prog = min(max(seg_t - i, 0), 1)
                if prog <= 0:
                    continue
                rp = rt[: max(2, int(len(rt) * prog))]
                sx, sy = scr(rp[:, 0], rp[:, 1], SS)
                line = list(zip(sx, sy))
                d.line(line, fill=(0, 0, 0, 110), width=9 * SS, joint="curve")
                d.line(line, fill=GOLD + (255,), width=5 * SS, joint="curve")
                if prog < 1:
                    hx, hy = line[-1]
                    d.ellipse((hx - 9 * SS, hy - 9 * SS, hx + 9 * SS, hy + 9 * SS), fill=OFFWHITE + (255,))
            for i, p in enumerate(pts):
                a = appears[i]
                if a <= 0:
                    continue
                sx, sy = (float(v) for v in scr(p["x"], p["y"], SS))
                pulse = (t * 1.1 + i * 0.3) % 1.0
                rr = (12 + 34 * pulse) * SS
                d.ellipse((sx - rr, sy - rr, sx + rr, sy + rr), outline=GOLD + (int(200 * (1 - pulse) * a),), width=3 * SS)
                r0 = 11 * SS * min(1.0, a * 1.3)
                d.ellipse((sx - r0 - 3 * SS, sy - r0 - 3 * SS, sx + r0 + 3 * SS, sy + r0 + 3 * SS), fill=(0, 0, 0, int(160 * a)))
                d.ellipse((sx - r0, sy - r0, sx + r0, sy + r0), fill=GOLD + (255,))
            bb = ov.getbbox()
            if bb:  # reduz só a área desenhada
                bb = (bb[0] - bb[0] % SS, bb[1] - bb[1] % SS, bb[2] + (-bb[2]) % SS, bb[3] + (-bb[3]) % SS)
                part = ov.crop(bb).resize(((bb[2] - bb[0]) // SS, (bb[3] - bb[1]) // SS), Image.BILINEAR)
                frame.alpha_composite(part, (bb[0] // SS, bb[1] // SS))
            for i, p in enumerate(pts):
                if appears[i] <= 0:
                    continue
                sx, sy = (float(v) for v in scr(p["x"], p["y"]))
                lay, side = place_layers[i], sides[i]
                if side == "r":
                    _paste(frame, lay, (sx + 20, sy), appears[i], "lm")
                elif side == "l":
                    _paste(frame, lay, (sx - 20, sy), appears[i], "rm")
                elif side == "t":
                    _paste(frame, lay, (sx, sy - 30 - lay.height / 2 + 24), appears[i])
                else:
                    _paste(frame, lay, (sx, sy + 30 + lay.height / 2 - 24), appears[i])
            img = Image.blend(frame.convert("RGB"), _grain(w, h), 0.04)
            writer.write(img)
            if poster_frame is None and t >= min(anim + 0.3, seconds - 0.1):
                poster_frame = img
    writer.close()
    if poster:
        (poster_frame or img).save(poster, quality=88)
    return out

# --- linha do tempo ----------------------------------------------------------------------------

def render_timeline(spec: dict, seconds: float, out: Path, w: int, h: int, fps: int,
                    fade_in: float = 0, fade_out: float = 0, poster: Path | None = None,
                    photo: Path | None = None) -> Path:
    events = [e for e in spec.get("events", []) if e.get("year")][:5]
    if not events:
        raise ValueError("linha do tempo sem eventos")
    if len(events) == 1:  # um evento só: cartão de data (ano grande e o que aconteceu)
        card = {"value": str(events[0]["year"]), "label": events[0].get("label", ""), "count": False}
        return render_stat(card, seconds, out, w, h, fps, fade_in, fade_out, poster, photo)
    hi = spec.get("highlight")
    frames = max(int(round(seconds * fps)), 1)
    bg = background(w, h, photo).convert("RGBA")
    n = len(events)
    left, right, y = w * 0.12, w * 0.88, h * 0.47
    xs = [left + (right - left) * i / (n - 1) for i in range(n)]
    year_font, lab_font = _font(64, "black"), _font(30, "bold")
    years = [_text_layer(str(e["year"]), year_font, GOLD + (255,)) for e in events]
    labels = []
    colw = (right - left) / max(n - 1, 1) * 0.92 if n > 1 else 500
    for e in events:
        lines = _wrap(str(e.get("label", "")), lab_font, int(min(colw, 420)))[:3]
        labels.append([_text_layer(ln, lab_font, OFFWHITE + (255,)) for ln in lines])
    step = min(0.75, (seconds * 0.7) / n)
    writer = _Writer(out, w, h, fps, frames, fade_in, fade_out)
    poster_frame = None
    for f in range(frames):
        t = f / fps
        frame = bg.copy()
        d = ImageDraw.Draw(frame)
        prog = ease((t - 0.15) / (step * n))
        xe = left + (right - left) * prog
        d.line([(left - 40, y), (right + 40, y)], fill=(255, 255, 255, 40), width=4)
        d.line([(left - 40, y), (xe, y)], fill=GOLD + (255,), width=6)
        for i, x in enumerate(xs):
            a = ease_out((t - 0.15 - step * i) / 0.45)
            if a <= 0:
                continue
            big = hi is not None and i == hi
            r = (22 if big else 15) * min(1.0, a * 1.4)
            d.ellipse((x - r - 5, y - r - 5, x + r + 5, y + r + 5), fill=(0, 0, 0, int(140 * a)))
            d.ellipse((x - r, y - r, x + r, y + r), fill=GOLD + (255,) if a > 0.5 else OFFWHITE + (255,))
            dy = (1 - a) * 30
            _paste(frame, years[i], (x, y - 78 - dy), a)
            for j, lay in enumerate(labels[i]):
                _paste(frame, lay, (x, y + 70 + j * 42 + dy), a)
        writer.write(frame)
        if poster_frame is None and t >= min(step * n + 0.8, seconds - 0.1):
            poster_frame = frame.convert("RGB")
    writer.close()
    if poster:
        (poster_frame or frame.convert("RGB")).save(poster, quality=88)
    return out


# --- número em destaque ------------------------------------------------------------------------

def _split_number(value: str):
    m = re.match(r"^(.*?)(\d[\d,]*(?:\.\d+)?)(.*)$", value.strip())
    if not m:
        return None
    pre, num, suf = m.groups()
    dec = len(num.split(".")[1]) if "." in num else 0
    return pre, float(num.replace(",", "")), dec, "," in num, suf


def render_stat(spec: dict, seconds: float, out: Path, w: int, h: int, fps: int,
                fade_in: float = 0, fade_out: float = 0, poster: Path | None = None,
                photo: Path | None = None) -> Path:
    value, label = str(spec.get("value", "")).strip(), str(spec.get("label", "")).strip()
    if not value:
        raise ValueError("número sem valor")
    frames = max(int(round(seconds * fps)), 1)
    bg = background(w, h, photo).convert("RGBA")
    size = 210 if len(value) <= 10 else 150 if len(value) <= 16 else 110
    big = _font(size, "black")
    lab_font = _font(44, "bold")
    lab_lines = [_text_layer(ln, lab_font, OFFWHITE + (255,)) for ln in _wrap(label, lab_font, int(w * 0.7))[:2]]
    parts = _split_number(value) if spec.get("count", True) else None
    if parts and (parts[1] < 10 or re.match(r"\s*([<>~≈]|(under|over|about|nearly|almost))", value, re.I)):
        parts = None  # contar de 0 a 1 mostra "0 meter" quase o tempo todo: número pequeno entra pronto
    if parts and re.fullmatch(r"\s*1[0-9]{3}|20[0-9]{2}\s*", value):
        parts = None  # ano não se conta de 0 a 1688: entra pronto
    count_t = min(1.6, seconds * 0.4)
    cache: dict[str, Image.Image] = {}
    writer = _Writer(out, w, h, fps, frames, fade_in, fade_out)
    poster_frame = None
    cy = h * 0.42
    for f in range(frames):
        t = f / fps
        frame = bg.copy()
        if parts:
            pre, num, dec, comma, suf = parts
            cur = num * ease_out(t / count_t)
            s = f"{cur:,.{dec}f}" if comma else f"{cur:.{dec}f}"
            text = f"{pre}{s}{suf}"
        else:
            text = value
        if text not in cache:
            cache[text] = _text_layer(text, big, GOLD + (255,))
        a = ease_out(t / 0.35)
        sc = 0.92 + 0.08 * ease_out(t / 0.6) + 0.015 * t / seconds  # leve aproximação contínua
        lay = cache[text]
        if abs(sc - 1) > 0.002:
            lay = lay.resize((max(1, int(lay.width * sc)), max(1, int(lay.height * sc))), Image.BICUBIC)
        _paste(frame, lay, (w / 2, cy), a)
        d = ImageDraw.Draw(frame)
        la = ease_out((t - count_t * 0.6) / 0.5)
        if la > 0:
            lw = int(w * 0.12 * la)
            d.line([(w / 2 - lw, cy + size * 0.62), (w / 2 + lw, cy + size * 0.62)], fill=GOLD + (220,), width=5)
            for j, ll in enumerate(lab_lines):
                _paste(frame, ll, (w / 2, cy + size * 0.62 + 60 + j * 56 + (1 - la) * 20), la)
        writer.write(frame)
        if poster_frame is None and t >= min(count_t + 0.8, seconds - 0.1):
            poster_frame = frame.convert("RGB")
    writer.close()
    if poster:
        (poster_frame or frame.convert("RGB")).save(poster, quality=88)
    return out


# --- citação ----------------------------------------------------------------------------------

def render_quote(spec: dict, seconds: float, out: Path, w: int, h: int, fps: int,
                 fade_in: float = 0, fade_out: float = 0, poster: Path | None = None,
                 photo: Path | None = None) -> Path:
    text = str(spec.get("text", "")).strip().strip('"“”')
    by = str(spec.get("by", "")).strip()
    if not text:
        raise ValueError("citação sem texto")
    frames = max(int(round(seconds * fps)), 1)
    bg = background(w, h, photo).convert("RGBA")
    size = 64 if len(text) < 90 else 54 if len(text) < 150 else 46
    qf = _font(size, "serif")
    lines = _wrap(text, qf, int(w * 0.68))[:6]
    words = [(li, wd) for li, ln in enumerate(lines) for wd in ln.split()]
    lh = int(size * 1.35)
    top = h * 0.44 - len(lines) * lh / 2
    mark = _text_layer("“", _font(220, "serif"), GOLD + (255,), shadow=False)
    by_lay = _text_layer(f"— {by}".upper() if by else "", _font(30, "bold"), GOLD + (255,), spacing=3) if by else None
    reveal = min(seconds * 0.6, 0.12 * len(words) + 0.3)
    # posição de cada palavra (linhas centralizadas)
    pos = []
    for li, ln in enumerate(lines):
        lw = qf.getlength(ln)
        x = (w - lw) / 2
        for wd in ln.split():
            pos.append((x, top + li * lh, wd))
            x += qf.getlength(wd + " ")
    word_layers = [_text_layer(wd, qf, OFFWHITE + (255,)) for _, _, wd in pos]
    block_left = min(x for x, _, _ in pos)
    writer = _Writer(out, w, h, fps, frames, fade_in, fade_out)
    poster_frame = None
    for f in range(frames):
        t = f / fps
        frame = bg.copy()
        _paste(frame, mark, (block_left - 70, top + 30), ease_out(t / 0.4) * 0.9)
        for i, ((x, y, _), lay) in enumerate(zip(pos, word_layers)):
            a = ease_out((t - 0.2 - reveal * i / max(len(pos), 1)) / 0.35)
            if a > 0:
                frame.alpha_composite(_fade(lay, a), (int(x - 24), int(y - 24 + (1 - a) * 10)))
        if by_lay:
            _paste(frame, by_lay, (w / 2, top + len(lines) * lh + 50), ease_out((t - reveal - 0.1) / 0.5))
        writer.write(frame)
        if poster_frame is None and t >= min(reveal + 0.8, seconds - 0.1):
            poster_frame = frame.convert("RGB")
    writer.close()
    if poster:
        (poster_frame or frame.convert("RGB")).save(poster, quality=88)
    return out


def _fade(layer: Image.Image, alpha: float) -> Image.Image:
    if alpha >= 0.99:
        return layer
    out = layer.copy()
    out.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
    return out


# --- entrada única ------------------------------------------------------------------------------

def validate(vis: dict) -> str | None:
    """Motivo pelo qual a tomada de gráfico está incompleta, ou None se estiver boa."""
    k = vis.get("source")
    if k == "map":
        return None if vis.get("places") else "mapa sem 'places'"
    if k == "timeline":
        ev = [e for e in vis.get("events") or [] if isinstance(e, dict) and e.get("year")]
        return None if ev else "linha do tempo sem eventos"
    if k == "stat":
        return None if vis.get("value") else "número sem 'value'"
    if k == "quote":
        return None if vis.get("text") else "citação sem 'text'"
    return "tipo desconhecido"


def render(spec: dict, seconds: float, out: Path, w: int = 1920, h: int = 1080, fps: int = 30,
           fade_in: float = 0, fade_out: float = 0, poster: Path | None = None) -> Path:
    kind = spec.get("source")
    photo = Path(spec["bg"]) if spec.get("bg") else None
    args = dict(fade_in=fade_in, fade_out=fade_out, poster=poster)
    if kind == "map":
        return render_map(spec, seconds, out, w, h, fps, **args)
    if kind == "timeline":
        return render_timeline(spec, seconds, out, w, h, fps, photo=photo, **args)
    if kind == "stat":
        return render_stat(spec, seconds, out, w, h, fps, photo=photo, **args)
    if kind == "quote":
        return render_quote(spec, seconds, out, w, h, fps, photo=photo, **args)
    raise ValueError(f"gráfico desconhecido: {kind}")
