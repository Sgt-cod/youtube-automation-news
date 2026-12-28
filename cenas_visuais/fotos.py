"""Foto dinâmica: zoom, pan, recorte, fundo desfocado, nome/cargo e manchete."""
import glob
import os
import unicodedata

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from . import estilo as E
from .estilo import CREDITOS

PAN_MAX = 40   # pixels por segundo na tela

MOVIMENTOS = ['zoom_in', 'pan_dir', 'zoom_out', 'pan_esq', 'punch', 'inteira', 'pan_cima']
EXTENSOES = ('.jpg', '.jpeg', '.png')


def normalizar(s):
    s = unicodedata.normalize('NFD', str(s).lower())
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn').replace(' ', '_')


def fotos_da_pasta(pasta):
    if not os.path.isdir(pasta):
        return []
    return sorted(os.path.join(pasta, f) for f in os.listdir(pasta) if f.lower().endswith(EXTENSOES))


def fotos_da_entidade(entidade, assets='assets'):
    """Somente leitura: procura a pasta em politicos/ e instituicoes/."""
    alvo = normalizar(entidade or '')
    if alvo:
        for base in ('politicos', 'instituicoes'):
            for p in glob.glob(f'{assets}/{base}/*'):
                if normalizar(os.path.basename(p)) == alvo:
                    return fotos_da_pasta(p)
    return []


def abrir(caminho, lay):
    """Abre corrigindo rotação EXIF e limitando o tamanho (memória)."""
    img = ImageOps.exif_transpose(Image.open(caminho))
    if img.mode in ('RGBA', 'LA', 'P'):
        img = img.convert('RGBA')
        base = Image.new('RGBA', img.size, E.MARINHO + (255,))
        img = Image.alpha_composite(base, img)
    img = img.convert('RGB')
    img.thumbnail((int(lay.W * 1.5), int(lay.H * 1.5)), Image.LANCZOS)   # poupa memória
    return img


