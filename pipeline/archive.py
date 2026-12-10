"""Filmes de arquivo em domínio público (Internet Archive), escolhidos cena por cena.

Só entram coleções confiáveis quanto aos direitos:
  - usgovfilms / FedFlix: filmes do governo dos EUA e do Arquivo Nacional (inclui a coleção de
    filmes da Ford Motor Company, doada ao Arquivo Nacional, com cenas reais da Fordlândia);
  - prelinger: Prelinger Archives (domínio público);
  - universal_newsreels: cinejornais da Universal (1929-1967), doados ao Arquivo Nacional.

Como funciona:
  1. busca filmes com as palavras de arquivo do roteiro (archive_searches) e das tomadas;
  2. tira um quadro a cada ~7 s de cada filme (direto do servidor, sem baixar o filme inteiro);
  3. o Gemini descreve cada quadro (uma vez só por filme; fica em cache/archive/<id>/captions.json);
  4. para cada tomada, o Gemini lê as descrições e escolhe o trecho que mostra o que a narração diz.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .config import ROOT

UA = {"User-Agent": "BrazilologyPipeline/0.1 (personal documentary project)"}
CACHE = ROOT / "cache" / "archive"
TRUSTED = {
    "usgovfilms": "Public domain (U.S. National Archives)",
    "FedFlix": "Public domain (U.S. National Archives)",
    "prelinger": "Public domain (Prelinger Archives)",
    "universal_newsreels": "Public domain (Universal Newsreels, U.S. National Archives)",
}
MAX_FILMS = 10
MIN_GAP = 12  # segundos: o mesmo trecho de um filme não aparece duas vezes


def _json(url: str, params: dict | None = None) -> dict:
    for _ in range(3):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=40)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
    return {}


def search(query: str, rows: int = 10) -> list[str]:
    """Identificadores de filmes das coleções confiáveis para a busca."""
    words = re.sub(r"[^\w\s]", " ", query).split()
    if not words:
        return []
    cols = " OR ".join(TRUSTED)
    q = f"({' '.join(words)}) AND mediatype:movies AND collection:({cols})"
    d = _json("https://archive.org/advancedsearch.php",
              {"q": q, "fl[]": "identifier", "rows": rows, "output": "json"})
    return [x["identifier"] for x in d.get("response", {}).get("docs", [])]


def film(ident: str) -> dict | None:
    """Dados do filme (arquivo de vídeo, duração, título, licença), com cache em disco."""
    folder = CACHE / ident
    meta_f = folder / "meta.json"
    if meta_f.exists():
        return json.loads(meta_f.read_text(encoding="utf-8")) or None
    d = _json(f"https://archive.org/metadata/{ident}")
    m = d.get("metadata") or {}
    cols = m.get("collection") or []
    cols = [cols] if isinstance(cols, str) else cols
    lic = next((TRUSTED[c] for c in cols if c in TRUSTED), None)
    vids = [f for f in d.get("files", []) if f.get("name", "").endswith(".mp4") and f.get("length")]
    out = None
    if lic and vids:
        best = max(vids, key=lambda f: (int(f.get("width") or 0), f.get("format") == "h.264 IA"))
        try:
            length = float(best["length"]) if ":" not in str(best["length"]) else \
                sum(float(x) * 60 ** i for i, x in enumerate(reversed(str(best["length"]).split(":"))))
        except ValueError:
            length = 0
        if 20 <= length <= 3600:
            desc = re.sub(r"<[^>]+>", " ", m.get("description") or "")
            out = {"id": ident, "title": m.get("title") or ident, "date": str(m.get("date") or "")[:4],
                   "url": f"https://archive.org/download/{ident}/{best['name']}", "length": length,
                   "license": lic, "page": f"https://archive.org/details/{ident}",
                   "author": m.get("creator") or "U.S. National Archives" if "usgov" in " ".join(cols) else
                   (m.get("creator") or "Prelinger Archives"),
                   "description": re.sub(r"\s+", " ", desc)[:1500]}
    folder.mkdir(parents=True, exist_ok=True)
    meta_f.write_text(json.dumps(out or {}, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def _grab_frame(url: str, t: float, out: Path) -> bool:
    if out.exists():
        return True
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-user_agent", UA["User-Agent"],
                        "-ss", f"{t:.1f}", "-i", url, "-frames:v", "1", "-vf", "scale=320:-2",
                        str(out)], capture_output=True)
    return r.returncode == 0 and out.exists()


def frames(f: dict) -> list[tuple[float, Path]]:
    """Um quadro a cada ~7 s (no máximo 60 por filme), guardado em cache."""
    folder = CACHE / f["id"] / "frames"
    folder.mkdir(parents=True, exist_ok=True)
    step = max(7.0, f["length"] / 60)
    times = [3 + i * step for i in range(int((f["length"] - 6) // step) + 1)]
    outs = [folder / f"t{int(t):05d}.jpg" for t in times]
    with ThreadPoolExecutor(6) as ex:
        ok = list(ex.map(lambda a: _grab_frame(f["url"], *a), zip(times, outs)))
    return [(t, o) for t, o, good in zip(times, outs, ok) if good]


def _grid(items: list[tuple[int, Path]]) -> Image.Image:
    cols, tw, th = 5, 320, 200
    rows = math.ceil(len(items) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * th), (0, 0, 0))
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("arialbd.ttf", 26)
    except OSError:
        font = ImageFont.load_default()
    for k, (n, p) in enumerate(items):
        x, y = (k % cols) * tw, (k // cols) * th
        try:
            sheet.paste(ImageOps.pad(Image.open(p).convert("RGB"), (tw - 4, th - 4)), (x + 2, y + 2))
        except Exception:
            pass
        d.rectangle((x + 4, y + 4, x + 48, y + 36), fill=(255, 210, 0))
        d.text((x + 10, y + 6), str(n), fill=(0, 0, 0), font=font)
    return sheet


def captions(f: dict) -> list[dict]:
    """Descrição curta de cada quadro do filme, feita pelo Gemini uma vez e guardada em cache."""
    cap_f = CACHE / f["id"] / "captions.json"
    if cap_f.exists():
        return json.loads(cap_f.read_text(encoding="utf-8"))
    from . import vision
    fr = frames(f)
    out: list[dict] = []
    for start in range(0, len(fr), 20):
        chunk = fr[start:start + 20]
        grid = _grid([(i + 1, p) for i, (_, p) in enumerate(chunk)])
        prompt = f"""These are numbered frames from the archive film "{f['title']}" ({f['date']}).
