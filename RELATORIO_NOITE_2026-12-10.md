# Relatório da noite (09→10/12/2026)

## O que ficou pronto

| Vídeo | Arquivo | Duração |
|---|---|---|
| 1. Fordlândia (v4, refeito com as correções) | `videos/fordlandia-henry-ford-s-lost-city-in-the-amazon/final.mp4` | 9 min 51 s |
| 2. Lençóis Maranhenses (novo) | `videos/lencois-maranhenses/final.mp4` | 8 min 05 s |

Cada pasta também tem:

- `thumbnails/` (3 opções)
- `shorts/` (3 cortes)
- `publicar.txt` (título, descrição, capítulos, tags, comentário fixado com créditos)
- `script.md` (roteiro com fact-check)

O backup da versão anterior do vídeo 1 continua em `versao_v2_banco/`.

## Mudanças no pipeline nesta noite

1. **Todas as imagens passam pela conferência do Gemini.** Antes, as do Wikimedia e da reserva do tema passavam direto. Era por aí que entravam o balé "Fordlandia", o festival, a peça de teatro e o elefante. Agora o Gemini também recusa colagens, figuras de artigo científico, gráficos e cartas ou documentos escaneados.
2. **Filme de arquivo:**
   - recusa trechos escuros ou com película muito danificada (manchas brancas);
   - recusa cartelas de fim ("End of Recording");
   - recusa filmes que não têm a ver com o tema.
3. **Sem cartão verde vazio.** Se um vídeo não baixa, o pipeline tenta uma foto do mesmo assunto e depois repete uma foto real da seção. Se ainda sobrar cartão, ele avisa no final.
4. **Download de vídeo do Wikimedia.** O Wikimedia estava recusando (erro 429) os muitos pedidos curtos. Agora o arquivo é baixado uma vez, esperando quando o servidor pede.
5. **Comando novo `reshot`** para trocar uma tomada só, sem refazer as outras:
   `python run.py reshot <slug> s07_5 --query "nova busca" --source wikimedia`
   Depois é só rodar `python run.py render <slug>`, que reaproveita os outros clipes.
6. **Miniaturas:**
   - o Gemini escolhe as 3 imagens mais fortes do vídeo, fotos e quadros de filme;
   - quando existe retrato do protagonista (ex.: Henry Ford), ele entra em preto e branco ao lado do lugar, no estilo dos canais grandes.
7. **Créditos:**
   - na descrição vai a versão compacta (cabe nos 5.000 caracteres);
   - no comentário fixado vai a lista completa, com menos de 10.000 caracteres;
   - imagens CC0 contam como domínio público.
8. **Cartões de número:**
   - número pequeno ("1 meter") entra pronto, sem a contagem que mostrava "0 meter";
   - valores aproximados ("<$500,000") também não fazem contagem.

## Autoavaliação, como videomaker

### Vídeo 2: Lençóis Maranhenses (nota 8/10)

**Pontos fortes:**

- 100% das imagens são do lugar de verdade (Wikimedia, NASA, Pixabay do próprio parque);
- fotos bonitas, com cor e luz boas;
- 13 gráficos (mapas, números, linha do tempo) espalhados sem dois seguidos;
- miniaturas fortes ("A DESERT OF LAKES?" sobre lagoas turquesa);
- fatos conferidos, e o que não tinha fonte foi tirado.

**Pontos fracos:**

- Muitas fotos são verticais e ficam no meio, com fundo desfocado nas laterais. Fica elegante, mas repetido.
- Quase tudo é foto parada com movimento de câmera: só 2 vídeos reais. Sobre dunas e lagoas, vídeo de drone faria muita diferença.
- Os cartões de número são todos iguais (fundo verde, número dourado), o que deixa a parte do meio um pouco monótona.

### Vídeo 1: Fordlândia v4 (nota 8/10, antes 6/10)

**Pontos fortes:**

- 17 trechos de filme de arquivo de verdade dos anos 1930/40 (Ford Motor Company / National Archives): Fordlândia, Belterra, a caixa-d'água com "Ford", o refeitório, o porto;
- isso dá uma cara de documentário de TV que nenhuma imagem de banco dá;
- todas as fotos erradas da v3 saíram.

**Pontos fracos:**

- Na seção 11 ("Fordlândia Today") existem poucas fotos atuais de Fordlândia com licença livre (3 ou 4). Por isso o hospital abandonado aparece 2 vezes.
- Algumas tomadas ainda são genéricas: o pneu de carro na abertura e o prato de feijoada no trecho da comida. Estão certas para a narração, mas são de banco.
- A foto da família de Monteiro Lobato aparece um pouco antes da frase sobre ele.

## Para você revisar

1. **Assistir os dois vídeos inteiros.** Eu conferi por amostragem, um quadro a cada 15 s, mais as tomadas que corrigi.
2. **Fact-check.** O `script.md` de cada vídeo lista as fontes. Os dois itens do Lençóis marcados "confirmar" foram conferidos nesta noite e estão OK:
   - o modo de vida dos oásis, numa cartilha do ICMBio;
   - a melhor época, de junho a setembro, em guias que citam o ICMBio.
3. **Nada foi commitado.** O seu hook de pós-commit envia tudo para o GitHub sozinho, então deixei para você autorizar.

## Ideias para melhorar os próximos vídeos (em ordem de impacto)

1. **Mais vídeo real em temas de lugar.**
   - Buscar no Wikimedia, Pixabay e Pexels vídeo de drone do lugar exato antes da foto, com conferência do Gemini.
   - Para lugares sem vídeo, animar a foto com paralaxe (separar frente e fundo), que dá sensação de 3D.
2. **Variar os gráficos.**
   - Diagramas explicativos (ex.: corte mostrando areia, rocha e lagoa).
   - Comparação de tamanho ("o parque cabe X vezes em São Paulo").
   - Barras e mapas com área pintada.
   - Hoje são só número, mapa, linha do tempo e citação.
3. **Temas com acervo.** Temas históricos com filme de arquivo (Fordlândia, construção de Brasília, borracha, Getúlio, Copa de 1950) ficam muito mais profissionais. Vale priorizar temas assim no calendário.
4. **Som.** Efeitos discretos (vento nas dunas, água, projetor de filme nos trechos de arquivo) e a música baixando sozinha quando a narração entra. Isso é o que mais separa um vídeo amador de um profissional.
5. **Retrato vertical.** Trocar o fundo desfocado por fundo texturizado com moldura, ou usar só a parte de cima da foto em tela cheia quando for paisagem.
6. **Shorts.** Usar o melhor trecho de filme de arquivo e o número mais impressionante como gancho do primeiro segundo.
