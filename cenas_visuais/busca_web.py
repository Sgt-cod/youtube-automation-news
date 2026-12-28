"""
Foto de pessoa sem pasta no repositório: Wikipedia/Wikimedia Commons, só licença livre.
Anti-homônimo: nome completo + pelo menos um termo de contexto da própria notícia.
Nada é gravado em assets/.
"""
import json
import os
import re
import tempfile

import requests

from .validacao import norm

from .estilo import CREDITOS
WIKI = 'https://pt.wikipedia.org/w/api.php'
COMMONS = 'https://commons.wikimedia.org/w/api.php'
CABECALHO = {'User-Agent': 'Canal55Videos/1.0 (https://github.com/Sgt-cod/youtube-automation-news)'}
LICENCA = re.compile(r'^(cc0|cc by(-sa)?( \d.*)?|public domain)', re.I)


def identificar(modelo, noticia):
    prompt = f"""Notícia: {noticia.get('titulo', '')}. {noticia.get('resumo', '')[:2000]}

Qual é a pessoa adulta e pública que é o centro desta notícia? Nunca indique vítima ou menor.
Responda só JSON: {{"nome": "nome completo como na notícia", "contexto": ["profissão ou área, com palavras da notícia"]}}
Se não houver, {{"nome": ""}}."""
    texto = modelo.generate_content(prompt).text
    return json.loads(texto[texto.find('{'):texto.rfind('}') + 1])


def pessoa_valida(pessoa, noticia):
    base = norm(f"{noticia.get('titulo', '')} {noticia.get('resumo', '')}")
    nome = norm(pessoa.get('nome', ''))
    pessoa['contexto'] = [norm(c) for c in pessoa.get('contexto') or []
                          if isinstance(c, str) and len(c) > 3 and norm(c) in base
                          and norm(c) not in ('brasil', 'brasileiro', 'brasileira')]
    return bool(len(nome.split()) >= 2 and nome in base and pessoa['contexto'])


def tem_pasta(nome, assets):
    partes = set(norm(nome).split())
    base = os.path.join(assets, 'politicos')
    return os.path.isdir(base) and any(set(norm(p).split('_')) <= partes for p in os.listdir(base))


def _get(http, url, **params):
    r = http(url, params={'format': 'json', **params}, headers=CABECALHO, timeout=15)
    r.raise_for_status()
    return r.json().get('query', {}).get('pages', {}).values()


def _baixar(http, arquivo, destino):
    for pag in _get(http, COMMONS, action='query', titles=f'File:{arquivo}', prop='imageinfo',
                    iiprop='url|extmetadata|mime', iiurlwidth=1600):
        info = (pag.get('imageinfo') or [{}])[0]
        meta = info.get('extmetadata', {})
        licenca = meta.get('LicenseShortName', {}).get('value', '')
        if info.get('mime') not in ('image/jpeg', 'image/png') or not LICENCA.match(licenca):
            return None
        r = http(info.get('thumburl') or info['url'], headers=CABECALHO, timeout=30)
        r.raise_for_status()
        ext = '.png' if info['mime'] == 'image/png' else '.jpg'
        fd, caminho = tempfile.mkstemp(suffix=ext, dir=destino)
        with os.fdopen(fd, 'wb') as f:
            f.write(r.content)
        autor = re.sub(r'<[^>]+>', '', meta.get('Artist', {}).get('value', '')).strip()[:40]
        CREDITOS[caminho] = f'Foto: {autor or "Wikimedia Commons"} · {licenca} · Wikimedia'
        return caminho
    return None


def buscar(pessoa, destino, http=requests.get, maximo=3):
    nome, contexto = norm(pessoa['nome']), pessoa['contexto']
    partes = set(nome.split())
    arquivos, achadas = [], []
    for pag in _get(http, WIKI, action='query', generator='search', gsrsearch=pessoa['nome'],
                    gsrlimit=5, prop='pageimages|extracts', piprop='name', exintro=1,
                    explaintext=1):
        titulo = set(norm(re.sub(r'\(.*?\)', '', pag.get('title', ''))).split())
        if (partes <= titulo and pag.get('pageimage')
                and any(c in norm(pag.get('extract', '')) for c in contexto)):
            arquivos.append(pag['pageimage'])
    for pag in _get(http, COMMONS, action='query', generator='search',
                    gsrsearch=f'"{pessoa["nome"]}"', gsrnamespace=6, gsrlimit=10,
                    prop='imageinfo', iiprop='extmetadata'):
        meta = (pag.get('imageinfo') or [{}])[0].get('extmetadata', {})
        texto = norm(pag.get('title', '') + ' ' + meta.get('ImageDescription', {}).get('value', ''))
        if nome in texto and any(c in texto for c in contexto):
            arquivos.append(pag['title'].split(':', 1)[-1])
    for arquivo in dict.fromkeys(a.replace('_', ' ') for a in arquivos):
        caminho = _baixar(http, arquivo, destino)
        if caminho:
            achadas.append(caminho)
        if len(achadas) >= maximo:
            break
    return achadas


def aplicar(itens, noticia, modelo, assets='assets'):
    """Troca fotos genéricas pelas fotos da pessoa. Nunca levanta exceção."""
    try:
        genericas = [i for i in itens if 'genericas' in str(i['midia'][0])]
        if not genericas:
            return
        pessoa = identificar(modelo, noticia)
        if not pessoa_valida(pessoa, noticia) or tem_pasta(pessoa['nome'], assets):
            return
        fotos = buscar(pessoa, tempfile.mkdtemp(prefix='c55_web_'))
        print(f"🌐 {pessoa['nome']}: {len(fotos)} foto(s) livre(s) encontrada(s)")
        for item, foto in zip(genericas[::2] if len(genericas) > len(fotos) else genericas, fotos):
            item['midia'] = (foto, 'imagem_local')
    except Exception as e:
        print(f"⚠️ Busca de foto na web ignorada ({type(e).__name__}: {e})")
