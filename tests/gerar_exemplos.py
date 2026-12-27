"""
Gera videos/teste_short.mp4 e videos/teste_longo.mp4 com dados FICTÍCIOS, sem chaves,
sem rede e sem upload. A narração é silêncio (há música e legendas).
Uso: python tests/gerar_exemplos.py [short parte0 parte1 juntar]
"""
import json
import os
import subprocess
import sys
import types

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(RAIZ)
sys.path[:0] = [RAIZ, os.path.join(RAIZ, 'tests')]
os.environ['VISUAL_SCENES'] = 'true'
os.environ['USAR_CURACAO'] = 'false'

# Bibliotecas de API que não são usadas no teste: substituídas se não estiverem instaladas
for nome in ('edge_tts', 'google', 'google.generativeai', 'google.oauth2', 'google.oauth2.credentials',
             'googleapiclient', 'googleapiclient.discovery', 'googleapiclient.http'):
    try:
        __import__(nome)
    except ImportError:
        m = types.ModuleType(nome)

        def _falso(a):
            if a.startswith('__'):
                raise AttributeError(a)
            return lambda *x, **k: None
        m.__getattr__ = _falso
        m.__path__ = []
        sys.modules[nome] = m
        pai, _, filho = nome.rpartition('.')
        if pai:
            setattr(sys.modules[pai], filho, m)

import numpy as np  # noqa: E402
import generate_video as gv  # noqa: E402
import dados_exemplo as D  # noqa: E402
from moviepy.editor import AudioFileClip, CompositeAudioClip, CompositeVideoClip  # noqa: E402
from imageio_ffmpeg import get_ffmpeg_exe  # noqa: E402
from moviepy.audio.AudioClip import AudioArrayClip  # noqa: E402


class ModeloFalso:
    def generate_content(self, prompt):
        plano = D.PLANO_VOTACAO if 'plenário fictício' in prompt else D.PLANO_ECONOMIA
        return types.SimpleNamespace(text=json.dumps(plano, ensure_ascii=False))


gv.model = ModeloFalso()
gv.fazer_upload_youtube = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('upload bloqueado no teste'))


def silencio(caminho, seg):
    AudioArrayClip(np.zeros((int(seg * 44100), 2)), fps=44100).write_audiofile(caminho, logger=None)


def short():
    silencio('videos/_voz.mp3', 34)
    itens = gv.montar_midias_para_texto(D.ROTEIRO_ECONOMIA, 34)
    t = 0
    for i in itens:
        i['inicio'], t = t, t + i['duracao']
    ok = gv.criar_video_com_cenas('videos/_voz.mp3', itens, 'videos/teste_short.mp4', 34, 'short',
                                  D.NOTICIA_ECONOMIA, D.ROTEIRO_ECONOMIA)
    assert ok, 'short falhou'


def parte_longo(n):
    noticia, roteiro, fala = [(D.NOTICIA_ECONOMIA, D.ROTEIRO_ECONOMIA, 34),
                              (D.NOTICIA_VOTACAO, D.ROTEIRO_VOTACAO, 24)][n]
    audio = f'videos/_voz{n}.mp3'
    silencio(audio, fala)
    d = AudioFileClip(audio).duration + gv.LONG_PAUSA_ENTRE_NOTICIAS
    clip = gv.construir_clip_noticia_cenas(noticia, roteiro, d, audio)
    assert clip, 'trecho do longo falhou'
    card = gv.criar_card_clip({'headline': 'EXEMPLO DE TESTE', 'apoio': 'Dados fictícios'}, d)
    mix = gv._mixar_musica_fundo(CompositeAudioClip([AudioFileClip(audio)]).set_duration(d), d,
                                 volume=0.06)
    CompositeVideoClip([clip, card], size=(1920, 1080)).set_duration(d).set_audio(mix).write_videofile(
        f'videos/_parte{n}.mp4', fps=24, codec='libx264', audio_codec='aac',
        preset='veryfast', bitrate='5000k', threads=4, logger=None)


def juntar():
    with open('videos/_lista.txt', 'w') as f:
        f.write("file '_parte0.mp4'\nfile '_parte1.mp4'\n")
    subprocess.run([get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i',
                    'videos/_lista.txt', '-c', 'copy', 'videos/teste_longo.mp4'], check=True)
    gv.cv_montagem.normalizar_loudness('videos/teste_longo.mp4')


if __name__ == '__main__':
    # Argumentos opcionais (para rodar em etapas): short | parte0 | parte1 | juntar
    os.makedirs('videos', exist_ok=True)
    etapas = sys.argv[1:] or ['short', 'parte0', 'parte1', 'juntar']
    for etapa in etapas:
        if etapa == 'short':
            short()
        elif etapa == 'juntar':
            juntar()
        else:
            parte_longo(int(etapa[-1]))
    if not sys.argv[1:] or 'juntar' in etapas:
        for f in os.listdir('videos'):
            if f.startswith('_'):
                os.remove(os.path.join('videos', f))