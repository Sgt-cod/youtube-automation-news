"""Monta a linha do tempo (fotos da curadoria + cenas de dados) e devolve um clip MoviePy."""
import math
import os
import random
import subprocess

import numpy as np

from . import estilo as E
from . import fotos as F
from . import legendas, tempos
from .graficos import CenaDados

GANCHO = 2.0


def _janelas_dados(plano, palavras, duracao, protegidos, cfg):
    candidatas = []
    for cena in plano['cenas']:
        if cena['tipo'] == 'foto':
            continue
        faixa = tempos.localizar(palavras, cena['texto_narrado'])
        if not faixa:
            continue
        pico = tempos.instante_do_dado(palavras, faixa, cena)
        alvo = min(cena['duracao_alvo'], 5.0)
        ini = max(GANCHO, pico - alvo * 0.6)
        fim = min(duracao, max(pico + 1.3, ini + alvo))
        ini = max(GANCHO, min(ini, fim - 2.5))
        candidatas.append((ini, fim, max(pico - ini, 0.6), cena))
    aceitas = []
    folga = 0.0 if cfg['permitir_dados_seguidos'] else 2.0
    for ini, fim, pico, cena in sorted(candidatas, key=lambda x: x[0]):
        if aceitas and ini < aceitas[-1][1] + folga:
            instante = ini + pico                 # mantém o clímax no mesmo instante da fala
            ini = aceitas[-1][1] + folga
            pico = max(instante - ini, 0.6)
        if fim - ini < 2.0 or any(ini < b and fim > a for a, b in protegidos):
            continue
        anterior = aceitas[-1][3]['tipo'] if aceitas else None
        if cena['tipo'] == anterior and ini - aceitas[-1][1] < 4.0:
            continue
        aceitas.append((ini, fim, min(pico, fim - ini - 0.5), cena))
    return aceitas


def montar_timeline(itens, plano, palavras, duracao, cfg):
    """
    itens: [{'midia': (caminho, tipo), 'inicio', 'duracao', 'customizado'?}] (formato atual).
    Devolve planos contíguos: dicts com 'ini', 'fim', 'tipo' em foto|video|dados.
    """
    faixas = []
    for it in itens:
        ini = it.get('inicio', 0.0)
        faixas.append((ini, ini + it['duracao'], it))
    faixas.sort(key=lambda x: x[0])
    if not faixas:
        raise ValueError('sem mídias para montar')

    def item_em(t):
        atual = faixas[0][2]
        for ini, _, it in faixas:
            if ini <= t + 1e-6:
                atual = it
        return atual

    # Foto enviada por você nunca é coberta. Vídeo enviado recebe cenas de dados
    # intercaladas, a menos que dados_sobre_video_enviado seja false.
    protegidos = [(a, b) for a, b, it in faixas
                  if (it.get('customizado') and it['midia'][1] != 'video_local')
                  or (it['midia'][1] == 'video_local' and not cfg['dados_sobre_video_enviado'])]
    dados = _janelas_dados(plano, palavras, duracao, protegidos, cfg)

    cortes = {0.0, duracao}
    cortes |= {a for a, _, _ in faixas if 0 < a < duracao}
    for ini, fim, _, _ in dados:
        cortes |= {ini, fim}
        cortes -= {c for c in cortes if ini < c < fim}
    cortes = sorted(cortes)
    # funde pedaços curtos demais (sem engolir bordas de cenas de dados)
    fixos = {0.0, duracao} | {x for d in dados for x in d[:2]}
    for c in list(cortes):
        if c not in fixos:
            i = cortes.index(c)
            if c - cortes[i - 1] < 1.2 or cortes[i + 1] - c < 1.2:
                cortes.remove(c)

    planos = []
    for a, b in zip(cortes, cortes[1:]):
        if b - a < 0.05:
            continue
        cena = next((d for d in dados if abs(d[0] - a) < 1e-6), None)
        item = item_em(a + min(0.3, (b - a) / 2))
        if cena:
            planos.append({'ini': a, 'fim': b, 'tipo': 'dados', 'cena': cena[3], 'pico': cena[2],
                           'item': item})
        elif item['midia'][1] == 'video_local':
            planos.append({'ini': a, 'fim': b, 'tipo': 'video', 'item': item})
        else:
            n = max(1, math.ceil((b - a) / 3.6))
            passo = (b - a) / n
            for k in range(n):
                planos.append({'ini': a + k * passo, 'fim': a + (k + 1) * passo, 'tipo': 'foto',
                               'item': item, 'sub': k})
    return planos


def _cena_foto_info(plano, palavras, ini, fim):
    """Cena 'foto' do plano cujo trecho se sobrepõe a este intervalo."""
    for c in plano['cenas']:
        if c['tipo'] == 'foto':
            f = tempos.localizar(palavras, c['texto_narrado'])
            if f and palavras[f[0]][1] < fim and palavras[f[1]][2] > ini:
                return c
    return None


def _escolher_foto(item, info, usadas, assets):
    """Foto ainda não vista no vídeo; None se a pasta esgotou."""
    caminho = item['midia'][0]
    if caminho not in usadas:
        return caminho
    if item.get('customizado'):
        return None
    for pool in (F.fotos_da_entidade(info.get('entidade'), assets),
                 F.fotos_da_pasta(os.path.dirname(caminho))):
        novas = [o for o in pool if o not in usadas]
        if novas:
            return random.choice(novas)
    return None


