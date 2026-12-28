"""Feature flag: bloco "cenas_visuais" do config.json + variável de ambiente VISUAL_SCENES."""
import json
import os

PADRAO = {
    'ativo': False,
    'shorts': True,
    'longos': True,
    'legendas': True,
    'normalizar_loudness': True,
    'loudness_lufs': -14.0,
    'exigir_dado_na_noticia': True,   # número precisa estar no título/resumo do RSS
    'permitir_dados_seguidos': False,
    'volume_musica': 0.06,
    'dados_sobre_video_enviado': True,
    'buscar_fotos_web': True,         # Wikipedia/Wikimedia Commons (licença livre)
}


def carregar(caminho='config.json'):
    cfg = dict(PADRAO)
    try:
        with open(caminho, 'r', encoding='utf-8') as f:
            cfg.update(json.load(f).get('cenas_visuais') or {})
    except Exception as e:
        print(f"⚠️ cenas_visuais: config ilegível ({e}) — desligado")
        cfg['ativo'] = False
    env = os.environ.get('VISUAL_SCENES', '').strip().lower()
    if env:
        cfg['ativo'] = env in ('1', 'true', 'sim')
    return cfg


def ativo(formato='short', cfg=None):
    cfg = cfg or carregar()
    return bool(cfg['ativo'] and cfg['shorts' if formato == 'short' else 'longos'])