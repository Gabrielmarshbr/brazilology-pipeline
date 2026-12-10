# Relatório — 10/12/2026 (aberturas sem repetição + vídeos 3 e 4)

## 1. O problema das repetições na abertura

**O que acontecia no vídeo do Ford:** a mesma foto aparecia duas vezes nos primeiros segundos. As causas eram duas:

1. **Versões recortadas passavam como foto nova.** No Wikimedia, "Fordlandia.JPG" e "Fordlandia (cropped).JPG" têm nomes diferentes, então o sistema achava que eram fotos diferentes.
2. **A regra "repete".** Quando não achava imagem nova para uma tomada, o sistema repetia uma foto que já tinha usado.

**O vídeo dos Lençóis tinha o mesmo problema?** Na abertura, não. No meio do vídeo, sim: a tomada s02_5 era um recorte da foto s01_2. Já foi trocada.

**O que mudou no pipeline:**

- **Nome normalizado.** "(cropped)", "edited", "restored", "crop" e "version" são ignorados ao comparar títulos. Recorte e original contam como a mesma foto.
- **Impressão digital da imagem (dhash).** Cada foto nova é comparada visualmente com as que já estão no vídeo. A mesma foto vinda de outro site ou com outro nome é recusada.
- **Nunca mais repetir.** Sem imagem nova, a tomada sai do vídeo e as outras da seção ficam um pouco mais longas.
- **Regra de abertura nos roteiros (seção 1):**
  - uma imagem a cada ~12 palavras;
  - começar pela imagem real mais forte, nunca por gráfico ou retrato;
  - cada tomada com um assunto diferente.
- **Checagem automática do plano.** Antes de buscar imagens, o sistema avisa quando há:
  - buscas repetidas;
  - abertura que começa com gráfico;
  - abertura com poucas tomadas.
- **Novo comando para tirar uma tomada ruim:** `python run.py reshot <slug> s07_3 --drop`.
- **Troca segura.** Ao trocar uma tomada, a antiga só é apagada depois que a nova baixou.
- **Bug do cache de clipes corrigido.** A montagem reaproveitava clipes já prontos pela *posição* da tomada, não pela imagem. Quando a ordem mudava, um clipe antigo podia voltar ao vídeo: foi assim que uma foto da ilha ucraniana reapareceu no primeiro render da Ilha das Cobras. Agora cada clipe guarda qual imagem o gerou. Por segurança, os 4 vídeos foram renderizados de novo do zero.

**Aberturas refeitas:**

