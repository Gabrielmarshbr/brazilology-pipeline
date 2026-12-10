"""Etapa 7: monta o texto de publicação (videos/<slug>/publicar.txt).

Junta num arquivo só, pronto para copiar no YouTube:
título sugerido, descrição, capítulos com tempo, links de afiliado com o aviso obrigatório,
fontes, créditos das imagens e tags. Também prepara uma legenda curta para os cortes.
"""
from __future__ import annotations

import csv
from pathlib import Path
from urllib.parse import quote_plus

from .config import Channel, env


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

    credits = vdir / "images" / "credits.csv"
    if credits.exists():
        rows = [r for r in csv.DictReader(credits.open(encoding="utf-8"))
                if r["source"] not in ("placeholder",)]
        if rows:
            out.append("Image credits:")
            for r in rows:
                if r["source"].startswith("AI"):
                    out.append(f"- AI-generated recreation: {r['title']}")
                else:
                    out.append(f"- {r['title']} by {r['author']} ({r['license']}, {r['source']}) {r['page']}")
            out.append("")

    if any(v.get("source") == "map" for sec in data["sections"] for v in sec.get("visuals", [])):
        out += ["Maps: Natural Earth (public domain); place locations © OpenStreetMap contributors (ODbL).", ""]

    if data.get("music"):
        from .music import credit_lines
        out.append("Music:")
        out += [f"- {line}" for line in credit_lines(data["music"])]
        out.append("")

    out += [f"#Brazil #BrazilHistory #{channel['name']}", "",
            "=" * 60, "TAGS", "=" * 60, ", ".join(data.get("tags", [])), "",
            "=" * 60, "LEGENDA DOS CORTES (Shorts, TikTok, Reels)", "=" * 60,
            f"{titles[0]} 🇧🇷 Full documentary on {channel['handle']}",
            f"#Brazil #history #didyouknow #{channel['name']}", ""]
    target = vdir / "publicar.txt"
    target.write_text("\n".join(out), encoding="utf-8")
    return target
