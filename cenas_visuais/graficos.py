"""Cenas de dados. `p` vai de 0 a 1 e chega a 1 no instante em que o valor é falado."""
from PIL import ImageDraw

from . import estilo as E
from . import mapa as M
from .fotos import abrir, fundo_desfocado

MESES = ['JAN', 'FEV', 'MAR', 'ABR', 'MAI', 'JUN', 'JUL', 'AGO', 'SET', 'OUT', 'NOV', 'DEZ']


def formatar(v, casas=None):
    if casas is None:
        casas = 0 if float(v).is_integer() else len(f'{v:.2f}'.rstrip('0').split('.')[1])
    return f'{v:,.{casas}f}'.replace(',', '§').replace('.', ',').replace('§', '.')


def casas_de(v):
    return 0 if float(v).is_integer() else len(f'{v:.2f}'.rstrip('0').split('.')[1])


def com_unidade(v, unidade, casas):
    u = unidade.strip()
    n = formatar(v, casas)
    if u == '%':
        return f'{n}%', ''
    for moeda in ('R$', 'US$', '€'):
        if u.startswith(moeda):
            resto = u[len(moeda):].strip()
            if abs(v) < 2:
                resto = resto.replace('lhões', 'lhão')
            return f'{moeda} {n}', resto
    return n, u


def _numero(img, d, lay, c, p, y):
    v = c['dados']['valor']
    casas = casas_de(v)
    grande, resto = com_unidade(v * E.suave(p), c['unidade'], casas)
    final, _ = com_unidade(v, c['unidade'], casas)
    teto = lay.px(190 if c['dados'].get('contexto') else 260)
    _, f = E.ajustar(d, final, lay.larg - 40, teto, 1)
    sobra = lay.px(170) if c['dados'].get('contexto') else 0
    cy = y + (lay.area[3] - sobra - y) // 2 - int(f.size * 0.75)
    d.text((lay.cx, cy), grande, font=f, fill=E.BRANCO, anchor='ma')
    cy += int(f.size * 1.25)
    d.rectangle([lay.cx - lay.px(200) * E.suave(p), cy, lay.cx + lay.px(200) * E.suave(p),
                 cy + 12], fill=E.VERMELHO)
    if resto:
        cy = E.texto_centro(d, lay.cx, cy + 36, resto, lay.larg, lay.px(60), E.CINZA)
    if c['dados'].get('contexto'):
        E.texto_centro(d, lay.cx, cy + 36, c['dados']['contexto'], lay.larg, lay.px(48),
                       E.BRANCO, 3, 'SemiBold')


def _linha(img, d, lay, c, p, y):
    pts = c['dados']['pontos']
    vals = [q['valor'] for q in pts]
    casas = max(casas_de(v) for v in vals)
    x0, x1 = lay.area[0] + lay.px(70), lay.area[2] - lay.px(70)
    y0, y1 = y + lay.px(90), lay.area[3] - lay.px(70)
    lo, hi = min(vals), max(vals)
    folga = (hi - lo) * 0.2 or abs(hi) * 0.2 or 1
    lo, hi = lo - folga, hi + folga
    xy = [(x0 + (x1 - x0) * i / (len(vals) - 1), y1 - (y1 - y0) * (v - lo) / (hi - lo))
          for i, v in enumerate(vals)]
    for i in range(4):
        gy = y0 + (y1 - y0) * i / 3
        d.line([(x0, gy), (x1, gy)], fill=(255, 255, 255, 45), width=2)
    alcance = p * (len(xy) - 1)
    traco = [xy[0]]
    for i in range(1, len(xy)):
        f = min(max(alcance - (i - 1), 0), 1)
        if f <= 0:
            break
        (ax, ay), (bx, by) = xy[i - 1], xy[i]
        traco.append((ax + (bx - ax) * f, ay + (by - ay) * f))
    if len(traco) > 1:
        d.line(traco, fill=E.VERMELHO, width=lay.px(14), joint='curve')
    for i, ((x, py), q) in enumerate(zip(xy, pts)):
        d.text((x, y1 + 20), q['rotulo'], font=E.fonte(lay.px(34), 'Medium'), fill=E.CINZA, anchor='ma')
        if alcance >= i - 0.01:
            r = lay.px(14)
            d.ellipse([x - r, py - r, x + r, py + r], fill=E.BRANCO)
            ultimo = i == len(pts) - 1
            txt = ' '.join(filter(None, com_unidade(q['valor'], c['unidade'], casas) if ultimo
                                  else (formatar(q['valor'], casas),)))
            f = E.fonte(lay.px(56 if ultimo else 36))
            tw = d.textlength(txt, font=f)
            tx = min(max(x - tw / 2, lay.area[0]), lay.area[2] - tw)
            d.text((tx, py - f.size * 1.6), txt, font=f, fill=E.AMARELO if ultimo else E.BRANCO)


