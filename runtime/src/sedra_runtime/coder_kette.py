"""Ketten der App Coder: Agenten arbeiten nacheinander und tauschen Ergebnisse und Rückfragen von selbst aus (Factory-Ablauf Planer → Coder → Prüfer).

Hier steht nur der Ablauf, ohne Server und ohne Modell: `frage(agent_id, text)` stellt die Frage an einen Agenten (der Server ruft damit
coder_agent auf) und gibt dessen Antwort als Wörterbuch zurück. So lässt sich der Ablauf mit einer Attrappe prüfen.

Zusammenspiel in drei Regeln, die jeder Agent der Kette im Text bekommt:
- Das Ergebnis eines Schritts geht als Nachricht an den nächsten Agenten.
- Eine Rückfrage steht als letzter Teil der Antwort: `RÜCKFRAGE AN <Name>: <Frage>`. Der Angefragte antwortet, die Antwort geht an den Fragenden zurück.
- Ein Prüfer schließt mit `URTEIL: ÜBERNEHMEN` oder `URTEIL: NACHARBEITEN`. Bei „Nacharbeiten“ geht seine Begründung an den Agenten davor, dann prüft er erneut
  (höchstens `RUNDEN_MAX` Mal).
Es bleibt Text: kein Agent führt etwas aus oder speichert etwas.
"""
from __future__ import annotations

import re

SCHRITTE_MAX = 5
RUNDEN_MAX = 3                 # Nacharbeit nach einem Prüfer-Urteil
RUECKFRAGEN_MAX = 3            # je Schritt
ANTWORT_MAX = 12000            # so viel einer Antwort steht im Protokoll (und damit in den Chats)
FRAGE_MAX = 11000             # so viel einer Frage geht an einen Agenten (mit Hinweis unter coder_agent.TEXT_MAX)
WEITER_MAX = 9000              # so viel einer Antwort geht an den nächsten Agenten
ZEILE_MAX = 700                # so viel steht je Eintrag im Protokoll
PROTOKOLL_MAX = 80

RUECKFRAGE = re.compile(r'R[ÜU]CKFRAGE\s+AN\s+[„"“]?([^:\n„“"]{1,40}?)[“"”]?\s*:\s*(.+)', re.S | re.I)
URTEIL = re.compile(r'URTEIL\s*:\s*(ÜBERNEHMEN|UEBERNEHMEN|NACHARBEITEN|VERWERFEN)', re.I)


class Abgebrochen(Exception):
    """Die Kette wurde gestoppt oder ein Agent konnte nicht antworten; `grund` ist ein Kennwort für die Oberfläche."""

    def __init__(self, status, grund=''):
        super().__init__(status)
        self.status, self.grund = status, grund


def pruefe_start(payload, teilnehmer) -> dict:
    """Eingabe für eine Kette prüfen. Fehler nur als Kennwort."""
    if not isinstance(payload, dict):
        raise ValueError('invalid_payload')
    schritte = payload.get('schritte')
    if not isinstance(schritte, list) or not 1 <= len(schritte) <= SCHRITTE_MAX or not all(isinstance(s, str) for s in schritte):
        raise ValueError('invalid_steps')
    if len(set(schritte)) != len(schritte):
        raise ValueError('steps_not_unique')
    if any(s not in teilnehmer for s in schritte):
        raise ValueError('invalid_agent')
    aufgabe = str(payload.get('aufgabe') or '').strip()
    if not aufgabe or len(aufgabe) > 3000:
        raise ValueError('task_invalid')
    runden = payload.get('runden', RUNDEN_MAX)
    if isinstance(runden, bool) or not isinstance(runden, int) or not 0 <= runden <= RUNDEN_MAX:
        raise ValueError('invalid_rounds')
    return {'schritte': list(schritte), 'aufgabe': aufgabe, 'runden': runden}


def ist_pruefer(a) -> bool:
    return a.get('rolle') == 'pruefer' or a.get('vorlage') == 'pruefer'


def _kappe(text, grenze) -> str:
    text = str(text or '').strip()
    return text if len(text) <= grenze else text[:grenze - 2].rstrip() + ' …'


def hinweis(teilnehmer, aid) -> str:
    """Die drei Regeln des Zusammenspiels, mit den Namen der anderen Agenten dieser Kette."""
    andere = [a['name'] for k, a in teilnehmer.items() if k != aid]
    text = ('Du arbeitest in einer Kette mit anderen Agenten' + (f' ({", ".join(andere)})' if andere else '') + '. Brauchst du eine Auskunft von einem von ihnen, '
            'schreibe als letzten Teil deiner Antwort: RÜCKFRAGE AN <Name>: <deine Frage>.')
    if ist_pruefer(teilnehmer[aid]):
        text += ' Schließe deine Prüfung mit „URTEIL: ÜBERNEHMEN“ oder „URTEIL: NACHARBEITEN“ und nenne bei Nacharbeit die Gründe.'
    return text


