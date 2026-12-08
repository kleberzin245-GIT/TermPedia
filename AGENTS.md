# TermPedia — instruções de desenvolvimento

## Identidade
TermPedia é uma enciclopédia de terminal em Python. Busca artigos na Wikipédia,
mostra o resumo e transforma a imagem principal em pixel art colorida.

## Regras
- Interface e documentação em português do Brasil.
- Dependência obrigatória apenas Pillow; o restante usa a biblioteca padrão.
- Nunca mostrar traceback em uso normal; use TERMPEDIA_DEBUG para diagnóstico.
- Preservar dados locais, privacidade e a única integração de rede (API da Wikipédia).
- Tratar texto vindo da rede ou do disco como não confiável: remover ANSI/controles,
  validar URLs e nunca executar comandos de shell com entrada do usuário.
- Manter type hints, docstrings curtas e módulos separados por responsabilidade.

## Testes
- Rodar `TERM=dumb python3 -m unittest discover -s tests -v`.
- Nunca usar a rede real nos testes; mockar HTTP e imagens.
- Verificar também `python3 -m compileall -q .`.
- Não afirmar que algo funciona sem executar os testes e um teste manual.