def _barras(img, d, lay, c, p, y):
    pts = c['dados']['pontos']
    vals = [q['valor'] for q in pts]
    casas = max(casas_de(v) for v in vals)
    maximo = max(abs(v) for v in vals) or 1
    n = len(pts)
    passo = min((lay.area[3] - y) // n, lay.px(190))
    for i, q in enumerate(pts):
        k = E.suave(p * 1.4 - 0.4 * i / max(n - 1, 1))
        py = y + i * passo
        d.text((lay.area[0], py), q['rotulo'], font=E.fonte(int(passo * 0.22), 'SemiBold'), fill=E.CINZA)
        by = py + int(passo * 0.34)
        txt = ' '.join(filter(None, com_unidade(q['valor'] * k, c['unidade'], casas)))
        f = E.fonte(int(passo * 0.28))
        util = lay.larg - d.textlength(
            ' '.join(filter(None, com_unidade(q['valor'], c['unidade'], casas))), font=f) - 30
        w = max(6, util * abs(q['valor']) / maximo * k)
        d.rectangle([lay.area[0], by, lay.area[0] + w, by + passo * 0.4],
                    fill=E.VERMELHO if i == n - 1 else E.MARINHO_CLARO, outline=E.BRANCO)
        d.text((lay.area[0] + w + 20, by), txt, font=f, fill=E.BRANCO)


def _cartao(d, lay, caixa, rotulo, valor, unidade, casas, cor):
    x0, y0, x1, y1 = caixa
    d.rounded_rectangle(caixa, 24, fill=cor + (245,))
    if y1 - y0 < 260:                      # cartão baixo: rótulo à esquerda, valor à direita
        meio = x0 + int((x1 - x0) * 0.44)
        linhas, f = E.ajustar(d, rotulo, meio - x0 - 40, lay.px(46), 2, 'SemiBold', 24)
        for i, l in enumerate(linhas):
            d.text((x0 + 28, (y0 + y1) / 2 + (i - (len(linhas) - 1) / 2) * f.size * 1.2), l,
                   font=f, fill=E.BRANCO, anchor='lm')
        texto = ' '.join(filter(None, com_unidade(valor, unidade, casas)))
        _, f = E.ajustar(d, texto, x1 - meio - 30, min(lay.px(90), int((y1 - y0) * 0.6)), 1)
        d.text((x1 - 28, (y0 + y1) / 2), texto, font=f, fill=E.BRANCO, anchor='rm')
        return
    cx = (x0 + x1) // 2
    E.texto_centro(d, cx, y0 + (y1 - y0) * 0.08, rotulo, x1 - x0 - 30, lay.px(48), E.BRANCO, 2, 'SemiBold')
    grande, resto = com_unidade(valor, unidade, casas)
    y = E.texto_centro(d, cx, y0 + (y1 - y0) * 0.45, grande, x1 - x0 - 30, lay.px(110), max_linhas=1)
    if resto:
        E.texto_centro(d, cx, y, resto, x1 - x0 - 30, lay.px(38), E.BRANCO, 2, 'Medium')


def _caixas(lay, y, n):
    """Empilhadas no vertical, lado a lado no horizontal."""
    x0, _, x1, y1 = lay.area
    g = lay.px(36)
    if lay.formato == 'short':
        h = (y1 - y - g * (n - 1)) // n
        return [(x0, y + i * (h + g), x1, y + i * (h + g) + h) for i in range(n)]
    w = (x1 - x0 - g * (n - 1)) // n
    return [(x0 + i * (w + g), y, x0 + i * (w + g) + w, y1) for i in range(n)]


def _antes_depois(img, d, lay, c, p, y):
    a, b = c['dados']['antes'], c['dados']['depois']
    casas = max(casas_de(a['valor']), casas_de(b['valor']))
    cx = _caixas(lay, y, 2)
    _cartao(d, lay, cx[0], 'ANTES · ' + a['rotulo'], a['valor'], c['unidade'], casas, E.MARINHO_CLARO)
    if p > 0.3:
        k = E.suave((p - 0.3) / 0.7)
        _cartao(d, lay, cx[1], 'DEPOIS · ' + b['rotulo'], a['valor'] + (b['valor'] - a['valor']) * k,
                c['unidade'], casas, E.VERMELHO)


def _comparacao(img, d, lay, c, p, y):
    itens = c['dados']['itens'][:3]
    casas = max(casas_de(i['valor']) for i in itens)
    for i, (caixa, item) in enumerate(zip(_caixas(lay, y, len(itens)), itens)):
        k = E.suave(p * 1.5 - i * 0.35)
        if k > 0:
            _cartao(d, lay, caixa, item['rotulo'], item['valor'] * k, c['unidade'], casas,
                    E.VERMELHO if i == 1 else E.MARINHO_CLARO)


def _mapa(img, d, lay, c, p, y):
    locais = [(l['nome'], *M.coordenada(l['nome'])) for l in c['dados']['locais']]
    M.desenhar(img, lay, (lay.area[0], int(y), lay.area[2], lay.area[3]), locais, p,
               bool(c['dados'].get('rota')))


def _timeline(img, d, lay, c, p, y):
    ev = c['dados']['eventos']
    passo = min((lay.area[3] - y) // len(ev), lay.px(220))
    x = lay.area[0] + lay.px(30)
    d.line([(x, y + 20), (x, y + 20 + passo * (len(ev) - 1) * p)], fill=E.VERMELHO, width=10)
    for i, e in enumerate(ev):
        if p < i / max(len(ev) - 1, 1) - 0.01:
            continue
        py = y + i * passo
        d.ellipse([x - 18, py + 4, x + 18, py + 40], fill=E.VERMELHO, outline=E.BRANCO, width=4)
        d.text((x + 50, py - 4), e['data'], font=E.fonte(int(passo * 0.24)), fill=E.AMARELO)
        linhas, f = E.ajustar(d, e['rotulo'], lay.larg - 90, int(passo * 0.22), 2, 'SemiBold', 24)
        for j, l in enumerate(linhas):
            d.text((x + 50, py + passo * 0.28 + j * f.size * 1.15), l, font=f, fill=E.BRANCO)


def _calendario(img, d, lay, c, p, y):
    dd = c['dados']
    lado = min(lay.larg, lay.area[3] - y, lay.px(720))
    k = E.suave(p)
    w = int(lado * (0.8 + 0.2 * k))
    x0, y0 = lay.cx - w // 2, int(y + (lay.area[3] - y - w) // 2)
    d.rounded_rectangle([x0, y0, x0 + w, y0 + w], 36, fill=E.BRANCO)
    d.rounded_rectangle([x0, y0, x0 + w, y0 + w // 4], 36, fill=E.VERMELHO)
    d.rectangle([x0, y0 + w // 6, x0 + w, y0 + w // 4], fill=E.VERMELHO)
    topo = ' '.join(filter(None, [MESES[dd['mes'] - 1], str(dd.get('ano') or '')]))
    d.text((lay.cx, y0 + w // 8), topo, font=E.fonte(w // 9), fill=E.BRANCO, anchor='mm')
    meio = str(dd['dia']) if dd.get('dia') else MESES[dd['mes'] - 1]
    d.text((lay.cx, y0 + int(w * 0.62)), meio, font=E.fonte(int(w * 0.4)), fill=E.MARINHO, anchor='mm')
    if p > 0.6:
        r = int(w * 0.31 * E.suave((p - 0.6) / 0.4))
        cy = y0 + int(w * 0.62)
        d.ellipse([lay.cx - r, cy - r, lay.cx + r, cy + r], outline=E.VERMELHO, width=14)


def _votacao(img, d, lay, c, p, y):
    dd = c['dados']
    linhas = [('A FAVOR', dd['favor'], (32, 150, 90)), ('CONTRA', dd['contra'], E.VERMELHO)]
    if dd.get('abstencoes') is not None:
        linhas.append(('ABSTENÇÕES', dd['abstencoes'], E.MARINHO_CLARO))
    k = E.suave(p)
    reserva = lay.px(110)                                   # espaço do resultado
    caixas = _caixas(lay, y, len(linhas))
    if lay.formato == 'short':
        g = lay.px(36)
        h = min((lay.area[3] - reserva - y - g * (len(linhas) - 1)) // len(linhas), lay.px(330))
        caixas = [(lay.area[0], y + i * (h + g), lay.area[2], y + i * (h + g) + h)
                  for i in range(len(linhas))]
    else:
        caixas = [(a, b, c_, d_ - reserva) for a, b, c_, d_ in caixas]
    for caixa, (rot, v, cor) in zip(caixas, linhas):
        x0, y0, x1, y1 = caixa
        d.rounded_rectangle([x0, y0, x1, y1], 24, fill=cor + (240,))
        if y1 - y0 < 220:                  # três linhas no Short: rótulo ao lado do número
            d.text((x0 + 30, (y0 + y1) / 2), rot, font=E.fonte(lay.px(46)), fill=E.BRANCO, anchor='lm')
            d.text((x1 - 30, (y0 + y1) / 2), str(int(round(v * k))),
                   font=E.fonte(min(lay.px(100), int((y1 - y0) * 0.65))), fill=E.BRANCO, anchor='rm')
            continue
        E.texto_centro(d, (x0 + x1) // 2, y0 + 16, rot, x1 - x0 - 20, lay.px(46), max_linhas=1)
        d.text(((x0 + x1) // 2, y0 + (y1 - y0) * 0.62), str(int(round(v * k))),
               font=E.fonte(min(lay.px(170), int((y1 - y0) * 0.6))), fill=E.BRANCO, anchor='mm')
    if dd.get('resultado') and p >= 1:
        E.texto_centro(d, lay.cx, lay.area[3] - lay.px(80), dd['resultado'].upper(), lay.larg,
                       lay.px(62), E.AMARELO, 1)


def _citacao(img, d, lay, c, p, y):
    dd = c['dados']
    x0, _, x1, y1 = lay.area
    d.rounded_rectangle([x0, y, x1, y1], 24, fill=(248, 248, 244))
    d.rectangle([x0, y, x0 + 16, y1], fill=E.VERMELHO)
    linhas, f = E.ajustar(d, f'“{dd["frase"]}”', x1 - x0 - 100, lay.px(68), 7, 'SemiBold', 32)
    py = y + lay.px(60)
    marcadas = p * len(linhas)
    for i, l in enumerate(linhas):
        k = min(max(marcadas - i, 0), 1)
        if k > 0:
            d.rectangle([x0 + 50, py + f.size * 0.12, x0 + 50 + d.textlength(l, font=f) * k,
                         py + f.size * 1.18], fill=(255, 224, 120))
        d.text((x0 + 50, py), l, font=f, fill=E.MARINHO)
        py += int(f.size * 1.35)
    autor = ' — '.join(filter(None, [dd['autor'], dd.get('cargo')]))
    linhas, f = E.ajustar(d, autor, x1 - x0 - 100, lay.px(40), 2, 'Medium', 26)
    for i, l in enumerate(linhas):
        d.text((x0 + 50, y1 - lay.px(110) + i * f.size * 1.2), l, font=f, fill=(90, 90, 100))


RENDERIZADORES = {
    'numero': _numero, 'linha': _linha, 'barras': _barras, 'antes_depois': _antes_depois,
    'comparacao': _comparacao, 'mapa': _mapa, 'timeline': _timeline, 'calendario': _calendario,
    'votacao': _votacao, 'citacao': _citacao,
}


class CenaDados:
    def __init__(self, cena, lay, pico, foto_fundo=None):
        self.c, self.lay, self.pico = cena, lay, max(pico, 0.6)
        if foto_fundo:
            self.fundo = fundo_desfocado(abrir(foto_fundo, lay), lay, 0.22)
        else:
            from PIL import Image
            self.fundo = Image.new('RGB', (lay.W, lay.H), E.MARINHO)
        from PIL import Image
        self.fundo = Image.blend(self.fundo, Image.new('RGB', self.fundo.size, E.MARINHO), 0.55)

    def quadro(self, t):
        lay, c = self.lay, self.c
        img = self.fundo.copy()
        d = ImageDraw.Draw(img, 'RGBA')
        y = E.texto_centro(d, lay.cx, lay.area[1], c['titulo'].upper(), lay.larg, lay.px(68))
        d.rectangle([lay.cx - 70, y + 8, lay.cx + 70, y + 18], fill=E.VERMELHO)
        y += lay.px(46)
        if c.get('status') == 'alegado':
            f = E.fonte(lay.px(34))
            w = d.textlength('ALEGAÇÃO · NÃO CONFIRMADO', font=f)
            d.rounded_rectangle([lay.cx - w / 2 - 18, y, lay.cx + w / 2 + 18, y + f.size * 1.5], 10,
                                fill=E.AMARELO)
            d.text((lay.cx, y + f.size * 0.18), 'ALEGAÇÃO · NÃO CONFIRMADO', font=f,
                   fill=E.MARINHO, anchor='ma')
            y += int(f.size * 2.1)
        if c.get('periodo'):
            y = E.texto_centro(d, lay.cx, y, c['periodo'], lay.larg, lay.px(40), E.CINZA, 1, 'Medium')
        y += lay.px(20)
        RENDERIZADORES[c['tipo']](img, d, lay, c, min(t / self.pico, 1.0), int(y))
        d = ImageDraw.Draw(img, 'RGBA')
        E.texto_centro(d, lay.cx, lay.rodape_y, f'Fonte: {c["fonte"]}', lay.larg, lay.px(32),
                       E.CINZA, 1, 'Medium')
        E.marca(img, lay)
        return img