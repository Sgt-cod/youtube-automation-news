"""DADOS FICTÍCIOS, só para teste. Não publicar."""

NOTICIA_ECONOMIA = {
    'titulo': 'EXEMPLO: inflação fictícia de 4,5% em novembro',
    'resumo': ('O IBGE fictício informou que a inflação em 12 meses chegou a 4,5% em novembro de 2026. '
               'Em outubro eram 4,1%. O anúncio foi feito em Brasília. '
               'A próxima reunião será em 27 de janeiro de 2027.'),
    'link': 'https://g1.globo.com/exemplo',
}
ROTEIRO_ECONOMIA = (
    'Inflação sobe e acende o alerta. '
    'O IBGE informou que a inflação em 12 meses chegou a 4,5% em novembro de 2026. '
    'O número pesa no bolso das famílias e entra na conta do governo de Lula. '
    'Em outubro eram 4,1%, e a alta foi anunciada agora. '
    'O anúncio foi feito em Brasília, onde a equipe econômica acompanha os preços. '
    'O mercado também observa os juros e o dólar nas próximas semanas. '
    'A próxima reunião será em 27 de janeiro de 2027.')
PLANO_ECONOMIA = {'gancho': 'Inflação acende alerta', 'cenas': [
    {'tipo': 'numero', 'texto_narrado': 'a inflação em 12 meses chegou a 4,5% em novembro de 2026',
     'titulo': 'Inflação em 12 meses', 'dados': {'valor': 4.5}, 'unidade': '%',
     'periodo': 'novembro de 2026', 'fonte': 'IBGE'},
    {'tipo': 'foto', 'texto_narrado': 'entra na conta do governo de Lula', 'entidade': 'lula',
     'dados': {'destaque': 'no seu bolso'}},
    {'tipo': 'antes_depois', 'texto_narrado': 'Em outubro eram 4,1%, e a alta foi anunciada agora',
     'titulo': 'O que mudou', 'unidade': '%', 'periodo': 'outubro, novembro', 'fonte': 'IBGE',
     'dados': {'antes': {'rotulo': 'outubro', 'valor': 4.1}, 'depois': {'rotulo': 'novembro', 'valor': 4.5}}},
    {'tipo': 'mapa', 'texto_narrado': 'O anúncio foi feito em Brasília', 'titulo': 'Onde foi anunciado',
     'dados': {'locais': [{'nome': 'Brasília'}]}, 'fonte': 'g1'},
    {'tipo': 'calendario', 'texto_narrado': 'A próxima reunião será em 27 de janeiro de 2027',
     'titulo': 'Próxima reunião', 'dados': {'dia': 27, 'mes': 1, 'ano': 2027}, 'fonte': 'IBGE'},
]}

NOTICIA_VOTACAO = {
    'titulo': 'EXEMPLO: plenário fictício aprova projeto',
    'resumo': ('A Câmara fictícia aprovou o projeto por 300 a 120 nesta quarta. '
               'O relator afirmou: "este texto é apenas um exemplo de teste". '
               'Um deputado é acusado de irregularidade, o que ele nega.'),
    'link': 'https://g1.globo.com/exemplo2',
}
ROTEIRO_VOTACAO = (
    'Projeto passa no plenário. '
    'Também destaque de hoje, a Câmara aprovou o projeto por 300 a 120 nesta quarta. '
    'O placar mostrou folga para o governo em uma sessão acompanhada de perto. '
    'O relator afirmou: este texto é apenas um exemplo de teste. '
    'A proposta agora segue para o Senado Federal, onde ainda pode mudar.')
PLANO_VOTACAO = {'gancho': 'Projeto aprovado', 'cenas': [
    {'tipo': 'votacao', 'texto_narrado': 'a Câmara aprovou o projeto por 300 a 120 nesta quarta',
     'titulo': 'Placar no plenário', 'periodo': 'nesta quarta', 'fonte': 'g1',
     'dados': {'favor': 300, 'contra': 120, 'resultado': 'aprovou'}},
    {'tipo': 'citacao', 'texto_narrado': 'O relator afirmou: este texto é apenas um exemplo de teste',
     'titulo': 'O que disse o relator', 'fonte': 'g1',
     'dados': {'frase': 'este texto é apenas um exemplo de teste', 'autor': 'relator'}},
]}

# Cenas avulsas para a folha de contato (cobrem os tipos que os vídeos não usam)
AVULSAS = [
    {'tipo': 'linha', 'titulo': 'Exemplo de linha', 'unidade': '%', 'periodo': '2026', 'fonte': 'EXEMPLO',
     'dados': {'pontos': [{'rotulo': 'ago', 'valor': 3.8}, {'rotulo': 'set', 'valor': 4.0},
                          {'rotulo': 'out', 'valor': 4.1}, {'rotulo': 'nov', 'valor': 4.5}]}},
    {'tipo': 'barras', 'titulo': 'Exemplo de barras', 'unidade': 'R$ bilhões', 'periodo': '2026',
     'fonte': 'EXEMPLO', 'dados': {'pontos': [{'rotulo': 'Saúde', 'valor': 12},
                                              {'rotulo': 'Educação', 'valor': 9}]}},
    {'tipo': 'comparacao', 'titulo': 'Exemplo de comparação', 'unidade': '%', 'periodo': '2026',
     'fonte': 'EXEMPLO', 'status': 'alegado', 'dados': {'itens': [
         {'rotulo': 'Candidato A', 'valor': 34}, {'rotulo': 'Candidato B', 'valor': 29}]}},
    {'tipo': 'timeline', 'titulo': 'Exemplo de linha do tempo', 'fonte': 'EXEMPLO', 'dados': {'eventos': [
        {'data': 'março', 'rotulo': 'Proposta apresentada'}, {'data': 'junho', 'rotulo': 'Comissão aprova'},
        {'data': 'novembro', 'rotulo': 'Plenário vota'}]}},
    {'tipo': 'mapa', 'titulo': 'Exemplo de rota', 'fonte': 'EXEMPLO',
     'dados': {'locais': [{'nome': 'Brasília'}, {'nome': 'Washington'}], 'rota': True}},
]
