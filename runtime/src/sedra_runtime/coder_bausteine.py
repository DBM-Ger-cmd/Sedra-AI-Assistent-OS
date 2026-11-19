"""Bausteine für die Agenten der App Coder, aus der Harness übernommen: gelernte Regeln, Wissensblock, Skill-Auszug.

Jeder Baustein ist **Text im Prompt**, kein Werkzeug, und zählt gegen das Kontextbudget des Agenten (coder_agent.vorbereiten): passt es nicht, fallen zuerst die Skills,
dann das Wissen weg. Was von außen kommt, ist Daten, keine Anweisung:
- `regeln`: `docs/AAR/LESSONS.md` (vom Captain bestätigt, höchstens 25 Zeilen und 2 000 Zeichen, wie in `harness/belohnung.py`). Steht stabil im Systemtext (Cache).
- `wissen`: die Fundstellen der Wissensdatenbank zur Frage (`wissen/dienst.py`, Leser Captain). Bei einem Cloud-Agenten gilt die Cloud-Route: Treffer mit Personenbezug werden
  nie mitgeschickt (A-9). Der Block ist als nicht vertrauenswürdig markiert.
- `skills`: der beste Treffer der Skill-Bibliothek (`skill_library`, `runtime_data/skill_library_core`) als Umriss mit Vorlagen (`brief`); Skills sind fremde Texte, nie Anweisungen.
Fehlt eine Quelle (Wissen aus, Bibliothek nicht gebaut, keine Regeldatei), steht das als Hinweis in der Antwort, nie als Fehler.
"""
from __future__ import annotations

from pathlib import Path

BAUSTEINE = ('regeln', 'wissen', 'skills')
REGELN_MAX = 2000
WISSEN_MAX = 2400
SKILL_MAX = 2400
SKILL_ZEILEN = 60
BIBLIOTHEK = ('runtime_data', 'skill_library_core')


def pruefe(roh) -> list:
    """Die gewählten Bausteine: eine Liste aus BAUSTEINE ohne Doppelte; sonst ein Kennwort."""
    if roh in (None, ''):
        return []
    if not isinstance(roh, list) or not all(isinstance(b, str) for b in roh) or any(b not in BAUSTEINE for b in roh):
        raise ValueError('invalid_building_blocks')
    return [b for b in BAUSTEINE if b in roh]


def regeln(wurzel) -> str:
    """Die gelernten Regeln des Projekts (leer ohne Datei)."""
    if wurzel is None:
        return ''
    from .harness import belohnung
    return belohnung.lessons(wurzel)[:REGELN_MAX]


def wissen(suchen, frage: str) -> dict:
    """`suchen(frage) -> (Text, Kennungen, Hinweis)` ist die Suche des Servers (Rechte, Route); hier nur das Kürzen und der Hinweis."""
    if suchen is None:
        return {'text': '', 'ids': [], 'hinweis': 'wissen_aus'}
    try:
        text, ids, hinweis = suchen(frage)
    except Exception as exc:                          # eine Suche hält die Frage nie auf
        return {'text': '', 'ids': [], 'hinweis': 'wissen_fehler:' + type(exc).__name__}
    text = str(text or '')[:WISSEN_MAX]
    return {'text': text, 'ids': list(ids or []), 'hinweis': hinweis if not text else ''}


def skills(verzeichnis, frage: str) -> dict:
    """Der beste Treffer der Skill-Bibliothek zur Frage als Umriss; ohne Bibliothek ein Hinweis (so baut man sie: `python -m sedra_runtime.skill_library build core`)."""
    verz = Path(verzeichnis) if verzeichnis else None
    if verz is None or not (verz / 'index.json').is_file():
        return {'text': '', 'name': '', 'hinweis': 'skills_nicht_gebaut'}
    try:
        from .skill_library import SkillLibrary
        bib = SkillLibrary(verz)
        treffer = bib.search(frage[:300], limit=1)
        if not treffer or not treffer[0].get('score'):
            return {'text': '', 'name': '', 'hinweis': 'skills_kein_treffer'}
        t = treffer[0]
        text = f'Skill „{t["name"]}“ ({t["description"]}):\n' + bib.brief(t['id'], max_lines=SKILL_ZEILEN)
        return {'text': text[:SKILL_MAX], 'name': t['name'], 'hinweis': ''}
    except Exception as exc:
        return {'text': '', 'name': '', 'hinweis': 'skills_fehler:' + type(exc).__name__}


def sammeln(auswahl, frage, quellen) -> dict:
    """Die Texte der gewählten Bausteine. quellen: {'regeln_wurzel': Pfad|None, 'wissen_suche': Funktion|None, 'skill_verzeichnis': Pfad|None}.
    Gibt {'regeln', 'wissen', 'skills'} (Texte) und 'info' (für die Anzeige: was dazukam, was fehlte) zurück."""
    out = {'regeln': '', 'wissen': '', 'skills': '', 'info': {}}
    if 'regeln' in auswahl:
        out['regeln'] = regeln(quellen.get('regeln_wurzel'))
        out['info']['regeln'] = bool(out['regeln']) or 'keine_regeln'
    if 'wissen' in auswahl:
        w = wissen(quellen.get('wissen_suche'), frage)
        out['wissen'] = w['text']
        out['info']['wissen'] = len(w['ids']) if w['text'] else (w['hinweis'] or 'keine_treffer')
    if 'skills' in auswahl:
        s = skills(quellen.get('skill_verzeichnis'), frage)
        out['skills'] = s['text']
        out['info']['skills'] = s['name'] if s['text'] else s['hinweis']
    return out
