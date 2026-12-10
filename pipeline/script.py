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
                    "source": "archive_video | wikimedia | map | timeline | stat | quote | video | stock | ai",
                    "query": "2-5 English words naming exactly what is on screen, proper noun first (e.g. 'Fordlandia water tower', 'Henry Ford portrait', 'Ford rubber plantation workers'). No words like historic, photo, view, style. For graphics, a short description. Full image prompt only when source is ai",
                    "places": "map only: 1-4 real places in route order, geocodable, e.g. ['Dearborn, Michigan, USA', 'Fordlandia, Para, Brazil']",
                    "events": "timeline only: 2-5 items [{'year': '1928', 'label': 'max 5 words'}]",
                    "value": "stat only: the number as said, e.g. '$20 million'",
                    "label": "stat only: max 8 words explaining the number",
                    "text": "quote only: the exact quote (max 30 words)",
                    "by": "quote only: who said it, and the year if known",
                }
            ],
            "short_candidate": "true if this section works alone as a 30-58 s vertical clip",
        }
    ],
    "archive_searches": ["3-6 short searches (2-3 words) to find real historical film of this story in public-domain archives (U.S. National Archives, newsreels), e.g. 'Ford Brazil', 'rubber plantation', 'Amazon river 1930'"],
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


VISUAL_RULES = """- VISUALS (a professional documentary: every shot shows THIS story, never generic filler):
  - One visual per ~20 words of narration (a new shot every ~8 seconds), in the order things are said.
  - THE HOOK (section 1) decides whether the viewer stays: one visual per ~12 words (fast cuts),
    the single most striking real footage of the story first (archive film or real video of the place,
    never a graphic or a portrait as the very first shot), every shot a different image, and each
    shot a different subject (no two photos of the same building or person in the hook).
  - Never plan the same image twice in the video: every visual needs its own distinct query.
  - "archive_video": real historical film of the story's people, places and events. Searched in
    public-domain archives (U.S. National Archives, Ford Motor Company films, newsreels). Use it a lot
    for anything before ~1970 that was likely filmed.
  - "wikimedia": real photos of the specific people, places, buildings, objects and documents named.
  - Graphics, drawn by the channel (always on topic). Use them for about 20-30% of all visuals,
    at least one "map" per video, never two graphics in a row:
    "map" whenever a place or a journey matters (fill "places");
    "timeline" when the narration moves through dates (fill "events"; one event = a date card);
    "stat" when the narration says a striking number (fill "value" and "label");
    "quote" when the narration quotes a real person (fill "text" and "by").
    Graphics show ONLY facts the narration itself states.
  - "video": modern stock footage, only when it shows the actual place or thing named (e.g.
    "Tapajos river aerial", "rubber tapping latex"). Never mood filler (random jungle, clouds,
    sunsets, crowds). At most 25% of all visuals.
  - "stock": a modern photo of the specific thing; "ai": only historical scenes never photographed."""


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
{VISUAL_RULES}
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
- Every section needs one visual per ~20 words of narration, following the same visual types.
  Add any new specific facts to fact_check.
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





GRAPHICS = ("map", "timeline", "stat", "quote")


def plan_problems(sections: list[dict]) -> list[str]:
    """Confere o plano de tomadas: gráficos completos, pelo menos um mapa, proporções."""
    from .graphics import validate
    vis = [v for s in sections for v in s.get("visuals", [])]
    n = max(len(vis), 1)
    probs = [f"{v.get('source')}: {validate(v)}" for v in vis
             if v.get("source") in GRAPHICS and validate(v)]
    if not any(v.get("source") == "map" for v in vis):
        probs.append("nenhum mapa")
    g = sum(v.get("source") in GRAPHICS for v in vis) / n
    if not 0.12 <= g <= 0.40:
        probs.append(f"gráficos em {g:.0%} das tomadas (meta 20-30%)")
    stock = sum(v.get("source") == "video" for v in vis) / n
    if stock > 0.35:
        probs.append(f"vídeo de banco em {stock:.0%} das tomadas (máximo 25%)")
    queries = [v.get("query", "").strip().lower() for v in vis if v.get("source") not in GRAPHICS]
    dups = sorted({q for q in queries if q and queries.count(q) > 1})
    if dups:
        probs.append(f"a mesma busca em mais de uma tomada: {', '.join(dups[:4])}")
    if sections:
        hook = sections[0]
        hv = hook.get("visuals", [])
        words = len(hook.get("narration", "").split())
        if hv and hv[0].get("source") in GRAPHICS:
            probs.append("o gancho começa com gráfico (a 1ª tomada deve ser imagem real forte)")
        if words and len(hv) < words / 15:
            probs.append(f"gancho com {len(hv)} tomadas para {words} palavras (meta: 1 a cada ~12)")
    return probs


