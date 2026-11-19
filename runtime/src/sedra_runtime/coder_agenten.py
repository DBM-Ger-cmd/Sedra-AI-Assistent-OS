"""Eigene Agenten der App Coder: mehrere Gespräche nebeneinander, jeder mit eigenem Modell (lokal oder Cloud).

Ein Agent ist eine kleine Sitzung auf dem Server (`local_config/coder_agenten.json`, nur lokal, nie im Projekt): Name, Weg, Anbieter,
Modell, Projekt und der Verlauf der Antworten. Der Rahmen des Coders hat keinen Zugang zum Harness; die Agenten bleiben im Coder und
antworten nur als Text (siehe coder_agent.py). Hier stehen nur Prüfung und Form, nie Dateitext.
"""
from __future__ import annotations

import re
import secrets
import threading

from . import coder_agent

AGENTEN_MAX = 12
NAME_MAX = 40
VERLAUF_MAX = 40
ID_RE = re.compile(r'^CA-[0-9A-F]{8}$')
LOCK = threading.Lock()          # ein Schreibvorgang nach dem anderen; die Antworten selbst laufen parallel
LEER = {'agenten': []}


def neue_id() -> str:
    return 'CA-' + secrets.token_hex(4).upper()


def _text(wert, grenze) -> str:
    return wert[:grenze] if isinstance(wert, str) else ''


def _verlauf(roh) -> list:
    out = []
    for h in (roh if isinstance(roh, list) else [])[-VERLAUF_MAX:]:
        if isinstance(h, dict) and h.get('role') in ('user', 'assistant') and isinstance(h.get('content'), str):
            out.append({'role': h['role'], 'content': h['content'][:coder_agent.TEXT_MAX]})
    return out


def bereinige(roh) -> dict:
    """Aus beliebigem Eingang eine gültige Liste machen; Ungültiges fällt weg, nie ein Fehler."""
    agenten = []
    for a in (roh.get('agenten') if isinstance(roh, dict) else None) or []:
        if not isinstance(a, dict) or not ID_RE.match(str(a.get('id') or '')):
            continue
        route = a.get('route') if a.get('route') in coder_agent.ROUTEN else 'lokal'
        provider = _text(a.get('provider'), 40)
        if not coder_agent.ANBIETER.match(provider):
            provider = ''
        try:
            opt = coder_agent.optionen(a)
        except ValueError:
            opt = coder_agent.optionen({})
        agenten.append({'id': a['id'], 'name': _text(a.get('name'), NAME_MAX) or 'Agent', 'route': route, 'provider': provider,
                        'model': _text(a.get('model'), 120), 'projekt': _text(a.get('projekt'), 60), 'verlauf': _verlauf(a.get('verlauf')),
                        'post': _post(a.get('post')), **opt, 'zusammenfassung': _text(a.get('zusammenfassung'), coder_agent.ZUSAMMENFASSUNG_MAX)})
    return {'agenten': agenten[:AGENTEN_MAX]}


# Austausch zwischen Agenten: ein Agent leitet eine Antwort an einen anderen weiter; dessen Antwort legt der Server als Post beim Absender ab.
# Der Post kommt bei der nächsten Frage des Absenders vor die Frage (nicht als eigene Nachricht: manche Modelle verlangen den Wechsel Nutzer/Antwort).
POST_MAX = 5
POST_TEXT = 800


def _post(roh) -> list:
    out = []
    for p in (roh if isinstance(roh, list) else [])[-POST_MAX:]:
        if isinstance(p, dict) and isinstance(p.get('text'), str) and p['text'].strip():
            out.append({'von': _text(p.get('von'), NAME_MAX) or 'Agent', 'text': p['text'][:POST_TEXT]})
    return out


def post_ablegen(z: dict, aid, von: str, text: str) -> dict:
    """Eine Rückmeldung eines anderen Agenten beim Agenten `aid` ablegen (die letzten fünf bleiben)."""
    a = finde(z, aid)
    if a is None:
        raise ValueError('invalid_agent')
    a['post'] = _post([*a.get('post', []), {'von': von, 'text': text}])
    return z


def verdichten_anwenden(z: dict, aid, zu: list, zusammenfassung: str) -> bool:
    """Die ältesten Beiträge `zu` durch die Zusammenfassung ersetzen. Nur wenn der Verlauf noch mit genau diesen Beiträgen beginnt (inzwischen Geändertes bleibt unberührt)."""
    a = finde(z, aid)
    if a is None or not zu or a['verlauf'][:len(zu)] != zu:
        return False
    a['verlauf'] = a['verlauf'][len(zu):]
    a['zusammenfassung'] = zusammenfassung[:coder_agent.ZUSAMMENFASSUNG_MAX]
    return True


def post_leeren(z: dict, aid) -> dict:
    a = finde(z, aid)
    if a is not None:
        a['post'] = []
    return z


