import os
import json
import random
import re
import asyncio
import time
import sys
import shutil
import traceback
from datetime import datetime, timedelta, timezone
import requests
import feedparser
import edge_tts
import numpy as np
from moviepy.editor import *
from google import generativeai as genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# Camada de cenas visuais (opcional; desligada por padrão no config.json)
try:
    import cenas_visuais
    from cenas_visuais import (busca_web as cv_busca, montagem as cv_montagem,
                               planejador as cv_planejador, tempos as cv_tempos)
    CV = cenas_visuais.carregar()
except Exception as e:
    print(f"⚠️ cenas_visuais indisponível: {e}")
    CV = {'ativo': False}

# Importar curadoria
try:
    from telegram_curator_noticias import TelegramCuratorNoticias
    CURACAO_DISPONIVEL = True
except ImportError:
    print("⚠️ telegram_curator_noticias.py não encontrado")
    CURACAO_DISPONIVEL = False

# Curadoria do vídeo longo (módulo novo)
try:
    from telegram_curator_longo import TelegramCuratorLongo
    CURADOR_LONGO_DISPONIVEL = True
except ImportError:
    print("⚠️ telegram_curator_longo.py não encontrado")
    CURADOR_LONGO_DISPONIVEL = False

CONFIG_FILE = 'config.json'
VIDEOS_DIR = 'videos'
ASSETS_DIR = 'assets'
VIDEO_TYPE = os.environ.get('VIDEO_TYPE', 'short')

GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')
PEXELS_API_KEY = os.environ.get('PEXELS_API_KEY')
YOUTUBE_CREDENTIALS = os.environ.get('YOUTUBE_CREDENTIALS')

# Configuração de curadoria
USAR_CURACAO = os.environ.get('USAR_CURACAO', 'false').lower() == 'true' and CURACAO_DISPONIVEL
CURACAO_TIMEOUT = int(os.environ.get('CURACAO_TIMEOUT', '3600'))

# ── Vídeo longo (resumo do dia) ──────────────────────────────────────────────
USAR_CURACAO_ENV = os.environ.get('USAR_CURACAO', 'false').lower() == 'true'
LONG_NUM_NOTICIAS = int(os.environ.get('LONG_NUM_NOTICIAS', '5'))
LONG_SEGUNDOS_POR_NOTICIA = int(os.environ.get('LONG_SEGUNDOS_POR_NOTICIA', '75'))
LONG_TIMEOUT_PERGUNTA = int(os.environ.get('LONG_TIMEOUT_PERGUNTA', '1200'))
LONG_PAUSA_ENTRE_NOTICIAS = 0.6   # segundos de respiro entre uma notícia e outra
LONG_TEMP_DIR = 'temp_longo'
LONG_CARD = os.environ.get('LONG_CARD', 'true').lower() == 'true'          # card na parte inferior
LONG_CARD_ROTULO = os.environ.get('LONG_CARD_ROTULO', 'CANAL 55')          # texto do bloco vermelho
LONG_CARD_SEGUNDOS = float(os.environ.get('LONG_CARD_SEGUNDOS', '0'))      # 0 = durante toda a notícia

genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-2.5-flash-lite')

with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
    config = json.load(f)

# ── Voz: Fish Audio (1ª opção) → Edge TTS (fallback). Sem gTTS. ──────────────
FISH_API_KEY = os.environ.get('FISH_API_KEY')
FISH_VOICE_ID = os.environ.get('FISH_VOICE_ID') or config.get('fish_voice_id')
FISH_MODEL = os.environ.get('FISH_MODEL')   # opcional; sem valor, a API usa o modelo padrão
FISH_SPEED = float(os.environ.get('FISH_SPEED', '1.0'))

def cenas_ativas(formato):
    return bool(CV.get('ativo') and CV.get('shorts' if formato == 'short' else 'longos'))


def regras_roteiro_extra(formato):
    return cv_planejador.REGRAS_ROTEIRO if cenas_ativas(formato) else ''


def buscar_noticias(quantidade=1):
    """Busca notícias dos feeds RSS configurados"""
    if config.get('tipo') != 'noticias':
        return None
    
    feeds = config.get('rss_feeds', [])
    todas_noticias = []
    titulos_vistos = set()
    
    noticias_por_feed = 10 if quantidade > 1 else 3
    
    print(f"🔍 Buscando notícias de {len(feeds)} feeds RSS...")
    
    for feed_url in feeds[:3]:
        try:
            print(f"   📡 Feed: {feed_url[:50]}...")
            feed = feedparser.parse(feed_url)
            
            noticias_feed = 0
            for entry in feed.entries[:noticias_por_feed]:
                titulo = entry.title.strip()
                titulo_normalizado = titulo.lower().strip('.,!?;: ')
                
                if titulo_normalizado not in titulos_vistos:
                    todas_noticias.append({
                        'titulo': titulo,
                        'resumo': entry.get('summary', titulo),
                        'link': entry.link
                    })
                    titulos_vistos.add(titulo_normalizado)
                    noticias_feed += 1
                else:
                    print(f"   ⚠️ Notícia duplicada ignorada: {titulo[:50]}...")
            
            print(f"   ✅ {noticias_feed} notícias únicas deste feed")
            
        except Exception as e:
            print(f"   ❌ Erro ao buscar feed: {e}")
            continue
    
    if not todas_noticias:
        print("   ⚠️ Nenhuma notícia encontrada!")
        return None
    
    print(f"\n✅ Total: {len(todas_noticias)} notícias únicas encontradas")
    
    if quantidade == 1:
        return random.choice(todas_noticias)
    
    random.shuffle(todas_noticias)
    noticias_selecionadas = todas_noticias[:min(quantidade, len(todas_noticias))]
    
    print(f"📰 Selecionadas {len(noticias_selecionadas)} notícias para o vídeo:")
    for i, noticia in enumerate(noticias_selecionadas, 1):
        print(f"   {i}. {noticia['titulo'][:60]}...")
    
    return noticias_selecionadas

def gerar_titulo_especifico(tema):
    """Gera título específico e keywords"""
    prompt = f"""Baseado no tema "{tema}", crie um título ESPECÍFICO e palavras-chave.

Retorne APENAS JSON: {{"titulo": "título aqui", "keywords": ["palavra1", "palavra2", "palavra3", "palavra4", "palavra5"]}}"""
    
    response = model.generate_content(prompt)
    texto = response.text.strip().replace('```json', '').replace('```', '').strip()
    
    inicio = texto.find('{')
    fim = texto.rfind('}') + 1
    
    if inicio == -1 or fim == 0:
        return {"titulo": tema, "keywords": ["politics", "news", "brazil", "government", "congress"]}
    
    try:
        return json.loads(texto[inicio:fim])
    except:
        return {"titulo": tema, "keywords": ["politics", "news", "brazil", "government", "congress"]}

def gerar_roteiro_segmentado(noticias, duracao_por_noticia=120):
    """Gera roteiro segmentado para vídeo longo com múltiplas notícias"""
    print(f"\n✍️ Gerando roteiros segmentados...")
    print(f"   {len(noticias)} notícias aprovadas")
    print(f"   ~{duracao_por_noticia}s por notícia")
    
    palavras_por_segundo = 2.5
    palavras_por_noticia = int(duracao_por_noticia * palavras_por_segundo)
    
    roteiros_individuais = []
    tempo_atual = 0
    
    for i, noticia in enumerate(noticias):
        print(f"\n   📝 Gerando roteiro {i+1}/{len(noticias)}: {noticia['titulo'][:50]}...")
        
        prompt = f"""Crie um script JORNALÍSTICO sobre esta notícia:

TÍTULO: {noticia['titulo']}
RESUMO: {noticia['resumo']}

REGRAS IMPORTANTES:
- Aproximadamente {palavras_por_noticia} palavras (cerca de {duracao_por_noticia} segundos de narração)
- Tom noticioso e informativo
- Este é o segmento {i+1} de {len(noticias)} notícias
- {"Comece com 'Em outras notícias' ou 'Também destaque de hoje' para criar transição" if i > 0 else "Comece direto na notícia"}
- NÃO mencione apresentador, elementos visuais ou "vamos para"
- Texto corrido para narração
- SEM formatação, asteriscos, marcadores ou emojis
- TERMINE o segmento de forma conclusiva para esta notícia específica{regras_roteiro_extra('long')}

Escreva APENAS o roteiro deste segmento."""

        try:
            response = model.generate_content(prompt)
            roteiro = response.text
            
            roteiro = re.sub(r'\*+', '', roteiro)
            roteiro = re.sub(r'#+\s', '', roteiro)
            roteiro = re.sub(r'^-\s', '', roteiro, flags=re.MULTILINE)
            roteiro = roteiro.replace('*', '').replace('#', '').replace('_', '').strip()
            
            palavras = len(roteiro.split())
            duracao_estimada = palavras / palavras_por_segundo
            
            roteiros_individuais.append({
                'noticia': noticia,
                'roteiro': roteiro,
                'palavras': palavras,
                'duracao_estimada': duracao_estimada,
                'inicio': tempo_atual,
                'fim': tempo_atual + duracao_estimada
            })
            
            tempo_atual += duracao_estimada
            print(f"   ✅ {palavras} palavras (~{duracao_estimada:.1f}s)")
            
        except Exception as e:
            print(f"   ❌ Erro: {e}")
            continue
    
    roteiro_completo = "\n\n".join([r['roteiro'] for r in roteiros_individuais])
    
    print(f"\n✅ Roteiro completo gerado:")
    print(f"   {len(roteiros_individuais)} segmentos")
    print(f"   {len(roteiro_completo.split())} palavras totais")
    print(f"   ~{tempo_atual:.1f}s (~{tempo_atual/60:.1f}min)")
    
    return {
        'segmentos': roteiros_individuais,
        'roteiro_completo': roteiro_completo,
        'duracao_total_estimada': tempo_atual
    }

