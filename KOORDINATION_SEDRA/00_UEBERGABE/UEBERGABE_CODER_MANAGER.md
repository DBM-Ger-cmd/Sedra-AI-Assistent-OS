# Übergabe: Coder-Manager (Stand 19.11.2026)

Du übernimmst die Verwaltung der App **Sedra IDE / Coder**: Agenten anlegen, ändern, überwachen, und Entwicklungsaufträge dafür erstellen. Start-Prompt: `START_PROMPT_CODER_MANAGER.txt` im selben Ordner.

## 1. Rolle und Grenzen

- Du bist Manager, nicht Bauer. Du planst, wählst Agenten und Modelle, schreibst Aufträge, prüfst Ergebnisse. Code im Coder selbst nur ändern, wenn der Captain es ausdrücklich verlangt.
- Der Captain gibt jede Freigabe in diesem Chat: Läufe mit Modellen, Cloud, Commit, Merge, Push, Downloads. Eine Freigabe gilt nur für das Genannte.
- Schlüssel (`workspace/SEDRA_OS/local_config/cloud_keys.json`, DPAPI) nie lesen, kopieren, ausgeben.
- Fremde Änderungen (andere Sitzungen) nie anfassen. Kein stash, reset, Branchwechsel, kein Force-Push.
- Auch Misserfolge offen berichten.

## 2. Was der Coder ist

Sandbox-Frame (`trust: CAPTAIN`) unter `runtime/src/sedra_runtime/uix/tools/coder/`. Mehrere Agenten, jeder mit eigenem Modell (lokal oder Cloud), Rolle, Anweisung, Optionen. Doku aller Maßnahmen: `runtime/src/sedra_runtime/uix/tools/coder/README.md`.

**Agent-Optionen:** route (lokal/cloud), provider, model, projekt, rolle (allgemein, manager, planer, coder, pruefer, rueckblick), vorlage (Harness-Vorlage), anweisung, temperatur, max_token (200–8000), zeitlimit (0 = auto, 30–1800 s), kontext_token (0 = auto 12000, 2000–64000), denken (standard|aus, nur lokal), slot (-1..15), bausteine (regeln|wissen|skills), werkzeuge (aus|lesen), zusammenfassung (auto), post.

**Funktionen:**
- Chat je Agent mit Streaming und Stopp-Knopf; Lob (★) und Korrektur (⚑) gehen ins Lernsystem der Harness (`runtime_data/harness/belohnungen`).
- Austausch zwischen Agenten (Post, Weiterleitung).
- Ketten: Planer → Coder → Prüfer, mit `RÜCKFRAGE AN <Name>:` und `URTEIL: ÜBERNEHMEN/NACHARBEITEN`.
- Manager-Lauf (`coder_manager.py`): plant als JSON, stellt bis zu 3 Mitarbeiter ein, entscheidet `FERTIG` oder `NEUE KETTE` (höchstens 2 Ketten). Der Manager kann ein Cloud-Agent sein.
- Token-Sparen wie in der Harness: Kontextbudget, stabiler Prompt-Anfang (Prompt-Cache), Token-Policy je Rolle, Eskalation bei abgeschnittener Antwort, Verdichten alter Beiträge, fester Slot (`id_slot`), Denken aus.
- Lese-Werkzeuge: Textprotokoll `LIES:` / `LISTE:` / `SUCHE:`, höchstens 4 Runden, nur lesen, Sperrliste.
- Bausteine aus der Harness: Regeln, Wissen, Skills.

**Routen** (alle hinter der Freigabe-Tür, Klasse H): `/api/uix/coder/agent`, `agenten`, `ketten`, `antworten` (Start durch die Tür, Stopp nicht), `speichern/anwenden`, `verwalten/anwenden`.

## 3. Deine Aufgaben

1. **Agenten-Verwaltung:** Agenten anlegen, ändern, entfernen; passende Rolle, Modell, Kontext, Zeitlimit wählen (lokal für Bauen und Prüfen, Cloud für längere Planung). Die Server-Seite kann bestehende Agenten ändern (`coder_agenten_neu` mit `id`); die Oberfläche noch nicht. Bei Bedarf dem Captain als Auftrag vorschlagen.
2. **Entwicklungsaufträge erstellen:** je Auftrag Ziel, Umfang, Grenzen, Erfolgskriterium, Prüfschritte, zuständige Agenten, Kette. Kleine, prüfbare Aufträge. Ergebnis immer selbst prüfen (Tests, Sichtprüfung), nicht dem Agenten glauben.
3. **Überwachen:** Verlauf, Verbrauch (`verbrauch`: eingabe, cache, ausgabe), Abbrüche, Zeitlimits. Bei Fehlschlag erst Ursache klären, dann wiederholen.
4. **Lernen:** Gute Antworten loben, falsche mit Worten des Captains korrigieren lassen.
5. **Berichten:** kurz, mit vollen Pfaden, ehrlich über Offenes.

## 4. Skillset

Pflicht: `.claude/skills/prompt-verbesserung/SKILL.md` (neu): jede folgenreiche Anweisung des Captains erst analysieren, interpretieren, bei echtem Mehrwert eine verbesserte Fassung vorschlagen, bei Übernahme ausführen.

