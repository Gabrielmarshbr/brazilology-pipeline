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
    "title_options": ["3 YouTube titles, max 60 characters, main keyword near the start, curiosity without clickbait"],
    "thumbnail_text": "max 4 words, uppercase",
    "music_mood": "one of: documentary, mystery, epic, nature, brazilian, tense (background music that fits the story)",
    "description": "YouTube description, 3 short paragraphs (120-200 words): main keyword (and its spelling without accents) in the first sentence, what the viewer will learn, and a one-line invitation to subscribe",
    "tags": ["12 to 15 tags: main keyword, its variants and accent-free spelling, people, places, broader topics, Brazilology"],
    "sections": [
        {
            "heading": "chapter title shown to viewers on YouTube (2-6 words, with curiosity or keywords; never 'Hook', 'Intro' or 'Conclusion')",
            "narration": "the exact words the narrator says (100-180 words)",
            "visuals": [
                {
                    "source": "wikimedia | stock | video | archive_video | ai",
                    "query": "2-4 English search words, proper noun first (e.g. 'Fordlandia water tower', 'Tapajos river'); no words like historic, photo, view, style. Full image prompt only when source is ai",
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
- Use "video" (free stock footage) for 3 to 6 visuals of moving nature or places: rivers, forests,
  waves, cities, animals. Use "archive_video" only when real historical film of that exact subject is
  likely to exist (e.g. "Ford assembly line"). People, documents and specific historical moments stay photos.
- Each section gets 2 to 4 visuals. Prefer "wikimedia" for historical photos, maps, documents and
  paintings; "stock" for modern places, nature, food and city photos; "ai" only for historical scenes
  that were never photographed.
- HOOK (first section, 80-120 words): the first two sentences must say the main keyword and the most
  surprising fact of the story. No slow scene-setting, no geography first, no "Welcome to the channel".
  Open 2 or 3 loops (questions or teased facts) that the video pays off later.
- RETENTION: end every section with a reason to keep watching (a teaser of what comes next, an open
  question). Start each section with something concrete, never a summary.
- SOUND HUMAN: conversational, like a friend telling a story. Use contractions (it's, didn't, can't),
  talk to the viewer ("picture this", "here's the thing"), mix very short sentences with longer ones.
  Avoid AI clichés: "delve", "tapestry", "testament to", "plucked straight out", "little did they know",
  "the answer involves", "in conclusion", "it is worth noting".
- CALLS TO ACTION: one short subscribe line around the middle, at the START of a section that is not a
  short_candidate ("Quick pause. If you're enjoying this story, subscribe..."), and at the end a light
  invitation that teases a related Brazilology story. Nothing else.
- Mark 3 to 5 sections as short_candidate: true (they must make sense on their own and start strong).
- Write the narration to be read aloud: no headings, no bullet points, no stage directions.
- List real, well-known sources (books, museums, encyclopedias, academic or official sites) you
  actually relied on. If unsure about a URL, give the source name without a URL.
- Suggest 2 or 3 affiliate_products closely tied to the topic (a real book about it, a travel guide
  to the place, a documentary, a useful travel item). Only things that genuinely help the viewer.

Return ONLY valid JSON with exactly this shape:
{json.dumps(SCHEMA_HINT, indent=2)}
"""


def _generate_with_fallback(client, prompt: str, config):
    """Tenta o modelo principal e, se o Google estiver sobrecarregado (503/429/500),
    espera e tenta de novo; depois passa para os modelos reserva (GEMINI_FALLBACK_MODELS)."""
    import time
    from google.genai import errors

    main = env("GEMINI_MODEL", "gemini-3.5-flash")
    extra = env("GEMINI_FALLBACK_MODELS", "gemini-3.8-flash,gemini-3.5-flash-lite") or ""
    models = [main] + [m.strip() for m in extra.split(",") if m.strip() and m.strip() != main]
    last = None
    for model in models:
        for attempt, wait in enumerate((0, 20, 60), 1):
            if wait:
                print(f"  Gemini ocupado. Nova tentativa em {wait} s ({model}, {attempt}/3)...")
                time.sleep(wait)
            try:
                resp = client.models.generate_content(model=model, contents=prompt, config=config)
                if model != main:
                    print(f"  Roteiro gerado com o modelo reserva {model}.")
                return resp
            except errors.APIError as e:
                last = e
                if e.code not in (429, 500, 503):
                    raise
        print(f"  {model} continua indisponível; tentando o próximo modelo.")
    raise SystemExit(f"O Gemini está sobrecarregado agora. Tente de novo mais tarde.\nÚltimo erro: {last}")


def _word_count(data: dict) -> int:
    return sum(len(s.get("narration", "").split()) for s in data.get("sections", []))


def _ensure_length(client, config, channel: Channel, data: dict, rounds: int = 2) -> dict:
    """Se o roteiro vier curto (menos de 85% da meta), pede ao Gemini para ampliar.
    Faz no máximo `rounds` tentativas e avisa se ainda ficar curto."""
    target = channel["target_words"]
    minimum = int(target * 0.85)
    for i in range(1, rounds + 1):
        words = _word_count(data)
        if words >= minimum:
            return data
        print(f"  Roteiro curto ({words} de ~{target} palavras). Pedindo para ampliar ({i}/{rounds})...")
        lo, hi = channel["sections"]
        prompt = f"""This documentary script is too short: {words} words of narration, but it needs about
{target} words (at least {minimum}). Expand it while keeping the same JSON shape, tone and facts.
- Keep {lo} to {hi} sections; you may add sections where the story has more to tell.
- Add concrete, verifiable details (names, places, dates, numbers) and a new question or twist
  every 60-90 seconds. Do not invent facts; mark uncertainty ("historians believe...").
- Every section needs 2 to 4 visuals. Add any new specific facts to fact_check.
- Return ONLY the full expanded JSON.

{json.dumps(data, ensure_ascii=False)}"""
        try:
            resp = _generate_with_fallback(client, prompt, config)
            bigger = json.loads(resp.text)
        except (SystemExit, ValueError) as e:
            print(f"  Não deu para ampliar agora: {e}")
            break
        if _word_count(bigger) > words:
            data = bigger
    words = _word_count(data)
    if words < minimum:
        print(f"  ATENÇÃO: o roteiro ficou com {words} palavras (meta ~{target}). "
              "Gere de novo mais tarde ou amplie na revisão.")
    return data


def generate(channel: Channel, topic: str, theme: str, fmt: str, notes: str = "",
             slug: str | None = None) -> Path:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=env("GEMINI_API_KEY", required=True))
    prompt = build_prompt(channel, topic, theme, fmt, notes)
    config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.8)
    resp = _generate_with_fallback(client, prompt, config)
    data = json.loads(resp.text)
    data = _ensure_length(client, config, channel, data)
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