def gerar_roteiro(duracao_alvo, titulo, noticias=None):
    """Gera roteiro de narração APENAS PARA SHORTS"""
    if duracao_alvo != 'short':
        raise Exception("Use gerar_roteiro_segmentado() para vídeos longos")
    
    palavras_alvo = 200
    tempo = '60-90 segundos'
    
    if noticias and (isinstance(noticias, dict) or (isinstance(noticias, list) and len(noticias) == 1)):
        noticia = noticias if isinstance(noticias, dict) else noticias[0]
        
        prompt = f"""Crie um script JORNALÍSTICO sobre: {titulo}

Resumo: {noticia['resumo']}

REGRAS:
- {tempo}, {palavras_alvo} palavras
- Tom noticioso e informativo
- Comece direto na notícia
- NÃO mencione apresentador ou elementos visuais
- Texto corrido para narração
- SEM formatação, asteriscos, marcadores ou emojis{regras_roteiro_extra('short')}

Escreva APENAS o roteiro."""
    else:
        prompt = f"""Crie um script sobre: {titulo}

REGRAS:
- {tempo}, {palavras_alvo} palavras
- Tom informativo
- Comece contextualmente
- NÃO mencione elementos visuais
- Texto corrido
- SEM formatação

Escreva APENAS o roteiro."""
    
    response = model.generate_content(prompt)
    texto = response.text
    
    texto = re.sub(r'\*+', '', texto)
    texto = re.sub(r'#+\s', '', texto)
    texto = re.sub(r'^-\s', '', texto, flags=re.MULTILINE)
    texto = texto.replace('*', '').replace('#', '').replace('_', '').strip()
    
    return texto

async def _salvar_edge_com_tempos(texto, voz, output_file):
    """Mesmo áudio do Edge TTS, guardando o tempo de cada palavra ao lado do mp3."""
    communicate = edge_tts.Communicate(texto, voz, rate="+0%", pitch="+0Hz", boundary="WordBoundary")
    palavras = []
    with open(output_file, 'wb') as f:
        async for parte in communicate.stream():
            if parte['type'] == 'audio':
                f.write(parte['data'])
            elif parte['type'] == 'WordBoundary':      # unidades de 100 ns
                ini = parte['offset'] / 1e7
                palavras.append([parte['text'], ini, ini + parte['duration'] / 1e7])
    with open(cv_tempos.sidecar(output_file), 'w', encoding='utf-8') as f:
        json.dump(palavras, f, ensure_ascii=False)


async def criar_audio_async(texto, output_file):
    """Cria áudio com Edge TTS (async)"""
    voz = config.get('voz', 'pt-BR-ThalitaMultilingualNeural')
    
    for tentativa in range(3):
        try:
            communicate = edge_tts.Communicate(texto, voz, rate="+0%", pitch="+0Hz")
            if CV.get('ativo'):
                await asyncio.wait_for(_salvar_edge_com_tempos(texto, voz, output_file), timeout=120)
            else:
                await asyncio.wait_for(communicate.save(output_file), timeout=120)
            print(f"✅ Edge TTS")
            return
        except asyncio.TimeoutError:
            print(f"⏱️ Timeout {tentativa + 1}")
            if tentativa < 2:
                await asyncio.sleep(10)
        except Exception as e:
            print(f"⚠️ Erro {tentativa + 1}: {e}")
            if tentativa < 2:
                await asyncio.sleep(10)
    
    raise Exception("Edge TTS falhou")

class TTSFalhou(Exception):
    """Nenhum provedor de voz conseguiu gerar o áudio — o workflow deve ser cancelado."""


def _fish_disponivel():
    return bool(FISH_API_KEY and FISH_VOICE_ID)


def _validar_audio(caminho, minimo=1.0):
    try:
        a = AudioFileClip(caminho)
        d = a.duration
        a.close()
        return d is not None and d >= minimo
    except Exception:
        return False


def _criar_audio_fish(texto, output_file):
    """Fish Audio via REST (POST /v1/tts). Reenvia em erro transitório; erro de chave/crédito não."""
    headers = {'Authorization': f'Bearer {FISH_API_KEY}', 'Content-Type': 'application/json'}
    if FISH_MODEL:
        headers['model'] = FISH_MODEL
    payload = {
        'text': texto,
        'reference_id': FISH_VOICE_ID,
        'format': 'mp3',
        'prosody': {'speed': FISH_SPEED},
    }
    ultimo_erro = 'desconhecido'
    for tentativa in range(3):
        try:
            resp = requests.post('https://api.fish.audio/v1/tts', json=payload,
                                 headers=headers, timeout=180)
            if resp.status_code == 200:
                if len(resp.content) > 2000:
                    with open(output_file, 'wb') as f:
                        f.write(resp.content)
                    if _validar_audio(output_file):
                        print("✅ Fish Audio")
                        return
                    ultimo_erro = 'áudio inválido'
                else:
                    ultimo_erro = 'resposta vazia'
            elif resp.status_code in (400, 401, 402, 403, 422):
                # chave inválida, sem crédito, voz inexistente...: repetir não adianta
                raise TTSFalhou(f"Fish Audio HTTP {resp.status_code}: {resp.text[:200]}")
            else:
                ultimo_erro = f"HTTP {resp.status_code}: {resp.text[:120]}"
        except TTSFalhou:
            raise
        except Exception as e:
            ultimo_erro = type(e).__name__
        print(f"⚠️ Fish Audio tentativa {tentativa + 1}: {ultimo_erro}")
        if tentativa < 2:
            time.sleep(5 * (tentativa + 1))
    raise TTSFalhou(f"Fish Audio falhou ({ultimo_erro})")


def _criar_audio_edge(texto, output_file):
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        loop.run_until_complete(criar_audio_async(texto, output_file))
    except Exception as e:
        raise TTSFalhou(f"Edge TTS falhou ({e})") from None
    finally:
        loop.close()
    if not (os.path.exists(output_file) and os.path.getsize(output_file) > 0
            and _validar_audio(output_file)):
        raise TTSFalhou("Edge TTS gerou um áudio inválido")


def criar_audio(texto, output_file, provedor=None):
    """
    Ordem padrão: Fish Audio → Edge TTS. NÃO usa gTTS: se tudo falhar, levanta
    TTSFalhou (o workflow é cancelado em vez de publicar com outra voz).
    provedor='fish' ou 'edge' força um provedor específico, sem fallback.
    """
    print("🎙️ Criando narração...")
    if provedor:
        ordem = [provedor]
    elif _fish_disponivel():
        ordem = ['fish', 'edge']
    else:
        if FISH_API_KEY and not FISH_VOICE_ID:
            print("⚠️ FISH_API_KEY definida, mas falta FISH_VOICE_ID — usando só Edge TTS")
        ordem = ['edge']

    erros = []
    for p in ordem:
        if os.path.exists(output_file):
            os.remove(output_file)   # nunca reaproveitar áudio de execução anterior
        if os.path.exists(output_file + '.words.json'):
            os.remove(output_file + '.words.json')
        try:
            if p == 'fish':
                if not _fish_disponivel():
                    raise TTSFalhou("FISH_API_KEY / FISH_VOICE_ID não configurados")
                _criar_audio_fish(texto, output_file)
            else:
                _criar_audio_edge(texto, output_file)
            print(f"✅ Áudio criado ({p})")
            return output_file
        except TTSFalhou as e:
            erros.append(f"{p}: {e}")
            print(f"⚠️ {e}")
            if p != ordem[-1]:
                print("🔁 Tentando o próximo provedor...")
    raise TTSFalhou(' | '.join(erros))


def criar_audios_consistentes(textos, destinos):
    """
    Gera vários áudios do MESMO vídeo com a MESMA voz.
    Tenta tudo no Fish; se QUALQUER trecho falhar, refaz TODOS no Edge
    (evita misturar vozes no meio do vídeo). Se o último provedor falhar: TTSFalhou.
    Devolve o nome do provedor usado.
    """
    provedores = ['fish', 'edge'] if _fish_disponivel() else ['edge']
    erros = []
    for p in provedores:
        try:
            for texto, destino in zip(textos, destinos):
                criar_audio(texto, destino, provedor=p)
            return p
        except TTSFalhou as e:
            erros.append(str(e))
            if p != provedores[-1]:
                print(f"🔁 {p} falhou — refazendo TODOS os trechos com o próximo provedor "
                      f"para manter a mesma voz no vídeo inteiro")
    raise TTSFalhou(' | '.join(erros))


def _abortar_por_tts(erro, notificar=None):
    """Cancela a execução (exit 1): nada é publicado e os passos seguintes do workflow não rodam."""
    msg = ("❌ Falha na geração de voz — execução cancelada, nada foi publicado.\n"
           + str(erro)[:300]).replace('<', '').replace('>', '')
    print(msg)
    if notificar:
        try:
            notificar(msg)
        except Exception:
            pass
    sys.exit(1)


def extrair_keywords_do_texto(texto: str) -> list:
    """
    Extrai keywords do texto para busca de mídias locais.
    Prioriza siglas (STF, OAB) e nomes próprios (Fachin, Lula).
    Zero chamadas à API do Gemini.
    """
    import re
    import unicodedata

    stopwords = {
        'o','a','os','as','um','uma','uns','umas','de','da','do','das','dos',
        'em','na','no','nas','nos','por','para','com','sem','sob','que','se',
        'ao','aos','às','e','ou','mas','foi','era','ser','ter','tem','são',
        'está','após','ante','até','desde','entre','sobre','como','mais','isso',
        'esse','esta','este','sua','seu','seus','suas','ela','ele','eles','elas',
        'novo','nova','agora','hoje','ontem','segundo','durante','quando','onde',
        'ainda','também','já','não','sim','muito','bem','disse','afirmou',
        'declarou','informou','relatou','ministro','presidente','senador',
        'deputado','ministra','secretário','secretária','relator',
    }

    def norm(p):
        p = unicodedata.normalize('NFD', p)
        return ''.join(c for c in p if unicodedata.category(c) != 'Mn').lower()

    keywords = []

    # 1. Siglas (STF, OAB, PGR, PT, etc.)
    siglas = re.findall(r'\b[A-ZÁÉÍÓÚÂÊÎÔÛÃÕ]{2,6}\b', texto)
    for s in siglas:
        if s not in keywords:
            keywords.append(s.lower())

    # 2. Nomes próprios (inicial maiúscula, não início de frase, não stopword)
    texto_limpo = re.sub(r'[^\w\s]', ' ', texto)
    palavras = texto_limpo.split()
    for i, palavra in enumerate(palavras):
        if i == 0:
            continue
        if (palavra[0].isupper()
                and len(palavra) > 2
                and norm(palavra) not in stopwords
                and norm(palavra) not in [norm(k) for k in keywords]):
            keywords.append(norm(palavra))

    # 3. Fallback: palavras longas se não achou nada
    if not keywords:
        for p in palavras:
            pn = norm(p)
            if len(p) > 5 and pn not in stopwords:
                keywords.append(pn)
                if len(keywords) >= 3:
                    break

    return keywords[:8]