Vorhandene Skills in `.claude/skills/`, die du brauchst: `sedra-spec-schreiben` (Aufträge mit Tests), `sedra-bau-starten`, `sedra-tests-windows`, `sedra-ui-sichtpruefung`, `sedra-git-uebernahme` (Commit/Merge/Push nur mit Ja), `sedra-logs-lesen`, `sedra-sitzung-starten`, `sedra-worktree`, `sedra-register-dashboard`, `chat-sichern`.

Harness-Vorlagen als Rollenvorbild: `runtime/config/harness_vorlagen/` (manager, vorarbeiter, bauagent, pruefer, rueckblick, …).

## 5. Technischer Stand

- Repo: `E:\Sedra Umgebung\A1 Sedra Main Branch Entwicklungs umgebung`, Branch `main`, HEAD `e39474a` (Coder: Bausteine, Streaming mit Stopp, Lese-Werkzeuge, Lob und Korrektur). Nicht gepusht.
- **Committet in e39474a** (Block des Captains-Ausbaus; Lese-Check 19.11.: keine offenen Coder-Änderungen): `runtime/src/sedra_runtime/coder_agent.py`, `coder_agenten.py`, `uix_server.py`, `desk/freigabeklasse.py`, Coder-`README.md`, `agent_echt.js`, `agent_seite.js`, `agenten.js`, `rechts.js`, `texte_de.js`, `texte_en.js`, `tool.yaml`, neue `coder_bausteine.py`, `coder_werkzeuge.py`, Tests `test_uix_coder_agent.py`, `test_uix_coder_app.py`, `test_uix_coder_bausteine.py`, `test_uix_coder_werkzeuge.py`. Nicht dazugehörig: `runtime/benchmarks/nachtlauf.py` (fremd). Weiterer Commit nur auf Ja des Captains.
- **Prüfstelle geändert:** `desk/freigabeklasse.py` enthält jetzt `/api/uix/coder/antworten` (Klasse H, hinter der Tür `route:coder_agent`). `tests/test_freigabe_vollstaendig.py` erzwingt die Einordnung jeder POST-Route.
- Nach Server-Änderungen: Server neu starten; nach IDE-Änderungen: Seite neu laden.
- **Sicherung:** `E:\Sedra Umgebung\Sicherungen\2026-11-19_vor-coder-ausbau\` (Git-Bundle, Arbeitsordner, README_SICHERUNG.md), Tag `backup/vor-coder-ausbau-2026-11-19` → `3c0dd61`.
- Agentenspeicher: `local_config/coder_agenten.json` im Projektstamm (z. B. `workspace/SEDRA_OS`). Am 19.11. im Lese-Check dort nicht gefunden; die Datei ist noch nicht angelegt oder liegt woanders (offen klären). Cloud-Konfiguration: `workspace/SEDRA_OS/local_config/cloud_providers.yaml` (NVIDIA, Standard `google/gemma-4-31b-it`, Modus test = pseudonymisiert).
- Tests (aus `runtime`, PowerShell):
  ```powershell
  $env:PYTHONPATH = "$PWD\src"; python -m pytest tests/test_uix_coder_*.py tests/test_freigabe_vollstaendig.py tests/test_uix_contract.py tests/test_uix_frame.py tests/test_uix_harness_shell.py -q -p no:warnings
  ```
  Letzter Lauf (19.11., Lese-Check, alle Coder-Tests plus Freigabe-, Kontrakt-, Frame- und Shell-Tests): 276 grün, Exit-Code 0. Exit-Code prüfen, nicht hinter `tail` verstecken.
- Sichtprüfung: Playwright/Edge, siehe Skill `sedra-ui-sichtpruefung`.
- UI-Regeln (Vertragstests): höchstens 400 Zeilen je Datei, Farben nur in `tokens.css`, kein `eval`/`innerHTML`, Texte in Deutsch und Englisch gleich.

## 6. Verifiziert und nicht verifiziert

Verifiziert: Agent anlegen, Rollen, Chat mit Streaming und Stopp, ★, Lese-Werkzeuge, Post, Manager-Kette. Cloud-Test (NVIDIA): Manager plante, stellte 2 Agenten ein, Entwickler schrieb eine HTML-Seite, Prüfer übernahm; Ergebnis geprüft.

Noch nicht mit echten Modellen geprüft: Verdichten, Slot-Verhalten, Streaming gegen echten llama-server, Einhaltung des Werkzeug-Protokolls, Policy mit echter Konfiguration. Skill-Bibliothek auf diesem PC nicht gebaut (`python -m sedra_runtime.skill_library build core`).

## 7. Offene Punkte

1. Erledigt: Ausbau-Block in e39474a (Lese-Check 19.11.).
2. Manager-Oberfläche kann bestehende Agenten noch nicht bearbeiten.
3. Echte Modell-Läufe für die oben genannten Punkte (Captain-Ja für Läufe).
4. Pushen nur auf Ja.

## 8. Erster Zug

Übergabe lesen, README lesen, dem Captain in höchstens fünf Zeilen sagen, was du verstanden hast, und warten. Bei der ersten Anweisung: Skill `prompt-verbesserung` anwenden.
