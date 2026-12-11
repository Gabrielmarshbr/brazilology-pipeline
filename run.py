"""Brazilology: fluxo de produção de vídeos.

Uso (no terminal, dentro da pasta do projeto):
  python run.py new "Fordlândia: Henry Ford's lost city in the Amazon" --theme history --format "The Untold Story"
  (revise videos/<slug>/script.md e, se precisar, edite videos/<slug>/script.json)
  python run.py approve <slug>
  python run.py build <slug>          # narração, imagens, legendas, vídeo e cortes
  python run.py images <slug>         # só busca as imagens de novo
  python run.py render <slug>         # só remonta o vídeo (depois de trocar imagens à mão)
  python run.py visuals <slug>        # refaz o plano de tomadas (arquivo, fotos, gráficos) sem mexer no texto
  python run.py reshot <slug> s07_5   # troca só essa tomada (--query "nova busca"), depois render
  python run.py list                  # mostra os vídeos e o status de cada um
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from pipeline import assemble, images, music, publish, script, shorts, subtitles, thumbnail, tts
from pipeline.config import ROOT, load_channel, video_dir


def _load(slug: str) -> tuple[dict, "Path"]:
    vdir = ROOT / "videos" / slug
    f = vdir / "script.json"
    if not f.exists():
        sys.exit(f"Não achei {f}. Rode primeiro: python run.py new \"tema\"")
    return json.loads(f.read_text(encoding="utf-8")), vdir


def _save(data: dict, vdir) -> None:
    (vdir / "script.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def cmd_new(a, ch):
    out = script.generate(ch, a.topic, a.theme, a.format, a.notes or "", a.slug)
    print(f"Roteiro pronto em {out}\\script.md")
    print(f"Revise e depois rode: python run.py approve {out.name}")


def cmd_approve(a, ch):
    data, vdir = _load(a.slug)
    script.write_review(vdir, data)  # atualiza o .md com as suas edições do .json
    data["status"] = "approved"
    _save(data, vdir)
    print(f"Aprovado. Agora rode: python run.py build {a.slug}")


def _images(ch, data, vdir):
    print("Buscando imagens...")
    imgs = images.fetch(ch, data["sections"], vdir / "images", data.get("topic", ""),
                        data.get("archive_searches"))
    data["image_files"] = [[p.name for p in s] for s in imgs]
    _save(data, vdir)
    prompts = vdir / "images" / "ai" / "PROMPTS.txt"
    if prompts.exists():
        print(f"Há imagens de IA para gerar: veja {prompts}")
    return imgs


def _music_bed(ch, data, vdir):
    bed = vdir / "music_bed.wav"
    if not ch.get("music", {}).get("enabled", True):
        bed.unlink(missing_ok=True)
        data["music"] = []
        return
    mood = data.get("music_mood") or ch.get("music", {}).get("default_mood", "documentary")
    print(f"Preparando a trilha (clima: {mood})...")
    data["music"] = music.make_bed(mood, vdir.name, sum(data["durations"]), bed)
    if data["music"]:
        d = data["durations"]
        music.add_whooshes(bed, [sum(d[:i]) for i in range(1, len(d))])
    if data["music"]:
        print("  Faixas: " + ", ".join(data["music"]))
    _save(data, vdir)


def cmd_music(a, ch):
    """Troca só a música do vídeo pronto (~1 a 3 min) e refaz os cortes e o publicar.txt."""
    data, vdir = _load(a.slug)
    if not (vdir / "final.mp4").exists():
        sys.exit("Rode o build primeiro.")
    if a.mood:
        data["music_mood"] = a.mood
    t0 = time.time()
    _music_bed(ch, data, vdir)
    print("Trocando o áudio do vídeo (sem renderizar a imagem de novo)...")
    final = assemble.remix_audio(ch, vdir)
    print("Refazendo os cortes verticais...")
    outs = shorts.make_shorts(ch, data["sections"], data["durations"], final, vdir)
    txt = publish.build(ch, data, vdir)
    print(f"Pronto em {(time.time() - t0) / 60:.1f} min. Vídeo: {final}")
    for o in outs:
        print(f"Corte: {o}")
    print(f"Créditos da música já estão em: {txt}")


def cmd_visuals(a, ch):
    """Refaz o plano de tomadas (arquivo, fotos reais, gráficos) sem mexer no texto."""
    from collections import Counter
    data, vdir = _load(a.slug)
    script.replan_visuals(ch, data)
    _save(data, vdir)
    script.write_review(vdir, data)
    vis = [v for s in data["sections"] for v in s["visuals"]]
    count = Counter(v["source"] for v in vis)
    print(f"{len(vis)} tomadas: " + ", ".join(f"{k} {n}" for k, n in count.most_common()))
    print(f"Confira os gráficos no fim do script.md. Depois rode: python run.py images {a.slug}"
          f"  e  python run.py render {a.slug}")


def _render(ch, data, vdir):
    durations = data["durations"]
    imgs = [[vdir / "images" / n for n in s] for s in data["image_files"]]
    print("Gerando legendas...")
    subs = subtitles.build_ass(ch, data["sections"], durations, vdir / "subs.ass", vdir / "audio")
    _music_bed(ch, data, vdir)
    print("Montando o vídeo (pode levar de 10 a 30 minutos)...")
    final = assemble.build_video(ch, imgs, durations, vdir, vdir / "narration.wav", subs)
    print("Criando os cortes verticais...")
    outs = shorts.make_shorts(ch, data["sections"], durations, final, vdir)
    data["status"] = "rendered"
    _save(data, vdir)
    txt = publish.build(ch, data, vdir)
    try:
        thumbs = thumbnail.build(data, vdir)
    except Exception as e:  # miniatura é um extra: não derruba o vídeo
        thumbs = []
        print(f"  Não consegui gerar as miniaturas: {e}")
    print(f"\nPronto! Vídeo: {final}")
    for t_ in thumbs:
        print(f"Miniatura: {t_}")
    for o in outs:
        print(f"Corte: {o}")
    print(f"Texto para publicar (título, descrição, capítulos, afiliados, créditos): {txt}")


def cmd_build(a, ch):
    data, vdir = _load(a.slug)
    if data.get("status") == "draft" and not a.force:
        sys.exit("O roteiro ainda não foi aprovado. Revise e rode: python run.py approve " + a.slug)
    t0 = time.time()
    print("Gerando a narração...")
    data["durations"] = tts.narrate(ch, data["sections"], vdir / "audio")
    tts.join_audio(vdir / "audio", vdir / "narration.wav")
    _save(data, vdir)
    print(f"Narração: {sum(data['durations']) / 60:.1f} min")
    _images(ch, data, vdir)
    _render(ch, data, vdir)
    print(f"Tempo total: {(time.time() - t0) / 60:.1f} min")


def cmd_voice(a, ch):
    """Refaz só a narração (ex.: depois de mexer no pronunciation.yaml) e remonta o vídeo com as
    mesmas imagens. Diferente do build, não busca imagens de novo."""
    data, vdir = _load(a.slug)
    if "durations" not in data:
        sys.exit("Rode o build completo primeiro.")
    t0 = time.time()
    print("Refazendo a narração...")
    data["durations"] = tts.narrate(ch, data["sections"], vdir / "audio")
    tts.join_audio(vdir / "audio", vdir / "narration.wav")
    _save(data, vdir)
    print(f"Narração: {sum(data['durations']) / 60:.1f} min")
    if not a.no_render:
        _render(ch, data, vdir)
    print(f"Tempo total: {(time.time() - t0) / 60:.1f} min")


def cmd_images(a, ch):
    data, vdir = _load(a.slug)
    _images(ch, data, vdir)


def cmd_render(a, ch):
    data, vdir = _load(a.slug)
    if "durations" not in data:
        sys.exit("Rode o build completo primeiro.")
    _render(ch, data, vdir)


def cmd_reshot(a, ch):
    """Troca uma tomada só. Depois rode: python run.py render <slug> (os outros clipes são reaproveitados)."""
    data, vdir = _load(a.slug)
    for shot in a.shots:
        if a.drop:
            images.drop_shot(data, vdir, shot)
            print(f"{shot}: tomada retirada")
            continue
        t = images.refetch_one(ch, data, vdir, shot, a.query, a.source)
        print(f"{shot}: nova tomada {t.name}")
    _save(data, vdir)
    print(f"Confira e depois rode: python run.py render {a.slug}")


def cmd_list(a, ch):
    root = ROOT / "videos"
    for d in sorted(root.glob("*/script.json")) if root.exists() else []:
        data = json.loads(d.read_text(encoding="utf-8"))
        print(f"{data.get('status', '?'):9} {d.parent.name}")


def main():
    try:  # acentos aparecem certos no terminal do Windows
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    p = argparse.ArgumentParser(description="Fluxo de produção do canal")
    p.add_argument("--channel", help="arquivo de identidade do canal (padrão: channel/brazilology.yaml)")
    sub = p.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="gera um roteiro novo")
    n.add_argument("topic")
    n.add_argument("--theme", default="history", choices=["history", "culture", "places", "surprising"])
    n.add_argument("--format", default="The Untold Story")
    n.add_argument("--notes", help="instruções extras para o roteiro")
    n.add_argument("--slug", help="nome da pasta do vídeo")
    for name in ("approve", "images", "render", "visuals"):
        sub.add_parser(name).add_argument("slug")
    b = sub.add_parser("build")
    b.add_argument("slug")
    b.add_argument("--force", action="store_true", help="roda mesmo sem aprovar o roteiro")
    v = sub.add_parser("voice", help="refaz só a narração e remonta o vídeo (mesmas imagens)")
    v.add_argument("slug")
    v.add_argument("--no-render", action="store_true", help="só a narração, sem remontar")
    m = sub.add_parser("music", help="troca só a música do vídeo pronto (rápido)")
    m.add_argument("slug")
    m.add_argument("--mood", choices=music.MOODS, help="clima da trilha")
    r = sub.add_parser("reshot", help="troca uma ou mais tomadas (ex.: s07_5) sem refazer as outras")
    r.add_argument("slug")
    r.add_argument("shots", nargs="+")
    r.add_argument("--query", help="nova busca para a tomada")
    r.add_argument("--source", help="novo tipo: wikimedia, video, archive_video, stock")
    r.add_argument("--drop", action="store_true", help="tira a tomada (as outras da seção ficam mais longas)")
    sub.add_parser("list")
    a = p.parse_args()
    ch = load_channel(a.channel)
    {"new": cmd_new, "approve": cmd_approve, "build": cmd_build, "images": cmd_images,
     "render": cmd_render, "music": cmd_music, "visuals": cmd_visuals, "reshot": cmd_reshot, "voice": cmd_voice,
     "list": cmd_list}[a.cmd](a, ch)


if __name__ == "__main__":
    main()
