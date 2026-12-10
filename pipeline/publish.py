"""Etapa 7: monta o texto de publicação (videos/<slug>/publicar.txt).

Junta num arquivo só, pronto para copiar no YouTube:
título sugerido, descrição, capítulos com tempo, links de afiliado com o aviso obrigatório,
fontes, créditos das imagens e tags. Também prepara uma legenda curta para os cortes.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
from urllib.parse import quote_plus

from .config import Channel, env

NL = chr(10)  # quebra de linha


def _stamp(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def affiliate_links(channel: Channel, products: list[dict]) -> list[str]:
    cfg = channel.get("affiliates", {}) or {}
    tag = env("AMAZON_TAG")
    if not cfg.get("enabled") or not products:
        return []
    domain = cfg.get("amazon_domain", "www.amazon.com")
    lines = []
    for p in products:
        url = f"https://{domain}/s?k={quote_plus(p.get('search') or p.get('name', ''))}"
        if tag:
            url += f"&tag={tag}"
        lines.append(f"▸ {p.get('name')}: {url}")
    return lines


def image_credits(csv_path: Path) -> tuple[list[str], list[str]] | None:
    """Créditos sem repetição. Curto (descrição): domínio público e Pixabay agrupados numa linha,
    CC BY/BY-SA com título, autor e licença (exigência da licença). Completo (comentário): com links."""
    if not csv_path.exists():
        return None
    rows = [r for r in csv.DictReader(csv_path.open(encoding="utf-8"))
            if r["source"] not in ("placeholder", "") and r.get("page") not in ("", "-")]
    seen, uniq = set(), []
    for r in rows:
        key = r["page"] or r["title"]
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    if not uniq:
        return None
    archive = [r for r in uniq if "archive film" in r["source"].lower()]
    pixabay = [r for r in uniq if r["source"].lower().startswith("pixabay")]
    cc = [r for r in uniq if r not in archive and r not in pixabay and r["license"].lower().startswith("cc by")]
    pd = [r for r in uniq if r not in archive and r not in pixabay and r not in cc]
    short = []
    if archive:
        cols = sorted({r["license"].split("(")[-1].rstrip(")") for r in archive})
        short.append(f"- Archive film: {', '.join(cols)}, via Internet Archive (public domain)")
    for r in cc:
        title = re.sub(r"\.(jpe?g|png|tiff?|webm|ogv)$", "", r["title"], flags=re.I)
        author = re.sub(r"\s+", " ", r["author"])[:60]
        short.append(f"- {title[:70]}: {author} ({r['license']})")
    if pd:
        short.append(f"- Public domain images via Wikimedia Commons ({len(pd)})")
    if pixabay:
        short.append(f"- Stock footage and photos: Pixabay ({len(pixabay)})")
    def clean(r):
        title = re.sub(r"\.(jpe?g|png|tiff?|webm|ogv)$", "", r["title"], flags=re.I)[:80]
        author = re.sub(r"\s+", " ", r["author"]).strip()[:60] or "unknown"
        return title, author
    # o comentário do YouTube aceita 10.000 caracteres: CC BY com título, autor, licença e link
    # (exigência da licença); domínio público e Pixabay sem autor, só com o link
    full = []
    for r in cc:
        title, author = clean(r)
        full.append(f"- {title}: {author} ({r['license']}) {r['page']}")
    for r in pd + archive:
        full.append(f"- {clean(r)[0]} (public domain) {r['page']}")
    for r in pixabay:
        full.append(f"- Pixabay: {r['page']}")
    if sum(len(x) + 1 for x in full) > 9500:  # ainda grande: links só onde a licença exige
        full = full[:len(cc)] + short[:1] + short[len(cc) + 1:] if archive else full[:len(cc)] + short[len(cc):]
    return short, full


def build(channel: Channel, data: dict, vdir: Path) -> Path:
    durations = data.get("durations", [])
    titles = data.get("title_options") or [data["topic"]]
    out = [f"TÍTULO (escolha um): " + " | ".join(titles), "", "=" * 60, "DESCRIÇÃO", "=" * 60, ""]
    out += [data.get("description", "").strip(), ""]

    # capítulos: o YouTube exige o primeiro em 0:00 e pelo menos 3, com 10 s ou mais cada
    if durations and len(durations) >= 3:
        out.append("Chapters:")
        t = 0.0
        for sec, d in zip(data["sections"], durations):
            out.append(f"{_stamp(t)} {sec['heading']}")
            t += d
        out.append("")

    links = affiliate_links(channel, data.get("affiliate_products", []))
    if links:
        out += ["📚 Go deeper:", *links, "", channel["affiliates"]["disclosure"], ""]

    if data.get("sources"):
        out.append("Sources:")
        out += [f"- {s.get('title')}" + (f" {s['url']}" if s.get("url") else "") for s in data["sources"]]
        out.append("")

    pinned = []  # créditos completos, para um comentário fixado se a descrição ficar longa
    credit_block = image_credits(vdir / "images" / "credits.csv")
    if credit_block:
        short, full = credit_block
        out += ["Credits:", *short, ""]
        pinned = ["Full image and footage credits:", *full]
    if any(v.get("source") == "map" for sec in data["sections"] for v in sec.get("visuals", [])):
        out += ["Maps: Natural Earth (public domain); place locations © OpenStreetMap contributors (ODbL).", ""]

    if data.get("music"):
        from .music import credit_lines
        out.append("Music:")
        out += [f"- {line}" for line in credit_lines(data["music"])]
        out.append("")

    out += [f"#Brazil #BrazilHistory #{channel['name']}", ""]
    desc_start = out.index("DESCRIÇÃO") + 3
    if len(NL.join(out[desc_start:])) > 4900 and pinned:
        # descrição longa demais para o YouTube (máx. 5000): créditos vão para o comentário fixado
        i = out.index("Credits:")
        j = out.index("", i)
        out[i:j + 1] = ["Credits: full list of images, archive film and licenses in the pinned comment.", ""]
    size = len(NL.join(out[desc_start:]))
    out += [f"(descrição: {size} de 5000 caracteres)", "",
            "=" * 60, "TAGS", "=" * 60, ", ".join(data.get("tags", [])), "",
            "=" * 60, "LEGENDA DOS CORTES (Shorts, TikTok, Reels)", "=" * 60,
            f"{titles[0]} 🇧🇷 Full documentary on {channel['handle']}",
            f"#Brazil #history #didyouknow #{channel['name']}", ""]
    if pinned:
        out += ["=" * 60, "COMENTÁRIO FIXADO (créditos completos; cole como comentário e fixe)", "=" * 60, *pinned, ""]
    target = vdir / "publicar.txt"
    target.write_text("\n".join(out), encoding="utf-8")
    return target