def _construir(planos, plano, palavras, lay, assets, usadas=None):
    """Cria o renderizador de cada plano; qualquer falha cai para a foto atual."""
    usadas = [] if usadas is None else usadas      # ordem de exibição no vídeo inteiro
    ultimo_mov = None
    nomeados, destacadas = set(), set()
    saida = []
    for p in planos:
        caminho, tipo = p['item']['midia']
        p['quadro'] = None
        p['reserva'] = caminho if tipo != 'video_local' else None
        if p['tipo'] == 'dados':
            try:
                cena = CenaDados(p['cena'], lay, p['pico'], p['reserva'])
                cena.quadro(0)               # ensaio: falha aqui não derruba o vídeo
                cena.quadro(p['fim'] - p['ini'])
                p['quadro'] = cena.quadro
                saida.append(p)
                continue
            except Exception as e:
                print(f"  ↩️ Cena {p['cena']['tipo']} falhou ({e}) — usando foto")
                p['tipo'] = 'video' if tipo == 'video_local' else 'foto'
        if p['tipo'] == 'video':
            saida.append(p)
            continue
        info = _cena_foto_info(plano, palavras, p['ini'], p['fim']) or {'dados': {}}
        foto = _escolher_foto(p['item'], info, usadas, assets)
        if foto is None:
            ant = saida[-1] if saida else None
            # Sem foto nova: prolonga a anterior em vez de repeti-la em seguida
            if ant and ant['tipo'] == 'foto' and p['fim'] - ant['ini'] <= 8.0:
                ant['fim'] = p['fim']
                ant['obj'].dur = ant['fim'] - ant['ini']
                continue
            vistas = [u for u in usadas if os.path.dirname(u) == os.path.dirname(caminho)]
            ultima = usadas[-1] if usadas else None
            opcoes = [u for u in dict.fromkeys(vistas) if u != ultima]
            foto = opcoes[0] if opcoes and not p['item'].get('customizado') else caminho
        mov = random.choice([m for m in F.MOVIMENTOS if m != ultimo_mov])
        if not saida:
            mov = 'punch'
        ultimo_mov = mov
        dd = info['dados']
        nome = dd.get('nome', '') if dd.get('nome') not in nomeados else ''
        nomeados.add(nome)
        destaque = dd.get('destaque', '')
        destaque = '' if destaque in destacadas else str(destaque)[:30]
        destacadas.add(destaque)
        kw = dict(destaque=destaque, nome=str(nome)[:40],
                  cargo=str(dd.get('cargo', ''))[:50] if nome else '',
                  gancho=plano.get('gancho', '') if not saida else '')
        for tentativa in (foto, caminho):
            try:
                cena = F.Foto(tentativa, lay, mov, p['fim'] - p['ini'], **kw)
                cena.quadro(0)
                p['obj'], p['quadro'] = cena, cena.quadro
                usadas.append(tentativa)
                break
            except Exception as e:
                print(f"  ⚠️ Foto ignorada ({os.path.basename(str(tentativa))}: {e})")
        saida.append(p)
    planos[:] = saida
    return planos


def criar_clip(itens, plano, roteiro, duracao, formato, cfg, audio=None, assets='assets',
               preparar_video=None, usadas=None):
    """VideoClip mudo com toda a camada visual."""
    from moviepy.editor import VideoClip

    lay = E.Layout(formato)
    palavras = tempos.palavras_com_tempo(roteiro, duracao, audio)
    planos = montar_timeline(itens, plano, palavras, duracao, cfg)
    _construir(planos, plano, palavras, lay, assets, usadas)
    for p in planos:
        if p['tipo'] == 'video' and preparar_video:
            v = preparar_video(p['item']['midia'][0], p['item']['duracao'], formato)
            if v is not None:
                base = p['item'].get('inicio', 0.0)
                p['quadro'] = lambda t, v=v, off=p['ini'] - base: _img(
                    v.get_frame(min(off + t, v.duration - 0.05)))
    blocos = legendas.agrupar(palavras) if cfg['legendas'] else []

    def make_frame(t):
        p = next((x for x in planos if x['ini'] <= t < x['fim']), planos[-1])
        try:
            img = p['quadro'](max(t - p['ini'], 0.0))
        except Exception as e:
            print(f"  ↩️ Cena falhou em {t:.1f}s ({e}) — usando a foto atual")
            try:                                    # troca o plano inteiro pela foto
                p['quadro'] = F.Foto(p['reserva'], lay, 'zoom_in', p['fim'] - p['ini']).quadro
                img = p['quadro'](max(t - p['ini'], 0.0))
            except Exception:
                p['quadro'] = lambda t: _img(np.full((lay.H, lay.W, 3), E.MARINHO, np.uint8))
                img = p['quadro'](0)
        legendas.desenhar(img, lay, blocos, t)
        return np.asarray(img)

    resumo = [p['cena']['tipo'] if p['tipo'] == 'dados' else p['tipo'] for p in planos]
    print(f"🎞️ {len(planos)} planos: {', '.join(resumo)}")
    clip = VideoClip(make_frame, duration=duracao)
    clip.planos = planos
    return clip


def _img(arr):
    from PIL import Image
    return Image.fromarray(np.ascontiguousarray(arr, dtype=np.uint8))


def normalizar_loudness(video, lufs=-14.0):
    """Reprocessa só o áudio. Em qualquer erro, mantém o arquivo original."""
    tmp = video + '.loud.mp4'
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        subprocess.run([get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-i', video, '-c:v', 'copy',
                        '-af', f'loudnorm=I={float(lufs)}:TP=-1.5:LRA=11', '-ar', '48000',
                        '-c:a', 'aac', '-b:a', '192k', tmp], check=True, timeout=600)
        os.replace(tmp, video)
    except Exception as e:
        print(f"⚠️ Loudness não normalizado ({e})")
        if os.path.exists(tmp):
            os.remove(tmp)