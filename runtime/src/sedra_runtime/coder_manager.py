"""Der Manager der App Coder: plant, verbindet und überwacht die Agenten (Vorbild: die Vorlage „Manager“ der Harness).

Der Manager ist ein ganz gewöhnlicher Agent (am besten mit der SEDRA-Rolle Manager). Ihm gibt man den Auftrag; er
1. **plant**: er bekommt die Liste der Agenten mit Rolle, Modell und Bereitschaft und antwortet mit einem JSON-Block (wer in welcher Reihenfolge, wie viele Nacharbeits-Runden),
2. **verbindet**: der Server führt die Kette aus (coder_kette.py); der Manager ist dabei erreichbar, denn jeder Agent darf ihm eine Rückfrage stellen,
3. **überwacht**: nach der Kette bekommt er einen Bericht (Status, Urteil, Fehler, Protokoll, Ergebnis) und entscheidet: „ENTSCHEIDUNG: FERTIG“ mit einer
   Zusammenfassung für den Captain, oder „ENTSCHEIDUNG: NEUE KETTE“ mit einem neuen JSON-Plan (zum Beispiel weil ein Modell fehlt oder der Prüfer nicht übernommen hat).
Es gibt höchstens `VERSUCHE_MAX` Ketten je Auftrag. Alles bleibt Text: der Manager führt nichts aus, die Auswahl der Agenten prüft der Server (nur vorhandene,
höchstens fünf Schritte, Nacharbeit höchstens so oft, wie der Captain erlaubt hat). Ohne gültigen Plan gilt ein Standardplan nach den Rollen.
"""
from __future__ import annotations

import json
import re

from . import coder_agent
from . import coder_kette as kette

VERSUCHE_MAX = 2
EINSTELLEN_MAX = 3            # so viele Mitarbeiter darf der Manager je Plan einstellen (neue Agenten auf seinem Modell)
NAME_MAX = 40
ANWEISUNG_MAX = 600
BERICHT_ZEILEN = 8
ENTSCHEIDUNG = re.compile(r'ENTSCHEIDUNG\s*:\s*(FERTIG|NEUE\s+KETTE)', re.I)


def pruefe_start(payload, teilnehmer) -> dict:
    """Eingabe für einen Manager-Lauf: `manager` (Agent), `aufgabe`, `runden`. Fehler nur als Kennwort."""
    if not isinstance(payload, dict):
        raise ValueError('invalid_payload')
    manager = payload.get('manager')
    if not isinstance(manager, str) or manager not in teilnehmer:
        raise ValueError('invalid_manager')
    aufgabe = str(payload.get('aufgabe') or '').strip()
    if not aufgabe or len(aufgabe) > 3000:
        raise ValueError('task_invalid')
    runden = payload.get('runden', kette.RUNDEN_MAX)
    if isinstance(runden, bool) or not isinstance(runden, int) or not 0 <= runden <= kette.RUNDEN_MAX:
        raise ValueError('invalid_rounds')
    return {'manager': manager, 'aufgabe': aufgabe, 'runden': runden}


def agenten_info(teilnehmer, manager) -> str:
    """Die Agenten, die der Manager einsetzen darf: Name, Rolle, SEDRA-Rolle, Weg und ob das Modell bereit ist."""
    zeilen = []
    for k, a in teilnehmer.items():
        if k == manager:
            continue
        zeilen.append(f'- {a["name"]} (Rolle {a.get("rolle") or "allgemein"}, SEDRA-Rolle {a.get("vorlage") or "keine"}, Modell {a.get("weg") or "?"}, '
                      f'{"bereit" if a.get("bereit", True) else "Modell NICHT geladen"})')
    return '\n'.join(zeilen) or '(noch keine; du darfst Mitarbeiter einstellen)'


