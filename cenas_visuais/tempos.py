"""Tempo de cada palavra: timestamps do Edge TTS quando existem, senão estimativa."""
import json
import os
import re

from .validacao import norm


def sidecar(audio):
    return audio + '.words.json'


def _peso(p):
    """Duração relativa falada: números e siglas demoram mais que o texto sugere."""
    digitos = sum(c.isdigit() for c in p)
    peso = len(re.sub(r'[^\wÀ-ÿ]', '', p)) + digitos * 4 + 2
    if '%' in p:
        peso += 8
    if p.endswith(('.', '!', '?', ':')):
        peso += 6
    elif p.endswith((',', ';')):
        peso += 3
    return peso


def estimar(roteiro, duracao):
    palavras = roteiro.split()
    total = sum(_peso(p) for p in palavras) or 1
    t, saida = 0.0, []
    for p in palavras:
        d = duracao * _peso(p) / total
        saida.append((p, t, t + d))
        t += d
    return saida


def palavras_com_tempo(roteiro, duracao, audio=None):
    base = estimar(roteiro, duracao)
    try:
        if audio and os.path.exists(sidecar(audio)):
            with open(sidecar(audio), encoding='utf-8') as f:
                reais = json.load(f)
            # Alinha em ordem; palavras sem par mantêm a estimativa
            j, saida, casadas = 0, [], 0
            for p, ini, fim in base:
                alvo = re.sub(r'\W', '', norm(p))
                for k in range(j, min(j + 6, len(reais))):
                    if re.sub(r'\W', '', norm(reais[k][0])) == alvo:
                        ini, fim, j, casadas = reais[k][1], reais[k][2], k + 1, casadas + 1
                        break
                saida.append((p, ini, fim))
            if casadas >= len(base) * 0.5:
                return saida
    except Exception as e:
        print(f"⚠️ Timestamps ignorados ({e})")
    return base


def localizar(palavras, trecho):
    """(indice_inicial, indice_final) do trecho na narração, ou None."""
    limpa = lambda s: re.sub(r'\W', '', norm(s))
    toks = [limpa(p[0]) for p in palavras]
    alvo = [t for t in (limpa(x) for x in trecho.split()) if t]
    idx = [i for i, t in enumerate(toks) if t]
    so = [toks[i] for i in idx]
    for i in range(len(so) - len(alvo) + 1):
        if alvo and so[i:i + len(alvo)] == alvo:
            return idx[i], idx[i + len(alvo) - 1]
    return None


def instante_do_dado(palavras, faixa, cena):
    """Momento em que o valor/lugar é falado (ou 60% do trecho)."""
    i0, i1 = faixa
    d = cena['dados']
    alvos = []
    if 'valor' in d:
        alvos.append(d['valor'])
    for chave in ('pontos', 'itens'):
        if d.get(chave):
            alvos.append(d[chave][-1]['valor'])
    for chave in ('depois',):
        if d.get(chave):
            alvos.append(d[chave]['valor'])
    for chave in ('favor', 'contra', 'dia'):
        if d.get(chave) is not None:
            alvos.append(d[chave])
    textos = [f'{a:g}'.replace('.', ',') for a in alvos]
    textos += [norm(l['nome']).split()[-1] for l in d.get('locais', [])]
    achado = None
    for i in range(i0, i1 + 1):
        t = norm(palavras[i][0]).strip('.,;:!?()%')
        if any(t == x or t.replace('.', '') == x for x in textos):
            achado = i                       # o último valor citado é o clímax
    if achado is not None:
        return palavras[achado][2]
    return palavras[i0][1] + 0.6 * (palavras[i1][2] - palavras[i0][1])