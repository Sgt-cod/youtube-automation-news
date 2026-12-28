"""Valida o JSON de cenas. Regra de ouro: o que não está na notícia não vai para a tela."""
import re
import unicodedata
from datetime import date
from urllib.parse import urlparse

from . import mapa as M

TIPOS = {'foto', 'numero', 'linha', 'barras', 'antes_depois', 'comparacao', 'mapa',
         'timeline', 'calendario', 'votacao', 'citacao'}
COM_UNIDADE = {'numero', 'linha', 'barras', 'antes_depois', 'comparacao'}
MESES = ['janeiro', 'fevereiro', 'marco', 'abril', 'maio', 'junho', 'julho', 'agosto',
         'setembro', 'outubro', 'novembro', 'dezembro']
ESCALAS = {'mil': 'mil', 'milhao': 'milh', 'milhoes': 'milh', 'bilhao': 'bilh',
           'bilhoes': 'bilh', 'trilhao': 'trilh', 'trilhoes': 'trilh'}
VEICULOS = {'g1.globo.com': 'g1', 'estadao.com.br': 'Estadão', 'folha.uol.com.br': 'Folha de S.Paulo'}
ALEGACAO = re.compile(r'\b(suposta?\w*|teria\w*|teriam|acusa\w*|alega\w*|denuncia\w*|investigad\w+|suspeit\w+)\b')


class CenaInvalida(ValueError):
    pass


def norm(s):
    s = unicodedata.normalize('NFD', str(s).lower())
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', s)).strip()


def veiculo(link):
    host = urlparse(link or '').netloc
    return next((nome for dom, nome in VEICULOS.items() if host.endswith(dom)), None)


def numeros(texto):
    """[(valor, escala, percentual)] encontrados no texto já normalizado."""
    achados = []
    for m in re.finditer(r'(?<![\w,.])(\d{1,3}(?:\.\d{3})+|\d+)(,\d+)?', texto):
        v = float(m.group(1).replace('.', '') + (m.group(2) or '').replace(',', '.'))
        resto = texto[m.end():]
        pct = bool(re.match(r'\s*(%|por cento|pontos? percentua)', resto))
        esc = re.match(r'\s*(mil|milhao|milhoes|bilhao|bilhoes|trilhao|trilhoes)\b', resto)
        achados.append((v, ESCALAS[esc.group(1)] if esc else '', pct))
    return achados


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) > 1e15:
        raise CenaInvalida(f'valor não numérico: {v!r}')
    return v


def _confere_numero(v, unidade, achados):
    v = _num(v)
    u = norm(unidade)
    esc_u = next((e for e in ('trilh', 'bilh', 'milh') if e in u), 'mil' if re.search(r'\bmil\b', u) else '')
    for valor, escala, pct in achados:
        if abs(valor - abs(v)) < 1e-9 and escala == esc_u and pct == (u == '%'):
            return
    raise CenaInvalida(f'número {v} {unidade} não encontrado na fonte')


def _str(v, campo, maximo=90):
    if not isinstance(v, str) or not v.strip():
        raise CenaInvalida(f'falta {campo}')
    v = v.strip()
    if len(v) > maximo:
        raise CenaInvalida(f'{campo} longo demais')
    return v


def _no_texto(trecho, base, campo):
    if norm(trecho) not in base:
        raise CenaInvalida(f'{campo} "{trecho}" não está na fonte')


def _palavras_no_texto(trecho, base, campo):
    """Cada número/palavra significativa do período precisa existir na fonte."""
    toks = [t for t in re.findall(r'\w+', norm(trecho))
            if (t.isdigit() or len(t) > 2) and t not in ('entre', 'ate', 'desde', 'para')]
    base_toks = set(re.findall(r'\w+', base))
    if not toks or any(t not in base_toks for t in toks):
        raise CenaInvalida(f'{campo} "{trecho}" não está na fonte')


def _data_no_texto(dia, mes, ano, base):
    nome = MESES[mes - 1]
    if dia:
        padroes = [rf'\b{dia}(º|o)? de {nome}\b', rf'\b0?{dia}/0?{mes}\b']
        if not any(re.search(p, base) for p in padroes):
            raise CenaInvalida('data não está na fonte')
    elif not re.search(rf'\b{nome}\b', base):
        raise CenaInvalida('mês não está na fonte')
    if ano and not re.search(rf'\b{ano}\b', base):
        raise CenaInvalida('ano não está na fonte')


