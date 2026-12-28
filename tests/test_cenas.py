import copy
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, 'tests')]

from cenas_visuais import busca_web, config, estilo, fotos, montagem, tempos, validacao  # noqa: E402
from cenas_visuais.graficos import CenaDados  # noqa: E402
import dados_exemplo as D  # noqa: E402


def validar(cena, noticia=D.NOTICIA_ECONOMIA, roteiro=D.ROTEIRO_ECONOMIA):
    return validacao.validar_cena(cena, noticia, roteiro)


class Validacao(unittest.TestCase):
    def test_exemplos_validos(self):
        for n, r, p in ((D.NOTICIA_ECONOMIA, D.ROTEIRO_ECONOMIA, D.PLANO_ECONOMIA),
                        (D.NOTICIA_VOTACAO, D.ROTEIRO_VOTACAO, D.PLANO_VOTACAO)):
            for c in p['cenas']:
                validar(copy.deepcopy(c), n, r)

    def test_recusas(self):
        base = D.PLANO_ECONOMIA['cenas'][0]
        for mudanca in ({'dados': {'valor': 9.9}}, {'unidade': 'R$'}, {'unidade': ''},
                        {'fonte': ''}, {'fonte': 'Datafolha'},
                        {'texto_narrado': 'frase que não existe'}, {'tipo': 'html'}):
            with self.subTest(mudanca), self.assertRaises(validacao.CenaInvalida):
                validar({**copy.deepcopy(base), **mudanca})

    def test_escala(self):
        achados = validacao.numeros('custo de r$ 2,5 bilhoes')
        validacao._confere_numero(2.5, 'R$ bilhões', achados)
        with self.assertRaises(validacao.CenaInvalida):
            validacao._confere_numero(2.5, 'R$ milhões', achados)

    def test_plano_lixo_nao_derruba(self):
        for lixo in (None, [], {'cenas': 'x'}, {'cenas': [1, {'tipo': 'numero', 'dados': 3}]}):
            self.assertEqual(validacao.validar_plano(lixo, D.NOTICIA_ECONOMIA, 'r')['cenas'], [])


class Montagem(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(config.PADRAO)
        self.plano = validacao.validar_plano(copy.deepcopy(D.PLANO_ECONOMIA), D.NOTICIA_ECONOMIA,
                                             D.ROTEIRO_ECONOMIA)
        self.pal = tempos.palavras_com_tempo(D.ROTEIRO_ECONOMIA, 34.0)
        self.itens = [{'midia': ('a.jpg', 'imagem_local'), 'inicio': 0.0, 'duracao': 34.0}]

    def montar(self):
        return montagem.montar_timeline(self.itens, self.plano, self.pal, 34.0, self.cfg)

    def test_contigua_sem_dados_seguidos_e_com_gancho(self):
        ps = self.montar()
        self.assertEqual(ps[0]['ini'], 0)
        self.assertAlmostEqual(ps[-1]['fim'], 34.0)
        for a, b in zip(ps, ps[1:]):
            self.assertAlmostEqual(a['fim'], b['ini'])
            self.assertFalse(a['tipo'] == 'dados' and b['tipo'] == 'dados')
        self.assertEqual(ps[0]['tipo'], 'foto')
        self.assertTrue(any(p['tipo'] == 'dados' for p in ps))

    def test_video_enviado_tambem_recebe_dados(self):
        self.itens[0].update(midia=('v.mp4', 'video_local'), customizado=True)
        self.assertTrue(any(p['tipo'] == 'dados' for p in self.montar()))

    def test_nao_repete_foto_em_seguida(self):
        foto = fotos.fotos_da_pasta(f'{RAIZ}/assets/genericas')[0]
        usadas = []
        itens = [{'midia': (foto, 'imagem_local'), 'inicio': 4.0 * i, 'duracao': 4.0} for i in range(5)]
        ps = montagem.montar_timeline(itens, {'cenas': []}, self.pal, 20.0, self.cfg)
        montagem._construir(ps, {'cenas': []}, self.pal, estilo.Layout('short'), RAIZ, usadas)
        self.assertEqual(len(usadas), len(set(usadas)))
        self.assertAlmostEqual(ps[-1]['fim'], 20.0)

    def test_numero_aparece_sem_periodo_e_sem_gemini(self):
        noticia = {'titulo': 'EXEMPLO: 40% dos brasileiros não confiam no STF', 'resumo': '',
                   'link': 'https://g1.globo.com/x'}
        roteiro = 'Pesquisa acende alerta. Segundo o levantamento, 40% dos brasileiros não confiam no STF.'
        autos = validacao.cenas_automaticas(noticia, roteiro, [])
        self.assertEqual(autos[0]['dados']['valor'], 40)
        self.assertTrue(autos[0]['periodo'].startswith('Noticiado em'))
        self.assertEqual(validacao.cenas_automaticas(noticia, 'Foram 77% dos votos.', []), [])

    def test_busca_web_recusa_homonimo(self):
        noticia = {'titulo': 'EXEMPLO: Maria Teste, jogadora de futebol de areia', 'resumo': ''}

        class R:
            def __init__(self, d): self.d, self.content = d, b''
            def json(self): return self.d
            def raise_for_status(self): pass

        def http(url, **kw):
            p = kw.get('params', {})
            if 'wikipedia' in url:
                return R({'query': {'pages': {'1': {'title': 'Maria Teste', 'pageimage': 'x.jpg',
                                                    'extract': 'Pintora do século XIX.'}}}})
            return R({})
        pessoa = {'nome': 'Maria Teste', 'contexto': ['futebol de areia']}
        self.assertTrue(busca_web.pessoa_valida(pessoa, noticia))
        self.assertEqual(busca_web.buscar(pessoa, '/tmp', http), [])

    def test_midia_do_usuario_e_protegida(self):
        self.itens[0]['customizado'] = True
        self.assertFalse(any(p['tipo'] == 'dados' for p in self.montar()))

    def test_renderizador_com_erro_volta_para_foto(self):
        import glob
        foto = sorted(glob.glob(f'{RAIZ}/assets/genericas/*.jp*g'))[0]
        item = {'midia': (foto, 'imagem_local')}
        ruim = {'tipo': 'numero', 'titulo': 'x', 'fonte': 'x', 'dados': {}}
        ps = [{'ini': 0, 'fim': 3, 'tipo': 'dados', 'cena': ruim, 'pico': 1, 'item': item}]
        montagem._construir(ps, {'cenas': []}, self.pal, estilo.Layout('short'), RAIZ)
        self.assertEqual(ps[0]['tipo'], 'foto')
        self.assertIsNotNone(ps[0]['quadro'])

    def test_todos_os_renderizadores(self):
        for fmt in ('short', 'long'):
            lay = estilo.Layout(fmt)
            for c in D.AVULSAS:
                self.assertEqual(CenaDados(c, lay, 2).quadro(3).size, (lay.W, lay.H))


if __name__ == '__main__':
    unittest.main()