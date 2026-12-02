"""Etapa 1: gera o roteiro com a API gratuita do Gemini.

Saída em videos/<slug>/:
  script.json  -> o roteiro estruturado (é o que o resto do fluxo usa)
  script.md    -> versão para você ler e revisar com calma
"""
from __future__ import annotations

import json
from pathlib import Path

from .config import Channel, env, slugify, video_dir

SCHEMA_HINT = {
    "title_options": ["3 YouTube titles, max 60 characters each"],
    "thumbnail_text": "max 4 words, uppercase",
    "description": "YouTube description, 2 short paragraphs",
    "tags": ["10 tags"],
    "sections": [
        {
            "heading": "short internal name of the section",
            "narration": "the exact words the narrator says (100-180 words)",
            "visuals": [
                {
                    "source": "wikimedia | pexels | ai",
                    "query": "search terms in English (or an image prompt when source is ai)",
                }
            ],
            "short_candidate": "true if this section works alone as a 30-58 s vertical clip",
        }
    ],
    "sources": [{"title": "source name", "url": "link"}],
    "affiliate_products": [
        {
            "name": "product a viewer of this video would genuinely want (book, documentary, travel guide, gear)",
            "search": "short Amazon search terms for it",
            "why": "one line explaining the link to the video",
        }
    ],
    "fact_check": ["each specific fact, date or number stated, one per line, to verify"],
}


def build_prompt(channel: Channel, topic: str, theme: str, fmt: str, notes: str) -> str:
    rules = "\n".join(f"- {r}" for r in channel["style_rules"])
    lo, hi = channel["sections"]
    return f"""You write scripts for "{channel['name']}", a faceless English-language YouTube documentary channel.
Channel promise: {channel['tagline']}.

AUDIENCE: {channel['audience']}
NARRATOR: {channel['narrator']}

STYLE RULES:
{rules}

TASK: write the full script for a long video.
- Topic: {topic}
- Theme: {theme}
- Format: {fmt}
- Extra notes from the creator: {notes or 'none'}
- Length: about {channel['target_words']} words of narration in total, split into {lo} to {hi} sections.
- Each section gets 2 to 4 visuals. Prefer "wikimedia" for historical photos, maps, documents and
  paintings; "pexels" for modern places, nature and city footage; "ai" only for historical scenes
  that were never photographed.
- Mark 3 to 5 sections as short_candidate: true (they must make sense on their own).
- Write the narration to be read aloud: no headings, no bullet points, no stage directions.
- List real, well-known sources (books, museums, encyclopedias, academic or official sites) you
  actually relied on. If unsure about a URL, give the source name without a URL.
- Suggest 2 or 3 affiliate_products closely tied to the topic (a real book about it, a travel guide
  to the place, a documentary, a useful travel item). Only things that genuinely help the viewer.

Return ONLY valid JSON with exactly this shape:
{json.dumps(SCHEMA_HINT, indent=2)}
"""


def generate(channel: Channel, topic: str, theme: str, fmt: str, notes: str = "",
             slug: str | None = None) -> Path:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=env("GEMINI_API_KEY", required=True))
    model = env("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = build_prompt(channel, topic, theme, fmt, notes)
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json", temperature=0.8
        ),
    )
    data = json.loads(resp.text)
    data.update({"topic": topic, "theme": theme, "format": fmt, "status": "draft"})
    for s in data.get("sections", []):
        s["short_candidate"] = str(s.get("short_candidate", "")).lower() == "true" or s.get(
            "short_candidate"
        ) is True

    out = video_dir(slug or slugify(topic))
    (out / "script.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    write_review(out, data)
    return out


def write_review(out: Path, data: dict) -> None:
    words = sum(len(s["narration"].split()) for s in data["sections"])
    lines = [
        f"# {data['topic']}",
        "",
        f"Tema: {data['theme']} · Formato: {data['format']} · {words} palavras "
        f"(~{words / 150:.1f} min)",
        "",
        "## Títulos sugeridos",
        *[f"- {t}" for t in data.get("title_options", [])],
        "",
        f"Texto da miniatura: **{data.get('thumbnail_text', '')}**",
        "",
        "## Roteiro",
    ]
    for i, s in enumerate(data["sections"], 1):
        flag = " (bom para corte)" if s.get("short_candidate") else ""
        lines += ["", f"### {i}. {s['heading']}{flag}", "", s["narration"], ""]
        lines += [f"> imagem ({v['source']}): {v['query']}" for v in s.get("visuals", [])]
    lines += ["", "## Checar antes de aprovar", *[f"- [ ] {f}" for f in data.get("fact_check", [])]]
    lines += ["", "## Fontes", *[f"- {x.get('title')} {x.get('url', '')}" for x in data.get("sources", [])]]
    lines += ["", "## Produtos de afiliado sugeridos",
              *[f"- {p.get('name')} (busca: {p.get('search')}) - {p.get('why', '')}"
                for p in data.get("affiliate_products", [])]]
    lines += [
        "",
        "---",
        "Para corrigir algo, edite o script.json (campo narration de cada seção).",
        "Depois rode: python run.py approve <slug>",
    ]
    (out / "script.md").write_text("\n".join(lines), encoding="utf-8")