def validar_cena(cena, noticia, roteiro, exigir_na_noticia=True):
    """Devolve a cena saneada ou levanta CenaInvalida."""
    if not isinstance(cena, dict):
        raise CenaInvalida('cena não é objeto')
    tipo = cena.get('tipo')
    if tipo not in TIPOS:
        raise CenaInvalida(f'tipo desconhecido: {tipo}')
    narrado = _str(cena.get('texto_narrado'), 'texto_narrado', 600)
    _no_texto(narrado.strip(' .!?'), norm(roteiro), 'texto_narrado')

    c = {k: str(cena.get(k) or '').strip() for k in
         ('titulo', 'unidade', 'periodo', 'fonte', 'entidade', 'legenda', 'status')}
    c.update(tipo=tipo, texto_narrado=narrado, dados=cena.get('dados') or {})
    try:
        c['duracao_alvo'] = min(max(float(cena.get('duracao_alvo') or 4), 2.0), 6.0)
    except (TypeError, ValueError):
        c['duracao_alvo'] = 4.0
    original = norm(f"{noticia.get('titulo', '')} . {noticia.get('resumo', '')}")
    base = original if exigir_na_noticia else original + ' ' + norm(roteiro)
    dados = c['dados']
    if not isinstance(dados, dict):
        raise CenaInvalida('dados não é objeto')
    if tipo == 'foto':
        for campo in ('nome', 'cargo'):
            if dados.get(campo) and norm(dados[campo]) not in base:
                dados.pop(campo)
        return c

    c['titulo'] = _str(c['titulo'], 'titulo', 70)
    fonte = _str(c['fonte'], 'fonte', 60)
    citada = len(fonte) >= 2 and re.search(rf'(?<!\w){re.escape(norm(fonte))}(?!\w)', original)
    if not (citada or fonte == veiculo(noticia.get('link'))):
        raise CenaInvalida(f'fonte "{fonte}" não verificável')
    c['status'] = 'alegado' if c['status'] == 'alegado' or ALEGACAO.search(norm(narrado)) else 'confirmado'
    achados = numeros(base)
    unidade = c['unidade']
    try:
        _palavras_no_texto(_str(c['periodo'], 'periodo', 50), base, 'periodo')
    except CenaInvalida:
        # Período ausente na notícia: não inventa; mostra a data de referência da notícia
        c['periodo'] = f'Noticiado em {date.today():%d/%m/%Y}' if tipo in COM_UNIDADE | {'votacao'} else ''
    if tipo in COM_UNIDADE:
        _str(unidade, 'unidade', 30)

    def item(x):
        if not isinstance(x, dict):
            raise CenaInvalida('item inválido')
        x['rotulo'] = _str(x.get('rotulo'), 'rotulo', 30)
        _palavras_no_texto(x['rotulo'], base, 'rotulo')
        _confere_numero(x.get('valor'), unidade, achados)

    def lista(chave, mini, maxi):
        v = dados.get(chave)
        if not isinstance(v, list) or not mini <= len(v) <= maxi:
            raise CenaInvalida(f'{chave}: esperado de {mini} a {maxi} itens')
        return v

    if tipo == 'numero':
        _confere_numero(dados.get('valor'), unidade, achados)
    elif tipo in ('linha', 'barras'):
        for x in lista('pontos', 2, 6):
            item(x)
    elif tipo == 'comparacao':
        for x in lista('itens', 2, 3):
            item(x)
    elif tipo == 'antes_depois':
        item(dados.get('antes'))
        item(dados.get('depois'))
    elif tipo == 'mapa':
        for l in lista('locais', 1, 4):
            nome = _str((l or {}).get('nome'), 'local', 30)
            _no_texto(nome, base, 'local')
            if not M.coordenada(nome):
                raise CenaInvalida(f'local sem coordenada: {nome}')
    elif tipo == 'timeline':
        for e in lista('eventos', 2, 5):
            e['data'] = _str((e or {}).get('data'), 'data', 25)
            e['rotulo'] = _str(e.get('rotulo'), 'rotulo', 80)
            _palavras_no_texto(e['data'], base, 'data')
            for v, _, _ in numeros(norm(e['rotulo'])):
                if v not in [a[0] for a in achados]:
                    raise CenaInvalida('número do evento não está na fonte')
    elif tipo == 'calendario':
        try:
            mes = int(dados.get('mes'))
            dia = int(dados['dia']) if dados.get('dia') else None
            ano = int(dados['ano']) if dados.get('ano') else None
        except (TypeError, ValueError):
            raise CenaInvalida('data inválida')
        if not 1 <= mes <= 12 or (dia and not 1 <= dia <= 31):
            raise CenaInvalida('data inválida')
        _data_no_texto(dia, mes, ano, base)
        dados.update(dia=dia, mes=mes, ano=ano)
    elif tipo == 'votacao':
        for chave in ('favor', 'contra', 'abstencoes'):
            if chave == 'abstencoes' and dados.get(chave) is None:
                continue
            v = _num(dados.get(chave))
            if v < 0 or v not in [a[0] for a in achados]:
                raise CenaInvalida(f'placar {v} não está na fonte')
        if dados.get('resultado'):
            _no_texto(dados['resultado'], base, 'resultado')
    elif tipo == 'citacao':
        frase = _str(dados.get('frase'), 'frase', 220).strip(' "“”\'.')
        _no_texto(frase, original, 'frase')          # citação literal: sempre da notícia
        dados['frase'] = frase
        _no_texto(_str(dados.get('autor'), 'autor', 60), base, 'autor')
        if dados.get('cargo') and norm(dados['cargo']) not in base:
            dados.pop('cargo')
    return c


