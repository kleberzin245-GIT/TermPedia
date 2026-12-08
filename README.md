<div align="center">

<img src="TermPedia-banner.png" alt="TermPedia — A Wikipédia no seu terminal, em pixel art" width="900">

### A Wikipédia no seu terminal, em pixel art.

Digite um assunto, leia o resumo e veja a imagem principal virar uma pequena
pixel art colorida — tudo sem sair do terminal.

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Versão](https://img.shields.io/badge/Vers%C3%A3o-1.1.0-0891B2?style=for-the-badge)](CHANGELOG.md)
[![Licença](https://img.shields.io/badge/Licen%C3%A7a-MIT-16A34A?style=for-the-badge)](LICENSE)
[![Testes](https://img.shields.io/badge/Testes-187%20passando-22C55E?style=for-the-badge)](#desenvolvimento-e-testes)
[![Dependência](https://img.shields.io/badge/Depend%C3%AAncia-Pillow-334155?style=for-the-badge)](https://python-pillow.org/)

[**Instalação**](#instalação) · [**Uso rápido**](#uso-rápido) · [**Busca e idiomas**](#busca-e-idiomas) · [**Comandos**](#comandos) · [**Temas**](#temas-e-aparência) · [**FAQ**](#perguntas-frequentes)

</div>

---

## Índice

- **Começando:** [O que é](#o-que-é-o-termpedia) · [Destaques](#destaques) · [Prévia](#prévia) · [Instalação](#instalação)
- **No dia a dia:** [Uso rápido](#uso-rápido) · [Menu interativo](#menu-interativo) · [Busca e idiomas](#busca-e-idiomas) · [Comandos](#comandos) · [Atalhos padrão](#atalhos-padrão)
- **Avançado:** [Temas e aparência](#temas-e-aparência) · [Configuração](#configuração) · [Dados e privacidade](#dados-e-privacidade) · [Perguntas frequentes](#perguntas-frequentes) · [Estrutura](#estrutura-do-projeto) · [Desenvolvimento e testes](#desenvolvimento-e-testes) · [Limitações](#compatibilidade-e-limitações)
- **Créditos e licença:** [Créditos](#créditos) · [Licença](#licença)

---

## O que é o TermPedia?

O TermPedia é uma **enciclopédia para o terminal**. Em vez de abrir o navegador,
você digita um assunto e recebe o resumo da Wikipédia ao lado de uma pixel art
gerada a partir da imagem principal do artigo.

```bash
termpedia gato
```

O programa usa a API pública da Wikipédia, converte a imagem para uma paleta
pequena com Pillow e desenha com meio blocos e cores ANSI. Histórico, favoritos,
atalhos e preferências ficam em um único arquivo local.

> **Sem conta. Sem telemetria. Sem servidor próprio.**
> Só Python 3.9+, Pillow e a API da Wikipédia.

---

## Destaques

| | Recurso | O que faz |
|:-:|:--|:--|
| 🎨 | **Pixel art no terminal** | Recorte central inteligente, realce de cor/contraste, quantização adaptativa e dither opcional. |
| 🧱 | **Três renderizadores** | Meio bloco `▀` (padrão), braille de alta densidade ou rampa ASCII; `auto` escolhe pela capacidade do terminal. |
| 🌈 | **Cores adaptativas** | Truecolor, 256, 16 cores ou nenhuma — sempre com degradação segura. |
| 🖼️ | **Layout inteligente** | Imagem ao lado do resumo em terminais largos; empilhada e centralizada nos estreitos. |
| 🔎 | **Busca com autocomplete** | Títulos sugeridos enquanto digita, resultados com trecho destacado e “Você quis dizer…?”. |
| 🌍 | **Idiomas na hora** | `en:cat`, `es:gato` ou `fr:chat` trocam de Wikipédia; langlinks ajudam quando o título não existe. |
| 🧭 | **Desambiguação** | Termos ambíguos mostram opções com uma linha de descrição. |
| 📖 | **Leitura completa** | Texto paginado, busca interna com `/termo`, `n`/`N` e artigos relacionados ao final. |
| 🪟 | **Tema XP (padrão)** | Visual Windows XP/Frutiger Aero: barrinha azul com botões `[_][□][X]`, céu e colina verde, e carinhas `:)` `:3` por todo o terminal — mais `escuro`, `claro`, `mono` e `neon`. |
| 🕘 | **Histórico e favoritos** | Datas relativas, filtros locais, frequência de uso e abertura por número. |
| 🔐 | **Dados locais** | Arquivo privado, gravação atômica e cache de API com validade de 24 h. |
| 🛡️ | **Terminal seguro** | Texto da rede é sanitizado; URLs de imagem são validadas. |

---

## Prévia

<img src="docs/demo.gif" alt="Demonstração do TermPedia no terminal" width="900">

> GIF gerado com `vhs docs/demo.tape`. Abaixo, saídas reais do programa (sem ANSI):

### Menu principal

```text
$ termpedia

  ████████╗███████╗██████╗ ███╗   ███╗██████╗ ███████╗██████╗ ██╗ █████╗
  ╚══██╔══╝██╔════╝██╔══██╗████╗ ████║██╔══██╗██╔════╝██╔══██╗██║██╔══██╗
     ██║   █████╗  ██████╔╝██╔████╔██║██████╔╝█████╗  ██║  ██║██║███████║
     ██║   ██╔══╝  ██╔══██╗██║╚██╔╝██║██╔═══╝ ██╔══╝  ██║  ██║██║██╔══██║
     ██║   ███████╗██║  ██║██║ ╚═╝ ██║██║     ███████╗██████╔╝██║██║  ██║
     ╚═╝   ╚══════╝╚═╝  ╚═╝╚═╝     ╚═╝╚═╝     ╚══════╝╚═════╝ ╚═╝╚═╝  ╚═╝
                A Wikipédia no seu terminal, em pixel art.
  TERMPEDIA  ·  v1.1.0

  RECENTES                                                                 2 artigos
  ──────────────────────────────────────────────────────────────────────────────────
  •  Gato                                                                       agora
  •  Brasil                                                                hoje 14:32

  idioma pt · histórico 2 · favoritos 1 · atalhos 3
  hist histórico  ·  fav favoritos  ·  atalhos atalhos  ·  config config  ·  ? ajuda  ·  0/q sair

  >
```

### Artigo com pixel art

Em um terminal largo, a imagem e o resumo ficam lado a lado. As cores reais
aparecem no terminal; abaixo está uma prévia sem ANSI.

```text
  ▌ Gato
    espécie domesticada de felino

  ****************************************    Gato ou gato doméstico é um mamífero carnívoro da
  **********************************++****    família dos felídeos, muito popular como animal de
  ****************************=-+*+++*****    estimação. Ocupando o topo da cadeia alimentar, é
  **************+***********=:+*=*+*******    predador natural de diversos animais, como roedores,
  *************-==-=++*+==+:-*#++*********    pássaros, lagartixas e alguns insetos.
  *********++++=+##+--=:  .--*+-++********
  *******+++++++=+*#*-:-   .. :++*********    Fonte: Wikipédia · https://pt.wikipedia.org/wiki/Gato
  *****++*##*****+-.-::.     -=++*********
```

> Em terminais com menos de 100 colunas, a imagem aparece em cima e o texto
> embaixo. Em `TERM=dumb`, `NO_COLOR` ou saída em pipe, a arte vira uma rampa
> ASCII de luminosidade.

### Histórico

```text
$ termpedia historico gato

  HISTÓRICO                                                                  1 de 2
  ──────────────────────────────────────────────────────────────────────────────────
    2  Gato                                                            há 2 min  ·  português
```

### Configurações

```text
$ termpedia config

  CONFIGURAÇÕES                                                         preferências locais
  ──────────────────────────────────────────────────────────────────────────────────
  idioma          pt (português)
  tamanho         40 colunas
  cores           24
  imagem          auto
  render          auto
  dither          off
  resumo          médio
  tema            xp
  animações       on
    Altere com 'config idioma en', 'config render braille', 'config tema neon'
    ou 'config dither on'.
```

### Busca com autocomplete

```text
$ termpedia buscar gato

  BUSCA POR "GATO"                                                    4 resultados
  ──────────────────────────────────────────────────────────────────────────────
    1  Gato                                              felino doméstico
       O [gato] é um mamífero carnívoro da família dos felídeos.
    2  Gato de Schrödinger                               experimento mental
    3  Gato siamês                                       raça de gato
    4  Gato doméstico                                    animal de estimação

  ↑/↓ mover · Enter abrir · / filtrar · q voltar
```

---

## Instalação

### O que você precisa

- **Python 3.9 ou superior** — confira com `python3 --version`.
- **Pillow 9 ou superior** — usada para abrir e reduzir as imagens.
- **Conexão com a internet** para buscar artigos novos. Histórico, favoritos,
  atalhos e configurações funcionam offline.
- **`pipx`** (recomendado) ou `pip` para instalar o comando.

> **Nunca usou o terminal?** Sem problema. Abra o terminal do seu sistema e copie
> e cole os comandos abaixo, um de cada vez. O `$` nos exemplos é o prompt do
> terminal: não faz parte do comando.

### Instalação recomendada (pipx)

O `pipx` instala o TermPedia em um ambiente isolado e deixa o comando disponível
em qualquer terminal.

```bash
git clone https://github.com/kleberzin245-GIT/TermPedia.git
cd TermPedia
pipx install .
```

Se o projeto já está no seu computador, basta entrar na pasta e executar:

```bash
pipx install .
```

Confira se deu certo:

```bash
termpedia --version
# TermPedia 1.1.0
```

> **Não tem `git`?** Baixe o ZIP pelo botão **Code → Download ZIP** no GitHub,
> extraia e abra a pasta no terminal.
>
> **Não tem `pipx`?** Instale pelo gerenciador de pacotes da sua distribuição ou
> siga a [documentação oficial do pipx](https://pipx.pypa.io/).

### Instalação com pip

Se preferir, instale diretamente no seu usuário:

```bash
python3 -m pip install --user .
```

> Em algumas distribuições, o `pip` do sistema bloqueia instalações fora de um
> ambiente virtual. Se aparecer um erro, use `pipx`.

### Rodar sem instalar

Para testar direto do repositório, sem criar o comando global:

```bash
python3 -m pip install Pillow
python3 termpedia.py gato
```

Ou como módulo:

```bash
python3 -m termpedia_core gato
```

### Se o comando não aparecer

| Problema | Solução |
|:--|:--|
| `termpedia: command not found` | Abra um terminal novo. Se continuar, rode `hash -r`. Se ainda não funcionar, rode `pipx ensurepath` e abra outro terminal. |
| Mudei o código e o comando continua igual | Entre na pasta do projeto e rode `pipx reinstall termpedia`. |
| Quero remover o comando | Rode `pipx uninstall termpedia`. Seus dados permanecem em `~/.termpedia`. |
| As cores atrapalham | Rode `termpedia --no-color` ou use `NO_COLOR=1 termpedia`. |

### Windows

Use `python` no lugar de `python3` quando necessário. O Windows Terminal moderno
entende ANSI. Em consoles antigos, o `colorama` pode ser instalado como apoio
opcional:

```bash
python -m pip install colorama
```

Ele não é obrigatório e não é necessário em Linux ou macOS.

### E se eu não tiver Pillow?

O TermPedia continua funcionando **só com texto**. Ele mostra um aviso curto e
a instrução de instalação, sem traceback. Para habilitar a pixel art:

```bash
python3 -m pip install Pillow
```

---

## Uso rápido

| Quero… | Digite |
|:--|:--|
| Abrir um artigo | `termpedia gato` |
| Abrir um artigo com várias palavras | `termpedia "Albert Einstein"` |
| Usar um atalho | `termpedia sp` |
| Buscar e escolher | `termpedia buscar gato` |
| Buscar em outro idioma | `termpedia en:cat` ou `termpedia buscar es:gato` |
| Sortear um artigo | `termpedia aleatorio` |
| Ler o texto completo | `termpedia ler gato` |
| Abrir no navegador | `termpedia web gato` |
| Ver o histórico | `termpedia historico` |
| Favoritar o último | `termpedia favoritar` |
| Ver os favoritos | `termpedia favoritos` |
| Mudar o tema | `termpedia config tema neon` |
| Trocar o renderizador | `termpedia --render braille gato` |
| Mudar o idioma padrão | `termpedia config idioma en` |
| Criar um atalho | `termpedia atalhos add br Brasil` |
| Ver a ajuda | `termpedia ajuda` |

### Exemplos

```bash
# Artigos com ou sem aspas
termpedia gato
termpedia "Albert Einstein"
termpedia Albert Einstein

# Atalhos embutidos
termpedia sp
termpedia py

# Busca explícita
termpedia buscar "linguagem python"

# Outra Wikipédia, sem mudar a configuração
termpedia en:cat
termpedia buscar fr:chat

# Aparência e renderizador
termpedia --tema neon --render braille gato
termpedia config render blocos
termpedia config tema claro

# Texto literal, mesmo que comece com uma opção
termpedia -- --help
```

---

## Menu interativo

Rode `termpedia` sem argumentos em um terminal interativo. O menu mostra o
banner, os artigos recentes, uma linha de status e os comandos rápidos.

- Qualquer texto que não seja um comando é tratado como assunto.
- `q` ou `0` sai.
- `tela` limpa e redesenha o menu.
- Depois de um artigo: `f` favorita, `l` lê o texto completo, `w` abre no
  navegador e `Enter` volta ao menu.

```text
  RECENTES                                                                 2 artigos
  ──────────────────────────────────────────────────────────────────────────────────
  •  Gato                                                                       agora
  •  Brasil                                                                hoje 14:32

  idioma pt · histórico 2 · favoritos 1 · atalhos 3
  hist histórico  ·  fav favoritos  ·  atalhos atalhos  ·  config config  ·  ? ajuda  ·  0/q sair

  >
```

### Teclas depois de um artigo

```text
  [f] favoritar  ·  [l] ler completo  ·  [e] exportar  ·  [w] abrir no navegador
  [1-5] relacionado  ·  [Enter] voltar
```

### Navegação nas listas

Em resultados, histórico, favoritos e atalhos, use `↑`/`↓` para mover,
`Enter` para abrir, `/` para filtrar e `q` para voltar. Sem terminal
interativo, os mesmos itens podem ser abertos pelo número. O `readline`, quando
disponível, completa comandos, atalhos e títulos recentes com `Tab`.

---

## Busca e idiomas

### Autocomplete e sugestões

Enquanto você digita em `buscar` ou no menu, o TermPedia tenta sugerir títulos
da Wikipédia. Se a API não oferecer autocomplete naquele momento, a busca
normal continua no `Enter`. Quando nada é encontrado, o programa combina o
“Você quis dizer…?” da Wikipédia com uma busca fuzzy no seu histórico e
favoritos — sem impedir novas tentativas.

### Outra Wikipédia sem sair do terminal

Prefixe o termo com o código do idioma:

```bash
termpedia en:cat
termpedia es:gato
termpedia buscar fr:chat
```

Se o artigo não existir no idioma pedido, o TermPedia procura uma ponte via
langlinks (por exemplo, o artigo em português que aponta para o título em
inglês) e avisa o que fez. Apenas códigos conhecidos são tratados como prefixo,
então títulos com `:` continuam funcionando.

### Artigos relacionados e busca no texto

Ao final de um artigo, até cinco links relacionados aparecem com uma linha de
descrição; digite o número para abrir. Em `ler`, a busca interna destaca todas
as ocorrências:

```text
  /gato     procura no texto
  n         próxima ocorrência
  N         ocorrência anterior
  b         volta uma página
  q         sai da leitura
```

### Exportar para arquivo ou área de transferência

`exportar` imprime o texto completo limpo — pronto para redirecionar para um
arquivo, sem banner, cores ou avisos no meio do documento:

```bash
termpedia exportar gato > gato.md
termpedia exportar html gato > gato.html
termpedia exportar gato --copiar   # copia o Markdown (wl-copy, xclip, pbcopy ou clip)
```

O formato padrão é Markdown; `html` gera uma página completa e escapada. Sem
assunto, exporta o último artigo visto. Como resumos e textos completos ficam
no cache de 24 h, a exportação também funciona offline depois da primeira leitura.

### Cache e modo offline

Resumos, buscas e imagens convertidas ficam em `~/.termpedia/cache/`. Respostas
de API são reutilizadas por 24 horas; se a rede falhar, a última cópia é usada
como fallback. Com `TERMPEDIA_OFFLINE=1`, nenhuma conexão é aberta.

---

## Comandos

| Comando | Aliases | Descrição |
|---|---|---|
| `<assunto>` | | Mostra o artigo com pixel art |
| `buscar <termo>` | `pesquisar`, `search` | Busca e lista resultados para escolher |
| `aleatorio` | `random`, `sorte` | Artigo aleatório |
| `ler [assunto]` | | Artigo completo paginado (sem argumento: o último) |
| `exportar [md\|html] [assunto]` | `export` | Exporta o artigo em Markdown ou HTML (sem argumento: o último) |
| `web [assunto]` | | Abre o artigo no navegador |
| `historico [filtro\|número]` | `hist` | Lista ou reabre do histórico |
| `favoritos [filtro\|número]` | `fav`, `favs` | Lista ou abre favoritos |
| `favoritar [assunto]` | | Favorita (sem argumento: o último visto) |
| `desfavoritar [número\|assunto]` | | Remove favorito |
| `atalhos [filtro]` | `atalho` | Lista atalhos |
| `atalhos add <nome> <assunto>` | | Cria ou atualiza atalho |
| `atalhos remover <nome>` | | Remove atalho |
| `config` | `configuracoes` | Abre as configurações |
| `config idioma <código>` | | Define o idioma |
| `config tamanho <16-96>` | | Define a largura da pixel art |
| `config cores <4-64>` | | Define a paleta |
| `config imagem <modo>` | | Define `auto`, `cores`, `ascii` ou `desligada` |
| `config render <modo>` | | Define `auto`, `blocos`, `braille` ou `ascii` |
| `config dither <on\|off>` | | Liga ou desliga o dithering |
| `config resumo <tamanho>` | | Define `curto`, `medio` ou `longo` |
| `config tema <nome>` | | Define `xp` (padrão), `escuro`, `claro`, `mono` ou `neon` |
| `config animacoes <on\|off>` | | Liga ou desliga o spinner e animações |
| `stats` | `estatisticas` | Estatísticas dos seus dados locais |
| `backup` | `copia` | Copia seus dados para `backups/` |
| `limpar [sim]` | | Apaga histórico e cache (pede confirmação) |
| `ajuda` | `help`, `h`, `?` | Ajuda |
| `versao` | `version`, `v` | Versão |

### Opções globais

| Opção | Efeito |
|:--|:--|
| `-h`, `--help` | Mostra a ajuda |
| `-v`, `-V`, `--version` | Mostra a versão |
| `--no-color` | Desativa cores |
| `--lang <código>` | Idioma desta execução |
| `--tamanho <n>` | Largura da pixel art (16–96) |
| `--cores <n>` | Paleta (4–64) |
| `--dither` | Ativa dithering na quantização |
| `--sem-imagem` | Não mostra imagem |
| `--ascii` | Mostra a imagem em ASCII |
| `--tema <nome>` | `xp`, `escuro`, `claro`, `mono` ou `neon` nesta execução |
| `--render <modo>` | `auto`, `blocos`, `braille` ou `ascii` |
| `--sem-animacoes` | Desliga o spinner nesta execução |
| `--` | Trata todo o restante como assunto literal |

Exemplos:

```bash
termpedia --lang en --tamanho 48 gato
termpedia --cores 8 --dither Brasil
termpedia --ascii "Albert Einstein"
termpedia --tema neon --render braille gato
termpedia -- --help
```

---

## Atalhos padrão

| Atalho | Assunto |
|:--|:--|
| `sp` | São Paulo |
| `py` | Python (linguagem de programação) |
| `ia` | Inteligência artificial |

Crie os seus:

```bash
termpedia atalhos add br Brasil
termpedia br
termpedia atalhos
termpedia atalhos remover br
```

Nomes podem ter letras, números, `-` e `_`, até 20 caracteres, começando por
letra ou número. Nomes de comandos são reservados.

---

## Temas e aparência

### Cinco temas, uma identidade (XP padrão)

| Tema | Quando usar |
|:--|:--|
| `xp` | **Padrão** — Frutiger Aero: céu azul, colina verde, barrinha de janela `[_][□][X]` e carinhas `:)` `:3` |
| `escuro` | Contraste confortável em terminais escuros |
| `claro` | Fundos claros ou papel eletrônico |
| `mono` | Sem cor, apenas intensidade e bordas |
| `neon` | Destaques vibrantes para gravações e demonstrações |

```bash
termpedia config tema xp       # padrão, estilo Windows XP :)
termpedia config tema neon
termpedia --tema claro gato
termpedia config tema mono
```

O tema é salvo em `data.json` e vale para menus, painéis, tabelas, destaques,
rodapés e banners. A detecção de cor escolhe **truecolor**, **256**, **16** ou
**nenhuma**; `NO_COLOR`, `TERM=dumb` e saída em pipe desativam cor e animação
sem quebrar o layout.

### Renderizadores da pixel art

| Modo | Como desenha | Melhor para |
|:--|:--|:--|
| `blocos` | Meio bloco `▀` com cor por célula | Uso geral e máxima fidelidade de cor |
| `braille` | Pontos Unicode 2×4 por célula | Mais detalhe vertical em imagens pequenas |
| `ascii` | Rampa ` .:-=+*#%@` | Terminais sem cor ou log/pipe |
| `auto` | Blocos com cor; ASCII sem cor | Padrão seguro |

A conversão compara reduções **BOX** e **LANCZOS**, compensa luminosidade,
realça saturação/contraste e escolhe a quantização conforme a paleta pedida.
`--dither` suaviza gradientes ao custo de um pouco de ruído.

```bash
termpedia --render braille gato
termpedia --render ascii --tamanho 56 gato
termpedia config render blocos
termpedia config dither on
```

### Layout e movimento

Em terminais com 100+ colunas, a imagem fica à esquerda e o resumo à direita;
nos estreitos, a arte é empilhada e centralizada. A moldura do artigo mostra
título, descrição, fonte e um rodapé contextual. O spinner braille aparece
apenas em terminal interativo com animações ligadas — nunca em pipe.

---

## Configuração

As preferências ficam em `~/.termpedia/data.json`.

| Preferência | Padrão | Valores |
|:--|:-:|:--|
| `idioma` | `pt` | Código com 2–3 letras minúsculas, opcionalmente com hífen |
| `tamanho` | `40` | 16 a 96 colunas de pixel art |
| `cores` | `24` | 4 a 64 cores |
| `imagem` | `auto` | `auto`, `cores`, `ascii`, `desligada` |
| `render` | `auto` | `auto`, `blocos`, `braille`, `ascii` |
| `dither` | `off` | `on` ou `off` |
| `resumo` | `medio` | `curto`, `medio`, `longo` |
| `tema` | `xp` | `xp`, `escuro`, `claro`, `mono`, `neon` |
| `animacoes` | `on` | `on` ou `off` |

```bash
termpedia config idioma en
termpedia config tamanho 48
termpedia config cores 32
termpedia config imagem ascii
termpedia config render braille
termpedia config dither on
termpedia config resumo longo
termpedia config tema neon
termpedia config animacoes off
```

Sem argumentos, `config` abre um pequeno menu interativo. Em pipe, mostra os
valores atuais e instruções.

### Variáveis de ambiente

| Variável | Efeito |
|:--|:--|
| `TERMPEDIA_DATA_DIR` | Usa outra pasta para `data.json` e cache |
| `NO_COLOR` | Desativa cores, mesmo que vazia |
| `TERM=dumb` | Sem cores, símbolos ASCII e banner compacto |
| `TERMPEDIA_DEBUG` | Mostra traceback em erros inesperados |
| `TERMPEDIA_OFFLINE` | Não faz requisições; mantém histórico, favoritos e cache |

---

## Dados e privacidade

- Tudo fica em **`~/.termpedia/`**. Você pode trocar a pasta com
  `TERMPEDIA_DATA_DIR=/caminho`.
- O único arquivo de dados é `data.json`; as imagens convertidas ficam em
  `~/.termpedia/cache/` (máximo de 50 arquivos, os mais antigos são removidos).
- Respostas de resumo, busca e relacionados também são guardadas em
  `~/.termpedia/cache/api/` por 24 horas (até 200 arquivos e 2 MB). Uma cópia
  vencida ainda serve de fallback quando a rede falha.
- A gravação é atômica: um arquivo temporário é escrito e trocado com
  `os.replace`. Em POSIX, as permissões são `0600`.
- Se o JSON estiver corrompido, o original é preservado como
  `data.json.corrupt-AAAAMMDD-HHMMSS.bak` e um conjunto novo é iniciado.
- **Não há conta, telemetria, sincronização ou servidor do TermPedia.**
- A única rede usada é a API da Wikipédia:
  `https://{idioma}.wikipedia.org`. A imagem é baixada de
  `upload.wikimedia.org`/`wikipedia.org`, com HTTPS obrigatório, limite de 5 MB
  e verificação de host.
- Textos vindos da rede ou do disco são limpos de caracteres de controle e
  sequências ANSI antes de aparecer no terminal.

Para apagar histórico e cache:

```bash
termpedia limpar sim
```

Favoritos, atalhos e configurações são mantidos. O comando pede confirmação
quando executado sem `sim` em um terminal interativo.

---

## Perguntas frequentes

<details>
<summary><strong>O comando <code>termpedia</code> não é encontrado. E agora?</strong></summary>

Abra um terminal novo e tente de novo. No bash ou zsh, rode `hash -r` para
limpar o cache. Caso o `~/.local/bin` não esteja no `PATH`, rode
`pipx ensurepath` e abra outro terminal. Se você instalou com `pip`, confirme
se a pasta de scripts do Python (normalmente `~/.local/bin`) está no `PATH`.

</details>

<details>
<summary><strong>Preciso de internet para usar?</strong></summary>

Para buscar artigos novos, sim. Histórico, favoritos, atalhos, configurações e
as imagens já convertidas em cache continuam funcionando offline. Use
`TERMPEDIA_OFFLINE=1 termpedia gato` para testar sem abrir conexões.

</details>

<details>
<summary><strong>O TermPedia coleta meus dados?</strong></summary>

Não. Não há conta, telemetria, sincronização ou servidor próprio. A única rede
usada é a API pública da Wikipédia, para buscar o artigo e a imagem. Seu
histórico, favoritos, atalhos e preferências ficam apenas em
`~/.termpedia/data.json`.

</details>

<details>
<summary><strong>Funciona no Windows e no macOS?</strong></summary>

Sim, o código usa a biblioteca padrão e caminhos compatíveis com os três
sistemas. O Linux é o ambiente principal de desenvolvimento e testes deste
repositório; macOS e Windows ainda não foram validados em máquinas reais aqui.
No Windows, use `python` no lugar de `python3`.

</details>

<details>
<summary><strong>O arquivo de dados corrompeu. Perdi tudo?</strong></summary>

Provavelmente não. O TermPedia guarda uma cópia com o nome
`data.json.corrupt-AAAAMMDD-HHMMSS.bak` na mesma pasta. Renomeie a cópia para
`data.json` depois de corrigir o problema, ou copie os dados dela manualmente.

</details>

<details>
<summary><strong>Por que alguns artigos não mostram imagem?</strong></summary>

Alguns artigos não têm uma imagem principal, e imagens SVG podem não ser
abertas pelo Pillow. Nesses casos o TermPedia mostra um aviso discreto e
continua apenas com o texto. Você também pode desligar a arte com
`termpedia --sem-imagem gato` ou usar `termpedia --ascii gato`.

</details>

<details>
<summary><strong>Como leio um artigo em inglês ou espanhol?</strong></summary>

Use o prefixo de idioma antes do termo: `termpedia en:cat`,
`termpedia es:gato` ou `termpedia buscar fr:chat`. O prefixo só é reconhecido
para códigos conhecidos, então títulos que contêm `:` continuam funcionando.
Se o verbete não existir no idioma pedido, o TermPedia tenta uma ponte via
langlinks e avisa o resultado.

</details>

<details>
<summary><strong>Qual a diferença entre blocos, braille e ASCII?</strong></summary>

`blocos` usa meio bloco `▀` e é o padrão colorido. `braille` usa pontos 2×4
por célula e mostra mais detalhe vertical em imagens pequenas. `ascii` usa
apenas uma rampa de caracteres e funciona em qualquer terminal. Com `--render
auto`, o programa escolhe blocos quando há cor e ASCII quando não há.

</details>

<details>
<summary><strong>O que são os artigos relacionados e a busca no texto?</strong></summary>

Depois do resumo, até cinco links da Wikipédia aparecem com uma descrição
curta; digite o número para abrir. Dentro de `termpedia ler`, use `/termo`
para localizar uma palavra, `n`/`N` para navegar entre ocorrências, `b` para
voltar uma página e `q` para sair.

</details>

<details>
<summary><strong>Como atualizo ou desinstalo?</strong></summary>

Para atualizar:

```bash
cd TermPedia
git pull
pipx reinstall termpedia
```

Para desinstalar o comando:

```bash
pipx uninstall termpedia
```

Seus dados continuam em `~/.termpedia` até você apagá-los.

</details>

---

## Estrutura do projeto

```text
TermPedia/
├── assets/
│   └── banner.svg            # banner do README
├── docs/
│   ├── demo.tape             # roteiro de demonstração (VHS)
│   └── github-metadata.md    # descrição e topics sugeridos
├── termpedia.py              # entrada executável
├── termpedia_core/
│   ├── __init__.py           # metadados e versão
│   ├── __main__.py           # python -m termpedia_core
│   ├── api.py                # cliente da Wikipédia, cache e sugestões
│   ├── app.py                # contexto compartilhado
│   ├── cli.py                # opções, códigos de saída e erros
│   ├── commands.py           # comandos, idiomas e relacionados
│   ├── constants.py          # padrões, atalhos, aliases e idiomas
│   ├── data.py               # persistência, validação, datas e cache
│   ├── interactive.py        # navegação, teclas e readline
│   ├── menu.py               # menu interativo e ações pós-artigo
│   ├── pixel.py              # download, conversão e renderizadores
│   ├── settings.py           # validação das preferências
│   ├── smart_search.py       # fuzzy search local
│   ├── ui.py                 # fachada de layout, artigo e paginação
│   └── visual.py             # temas, banner, painéis, tabelas e spinner
├── tests/                    # unittest, sem rede real
├── pyproject.toml
├── CHANGELOG.md
├── LICENSE                   # MIT
├── .gitignore
├── AGENTS.md
└── README.md
```

---

## Desenvolvimento e testes

### Rodar a suíte

```bash
cd TermPedia
TERM=dumb python3 -m unittest discover -s tests -v
python3 -m compileall -q .
```

A suíte atual tem **187 testes**. Nenhum usa a rede real: requisições HTTP são
substituídas por respostas fixas, imagens são geradas em memória com Pillow e
a persistência usa diretórios temporários. Os testes cobrem fuzzy search,
prefixos de idioma, autocomplete, cache/fallback, temas e detecção de cor,
painéis/tabelas com caracteres largos, renderizadores, desambiguação,
relacionados, busca dentro do artigo e migração de dados.

### Testar sem internet

```bash
TERMPEDIA_OFFLINE=1 termpedia gato
```

O programa mostra uma mensagem amigável e não abre conexões. `historico`,
`favoritos`, `atalhos`, `config` e `versao` continuam funcionando.

### Testar cores e formatos

```bash
NO_COLOR=1 termpedia gato
TERM=dumb termpedia gato
COLORTERM=truecolor termpedia gato
termpedia --ascii gato
termpedia --sem-imagem gato
```

### Navegador falso (verificação manual)

O módulo `webbrowser` respeita a variável `BROWSER`. Crie um script que apenas
registra a URL:

```bash
cat > /tmp/termpedia-navegador.sh <<'SH'
#!/bin/sh
printf '%s\n' "$1" >> /tmp/termpedia-urls.txt
SH
chmod +x /tmp/termpedia-navegador.sh
BROWSER=/tmp/termpedia-navegador.sh termpedia web gato
cat /tmp/termpedia-urls.txt
```

Nenhum navegador real é aberto nesse teste.

### Respostas simuladas

Para conferir os caminhos de erro e fallback sem rede, rode testes específicos:

```bash
TERM=dumb python3 -m unittest tests.test_api -v
TERM=dumb python3 -m unittest tests.test_pixel -v
TERM=dumb python3 -m unittest tests.test_commands -v
```

Os mocks cobrem resumo válido, 404 com busca, desambiguação, timeout, 429,
erros 5xx, JSON inválido, imagem sem permissão, imagem acima de 5 MB e cache.

### Testar a instalação

```bash
python3 -m pip install --user .
termpedia --version
python3 -m termpedia_core --version
```

---

## Compatibilidade e limitações

- **Linux** é o ambiente principal testado. macOS e Windows usam a mesma
  biblioteca padrão e devem funcionar; o Windows Terminal moderno suporta ANSI.
- **Truecolor** é usado quando `COLORTERM` contém `truecolor` ou `24bit`;
  depois vêm 256 e 16 cores. Sem cor, `auto` usa ASCII e o restante da interface
  vira mono. O renderizador pode ser forçado com `--render`.
- **Braille** depende de uma fonte com glifos Unicode 2×4. Se o terminal não
  exibir esses pontos, use `--render blocos` ou `--ascii`.
- **Imagens pequenas perdem detalhe.** Uma foto com muitos elementos pode
  ficar abstrata em 40 colunas. Aumente com `--tamanho 64` ou teste `--dither`.
- **Cache de API** acelera buscas repetidas por 24 horas. Se você precisa de
  dados recém-atualizados, use `termpedia limpar sim` ou aguarde a expiração.
- **Imagens SVG** podem não ser abertas pelo Pillow; nesse caso o artigo segue
  apenas com texto, sem erro.
- **Artigos sem imagem** mostram um aviso discreto e continuam normalmente.
- **A Wikipédia muda.** A busca e a desambiguação dependem dos resultados da API
  naquele momento. Títulos ambíguos podem exigir uma escolha manual.
- A pixel art é uma **interpretação artística** da imagem original, não uma
  cópia fiel. Para ver a imagem completa, use `termpedia web <assunto>`.
- Em terminais muito estreitos, a imagem é reduzida automaticamente; abaixo de
  100 colunas ela fica acima do texto.

---

## Créditos

- **Conteúdo e imagens:** Wikipédia e Wikimedia Commons, mantidos pela Wikimedia
  Foundation e por colaboradores voluntários. Os textos da Wikipédia estão
  disponíveis sob a licença **Creative Commons Atribuição-CompartilhaIgual
  (CC BY-SA)**; as imagens têm licenças próprias, indicadas em cada arquivo.
- **Atribuição exibida:** ao final de cada artigo, o TermPedia mostra
  `Fonte: Wikipédia` e o link do artigo original.
- **API:** [Wikimedia REST API](https://www.mediawiki.org/wiki/API:REST_API) e
  [MediaWiki Action API](https://www.mediawiki.org/wiki/API:Main_page).
- **Pillow:** biblioteca de imagens usada para a pixel art.
- **TermSearch:** inspiração de organização, menu e cuidado visual no terminal.

O TermPedia não é afiliado à Wikimedia Foundation.

---

## Licença

Código distribuído sob a licença **MIT**. Veja o arquivo [LICENSE](LICENSE).

O conteúdo exibido continua sob as licenças da Wikipédia/Wikimedia e de seus
respectivos autores. A licença MIT do código não altera as licenças do conteúdo
enciclopédico.

---

<div align="center">

**TermPedia** · a Wikipédia a um comando de distância.

<sub>Se o projeto for útil para você, deixe uma estrela no repositório.</sub>

</div>