def buscar_imagens_local(segmento_texto: str, assets_dir: str = 'assets') -> tuple | None:
    """
    Busca imagem local para um segmento de texto.

    Estrutura esperada:
      assets/politicos/<nome>/foto.jpg
      assets/instituicoes/<nome>/foto.jpg
      assets/genericas/foto.jpg

    Regras:
      - Respeita ordem das palavras no texto (primeiro match tem prioridade)
      - Termos compostos têm prioridade sobre simples (alexandre_de_moraes > alexandre)
      - Match EXATO com nome da pasta (sem prefixo parcial — "tribunal" não casa "tribunal_de_contas")
      - Políticos vs instituições: quem aparecer primeiro no texto vence
      - Genéricas só como último recurso
    """
    import os
    import re
    import random
    import unicodedata

    def normalizar(texto: str) -> str:
        texto = texto.lower().strip()
        texto = unicodedata.normalize('NFD', texto)
        texto = ''.join(c for c in texto if unicodedata.category(c) != 'Mn')
        texto = re.sub(r'[^\w\s]', ' ', texto)
        return texto.strip()

    def imagens_da_pasta(pasta: str) -> list:
        if not os.path.isdir(pasta):
            return []
        return [
            os.path.join(pasta, f)
            for f in os.listdir(pasta)
            if f.lower().endswith(('.jpg', '.jpeg', '.png'))
        ]

    def carregar_subpastas(base_dir: str) -> dict:
        """Retorna {nome_normalizado: caminho_completo}."""
        if not os.path.isdir(base_dir):
            return {}
        return {
            normalizar(nome): os.path.join(base_dir, nome)
            for nome in os.listdir(base_dir)
            if os.path.isdir(os.path.join(base_dir, nome))
        }

    def encontrar_match(palavras: list, subpastas: dict):
        """
        Varre todas as combinações do maior termo para o menor.
        Retorna (posição_no_texto, caminho_imagem) do melhor match.
        Usa TODAS as palavras incluindo curtas (ex: 'de') para termos compostos.
        Exige que ao menos uma palavra do termo tenha >2 chars.
        """
        n = len(palavras)
        melhor = None  # (posicao, imagem, tamanho_termo)

        for tamanho in range(min(n, 5), 0, -1):
            for inicio in range(n - tamanho + 1):
                trecho = palavras[inicio:inicio + tamanho]
                # Pelo menos uma palavra significativa no trecho
                if not any(len(p) > 2 for p in trecho):
                    continue
                termo = '_'.join(trecho)
                if termo in subpastas:
                    imagens = imagens_da_pasta(subpastas[termo])
                    if imagens:
                        pos = inicio
                        if (melhor is None
                                or pos < melhor[0]
                                or (pos == melhor[0] and tamanho > melhor[2])):
                            melhor = (pos, random.choice(imagens), tamanho)

        return (melhor[0], melhor[1]) if melhor else None

    # ── Normalizar texto completo (mantém todas as palavras para termos compostos) ──
    palavras = normalizar(segmento_texto).split()

    if not palavras:
        genericas = imagens_da_pasta(os.path.join(assets_dir, 'genericas'))
        return (random.choice(genericas), 'imagem_local') if genericas else None

    # ── Carregar subpastas ────────────────────────────────────────────────────
    subpastas_pol  = carregar_subpastas(os.path.join(assets_dir, 'politicos'))
    subpastas_inst = carregar_subpastas(os.path.join(assets_dir, 'instituicoes'))

    # ── Buscar matches ────────────────────────────────────────────────────────
    match_pol  = encontrar_match(palavras, subpastas_pol)
    match_inst = encontrar_match(palavras, subpastas_inst)

    # ── Quem aparece primeiro no texto vence (políticos desempatam) ───────────
    if match_pol and match_inst:
        if match_pol[0] <= match_inst[0]:
            print(f"    🎯 Político (pos {match_pol[0]}): {match_pol[1]}")
            return (match_pol[1], 'imagem_local')
        else:
            print(f"    🏛️ Instituição (pos {match_inst[0]}): {match_inst[1]}")
            return (match_inst[1], 'imagem_local')
    elif match_pol:
        print(f"    🎯 Político: {match_pol[1]}")
        return (match_pol[1], 'imagem_local')
    elif match_inst:
        print(f"    🏛️ Instituição: {match_inst[1]}")
        return (match_inst[1], 'imagem_local')

    # ── Fallback: genéricas ───────────────────────────────────────────────────
    genericas = imagens_da_pasta(os.path.join(assets_dir, 'genericas'))
    if genericas:
        sem_match = [p for p in palavras if len(p) > 3][:5]
        print(f"    📁 Genérica (sem match: {' '.join(sem_match)})")
        return (random.choice(genericas), 'imagem_local')

    return None

def buscar_midias_final(keywords, quantidade=1):
    """Busca mídias — aceita string ou lista de keywords."""
    print(f"🔍 Buscando: {keywords}")
    
    # Converte lista para string se necessário
    if isinstance(keywords, list):
        texto_busca = ' '.join(keywords)
    else:
        texto_busca = keywords
    
    midias = []
    try:
        # buscar_imagens_local(segmento_texto, assets_dir)
        # NÃO passar quantidade — segundo parâmetro é assets_dir (str)
        resultado = buscar_imagens_local(texto_busca)
        midias = [resultado] if resultado else []
    except Exception as e:
        print(f"  ❌ Erro: {e}")
    
    if not midias:
        print(f"  ⚠️ Nenhuma mídia")
    else:
        print(f"  ✅ {len(midias)}/{quantidade}")
    
    return midias

def analisar_roteiro_e_buscar_midias(roteiro, duracao_audio, noticia=None):
    """Analisa roteiro e busca mídias sincronizadas COM CURADORIA"""
    print("📋 Analisando roteiro...")
    
    segmentos = re.split(r'[.!?]\s+', roteiro)
    segmentos = [s.strip() for s in segmentos if len(s.strip()) > 20]
    print(f"   {len(segmentos)} segmentos identificados")
    
    palavras_total = len(roteiro.split())
    palavras_por_segundo = palavras_total / duracao_audio
    
    segmentos_com_tempo = []
    tempo_atual = 0
    
    for i, segmento in enumerate(segmentos):
        palavras_segmento = len(segmento.split())
        duracao_segmento = palavras_segmento / palavras_por_segundo
        keywords = extrair_keywords_do_texto(segmento)
        
        segmentos_com_tempo.append({
            'texto': segmento[:50],           # Resumo curto (compatibilidade)
            'texto_completo': segmento,        # texto integral do segmento
            'inicio': tempo_atual,
            'duracao': duracao_segmento,
            'keywords': keywords
        })
        tempo_atual += duracao_segmento
    
    midias_sincronizadas = []
    
    for i, seg in enumerate(segmentos_com_tempo):
        midia = buscar_midias_final(seg['texto_completo'], quantidade=1)
        
        if midia and len(midia) > 0:
            midias_sincronizadas.append({
                'midia': midia[0],
                'inicio': seg['inicio'],
                'duracao': seg['duracao'],
                'texto': seg['texto'],
                'texto_completo': seg['texto_completo'],
                'keywords': seg['keywords']
            })
    
    print(f"\n✅ Total: {len(midias_sincronizadas)}/{len(segmentos_com_tempo)}")
    
    # Pessoa sem pasta: tenta foto livre na web ANTES da curadoria, para você conferir
    if cenas_ativas('short') and CV.get('buscar_fotos_web') and noticia:
        cv_busca.aplicar(midias_sincronizadas, noticia, model, ASSETS_DIR)

    # CURADORIA
    if USAR_CURACAO:
        print("\n" + "="*60)
        print("🎬 MODO CURADORIA ATIVADO")
        print("="*60)

        try:
            curator = TelegramCuratorNoticias()
            curator.solicitar_curacao(midias_sincronizadas)
            midias_aprovadas = curator.aguardar_aprovacao(timeout=CURACAO_TIMEOUT)

            if midias_aprovadas:
                print("✅ Mídias aprovadas pela curadoria!")
                midias_sincronizadas = midias_aprovadas
            else:
                # Timeout — mantém as mídias automáticas já buscadas
                # (políticos/instituições/genéricas encontradas antes da curadoria)
                print("⏰ Timeout da curadoria — usando mídias automáticas")
                try:
                    curator.enviar_mensagem(
                        "⚠️ <b>Curadoria expirou</b>\n"
                        "Vídeo montado automaticamente com mídias já encontradas."
                    )
                except Exception:
                    pass

        except Exception as e:
            print(f"⚠️ Erro na curadoria: {e} — continuando automaticamente")

    # Fallback final: só entra se a busca automática não encontrou NADA
    if not midias_sincronizadas:
        print("⚠️ Nenhuma mídia encontrada — usando genéricas como fallback...")
        import glob, random
        genericas = (glob.glob(f'{ASSETS_DIR}/genericas/*.jpg') +
                     glob.glob(f'{ASSETS_DIR}/genericas/*.png'))
        if genericas:
            duracao_media = duracao_audio / 5
            for i in range(5):
                midias_sincronizadas.append({
                    'midia': (random.choice(genericas), 'imagem_local'),
                    'inicio': i * duracao_media,
                    'duracao': duracao_media,
                    'texto': 'fallback',
                    'texto_completo': 'fallback',
                    'keywords': []
                })
            print(f"✅ {len(midias_sincronizadas)} genéricas adicionadas")

    return midias_sincronizadas


# ========================================
# FUNÇÕES AUXILIARES PARA PROCESSAMENTO DE VÍDEO
# ========================================

def obter_duracao_video(video_path):
    """Obtém duração de um arquivo de vídeo em segundos"""
    try:
        clip = VideoFileClip(video_path)
        duracao = clip.duration
        clip.close()
        return duracao
    except Exception as e:
        print(f"  ⚠️ Não foi possível obter duração do vídeo: {e}")
        return None

def preparar_clip_video(video_path, duracao_alvo, orientacao='short'):
    """
    Carrega e prepara um clip de vídeo, cortando o excedente se necessário.
    
    Args:
        video_path: caminho para o arquivo de vídeo
        duracao_alvo: duração em segundos que o clip deve ter
        orientacao: 'short' (1080x1920 vertical) ou 'long' (1920x1080 horizontal)
    
    Returns:
        VideoFileClip preparado e dimensionado, ou None em caso de erro
    """
    try:
        clip = VideoFileClip(video_path)
        duracao_original = clip.duration
        
        print(f"  🎬 Vídeo: {duracao_original:.1f}s | Segmento: {duracao_alvo:.1f}s")
        
        # CORTE: se o vídeo for mais longo que o segmento, cortar o excedente
        if duracao_original > duracao_alvo:
            print(f"  ✂️ Cortando vídeo de {duracao_original:.1f}s → {duracao_alvo:.1f}s")
            clip = clip.subclip(0, duracao_alvo)
        
        # Redimensionar para o formato correto
        if orientacao == 'short':
            # Vertical 1080x1920
            clip = clip.resize(height=1920)
            if clip.w > 1080:
                clip = clip.crop(x_center=clip.w / 2, width=1080, height=1920)
            elif clip.w < 1080:
                clip = clip.resize(width=1080)
            if clip.size != (1080, 1920):
                clip = clip.resize((1080, 1920))
        else:
            # Horizontal 1920x1080
            clip = clip.resize(height=1080)
            if clip.w < 1920:
                clip = clip.resize(width=1920)
            clip = clip.crop(x_center=clip.w / 2, y_center=clip.h / 2, width=1920, height=1080)
            if clip.size != (1920, 1080):
                clip = clip.resize((1920, 1080))
        
        # Remover áudio do clip de vídeo (o áudio vem da narração)
        clip = clip.without_audio()
        
        return clip
        
    except Exception as e:
        print(f"  ❌ Erro ao preparar clip de vídeo: {e}")
        return None