def plan_frage(aufgabe, teilnehmer, manager, runden_max, einstellen_max=0) -> str:
    text = (f'Auftrag des Captains:\n{aufgabe}\n\nVorhandene Agenten (nur diese und die, die du einstellst, darfst du einsetzen):\n{agenten_info(teilnehmer, manager)}\n\n'
            'Entscheide, wer in welcher Reihenfolge arbeitet (höchstens fünf Schritte; der Prüfer gehört ans Ende). Antworte NUR mit einem JSON-Block:\n'
            f'```json\n{{"schritte": ["Name", "Name"], "runden": {runden_max}, "begruendung": "kurz"}}\n```\n'
            f'„runden“ sind die Nacharbeits-Runden nach dem Prüfer (0 bis {runden_max}). Ist der Auftrag so einfach, dass du ihn selbst beantworten kannst, '
            'antworte stattdessen mit {"antwort": "…"}. Ein Agent, dessen Modell nicht geladen ist, kann nicht antworten.')
    if einstellen_max:
        text += (f'\n\nFehlt dir ein passender Agent, stellst du Mitarbeiter ein (höchstens {einstellen_max}); sie laufen auf deinem Modell. Ergänze den JSON-Block um '
                 '"einstellen": [{"name": "Entwickler", "rolle": "coder", "anweisung": "was dieser Mitarbeiter tun und beachten soll"}]. '
                 f'Erlaubte Rollen: {", ".join(coder_agent.ROLLEN)}. Die Namen in „schritte“ dürfen auch die neuen sein.')
    return text


def _json(text):
    t = str(text or '')
    kandidaten = []
    m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', t, re.S)
    if m:
        kandidaten.append(m.group(1))
    a, b = t.find('{'), t.rfind('}')
    if a >= 0 and b > a:
        kandidaten.append(t[a:b + 1])
    for k in kandidaten:
        try:
            d = json.loads(k)
        except ValueError:
            continue
        if isinstance(d, dict):
            return d
    return None


def pruefe_plan(d, kandidaten, runden_max, einstellen_max=0) -> dict:
    """Den Plan des Managers prüfen. `kandidaten`: {Name in Kleinschrift: Agenten-Kennung}. Gibt {'antwort'} oder {'schritte', 'runden', 'begruendung', 'einstellen'} zurück.
    Neue Mitarbeiter (`einstellen`) stehen in `schritte` als 'neu:<name in Kleinschrift>', bis der Server sie angelegt hat."""
    if not isinstance(d, dict):
        raise ValueError('plan_fehlt')
    if isinstance(d.get('antwort'), str) and d['antwort'].strip():
        return {'antwort': d['antwort'].strip()}
    neue, neue_namen = [], {}
    roh = d.get('einstellen') if einstellen_max else None
    if roh is not None:
        if not isinstance(roh, list) or len(roh) > einstellen_max:
            raise ValueError('einstellen_ungueltig')
        for n in roh:
            if not isinstance(n, dict) or not isinstance(n.get('name'), str) or not 1 <= len(n['name'].strip()) <= NAME_MAX:
                raise ValueError('einstellen_name_ungueltig')
            name = n['name'].strip()
            if name.lower() in kandidaten or name.lower() in neue_namen:
                raise ValueError('name_vergeben:' + name[:40])
            rolle = str(n.get('rolle') or 'allgemein')
            anweisung = n.get('anweisung') or ''
            if rolle not in coder_agent.ROLLEN or not isinstance(anweisung, str) or len(anweisung) > ANWEISUNG_MAX:
                raise ValueError('einstellen_rolle_ungueltig:' + name[:40])
            neue_namen[name.lower()] = 'neu:' + name.lower()
            neue.append({'name': name, 'rolle': rolle, 'anweisung': anweisung.strip()})
    namen = d.get('schritte')
    if not isinstance(namen, list) or not 1 <= len(namen) <= kette.SCHRITTE_MAX or not all(isinstance(n, str) for n in namen):
        raise ValueError('schritte_ungueltig')
    ids = []
    for n in namen:
        k = kandidaten.get(n.strip().lower()) or neue_namen.get(n.strip().lower())
        if k is None:
            raise ValueError('unbekannter_agent:' + n.strip()[:40])
        if k in ids:
            raise ValueError('agent_doppelt:' + n.strip()[:40])
        ids.append(k)
    runden = d.get('runden', runden_max)
    runden = runden_max if isinstance(runden, bool) or not isinstance(runden, int) else max(0, min(runden, runden_max))
    return {'schritte': ids, 'runden': runden, 'begruendung': str(d.get('begruendung') or '')[:300], 'einstellen': neue}


