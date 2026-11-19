"""Ketten der App Coder (coder_kette.py): Ablauf Planer → Coder → Prüfer mit Rückfragen und Nacharbeit, mit einer Attrappe statt Modell."""
import unittest

from sedra_runtime import coder_kette as ck

TEIL = {'P': {'name': 'Planer', 'rolle': 'planer', 'vorlage': ''},
        'C': {'name': 'Coder', 'rolle': 'coder', 'vorlage': ''},
        'R': {'name': 'Prüfer', 'rolle': 'pruefer', 'vorlage': 'pruefer'}}


class Skript:
    """Antwortet je Agent der Reihe nach mit festen Texten und merkt sich, was gefragt wurde."""

    def __init__(self, **antworten):
        self.antworten = {k: list(v) for k, v in antworten.items()}
        self.gefragt = []

    def __call__(self, aid, text):
        self.gefragt.append((aid, text))
        rest = self.antworten.get(aid) or []
        if not rest:
            return {'status': 'failed', 'gruende': ['keine_antwort']}
        return {'status': 'completed', 'antwort': rest.pop(0)}


class KetteTest(unittest.TestCase):
    def test_einfache_kette_gibt_ergebnisse_weiter(self):
        f = Skript(P=['Plan: Schritt 1'], C=['Code fertig'], R=['Sieht gut aus. URTEIL: ÜBERNEHMEN'])
        out = ck.lauf(TEIL, ['P', 'C', 'R'], 'Baue X', f)
        self.assertEqual((out['status'], out['urteil'], out['runden']), ('fertig', 'uebernehmen', 0))
        self.assertEqual([g[0] for g in f.gefragt], ['P', 'C', 'R'])
        self.assertTrue(f.gefragt[0][1].startswith('Baue X'))
        self.assertIn('Nachricht von Agent „Planer“:\nPlan: Schritt 1', f.gefragt[1][1])
        self.assertIn('Nachricht von Agent „Coder“:\nCode fertig', f.gefragt[2][1])
        self.assertIn('URTEIL', f.gefragt[2][1], 'der Prüfer bekommt die Urteilsregel')
        self.assertNotIn('URTEIL', f.gefragt[1][1], 'der Coder nicht')
        self.assertEqual(out['ergebnis'], 'Sieht gut aus. URTEIL: ÜBERNEHMEN')
        self.assertEqual([e['art'] for e in out['protokoll']], ['schritt'] * 3)

    def test_eine_ganze_datei_geht_ungekuerzt_an_den_naechsten_agenten(self):
        code = '<html>' + 'x' * 8000 + '</html>'          # früher schnitt die Kette bei 2600 Zeichen ab: der Prüfer sah halben Code
        f = Skript(P=['Plan'], C=[code], R=['URTEIL: ÜBERNEHMEN'])
        out = ck.lauf(TEIL, ['P', 'C', 'R'], 'Baue X', f)
        self.assertIn(code, f.gefragt[2][1])
        self.assertEqual(out['protokoll'][1]['antwort'], code)
        from sedra_runtime import coder_agent
        self.assertLess(len(f.gefragt[2][1]), coder_agent.TEXT_MAX, 'die Frage bleibt unter dem Grenzwert des Servers')

    def test_rueckfrage_geht_an_den_angefragten_und_zurueck(self):
        f = Skript(P=['Plan', 'Es ist die Datei a.py'], C=['Ich brauche mehr.\nRÜCKFRAGE AN Planer: Welche Datei?', 'Fertig mit a.py'])
        out = ck.lauf(TEIL, ['P', 'C'], 'Baue X', f)
        self.assertEqual(out['status'], 'fertig')
        self.assertEqual([g[0] for g in f.gefragt], ['P', 'C', 'P', 'C'])
        self.assertIn('Rückfrage von Agent „Coder“:\nWelche Datei?', f.gefragt[2][1])
        self.assertIn('Antwort von Agent „Planer“ auf deine Rückfrage:\nEs ist die Datei a.py', f.gefragt[3][1])
        self.assertEqual(out['ergebnis'], 'Fertig mit a.py')
        self.assertEqual([e['art'] for e in out['protokoll']], ['schritt', 'schritt', 'rueckfrage', 'antwort_auf_rueckfrage'])

    def test_rueckfrage_an_unbekannten_wird_ignoriert(self):
        f = Skript(P=['Plan'], C=['RÜCKFRAGE AN Niemand: Hallo?'])
        out = ck.lauf(TEIL, ['P', 'C'], 'x', f)
        self.assertEqual((out['status'], len(f.gefragt)), ('fertig', 2))

    def test_nacharbeit_schleife(self):
        f = Skript(P=['Plan'], C=['Code v1', 'Code v2'], R=['Fehler. URTEIL: NACHARBEITEN', 'Jetzt gut. URTEIL: ÜBERNEHMEN'])
        out = ck.lauf(TEIL, ['P', 'C', 'R'], 'x', f)
        self.assertEqual((out['status'], out['runden'], out['urteil']), ('fertig', 1, 'uebernehmen'))
        self.assertEqual([g[0] for g in f.gefragt], ['P', 'C', 'R', 'C', 'R'])
        self.assertIn('bitte nacharbeiten', f.gefragt[3][1])
        self.assertIn('Code v2', f.gefragt[4][1])
        self.assertEqual([e['art'] for e in out['protokoll']], ['schritt', 'schritt', 'schritt', 'nacharbeit', 'schritt'])

    def test_nacharbeit_hoechstens_runden_dann_nicht_uebernommen(self):
        f = Skript(P=['Plan'], C=['v1', 'v2', 'v3'], R=['nein. URTEIL: NACHARBEITEN'] * 3)
        out = ck.lauf(TEIL, ['P', 'C', 'R'], 'x', f, runden_max=2)
        self.assertEqual((out['status'], out['runden'], out['urteil']), ('nicht_uebernommen', 2, 'nacharbeiten'))

    def test_fehler_und_abbruch(self):
        out = ck.lauf(TEIL, ['P', 'C'], 'x', Skript(P=['Plan']))          # der Coder hat keine Antwort
        self.assertEqual((out['status'], out['grund']), ('fehler', 'keine_antwort'))
        self.assertEqual(out['ergebnis'], 'Plan')
        self.assertEqual(out['protokoll'][-1]['status'], 'fehler')
        stopp = ck.lauf(TEIL, ['P', 'C'], 'x', Skript(P=['Plan'], C=['Code']), abbruch=lambda: True)
        self.assertEqual((stopp['status'], stopp['protokoll']), ('abgebrochen', []))

    def test_meldungen_je_eintrag(self):
        gemeldet = []
        ck.lauf(TEIL, ['P', 'C'], 'x', Skript(P=['Plan'], C=['Code']), melde=gemeldet.append)
        self.assertEqual([m['name'] for m in gemeldet], ['Planer', 'Coder'])

    def test_urteil_erkennen(self):
        self.assertEqual(ck.urteil('ok\nURTEIL: übernehmen'), 'uebernehmen')
        self.assertEqual(ck.urteil('URTEIL: NACHARBEITEN'), 'nacharbeiten')
        self.assertEqual(ck.urteil('kein Urteil'), '')

    def test_start_pruefen(self):
        gut = {'schritte': ['P', 'C'], 'aufgabe': ' Baue X ', 'runden': 2}
        self.assertEqual(ck.pruefe_start(gut, TEIL), {'schritte': ['P', 'C'], 'aufgabe': 'Baue X', 'runden': 2})
        for bad in ({'schritte': []}, {'schritte': ['P', 'P']}, {'schritte': ['P', 'Z']}, {'schritte': 'P'}, {'schritte': ['P'] * 6},
                    {'aufgabe': ''}, {'aufgabe': 'x' * 3001}, {'runden': 9}, {'runden': True}):
            with self.assertRaises(ValueError, msg=str(bad)):
                ck.pruefe_start({**gut, **bad}, TEIL)
        with self.assertRaises(ValueError):
            ck.pruefe_start('kein dict', TEIL)


if __name__ == '__main__':
    unittest.main()
