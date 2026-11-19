"""Lese-Werkzeuge für die Agenten der App Coder: das Modell liest Dateien nur bei Bedarf, statt dass jede Frage ganze Dateien mitschickt (spart Token).

Ein Protokoll aus Textzeilen, das jedes Modell kann (lokal wie Cloud, ohne eingebaute Werkzeugaufrufe). Besteht die Antwort nur aus bis zu drei Zeilen der Form
    LIES: <Pfad>      eine Datei des Projekts lesen
    LISTE: <Ordner>   den Inhalt eines Ordners auflisten (leer oder . für die Wurzel)
    SUCHE: <Begriff>  im Projekt suchen (Treffer je Zeile)
führt der Server sie aus und gibt dem Modell das Ergebnis; es antwortet dann (höchstens `RUNDEN_MAX` Runden). Nur lesen, über dieselben Wege wie der Explorer: Sperrliste
(Schlüssel, lokale Konfiguration), keine Binärdateien, keine großen Dateien. Es gibt kein Schreiben und kein Ausführen; Änderungen bleiben Vorschläge im Text.
"""
from __future__ import annotations

import re

RUNDEN_MAX = 4
ZEILEN_MAX = 3
JE_WERKZEUG = 3000          # Zeichen je Ergebnis
GESAMT = 6000               # Zeichen je Runde
ZEILE = re.compile(r'^\s*(LIES|LISTE|SUCHE)\s*:\s*(.*?)\s*$', re.I)
ARTEN = ('lesen', 'aus')

HINWEIS = ('Du kannst Dateien des Projekts lesen, statt sie alle mitgeschickt zu bekommen. Schreibe dafür als GANZE Antwort nur Zeilen dieser Form (höchstens drei, sonst nichts): '
           '„LIES: pfad“, „LISTE: ordner“ oder „SUCHE: begriff“. Du bekommst das Ergebnis und antwortest dann. Lies nur, was du für die Frage brauchst. '
           'Schreiben oder Ausführen kannst du nicht; Änderungen schlägst du als Text vor.')


def pruefe(roh) -> str:
    roh = roh or 'aus'
    if roh not in ARTEN:
        raise ValueError('invalid_tools')
    return roh


def erkenne(antwort) -> list:
    """Die Werkzeugaufrufe einer Antwort, nur wenn die GANZE Antwort aus 1 bis 3 solcher Zeilen besteht; sonst []. Gibt [(art, argument)] mit art in lies, liste, suche zurück."""
    zeilen = [z for z in str(antwort or '').strip().splitlines() if z.strip()]
    if not 1 <= len(zeilen) <= ZEILEN_MAX:
        return []
    out = []
    for z in zeilen:
        m = ZEILE.match(z)
        if not m:
            return []
        out.append((m.group(1).lower(), m.group(2).strip().strip('`"\'')))
    return out


def _lies(r, pfad):
    if r.get('binary'):
        return f'Datei {pfad}: keine Textdatei.'
    if r.get('too_large'):
        return f'Datei {pfad}: zu groß zum Lesen.'
    inhalt = str(r.get('inhalt') or '')
    kopf = f'Datei {pfad} ({len(inhalt)} Zeichen' + (', gekürzt' if len(inhalt) > JE_WERKZEUG else '') + '):\n'
    return kopf + inhalt[:JE_WERKZEUG]


def _liste(r, pfad):
    zeilen = [('- ' + e['name'] + ('/' if e.get('type') == 'dir' else '')) for e in (r.get('eintraege') or [])]
    text = f'Ordner {pfad or "."}:\n' + ('\n'.join(zeilen) if zeilen else '(leer)')
    return text[:JE_WERKZEUG] + (' …' if len(text) > JE_WERKZEUG else '')


def _suche(r, frage):
    treffer = r.get('treffer') or []
    zeilen = [f'{t["pfad"]}:{t["zeile"]}: {t["text"]}' for t in treffer]
    text = f'Suche „{frage}“: {len(treffer)} Treffer' + (' (gekürzt)' if r.get('gekuerzt') else '') + ('\n' + '\n'.join(zeilen) if zeilen else '')
    return text[:JE_WERKZEUG] + (' …' if len(text) > JE_WERKZEUG else '')


def ausfuehren(aufrufe, leser) -> tuple:
    """Die Aufrufe ausführen. leser: {'lies': f(pfad), 'liste': f(ordner), 'suche': f(frage)} mit den Lese-Wegen des Servers (werfen bei Sperre oder Fehler).
    Gibt (Text für das Modell, Protokoll) zurück; Fehler stehen als Zeile im Text, nie als Absturz."""
    teile, protokoll = [], []
    for art, arg in aufrufe:
        try:
            if art == 'lies':
                text = _lies(leser['lies'](arg), arg)
            elif art == 'liste':
                text = _liste(leser['liste'](arg if arg not in ('.', '/') else ''), arg or '.')
            else:
                text = _suche(leser['suche'](arg), arg)
            fehler = ''
        except ValueError as exc:
            grund = str(exc)
            fehler = grund
            text = f'{art.upper()} {arg}: ' + ('gesperrt (Schlüssel und lokale Konfiguration bleiben draußen).' if grund == 'access_blocked' else f'nicht möglich ({grund[:60]}).')
        except Exception as exc:
            fehler = type(exc).__name__
            text = f'{art.upper()} {arg}: nicht möglich.'
        teile.append(text)
        protokoll.append({'art': art, 'arg': arg[:120], 'zeichen': len(text), **({'fehler': fehler} if fehler else {})})
    gesamt = '\n\n'.join(teile)
    return (gesamt[:GESAMT] + (' …' if len(gesamt) > GESAMT else '')), protokoll