def validar_plano(plano, noticia, roteiro, exigir_na_noticia=True):
    """Valida tudo; cena ruim é descartada (a foto continua no lugar dela)."""
    saida = {'gancho': '', 'cenas': []}
    if not isinstance(plano, dict):
        return saida
    gancho = plano.get('gancho')
    if isinstance(gancho, str) and 3 <= len(gancho.strip()) <= 60:
        fonte = norm(f"{noticia.get('titulo', '')} {noticia.get('resumo', '')} {roteiro}")
        nums = {a[0] for a in numeros(fonte)}
        if all(a[0] in nums for a in numeros(norm(gancho))):
            saida['gancho'] = gancho.strip()
    cenas = plano.get('cenas')
    for i, cena in enumerate(cenas if isinstance(cenas, list) else []):
        try:
            saida['cenas'].append(validar_cena(cena, noticia, roteiro, exigir_na_noticia))
        except Exception as e:
            print(f"  ↩️ Cena {i + 1} descartada ({e}) — mantendo foto")
    return saida


def cenas_automaticas(noticia, roteiro, existentes, exigir_na_noticia=True):
    """Garante o número na tela mesmo se o Gemini não planejar (só % e R$/US$)."""
    fonte = veiculo(noticia.get('link'))
    if not fonte:
        return []
    cobertas = [norm(c['texto_narrado']) for c in existentes if c['tipo'] != 'foto']
    novas = []
    for frase in re.split(r'(?<=[.!?])\s+', roteiro):
        f = norm(frase)
        if any(c in f or f in c for c in cobertas):
            continue
        m = re.search(r'(r\$|us\$)?\s*(\d{1,3}(?:\.\d{3})+|\d+)(,\d+)?'
                      r'(\s*(%|por cento)|\s*(mil|milhao|milhoes|bilhao|bilhoes|trilhao|trilhoes))?', f)
        if not m or not (m.group(1) or m.group(5)):
            continue
        valor = float(m.group(2).replace('.', '') + (m.group(3) or '').replace(',', '.'))
        escala = {'milhao': 'milhões', 'bilhao': 'bilhões', 'trilhao': 'trilhões'}.get(
            m.group(6), {'milhoes': 'milhões', 'bilhoes': 'bilhões', 'trilhoes': 'trilhões'}.get(
                m.group(6), m.group(6) or ''))
        unidade = '%' if m.group(5) else f"{m.group(1).upper()} {escala}".strip()
        contexto = frase.strip() if len(frase) <= 110 else frase[:107].rsplit(' ', 1)[0] + '…'
        try:
            novas.append(validar_cena({
                'tipo': 'numero', 'texto_narrado': frase.strip(), 'titulo': 'Em números',
                'dados': {'valor': int(valor) if valor.is_integer() else valor, 'contexto': contexto},
                'unidade': unidade, 'fonte': fonte, 'duracao_alvo': 4,
            }, noticia, roteiro, exigir_na_noticia))
        except CenaInvalida as e:
            print(f"  ↩️ Número não exibido ({e})")
    return novas