Catalog description: {f['description'][:800]}
For EACH numbered frame, describe in at most 14 words what is visibly on screen (people, place,
action, objects). Use the catalog only to name things you can actually see. Set "ok": false for
title cards, text-only frames, black or blank frames, heavy damage or blur.
Reply JSON: {{"frames": [{{"n": 1, "desc": "...", "ok": true}}, ...]}}"""
        ans = vision.ask([grid], prompt)
        got = {int(x.get("n", 0)): x for x in (ans or {}).get("frames", []) if isinstance(x, dict)}
        for i, (t, _) in enumerate(chunk, 1):
            g = got.get(i)
            if g:
                out.append({"t": t, "desc": str(g.get("desc", ""))[:160], "ok": bool(g.get("ok", True))})
        if ans is None:  # Gemini fora do ar: não guarda cache incompleto
            return out
    cap_f.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


STOP = {"with", "from", "into", "the", "and", "for", "film", "footage", "historic", "historical", "old",
         "vintage", "scenes", "scene"}


def related(f: dict, search_text: str) -> bool:
    """O filme fala do assunto? Pelo menos metade das palavras da busca (sem anos e palavras vazias)
    precisa aparecer no título ou na descrição do catálogo."""
    words = [w for w in re.findall(r"[a-z]{4,}", search_text.lower()) if w not in STOP]
    if not words:
        return True
    hay = (f["title"] + " " + f["description"]).lower()
    hits = sum(1 for w in words if w[:6] in hay)
    return hits >= max(1, math.ceil(len(words) / 2))


def _too_dark(frame: Path) -> bool:
    """Quadro quase preto (fim de cena, filme subexposto): fica de fora."""
    try:
        from PIL import ImageStat
        return ImageStat.Stat(Image.open(frame).convert("L")).mean[0] < 45
    except Exception:
        return False


class Library:
    """Os filmes de arquivo de um vídeo e as cenas já usadas."""

    def __init__(self, searches: list[str]):
        self.searches = [s for s in dict.fromkeys(x.strip() for x in searches) if s]
        self.films: list[dict] | None = None
        self.used: dict[str, list[float]] = {}

    def _load(self) -> None:
        ids: list[tuple[str, str]] = []
        for s in self.searches:
            for i in search(s):
                if i not in [x for x, _ in ids]:
                    ids.append((i, s))
        self.films = []
        for i, s in ids:
            if len(self.films) >= MAX_FILMS:
                break
            f = film(i)
            if f and not related(f, s):
                continue  # a busca do Internet Archive é larga: um comercial de queijo veio por "plantation"
            if f:
                print(f"    arquivo: {f['title']} ({f['date']}, {f['length'] / 60:.0f} min)")
                f["captions"] = captions(f)
                self.films.append(f)

    def _damaged(self, f: dict, t: float) -> bool:
        """Película muito estragada (manchas brancas, riscos, borrões cobrindo a imagem) parece amadora.
        O Gemini olha o quadro escolhido e o seguinte; o veredito fica guardado no cache do filme."""
        from . import vision
        memo_path = CACHE / f["id"] / "damage.json"
        memo = json.loads(memo_path.read_text(encoding="utf-8")) if memo_path.exists() else {}
        k = str(int(t))
        if k not in memo:
            frames_dir = CACHE / f["id"] / "frames"
            caps = [c["t"] for c in f["captions"]]
            nxt = next((c for c in caps if c > t), None)
            imgs = [Image.open(frames_dir / f"t{int(x):05d}.jpg") for x in ([t, nxt] if nxt else [t])
                    if (frames_dir / f"t{int(x):05d}.jpg").exists()]
            # nota de 1 a 5; só o 5 é recusado (o Gemini dá 4 até para quadros limpos, testado)
            ans = vision.ask(imgs[:1], """A frame from a 1930s film. Rate how much print DAMAGE distracts a viewer, ignoring normal grain,
