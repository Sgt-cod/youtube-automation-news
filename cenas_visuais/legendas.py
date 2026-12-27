"""Legendas em blocos curtos, palavra falada em amarelo."""
from PIL import ImageDraw

from . import estilo as E


def agrupar(palavras, maximo=24):
    blocos, atual = [], []
    for p in palavras:
        if atual and len(' '.join(x[0] for x in atual + [p])) > maximo:
            blocos.append(atual)
            atual = []
        atual.append(p)
        if p[0].endswith(('.', '!', '?')):
            blocos.append(atual)
            atual = []
    if atual:
        blocos.append(atual)
    return blocos


def desenhar(img, lay, blocos, t):
    bloco = next((b for b in blocos if b[0][1] <= t < b[-1][2]), None)
    if not bloco:
        return
    d = ImageDraw.Draw(img, 'RGBA')
    tam = lay.px(58)
    largura = lay.larg if lay.formato == 'short' else 1400
    while tam > 30 and d.textlength(' '.join(p[0] for p in bloco), font=E.fonte(tam)) > largura:
        tam -= 3
    f = E.fonte(tam)
    total = d.textlength(' '.join(p[0] for p in bloco), font=f)
    x, y = lay.cx - total / 2, lay.legenda_y
    d.rounded_rectangle([x - 20, y - 6, x + total + 20, y + f.size * 1.35], 14, fill=(0, 0, 0, 160))
    for palavra, ini, fim in bloco:
        d.text((x, y), palavra, font=f, fill=E.AMARELO if ini <= t < fim else E.BRANCO)
        x += d.textlength(palavra + ' ', font=f)