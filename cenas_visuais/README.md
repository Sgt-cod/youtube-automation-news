# Cenas visuais (Canal 55)

## Ligar / desligar
`config.json` → `cenas_visuais.ativo` (padrão `false`). `shorts` e `longos` ligam cada formato.
A variável de ambiente `VISUAL_SCENES=true|false` tem prioridade sobre o `ativo`.

## Testar
    pip install -r requirements.txt
    python -m unittest tests.test_cenas
    python tests/gerar_exemplos.py          # videos/teste_short.mp4 e teste_longo.mp4
Os exemplos usam dados fictícios, narração em silêncio e nunca fazem upload.

## Regras
- O número, a data, o placar, o local ou a citação precisam estar no título/resumo do RSS.
  `exigir_dado_na_noticia: false` aceita também o que está só no roteiro (mais arriscado).
- Cena inválida ou com erro volta para a foto. Erro geral volta para a montagem antiga.
- Mídia enviada por você na curadoria nunca é coberta por cena de dados.

## Rollback
1. Imediato: `"ativo": false` no config.json (e remover `VISUAL_SCENES`, se usada).
2. Total: `git revert <commit desta mudança>`. Nenhuma mídia é alterada.