def urteil(text) -> str:
    """'uebernehmen', 'nacharbeiten', 'verwerfen' oder '' (kein Urteil)."""
    m = URTEIL.search(str(text or ''))
    if not m:
        return ''
    return {'UEBERNEHMEN': 'uebernehmen', 'ÜBERNEHMEN': 'uebernehmen', 'NACHARBEITEN': 'nacharbeiten', 'VERWERFEN': 'verwerfen'}[m.group(1).upper()]


def lauf(teilnehmer, schritte, aufgabe, frage, *, melde=None, abbruch=None, runden_max=RUNDEN_MAX, rueckfragen_max=RUECKFRAGEN_MAX) -> dict:
    """Die Kette ausführen. teilnehmer: {id: {'name', 'rolle', 'vorlage'}} (nur die der Kette). frage(id, text) → {'status', 'antwort', 'gruende'?}.
    melde(eintrag) wird für jeden Eintrag des Protokolls gerufen, abbruch() fragt nach einem Stopp. Gibt Status, Ergebnis und Protokoll zurück."""
    protokoll = []
    zaehler = {'runden': 0}

    def namen(aid):
        return teilnehmer[aid]['name']

    def stelle(aid, von, text, art):
        if abbruch is not None and abbruch():
            raise Abgebrochen('abgebrochen')
        out = frage(aid, _kappe(text, FRAGE_MAX) + '\n\n' + hinweis(teilnehmer, aid))
        eintrag = {'agent': aid, 'name': namen(aid), 'von': von, 'art': art, 'frage': _kappe(text, ZEILE_MAX),
                   'status': 'ok' if out.get('status') == 'completed' else 'fehler', 'antwort': ''}
        if out.get('status') != 'completed':
            eintrag['grund'] = ','.join(str(g) for g in (out.get('gruende') or [out.get('status')])[:3])[:120]
            _ablegen(eintrag)
            raise Abgebrochen('fehler', eintrag['grund'])
        eintrag['antwort'] = _kappe(out.get('antwort'), ANTWORT_MAX)
        _ablegen(eintrag)
        return str(out.get('antwort') or '').strip()

    def _ablegen(eintrag):
        protokoll.append(eintrag)
        del protokoll[:-PROTOKOLL_MAX]
        if melde is not None:
            melde(dict(eintrag))

    def mit_rueckfragen(aid, antwort):
        """Hat der Agent am Ende eine Rückfrage gestellt, geht sie an den Angefragten; dessen Antwort kommt zurück, dann antwortet er neu."""
        for _ in range(rueckfragen_max):
            m = RUECKFRAGE.search(antwort)
            if not m:
                break
            ziel = next((k for k in teilnehmer if k != aid and teilnehmer[k]['name'].lower() == m.group(1).strip().lower()), None)
            if ziel is None:
                break
            ant = stelle(ziel, namen(aid), f'Rückfrage von Agent „{namen(aid)}“:\n{m.group(2).strip()}', 'rueckfrage')
            antwort = stelle(aid, namen(ziel), f'Antwort von Agent „{namen(ziel)}“ auf deine Rückfrage:\n{_kappe(ant, WEITER_MAX)}', 'antwort_auf_rueckfrage')
        return antwort

    antworten = {}
    status, ergebnis, letztes_urteil = 'fertig', '', ''
    try:
        i = 0
        while i < len(schritte):
            aid = schritte[i]
            if i == 0:
                antwort = stelle(aid, 'Auftrag', aufgabe, 'schritt')
            else:
                vor = schritte[i - 1]
                antwort = stelle(aid, namen(vor), f'Nachricht von Agent „{namen(vor)}“:\n{_kappe(antworten[vor], WEITER_MAX)}', 'schritt')
            antworten[aid] = mit_rueckfragen(aid, antwort)
            if ist_pruefer(teilnehmer[aid]):
                letztes_urteil = urteil(antworten[aid])
                if letztes_urteil == 'nacharbeiten' and i > 0 and zaehler['runden'] < runden_max:
                    zaehler['runden'] += 1
                    vor = schritte[i - 1]
                    antworten[vor] = mit_rueckfragen(vor, stelle(
                        vor, namen(aid), f'Rückmeldung von Agent „{namen(aid)}“ (Prüfer), bitte nacharbeiten:\n{_kappe(antworten[aid], WEITER_MAX)}', 'nacharbeit'))
                    continue                                  # der Prüfer prüft die überarbeitete Fassung erneut (gleicher Schritt)
            i += 1
        ergebnis = antworten[schritte[-1]]
        if letztes_urteil in ('nacharbeiten', 'verwerfen'):
            status = 'nicht_uebernommen'
    except Abgebrochen as exc:
        status = exc.status
        ergebnis = list(antworten.values())[-1] if antworten else ''          # das letzte Ergebnis, das es gab
        return {'status': status, 'grund': exc.grund, 'ergebnis': ergebnis, 'urteil': letztes_urteil, 'runden': zaehler['runden'], 'protokoll': protokoll}
    return {'status': status, 'grund': '', 'ergebnis': ergebnis, 'urteil': letztes_urteil, 'runden': zaehler['runden'], 'protokoll': protokoll}