def standardplan(teilnehmer, manager, runden_max):
    """Planer, Coder, Prüfer nach den Rollen, wenn es sie gibt; sonst der erste andere Agent. Ohne andere Agenten None."""
    andere = [k for k in teilnehmer if k != manager]
    wahl = [next((k for k in andere if teilnehmer[k].get('rolle') == r), None) for r in ('planer', 'coder', 'pruefer')]
    ids = [k for k in wahl if k] or andere[:1]
    return {'schritte': ids, 'runden': runden_max, 'begruendung': 'Standardplan nach den Rollen'} if ids else None


def bericht_frage(res, plan, namen, rest) -> str:
    zeilen = [f'- {e["name"]} ← {e["von"]}: {(e["antwort"] if e["status"] == "ok" else "FEHLER " + e.get("grund", ""))[:200]}'.replace('\n', ' ')
              for e in res['protokoll'][-BERICHT_ZEILEN:]]
    return (f'Bericht über die Kette (Status: {res["status"]}'
            + (f', Fehler: {res["grund"]}' if res.get('grund') else '') + (f', Urteil des Prüfers: {res["urteil"]}' if res.get('urteil') else '')
            + f', Nacharbeits-Runden: {res["runden"]}).\nSchritte: {", ".join(namen)}\nProtokoll (die letzten Einträge):\n' + '\n'.join(zeilen)
            + f'\n\nErgebnis der Kette:\n{(res.get("ergebnis") or "(keines)")[:1500]}\n\n'
            'Entscheide: Schreibe „ENTSCHEIDUNG: FERTIG“ und darunter eine kurze Zusammenfassung für den Captain. Ist ein anderer Weg nötig (zum Beispiel weil ein Modell fehlt '
            'oder der Prüfer nicht übernommen hat), schreibe „ENTSCHEIDUNG: NEUE KETTE“ und darunter wieder einen JSON-Block mit schritte, runden und begruendung. '
            f'Es sind noch {rest} weitere Kette(n) möglich.')


