# Brazilology: fluxo de produção

Transforma um tema em um vídeo longo pronto para o YouTube e em cortes verticais para Shorts, TikTok e Reels. Tudo com ferramentas gratuitas, rodando no seu notebook com Windows.

```
tema → roteiro (Gemini) → VOCÊ REVISA → narração (Kokoro) → tomadas: filme de arquivo real
     (Internet Archive), fotos reais (Wikimedia/Openverse/Pixabay), gráficos animados do canal
     (mapa, linha do tempo, número, citação), tudo conferido pelo Gemini → legendas no tempo da voz
     → vídeo 1080p (capítulos, transições, cor uniforme, música) → 3 cortes verticais + 3 miniaturas
```

Seu trabalho por vídeo: revisar o roteiro (5 a 10 min), gerar as imagens de IA que faltarem (se houver), fazer a miniatura no Canva e publicar.

---

## 1. Instalação (uma vez só)

Faça na ordem. Use o **PowerShell** (menu Iniciar → digite "PowerShell").

1. **Python 3.11**: baixe em [python.org/downloads](https://www.python.org/downloads/windows/). Na instalação, marque **"Add python.exe to PATH"**. Use a 3.11 (o Kokoro não roda nas versões mais novas).
2. **FFmpeg** (monta os vídeos):
   ```powershell
   winget install Gyan.FFmpeg
   ```
   Feche e abra o PowerShell de novo. Teste com `ffmpeg -version`.
3. **eSpeak NG** (usado pela voz Kokoro): baixe o arquivo `.msi` mais recente em [github.com/espeak-ng/espeak-ng/releases](https://github.com/espeak-ng/espeak-ng/releases) e instale.
4. **Git**: `winget install Git.Git`
5. **Fonte Montserrat** (legendas): baixe em [fonts.google.com/specimen/Montserrat](https://fonts.google.com/specimen/Montserrat), abra os arquivos `.ttf` e clique em **Instalar**. Instale ao menos o Bold.
6. **Projeto**:
   ```powershell
   cd $HOME\Documents
   git clone https://github.com/<seu-usuario>/brazilology-pipeline.git
   cd brazilology-pipeline
   py -3.11 -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
   Se o PowerShell bloquear o `Activate.ps1`, rode antes: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
   A instalação baixa alguns GB (a voz usa PyTorch). Na primeira narração, o modelo de voz (~330 MB) é baixado sozinho.
7. **Chaves gratuitas**: copie `.env.example` para `.env` e preencha:
   - `GEMINI_API_KEY`: crie em [aistudio.google.com/apikey](https://aistudio.google.com/apikey)
   - `PIXABAY_API_KEY` (opcional): crie em [pixabay.com/api/docs](https://pixabay.com/api/docs/). Sem ela, as imagens vêm do Wikimedia Commons e do Openverse, que não pedem chave.

Toda vez que abrir o PowerShell para usar o projeto: `cd` até a pasta e rode `.venv\Scripts\Activate.ps1`.

---

## 2. Produzindo um vídeo

**1. Gerar o roteiro**
```powershell
python run.py new "Fordlândia: Henry Ford's lost city in the Amazon" --theme history --format "The Untold Story"
```
Temas: `history`, `culture`, `places`, `surprising`. Os formatos de cada tema estão em `channel/brazilology.yaml`. Use `--notes "..."` para dar instruções extras.

**2. Revisar (obrigatório)**
Abra `videos/<slug>/script.md`. Confira os fatos da lista "Checar antes de aprovar", os nomes e o gancho. Para corrigir, edite o texto `narration` no `videos/<slug>/script.json` (pelo Bloco de Notas ou VS Code). Confira também as fontes: a IA pode inventar links.

**3. Aprovar e produzir**
```powershell
python run.py approve <slug>
python run.py build <slug>
```
O resultado fica em `videos/<slug>/`:
- `final.mp4`: o vídeo longo
- `shorts/short_01.mp4` a `short_03.mp4`: os cortes verticais
- `images/credits.csv`: créditos das imagens, para colar na descrição
- `images/contact_sheet.jpg`: todas as tomadas numa folha só, para conferir
- `thumbnails/thumb_1.jpg` a `thumb_3.jpg`: três opções de miniatura (use direto ou como base no Canva)

Um vídeo de 10 minutos leva de 15 a 40 minutos no notebook. Pode deixar rodando.

**4. Imagens de IA (quando houver)**
Se aparecer o aviso de imagens de IA, abra `videos/<slug>/images/ai/PROMPTS.txt`, gere cada imagem no Gemini ou no Microsoft Designer, salve na mesma pasta com o nome indicado (ex.: `s03_2.png`) e rode:
```powershell
python run.py images <slug>
python run.py render <slug>
```
Enquanto você não gerar, o fluxo usa uma foto parecida ou um cartão com as cores do canal.

**Tomadas:** uma troca de cena a cada ~8 s, sempre mostrando a história do vídeo, nunca enchimento genérico.
- **Filme de arquivo** (`archive_video`): filmes em domínio público do Internet Archive (Arquivo Nacional dos EUA, coleção de filmes da Ford, cinejornais da Universal, Prelinger). O Gemini descreve cada cena dos filmes uma vez (cache em `cache/archive/`) e escolhe o trecho que mostra o que a narração diz. A primeira vez que um tema usa um filme demora alguns minutos.
- **Gráficos do canal** (20 a 30% das tomadas): `map` (mapa animado com rota, dados do Natural Earth e do OpenStreetMap), `timeline` (linha do tempo; com um evento só vira um cartão de data), `stat` (número em destaque) e `quote` (citação). Aparecem no fim do `script.md` para você conferir: tudo que está na tela precisa estar certo.
- **Fotos e vídeo de banco:** o Gemini dá nota de 1 a 5 a cada candidato e só aceita 4 ou mais (`VISION_MIN_FIT` no `.env`). Se nada servir, repete uma foto real da mesma seção, com outro movimento. Para refazer só o plano de tomadas de um roteiro já pronto: `python run.py visuals <slug>`, depois `images` e `render`.

**Edição automática:** fotos em pé, quadradas e documentos aparecem inteiras sobre um fundo desfocado e só recebem uma aproximação leve, sem nada sair da tela. As fotos largas ganham 8 movimentos de câmera variados e suaves. Cada capítulo começa com o título no canto da tela e um "whoosh" sutil. Fotos e vídeos de fontes diferentes recebem o mesmo tratamento de cor. As legendas seguem o instante real de cada palavra da narração.

**5. Trocar uma imagem que ficou ruim**
Substitua o arquivo em `videos/<slug>/images/` (mesmo nome) e rode `python run.py render <slug>`.

**6. Publicar**
- Miniatura: duplique o modelo no Canva e troque a foto e o texto (o roteiro sugere o texto).
- Título, descrição, capítulos, links de afiliado, fontes, créditos e tags: tudo pronto em `videos/<slug>/publicar.txt`. É só copiar e colar.
- Se usou imagem de IA realista, marque **"Conteúdo alterado ou sintético"** no envio.
- Publique entre 14h e 17h (horário de Brasília), que é o começo da tarde nos EUA.

---

## 3. Ajustes

- **Links de afiliado (Amazon):** cadastre-se no [Amazon Associates](https://affiliate-program.amazon.com/) com os dados do canal e coloque seu ID em `AMAZON_TAG` no `.env`. O roteiro sugere 2 ou 3 produtos por vídeo, e o `publicar.txt` já monta os links com o aviso obrigatório ("As an Amazon Associate..."). Os links levam para uma busca na Amazon. Para converter mais, troque por links de produto gerados no SiteStripe da Amazon. A Amazon costuma exigir as primeiras vendas nos primeiros 180 dias para aprovar a conta de vez. Para desligar, mude `affiliates.enabled` para `false` no `channel/brazilology.yaml`.

- **Música de fundo (automática):** o roteiro define o clima (`music_mood`: documentary, mystery, epic, nature, brazilian ou tense) e o fluxo escolhe 2 ou 3 faixas do Kevin MacLeod (incompetech.com, licença CC BY 4.0, liberada para vídeo monetizado), junta com transições suaves e abaixa a música quando a narração fala. O crédito obrigatório já sai no `publicar.txt`. Para trocar só a música de um vídeo pronto, em 1 a 3 minutos: `python run.py music <slug> --mood mystery`. Para usar uma faixa sua, coloque o `.mp3` direto na pasta `music/`. Para desligar, mude `music.enabled` para `false` no `channel/brazilology.yaml`.
- **Voz:** em `channel/brazilology.yaml`, troque `kokoro_voice` (am_michael, af_heart, bm_george...) ou mude `engine` para `edge`.
- **Pronúncia:** se a voz errar um nome em português, acrescente em `channel/pronunciation.yaml`.
- **Novo canal:** copie `channel/brazilology.yaml` para outro arquivo, mude a identidade e rode com `python run.py --channel channel/outro.yaml new "..."`.

## 4. Problemas comuns

| Problema | Solução |
| --- | --- |
| `ffmpeg não é reconhecido` | Feche e abra o PowerShell depois de instalar. Se continuar, reinstale com `winget install Gyan.FFmpeg`. |
| Erro do Kokoro sobre espeak | Instale o eSpeak NG (passo 3) e abra o PowerShell de novo. |
| `Falta a variável GEMINI_API_KEY` | Crie o arquivo `.env` a partir do `.env.example`. |
| Erro 429 do Gemini | Passou do limite gratuito por minuto ou por dia. Espere um pouco e tente de novo. |
| Legenda com fonte diferente | Instale a fonte Montserrat (passo 5). |
| Muitas imagens "placeholder" | Use buscas mais simples no `script.json` (campo `query`) e, se puder, coloque a `PIXABAY_API_KEY`. |
