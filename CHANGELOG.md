# Changelog

Todas as mudanças relevantes do TermPedia são registradas aqui.
O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/)
e o versionamento segue [SemVer](https://semver.org/lang/pt-BR/).

## [Não publicado]

### Adicionado
- Comando `exportar [md|html] [assunto]`, com saída limpa para arquivo/pipe e
  cópia opcional para a área de transferência (`--copiar`); atalho `[e]` no
  menu pós-artigo copia o Markdown do artigo atual.
- GIF de demonstração gerado com VHS em `docs/demo.gif` e embutido no README.
- Comando `stats`: contagens, tamanho do cache e artigos mais lidos.
- Comando `backup`: cópia datada dos seus dados em `backups/`.
- Tempo estimado de leitura (`~N min de leitura`) junto à descrição do artigo.
- Tema `xp` como padrão, em estilo Windows XP/Frutiger Aero: barrinha de janela
  com botões `[_][□][X]` no banner e nos painéis, banner do GitHub redesenhado
  (céu/colina Bliss) e carinhas (`:)`, `:3`, `:/`, `(>_<)`) nas mensagens de status.
- Artigos relacionados ranqueados por relevância (palavras do resumo).
- Workflow de testes no GitHub Actions (Linux, macOS e Windows).
- Teste comprovando cache e leitura offline do texto completo (`ler`).

### Corrigido
- Descrições muito longas estourando a largura em listas e no Navigator —
  meta e rótulos agora são truncados; descrição igual ao título não é repetida.

## [1.1.0] — 2026-12-07

### Adicionado
- Identidade visual compartilhada (`visual.py`): paleta semântica, temas
  `escuro`, `claro`, `mono` e `neon`, detecção truecolor/256/16/sem cor,
  banner com degradê, painéis arredondados e tabelas com colunas inteligentes.
- Spinner braille em thread, limpo ao terminar e desligado em pipe.
- Navegação interativa com setas, `Enter`, `/` para filtrar e `q` para voltar;
  fallback numérico quando não há TTY. `readline` completa comandos, atalhos e
  títulos recentes.
- Busca com autocomplete de títulos, resultados com trecho destacado e
  sugestão “Você quis dizer…?” usando a API e fuzzy search local.
- Prefixos de idioma (`en:cat`, `es:gato`, `fr:chat`) e ponte via langlinks
  quando o verbete não existe no idioma pedido.
- Até cinco artigos relacionados ao final da leitura, abertos por número.
- Busca dentro do artigo em `ler`: `/termo` destaca ocorrências, `n`/`N`
  navegam e `b` volta uma página.
- Cache de respostas da API por 24 horas, com fallback para cópias vencidas
  quando a rede falha; retries com backoff exponencial em 429.
- Renderizadores `blocos` (padrão), `braille` e `ascii`, selecionáveis por
  `config render` ou `--render`.
- Recorte central inteligente, comparação BOX/LANCZOS, realce de
  saturação/contraste e quantização adaptativa da pixel art.
- Frequência de uso em histórico e favoritos, com migração retrocompatível.
- Opções `--tema`, `--render` e `--sem-animacoes`; configurações `config tema`,
  `config render`, `config dither` e `config animacoes`.
- README redesenhado, `CHANGELOG.md`, roteiro VHS em `docs/demo.tape` e
  metadados sugeridos em `docs/github-metadata.md`.
- Testes para fuzzy/ranking, resolução de entrada, prefixos de idioma,
  autocomplete, temas e cor, painéis/tabelas, spinner em pipe, migração,
  cache TTL e busca dentro do artigo.

### Alterado
- Saída em pipe, `NO_COLOR` ou `TERM=dumb` usa somente ASCII, sem animação.
- `config` mostra e altera renderizador, dither, tema e animações.
- Cache de imagens e cache de API são apagados juntos por `limpar`.
- Versão atualizada para **1.1.0**.

### Corrigido
- Alinhamento de painéis e tabelas com acentos, ANSI e caracteres de largura
  dupla.
- Mensagem amigável de limite de requisições após as tentativas de retry.

## [1.0.0] — 2026-12-07

- Primeira versão estável: busca de artigos, resumo, pixel art com Pillow,
  leitura paginada, desambiguação, histórico, favoritos, atalhos, configuração,
  menu interativo, modo offline e testes sem rede real.