def aplicar_zoom(clip, duracao, intensidade):
    """
    Zoom Ken Burns seguro.

    - Fixa a duração de CADA clip via argumento padrão (evita o bug de closure,
      em que a lambda usava o valor da última iteração do loop).
    - Limita o progresso entre 0 e 1, então a escala nunca passa de 1 + intensidade.
    """
    d = max(float(duracao), 0.1)
    return clip.resize(
        lambda t, d=d, k=intensidade: 1 + k * min(max(t / d, 0.0), 1.0)
    )

def _mixar_musica_fundo(audio_narracao, duracao_total: float,
                         volume: float = 0.09,
                         musicas_dir: str = 'assets/musicas'):
    """
    Escolhe uma música aleatória da pasta assets/musicas/,
    ajusta o volume e mixa com a narração.
    Retorna o AudioClip final mixado.
    Se não encontrar músicas, retorna a narração sem alteração.
    """
    import glob
    import random
    from moviepy.editor import AudioFileClip, CompositeAudioClip
 
    try:
        # Busca músicas disponíveis
        musicas = (glob.glob(f'{musicas_dir}/*.mp3') +
                   glob.glob(f'{musicas_dir}/*.wav') +
                   glob.glob(f'{musicas_dir}/*.ogg'))
 
        if not musicas:
            print("  ⚠️ Nenhuma música encontrada em assets/musicas/ — sem fundo")
            return audio_narracao
 
        musica_escolhida = random.choice(musicas)
        print(f"  🎼 Música: {os.path.basename(musica_escolhida)} (volume {int(volume*100)}%)")
 
        musica = AudioFileClip(musica_escolhida)
 
        # Loopa se a música for mais curta que o vídeo
        if musica.duration < duracao_total:
            import math
            repeticoes = math.ceil(duracao_total / musica.duration)
            from moviepy.editor import concatenate_audioclips
            musica = concatenate_audioclips([musica] * repeticoes)
 
        # Corta no tamanho exato do vídeo e ajusta volume
        musica = musica.subclip(0, duracao_total).volumex(volume)
 
        # Mixa narração + música
        audio_mixado = CompositeAudioClip([audio_narracao, musica])
        return audio_mixado
 
    except Exception as e:
        print(f"  ⚠️ Erro ao adicionar música: {e} — usando só narração")
        return audio_narracao

def criar_video_short_sem_legendas(audio_path, midias_sincronizadas, output_file, duracao_total):
    """Cria SHORT SEM legendas - suporta fotos E vídeos"""
    print(f"📹 Criando short (sem legendas)...")
    
    clips_imagem = []
    tempo_coberto = 0
    
    for i, item in enumerate(midias_sincronizadas):
        midia_info, midia_tipo = item['midia']
        inicio = item['inicio']
        duracao_clip = item['duracao']
        
        try:
            if midia_tipo == 'video_local' and os.path.exists(midia_info):
                print(f"  🎬 Clip {i+1}: vídeo → {os.path.basename(midia_info)}")
                clip = preparar_clip_video(midia_info, duracao_clip, orientacao='short')
                if clip is None:
                    raise Exception("Falha no clip de vídeo")
                clip = clip.set_start(inicio)
                clips_imagem.append(clip)
                tempo_coberto = max(tempo_coberto, inicio + clip.duration)
            
            elif midia_tipo in ('foto_local', 'imagem_local') and os.path.exists(midia_info):
                clip = ImageClip(midia_info, duration=duracao_clip)
                clip = clip.resize(height=1920)
                if clip.w > 1080:
                    clip = clip.crop(x_center=clip.w/2, width=1080, height=1920)
                elif clip.w < 1080:
                    clip = clip.resize(width=1080)
                if clip.size != (1080, 1920):
                    clip = clip.resize((1080, 1920))
                
                # ── Zoom Ken Burns (aplicado APÓS resize final) ──────────────
                clip = aplicar_zoom(clip, duracao_clip, 0.04)
                clip = clip.set_start(inicio)
                clips_imagem.append(clip)
                tempo_coberto = max(tempo_coberto, inicio + duracao_clip)
                
        except Exception as e:
            print(f"  ⚠️ Erro mídia {i}: {e}")
    
    # Preenchimento reutilizando mídias já aprovadas
    if tempo_coberto < duracao_total - 0.1:
        duracao_restante = duracao_total - tempo_coberto
        print(f"⚠️ Preenchendo {duracao_restante:.1f}s com mídias já aprovadas...")
        # Só imagens entram no preenchimento (evita loop infinito se não houver nenhuma)
        pool = [m for m in midias_sincronizadas
                if m.get('midia') and m['midia'][1] in ('foto_local', 'imagem_local')]
        if pool:
            import itertools
            for midia_item in itertools.cycle(pool):
                if tempo_coberto >= duracao_total - 0.1:
                    break
                midia_info, midia_tipo = midia_item['midia']
                duracao_clip = min(midia_item.get('duracao', 3.0),
                                   duracao_total - tempo_coberto)
                if duracao_clip < 0.1:
                    break
                try:
                    if os.path.exists(midia_info):
                        clip = ImageClip(midia_info, duration=duracao_clip)
                        clip = clip.resize(height=1920)
                        if clip.w > 1080:
                            clip = clip.crop(x_center=clip.w/2, width=1080, height=1920)
                        elif clip.w < 1080:
                            clip = clip.resize(width=1080)
                        if clip.size != (1080, 1920):
                            clip = clip.resize((1080, 1920))
                        clip = aplicar_zoom(clip, duracao_clip, 0.04)
                        clip = clip.set_start(tempo_coberto)
                        clips_imagem.append(clip)
                        tempo_coberto += duracao_clip
                    else:
                        # arquivo sumiu: evita loop infinito
                        tempo_coberto += 0.0
                        pool = [m for m in pool if m['midia'][0] != midia_info]
                        if not pool:
                            break
                except Exception as e:
                    print(f"  ⚠️ Erro ao reutilizar mídia: {e}")
                    break
    
    if not clips_imagem:
        print("❌ Nenhum clip de imagem criado!")
        return None
    
    print("🎬 Compondo vídeo...")
    video_base = CompositeVideoClip(clips_imagem, size=(1080, 1920))
    video_base = video_base.set_duration(duracao_total)
    
    print("🎵 Adicionando áudio...")
    audio_narr = AudioFileClip(audio_path)
    
    # ── Música de fundo ───────────────────────────────────────────────────────
    audio_final = _mixar_musica_fundo(audio_narr, duracao_total, volume=0.06)
    video_final = video_base.set_audio(audio_final)
    
    print("💾 Renderizando...")
    video_final.write_videofile(
        output_file,
        fps=30,
        codec='libx264',
        audio_codec='aac',
        preset='medium',
        bitrate='8000k',
        threads=4
    )
    
    print("🧹 Limpando memória...")
    video_final.close()
    audio_narr.close()
    for clip in clips_imagem:
        clip.close()
    
    return output_file
 
 
def criar_video_long_sem_legendas(audio_path, midias_sincronizadas, output_file, duracao_total):
    """Cria vídeo longo SEM legendas - suporta fotos E vídeos"""
    print(f"📹 Criando vídeo longo...")
    
    clips_imagem = []
    tempo_coberto = 0
    
    for i, item in enumerate(midias_sincronizadas):
        midia_info, midia_tipo = item['midia']
        inicio = item['inicio']
        duracao_clip = item['duracao']
        
        try:
            if midia_tipo == 'video_local' and os.path.exists(midia_info):
                print(f"  🎬 Clip {i+1}: vídeo → {os.path.basename(midia_info)}")
                clip = preparar_clip_video(midia_info, duracao_clip, orientacao='long')
                if clip is None:
                    print(f"  ⚠️ Falha no vídeo {i+1}, pulando...")
                    continue
                clip = clip.set_start(inicio)
                clips_imagem.append(clip)
                tempo_coberto = max(tempo_coberto, inicio + clip.duration)
            
            elif midia_tipo in ('foto_local', 'imagem_local') and os.path.exists(midia_info):
                clip = ImageClip(midia_info, duration=duracao_clip)
                clip = clip.resize(height=1080)
                if clip.w < 1920:
                    clip = clip.resize(width=1920)
                clip = clip.crop(x_center=clip.w/2, y_center=clip.h/2, width=1920, height=1080)
                if clip.size != (1920, 1080):
                    clip = clip.resize((1920, 1080))
                
                # ── Zoom Ken Burns (aplicado APÓS resize final) ──────────────
                clip = aplicar_zoom(clip, duracao_clip, 0.03)
                clip = clip.set_start(inicio)
                clips_imagem.append(clip)
                tempo_coberto = max(tempo_coberto, inicio + duracao_clip)
                
        except Exception as e:
            print(f"  ⚠️ Erro {i}: {e}")
    
    # Preenchimento reutilizando mídias já aprovadas
    if tempo_coberto < duracao_total - 0.1:
        duracao_restante = duracao_total - tempo_coberto
        print(f"⚠️ Preenchendo {duracao_restante:.1f}s com mídias já aprovadas...")
        # Só imagens entram no preenchimento (evita loop infinito se não houver nenhuma)
        pool = [m for m in midias_sincronizadas
                if m.get('midia') and m['midia'][1] in ('foto_local', 'imagem_local')]
        if pool:
            import itertools
            for midia_item in itertools.cycle(pool):
                if tempo_coberto >= duracao_total - 0.1:
                    break
                midia_info, midia_tipo = midia_item['midia']
                duracao_clip = min(midia_item.get('duracao', 3.0),
                                   duracao_total - tempo_coberto)
                if duracao_clip < 0.1:
                    break
                try:
                    if os.path.exists(midia_info):
                        clip = ImageClip(midia_info, duration=duracao_clip)
                        clip = clip.resize(height=1080)
                        if clip.w < 1920:
                            clip = clip.resize(width=1920)
                        clip = clip.crop(x_center=clip.w/2, y_center=clip.h/2,
                                         width=1920, height=1080)
                        if clip.size != (1920, 1080):
                            clip = clip.resize((1920, 1080))
                        clip = aplicar_zoom(clip, duracao_clip, 0.03)
                        clip = clip.set_start(tempo_coberto)
                        clips_imagem.append(clip)
                        tempo_coberto += duracao_clip
                    else:
                        # arquivo sumiu: remove do pool para evitar loop infinito
                        pool = [m for m in pool if m['midia'][0] != midia_info]
                        if not pool:
                            break
                except Exception as e:
                    print(f"  ⚠️ Erro ao reutilizar mídia: {e}")
                    break
    
    if not clips_imagem:
        return None
    
    video_base = CompositeVideoClip(clips_imagem, size=(1920, 1080))
    video_base = video_base.set_duration(duracao_total)
    
    print("🎵 Adicionando áudio...")
    audio_narr = AudioFileClip(audio_path)
    
    # ── Música de fundo ───────────────────────────────────────────────────────
    audio_final = _mixar_musica_fundo(audio_narr, duracao_total, volume=0.06)
    video_final = video_base.set_audio(audio_final)
    
    print("💾 Renderizando...")
    video_final.write_videofile(
        output_file,
        fps=24,
        codec='libx264',
        audio_codec='aac',
        preset='medium',
        bitrate='5000k',
        threads=4
    )
    
    video_final.close()
    audio_narr.close()
    for clip in clips_imagem:
        clip.close()
    
    return output_file
    
