"""Manager der App Coder (coder_manager.py): plant, setzt die Kette ein, wertet aus und versucht bei Bedarf einen anderen Weg, mit einer Attrappe statt Modell."""
import unittest

from sedra_runtime import coder_manager as cm

TEIL = {'M': {'name': 'Manager', 'rolle': 'planer', 'vorlage': 'manager', 'weg': 'Lokal a', 'bereit': True},
        'P': {'name': 'Planer', 'rolle': 'planer', 'vorlage': '', 'weg': 'Lokal a', 'bereit': True},
        'C': {'name': 'Coder', 'rolle': 'coder', 'vorlage': '', 'weg': 'Lokal a', 'bereit': True},
        'R': {'name': 'Prüfer', 'rolle': 'pruefer', 'vorlage': 'pruefer', 'weg': 'Cloud x', 'bereit': False}}
PLAN = '```json\n{"schritte": ["Planer", "Coder", "Prüfer"], "runden": 1, "begruendung": "klassisch"}\n```'


class Skript:
    def __init__(self, **antworten):
        self.antworten = {k: list(v) for k, v in antworten.items()}
        self.gefragt = []

    def __call__(self, aid, text):
        self.gefragt.append((aid, text))
        rest = self.antworten.get(aid) or []
        if not rest:
            return {'status': 'failed', 'gruende': ['keine_antwort']}
        return {'status': 'completed', 'antwort': rest.pop(0)}


