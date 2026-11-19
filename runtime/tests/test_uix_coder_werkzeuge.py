"""Lese-Werkzeuge der Coder-Agenten (coder_werkzeuge.py): LIES, LISTE, SUCHE als Textzeilen; nur lesen, mit Sperrliste."""
import unittest

from sedra_runtime import coder_agent as ca
from sedra_runtime import coder_werkzeuge as cw


class WerkzeugeTest(unittest.TestCase):
    def test_erkennen_nur_wenn_die_ganze_antwort_aus_werkzeugzeilen_besteht(self):
        self.assertEqual(cw.erkenne('LIES: src/main.py'), [('lies', 'src/main.py')])
        self.assertEqual(cw.erkenne('  lies : `a.py`\nSUCHE: Fehler behandeln\nLISTE: .'), [('lies', 'a.py'), ('suche', 'Fehler behandeln'), ('liste', '.')])
        for kein in ('', 'Ich lese gleich.\nLIES: a.py', 'LIES: a.py\nund noch ein Satz', 'LIES: a\nLIES: b\nLIES: c\nLIES: d', 'Ich würde LIES: a.py nehmen', 'LESEN: a.py'):
            self.assertEqual(cw.erkenne(kein), [], kein)

    def test_optionen(self):
        self.assertEqual(cw.pruefe(None), 'aus')
        self.assertEqual(cw.pruefe('lesen'), 'lesen')
        with self.assertRaises(ValueError):
            cw.pruefe('schreiben')
        with self.assertRaises(ValueError):
            ca.pruefe({'text': 'x', 'werkzeuge': 'ausfuehren'})
        self.assertEqual(ca.pruefe({'text': 'x'})['werkzeuge'], 'aus')

    def leser(self):
        def lies(pf):
            if pf == '.env':
                raise ValueError('access_blocked')
            if pf == 'bild.png':
                return {'binary': True}
            if pf == 'riesig.txt':
                return {'too_large': True}
            return {'inhalt': 'def f():\n    return 1\n' * 400}
        return {'lies': lies,
                'liste': lambda pf: {'eintraege': [{'name': 'src', 'type': 'dir'}, {'name': 'main.py', 'type': 'file'}]},
                'suche': lambda q: {'treffer': [{'pfad': 'a.py', 'zeile': 3, 'text': 'def f():'}], 'gekuerzt': False}}

    def test_ausfuehren_ergebnisse_sperren_und_kuerzungen(self):
        text, prot = cw.ausfuehren([('lies', 'main.py'), ('liste', '.'), ('suche', 'f')], self.leser())
        self.assertIn('Datei main.py', text)
        self.assertIn('gekürzt', text.split('\n', 1)[0], 'eine lange Datei kommt gekürzt, mit Hinweis')
        self.assertIn('- src/\n- main.py', text)
        self.assertIn('Suche „f“: 1 Treffer\na.py:3: def f():', text)
        self.assertLessEqual(len(text), cw.GESAMT + 2)
        self.assertEqual([p['art'] for p in prot], ['lies', 'liste', 'suche'])

    def test_gesperrt_binaer_zu_gross_und_fehler_sind_zeilen_kein_absturz(self):
        text, prot = cw.ausfuehren([('lies', '.env'), ('lies', 'bild.png'), ('lies', 'riesig.txt')], self.leser())
        self.assertIn('LIES .env: gesperrt', text)
        self.assertIn('Datei bild.png: keine Textdatei.', text)
        self.assertIn('Datei riesig.txt: zu groß zum Lesen.', text)
        self.assertEqual(prot[0]['fehler'], 'access_blocked')

        def kaputt(pf):
            raise RuntimeError('boom')
        text2, prot2 = cw.ausfuehren([('lies', 'a.py')], {**self.leser(), 'lies': kaputt})
        self.assertIn('nicht möglich', text2)
        self.assertEqual(prot2[0]['fehler'], 'RuntimeError')

    def test_im_prompt_hinweis_stabil_und_dateien_werden_nicht_mitgeschickt(self):
        p = ca.pruefe({'text': 'Was tut main?', 'projekt': 'PRJ-1', 'dateien': ['main.py', 'a.py'], 'werkzeuge': 'lesen'})
        gelesen = []
        nachrichten, belegt, aus, info = ca.vorbereiten(p, lambda pf: gelesen.append(pf) or {'inhalt': 'GEHEIMER INHALT'})
        self.assertEqual(gelesen, [], 'mit Lese-Werkzeugen wird nichts vorab gelesen oder mitgeschickt')
        system, frage = nachrichten[0]['content'], nachrichten[-1]['content']
        self.assertIn('LIES: pfad', system)
        self.assertLess(system.index('LIES: pfad'), system.index('Modus Plan'), 'der Hinweis steht stabil vor dem wechselnden Modus')
        self.assertIn('Geöffnete Dateien im Editor (mit LIES: lesen): main.py, a.py', frage)
        self.assertNotIn('GEHEIMER INHALT', json_text(nachrichten))
        ohne = ca.pruefe({'text': 'x', 'projekt': 'PRJ-1', 'dateien': ['main.py'], 'werkzeuge': 'aus'})
        n2, b2, _a2, _i2 = ca.vorbereiten(ohne, lambda pf: {'inhalt': 'INHALT'})
        self.assertEqual([b['pfad'] for b in b2], ['main.py'], 'ohne Werkzeuge: wie bisher mitgeschickt')
        kein_projekt = ca.pruefe({'text': 'x', 'werkzeuge': 'lesen'})
        self.assertNotIn('LIES: pfad', ca.nachrichten(kein_projekt, '')[0]['content'], 'ohne Projekt gibt es nichts zu lesen')


def json_text(nachrichten):
    import json
    return json.dumps(nachrichten, ensure_ascii=False)


if __name__ == '__main__':
    unittest.main()