def fundo_desfocado(img, lay, escuro=0.4):
    p = ImageOps.fit(img, (lay.W // 8, lay.H // 8))
    p = p.filter(ImageFilter.GaussianBlur(4))
    return ImageEnhance.Brightness(p).enhance(escuro).resize((lay.W, lay.H), Image.BILINEAR)


def _recorte(img, W, H, zoom, fx, fy):
    """Recorte com proporção W:H em coordenadas float (sem tremor)."""
    iw, ih = img.size
    escala = min(iw / W, ih / H) / zoom
    cw, ch = W * escala, H * escala
    x, y = (iw - cw) * fx, (ih - ch) * fy
    return img.resize((W, H), Image.BILINEAR, box=(x, y, x + cw, y + ch))


class Foto:
    def __init__(self, caminho, lay, movimento='zoom_in', dur=3.0,
                 destaque='', nome='', cargo='', gancho=''):
        self.lay, self.mov, self.dur = lay, movimento, max(dur, 0.1)
        self.credito = CREDITOS.get(caminho, '')
        self.img = abrir(caminho, lay)
        self.destaque, self.nome, self.cargo, self.gancho = destaque, nome, cargo, gancho
        self.fundo = None
        # Foto vertical em tela horizontal: mostra inteira, sem cortar o assunto
        if lay.formato == 'long' and self.img.height > self.img.width:
            self.mov = movimento = 'inteira'
        if movimento == 'inteira':
            self.fundo = fundo_desfocado(self.img, lay, 0.5)

    def _quadro_base(self, p):
        W, H = self.lay.W, self.lay.H
        fy = 0.3                                   # favorece rostos
        iw, ih = self.img.size
        if self.mov == 'inteira':
            fundo = self.fundo.copy()
            k = min(W / iw, (H * 0.66) / ih) * (0.94 + 0.06 * p)
            fg = self.img.resize((max(1, int(iw * k)), max(1, int(ih * k))), Image.BILINEAR)
            fundo.paste(fg, ((W - fg.width) // 2, int(H * 0.44) - fg.height // 2))
            return fundo
        z, fx = 1.06, 0.5
        if self.mov == 'zoom_in':
            z = 1.0 + 0.16 * p
        elif self.mov == 'zoom_out':
            z = 1.18 - 0.16 * p
        elif self.mov in ('pan_dir', 'pan_esq'):
            z = 1.12
            meio = self._curso(z, 0) * (p - 0.5)
            fx = 0.5 + meio if self.mov == 'pan_dir' else 0.5 - meio
        elif self.mov == 'pan_cima':
            z = 1.18
            fy = 0.4 - self._curso(z, 1) * (p - 0.5)
        elif self.mov == 'punch':
            z = 1.22 + 0.06 * E.suave(p * 4)
        return _recorte(self.img, W, H, z, fx, fy)

    def _curso(self, zoom, eixo):
        """Fração da sobra percorrida, limitada pela velocidade máxima na tela."""
        iw, ih = self.img.size
        W, H = self.lay.W, self.lay.H
        escala = min(iw / W, ih / H) / zoom
        sobra = ((iw - W * escala) if eixo == 0 else (ih - H * escala)) / escala
        return min(0.5, PAN_MAX * self.dur / max(sobra, 1))

    def quadro(self, t):
        lay = self.lay
        img = self._quadro_base(min(t / self.dur, 1.0))
        d = ImageDraw.Draw(img, 'RGBA')
        x0, _, x1, _ = lay.area
        y1 = lay.foto_y
        if self.gancho:
            y = lay.area[1] + lay.px(30)
            linhas, f = E.ajustar(d, self.gancho.upper(), lay.larg - 40, lay.px(92), 3)
            for i, l in enumerate(linhas):
                w = d.textlength(l, font=f)
                desloc = int((1 - E.suave((t - i * 0.08) / 0.25)) * 60)
                cor = E.VERMELHO if i == len(linhas) - 1 else E.MARINHO
                d.rectangle([lay.cx - w / 2 - 22 - desloc, y, lay.cx + w / 2 + 22 - desloc,
                             y + f.size * 1.25], fill=cor + (235,))
                d.text((lay.cx - desloc, y + f.size * 0.08), l, font=f, fill=E.BRANCO, anchor='ma')
                y += int(f.size * 1.34)
        elif self.destaque and t > 0.3:
            f = E.fonte(lay.px(70))
            linhas, f = E.ajustar(d, self.destaque.upper(), lay.larg - 40, lay.px(70), 1)
            w = d.textlength(linhas[0], font=f)
            p = E.suave((t - 0.3) / 0.3)
            # abaixo da legenda; com nome/cargo na tela, desloca para não sobrepor
            desvio = (150 if lay.formato == 'short' else -100) if self.nome else 0
            y = y1 - lay.px(90) + desvio
            d.rectangle([x0, y, x0 + (w + 44) * p, y + f.size * 1.3], fill=E.VERMELHO + (240,))
            if p > 0.9:
                d.text((x0 + 22, y + f.size * 0.1), linhas[0], font=f, fill=E.BRANCO)
        if self.nome and not self.gancho:
            y = y1 - lay.px(90)
            fn, fc = E.fonte(lay.px(48)), E.fonte(lay.px(34), 'Medium')
            w = max(d.textlength(self.nome, font=fn), d.textlength(self.cargo, font=fc)) + 50
            alt = lay.px(130 if self.cargo else 80)
            d.rectangle([x0, y, x0 + w, y + alt], fill=E.MARINHO + (230,))
            d.rectangle([x0, y, x0 + 10, y + alt], fill=E.VERMELHO)
            d.text((x0 + 28, y + 6), self.nome, font=fn, fill=E.BRANCO)
            if self.cargo:
                d.text((x0 + 28, y + lay.px(74)), self.cargo, font=fc, fill=E.CINZA)
        if self.credito:
            linhas, f = E.ajustar(d, self.credito, lay.larg, lay.px(28), 1, 'Medium', 20)
            topo = 215 if lay.formato == 'short' else 90
            d.text((x0, topo), linhas[0], font=f, fill=E.BRANCO, stroke_width=2, stroke_fill=(0, 0, 0))
        E.marca(img, lay)
        return img