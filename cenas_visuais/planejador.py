"""Segunda chamada ao Gemini: JSON de cenas para um roteiro já pronto."""
import json
import re

from .validacao import cenas_automaticas, validar_plano, veiculo

REGRAS_ROTEIRO = """
- A PRIMEIRA frase é um gancho direto, com no máximo 12 palavras, sem clickbait
- Ao citar números, diga unidade, período e quem informou, SOMENTE se estiverem no resumo
- Não invente números, datas, placares ou citações
- Deixe claro o que é apenas alegado ou suspeito"""


def montar_prompt(noticia, roteiro):
    resumo = re.sub(r'<[^>]+>', ' ', noticia.get('resumo', ''))[:4000]
    return f"""Você planeja as cenas visuais de um vídeo jornalístico.

NOTÍCIA (única fonte de fatos)
Título: {noticia.get('titulo', '')}
Texto: {resumo}
Veículo: {veiculo(noticia.get('link')) or 'desconhecido'}

ROTEIRO NARRADO
{roteiro}

Responda APENAS com JSON:
{{"gancho": "manchete de até 6 palavras",
 "cenas": [{{"tipo": "...", "texto_narrado": "trecho COPIADO do roteiro", "duracao_alvo": 4,
   "titulo": "até 6 palavras", "dados": {{}}, "unidade": "", "periodo": "", "fonte": "",
   "status": "confirmado|alegado", "entidade": "nome_da_pasta_como_lula_ou_stf", "legenda": ""}}]}}

TIPOS e "dados":
- foto: {{"nome": "", "cargo": "", "destaque": "1 a 3 palavras"}}
- numero: {{"valor": 4.5}}
- linha | barras: {{"pontos": [{{"rotulo": "outubro", "valor": 4.5}}]}} (2 a 6)
- antes_depois: {{"antes": {{"rotulo": "", "valor": 0}}, "depois": {{"rotulo": "", "valor": 0}}}}
- comparacao: {{"itens": [{{"rotulo": "", "valor": 0}}]}} (2 ou 3)
- mapa: {{"locais": [{{"nome": "Brasília"}}], "rota": false}}
- timeline: {{"eventos": [{{"data": "", "rotulo": ""}}]}} (2 a 5)
- calendario: {{"dia": 1, "mes": 1, "ano": 2026}} (dia e ano são opcionais)
- votacao: {{"favor": 0, "contra": 0, "abstencoes": null, "resultado": "aprovado"}}
- citacao: {{"frase": "citação literal da notícia", "autor": "", "cargo": ""}}

REGRAS
- Use SOMENTE fatos presentes em "Texto" ou "Título". Sem o dado, use tipo foto.
- Números em JSON com ponto decimal. unidade: "%", "R$", "R$ bilhões", "pessoas" etc.
- unidade e periodo são obrigatórios para números; periodo com palavras que estão na notícia.
- fonte: instituição citada na notícia; se não houver, o nome do veículo.
- Intercale fotos e cenas de dados."""


def interpretar(texto):
    ini, fim = texto.find('{'), texto.rfind('}') + 1
    if ini < 0 or fim <= ini:
        return {}
    try:
        return json.loads(texto[ini:fim])
    except ValueError:
        return {}


def planejar(modelo, noticia, roteiro, cfg):
    """Nunca levanta: sem plano, o vídeo sai só com fotos dinâmicas."""
    try:
        bruto = interpretar(modelo.generate_content(montar_prompt(noticia, roteiro)).text)
    except Exception as e:
        print(f"⚠️ Plano de cenas indisponível ({type(e).__name__}) — usando fotos")
        bruto = {}
    plano = validar_plano(bruto, noticia, roteiro, cfg['exigir_dado_na_noticia'])
    autos = cenas_automaticas(noticia, roteiro, plano['cenas'], cfg['exigir_dado_na_noticia'])
    plano['cenas'] += autos
    dados = [c['tipo'] for c in plano['cenas'] if c['tipo'] != 'foto']
    print(f"🎞️ Cenas de dados: {len(dados)} ({len(autos)} automáticas) {dados}")
    return plano