"""Eigene Agenten der App Coder (coder_agenten.py): Prüfung, Anlegen, Verlauf, Form beim Lesen."""
import unittest

from sedra_runtime import coder_agenten as ca


class AgentenTest(unittest.TestCase):
    def test_neu_lokal_und_cloud(self):
        lokal = ca.pruefe_neu({'name': 'Hermes', 'route': 'lokal', 'projekt': 'demo'})
        self.assertEqual((lokal['route'], lokal['provider'], lokal['model']), ('lokal', '', ''))
        cloud = ca.pruefe_neu({'name': 'C', 'route': 'cloud', 'provider': 'nvidia', 'model': 'm1', 'projekt': 'demo'})
        self.assertEqual(cloud['provider'], 'nvidia')

    def test_ungueltige_eingaben_werden_abgelehnt(self):
        for bad in ({'route': 'irgendwo', 'projekt': 'demo'},
                    {'route': 'cloud', 'provider': 'NV/X', 'model': 'm', 'projekt': 'demo'},
                    {'route': 'lokal', 'projekt': '../x'}):
            with self.assertRaises(ValueError):
                ca.pruefe_neu(bad)

    def test_agent_ohne_projekt(self):
        a = ca.pruefe_neu({'name': 'Frei', 'route': 'lokal'})
        self.assertEqual(a['projekt'], '')
        z, neu = ca.anlegen(ca.bereinige({}), a)
        self.assertEqual(ca.sicht(z)[0]['projekt'], '')

    def test_anlegen_verlauf_und_sicht(self):
        z = ca.bereinige({})
        z, a = ca.anlegen(z, ca.pruefe_neu({'name': 'A', 'route': 'lokal', 'projekt': 'demo'}))
        self.assertTrue(ca.ID_RE.match(a['id']))
        z = ca.verlauf_anhaengen(z, a['id'], 'Frage', 'Antwort')
        self.assertEqual([h['role'] for h in ca.finde(z, a['id'])['verlauf']], ['user', 'assistant'])
        self.assertEqual(ca.sicht(z)[0]['verlauf'][1]['content'], 'Antwort')

    def test_grenze_und_unbekannte_id(self):
        z = ca.bereinige({})
        for _ in range(ca.AGENTEN_MAX):
            z, _a = ca.anlegen(z, ca.pruefe_neu({'route': 'lokal', 'projekt': 'demo'}))
        with self.assertRaises(ValueError):
            ca.anlegen(z, ca.pruefe_neu({'route': 'lokal', 'projekt': 'demo'}))
        self.assertIsNone(ca.finde(z, 'CA-0000ZZZZ'))
        self.assertIsNone(ca.finde(z, '../etc'))

    def test_optionen_rolle_anweisung_grenzen(self):
        a = ca.pruefe_neu({'route': 'lokal', 'rolle': 'pruefer', 'anweisung': ' streng prüfen ', 'temperatur': 0.1, 'max_token': 800})
        self.assertEqual((a['rolle'], a['anweisung'], a['temperatur'], a['max_token']), ('pruefer', 'streng prüfen', 0.1, 800))
        standard = ca.pruefe_neu({'route': 'lokal'})
        self.assertEqual((standard['rolle'], standard['temperatur'], standard['max_token']), ('allgemein', 0.3, 1500))
        self.assertEqual(ca.pruefe_neu({'route': 'lokal', 'zeitlimit': 600})['zeitlimit'], 600)
        self.assertEqual(ca.pruefe_neu({'route': 'lokal', 'max_token': 6000})['max_token'], 6000, 'ganze Dateien brauchen lange Antworten')
        self.assertEqual(ca.pruefe_neu({'route': 'lokal'})['zeitlimit'], 0, 'Standard: automatisch')
        for bad in ({'zeitlimit': 10}, {'zeitlimit': 1801}, {'zeitlimit': True}, {'zeitlimit': 60.5}, {'zeitlimit': '60'}, {'rolle': 'koenig'}, {'anweisung': 'x' * 1501}, {'temperatur': 1.5}, {'temperatur': True}, {'max_token': 50}, {'max_token': 8001}, {'max_token': 99999}, {'max_token': 1.5}):
            with self.assertRaises(ValueError, msg=str(bad)):
                ca.pruefe_neu({'route': 'lokal', **bad})

    def test_aendern_und_entfernen(self):
        z, a = ca.anlegen(ca.bereinige({}), ca.pruefe_neu({'name': 'A', 'route': 'lokal', 'projekt': 'demo'}))
        z = ca.verlauf_anhaengen(z, a['id'], 'f', 'a')
        z = ca.aendern(z, a['id'], {'rolle': 'planer', 'name': 'Plan'})
        neu = ca.finde(z, a['id'])
        self.assertEqual((neu['name'], neu['rolle'], neu['projekt'], len(neu['verlauf'])), ('Plan', 'planer', 'demo', 2))
        with self.assertRaises(ValueError):
            ca.aendern(z, 'CA-0000ZZZZ', {})
        self.assertEqual(ca.entfernen(z, a['id'])['agenten'], [])
        with self.assertRaises(ValueError):
            ca.entfernen(z, 'CA-00000000')

    def test_systemtext_enthaelt_rolle_und_anweisung(self):
        from sedra_runtime import coder_agent
        p = coder_agent.pruefe({'text': 'x', 'rolle': 'coder', 'anweisung': 'nur Python'})
        system = coder_agent.nachrichten(p, '')[0]['content']
        self.assertIn('Rolle Coder', system)
        self.assertIn('nur Python', system)

    def test_sedra_rolle_vorlage(self):
        from sedra_runtime import coder_agent
        a = ca.pruefe_neu({'route': 'lokal', 'vorlage': 'pruefer'})
        self.assertEqual(a['vorlage'], 'pruefer')
        for bad in ('../x', 'GROSS', 'a b', 'x' * 40):
            with self.assertRaises(ValueError, msg=bad):
                ca.pruefe_neu({'route': 'lokal', 'vorlage': bad})
        p = coder_agent.pruefe({'text': 'x', 'vorlage': 'pruefer'})
        text = coder_agent.rollentext({'id': 'pruefer', 'name': 'Prüfer'}, 'Du prüfst.')
        self.assertIn('SEDRA-Rolle „Prüfer“', text)
        self.assertIn('keine Werkzeuge', text)
        p['vorlage_text'] = text
        self.assertIn('Du prüfst.', coder_agent.nachrichten(p, '')[0]['content'])

    def test_optionen_token_sparen(self):
        a = ca.pruefe_neu({'route': 'lokal', 'kontext_token': 6000, 'denken': 'aus'})
        self.assertEqual((a['kontext_token'], a['denken']), (6000, 'aus'))
        std = ca.pruefe_neu({'route': 'lokal'})
        self.assertEqual((std['kontext_token'], std['denken']), (0, 'standard'))
        for bad in ({'kontext_token': 1999}, {'kontext_token': 64001}, {'denken': 'viel'}):
            with self.assertRaises(ValueError, msg=str(bad)):
                ca.pruefe_neu({'route': 'lokal', **bad})
        z, neu = ca.anlegen(ca.bereinige({}), a)
        self.assertEqual((ca.sicht(z)[0]['kontext_token'], ca.sicht(z)[0]['denken']), (6000, 'aus'))
        alt = ca.bereinige({'agenten': [{'id': 'CA-0000AAAA', 'route': 'lokal'}]})['agenten'][0]
        self.assertEqual((alt['kontext_token'], alt['denken']), (0, 'standard'), 'ältere gespeicherte Agenten bekommen die Standardwerte')

    def test_optionen_slot_und_zusammenfassung_gespeichert(self):
        a = ca.pruefe_neu({'route': 'lokal', 'slot': 2})
        self.assertEqual(a['slot'], 2)
        self.assertEqual(ca.pruefe_neu({'route': 'lokal'})['slot'], -1)
        with self.assertRaises(ValueError):
            ca.pruefe_neu({'route': 'lokal', 'slot': 99})
        z, neu = ca.anlegen(ca.bereinige({}), a)
        z = ca.verlauf_anhaengen(z, neu['id'], 'f1', 'a1')
        z = ca.verlauf_anhaengen(z, neu['id'], 'f2', 'a2')
        zu = ca.finde(z, neu['id'])['verlauf'][:2]
        self.assertTrue(ca.verdichten_anwenden(z, neu['id'], zu, '- Kurz: f1/a1'))
        s = ca.sicht(z)[0]
        self.assertEqual((s['zusammenfassung'], len(s['verlauf']), s['slot']), ('- Kurz: f1/a1', 2, 2))
        self.assertFalse(ca.verdichten_anwenden(z, neu['id'], zu, 'zweites Mal'), 'die Beiträge stehen nicht mehr am Anfang: nichts wird ersetzt')
        alt = ca.bereinige({'agenten': [{'id': 'CA-0000AAAA', 'route': 'lokal'}]})['agenten'][0]
        self.assertEqual((alt['slot'], alt['zusammenfassung']), (-1, ''), 'ältere gespeicherte Agenten bekommen die Standardwerte')

    def test_rolle_manager(self):
        from sedra_runtime import coder_agent
        a = ca.pruefe_neu({'route': 'cloud', 'provider': 'nvidia', 'model': 'm', 'rolle': 'manager'})
        self.assertEqual(a['rolle'], 'manager')
        p = coder_agent.pruefe({'text': 'x', 'rolle': 'manager'})
        system = coder_agent.nachrichten(p, '')[0]['content']
        self.assertIn('Rolle Manager', system)
        self.assertIn('Du schreibst selbst keinen Code', system)
        self.assertEqual(coder_agent.ROLLEN_VORGABEN['manager']['rolle'], 'manager', 'die SEDRA-Rolle Manager setzt die Rolle Manager')
        self.assertEqual(coder_agent.ROLLEN_VORGABEN['vorarbeiter']['rolle'], 'manager')

    def test_vorgaben_gehoeren_zu_gueltigen_optionen(self):
        from sedra_runtime import coder_agent
        for vid, v in coder_agent.ROLLEN_VORGABEN.items():
            coder_agent.optionen({'rolle': v['rolle'], 'temperatur': v['temperatur'], 'max_token': v['max_token'], 'vorlage': vid})

    def test_bereinigen_verwirft_muell(self):
        z = ca.bereinige({'agenten': [{'id': 'nicht-gueltig'}, {'id': 'CA-0000AAAA', 'route': 'weltall', 'provider': 'X Y',
                                                               'verlauf': [{'role': 'system', 'content': 'x'}, {'role': 'user', 'content': 'ok'}]}]})
        self.assertEqual(len(z['agenten']), 1)
        a = z['agenten'][0]
        self.assertEqual((a['route'], a['provider']), ('lokal', ''))
        self.assertEqual(a['verlauf'], [{'role': 'user', 'content': 'ok'}])


if __name__ == '__main__':
    unittest.main()