def criar_video_com_cenas(audio_path, midias, output_file, duracao, formato, noticia, roteiro):
    """Montagem nova. Devolve None em qualquer falha, para usar a montagem antiga."""
    clip = audio_narr = None
    try:
        noticia = noticia or {'titulo': roteiro[:80], 'resumo': ''}
        plano = cv_planejador.planejar(model, noticia, roteiro, CV)
        clip = cv_montagem.criar_clip(
            midias, plano, roteiro, duracao, formato, CV, audio=audio_path, assets=ASSETS_DIR,
            preparar_video=preparar_clip_video)
        audio_narr = AudioFileClip(audio_path)
        final = clip.set_audio(_mixar_musica_fundo(audio_narr, duracao, volume=CV['volume_musica']))
        final.write_videofile(
            output_file, fps=30 if formato == 'short' else 24, codec='libx264', audio_codec='aac',
            preset='medium' if formato == 'short' else 'veryfast',
            bitrate='8000k' if formato == 'short' else '5000k', threads=4)
        if CV['normalizar_loudness']:
            cv_montagem.normalizar_loudness(output_file, CV['loudness_lufs'])
        return output_file
    except Exception as e:
        print(f"⚠️ Cenas visuais falharam ({e}) — usando a montagem original")
        traceback.print_exc()
        return None
    finally:
        for c in (clip, audio_narr):
            if c is not None:
                c.close()


CV_FOTOS_USADAS = []      # evita repetir foto entre notícias do mesmo vídeo


def construir_clip_noticia_cenas(noticia, roteiro, duracao, audio, video_usuario=None):
    """Trecho do vídeo longo com cenas; None = usar o trecho original."""
    try:
        a = AudioFileClip(audio)
        fala = a.duration
        a.close()
        if video_usuario:
            itens = [{'midia': (video_usuario, 'video_local'), 'duracao': fala}]
        else:
            itens = montar_midias_para_texto(roteiro, fala)
            if CV.get('buscar_fotos_web'):
                cv_busca.aplicar(itens, noticia, model, ASSETS_DIR)
        t = 0.0
        for item in itens:
            item['inicio'] = t
            t += item['duracao']
        if not itens:
            return None
        itens[-1]['duracao'] += duracao - t          # cobre a pausa entre notícias
        plano = cv_planejador.planejar(model, noticia, roteiro, CV)
        palavras_audio = audio if os.path.exists(cv_tempos.sidecar(audio)) else None
        cfg = dict(CV)
        # A narração termina antes do fim do trecho: completa a estimativa de tempos
        clip = cv_montagem.criar_clip(itens, plano, roteiro, fala, 'long', cfg,
                                      audio=palavras_audio, assets=ASSETS_DIR,
                                      preparar_video=preparar_clip_video, usadas=CV_FOTOS_USADAS)
        pausa = clip.to_ImageClip(max(fala - 0.05, 0)).set_duration(duracao - fala)
        return concatenate_videoclips([clip, pausa]).set_duration(duracao)
    except Exception as e:
        print(f"  ⚠️ Cenas visuais falharam ({e}) — usando imagens como antes")
        return None


def fazer_upload_youtube(video_path, titulo, descricao, tags, thumbnail_path=None, publish_at=None):
    """Faz upload para YouTube"""
    try:
        creds_dict = json.loads(YOUTUBE_CREDENTIALS)
        print(f"CLIENT_ID em uso (YouTube): {creds_dict.get('client_id')}")  # <- linha temporária
        credentials = Credentials.from_authorized_user_info(creds_dict)
        youtube = build('youtube', 'v3', credentials=credentials)
        
        status = {
            'privacyStatus': 'public',
            'selfDeclaredMadeForKids': False
        }
        if publish_at is not None:
            # Agendamento: o vídeo sobe como privado e o YouTube o torna público no horário
            status['privacyStatus'] = 'private'
            status['publishAt'] = publish_at.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
            print(f"🗓️ Agendado para {status['publishAt']} (UTC)")
        
        body = {
            'snippet': {
                'title': titulo,
                'description': descricao,
                'tags': tags,
                'categoryId': '27'
            },
            'status': status
        }
        
        media = MediaFileUpload(video_path, resumable=True)
        request = youtube.videos().insert(
            part='snippet,status',
            body=body,
            media_body=media
        )
        
        response = request.execute()
        video_id = response['id']
        
        # Upload thumbnail
        if thumbnail_path and os.path.exists(thumbnail_path):
            print("📤 Fazendo upload da thumbnail...")
            try:
                youtube.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(thumbnail_path)
                ).execute()
                print("✅ Thumbnail configurada!")
            except Exception as e:
                print(f"❌ Erro thumbnail: {e}")
        
        return video_id
        
    except Exception as e:
        print(f"❌ Erro upload: {e}")
        raise

# ========================================
# VÍDEO LONGO — RESUMO DO DIA (curadoria opcional via Telegram)
# ========================================

# ── Card (lower third) do vídeo longo ───────────────────────────────────────

_AVISOU_FONTE = False

def _carregar_fonte(tamanho, negrito=True):
    """Prioriza a Poppins em assets/fonts/; depois fontes comuns do sistema."""
    global _AVISOU_FONTE
    if negrito:
        candidatos = [f'{ASSETS_DIR}/fonts/Poppins-Bold.ttf', f'{ASSETS_DIR}/fonts/Poppins-SemiBold.ttf',
                      '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
                      '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']
    else:
        candidatos = [f'{ASSETS_DIR}/fonts/Poppins-Medium.ttf', f'{ASSETS_DIR}/fonts/Poppins-Regular.ttf',
                      '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
                      '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']
    for caminho in candidatos:
        if os.path.exists(caminho):
            return ImageFont.truetype(caminho, tamanho)
    if not _AVISOU_FONTE:
        print("⚠️ Nenhuma fonte TTF encontrada (coloque Poppins-Bold.ttf em assets/fonts/)")
        _AVISOU_FONTE = True
    return ImageFont.load_default()


def _ajustar_texto(draw, texto, caminho_negrito, tam_max, tam_min, largura_max):
    """Reduz a fonte até o texto caber; se ainda não couber, corta com reticências."""
    for tam in range(tam_max, tam_min - 1, -2):
        fonte = _carregar_fonte(tam, negrito=caminho_negrito)
        if draw.textlength(texto, font=fonte) <= largura_max:
            return texto, fonte
    fonte = _carregar_fonte(tam_min, negrito=caminho_negrito)
    while len(texto) > 4 and draw.textlength(texto + '…', font=fonte) > largura_max:
        texto = texto[:-1].rstrip()
    return texto + '…', fonte


