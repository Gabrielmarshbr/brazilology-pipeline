"""Confere com o Gemini (que enxerga imagens) se uma tomada combina com a cena.

As etiquetas dos bancos de imagem enganam: "latex" trazia luvas de hospital e "rubber tree" uma
planta de vaso. Aqui o Gemini vê as miniaturas dos candidatos e escolhe a que melhor ilustra o
trecho da narração, ou nenhuma. Uma chamada por tomada, com até 6 candidatos.
Se o Gemini estiver fora do ar ou sem cota, aceita o primeiro candidato (como antes).
"""
from __future__ import annotations

import json
import time

import requests

from .config import env

UA = {"User-Agent": "BrazilologyPipeline/0.1 (personal documentary project)"}
_client = None
_last_call = 0.0
_disabled = False
MIN_INTERVAL = 4.5  # segundos entre chamadas (limite por minuto do plano gratuito)


def _gemini():
    global _client
    if _client is None:
        from google import genai
        _client = genai.Client(api_key=env("GEMINI_API_KEY", required=True))
    return _client


def _thumb(url: str) -> bytes | None:
    try:
        r = requests.get(url, headers=UA, timeout=30)
        return r.content if r.status_code == 200 and len(r.content) > 1500 else None
    except Exception:
        return None


def ask(images: list, prompt: str) -> dict | None:
    """Pergunta ao Gemini (com imagens PIL ou bytes JPEG) e devolve o JSON da resposta.
    Respeita o limite por minuto do plano gratuito e alterna entre o modelo leve e o principal.
    Devolve None se o Gemini estiver fora do ar ou sem cota."""
    global _last_call, _disabled
    if _disabled:
        return None
    import io
    from google.genai import errors, types

    parts = []
    for im in images:
        if not isinstance(im, (bytes, bytearray)):
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=85)
            im = buf.getvalue()
        parts.append(types.Part.from_bytes(data=bytes(im), mime_type="image/jpeg"))
    models = [env("GEMINI_VISION_MODEL", "gemini-3.5-flash-lite"), env("GEMINI_MODEL", "gemini-3.5-flash")]
    for attempt in range(4):
        wait = MIN_INTERVAL - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        model = models[attempt % 2]
        try:
            _last_call = time.time()
            resp = _gemini().models.generate_content(
                model=model, contents=parts + [prompt],
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
            ans = json.loads(resp.text)
            if isinstance(ans, list):  # às vezes o Gemini devolve [ {...} ]
                ans = next((x for x in ans if isinstance(x, dict)), {})
            return ans if isinstance(ans, dict) else None
        except errors.APIError as e:
            if e.code == 429 and "quota" in str(e).lower() and "day" in str(e).lower():
                print("  Cota diária do Gemini acabou: o resto das escolhas é feito só pelas etiquetas.")
                _disabled = True
                return None
            time.sleep(8 * (attempt + 1))
        except Exception:
            time.sleep(5)
    return None


def available() -> bool:
    """False quando a cota diária do Gemini acabou: as escolhas deixam de ser checadas."""
    return not _disabled


def pick(cands: list[dict], query: str, scene: str, topic: str) -> dict | None:
    """Devolve o candidato que mostra de fato o que a narração diz, ou None se nenhum servir.
    Imagens genéricas (uma floresta qualquer, um pôr do sol) são recusadas: nota mínima 4 de 5
    (VISION_MIN_FIT no .env muda isso)."""
    cands = [c for c in cands if c.get("thumb")][:6]
    if not cands:
        return None
    if _disabled:
        return cands[0]
    imgs, kept = [], []
    for c in cands:
        data = _thumb(c["thumb"])
        if data:
            kept.append(c)
            imgs.append(data)
    if not kept:
        return None
    prompt = f"""For a documentary about {topic}, the narrator says: "{scene[:500]}"
Wanted shot: {query}.
The images are candidates 1 to {len(kept)}, in order. Which one best shows what the narrator is
talking about? Rate its fit:
5 = shows exactly the named subject (that place, person, object or event);
4 = clearly the same kind of thing in the right place or era (e.g. a real rubber tree for "rubber tree");
3 = plausible but generic filler (any forest, any river, any sunset, any crowd);
2 or 1 = wrong: another country's famous landmark, another meaning of the word (medical gloves for
"latex", a houseplant for a rubber plantation), cartoon/fantasy/CGI art, big text or logos on screen,
collages or multi-panel figures (panels labelled A, B, C), charts, diagrams or scientific figures,
scanned documents, letters or pages of text (a letter that merely mentions the person is NOT a photo of them),
false-colour satellite or remote-sensing images.
Reply JSON: {{"best": <candidate number>, "fit": <1-5>, "why": "<short reason>"}}"""
    ans = ask(imgs, prompt)
    if ans is None:
        return kept[0]
    best, fit = int(ans.get("best", 0) or 0), int(ans.get("fit", 0) or 0)
    if env("VISION_DEBUG"):
        print(f"    [{query}] -> {best} (nota {fit}): {ans.get('why', '')}")
    if 1 <= best <= len(kept) and fit >= int(env("VISION_MIN_FIT", "4")):
        return kept[best - 1]
    return None