def replan_visuals(channel: Channel, data: dict) -> dict:
    """Refaz só as tomadas (visuals) de um roteiro pronto, sem mexer na narração.
    As fotos reais que já estavam no roteiro são oferecidas para reaproveitar."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=env("GEMINI_API_KEY", required=True))
    secs = [{"heading": s["heading"], "narration": s["narration"],
             "current_photos": [{"source": v["source"], "query": v["query"]} for v in s.get("visuals", [])
                                if v.get("source") in ("wikimedia", "ai")]}
            for s in data["sections"]]
    prompt = f"""You plan the visuals of a YouTube documentary about: {data.get('topic')}.
For EACH section below, write the full list of visuals, in narration order.
{VISUAL_RULES}
- Reuse a section's current_photos (same source and query) where they fit, e.g. portraits.
- Visual fields: {json.dumps(SCHEMA_HINT["sections"][0]["visuals"][0])}
- Return ONLY JSON: {{"archive_searches": [...], "sections": [{{"visuals": [...]}}]}} with exactly
  {len(secs)} sections, in the same order. archive_searches: {SCHEMA_HINT["archive_searches"][0]}

{json.dumps(secs, ensure_ascii=False)}"""
    config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.5)
    best = None
    for attempt in range(3):
        ans = json.loads(_generate_with_fallback(client, prompt, config).text)
        plan = ans.get("sections", [])
        if len(plan) != len(data["sections"]):
            print(f"  O plano veio com {len(plan)} seções em vez de {len(data['sections'])}. Pedindo de novo...")
            continue
        probs = plan_problems(plan)
        if best is None or len(probs) < len(best[1]):
            best = (ans, probs)
        if not probs:
            break
        print(f"  Plano com problemas ({'; '.join(probs[:4])}). Pedindo de novo...")
    if best is None:
        raise SystemExit("O Gemini não devolveu um plano completo. Tente de novo mais tarde.")
    ans, probs = best
    if probs:
        print(f"  Usando o melhor plano, com avisos: {'; '.join(probs[:6])}")
    for s, p in zip(data["sections"], ans["sections"]):
        s["visuals"] = [v for v in p.get("visuals", []) if v.get("query") or v.get("source") in GRAPHICS]
    data["archive_searches"] = ans.get("archive_searches") or data.get("archive_searches", [])
    return data


def describe_visual(v: dict) -> str:
    """Uma linha legível da tomada (para o script.md)."""
    k = v.get("source")
    if k == "map":
        return f"mapa: {' → '.join(str(p if not isinstance(p, dict) else p.get('name')) for p in v.get('places', []))}"
    if k == "timeline":
        return "linha do tempo: " + " | ".join(f"{e.get('year')} {e.get('label', '')}" for e in v.get("events", []))
    if k == "stat":
        return f"número: {v.get('value')} ({v.get('label', '')})"
    if k == "quote":
        return f"citação: \"{v.get('text')}\" ({v.get('by', '')})"
    return f"imagem ({k}): {v.get('query')}"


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
        lines += [f"> {describe_visual(v)}" for v in s.get("visuals", [])]
    lines += ["", "## Checar antes de aprovar", *[f"- [ ] {f}" for f in data.get("fact_check", [])]]
    gfx = [describe_visual(v) for s in data["sections"] for v in s.get("visuals", []) if v.get("source") in GRAPHICS]
    if gfx:
        lines += ["", "## Gráficos (aparecem na tela: confira datas, números, nomes e citações)",
                  *[f"- [ ] {g}" for g in gfx]]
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