| Vídeo | Antes | Agora |
|---|---|---|
| Fordlândia | 6 tomadas em ~40 s, com repetição | 9 tomadas, abrindo com a linha de montagem da Ford (1923), seguida de filmes de arquivo da Fordlândia (cais e caixa d'água de 1931, casas, plantio) |
| Lençóis Maranhenses | 6 tomadas | 8 tomadas, com duas fotos novas das dunas e lagoas |

Os dois vídeos foram renderizados de novo e conferidos.

## 2. Vídeos novos

### Vídeo 3: Saudade, a palavra "intraduzível" (`videos/saudade`)

8,0 min, 10 seções, 45 tomadas. Abre com o quadro **"Saudade" (1899), de Almeida Júnior**.

**Fatos confirmados:**

- **Origem da palavra:** vem do latim *solitas*; formas antigas *soidade* e *suidade*.
- **D. Duarte:** escreveu o *Leal Conselheiro* (~1437) e já distingue saudade de tristeza.
- **Aubrey Bell:** a definição ("a vague and constant desire…") está em *In Portugal* (1912).
- **"Nostalgia":** palavra criada por Johannes Hofer em 1688, para soldados suíços com saudade de casa.
- **Dia da Saudade (30 de janeiro):** é tradição popular, não feriado, e a origem da data não é documentada.
- **Chega de Saudade:**
  - de Tom Jobim e Vinícius de Moraes;
  - Elizeth Cardoso gravou primeiro, em 1958;
  - João Gilberto gravou na Odeon em 10/07/1958, aos 27 anos.
- **Brasileiros no exterior:** ~5 milhões em 2023 (Itamaraty: 4.996.951).
- **Pesquisa sobre nostalgia:** descreve uma emoção mista, mas sobretudo positiva.

**Corrigido no roteiro (o que o Gemini tinha escrito errado):**

- O Dia da Saudade **não** é feriado oficial.
- Na letra da música, quem vai buscar a amada é a **tristeza**, não a saudade.
- Saíram datas e origens inventadas.

### Vídeo 4: Ilha da Queimada Grande, a "Ilha das Cobras" (`videos/snake-island`)

8,3 min, 11 seções, 51 tomadas. Quase todas as imagens são reais da ilha e da espécie:

- vista de drone;
- o farol;
- o navio-balizador da Marinha;
- um sargento faroleiro em manutenção (2023);
- a jararaca-ilhoa fotografada na própria ilha (fotos de O. A. V. Marques e de Rafael Mitsuo).

**Fatos confirmados:**

- **A ilha:** a ~33 km da costa, com 43 ha. Ficou isolada pela subida do mar no fim da última glaciação.
- **Acesso:** só a Marinha e pesquisadores autorizados pelo ICMBio podem desembarcar. A área é uma ARIE (Área de Relevante Interesse Ecológico).
- **Dieta:** a jararaca-ilhoa caça aves; os filhotes comem invertebrados.
- **Veneno:** ~5× mais potente que o da jararaca (Duarte et al. 1995).
- **População:**
  - 2.000 a 4.000 serpentes (Martins, Sawaya & Marques, 2008);
  - 2.414 a 2.899 serpentes (estudo de 2021);
  - "uma cobra por metro quadrado" é **mito**, e o vídeo diz isso.
- **Farol:** construído em 1909 e automatizado nos anos 1920. As histórias de faroleiros mortos por cobras aparecem no vídeo como **lenda**.
- **Tráfico:** ofertas de até US$ 30 mil por exemplar.
- **Remédio:** Sérgio Ferreira estudou o veneno da jararaca, e isso levou ao captopril.
- **Conservação:** criticamente ameaçada (IUCN); há indivíduos intersexo ligados à endogamia.

### Problema encontrado e corrigido nos vídeos 3 e 4

A **cota diária do Gemini acabou** no meio da busca de imagens. A partir daí, as fotos entraram sem a checagem automática, e muitas estavam erradas:

- **Ilha das Cobras:**
  - fotos da "Snake Island" da **Ucrânia** (Mar Negro);
  - focas;
  - uma centopeia de Bornéu;
  - um **leopardo**;
  - uma outra espécie de cobra (*Bothrops alcatraz*).
- **Saudade:**
  - uma cientista da NASA no lugar de Aubrey Bell;
  - caranguejos de artigo científico;
  - um desfile do presidente Truman.

**Como corrigi:** refiz as imagens à mão. Cada foto foi conferida por mim, uma a uma, com a fonte e a licença verificadas no Wikimedia (domínio público, CC BY ou CC BY-SA).

**Imagens novas, por vídeo:**

- **Ilha das Cobras:**
  - fotos de drone da ilha;
  - o farol;
  - a Marinha;
  - 15 fotos da jararaca-ilhoa;
  - a jararaca do continente, para comparação;
  - o porto de Santos;
  - a Queimada Pequena.
- **Saudade:**
  - o quadro de Almeida Júnior;
  - Torre de Belém, Cais das Colunas e Padrão dos Descobrimentos;
  - gravura de D. Duarte;
  - Caspar David Friedrich (*Sehnsucht*);
  - o manuscrito das cantigas de amigo de Martim Codax;
  - João Gilberto com Stan Getz (1972);
  - Brazilian Day em Nova York;
  - o Pão de Açúcar.

**Miniaturas:** as três de cada vídeo foram refeitas com essas imagens. A primeira da Saudade é o quadro de Almeida Júnior, com o título ao lado.

**Para não acontecer de novo:** quando a cota acaba, agora o sistema:

- não aceita mais o "palpite pelo tema" (era o que trazia a ilha da Ucrânia);
- marca em vermelho, na folha de contato, toda imagem que entrou SEM CHECAGEM;
- avisa no final, sugerindo revisar ou rodar o build de novo no dia seguinte.

## 3. Autoavaliação ("super videomaker")

| | Fordlândia | Lençóis | Saudade | Ilha das Cobras |
|---|---|---|---|---|
| Abertura (decide se a pessoa fica) | boa, com filme de época | boa, só paisagem real | boa, com o quadro "Saudade" e João Gilberto | ótima, com drone, farol, Marinha e a cobra |
| Repetição de imagem | nenhuma | nenhuma | nenhuma | nenhuma |
| Imagens erradas ou enganosas | nenhuma conhecida | nenhuma conhecida | nenhuma conhecida | nenhuma conhecida |
| Ponto fraco | seção 11 (Fordlândia hoje) tem poucas fotos | — | seções 4 e 7 com poucas tomadas (~15–20 s cada) | seção 7 com 3 tomadas |

## 4. Próximas melhorias sugeridas

1. **Cortes no ritmo da fala.** Hoje cada seção divide o tempo igualmente entre as imagens. O ideal é usar o tempo de cada palavra da narração para cortar exatamente quando o assunto é dito, por exemplo mostrar o farol quando a narração diz "farol".
2. **Mais vídeo (drone) e menos foto parada.** Um banco próprio de clipes do Brasil, ou IA de vídeo só para planos genéricos (céu, mar, floresta), sempre identificados.
3. **Cota do Gemini.** Rodar os builds com intervalo de um dia, ou ativar o plano pago, para que a checagem visual não pare no meio.
4. **Fordlândia hoje.** Buscar fotos recentes da vila (Flickr CC / Agência Brasil) para a seção final.