def lauf(manager, teilnehmer, aufgabe, frage, *, runden_max=kette.RUNDEN_MAX, versuche_max=VERSUCHE_MAX, melde=None, abbruch=None, phase=None, einstellen=None) -> dict:
    """Den Manager-Lauf ausführen. teilnehmer: alle Agenten {id: {'name', 'rolle', 'vorlage', 'weg', 'bereit'}}, auch der Manager. frage(id, text) wie in coder_kette.
    phase(name, daten) meldet 'planung', 'ausfuehrung' (mit dem Plan) und 'auswertung'.
    einstellen(liste) legt neue Mitarbeiter an (Agenten auf dem Modell des Managers) und gibt {Name in Kleinschrift: (Kennung, Eintrag für teilnehmer)} zurück;
    ohne diese Funktion darf der Manager niemanden einstellen."""
    protokoll = []
    kand = {a['name'].lower(): k for k, a in teilnehmer.items() if k != manager}
    einstellen_max = EINSTELLEN_MAX if einstellen is not None else 0

    def ablegen(eintrag):
        protokoll.append(eintrag)
        del protokoll[:-kette.PROTOKOLL_MAX]
        if melde is not None:
            melde(dict(eintrag))

    def mfrage(text, von, art):
        if abbruch is not None and abbruch():
            raise kette.Abgebrochen('abgebrochen')
        out = frage(manager, text)
        eintrag = {'agent': manager, 'name': teilnehmer[manager]['name'], 'von': von, 'art': art, 'frage': kette._kappe(text, kette.ZEILE_MAX),
                   'status': 'ok' if out.get('status') == 'completed' else 'fehler', 'antwort': ''}
        if out.get('status') != 'completed':
            eintrag['grund'] = ','.join(str(g) for g in (out.get('gruende') or [out.get('status')])[:3])[:120]
            ablegen(eintrag)
            raise kette.Abgebrochen('fehler', eintrag['grund'])
        eintrag['antwort'] = kette._kappe(out.get('antwort'), kette.ANTWORT_MAX)
        ablegen(eintrag)
        return str(out.get('antwort') or '').strip()

    def melden(name, **daten):
        if phase is not None:
            phase(name, daten)

    def einstellen_ausfuehren(plan):
        """Die Mitarbeiter, die der Manager einstellen will, anlegen und in den Schritten durch ihre Kennung ersetzen."""
        neue = plan.get('einstellen') or []
        if not neue or einstellen is None:
            return plan
        angelegt = einstellen(neue)
        for lname, (aid, eintrag) in angelegt.items():
            teilnehmer[aid] = eintrag
            kand[lname] = aid
        plan['schritte'] = [angelegt[s[4:]][0] if s.startswith('neu:') else s for s in plan['schritte']]
        ablegen({'agent': manager, 'name': teilnehmer[manager]['name'], 'von': 'Server', 'art': 'einstellung', 'frage': '', 'status': 'ok',
                 'antwort': 'Eingestellt: ' + ', '.join(f'{n["name"]} ({n["rolle"]})' for n in neue)})
        return plan

    def planen(text):
        fehler = ''
        for i in range(2):
            antwort = mfrage(text if i == 0 else f'Dein Plan war nicht brauchbar ({fehler}). Antworte nur mit dem JSON-Block.', 'Auftrag' if i == 0 else 'Server', 'manager_plan')
            try:
                return einstellen_ausfuehren(pruefe_plan(_json(antwort), kand, runden_max, einstellen_max))
            except ValueError as exc:
                fehler = str(exc)
        return None

    def ergebnis_von(res, zusammenfassung, plan, versuche):
        return {'status': res['status'] if res else 'fertig', 'grund': res.get('grund', '') if res else '', 'ergebnis': (res or {}).get('ergebnis', ''),
                'zusammenfassung': zusammenfassung, 'urteil': (res or {}).get('urteil', ''), 'runden': (res or {}).get('runden', 0), 'versuche': versuche,
                'plan': plan, 'protokoll': protokoll}

    res, plan, versuch = None, None, 0
    try:
        melden('planung')
        plan = planen(plan_frage(aufgabe, teilnehmer, manager, runden_max, einstellen_max))
        if plan is None:
            plan = standardplan(teilnehmer, manager, runden_max)
            if plan is None:
                raise kette.Abgebrochen('fehler', 'plan_ungueltig')
        if 'antwort' in plan:                                      # der Manager beantwortet es selbst
            return ergebnis_von(None, plan['antwort'], {'schritte': [], 'begruendung': 'vom Manager selbst beantwortet'}, 0)
        for versuch in range(1, versuche_max + 1):
            namen = [teilnehmer[s]['name'] for s in plan['schritte']]
            melden('ausfuehrung', plan={'schritte': plan['schritte'], 'namen': namen, 'begruendung': plan['begruendung']})
            teil = {k: teilnehmer[k] for k in [*plan['schritte'], manager]}       # der Manager ist dabei erreichbar: jeder darf ihm eine Rückfrage stellen
            res = kette.lauf(teil, plan['schritte'], aufgabe, frage, melde=ablegen, abbruch=abbruch, runden_max=plan['runden'])
            if res['status'] == 'abgebrochen':
                return ergebnis_von(res, '', plan, versuch)
            melden('auswertung')
            rest = versuche_max - versuch
            antwort = mfrage(bericht_frage(res, plan, namen, rest), 'Bericht', 'manager_bericht')
            m = ENTSCHEIDUNG.search(antwort)
            if m is None or m.group(1).upper() == 'FERTIG' or rest == 0:
                return ergebnis_von(res, antwort[m.end():].strip() if m else antwort, plan, versuch)
            try:
                neu = einstellen_ausfuehren(pruefe_plan(_json(antwort[m.end():]), kand, runden_max, einstellen_max))
            except ValueError:
                neu = None
            if neu is None or 'antwort' in neu:
                return ergebnis_von(res, antwort[m.end():].strip(), plan, versuch)
            plan = neu
        return ergebnis_von(res, '', plan, versuch)
    except kette.Abgebrochen as exc:
        r = {'status': exc.status, 'grund': exc.grund, 'ergebnis': (res or {}).get('ergebnis', ''), 'urteil': (res or {}).get('urteil', ''), 'runden': (res or {}).get('runden', 0)}
        return {**r, 'zusammenfassung': '', 'versuche': versuch, 'plan': plan, 'protokoll': protokoll}