def renderizar_card(rotulo, headline, apoio=None):
    """
    Desenha o card (estilo telejornal): bloco vermelho com o rótulo à esquerda,
    barra escura com a manchete e faixa vermelha com a linha de apoio.
    Devolve uma imagem PIL RGBA com fundo transparente.
    """
    S = 2                       # supersampling para bordas suaves
    W, H = 1640, 200            # tamanho final (1x)
    BLOCO_W, ALTURA = 360, 170
    BARRA_X = BLOCO_W - 20

    def s(v):
        return int(round(v * S))

    img = Image.new('RGBA', (s(W), s(H)), (0, 0, 0, 0))

    # Sombra suave
    sombra = Image.new('RGBA', img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sombra).rectangle([s(30), s(30), s(W - 10), s(ALTURA + 18)], fill=(0, 0, 0, 120))
    sombra = sombra.filter(ImageFilter.GaussianBlur(s(14)))
    img = Image.alpha_composite(img, sombra)

    camada = Image.new('RGBA', img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)

    # Barra escura (manchete) e faixa vermelha (apoio)
    d.rectangle([s(BARRA_X), s(24), s(W), s(124)], fill=(28, 43, 54, 255))
    d.rectangle([s(BARRA_X), s(124), s(W), s(ALTURA)], fill=(214, 20, 58, 255))
    d.rectangle([s(BARRA_X), s(18), s(BARRA_X + int((W - BARRA_X) * 0.72)), s(24)], fill=(226, 24, 63, 255))

    # Bloco vermelho com gradiente vertical e canto inferior esquerdo arredondado
    grad = np.zeros((s(ALTURA), s(BLOCO_W), 4), dtype=np.uint8)
    topo, base = np.array([236, 30, 72]), np.array([172, 8, 38])
    for y in range(s(ALTURA)):
        grad[y, :, :3] = (topo + (base - topo) * (y / max(1, s(ALTURA) - 1))).astype(np.uint8)
    grad[:, :, 3] = 255
    bloco = Image.fromarray(grad, 'RGBA')
    mascara = Image.new('L', bloco.size, 0)
    md = ImageDraw.Draw(mascara)
    raio = s(40)
    try:
        md.rounded_rectangle([0, 0, bloco.size[0] - 1, bloco.size[1] - 1], radius=raio, fill=255)
        md.rectangle([0, 0, raio, raio], fill=255)                                   # canto sup. esquerdo reto
        md.rectangle([bloco.size[0] - raio, 0, bloco.size[0], bloco.size[1]], fill=255)  # lado direito reto
    except AttributeError:
        md.rectangle([0, 0, bloco.size[0], bloco.size[1]], fill=255)
    camada.paste(bloco, (0, 0), mascara)

    d = ImageDraw.Draw(camada)

    # Rótulo (ex.: "CANAL 55" -> duas linhas)
    linhas = rotulo.upper().split(' ', 1)
    fonte_rotulo = _carregar_fonte(s(68), negrito=True)
    alturas = []
    for ln in linhas:
        bb = d.textbbox((0, 0), ln, font=fonte_rotulo)
        alturas.append(bb[3] - bb[1])
    espaco = s(10)
    total = sum(alturas) + espaco * (len(linhas) - 1)
    y = (s(ALTURA) - total) // 2
    for ln, h in zip(linhas, alturas):
        bb = d.textbbox((0, 0), ln, font=fonte_rotulo)
        x = (s(BLOCO_W) - (bb[2] - bb[0])) // 2 - bb[0] - s(6)
        d.text((x, y - bb[1]), ln, font=fonte_rotulo, fill=(255, 255, 255, 255))
        y += h + espaco

    # Manchete (maiúsculas, cabe na barra)
    largura_util = s(W - BARRA_X - 90)
    texto_h, fonte_h = _ajustar_texto(d, headline.upper(), True, s(58), s(34), largura_util)
    bb = d.textbbox((0, 0), texto_h, font=fonte_h)
    d.text((s(BARRA_X + 44), s(74) - (bb[1] + bb[3]) // 2), texto_h, font=fonte_h, fill=(255, 255, 255, 255))

    # Linha de apoio
    if apoio:
        texto_a, fonte_a = _ajustar_texto(d, apoio, False, s(27), s(20), largura_util)
        bb = d.textbbox((0, 0), texto_a, font=fonte_a)
        d.text((s(BARRA_X + 44), s(147) - (bb[1] + bb[3]) // 2), texto_a, font=fonte_a, fill=(255, 255, 255, 255))

    img = Image.alpha_composite(img, camada)
    return img.resize((W, H), Image.LANCZOS)


def criar_card_clip(card, duracao):
    """Card animado (desliza + fade) para ficar sobre o trecho de UMA notícia."""
    img = renderizar_card(LONG_CARD_ROTULO, card['headline'], card.get('apoio'))
    w, h = img.size
    inicio = 0.5
    if LONG_CARD_SEGUNDOS > 0:
        dur = min(LONG_CARD_SEGUNDOS, duracao - inicio - 0.3)
    else:
        dur = duracao - inicio - 0.3          # durante toda a notícia
    dur = max(dur, 1.0)

    clip = ImageClip(np.array(img), duration=dur)        # o canal alfa vira máscara
    if dur > 2.5:
        clip = clip.crossfadein(0.5).crossfadeout(0.5)
    x = (1920 - w) // 2
    y_final = 1080 - h - 40

    def posicao(t):
        p = min(max(t / 0.6, 0.0), 1.0)
        ease = 1 - (1 - p) ** 3
        return (x, y_final + int((1 - ease) * 70))

    return clip.set_position(posicao).set_start(inicio)


def _limpar_html(texto):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', texto or '')).strip()


def _cortar_palavras(texto, limite):
    texto = texto.strip(' "\'.')
    if len(texto) <= limite:
        return texto
    corte = texto[:limite].rsplit(' ', 1)[0]
    return corte.strip(' ,;:-') or texto[:limite]


def _card_fallback(noticia):
    titulo = noticia['titulo']
    return {'headline': _cortar_palavras(' '.join(titulo.split()[:4]), 26),
            'apoio': _cortar_palavras(titulo, 100)}


def gerar_textos_card(noticias):
    """
    Uma chamada ao Gemini devolve, para cada notícia, a manchete curta do card
    ("Escala 6x1", "Ajuste Fiscal"...) e uma linha de apoio. Se algo falhar,
    usa o título da notícia.
    """
    blocos = []
    for i, n in enumerate(noticias, 1):
        resumo = _limpar_html(n.get('resumo', ''))[:300]
        blocos.append(f"{i}. TÍTULO: {n['titulo']}\n   RESUMO: {resumo}")
    prompt = f"""Para cada notícia abaixo, crie o texto de um card de telejornal.

{chr(10).join(blocos)}

REGRAS:
- "headline": manchete CURTÍSSIMA de 2 a 4 palavras, no máximo 24 caracteres, sem ponto final e sem aspas. Exemplos: "Blindados para Lula", "Tarcísio 2030", "Escala 6x1", "Ajuste Fiscal", "Bolsonaro na UTI".
- "apoio": uma frase factual de até 90 caracteres que complementa a manchete, sem opinião e sem repetir a manchete.
- Use SOMENTE informações presentes no título e no resumo. Não invente nada.
- Retorne APENAS um JSON: uma lista com {len(noticias)} objetos, na mesma ordem, no formato [{{"headline": "...", "apoio": "..."}}]"""

    cards = [_card_fallback(n) for n in noticias]
    try:
        resp = model.generate_content(prompt)
        texto = resp.text.strip().replace('```json', '').replace('```', '').strip()
        dados = json.loads(texto[texto.find('['):texto.rfind(']') + 1])
        for i, item in enumerate(dados[:len(noticias)]):
            h = _cortar_palavras(str(item.get('headline', '')), 28)
            a = _cortar_palavras(str(item.get('apoio', '')), 100)
            if len(h) >= 3:
                cards[i]['headline'] = h
            if len(a) >= 10:
                cards[i]['apoio'] = a
    except Exception as e:
        print(f"⚠️ Cards: usando títulos das notícias ({e})")
    return cards


def _clip_imagem_long(caminho, duracao):
    """ImageClip 1920x1080 com zoom Ken Burns centralizado."""
    clip = ImageClip(caminho, duration=duracao)
    clip = clip.resize(height=1080)
    if clip.w < 1920:
        clip = clip.resize(width=1920)
    clip = clip.crop(x_center=clip.w / 2, y_center=clip.h / 2, width=1920, height=1080)
    if clip.size != (1920, 1080):
        clip = clip.resize((1920, 1080))
    clip = aplicar_zoom(clip, duracao, 0.03)
    return clip.set_position(('center', 'center'))


def montar_midias_para_texto(roteiro, duracao):
    """
    Divide o roteiro de UMA notícia em frases, escolhe uma imagem do repositório
    para cada uma e distribui `duracao` proporcionalmente às palavras.
    (Mesma lógica de busca do short, mas SEM curadoria por mídia.)
    """
    frases = [s.strip() for s in re.split(r'[.!?]\s+', roteiro) if len(s.strip()) > 20]
    if not frases and roteiro.strip():
        frases = [roteiro.strip()]
    total_palavras = sum(len(f.split()) for f in frases) or 1

    itens = []
    for frase in frases:
        midia = buscar_midias_final(frase, quantidade=1)
        if midia:
            itens.append({
                'midia': midia[0],
                'duracao': duracao * len(frase.split()) / total_palavras
            })
    return itens


def construir_clip_noticia_imagens(roteiro, duracao):
    """Monta o trecho de UMA notícia com imagens do repositório (duração exata)."""
    import glob
    itens = [m for m in montar_midias_para_texto(roteiro, duracao)
             if m['midia'][1] in ('foto_local', 'imagem_local') and os.path.exists(m['midia'][0])]

    if not itens:
        genericas = (glob.glob(f'{ASSETS_DIR}/genericas/*.jpg') +
                     glob.glob(f'{ASSETS_DIR}/genericas/*.jpeg') +
                     glob.glob(f'{ASSETS_DIR}/genericas/*.png'))
        if genericas:
            itens = [{'midia': (random.choice(genericas), 'imagem_local'), 'duracao': duracao}]

    # Redistribui para que a soma seja exatamente `duracao` (sem buracos nem sobras)
    soma = sum(i['duracao'] for i in itens) or 1
    escala = duracao / soma

    clips = []
    t = 0.0
    for item in itens:
        d = item['duracao'] * escala
        try:
            clips.append(_clip_imagem_long(item['midia'][0], d).set_start(t))
            t += d
        except Exception as e:
            print(f"  ⚠️ Erro ao montar imagem: {e}")

    if not clips:
        print("  ⚠️ Nenhuma imagem disponível — usando tela preta neste trecho")
        return ColorClip(size=(1920, 1080), color=(0, 0, 0), duration=duracao)

    # Se alguma imagem falhou, estica o último clip para cobrir o tempo restante
    if t < duracao - 0.05:
        ultimo = clips[-1]
        clips[-1] = ultimo.set_duration(ultimo.duration + (duracao - t))
    return CompositeVideoClip(clips, size=(1920, 1080)).set_duration(duracao)


def construir_clip_noticia_video(caminho, duracao):
    """Trecho de UMA notícia usando o vídeo enviado pelo usuário (corta o excedente)."""
    clip = preparar_clip_video(caminho, duracao, orientacao='long')
    if clip is None:
        return None
    # Se o vídeo for até ~1s mais curto, o último frame é repetido
    return clip.set_duration(duracao)


def _validar_video_usuario(caminho, duracao_necessaria):
    """Aceita vídeos com no máximo 1s a menos que a narração."""
    d = obter_duracao_video(caminho)
    if d is None:
        return False, "Não consegui ler esse vídeo."
    if d < duracao_necessaria - 1.0:
        return False, (f"O vídeo tem {d:.0f}s, mas esta notícia precisa de pelo menos "
                       f"{duracao_necessaria:.0f}s.")
    if d > duracao_necessaria + 0.5:
        return True, f"Vídeo recebido ({d:.0f}s) — vou cortar para {duracao_necessaria:.0f}s."
    return True, f"Vídeo recebido ({d:.0f}s)."


def _preparar_thumbnail(caminho):
    """Converte para JPEG e garante menos de 2 MB (limite do YouTube)."""
    try:
        img = Image.open(caminho).convert('RGB')
        img.thumbnail((1920, 1080))
        destino = os.path.splitext(caminho)[0] + '_yt.jpg'
        for qualidade in (92, 85, 75, 65):
            img.save(destino, 'JPEG', quality=qualidade)
            if os.path.getsize(destino) < 2 * 1024 * 1024:
                break
        return destino
    except Exception as e:
        print(f"⚠️ Erro ao preparar thumbnail: {e}")
        return None


def gerar_titulo_longo(noticias):
    manchetes = '\n'.join(f"- {n['titulo']}" for n in noticias)
    prompt = f"""Crie UM título de vídeo do YouTube em português do Brasil (máximo 85 caracteres) para um resumo diário de notícias com estas manchetes:

{manchetes}

REGRAS: destaque o assunto mais importante, tom jornalístico, sem clickbait enganoso, sem emojis, sem aspas. Retorne APENAS o título."""
    try:
        resp = model.generate_content(prompt)
        titulo = resp.text.strip().split('\n')[0].strip(' "\'*#')
        if len(titulo) >= 10:
            return titulo[:100]
    except Exception as e:
        print(f"⚠️ Erro ao gerar título: {e}")
    return f"Resumo do dia: {noticias[0]['titulo']}"[:100]


def _fmt_timestamp(segundos):
    s = int(segundos)
    h, resto = divmod(s, 3600)
    m, sec = divmod(resto, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def montar_descricao_longo(capitulos, noticias):
    """Descrição com capítulos (timestamps) e fontes."""
    linhas = ["Resumo das principais notícias do dia.", "", "⏱️ Capítulos:"]
    for inicio, titulo in capitulos:
        linhas.append(f"{_fmt_timestamp(inicio)} {titulo[:70]}")
    linhas += ["", "📰 Fontes:"]
    for n in noticias:
        if n.get('link'):
            linhas.append(f"- {n['link']}")
    linhas += ["", "🔔 Inscreva-se!", "#noticias #politica #brasil"]
    return '\n'.join(linhas).replace('<', '').replace('>', '')[:4900]


def main_longo():
    """Resumo do dia: N notícias, 1 narração por notícia, curadoria por notícia via Telegram."""
    print("🎬 Iniciando VÍDEO LONGO (resumo do dia)...")
    os.makedirs(VIDEOS_DIR, exist_ok=True)
    os.makedirs(ASSETS_DIR, exist_ok=True)
    os.makedirs(LONG_TEMP_DIR, exist_ok=True)

    # ── Curador (opcional) ───────────────────────────────────────────────────
    curador = None
    if USAR_CURACAO_ENV:
        if CURADOR_LONGO_DISPONIVEL:
            try:
                curador = TelegramCuratorLongo()
            except Exception as e:
                print(f"⚠️ Curadoria do longo indisponível: {e} — modo automático")
        else:
            print("⚠️ telegram_curator_longo.py não encontrado — modo automático")

    # ── 1. Notícias e roteiros ───────────────────────────────────────────────
    noticias = buscar_noticias(quantidade=LONG_NUM_NOTICIAS)
    if isinstance(noticias, dict):
        noticias = [noticias]
    if not noticias:
        print("❌ Nenhuma notícia encontrada")
        return

    roteiros = gerar_roteiro_segmentado(noticias, duracao_por_noticia=LONG_SEGUNDOS_POR_NOTICIA)
    segmentos = roteiros['segmentos']
    if len(segmentos) < 2:
        print("❌ Roteiros insuficientes para um vídeo longo")
        return

    # ── 2. Uma narração por notícia (mesma voz em todas; duração real de cada uma) ──
    destinos = [f'{LONG_TEMP_DIR}/narracao_{i}.mp3' for i in range(1, len(segmentos) + 1)]
    try:
        provedor_voz = criar_audios_consistentes([sg['roteiro'] for sg in segmentos], destinos)
    except TTSFalhou as e:
        _abortar_por_tts(e, curador.enviar_mensagem if curador else None)
    print(f"🎙️ Voz usada no vídeo inteiro: {provedor_voz}")

    itens = []
    for i, (seg, audio_i) in enumerate(zip(segmentos, destinos), 1):
        a = AudioFileClip(audio_i)
        dur = a.duration
        a.close()
        itens.append({
            'noticia': seg['noticia'],
            'roteiro': seg['roteiro'],
            'audio': audio_i,
            'duracao_audio': dur,
            'duracao_clip': dur + LONG_PAUSA_ENTRE_NOTICIAS,
            'video_usuario': None,
        })
        print(f"  ⏱️ Notícia {i}: {dur:.1f}s")

    titulo_completo = gerar_titulo_longo([it['noticia'] for it in itens])
    print(f"🎯 Título: {titulo_completo}")

    # Textos do card (manchete curta + linha de apoio) de cada notícia
    if LONG_CARD:
        for it, card in zip(itens, gerar_textos_card([it['noticia'] for it in itens])):
            it['card'] = card
            print(f"  🏷️ Card: {card['headline']} — {card['apoio']}")

    # ── 3. Curadoria: fonte de cada notícia, thumbnail e agendamento ─────────
    agendamento = None
    thumbnail_path = None
    if curador:
        try:
            curador.enviar_resumo([(it['noticia']['titulo'], it['duracao_audio'],
                                    (it.get('card') or {}).get('headline')) for it in itens])
            for n, it in enumerate(itens, 1):
                it['video_usuario'] = curador.perguntar_fonte(
                    n, len(itens), it['noticia']['titulo'], it['duracao_audio'],
                    destino_base=f'{LONG_TEMP_DIR}/video_usuario_{n}',
                    validar=lambda caminho, d=it['duracao_audio']: _validar_video_usuario(caminho, d),
                    timeout=LONG_TIMEOUT_PERGUNTA)
            bruta = curador.solicitar_thumbnail(
                titulo_completo, destino_base=f'{LONG_TEMP_DIR}/thumbnail',
                timeout=LONG_TIMEOUT_PERGUNTA)
            if bruta:
                thumbnail_path = _preparar_thumbnail(bruta)
            agendamento = curador.perguntar_agendamento(timeout=LONG_TIMEOUT_PERGUNTA)
            curador.enviar_mensagem("🎞️ Tudo certo! Montando o vídeo agora — aviso quando terminar.")
        except Exception as e:
            print(f"⚠️ Erro na curadoria do longo: {e} — seguindo com o que já foi respondido")
            traceback.print_exc()

    # ── 4. Montagem ──────────────────────────────────────────────────────────
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    video_path = f'{VIDEOS_DIR}/long_{timestamp}.mp4'
    print(f"📹 Arquivo: {video_path}")

    clips_noticia, audios, capitulos = [], [], []
    inicio = 0.0
    try:
        for n, it in enumerate(itens, 1):
            d = it['duracao_clip']
            clip = None
            if it['video_usuario'] and cenas_ativas('long'):
                print(f"  🎬 Notícia {n}: vídeo enviado + legendas e dados")
                clip = construir_clip_noticia_cenas(it['noticia'], it['roteiro'], d, it['audio'],
                                                    video_usuario=it['video_usuario'])
            if clip is None and it['video_usuario']:
                print(f"  🎬 Notícia {n}: vídeo enviado por você")
                clip = construir_clip_noticia_video(it['video_usuario'], d)
                if clip is None:
                    print(f"  ⚠️ Falha no vídeo enviado — usando imagens do repositório")
            if clip is None and cenas_ativas('long'):
                clip = construir_clip_noticia_cenas(it['noticia'], it['roteiro'], d, it['audio'])
            if clip is None:
                print(f"  🖼️ Notícia {n}: imagens do repositório")
                clip = construir_clip_noticia_imagens(it['roteiro'], d)
            if it.get('card'):
                try:
                    card_clip = criar_card_clip(it['card'], d)
                    clip = CompositeVideoClip([clip, card_clip], size=(1920, 1080)).set_duration(d)
                except Exception as e:
                    print(f"  ⚠️ Card não aplicado na notícia {n}: {e}")
            clips_noticia.append(clip)
            audios.append(AudioFileClip(it['audio']).set_start(inicio))
            capitulos.append((inicio, it['noticia']['titulo']))
            inicio += d
        duracao_total = inicio
        print(f"⏱️ Duração total: {duracao_total:.1f}s (~{duracao_total / 60:.1f} min)")

        print("🎬 Compondo vídeo...")
        video_base = concatenate_videoclips(clips_noticia, method='compose')
        narracao = CompositeAudioClip(audios).set_duration(duracao_total)
        audio_final = _mixar_musica_fundo(narracao, duracao_total, volume=0.06)
        video_final = video_base.set_audio(audio_final)

        print("💾 Renderizando...")
        video_final.write_videofile(
            video_path,
            fps=24,
            codec='libx264',
            audio_codec='aac',
            preset='veryfast',
            bitrate='5000k',
            threads=4
        )
        if cenas_ativas('long') and CV['normalizar_loudness']:
            cv_montagem.normalizar_loudness(video_path, CV['loudness_lufs'])
        for c in [video_final] + audios + clips_noticia:
            try:
                c.close()
            except Exception:
                pass
    except Exception as e:
        print(f"❌ Erro na montagem: {e}")
        traceback.print_exc()
        if curador:
            try:
                curador.enviar_mensagem(f"❌ Erro na montagem do vídeo longo: {str(e)[:200]}")
            except Exception:
                pass
        return
    print("✅ Vídeo criado!")

    # ── 5. Upload (imediato ou agendado) ─────────────────────────────────────
    titulo = titulo_completo[:100]
    descricao = montar_descricao_longo(capitulos, [it['noticia'] for it in itens])
    tags = ['noticias', 'informacao', 'politica', 'brasil', 'resumo do dia']

    publish_at = None
    if agendamento is not None:
        if agendamento > datetime.now(timezone.utc) + timedelta(minutes=2):
            publish_at = agendamento
        else:
            print("⚠️ O horário escolhido já passou durante a montagem — publicando agora")

    print("\n📤 Upload YouTube...")
    try:
        video_id = fazer_upload_youtube(video_path, titulo, descricao, tags,
                                        thumbnail_path, publish_at=publish_at)
        url = f'https://youtube.com/watch?v={video_id}'
        quando = (publish_at.astimezone(agendamento.tzinfo).strftime('%d/%m às %H:%M')
                  if publish_at else None)
        print(f"✅ {'Agendado para ' + quando if quando else 'Publicado'}!\n🔗 {url}")

        log_file = 'videos_gerados.json'
        logs = []
        if os.path.exists(log_file):
            with open(log_file, 'r', encoding='utf-8') as f:
                logs = json.load(f)
        logs.append({
            'data': datetime.now().isoformat(),
            'tipo': 'long',
            'tema': titulo_completo,
            'titulo': titulo,
            'duracao': duracao_total,
            'video_id': video_id,
            'url': url,
            'noticias': len(itens),
            'videos_do_usuario': sum(1 for it in itens if it['video_usuario']),
            'agendado_para': publish_at.isoformat() if publish_at else None,
            'com_thumbnail_custom': thumbnail_path is not None
        })
        with open(log_file, 'w', encoding='utf-8') as f:
            json.dump(logs, f, indent=2, ensure_ascii=False)

        if curador:
            try:
                estado = f"⏰ Agendado para <b>{quando}</b>" if quando else "✅ Publicado"
                curador.enviar_mensagem(f"{estado}\n📺 {titulo}\n🔗 {url}")
            except Exception:
                pass
    except Exception as e:
        print(f"❌ Erro no upload YouTube: {e}")
        traceback.print_exc()
        if curador:
            try:
                curador.enviar_mensagem(f"❌ Erro no upload do vídeo longo: {str(e)[:200]}")
            except Exception:
                pass

    shutil.rmtree(LONG_TEMP_DIR, ignore_errors=True)
    print("\n" + "=" * 60)
    print("✅ WORKFLOW LONGO CONCLUÍDO")
    print("=" * 60)


def main():
    if VIDEO_TYPE == 'long':
        return main_longo()
    
    print(f"{'📱' if VIDEO_TYPE == 'short' else '🎬'} Iniciando...")
    
    os.makedirs(VIDEOS_DIR, exist_ok=True)
    os.makedirs(ASSETS_DIR, exist_ok=True)
    
    # Buscar notícia
    noticia = buscar_noticias()
    if noticia:
        titulo_video = noticia['titulo']
        keywords = titulo_video.split()[:5]
        print(f"📰 Notícia: {titulo_video}")
    else:
        tema = random.choice(config.get('temas', ['política brasileira']))
        print(f"📝 Tema: {tema}")
        info = gerar_titulo_especifico(tema)
        titulo_video = info['titulo']
        keywords = info['keywords']
    
    print(f"🎯 Título: {titulo_video}")
    
    # Gerar roteiro
    print("✍️ Gerando roteiro...")
    roteiro = gerar_roteiro(VIDEO_TYPE, titulo_video, noticia)
    
    # Criar áudio
    audio_path = f'{ASSETS_DIR}/audio.mp3'
    try:
        criar_audio(roteiro, audio_path)
    except TTSFalhou as e:
        notificar = None
        if USAR_CURACAO:
            try:
                notificar = TelegramCuratorNoticias().enviar_mensagem
            except Exception:
                pass
        _abortar_por_tts(e, notificar)
    
    audio_clip = AudioFileClip(audio_path)
    duracao = audio_clip.duration
    audio_clip.close()
    print(f"⏱️ {duracao:.1f}s")
    
    # Buscar mídias
    midias_sincronizadas = analisar_roteiro_e_buscar_midias(roteiro, duracao, noticia)
    
    # Complementar se necessário
    if len(midias_sincronizadas) < 3:
        print("⚠️ Complementando...")
        extras = buscar_midias_final(['brasil'], quantidade=5)
        tempo_restante = duracao - sum([m['duracao'] for m in midias_sincronizadas])
        duracao_extra = tempo_restante / len(extras) if extras else 0
        # Evita clips com duração zero/negativa/minúscula
        if duracao_extra < 0.1:
            extras = []
        for extra in extras:
            midias_sincronizadas.append({
                'midia': extra,
                'inicio': duracao - tempo_restante,
                'duracao': duracao_extra
            })
            tempo_restante -= duracao_extra
    
    # Definir video_path
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    video_path = f'{VIDEOS_DIR}/{VIDEO_TYPE}_{timestamp}.mp4'
    print(f"📹 Arquivo: {video_path}")
    
    # Montar vídeo
    print("🎥 Montando vídeo...")
    try:
        formato = 'short' if VIDEO_TYPE == 'short' else 'long'
        resultado = None
        if cenas_ativas(formato):
            resultado = criar_video_com_cenas(audio_path, midias_sincronizadas, video_path,
                                              duracao, formato, noticia, roteiro)
        if not resultado and VIDEO_TYPE == 'short':
            resultado = criar_video_short_sem_legendas(
                audio_path, midias_sincronizadas, video_path, duracao)
        elif not resultado:
            resultado = criar_video_long_sem_legendas(
                audio_path, midias_sincronizadas, video_path, duracao)
        
        if not resultado:
            print("❌ Erro ao criar vídeo")
            return
        print("✅ Vídeo criado!")
        
    except Exception as e:
        print(f"❌ Erro: {e}")
        import traceback
        traceback.print_exc()
        return
    
    # Preparar metadados
    titulo_completo = titulo_video  # título original para thumbnail e Telegram
    titulo = titulo_video[:60] if len(titulo_video) <= 60 else titulo_video[:57] + '...'
    if VIDEO_TYPE == 'short':
        titulo += ' #shorts'
    
    descricao = roteiro[:300] + '...\n\n🔔 Inscreva-se!\n#' + ('shorts' if VIDEO_TYPE == 'short' else 'noticias')
    tags = ['noticias', 'informacao', 'politica', 'brasil']
    if VIDEO_TYPE == 'short':
        tags.append('shorts')
    
    # Thumbnail
    thumbnail_path = None
    if USAR_CURACAO:
        print("\n" + "="*60)
        print("🖼️ VERIFICANDO THUMBNAIL")
        print("="*60)
        thumbnail_custom = f'{ASSETS_DIR}/thumbnail_custom.jpg'
        if os.path.exists(thumbnail_custom):
            print("✅ Thumbnail já recebida")
            thumbnail_path = thumbnail_custom
        else:
            try:
                curator = TelegramCuratorNoticias()
                thumbnail_path = curator.solicitar_thumbnail(titulo, timeout=1200)
                if thumbnail_path:
                    print(f"✅ Thumbnail: {thumbnail_path}")
                else:
                    print("⚠️ Thumbnail automática")
            except Exception as e:
                print(f"⚠️ Erro: {e}")
    
    # Upload YouTube
    print("\n📤 Upload YouTube...")
    try:
        video_id = fazer_upload_youtube(
            video_path, titulo, descricao, tags, thumbnail_path)
        
        url = f'https://youtube.com/{"shorts/" if VIDEO_TYPE == "short" else "watch?v="}{video_id}'
        print(f"✅ Publicado!\n🔗 {url}")
        
        # Log — somente uma vez
        log_entry = {
            'data': datetime.now().isoformat(),
            'tipo': VIDEO_TYPE,
            'tema': titulo_video,
            'titulo': titulo,
            'duracao': duracao,
            'video_id': video_id,
            'url': url,
            'com_legendas': False,
            'com_thumbnail_custom': thumbnail_path is not None
        }
        log_file = 'videos_gerados.json'
        logs = []
        if os.path.exists(log_file):
            with open(log_file, 'r', encoding='utf-8') as f:
                logs = json.load(f)
        logs.append(log_entry)
        with open(log_file, 'w', encoding='utf-8') as f:
            json.dump(logs, f, indent=2, ensure_ascii=False)
        
        # ── 1. DISTRIBUIÇÃO MULTIPLATAFORMA ─────────────────────────────
        thumb_youtube = thumbnail_path  # customizada pelo usuário (prioridade)
        try:
            from distribuidor import distribuir
            resultado_dist = distribuir(
                titulo=titulo_completo,
                roteiro=roteiro,
                url_youtube=url,
                tags=tags,
                thumbnail_path=thumbnail_path,
                video_path=video_path,
                midias_sincronizadas=midias_sincronizadas
            )
 
            # Se não há thumbnail customizada, usa a gerada pelo distribuidor
            if not thumb_youtube and resultado_dist.get('thumbnail_916'):
                thumb_youtube = resultado_dist['thumbnail_916']
                print(f"🖼️ Usando thumbnail Canal 55 9:16 no YouTube")
 
        except Exception as e:
            print(f"⚠️ Distribuição falhou (não crítico): {e}")
            import traceback
            traceback.print_exc()
 
        # Atualiza thumbnail no YouTube se tiver uma gerada
        if thumb_youtube and os.path.exists(thumb_youtube):
            try:
                creds_dict = json.loads(YOUTUBE_CREDENTIALS)
                credentials = Credentials.from_authorized_user_info(creds_dict)
                youtube_svc = build('youtube', 'v3', credentials=credentials)
                youtube_svc.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(thumb_youtube)
                ).execute()
                print("✅ Thumbnail Canal 55 aplicada no YouTube!")
            except Exception as e:
                print(f"⚠️ Erro ao aplicar thumbnail no YouTube: {e}")
        
        # ── 2. ENVIO PARA BOT PESSOAL (curadoria) ───────────────────────
        if USAR_CURACAO:
            print("\n" + "="*60)
            print("📱 ENVIANDO PARA TELEGRAM (bot pessoal)")
            print("="*60)
            try:
                curator = TelegramCuratorNoticias()
                tamanho_mb = os.path.getsize(video_path) / (1024 * 1024)
                print(f"   📦 Tamanho: {tamanho_mb:.2f} MB")
                
                if tamanho_mb <= 50:
                    print("   📤 Enviando arquivo direto...")
                    sucesso = curator.enviar_video_publicado(
                        video_path=video_path,
                        titulo=titulo,
                        descricao=descricao,
                        tags=tags,
                        url_youtube=url
                    )
                    print("✅ Enviado!" if sucesso else "⚠️ Falha ao enviar")
                else:
                    print("   📦 Vídeo > 50 MB - criando release no GitHub...")
                    from create_release import criar_release_com_video
                    release_info = criar_release_com_video(
                        video_path=video_path,
                        titulo=titulo,
                        descricao=descricao
                    )
                    if release_info:
                        download_url = release_info['download_url']
                        tag_name     = release_info['tag_name']
                        print(f"   ✅ Release criada! 🔗 {download_url}")
                        curator.enviar_link_download(
                            download_url=download_url,
                            titulo=titulo,
                            descricao=descricao,
                            tags=tags,
                            url_youtube=url,
                            duracao=duracao,
                            tamanho_mb=tamanho_mb,
                            tag_name=tag_name
                        )
                        # SEM aguardar_confirmacao_download — encerra imediatamente
                        print("💡 Baixe o vídeo pelo link acima quando quiser")
                    else:
                        print("❌ Erro ao criar release")
                        curator.enviar_mensagem(
                            f"⚠️ <b>Vídeo muito grande ({tamanho_mb:.2f} MB)</b>\n\n"
                            f"📺 {titulo}\n🔗 YouTube: {url}\n\n"
                            f"📁 Disponível nos GitHub Actions Artifacts por 7 dias"
                        )
            except Exception as e:
                print(f"⚠️ Erro ao enviar para bot pessoal: {e}")
                import traceback
                traceback.print_exc()
    
    except Exception as e:
        print(f"❌ Erro no upload YouTube: {e}")
        import traceback
        traceback.print_exc()
    
    # Encerramento limpo — sem sys.exit()
    print("\n" + "="*60)
    print("✅ WORKFLOW CONCLUÍDO")
    print("="*60)


if __name__ == '__main__':
    main()