softness, low contrast and black-and-white: 1 = clean for its age; 2 = a few specks; 3 = noticeable specks
or scratches; 4 = many white/black spots or blotches over large parts of the picture; 5 = picture badly
obscured. Reply JSON: {"damage": 1-5}""") or {}
            try:
                memo[k] = int(ans.get("damage", 1)) >= 5
            except (TypeError, ValueError):
                memo[k] = False
            memo_path.write_text(json.dumps(memo), encoding="utf-8")
        return memo[k]

    def pick(self, query: str, scene: str, topic: str, min_fit: int = 4) -> dict | None:
        """Melhor trecho de arquivo para a tomada, como candidato de vídeo para images.grab_video."""
        if self.films is None:
            print("  Montando a biblioteca de filmes de arquivo (só na primeira vez demora)...")
            self._load()
        if not self.films:
            return None
        from . import vision
        lines, index = [], {}
        for fi, f in enumerate(self.films, 1):
            caps = f["captions"]
            for ci, c in enumerate(caps):
                if not c["ok"] or any(abs(c["t"] - u) < MIN_GAP for u in self.used.get(f["id"], [])):
                    continue
                if _too_dark(CACHE / f["id"] / "frames" / f"t{int(c['t']):05d}.jpg"):
                    continue
                # o trecho dura ~8 s: a cena seguinte também precisa servir (sem cartela de fim,
                # texto ou tela preta; "End of Recording" apareceu assim no vídeo 1)
                nxt = caps[ci + 1] if ci + 1 < len(caps) else None
                if nxt is None or not nxt["ok"] or nxt["t"] - c["t"] > 20 or                         _too_dark(CACHE / f["id"] / "frames" / f"t{int(nxt['t']):05d}.jpg"):
                    continue
                key = f"F{fi}@{int(c['t'])}"
                index[key] = (f, c["t"])
                lines.append(f"{key} | {f['title']} ({f['date']}) | {c['desc']}")
        if not lines:
            return None
        if len(lines) > 260:  # mantém a pergunta curta: fica com as cenas que mais lembram a tomada
            words = set(re.findall(r"[a-z]{4,}", (query + " " + scene).lower()))
            lines.sort(key=lambda ln: -len(words & set(re.findall(r"[a-z]{4,}", ln.lower()))))
            lines = lines[:260]
        prompt = f"""You choose archive footage for a documentary about {topic}.
The narrator says: "{scene[:500]}"
Wanted shot: {query}
Archive frames (key | film | what is on screen):
{chr(10).join(lines)}

Pick the ONE frame whose footage best shows what the narrator is saying at that moment.
fit: 5 = shows exactly this story's subject (the same place, people or event);
4 = the right subject and era, a slightly different moment; 3 = same era or region but generic;
2 or 1 = unrelated. Do not pick footage of another country or subject when the narration is specific.
Reply JSON: {{"key": "F1@57", "fit": 1-5, "why": "short"}}"""
        for _ in range(3):  # até 3 tentativas: um quadro recusado pela película sai da lista
            ans = vision.ask([], prompt)
            if not ans or ans.get("key") not in index or int(ans.get("fit", 0)) < min_fit:
                return None
            f, t = index[ans["key"]]
            if not self._damaged(f, t):
                break
            self.used.setdefault(f["id"], []).append(t)  # não volta a ser oferecido
            prompt = prompt.replace(next(ln for ln in lines if ln.startswith(ans["key"] + " ")) + chr(10), "")
        else:
            return None
        self.used.setdefault(f["id"], []).append(t)
        return {"url": f["url"], "source": "Internet Archive (archive film)", "title": f"{f['title']} ({f['date']})",
                "author": f["author"], "license": f["license"], "page": f["page"], "kind": "video",
                "ext": ".mp4", "duration": f["length"], "start": max(t - 0.5, 0), "text": f["title"],
                "thumb": None}
