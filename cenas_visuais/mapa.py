"""Mapa offline (Natural Earth, domínio público). Coordenadas vêm SÓ deste dicionário."""
import json
import math
import os

from PIL import ImageDraw

from . import estilo as E
from .fotos import normalizar

LUGARES = {  # (lat, lon)
    'brasilia': (-15.79, -47.88), 'sao_paulo': (-23.55, -46.63), 'rio_de_janeiro': (-22.91, -43.17),
    'belo_horizonte': (-19.92, -43.94), 'salvador': (-12.97, -38.50), 'fortaleza': (-3.73, -38.53),
    'recife': (-8.05, -34.88), 'porto_alegre': (-30.03, -51.23), 'curitiba': (-25.43, -49.27),
    'manaus': (-3.12, -60.02), 'belem': (-1.46, -48.49), 'goiania': (-16.69, -49.26),
    'sao_luis': (-2.53, -44.30), 'maceio': (-9.65, -35.73), 'natal': (-5.79, -35.21),
    'teresina': (-5.09, -42.80), 'joao_pessoa': (-7.12, -34.86), 'aracaju': (-10.91, -37.07),
    'cuiaba': (-15.60, -56.10), 'campo_grande': (-20.47, -54.62), 'florianopolis': (-27.60, -48.55),
    'vitoria': (-20.32, -40.34), 'porto_velho': (-8.76, -63.90), 'rio_branco': (-9.97, -67.81),
    'boa_vista': (2.82, -60.67), 'macapa': (0.03, -51.07), 'palmas': (-10.18, -48.33),
    'washington': (38.90, -77.04), 'nova_york': (40.71, -74.01), 'pequim': (39.90, 116.40),
    'moscou': (55.76, 37.62), 'kiev': (50.45, 30.52), 'teera': (35.69, 51.39),
    'jerusalem': (31.77, 35.21), 'tel_aviv': (32.08, 34.78), 'gaza': (31.50, 34.47),
    'paris': (48.85, 2.35), 'londres': (51.51, -0.13), 'bruxelas': (50.85, 4.35),
    'buenos_aires': (-34.60, -58.38), 'caracas': (10.48, -66.90), 'lisboa': (38.72, -9.14),
}

_GEO = None


def _geo():
    global _GEO
    if _GEO is None:
        with open(os.path.join(os.path.dirname(__file__), 'dados', 'mapa.json')) as f:
            _GEO = json.load(f)
    return _GEO


def coordenada(nome):
    return LUGARES.get(normalizar(nome))


def desenhar(img, lay, caixa, locais, p, rota):
    """locais = [(nome, lat, lon)]; p (0→1) dá zoom e revela rota/marcadores."""
    d = ImageDraw.Draw(img, 'RGBA')
    lats = [l[1] for l in locais]
    lons = [l[2] for l in locais]
    clat, clon = (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2
    no_brasil = all(-34 < a < 6 and -74 < o < -34 for a, o in zip(lats, lons))
    final = max(max(lons) - min(lons), max(lats) - min(lats)) * 1.8
    final = max(final, 24 if no_brasil else 40)
    inicial = max(final * 2.6, 80 if no_brasil else 200)
    k = E.suave(p)
    vao = inicial + (final - inicial) * k
    x0, y0, x1, y1 = caixa
    w, h = x1 - x0, y1 - y0
    esc = min(w, h) / vao

    def xy(lon, lat):
        return (w / 2 + (lon - clon) * esc, h / 2 - (lat - clat) * esc)

    from PIL import Image
    camada = Image.new('RGB', (w, h), (7, 20, 46))
    c = ImageDraw.Draw(camada)
    for anel in _geo()['paises']:
        c.polygon([xy(*q) for q in anel], fill=E.MARINHO_CLARO, outline=(96, 124, 178))
    if no_brasil:
        for anel in _geo()['estados_br']:
            c.polygon([xy(*q) for q in anel], fill=(48, 80, 140), outline=(150, 175, 220))
    pontos = [xy(o, a) for _, a, o in locais]
    if rota and len(pontos) > 1:
        total = len(pontos) - 1
        for i in range(total):
            f = min(max(p * total - i, 0), 1)
            if f > 0:
                (ax, ay), (bx, by) = pontos[i], pontos[i + 1]
                c.line([(ax, ay), (ax + (bx - ax) * f, ay + (by - ay) * f)],
                       fill=E.AMARELO, width=lay.px(10))
    for (nome, _, _), (x, y) in zip(locais, pontos):
        pulso = lay.px(20) + lay.px(28) * (0.5 + 0.5 * math.sin(p * math.pi * 6))
        c.ellipse([x - pulso, y - pulso, x + pulso, y + pulso], outline=E.VERMELHO, width=4)
        r = lay.px(18)
        c.ellipse([x - r, y - r, x + r, y + r], fill=E.VERMELHO, outline=E.BRANCO, width=4)
        if p > 0.45:
            f = E.fonte(lay.px(44))
            tw = c.textlength(nome, font=f)
            tx = min(max(x - tw / 2, 14), w - tw - 14)
            c.rectangle([tx - 12, y + r + 10, tx + tw + 12, y + r + 14 + f.size * 1.2], fill=E.MARINHO)
            c.text((tx, y + r + 12), nome, font=f, fill=E.BRANCO)
    img.paste(camada, (x0, y0))
    d.rectangle([x0, y0, x1 - 1, y1 - 1], outline=E.BRANCO, width=3)