def post_vorspann(a: dict, platz: int) -> str:
    """Der Text, der dem Post vor der nächsten Frage vorangestellt wird, höchstens `platz` Zeichen; leer ohne Post."""
    zeilen = [f'- {p["von"]}: {p["text"]}' for p in a.get('post') or []]
    if not zeilen or platz < 100:
        return ''
    text = 'Rückmeldungen anderer Agenten seit deiner letzten Frage:\n' + '\n'.join(zeilen) + '\n\nAktuelle Frage:\n'
    return text if len(text) <= platz else text[:platz - 20].rstrip() + ' …\n\nAktuelle Frage:\n'


def pruefe_neu(payload) -> dict:
    """Eingabe für einen neuen Agenten. Fehler nur als Kennwort."""
    if not isinstance(payload, dict):
        raise ValueError('invalid_payload')
    name = str(payload.get('name') or '').strip()[:NAME_MAX] or 'Agent'
    route = str(payload.get('route') or 'lokal')
    if route not in coder_agent.ROUTEN:
        raise ValueError('invalid_route')
    provider = str(payload.get('provider') or '')
    model = str(payload.get('model') or '')
    if route == 'cloud' and (not coder_agent.ANBIETER.match(provider) or not model or len(model) > 120):
        raise ValueError('cloud_choice_invalid')
    projekt = str(payload.get('projekt') or '').strip()
    if len(projekt) > 60 or any(c in projekt for c in '/\\?# '):          # leer = Agent ohne Projekt (kein Dateikontext)
        raise ValueError('invalid_project')
    if len(model) > 120:
        raise ValueError('invalid_model')
    return {'name': name, 'route': route, 'provider': provider if route == 'cloud' else '', 'model': model, 'projekt': projekt,          # lokal: das gewünschte lokale Modell (leer = das geladene)
            **coder_agent.optionen(payload)}


def aendern(z: dict, aid, payload) -> dict:
    """Name, Modell, Projekt und Optionen eines Agenten ändern (Verlauf bleibt). Unbekannte Kennung ist ein Kennwort."""
    a = finde(z, aid)
    if a is None:
        raise ValueError('invalid_agent')
    a.update(pruefe_neu({**{k: a[k] for k in ('name', 'route', 'provider', 'model', 'projekt', 'rolle', 'anweisung', 'temperatur', 'max_token', 'vorlage', 'zeitlimit', 'kontext_token', 'denken', 'slot', 'bausteine', 'werkzeuge')}, **(payload or {})}))
    return z


def entfernen(z: dict, aid) -> dict:
    """Einen Agenten samt Verlauf entfernen."""
    if finde(z, aid) is None:
        raise ValueError('invalid_agent')
    return {'agenten': [a for a in z['agenten'] if a['id'] != aid]}


def anlegen(z: dict, eingabe: dict) -> tuple[dict, dict]:
    """Einen Agenten anhängen. Gibt (neue Liste, Agent) zurück; zu viele Agenten sind ein Kennwort."""
    if len(z['agenten']) >= AGENTEN_MAX:
        raise ValueError('too_many_agents')
    a = {**eingabe, 'id': neue_id(), 'verlauf': [], 'post': [], 'zusammenfassung': ''}
    return {'agenten': [*z['agenten'], a]}, a


def finde(z: dict, aid) -> dict | None:
    if not isinstance(aid, str) or not ID_RE.match(aid):
        return None
    return next((a for a in z['agenten'] if a['id'] == aid), None)


def verlauf_anhaengen(z: dict, aid: str, frage: str, antwort: str) -> dict:
    a = finde(z, aid)
    if a is None:
        return z
    a['verlauf'] = (a['verlauf'] + [{'role': 'user', 'content': frage[:coder_agent.TEXT_MAX]},
                                     {'role': 'assistant', 'content': antwort[:coder_agent.TEXT_MAX]}])[-VERLAUF_MAX:]
    return z


def sicht(z: dict) -> list:
    """Was die Oberfläche zeigt: Name, Weg, Modell, Projekt und Verlauf, ohne Schlüssel."""
    return [{'id': a['id'], 'name': a['name'], 'route': a['route'], 'provider': a['provider'], 'model': a['model'],
             'projekt': a['projekt'], 'verlauf': a['verlauf'], 'rolle': a['rolle'], 'anweisung': a['anweisung'],
             'temperatur': a['temperatur'], 'max_token': a['max_token'], 'vorlage': a['vorlage'], 'zeitlimit': a['zeitlimit'], 'kontext_token': a['kontext_token'], 'denken': a['denken'], 'slot': a['slot'], 'bausteine': a['bausteine'], 'werkzeuge': a['werkzeuge'], 'bausteine': a['bausteine'], 'zusammenfassung': a.get('zusammenfassung', ''),
             'post': len(a.get('post') or [])} for a in z['agenten']]