class ManagerTest(unittest.TestCase):
    def test_plant_setzt_kette_ein_und_fasst_zusammen(self):
        f = Skript(M=[PLAN, 'ENTSCHEIDUNG: FERTIG\nAlles erledigt, Prüfer hat übernommen.'], P=['Plan'], C=['Code'], R=['Gut. URTEIL: ÜBERNEHMEN'])
        phasen = []
        out = cm.lauf('M', TEIL, 'Baue X', f, runden_max=2, phase=lambda n, d: phasen.append((n, d)))
        self.assertEqual((out['status'], out['versuche'], out['urteil'], out['zusammenfassung']), ('fertig', 1, 'uebernehmen', 'Alles erledigt, Prüfer hat übernommen.'))
        self.assertEqual([g[0] for g in f.gefragt], ['M', 'P', 'C', 'R', 'M'])
        plan_text = f.gefragt[0][1]
        self.assertIn('Baue X', plan_text)
        self.assertIn('- Prüfer (Rolle pruefer, SEDRA-Rolle pruefer, Modell Cloud x, Modell NICHT geladen)', plan_text)
        self.assertNotIn('- Manager', plan_text, 'der Manager setzt sich nicht selbst ein')
        self.assertIn('Manager', f.gefragt[1][1], 'der Manager ist für Rückfragen der Agenten erreichbar')
        self.assertIn('Ergebnis der Kette', f.gefragt[4][1])
        self.assertEqual([p[0] for p in phasen], ['planung', 'ausfuehrung', 'auswertung'])
        self.assertEqual(phasen[1][1]['plan']['namen'], ['Planer', 'Coder', 'Prüfer'])
        self.assertEqual([e['art'] for e in out['protokoll']], ['manager_plan', 'schritt', 'schritt', 'schritt', 'manager_bericht'])

    def test_rueckfrage_an_den_manager_waehrend_der_kette(self):
        f = Skript(M=[PLAN, 'Nimm Python.', 'ENTSCHEIDUNG: FERTIG\nok'], P=['Plan'],
                   C=['Frage offen.\nRÜCKFRAGE AN Manager: Welche Sprache?', 'Fertig in Python'], R=['URTEIL: ÜBERNEHMEN'])
        out = cm.lauf('M', TEIL, 'x', f)
        self.assertEqual(out['status'], 'fertig')
        self.assertEqual([g[0] for g in f.gefragt], ['M', 'P', 'C', 'M', 'C', 'R', 'M'])
        self.assertIn('Rückfrage von Agent „Coder“:\nWelche Sprache?', f.gefragt[3][1])

    def test_ungueltiger_plan_zweimal_dann_standardplan(self):
        f = Skript(M=['kein json', '{"schritte": ["Gibtsnicht"]}', 'ENTSCHEIDUNG: FERTIG\nok'], P=['Plan'], C=['Code'], R=['URTEIL: ÜBERNEHMEN'])
        out = cm.lauf('M', TEIL, 'x', f)
        self.assertEqual(out['plan']['begruendung'], 'Standardplan nach den Rollen')
        self.assertIn('plan_fehlt', f.gefragt[1][1], 'der Manager erfährt, was am Plan falsch war')
        self.assertEqual(out['status'], 'fertig')

    def test_manager_beantwortet_einfachen_auftrag_selbst(self):
        f = Skript(M=['{"antwort": "Das ist 4."}'])
        out = cm.lauf('M', TEIL, 'Was ist 2+2?', f)
        self.assertEqual((out['status'], out['zusammenfassung'], out['versuche'], len(f.gefragt)), ('fertig', 'Das ist 4.', 0, 1))

    def test_neue_kette_nach_fehler(self):
        f = Skript(M=[PLAN, 'ENTSCHEIDUNG: NEUE KETTE\n```json\n{"schritte": ["Coder"], "runden": 0, "begruendung": "Prüfer-Modell fehlt"}\n```',
                      'ENTSCHEIDUNG: FERTIG\nDer Coder hat es allein gemacht.'],
                   P=['Plan'], C=['Code v2'])                       # in der ersten Kette fehlt die Antwort des Coders (zweiter Aufruf kommt gleich), dann geht es
        f.antworten['C'] = []                                      # erste Kette: der Coder antwortet nicht
        original = f.__call__

        def mit_nachschub(aid, text):
            if aid == 'M' and len([g for g in f.gefragt if g[0] == 'M']) == 1:          # der zweite Aufruf des Managers ist der Bericht über die erste Kette
                f.antworten['C'] = ['Code v2']                    # vor der zweiten Kette ist der Coder wieder da
            return original(aid, text)
        f2 = mit_nachschub
        out = cm.lauf('M', TEIL, 'x', f2)
        self.assertEqual((out['status'], out['versuche']), ('fertig', 2))
        self.assertEqual(out['plan']['begruendung'], 'Prüfer-Modell fehlt')
        self.assertEqual(out['ergebnis'], 'Code v2')
        self.assertIn('Fehler: keine_antwort', [g for g in f.gefragt if g[0] == 'M'][1][1])

    def test_hoechstens_versuche_dann_schluss(self):
        f = Skript(M=[PLAN, 'ENTSCHEIDUNG: NEUE KETTE\n{"schritte": ["Coder"]}', 'ENTSCHEIDUNG: NEUE KETTE\n{"schritte": ["Coder"]}'],
                   P=['Plan'], C=['Code', 'Code 2'], R=['nein. URTEIL: NACHARBEITEN', 'nein. URTEIL: NACHARBEITEN'])
        out = cm.lauf('M', TEIL, 'x', f, versuche_max=2, runden_max=0)
        self.assertEqual(out['versuche'], 2)
        self.assertEqual(len([g for g in f.gefragt if g[0] == 'M']), 3, 'Plan, Bericht 1, Bericht 2: danach keine dritte Kette')

    def test_fehler_des_managers_und_abbruch(self):
        out = cm.lauf('M', TEIL, 'x', Skript())
        self.assertEqual((out['status'], out['grund']), ('fehler', 'keine_antwort'))
        stopp = cm.lauf('M', TEIL, 'x', Skript(M=[PLAN]), abbruch=lambda: True)
        self.assertEqual((stopp['status'], stopp['protokoll']), ('abgebrochen', []))

    def test_start_und_plan_pruefen(self):
        self.assertEqual(cm.pruefe_start({'manager': 'M', 'aufgabe': ' x ', 'runden': 1}, TEIL), {'manager': 'M', 'aufgabe': 'x', 'runden': 1})
        for bad in ({'manager': 'Z'}, {'manager': 7}, {'aufgabe': ''}, {'aufgabe': 'x' * 3001}, {'runden': 9}, {'runden': True}):
            with self.assertRaises(ValueError, msg=str(bad)):
                cm.pruefe_start({'manager': 'M', 'aufgabe': 'x', **bad}, TEIL)
        with self.assertRaises(ValueError):
            cm.pruefe_start({'manager': 'M', 'aufgabe': 'x'}, {'M': TEIL['M']})
        kand = {'planer': 'P', 'coder': 'C'}
        self.assertEqual(cm.pruefe_plan({'schritte': ['planer', 'Coder'], 'runden': 9}, kand, 2)['runden'], 2)
        for bad in ({'schritte': []}, {'schritte': ['Planer', 'planer']}, {'schritte': ['Z']}, {'schritte': 'P'}, {'schritte': ['Planer'] * 6}, None, {}):
            with self.assertRaises(ValueError, msg=str(bad)):
                cm.pruefe_plan(bad, kand, 2)
        self.assertIsNone(cm.standardplan({'M': TEIL['M']}, 'M', 2))


if __name__ == '__main__':
    unittest.main()
