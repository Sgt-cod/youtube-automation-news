"""Identidade visual, áreas seguras e utilitários de desenho."""
import os
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

VERMELHO = (214, 20, 58)
MARINHO = (12, 30, 66)
MARINHO_CLARO = (34, 60, 112)
BRANCO = (255, 255, 255)
CINZA = (176, 190, 214)
AMARELO = (255, 204, 40)
CREDITOS = {}      # caminho de foto da web -> crédito exibido na tela

_FONTES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'fonts')


class Layout:
    """area = (x0, y0, x1, y1) livre de UI do YouTube, legendas e card do longo."""

    def __init__(self, formato):
        self.formato = formato
        if formato == 'short':
            self.W, self.H, self.fps = 1080, 1920, 30
            self.area = (80, 250, 930, 1050)
            self.rodape_y = 1070
            self.legenda_y = 1150     # pouco abaixo do centro
            self.foto_y = 1420        # nome/destaque ficam sob a legenda
            self.u = 1.0
        else:
            self.W, self.H, self.fps = 1920, 1080, 24
            self.area = (160, 90, 1760, 680)
            self.rodape_y = 695
            self.legenda_y = 752      # acima do card (que começa em ~y=840)
            self.foto_y = 680
            self.u = 0.82

    def px(self, v):
        return int(round(v * self.u))

    @property
    def cx(self):
        return (self.area[0] + self.area[2]) // 2

    @property
    def larg(self):
        return self.area[2] - self.area[0]

    @property
    def alt(self):
        return self.area[3] - self.area[1]


@lru_cache(maxsize=256)
def fonte(tam, peso='Bold'):
    for caminho in (os.path.join(_FONTES, f'Poppins-{peso}.ttf'),
                    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'):
        if os.path.exists(caminho):
            return ImageFont.truetype(caminho, max(10, int(tam)))
    return ImageFont.load_default()


def quebrar(d, texto, f, largura):
    linhas, atual = [], ''
    for p in str(texto).split():
        teste = f'{atual} {p}'.strip()
        if atual and d.textlength(teste, font=f) > largura:
            linhas.append(atual)
            atual = p
        else:
            atual = teste
    if atual:
        linhas.append(atual)
    return linhas


def ajustar(d, texto, largura, tam, max_linhas=2, peso='Bold', minimo=30):
    """Maior fonte em que o texto cabe em max_linhas."""
    while True:
        f = fonte(tam, peso)
        linhas = quebrar(d, texto, f, largura)
        cabe = len(linhas) <= max_linhas and all(d.textlength(l, font=f) <= largura for l in linhas)
        if cabe or tam <= minimo:
            break
        tam -= 4
    linhas = linhas[:max_linhas]
    if not cabe:
        for i, l in enumerate(linhas):
            while len(l) > 2 and d.textlength(l + '…', font=f) > largura:
                l = l[:-1]
            if l != linhas[i]:
                linhas[i] = l + '…'
    return linhas, f


def texto_centro(d, cx, y, texto, largura, tam, cor=BRANCO, max_linhas=2, peso='Bold', contorno=0):
    """Desenha centralizado a partir do topo y; devolve o y seguinte."""
    linhas, f = ajustar(d, texto, largura, tam, max_linhas, peso)
    passo = int(f.size * 1.18)
    for l in linhas:
        d.text((cx, y), l, font=f, fill=cor, anchor='ma',
               stroke_width=contorno, stroke_fill=(0, 0, 0))
        y += passo
    return y


def marca(img, lay):
    """Logo discreta no topo."""
    d = ImageDraw.Draw(img, 'RGBA')
    f = fonte(lay.px(34))
    x = lay.area[0]
    y = 150 if lay.formato == 'short' else 34
    w = d.textlength('CANAL 55', font=f)
    d.rounded_rectangle([x, y, x + w + 32, y + f.size + 20], 8, fill=VERMELHO + (215,))
    d.text((x + 16, y + 8), 'CANAL 55', font=f, fill=BRANCO)


def suave(p):
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 3