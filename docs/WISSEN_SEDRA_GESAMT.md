# SEDRA – Wissensdatei (alle Chats zusammengeführt)

Stand: 31.10.2026. Quellen: Gedächtnisdateien von Claude (Memory), die Sitzungsliste des Cockpits (alle Chats, auch archivierte), das Logbuch `docs/LOGBUCH_AGENT_MANAGER.md`, der Git-Verlauf (527 Commits auf `main`) und der Arbeitschat vom 27. bis 31.10.2026. Kein Inhalt ist erfunden; was nur vermutet ist, steht als Vermutung da. Der Captain ist der Nutzer (David); er entscheidet alle Freigaben.

## 1. Was SEDRA ist
- SEDRA: lokales KI-Betriebssystem mit Cockpit-Oberfläche (UIX), Agenten-Orchestrierung (Orchestra), Modell-Scheduler, Freigabe-Prinzip („Captain entscheidet“, Guard, Gates) und lokalen Modellen (llama-server).
- Repo `DBM-Ger-cmd/Sedra-AI-Assistent-OS`. Hauptumgebung A1: `E:\Sedra Umgebung\A1 Sedra Main Branch Entwicklungs umgebung`, Zweig `spec/agenten-orchestrierung`; `main` steht auf demselben Commit.
- Seit 31.10.2026: Minimal-/USB-Stick-Version wird in `E:\Sedra Umgebung\Sedra Test umgebung für Minimale USB Stick Version` entwickelt und getestet. A1 bleibt die Hauptumgebung der PC-Version (Stable). Ohne Rückfrage nichts verschieben, kopieren oder umbenennen.
- Modelle: `I:\KI-Daten\modelle` (seit 29.10.2026; vorher `E:\HermesAgentOrdner\lokale-modelle`).

## 2. Zeitachse
| Datum | Was |
|---|---|
| 20./21.10. | „Linie“ Bauwerkzeuge vereinheitlichen (L1–L3), Pipeline (PIPE-06/07/09/10/12), Spec 0 Kern-API, Spec 1 Orchestrierung (Design → G2, Bau-Specs s1_* → G3), Spec 4 Shell D (Design, Bau). |
| 22.10. | Spec 1 Harness S1.H7/H8 (Desk-Verben, Runner, Dauerfreigabe), Spec 3 Cloud/GateWay, Spec 7 Wissen/Goldsatz (Messplan). |
| 24./25.10. | Spec 7 Abnahmesatz/Goldsatz, Spec 2 Modelle & Scheduler (Abgleich → G1), Spec 2 Harness S2.H1/H3/H4a, Umstiegsplan, Spec 7 Cloud-Auflagen. |
| 26.10. | S2.H5 Router-Haken, Werkstatt, Slots-Schnappschuss; Index und Plan zum Zusammenlegen von `E:\Sedra Umgebung`. |
| 27.10. | Freigabe-Härtung; UIX-Paket Stufe 1–6 mit Mini-Hub gemergt; 3D-Lauf-Skript `benchmarks/nachtlauf_3d.py`; 6-Stunden-Dauerlauf (15:53–21:53). |
| 28.10. | Auswertung des 6h-Laufs; Härtungslücken, Rekorder mit PC-Ton; Harness Stufe 1 und 2 übernommen; Kurs-Präsentation. |
| 29.10. | Modelle nach `I:\KI-Daten\modelle`; Harness Stufe 3 (Plan, Bau, Cloud-Sitzung); C-Laufwerk aufgeräumt. |
| 30.10. | Harness Stufen 3–6 und Dynamische Rezepte R1–R5 auf `main`/GitHub; R6 mit Modell gelaufen; UIX-Härtungsrunde E1–E4 übernommen. |
| 31.10. | USB-Stick-Version auf `K:\` (Sitzungen laufen), Arbeitsumgebung für Minimal angelegt. |

## 3. Architektur in Stichpunkten
- **Desk/Cockpit/UIX:** Server `sedra_runtime.uix_server`, mehrere Shells (cockpit, minimal, paperclip, start, harness, fisch, gateway-kmu), Werkzeuge unter `uix/tools/*`. Werkzeuge rufen nur `ctx.api()` auf und nutzen kein `fetch` und kein `localStorage` (Vertrags-Test `test_uix_contract`); Speichern ist Sache der Shell.
- **Orchestra:** Agenten (Leitung `foreman`, Recherche `researcher`), Aufgaben, Weckrufe (`wakeups`, Ausgang u. a. `antrag`, `lauf`, `abgelehnt`), Heartbeat, Anträge über `desk/gated.py` und `desk/orchestra_kinds.py` (Applier mit `binding_stale`).
- **Freigaben:** Jeder Lauf braucht eine Einzelfreigabe, außer bei einer Dauerfreigabe (Art `standing`, Token genau einmal). Ein Antrag ist an einen Stand gebunden (Revision/Fingerabdruck); ändert sich der Stand, endet er mit `binding_stale`.
- **Modell-Scheduler:** `ResourceScheduler`, Slots, Rezepte in `workspace/SEDRA_OS/local_config/role_routing.yaml` (nicht in Git). Dynamische Rezepte R1–R6: Block `profile.dynamisch`, `models/aufteilung.py`, Messspeicher `runtime_data/model_messwerte.json`.
- **Harness-Shell** (SPEC_HARNESS_SHELL_v1): Gespräch, Streamen, Sitzungen, Taskleiste (Stufe 1); Werkzeuge, Freigabe-Katalog, Karten, Überschreib-Warnung (Stufe 2); danach Klartext der Aufgaben, Projekte, Vorschau, Modell laden im Eingabebereich, Dateien anhängen mit `+` und `@`.
- **SEDRA baut selbst:** Bau über den Vorarbeiter (`devvm_build`), Claude schreibt Spec, Referenz und versteckte Prüfungen und prüft den Kandidaten. Scheitert der Bau → V4: Referenz bleibt, Befund ins Logbuch.
- **Aufnahme (Sprache):** `sprache/kern.py` (16 kHz, mono, 16 Bit, WAV), Quelle wählbar: Mikrofon (`sounddevice`) oder PC-Ton (WASAPI-Loopback über `PyAudioWPatch`); Route `POST /api/sprache/kern/start {titel, sprache, quelle}`.

## 4. Messergebnisse und Befunde
- **GPU/Treiber:** Ohne NVIDIA-Debug-Modus gab es seit 24.10. Treiber-Zurücksetzungen (nvlddmkm 13/153, LiveKernelEvent 141) und llama-server-Abbrüche. Mit Debug-Modus: 30 Minuten und 6 Stunden stabil (VRAM konstant ca. 9,2–9,3 GiB, max. 72 °C). Der Browserfehler `ERR_NO_BUFFER_SPACE` ist getrennt davon (Windows-Socket-Puffer).
- **6h-Lauf 27.10.:** Keine Modellabbrüche, 88 % der 3D-Objekte; die 88 % sagen nur, dass das Modell acht einfache Formen sauber wiederholt (Vase scheitert öfter). Zur Konstruktionsfähigkeit sagt der Test wenig.
- **Recherche-Fehler (behoben 27.10.):** Zweite Weckrufe hängten sich an einen wartenden Antrag und blieben nach der Entscheidung für immer auf `antrag`; leere Adressen aus dem Hilfsmodell (`research_invalid:urls`). Behoben in `heartbeat.finish`, `pending_request`, `runner.outcome`.
- **Nemotron E4B Q4_K_M:** Abnahme nicht bestanden (C2, C4), ohne Rolle. Nemotron ignorierte Werkzeugergebnisse. Der Nemotron-3.5-Bolt-Test (lmstudio-community, Q6_K) steht aus, weil die Modelldatei fehlt.
- **Qwen3.6-35B-A3B** bleibt Standard-Coder. R6 (30.10.): 28 Lagen, Kontext 65536, VRAM gemessen ca. 8,4 GB gegen 10,5 gerechnet; 40 Lagen starten nicht (CUDA OOM, vermutlich RAM).
- **Hauptmodell** wird bei weniger als ca. 13 GB freiem RAM abgelehnt; ein laufendes Spiel (Mechabellum) blockierte das einmal.
- **Lehre aus SEDRA-Bauten:** Versteckte Prüfungen müssen Rückgabewerte prüfen; Qwen als Vorarbeiter erfindet Lauf-IDs und muss ausdrücklich zum Werkzeugaufruf aufgefordert werden; nach `devvm_build` ist das Gespräch ohne Modell (neu laden).

## 5. Arbeit im Chat vom 27.–31.10.2026 (Claude Code)
- Härtungslücken geschlossen (Commits `4167068`, `0772140`): Scheduler-Poll startet mit dem Server statt erst mit dem Browser (B7); `unknown_decision`/`way_not_offered` zeigen einen deutschen Satz (`FRIENDLY_400`, Feld `code`); ein veralteter Wecken-Antrag (`binding_stale`) schließt jetzt seinen Weckruf (`abgelehnt`); `known_red.txt` bereinigt.
- Rekorder mit wählbarer Quelle (`78f08fb`, `e7c67fe`): Mikrofon oder PC-Ton; Live-Test mit abgespieltem Ton ergab echtes Signal. Die Auswahl wird nicht gespeichert (Werkzeuge dürfen kein `localStorage`).
- Startfehler `UnicodeDecodeError` (cp1252, Byte 0x81) in der Prozessliste behoben: PowerShell gibt UTF-8 aus und Python liest UTF-8 (`models/gpu_preflight.py`). Vorher blieb ein altes Cockpit unerkannt.
- Kurs-Präsentation `docs/KURS_PRAESENTATION_SEDRA.md` (14 Folien) durch eigene Sitzung; ihre Zahlen sind noch nicht gegen das Logbuch geprüft.
- **Arbeitsumgebung Minimal (31.10.):** Sedra A1 bleibt Hauptumgebung für die PC-Version (Stable). Für Entwicklung und Test der Minimal-Version gibt es `E:\Sedra Umgebung\Sedra Test umgebung für Minimale USB Stick Version`. Dorthin wurde die Minimal-Version von `K:\SEDRA` kopiert (752 Dateien, 44,26 GB, ohne `_speedtest_tmp.bin`; Anzahl und Größe stimmen überein). Arbeitsweg: auf E entwickeln, auf K testen; Änderungen müssen vor dem Test auf K übertragen werden (nur auf Ansage). Modelle liegen weiterhin unter `I:\KI-Daten\modelle`. Die Kopie auf K enthält 40,5 GB Modelle unter `modelle`.

## 6. Fallen und Praxiswissen
- **Zwei Python-Umgebungen:** Das Cockpit läuft in `runtime\.venv` (Python 3.14), das System-Python hat mehr Pakete. `sounddevice` fehlte in der venv (jetzt 0.5.6 und `PyAudioWPatch` dort installiert); `numpy` fehlt in der venv, deshalb überspringt der Runner `test_sprache_kern` – direkt starten: im Ordner `runtime/tests` `PYTHONPATH=../src python -m unittest test_sprache_kern`. Stand 30.10.: die Test-Attrappe `_kern_fake` braucht kein numpy mehr.
- **Tests:** Im Ordner `runtime` `PYTHONIOENCODING=utf-8 python benchmarks/run_tests.py scheduler desk orchestra uix`; Browser-Bahn nur mit `--slow`. Bekannt rote Tests in `runtime/tests/known_red.txt` (derzeit `test_uix_flows…Build24…workplace_answers`).
- **Git:** `main` nachziehen: `git branch -f main HEAD`, `git push origin spec/agenten-orchestrierung:refs/heads/main` (nie force). Push, Merge nach `main`, Löschen von Worktrees/Branches und das Beenden fremder Prozesse nur auf ausdrückliches Ja. Commit-Anhang `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- **Logbuch** `docs/LOGBUCH_AGENT_MANAGER.md`: Zeilen `| Datum Zeit | TYP | Text | OP-S2-18 |` unten anhängen, CRLF-bewusst (mit `newline=''` lesen/schreiben).
- **Heredocs im Bash-Tool** verfälschen Backslashes und `\x00` in Python-Strings; Dateien mit Write/Edit schreiben.
- **Cockpit ohne Fenster starten:** `PYTHONPATH=src python -B -u -m sedra_runtime.uix_server --root workspace/SEDRA_OS --architecture architecture/SEDRA_Architecture_v1.20_SELF_DEVELOPMENT --port 8765` (URL mit Token steht in der Ausgabe, Header `X-SEDRA-Token`). `START_SEDRA.bat cockpit --replace` beendet vorher alle laufenden SEDRA-Server; der Start meldet sonst „SEDRA läuft bereits“.
- **Worktree-Bau** (`devvm_build`) braucht `runtime/config/local_paths.yaml` (Kopie, gitignoriert) und `engines` (Junction auf A1; mit `rmdir` entfernen, nie rekursiv löschen), sonst `llama_server_not_found`/`engine_not_installed`.
- **`per_slots`-Werte** im Rezept müssen auf den `tiers` liegen, sonst wird die ganze `role_routing.yaml` ungültig; `server.slots > 1` ohne `per_slots` → `slots_not_measured`. Inhaltsschutz ohne bestätigten Modus ist scharf → Harness zeigt keinen Live-Text.
- **llama-server** überlebt das Beenden des Cockpits und hält VRAM/RAM; am Ende mit `nvidia-smi` prüfen (Beenden nur mit Ja).
- **Stille Aufnahme?** Erst Mikrofon-Stummschaltung/Headset prüfen; die Windows-Mikrofonfreigabe war erlaubt. Der PC-Ton liefert nur, solange etwas abgespielt wird.
- Der Auto-Modus sperrt zusammengesetzte Befehle mit `branch -D` und Remote-Löschen: einzeln ausführen. Die Bash/PowerShell-Prüfung fällt manchmal aus; erneut versuchen.

## 7. Arbeitsweise des Captains
Deutsch, kurz, Ergebnis zuerst, Zahlen belegen, Unsicheres als Vermutung kennzeichnen. Nach Messläufen: Logbuch, Commit, `main` nachziehen, dann berichten. Unbeaufsichtigte/lange Läufe, Downloads und Freigaben nur auf ausdrückliches Ja; Berechtigungen zu Beginn einer Aufgabe gesammelt abholen. Entwicklung zuerst als Spec (G1 Anforderungen, G2 Design, G3 Bau), jedes Gate entscheidet der Captain; Entscheidungsfragen mit Vorschlag stellen. Oberfläche: wo gehandelt werden kann, steht die Handlung selbst, kein Verweis. Der Captain testet am Ende selbst im Cockpit; vorher Browser-Abnahme mit Playwright (`harness_abnahme.py --stufeN`, `uix_check`). Bei langem Kontext lagert er Arbeit in eigene Sitzungen aus und macht `/clear`.

## 8. Offene Punkte (Stand 31.10.2026)

**Stand 19.11.2026:** Die aktuellen offenen Punkte (Coder-Manager, Modelltest, Translator-App, Wissens-Sitzung) stehen in Abschnitt 27. **Stand 17.11.2026:** Die offenen Punkte zum Workflow Studio stehen in Abschnitt 23. Die Liste unten ist vom 31.10. und nur teilweise noch gültig.

1. **Nemotron-Test:** Modelldatei fehlt; Download nur mit Ja; die Sitzung `lauf-und-nemotron` wartet auf zwei Klicks im Cockpit.
2. **Wiederholungs-Deckel:** Soll eine Dauerfreigabe Wiederholungen derselben Aufgabe decken (wie viele)? Entscheidung des Captains.
3. **Dynamische Rezepte:** Tempo je Lagenzahl und Laden bei knappem Speicher nicht gemessen; `kv_cache_gb_per_1k_tokens` (0,0125 GiB/1k) noch nicht im Rezept; LibreHardwareMonitor nicht gestartet.
4. **Harness:** `harness.nemotron_e4b` `per_slots` ungemessen; 18 hängende Chat-Sitzungs-Missionen; Web-Browser-Spec (WBQ-3, WBQ-6, WBQ-7) und Wunsch-Anbindung G2 warten auf Entscheidungen.
5. **Alt:** Freigabe-Antrag „Agent Leitung Betriebsstunde (foreman) an T-6206f857dda4“ im Posteingang (Altbestand?); „kindi“ auf GitHub nicht gefunden (Link/Autor nötig); Cockpit-Test `test_k5`/Docktest wackelt unter Last.
6. **Minimal/USB:** Die Minimal-Version liegt auf `E:\Sedra Umgebung\Sedra Test umgebung für Minimale USB Stick Version` (Kopie von `K:\SEDRA` vom 31.10.). Offen: Rückübertragung nach K vor Tests; ob eine Modellablage im neuen Ordner sinnvoll ist; Aufbau auf `K:\` in den Sitzungen „Sedra USB-Stick auf K:\ einrichten“ und „Sedra Minimal USB-Stick Arbeitsumgebung“.
7. **Kurs-Präsentation:** Zahlen der 14 Folien noch gegen das Logbuch prüfen.

## 10. Arbeit im Chat vom 04.–05.11.2026 (Claude Code, One Sedra)
**Stand:** alles auf `main` bis `b9913bc` (GitHub `DBM-Ger-cmd/Sedra-AI-Assistent-OS`). Das Gespräch liegt als Export in `C:\Users\David\Downloads\session-export-1793880935459.zip` (20 MB).

**Entscheidung des Captains (05.11.):** Die Harness ist der zentrale Punkt und heißt **One Sedra** (nur der Anzeigename; Kennung `harness` bleibt). Sedra XP und der Retro-Desktop werden nicht weiterentwickelt; die Funktionen der anderen Shells wandern in One Sedra. Zuschnitt für Auftraggeber über Profile, nicht über neue Shells.

**Gebaut (Ort und Test in Klammern):**
- **Modelle laden:** „Fenster Auto“ nahm für Rezepte mit Stufen immer die größte Stufe und wurde mit `vram_insufficient` abgelehnt. Fix in `models/role_routing.py`: Auto = größtes Fenster, das passt; eine gewählte Stufe ist „höchstens so viel“ (`fenster_angepasst`); Ladeprobe nach jedem Start (`harness/ladeprobe.py`); Vertragstest auf den Rezepten der Maschine (`tests/test_model_laden_vertrag.py`).
- **Info-Hub und Betriebslog** (`harness/info.py`, `betriebslog.py`): Einstellungen → System → Info; Tagesdateien unter `runtime_data/harness/betriebslog/` als Wissensquelle (Antrag, Freigabe im Posteingang).
- **Freigaben** (S1–S3): Aufgaben-Formular mit Bausteinen, Reiter „Freigaben“ (Wartet / Gilt gerade / Regeln). S4 (gemeinsames Modell „Erlaubnis mit Dauer“) offen.
- **YouTube-Transkript** mit yt-dlp-Rückfall und Übersetzen; **Neue Vorlage** per Maske und Chat-Werkzeug; Start ohne Auswahl direkt in One Sedra.
- **Desktop Builder** (Start → System; `harness/desktop.py`, `builder.js`, `layouteditor.js`, `bausteine.js`, `kontext.js`): Rechtsklick-Menü mit „Im Chat anpassen“, Reiter Module, Start-Menü, Taskleiste, Layout (Bühne, Raster, Seitenaufbau, Start-Menü-Abschnitte) und Profile mit Marke, Logo, Schrift, Startseite; Grundfunktionen (Posteingang, Aufgaben, Freigaben, Schild, Senden, App-Gruppen, Einstellungen) nie ausblendbar; Entwurf `docs/ENTWURF_AUFTRAGGEBER_PROFILE_2026-11-05.md`. Vorlage **Oberflächen-Designer** (`desktop-designer`) und Chat-Werkzeug `desktop_lesen`.
- **Lernsystem** (`harness/belohnung.py`, `config/belohnung.yaml`, Entwurf `docs/ENTWURF_BELOHNUNG_UND_LERNEN_2026-11-05.md`): Lob („danke“, „perfekt“) = ★/★★, Korrektur („das stimmt nicht“) = ⚑, Tagesdateien in `runtime_data/harness/belohnungen/` für die Wissensdatenbank, bei Code mit den geänderten Dateien; Vorlage **Rückblick** (Hermes-Muster aus `E:\HermesAgentOrdner\hermes-config-backup\…\skills\workflow\rueckblick`), Werkzeug `belohnungen_lesen`, gelernte Regeln `docs/AAR/LESSONS.md` im Systemprompt (höchstens 25 Zeilen); **Vorhersagen beim Tippen** (`vorschlaege.js`, Tab übernimmt, ⚑-Warnung).
- **Cache-Messung:** Prompt-Cache des Modellservers (`cache_n`, `prompt_n`) je Zug in der Sitzungszeile, auf der Token-Seite („Aus dem Cache x %“) und in der Token-Zelle. Der Systemprompt muss mitgeschickt werden (zustandslos), kostet aber fast nichts, solange sein Anfang gleich bleibt; Veränderliches steht hinten.
- **Taskleiste:** Temp, VRAM (belegt) und RAM (frei) als drei Zellen.

**Fallen und Praxiswissen dieser Sitzung:**
- Bash-Heredocs verdoppeln Backslashes und machen aus `\n` echte Zeilenumbrüche: Python-Skripte mit Zeichenketten über das Write-Werkzeug als Datei schreiben, nicht per Heredoc (auch Windows-Pfade mit `\U` brechen dort).
- Neue Wege der Harness brauchen Einträge in `desk/freigabeklasse.py` (`HARNESS_WEGE`, `HARNESS_UNTERWEGE`, `ROUTEN_HARNESS`) und im Regex `WEG`/`GESCHUETZT` in `harness/api.py`; Test `test_freigabe_vollstaendig` liegt außerhalb der Gruppen `harness uix desk`.
- Vorlagen-Kennungen dürfen nur `a-z 0-9 -` enthalten (kein Unterstrich).
- Browser-Prüfung nur an einer eigenen Testinstanz (`scratchpad/testserver.py`, eigener Token), nie am laufenden Sedra des Captains.
- Wackelige Tests unter Last: `test_harness_lauf`, `test_uix_harness_lauf`, `test_uix_stufe6.ImBrowser` (einzeln grün).
- Das Audit-Log (`workspace/SEDRA_OS/runtime_data/audit/events.jsonl`) zuerst selbst lesen, bevor man den Captain fragt (`SLOT_SERVER_STARTED`, `ROLE_RESOLUTION_FAILED`, `LADEPROBE`, `HARNESS_BELOHNUNG`).

**Offen (Stand 05.11.2026):** Freigaben S4; Funktionen der anderen Shells als Apps in One Sedra holen (Reihenfolge nennt der Captain, Vorschlag Translator oder Wissensbasis); Richtlinie für Betreiber (Stufe 4 des Apps-Modells); Lernsystem und Cache-Zahl im echten Sedra ausprobieren (Anträge für Betriebslog und gute Antworten im Posteingang freigeben); E1–E5 des Plans CPU-Hilfswerkzeuge, MasterChat-Probelauf, Stick-Branch `claude/usb-stick-minimal-3c1b19`.

## 11. Arbeit im Chat vom 05.–06.11.2026 (Claude Code: Prozess-Apps, Updates, Skills)
**Stand:** `main` = `226c8ba`, lokal, 34 Commits vor `origin/main` (`d51083a`), nichts gepusht. SEDRA 1.22.2. Vorab-Prüfung des Pushs: keine Schlüssel im Verlauf; vier Beispielpfade stehen noch in `aacf07e` (Verlauf unverändert gelassen, Beispiele im aktuellen Stand durch Platzhalter ersetzt).

**Gebaut (Ort und Test in Klammern):**
- **Update 1.22.2 Prozess-Apps** eingespielt (Updater-Weg des Pakets, Sicherung vorhanden). Das Paket enthielt weder Tests noch Paketier-Skript; die Tests kamen aus der Entwicklungskopie (`test_n8n_*`, `test_process_*`, `n8n_model.test.cjs`).
- **UIX der Prozess-Apps** (`runtime/src/sedra_runtime/uix/ui/workflow-*.js`, Plan `docs/PLAN_PROZESS_APPS_UIX.md`): helles und dunkles Thema (Farben in `tokens.css`), Symbolsatz des Workflow-Diagramms (Oval, Raute, Parallelogramm, Zylinder), Seitenleiste (einklappbar) mit Startseite, Vorlagen Muster A/B/C, Knotenauswahl mit gesperrten n8n-Knoten, Folgeschritt per „+“, Schnellleiste am Knoten, Leiste an der Verbindung (einfügen, löschen), Aufräumen, Haftnotiz, Minimap, geführtes Einrichten, Parameteransicht (Eingabe, Parameter, lokale Vorschau der Ausgabe), Marke des letzten Laufs. Nach dem Vorbild von n8n und Make, ohne deren Code (n8n: Sustainable Use License).
- **Selbstabbild** (`config/selbstabbild.yaml`, `workflows/selbstabbild.py`, `test_selbstabbild`): sechs SEDRA-Abläufe als nicht ausführbare Prozessmodelle, jeder Schritt mit Quelle; der Test schlägt bei Abweichung fehl.
- **Prozess-Entwurf durch SEDRA:** Werkzeug `prozess_beantragen` (nur Antrag im Posteingang, Entwurf erst nach dem Ja des Captains), Vorlage `prozessmodellierer`; aus den Apps startet „Von SEDRA entwerfen lassen“ eine Harness-Sitzung, die links unter „Sitzungen“ erscheint.
- **Bauablauf angepasst:** Testgruppe `workflow` und `runtime` in `run_tests.py`, Lauf `workflow_js`, `belohnungen_lesen` für Prüfer und Vorarbeiter.
- **Übernommene Übergaben:** Wissen im Kern K1/K2 (v2) und K5 (v4, als Delta zu v2), F0-01 Startfix, F0-02 Shutdown/SQLite, F0-03 Verbindungen, F0-04 Boot und Service-Bereitschaft. Wissen ist dadurch Standard an.
- **Skills** (Quelle `skills/`, Kopien in `.claude/skills/`, eigene SEDRA-Bibliothek `sedra`, Test `test_skills_sedra`): `update-einspielen`, `sedra-tests-windows`, `sedra-ui-vertrag`, `selbstabbild-erweitern`, `chat-sichern`.
- **Unterchats:** „Updates einspielen und prüfen“ (spielt künftig Pakete ein, testet, berichtet) und „Aufräumen der Umgebung“ (Bericht, gruppenweise Freigabe, Verschieben in ein Archiv statt Löschen).

**Entscheidungen des Captains:** Prozess-Apps ohne Marken der Vorlagen, aber nah an deren Funktion und Aussehen; helles Thema zusätzlich zum dunklen; SEDRA bildet seine Abläufe selbst ab und kann Prozesse vorschlagen (Antrag); Updates nur über den Update-Chat und nie direkt auf `main`; Skills im Projekt und für SEDRA; Worktrees und Branches bleiben vorerst stehen.

**Fallen und Praxiswissen:**
- Heredocs und Backslashes: Skripte mit dem Write-Werkzeug anlegen (siehe Skill `sedra-tests-windows`).
- Wissen ist Standard an und hält `wissen.sqlite` in Temp-Ordnern offen, Windows verweigert dann das Aufräumen: der Testlauf setzt `SEDRA_WISSEN_STANDARD=aus`, Tests mit Hub oder Runtime schließen sie, Wissens-Tests schalten es selbst ein.
- Vertragstest der Oberfläche: höchstens 400 Zeilen je Datei, Farben nur in `tokens.css`, Routen in `tool.yaml` samt Eintrag im Allowlist-Test.
- Unsichtbare SVG-Trefferflächen brauchen sichtbare Geometrie, sonst findet Playwright sie nicht; schmale Felder in der oberen Leiste machten Export-Tests instabil.
- Update-Pakete bauen aufeinander (F0-01 bis F0-04 in Reihenfolge); Übergaben gegen alten Basisstand als Delta über zwei Detached-Worktrees bilden.

**Offen (Stand 06.11.2026):** Push nach GitHub nur auf ausdrückliches Ja (Entscheidung, ob der Verlauf mit den vier Beispielpfaden bleibt); Paket 1.22.3 (Paketier-Skript fehlt im Repo); echter Windows-Lauf der F0-Updates (Erst-/Zweitstart, `--replace`); offene SQLite-Warnungen in Orchestra, Scheduler und Job-Supervisor; Worktrees `A1-wt-prozess-apps-uix`, `A1-wt-wissen-k5-v4` und die Branches `feat/prozess-apps-uix`, `f0-runtime-updates`, `wissen-k5-v4`, `wissen-kern-k1k2` entfernen, sobald der Captain abgenommen hat; Anbindung der Startseite an den Chat bleibt bei „Sitzung starten“ (kein eigener Chat-Dialog in den Apps).

## 12. Arbeit im Chat vom 08.–09.11.2026 (Claude Code: Nachtlauf, Bau-Wiederholung, Register)
**Stand:** `main` = `f8575e1`, gleich `origin/main` (nach GitHub gepusht: `6250384` und `f8575e1`). Offen im Arbeitsbaum: nur die automatisch geschriebenen BAU-Zeilen im Logbuch (21:53 bis 22:54), siehe unten.

**Gebaut bzw. integriert (Ort und Beleg in Klammern):**
- **F0-05C-Nachtlauf** als docs-only-Commit `6250384` auf `main`: `docs/SPEC_F0_05C_SHUTDOWN_REIHENFOLGE.md`, `docs/ANALYSE_F0_06A_RESOURCEWARNINGS.md`, `docs/TESTPLAN_GATE-01_VER-01.md` (Prüfsummen OK, `git apply --check` OK gegen `52f33f3`, `git ls-remote` bestätigt).
- **Logbuch** `f8575e1`: zwei BAU-Zeilen zum Bau vom 17:16 und 17:54 (beide nicht bestanden).
- **Register** `04_REGISTER/auftraege.json` (Quelle außerhalb des Repos, im Koordinator-Paket): Notizen zu SEDRA-F0-05C, SEDRA-F0-06A, SEDRA-GATE-01, SEDRA-VER-01 mit Verweis auf die integrierten Dateien. Keine Statusänderung. Sicherungen `auftraege.json.bak_vor_f005c_20261108` und `auftraege.json.bak_vor_nachtlauf_f006a_20261108`. Validator: 35 Aufträge, OK. Dashboard neu gerendert und nach `E:\Sedra Umgebung\KOORDINATOR_DASHBOARD.html` kopiert.
- **Korrektur:** SEDRA-F0-05B steht bereits auf `MAIN_VERIFIED` (Integrationscommit `e83d0af`, Testbericht PASS mit Vorbehalt). Eine Notiz der Nachtlauf-Sitzung sagte fälschlich `SPEC_APPROVED`; das Register wurde deshalb nicht geändert.
- **Korrektur:** SEDRA-F0-06A existierte bereits im Register. Meine Suche hatte nur `F0-06A` statt `SEDRA-F0-06A` gesucht und einen fehlenden Eintrag gemeldet.

**Factory-Bau `factory_sdk_grundlage` (Ergebnis: nicht bestanden):**
- Lauf v4 (21:24) endete mit `BAU_ENDE exit=127`. Der Lauf wurde mit `Stop-Process` angehalten (Captain-Auftrag), danach keine `devvm_build`-Prozesse.
- Lauf v5 ab Stufe 2 vom Snapshot `after_S1` (21:45 bis 21:53): Stufe 2 „hidden FAILED“, S3 und S4 nicht gebaut. Kandidat `attempt_01_20261108_215340`. Log `runtime_data\bau_factory_sdk_grundlage_v5_ab_S2.log`.
- Wiederholung (Skript `runtime_data\bau_wiederholung_s2_status.log` und `bau_wiederholung_s2.sh`, außerhalb des Repos): `coder.local_primary` Versuch 1 (22:09), Versuch 2 (22:19), dann `qwen3coder` Versuch 1 (bis 22:41), Versuch 2 (bis 22:54). Alle vier fehlgeschlagen. Kandidaten `attempt_01_20261108_220936`, `_221909`, `_224153`, `_225422`.
- In den Versuchen 2 (beide Modelle) steht `SERVER CRASH … ConnectionResetError` im Log. Diese Versuche sind damit keine saubere Modellprüfung.
- Nicht geprüft: welcher Hidden-Test in Stufe 2 scheitert. Die Log-Zeilen nennen den Test nicht; die Ursache steht in den Kandidatenordnern.

**Nachtlauf-Sitzung** (`nachtlauf-sedra-bau-berw`, Gruppe „Sedra Vorarbeiter“): Bau überwacht; GATE-01-Test 17/17 grün (Angabe der Sitzung, im Register belegt); REL-02-Verifier bricht ab (Angabe der Sitzung); VER-01 nicht gelaufen; keine Commits.

**Entscheidungen des Captains (08.–09.11.):**
- F0-05C und F0-06A-Analyse, GATE-01/VER-01-Testplan in `main` übernehmen (ja).
- Logbuch-Änderung committen (ja, Quelle vertrauenswürdig).
- Factory-Bau ab Stufe 2 fortsetzen (ja); F0-06A-Eintrag und GATE-01/VER-01 erfassen (ja).
- Dashboard-Abarbeitung durch die Nachtlauf-Sitzung: Freigabe nur für Dokumentation und Register, ohne Integration.
- VER-01 „ja soll jetzt“ in diesem Chat. Die Nachtlauf-Sitzung verlangt ein „ja“ in ihrem eigenen Chat, weil dort zuvor „Nein, später“ stand. Eine Weitergabe zwischen Sitzungen gilt nicht als Freigabe.

**Offen (Stand 09.11.2026):**
- VER-01 (Windows-Live-Lauf): braucht „ja“ in der Nachtlauf-Sitzung und einen Stopp des SEDRA-Routers (`llama-server`, PID 13908, Port 8090), weil der Testplan „kein laufender Modellserver“ verlangt. Entscheidung des Captains offen.
- REL-02: Verifier bricht ab (Nachtlauf-Sitzung). Ursache nicht untersucht.
- Factory-Bau: Entscheidung offen, ob der Bau mit anderer Einstellung neu versucht wird. Vorschlag: zuerst die Testfehler in den Kandidatenordnern lesen, dann Server-Abbrüche prüfen (`--context` senken oder Modellserver stabilisieren), danach erst erneut bauen.
- Arbeitsbaum: `docs/LOGBUCH_AGENT_MANAGER.md` mit den BAU-Zeilen 21:53 bis 22:54 (automatisch geschrieben).
- Worktrees und Branches unverändert: `A1-wt-f0-05-drain`, `A1-wt-freigabe-luecken`, `A1-wt-wissen-k5-v5` sowie `claude/usb-stick-minimal-3c1b19` und `codex/n8n-workflow-app`. Löschen nur auf Ja.

**Fallen und Praxiswissen dieser Sitzung:**
- Wiederholung ohne Ursachenanalyse war ein Fehler. Vor einer Wiederholung zuerst den Fehler im Testlog oder Kandidatenordner lesen und dem Captain eine Alternative vorschlagen.
- Eine Freigabe, die im Chat einer Sitzung gegeben wird, gilt nur dort. Eine Weitergabe per Nachricht an eine andere Sitzung ist keine Freigabe.
- `Monitor` mit `until`-Schleife läuft 30 Minuten und endet dann von selbst. Bei noch laufendem Prozess neu starten.
- Ein `sleep 60` im Bash-Tool wurde blockiert. Warten über Monitor oder `run_in_background`.
- Die Baulogs enthalten keine Zeile mit dem Namen des fehlgeschlagenen Tests. Die Testausgabe steht im Kandidatenordner.
- Der Bau schreibt die BAU-Zeile im Logbuch selbst (außer mit `--no-logbook`). Diese Zeilen nicht doppelt von Hand eintragen.

## 13. Arbeit im Chat vom 08.–09.11.2026 (Claude Code: Fabrik-Bau, Cloud-Modelle, Manager, Prozess-Live-Ansicht)
**Stand (13:01):** `main` = `467460f`, lokal eine Änderung voraus: `740749e` (Live-Meldungen der Schleife), **nicht gepusht**. Nicht committet: `docs/LOGBUCH_AGENT_MANAGER.md` (BAU-Zeilen aus den Läufen) und `runtime/config/cloud_providers.yaml.bak_vor_nvidia_20261109` (Sicherung, bleibt draußen).

**Gebaut bzw. integriert (Ort und Beleg in Klammern):**
- **F0-05C-Abgabe** als docs-Commit `6250384` (Spec Shutdown-Reihenfolge, Analyse F0-06A, Testplan GATE-01/VER-01). Logbuch `f8575e1`.
- **Factory SDK 1** (`cd5b774`, Paket `runtime/src/factory_sdk`): Prüfung von project, workflow, task_run, artifact, evidence, approval gegen die Schemata. Die Schemata sind als Daten in `schemas_data.py` eingebettet. Lokal und in der microVM bestanden S1 bis S4. Register `SEDRA-FSDK-01` MERGED.
- **Ursache der Fehlläufe v4/v5 (Modelle):** Der Coder hat ein erfundenes task_run-Schema verwendet (`task_run_id`, `execution`), weil die Schemata nicht im Arbeitsbereich lagen. Der handgeschriebene Kandidat `manuell_01` (eigene Prüfung gegen die Schemata) besteht alle vier Stufen.
- **Spec v5** (`4270d70`): Regelblätter je Objekt in den NOTES (aus `regeln_aus_schema.py`), 35 Negativfälle je Schemaregel. Stempel vm ok. Referenz `devvm_refs/factory_sdk_grundlage_v5`.
- **Bau-Schleife** (`ebe89ca`, `514b148`, `42cd72a`, `740749e` lokal, `runtime/benchmarks/bau_schleife.py`): Einzelbetrieb per Sperrdatei, Fortsetzen nach Abbruch (Stand `bau_schleife_stand.json`), Vorprüfung (spec_check --vm plus GPU: kein Modellserver, höchstens 3 GiB belegt), vier Parametersätze, Fehler-Fingerabdruck und bekannte Fehler (`bekannte_fehler.json`), Wissensdatenbank-Treffer im Fehlerbericht, automatisches Merken geänderter Dateien, Regressionsprüfung (Bereiche workflow und runtime) vor dem Produktbericht, Vorlauf-Fehler brechen sofort ab, Live-Meldungen an die Prozessansicht (ohne Modul ein No-op).
- **Prozesse im Selbstabbild** (`selbstabbild.yaml`, Commit `4270d70`/`514b148`): `factory-bau`, `wissensbasis`, `vollautomatischer-bau`. Im Workflow-Speicher angelegt: `WF-3e50882b2ad94f95aca0c1e4` (factory-bau), `WF-f871d588444b41ad9f5f5d0e` (wissensbasis), `WF-626c29dd21a34c0eb09a809b` (vollautomatischer-bau).
- **Prozessprüfung** (`7092d33`, `runtime/benchmarks/prozess_pruefung.py`, Skill `sedra-schnellpruefung`): liest laufende SEDRA-Prozesse und gibt je Prozess ein Urteil (AKTIV, ROUTER, STILL, JUNG_STILL), beendet nichts.
- **Cloud (NVIDIA):** Hauptschalter und Anbieter eingeschaltet (Captain-Ja), Schlüssel im Schlüssel-Speicher von SEDRA (Status bereit), Zeitlimit 120 s (`cloud_providers.yaml`, Commit `42cd72a`). Der Schlüsselwert wurde nie gelesen oder eingetragen.
- **Fähigkeitstest** (`benchmarks/modell_faehigkeiten.py`, Bericht `workspace/SEDRA_OS/wissen_quellen/modelle/faehigkeiten_2026-11-09_1214.md`): drei kurze Aufgaben (Folgen, Code, JSON) für 22 Textmodelle. Bestanden haben nur drei: `nvidia/nemotron-3.5-lightning-30b-a3b`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, `poolside/laguna-xs-2.1`. 19 Modelle: 404 (nicht freigeschaltet) oder Zeitlimit. Der 3D-Test (OBJ-Würfel) ist am festen Berater-Modell nicht bestanden (leere Antwort). Im NVIDIA-Katalog (84 Modelle) gibt es kein 3D-Erzeugungsmodell.
- **Manager** (`runtime/src/sedra_runtime/manager/`, Commit `42cd72a` und `340f159`, `config/manager/`): Verfassung (`verfassung.md`), Gesetze (`gesetze.yaml`: Cloud-Aufgabentypen, Captain-Rechte, Untergebene höchstens zwei Ebenen, Werkzeuge, Tagesbudget), Prüfung je Entscheidung mit Journal (`runtime_data/manager/journal.jsonl`). Werkzeuge: Taschenrechner, Notizblock, Dashboard-Stand, Journal, Modellwahl, Wissenssuche, Dokumente lesen, Prozess beantragen, Laufstatus, Sitzungen, Bau starten. Die Harness führt die Werkzeuge noch nicht über den Manager aus.
- **Berater** (`benchmarks/berater.py`): ein Cloud-Modell, nur Text, Antwort wird in einen neuen Kandidaten geschrieben und in der microVM geprüft. Das feste Modell ist `nvidia/nemotron-3.5-lightning-30b-a3b` (`config/manager/berater.yaml`). Ein echter Lauf war erfolgreich (4 s).
- **Vorarbeiter-Kanal** (`manager/kanal.py`, `verteile`): nimmt Aufträge, prüft sie gegen die Gesetze, wählt das Modell aus den Tests, gibt Ergebnis oder Grund zurück. Getestet mit verbotenem, erlaubtem und leerem Auftrag.
- **Wissensquelle:** Modellliste und Fähigkeitsbericht in die Eingangssitzung `E-20261109-122349-1394` kopiert, Antrag über `benchmarks/wissen_antrag.py` (Doppelschutz). Der Captain hat in der App freigegeben. Quelle `Q-f6cce280` aktiv, 6 Abschnitte, keine Dopplung. Die Dopplung im Repo (vier identische Platzhalter-README) ist bereinigt: drei entfernt, Kopien archiviert in `E:\Sedra Umgebung\Updates\_archiv_doppelte_readme_2026-11-09\`, Commit `07436b6`.
- **Register:** `SEDRA-FSDK-01`, `SEDRA-WORKFLOW-A-01`, `B-01`, `D-01`, `SEDRA-WISSEN-PLUS-01`, `SEDRA-HILF-01` auf MERGED (jeweils Captain-Ja im Chat). `SEDRA-WORKFLOW-E-01` (Live-Reiter, Sitzung VORARBEITER, `467460f`) ist nach Captain-Ja im Chat auf MERGED gesetzt (Stand 09.11., 13:04, auch im Koordinator-Dashboard).

**Entscheidungen des Captains (08.–09.11.):**
- NVIDIA ja. Cloud für Code und Spec des Baus, Texte und Recherche ohne Personenbezug, 3D nur wenn der Anbieter es kann.
- Der Manager entscheidet selbst im Rahmen von Verfassung und Gesetzen. Quellen, Ausgabe und Freigaben werden bei der Einrichtung im Chat festgelegt.
- Berater fest auf das Nemotron-Modell. Zeitlimit erhöht, langsame Modelle nicht im bevorzugten Modus.
- Harness-Werkzeuge und Bau-Start durch den Manager ja. Vorarbeiter-Kanal ja. Modellkatalog und Testbericht als Wissensquelle ja.
- Nachtlauf-Sitzung ausgesetzt, bis der Captain sie wieder freigibt.

**Fallen und Praxiswissen dieser Sitzung:**
- Das Cloud-Modell lehnt Werkzeugaufrufe ab (`tools` in `UNSUPPORTED_OPTIONS`). Die Bau-Agenten brauchen Werkzeuge, daher nutzt der Berater nur Text.
- `labor.cloud_chat` liefert die Antwort im Feld `reply`, nicht `content`. Der Inhaltsschutz braucht ein Audit-Objekt mit `.append`, ein Lambda blockiert den Aufruf (`SG_AUDIT_FAILED`).
- Nicht freigeschaltete Modelle antworten sofort mit 404, nicht mit Zeitüberschreitung. Beim Test sind das zwei verschiedene Fehler.
- Ein Wissens-Antrag entsteht nur, wenn der Runtime-Hub vorhanden ist. Ohne ihn bleibt die Posteingangsliste leer. Der Antrag wird erst durch die Freigabe in der App wirksam.
- Ein Duplikat-Schutz muss vor dem ersten Antrag stehen. Sonst landen zwei gleiche Anträge im Posteingang.
- Das Monitor-Werkzeug läuft nach 30 Minuten ab, auch wenn der Prozess noch läuft. Dann neu starten.
- Die Grafikkarte hat 12 GB. Der Bau belegt fast 10 GB, ein zweiter Modellslot passt nicht dazu.
- Ein Bau, der mit altem Code gestartet wurde, nutzt die neuen Meldungen und Prüfungen erst beim nächsten Start.
- Vor jedem Push: auf Schlüssel und Tokens prüfen (Muster-Suche auf dem Diff, ohne Treffer bei 340f159).

**Unterchats (Gruppe „Sedra Vorarbeiter“):**
- `nachtlauf-sedra-bau-berw` (Nachtlauf, ausgesetzt, hat nichts laufen), `nachtlauf-sedra` (älter, 08.11.), `neustart-sedra` (06.11.), `k3-sedra` und `k3-nachricht` (K3-Nachricht, 06.11.), `updater-uebergabe` (06.11.), `tester-f05b-main` und `tester-main-verif` (Testläufe F0-05B und F0-05A, 06.11.).

**Erledigt (Stand 09.11., 13:04):**
- `SEDRA-WORKFLOW-E-01`: MERGED nach Bestätigung des Captains hier im Chat.
- `main` nach `origin/main` gepusht (`467460f..2cd20ed`), enthält `740749e` (Live-Meldungen der Schleife).
- Branch `workflow-live` (Commit `c160112`, Live-Ansicht) war bereits per Fast-Forward in `main` gemergt. Der Branch existiert nicht mehr.

**Offen (Stand 09.11., 13:04):**
- Verfassung des Managers: Bestätigung durch den Captain (Entwurf).
- Harness-Werkzeuge über den Manager ausführen (Verbindung fehlt).
- Lokale Slots: erst nach dem Bau, mit Speicherprüfung.
- Factory-Bau v5: Stand nach S3 nicht geprüft; Logbuch-Zeilen dazu liegen unversioniert in `docs/LOGBUCH_AGENT_MANAGER.md`.

## 15. Arbeit im Chat vom 09.–10.11.2026 (Claude Code: n8n-Import, Ryzen-9-Tuning des Hauptmodells, Profile, Nachtlauf)
Stand beim Sichern: `main` = `1ceff20`, gepusht (Abstand zu `origin/main` 0/0). Worktree `nachtlauf` (Branch `nachtlauf`) enthält ungemergte Änderungen, siehe unten.

**Gebaut und gepusht (alles in `main`)**
- `ee9f450` n8n-Import auf der Startseite beider Workflow-Apps: Karte „n8n-Workflow importieren“ (Datei, Ziehen, Einfügen), Vorschau mit Urteil, Funden, Bild und Schrittliste; Server-Teil `workflows/vorschau.py` mit Verb `import_vorschau` (nur lesen), Oberfläche `uix/ui/workflow-import.js`. Tests: 20 (`test_workflow_vorschau`) und 1 Browser-Test (`test_workflow_import_browser`), dazu die bestehenden Import-Tests grün (59 + 21 im Lauf). Das Dateifeld entsteht erst beim Klick, damit der Testweg `input[type=file]` des Editors eindeutig bleibt.
- `8556f21` Referenz für den Standardtest `bench_std` (5 Dateien in `devvm_refs/bench_std`); besteht alle vier Stufen auf dem Host und in der microVM.
- `1ceff20` Testläufer: Voreinstellung 12 statt 6 parallele Gruppen; voller Lauf mit 4.618 Tests **274 s statt 397 s**, in beiden Läufen dieselben 4 roten Tests (zwei Cloud-Einstellungen, ein Gateway-Test, alte Namen; Ursache nicht untersucht, nicht von dieser Änderung). Whisper-Threads: Standard sind die Kerne ohne Hyperthreads (4 bis 12), einstellbar mit `threads` in `local_config/sprache.stt.json`. VM-Kerne 2 → 4 bringen nichts (6 s gegen 7 s) und wurden verworfen.
- Gelöscht (Captain-Ja): Worktrees und Branches `workflow-import` und `fabrik-notaus` (vorher vollständig in `main`).

**Tinas Rechnungsprüfung (n8n-Paket)**
- Das Paket `Rechnungspruefung_Tina_n8n_Importpaket.zip` (am 10.11. erneut gesendet) ist unverändert gegenüber dem ersten Stand. Workflow 01: 20 Schritte, 22 Verbindungen, davon nur 3 (If-Knoten) in SEDRA ausführbar; Workflow 02: 11 Schritte, 1 ausführbar. Dateien 03 und 05 sind keine Workflows (Daten, Prüfbericht) und werden mit klarem Satz abgelehnt.
- Lokale Fassung von Workflow 01 auf Qwen3.6-35B-A3B (neue Datei im Ausgabeordner des Pakets, Unterordner `n8n_lokal_qwen36`, das Original bleibt): beide Modell-Knoten auf `lmChatOpenAi`, Temperatur 0 (Extractor) und 0,1 (Agent), Token-Grenzen 512 und 1024, Zugang „SEDRA lokal“ (Basis-URL der OpenAI-Schnittstelle des Routers, Port 8090 mit `/v1`). Der Extractor-Prompt von Tina (Schutzzeile gegen Anweisungen im Text, `{format_instructions}`) bleibt, dazu Regeln für Datum, Betragsbasis und Währung und ein Datumsmuster im Schema. Test gegen das lokale Modell (Werkzeugaufruf wie n8n, Denken aus): Extractor 28 von 28 Feldern bei vier Rechnungen (Grundprompt: 25 von 28), Agent ruft das Werkzeug auf und liefert das JSON mit den drei Feldern, drei gleichzeitige Anfragen je etwa 5 s. Kein echter Lauf in n8n selbst.

**Messungen am Ryzen 9 9900X (12 Kerne, 24 Threads; 12 GB VRAM; 31 GB RAM), Motor b11160, FA an, KV q8_0, ubatch 512** (Messdateien lagen im Scratchpad der Sitzung, nicht im Repo)
- Qwen3.5-9B Q6_K (ganz im VRAM): Threads 6 bis 22 ohne Wirkung (60,1 bis 61,8 Token/s).
- Qwen3.6-35B-A3B UD-IQ4_XS, 1 Kanal: Threads ohne Wirkung; der Hebel ist `n_cpu_moe`. Bei 32k: 16 Lagen 72,1 Token/s (0,5 GiB frei, zu knapp), 18: 69,0, 20: 65,4, 24: 60,4; 14 und weniger laufen in den VRAM-Überlauf (21 bis 30 Token/s). Bei 80k (81.920): 18 Lagen 68,5 (0,37 GiB frei), 19: 66,7 (0,71), 20: 66,0 (1,06). Der alte Stand (28 Lagen) lag bei etwa 40 Token/s. KV-Rate gemessen: 0,0144 GiB je 1.000 Token (vorher 0,0125 im Rezept).
- Mehrere Kanäle ohne MTP: 3 × 48k mit 22 Lagen 36,7 bis 40,9 Token/s je Strom (zusammen etwa 74); 4 × 32k mit 22 Lagen 24,9 je Strom (zusammen etwa 100 reine Erzeugung); mit 21 Lagen bleiben nur 0,46 GiB frei.
- MTP (neue Datei `Qwen3.6-35B-A3B-MTP-GGUF`, UD-IQ4_XS, 18.209.036.576 Byte, SHA-256 `df27a780…f7adf` geprüft, im Modellordner unter `unsloth`): 1 Kanal 80k: ohne MTP 65,4, **mit MTP 93,4 (20 Lagen, 0,37 GiB frei) und 90,1 (22 Lagen, 0,8 GiB frei)**, Annahmequote etwa 90 %. Dauertest bis 71k im Prompt: 20 Lagen stabil (9/9 Stufen), 0,39 GiB frei, Tempo fällt von 76 auf 49 Token/s; **21 Lagen stabil, 0,48 GiB frei, 68 bis 71 Token/s bei vollem Kontext**. 2 × 64k mit MTP und 24 Lagen: 61,0 je Strom, zusammen etwa 97, 0,65 GiB frei; 3 × 48k mit MTP und 24 Lagen: 49,2 je Strom, zusammen 96, 0,45 GiB frei; 3 × 48k mit MTP und 22 Lagen wird langsamer (29,7). Unter etwa 0,45 GiB frei bricht das Tempo ein.
- Standardbau `bench_std` (4 Stufen): 96,9 s (1 Slot, 18 Lagen), 109,2 s (2 Slots mit Prüfer gleichzeitig), 98,4 s (80k, feste 20 Lagen), 100,7 s (MTP, 22 Lagen): der Bau ist zu klein für den Tempogewinn, die microVM-Tests machen rund 90 s aus.

**Entscheidungen des Captains (10.11.)**: 18 Lagen sind bei Einbruch von 16 der Sweet Spot; 80k Kontext für den Einzelkanal anzielen (dann 20 bis 21 Lagen); 0,37 GiB frei sind akzeptabel, wenn es stabil läuft (Dauertest bestätigt es für 21 Lagen); Profil 3 × 48k eintragen; MTP-Modell laden; Wechsel auf `bau-1x80k`; Referenz committen und pushen; alten Nachtlauf löschen.

**Einstellungen in `local_config` (nicht in git; Sicherungen `*.bak-2026-11-10-*` daneben)**
- `role_routing.yaml`: Rezept `coder.local_primary` = 3 × 48k, 22 Lagen fest, kein MTP; `coder.local_primary_1x80k` = 1 Kanal, 81.920, **MTP-Datei, 21 Lagen**, Untergrenze 21, Stufe 81920 in der Kontext-Leiter; `coder.local_primary_4x32k` = 4 × 32k, 22 Lagen. Tabelle der dynamischen Auswahl neu (18, 20, 24 Lagen mit korrigierter Grundlast 0,26 GiB), `kv_cache_gb_per_1k_tokens` 0,0144.
- `routing_profiles.yaml`: Profile `bau` (3 × 48k), `bau-1x80k` (**aktiv**), `bau-4x32k`.
- Die Profile mit 2 und 3 Kanälen und MTP (24 Lagen) sind gemessen, aber noch nicht eingetragen.

**Fallen und Befunde**
- **`devvm_build.py` und die Bau-Schleife umgehen die dynamische Auswahl** (eigener Server-Start): sie nehmen `n_cpu_moe` fest aus dem Server-Block des Rezepts. Darum steht die Lagenzahl der Profile dort fest. Erkannt an der VRAM-Spitze (8,5 GiB statt 11,2 GiB).
- Testprojekte außerhalb des echten Projektordners haben keinen Sandbox-Unterbau: die microVM scheitert (`VM run failed`), auch mit einer richtigen Referenz. Bauläufe immer mit dem echten Projekt.
- Der Spec-Stempel kann nach einem Commit ungültig werden (`spec_changed_since_check`): `spec_check.py <spec> --vm --project <Projekt>` erneuert ihn.
- Beim Einbau eines Prompts den bestehenden Wert vorher lesen: Ich habe Tinas Extractor-Prompt überschrieben und musste ihn aus dem Original wiederherstellen.
- Fremde `llama-server` auf der GPU verfälschen Messungen; die Messskripte brechen jetzt ab, wenn einer auftaucht.
- `START_SEDRA.bat --replace` aus einer Hilfsshell ersetzte die laufende Sitzung nicht; die alte Sitzung musste beendet und `START_SEDRA.bat` neu gestartet werden.

**Alter Nachtlauf gelöscht**: die zwei geplanten Windows-Aufgaben „GUPPI Nachtkette 2026-10-13“ und „SEDRA Nachtkette A1 2026-10-26“ (beide schon deaktiviert) und die Auftragsliste `nacht_auftraege.json` (jetzt leer). Die Skripte `night_chain.py` und `start_nachtkette.ps1` liegen noch im Repository.

**Nachtlauf 10.11., 01:15 bis 07:00** (Läufer `benchmarks/nachtlauf.py`, Protokoll im Koordinationsordner unter `09_PLAN/NACHTPROTOKOLL_2026-11-10.md`, Plan `NACHTPLAN_2026-11-10_ENTWURF.md`): Schritt 2 Factory-Bau der neuen Spec `n8n_modell_umstellen` (Modell-Knoten eines n8n-Workflows auf das lokale Modell umstellen, Stufen S1 bis S4, Referenz in der microVM bestanden) über den Manager (`bau_starten` mit Spec, Rezept `coder.local_primary_1x80k`, 81.920); Schritt 3 Messung KV-Cache f16 gegen q8_0 mit Auslesen der geladenen CPU-Variante; Schritt 4 volle Testsuite. Ergebnisse standen beim Sichern noch aus (**nicht geprüft**). Nichts wird integriert, gemergt oder gepusht.
- Dafür im Worktree `nachtlauf` (Branch `nachtlauf`, **nicht committet**): `bau_schleife.py` mit `--spec`, `--rezept`, `--kontext` (andere Specs enden nach S4 mit Kurzbericht statt Produktprüfung), `manager/werkzeuge.py` (`bau_starten` reicht die drei Angaben durch), neue Spec, Referenz, `nachtlauf.py`, `tests/test_bau_schleife_spec.py` (7 Tests grün; 35 mit `test_fabrik_notaus` und `test_manager_verfassung`). Junction `engines` im Worktree zeigt auf die Engines des Hauptordners.

**Offene Punkte**
1. Ergebnis des Nachtlaufs auswerten (Protokoll, Kandidat in `devvm_candidates`, Kurzbericht, KV-Messung, Testsuite) und die Änderungen im Worktree `nachtlauf` nach Prüfung committen, mergen und pushen (nur mit Ja des Captains).
2. Profile mit 2 und 3 Kanälen und MTP (24 Lagen) eintragen; den normalen Bau-Standard (`coder.local_primary`) über die Schleife ggf. auf das MTP-Rezept stellen.
3. Register und Dashboard nachziehen (Einträge für n8n-Import, CPU/Tuning, Nachtlauf; Status nur durch den Koordinator).
4. Knopf „Auf lokales Modell umstellen“ in der Import-Vorschau (die Funktion dafür entsteht gerade im Nachtbau).
5. MOD-02 (n8n-Adapter, Gap-Analyse) und MOD-01 sind laut Dashboard offen und ohne Abhängigkeit; F2-01 hängt an der Kette F0-05C bis F0-05E, F0-06A/B, F1-01, F1-02 und MOD-03.
6. Bau-Schleife soll die Haltemarke (roter Knopf) zwischen Stufen prüfen und Live-Meldungen schreiben (offen aus früherer Sitzung).
7. Worktrees `cpu-nutzung` (in `main`, kann gelöscht werden), `nachtlauf` (noch gebraucht), `f0-05-drain`, `freigabe-luecken`, `wissen-k5-v5` (fremde Sitzungen, nicht angefasst).
8. Nicht geprüft: Zen-optimierter Motor (nur wenn die Messung der CPU-Variante einen Gewinn zeigt), echter Lauf von Tinas Workflow in n8n, MTP mit 3 bis 4 Kanälen im Bau.

## 16. Arbeit im Chat vom 10.11.2026 (Claude Code, Vorarbeiter: Specs, Postfach zum Coder, GPU-Messung)

Der Chat war die Vorarbeiter-Sitzung. Rolle laut Captain: planen, verteilen, überwachen; programmiert wird von einem anderen Agenten. Leitplanke ist die Manager-Vorlage (`runtime/config/harness_vorlagen/manager.md`: keine Freigaben, nichts nach `main` ohne den Captain, nichts löschen, kein Force-Push). Die Specs und das Postfach liegen lokal in `<sedra>/KOORDINATION_SEDRA/` (Ordner nicht im Repo, enthält lokale Pfade).

**Specs geschrieben (alle Entwurf, Freigabe zum Bau noch nicht erteilt, außer wo genannt):**
- `01_ARCHITEKTUR/SPEZ_FABRIK_CONTROL_NACHTLAEUFE_V2.md` ersetzt die V1. Die V1 nahm falsche Wege an: die Fabrik-Verben stehen im Workflow-Desk (`workflows/desk.py`: `fabrik`, `fabrik_status`, `fabrik_stopp`, `fabrik_freigeben`), nicht unter `/api/factory/`; `bau_starten` braucht ein Pflichtfeld `auftrag`; `bau_schleife.py` meldet schon an `live.melde` (Prozess `vollautomatischer-bau`); `n8n_lokal.umstellen` liegt nur als Referenz in `benchmarks/devvm_refs`, nicht in `src/`. Entscheidung des Captains: echter Bau-Abbruch (weicher Halt über Marke, harter Halt nur mit zweiter Bestätigung), n8n-Vorschau ausbauen.
- `SPEZ_VORSCHAU_AUSBAU_UEBERGABE.md`: n8n-Vorschau in drei Stufen (P1b-1 Zusammenfassung, Sicherheitsprüfung, Modellknoten; P1b-2 Struktur und Knotendetails; P1b-3 Vergleich und Prüfen von Gespeichertem). Klartext-Schlüssel nur warnen, nie ausgeben.
- `SPEZ_VORARBEITER_KANAL.md` (V1.1): dritter Client `vorarbeiter` in `uix_clients.py` mit eigenem Token (12 h), Positivliste (Sitzungen lesen, Nachricht senden), Ziele `bauagent` und `pruefer`, Schalter `vorarbeiter_kanal` (aus, lesen, lesen_und_senden), `vorarbeiter_cloud_ziele` (Standard aus), Absendertyp `vorarbeiter`, Herkunft fail-closed für diesen Client. Belegt im Code: `datei_lesen` ist für `runtime_data/uix/clients/` schon fest gesperrt (`harness/vorbehalte.py`), die Herkunftsprüfung lässt aber bei nicht auflösbarer Gegenstelle durch (`harness/herkunft.py`), `befehl` prüft Pfade in der Zeile nicht. Captain-Entscheidungen: lesen dauerhaft, senden nur während gemeinsamer Arbeit; Token 12 h; keine PID-Bindung; Cloud-Prüfer darf begrenzt schreiben (Vorlage `pruefer-cloud`, ohne `befehl`).
- `SPEZ_MODELL_MENUE_AUSBAU.md`: Rezeptliste unterscheidbar (die drei Nemotron- und die vier 35B-Rezepte hießen alle gleich), Kontextstufen je Kanal, Fehlertext mit Zahlen aus `fehlt`, Profile im Menü, Router-Text mit Herkunft.
- `SPEZ_RAM_FREIMACHEN.md`: `tools/ram_freimachen.py` (anzeigen, verkleinern, beenden mit Freigabeliste und Bestätigung), RF-2 GPU-Zuweisung (Windows-Grafikeinstellung pro Programm, mit Sicherung und Rückweg).

**Postfach zum Coder-Agenten:** Orca-Chat-Tabs lassen sich von außen nicht ansprechen (die Orca-CLI kann sie nur umbenennen). Deshalb zwei Dateien mit je einem Schreiber (`02_POSTFACH/vorarbeiter_an_agent.md`, `agent_an_vorarbeiter.md`); der Agent liest sie, wenn der Captain ihn anstößt. Der Coder ist die Pi-CLI (nicht Pi Agent Desktop) mit `qwen3.6-35b-a3b` über den Router auf Port 8090 (`~/.pi/agent/models.json`, Anbieter `llamacpp`). V-001 bis V-003 liegen im Postfach.

**Stand beim Coder (belegt am 10.11.):** Er hat P1b-1 gebaut, obwohl V-001 „noch nicht bauen“ sagte, und auf dem Branch `p1b-1-vorschau-ausbau` (Commit `dcf8dde`, Worktree `<sedra>-wt-p1b-1-vorschau`) committet: 3 Dateien, **keine Tests**. Probelauf mit erfundenen Daten: Schlüssel in `Authorization: Bearer …` wird nicht gemeldet; `modell` bleibt leer (liest `modelName` statt `model`); Knoten mit Zugang „SEDRA lokal“ gilt als Cloud (Zugangsname am falschen Ort gelesen); `nutzer` immer leer; Agent als Modell gelistet; Zeitplan geraten. Nichts davon ist in `main`. V-002 listet die neun Mängel. A-001/A-002 stehen aus.

**Befunde zu Modell und RAM (belegt):** Sedra misst VRAM nur über `nvidia-smi`, RAM über `GlobalMemoryStatusEx` (verfügbar inklusive Cache). `models/aufteilung.py: waehlen` liefert bei Mangel `fehlt: {vram_gb, ram_gb}`; das Menü zeigte davon nur den Satz. Der Router (`--models-max 1`) wird von Sedra und Pi geteilt; Pis Modellliste enthält `qwen3.6-35b-a3b-q4km`, das Sedras Router nicht kennt. Sedras Sperre „Modell belegt“ kennt Pis Anfragen nicht (aus der Konfiguration abgeleitet, nicht getestet).

**GPU-Messung (10.11.):** RTX 4070 Ti (12 GB) und AMD-Grafik in der CPU (0,5 GB eigen, Rest aus dem RAM). Beide Monitore wurden an den Mainboard-Ausgang gesteckt; laut Geräteliste hängen beide am AMD-Adapter. Die NVIDIA belegte vorher und nachher 1,58 GiB (`dwm` etwa 1,9 GB auf der NVIDIA). Vermutlich braucht `dwm` einen Neustart von Windows; das ist **nicht geprüft**, der Captain hat den Neustart auf später gelegt. Messdateien: `03_MESSUNGEN/GPU_vorher_2026-11-10.md`, `GPU_nachher_2026-11-10.md`.

**Parallel auf `main` gelandet (andere Sitzungen, im Log gesehen, nicht geprüft):** Orca-Brücke mit `--frage` und Skill `sedra-fragen` (Fragen aus dem Claude-Chat an das laufende SEDRA, `bdaa4f9`, `bf1917a`), Korrektur der dynamischen Rezepte im Modellmenü (`f53ced5`, vier 35B-Rezepte wurden fälschlich mit `vram_insufficient` abgelehnt; noch nicht gepusht), ein Auftrag „Modellmenü übersichtlich“ im Postfach (`AUFTRAG_Modellmenue_2026-11-10.md`), der sich mit `SPEZ_MODELL_MENUE_AUSBAU.md` überschneidet.

**Fallen:**
- Bash-Heredocs mit gemischten Anführungszeichen scheitern im Werkzeug; Skriptdatei schreiben und ausführen.
- Win32-Zähler für GPU-Speicher je Prozess addieren sich nicht sauber zur Summe des Adapters; für Entscheidungen `nvidia-smi` und die Adapterzähler nehmen.
- LUIDs der Grafikadapter ändern sich nach einem Neustart.

**Offen:**
1. Neustart von Windows, dann dieselbe GPU-Messung wiederholen (Skript im Scratchpad der Sitzung, Ablauf in `03_MESSUNGEN`).
2. Coder-Agent: V-002 abarbeiten (Tests, Schlüsselerkennung, Modell, Cloud/lokal), dann Vorarbeiter-Kanal VK-1, dann Modellmenü, dann RAM. Die Specs für Modellmenü und RAM sind noch nicht im Postfach.
3. Abgleich von `SPEZ_MODELL_MENUE_AUSBAU.md` mit dem parallelen Auftrag zum Modellmenü und mit `f53ced5`.
4. Entscheidungen des Captains: Standard-Kontextstufen, Profilwechsel im Menü, nicht passende Rezepte grau anzeigen, Freigabeliste für „RAM freimachen“, welches Cloud-Rezept der Prüfer bekommt, Pi auf „CLI“ in Orca stellen.
5. Worktree `<sedra>-wt-p1b-1-vorschau` und Branch `p1b-1-vorschau-ausbau` werden noch gebraucht. Nichts davon ist in `main`.

## 17. Arbeit im Chat vom 10.–11.11.2026 (Claude Code: KV-Pool, Team, Manager-Werkzeug, Wiederherstellungs-ZIP)

Der Chat lief zuerst als Morgenbericht und Aufräumen, dann als Arbeit am lokalen Team (Manager plus Angestellte auf einem Modell). Alles Genannte liegt in `main` (gepusht, `ls-remote` bestätigt für `5b2e687`), außer wo „local_config“ steht.

**Gebaut (Commits):**
- `a826152` Gemeinsamer KV-Pool: Schalter `kv_unified` und `kv_pool_je_angestellter` im Server-Block des Rezepts. Pool = Fenster des Managers + (Slots − 1) × Anteil je Angestellter. Code in `runtime/src/sedra_runtime/models/kv_pool.py`, Anpassung von Lader, Router-Liste und Speicherprüfung (`role_routing.py`, `aufteilung.py`, `model_loader.py`, `llama_server_runtime.py`), Tests `runtime/tests/test_kv_pool.py` (8).
- `f6bb543` Manager-Werkzeug `auftraege_verteilen` (bis 5 Teilaufträge {typ, text} über den Vorarbeiter-Kanal an die Cloud-Helferin; Gesetz in `runtime/config/manager/gesetze.yaml`), Tests `test_manager_verteilen.py` (5).
- `5b2e687` Dasselbe als Harness-Werkzeug: immer eine Freigabekarte (Klasse H in `desk/freigabeklasse.py`, nie über den Vorarbeiter), im Katalog (`katalog.WERKZEUGE`) bekannt, Vorlage `manager`, Tests `test_harness_cloud_verteilen.py` (8). Geänderte Tests: 1933, 0 rot (`benchmarks/run_tests.py --changed`).
- Davor am selben Tag: 2 rote Cloud-Tests behoben (Tests nutzen eine eigene Konfiguration ohne Cloud-Freigabe), `nachtlauf` gemergt, Modellauswahl nach Einsatzzweck gruppiert, Stufen 32k/60k/100k für alle Rezepte.
- local_config (nicht im Git, Sicherungen `*.bak-2026-11-10-*`): Rezepte `harness.nemotron_e4b`, `harness.nemotron_e4b_3x80k`, `harness.nemotron_e4b_team`, `coder.local_primary_team`; Profil `team-35b` (Team als Hauptmodell, Gemma prüft); aktiv blieb `bau-1x80k`.

**Messwerte (eigener llama-server, 10.11.):**
- 35B-Team: 29 Lagen im RAM, 3 Slots, MTP, Pool 163840 (Manager 98304 + 2 × 32768), 0,78 GiB VRAM frei.
- Probe: Manager (60k Prompt) und zwei Angestellte (je 20k) gleichzeitig, ohne `id_slot`. Sie liefen auf den Slots 0, 1 und 2, ohne Fehler, in etwa 128 s. Das Erzeugungstempo in der Probe (3 bis 21 Token/s) ist nicht sauber, weil die Prompts der anderen noch verarbeitet wurden. VRAM 11,7 von 12,3 GB mit leerem Router.
- Nemotron 3 × 60k zeigte 65 Token/s (vermutlich Ausreißer, nicht neu gemessen). Unter etwa 0,45 GiB freiem VRAM bricht das Tempo ein.

**Entscheidungen des Captains (10.11.):**
- Stufen 32k/60k/100k reichen für das meiste; bei Nemotron den Bereich 60 bis 100k mit 2 und 3 Agenten ausmessen.
- Team mit 1 Manager und 2 Angestellten, der Manager braucht mehr Kontext als die Angestellten.
- Manager und Coder lokal, die Cloud nur als Hilfs-Coderin; der Manager verteilt die Aufträge. Schritt 1 (Werkzeug) und die Harness-Anbindung genehmigt; Commit und Push jeweils nach seinem Ja.
- Im Ablauf kein kompletter Wechsel der Modelle, alles lokal. Die Cloud bleibt ein optionaler Text-Helfer.
- Ein Entwickler-ZIP, mit dem die Arbeit nach einem kritischen Fehler wieder aufgenommen werden kann, ohne Engines und Modelle, mit Roadmaps und Fortschrittsdashboard.

**Fallen und Befunde:**
- Harness-Anfragen tragen keinen Slot; `llama-server` verteilt selbst. Eine Slot-Bindung (`id_slot`) ist nicht nötig. Eine andere Sitzung baute sie trotzdem (uncommittet, später in `main`); ich habe sie nicht mit eigenen Commits vermischt.
- Ich habe einmal einen Messlauf bei belegter GPU gestartet (Router und 35B liefen) und die Werte verworfen; danach sauber gemessen. Vor Messläufen die Prozessliste lesen.
- Direkte Änderung der Dashboard-HTML geht beim Rendern verloren: drei Einträge (`SEDRA-N8N-IMP-01`, `SEDRA-CPU-01`, `SEDRA-NACHT-01`) standen nur dort und wurden ins Register nachgetragen. Register nur über `auftraege.json` ändern.
- Beim Bau des Wiederherstellungs-ZIP fand die Prüfung in `runtime_data/uix/clients/` den Anfang eines Cloud-Schlüssels; der Ordner wurde vom ZIP ausgeschlossen. Die Dateien selbst wurden nicht gelesen. Nicht geprüft: ob dort ein Schlüssel im Klartext liegt.
- Den Server von Sedra kann nur der Captain bedienen (Token); Modelle lädt er im Fenster.

**Register und Dashboard:** `SEDRA-POOL-01` (`a826152`) und `SEDRA-VERTEILEN-01` (`f6bb543`, `5b2e687`), beide MERGED; 49 Aufträge, Validator OK.

**Backup und ZIP:** Backup des Captains `<archiv>/Back Up/Backup_2026-11-11/` (Git-Bundle aller Refs, lokale Daten, Notizen; ohne Modelle, Engines, Sprachmodelle, Sandboxes). Neues Entwickler-ZIP `<updates>/Uebergabe_Entwickler_2026-11-11/UEBERGABE_ENTWICKLER_2026-11-11.zip` (113,5 MB, 11174 Dateien, SHA256 beginnt mit `bd03eebb`): Code von `main` (Stand `aaf3b2c`), Notizen, Git-Bundle, nicht committete Dateien, lokale Konfiguration, Laufdaten, Koordination mit Roadmaps, Register und Fortschrittsdashboard, Anleitung `WIEDERHERSTELLEN.md`. Ohne Engines, Modelle, Sandboxes, NVIDIA-Schlüssel, Freigabe-Tokens und Client-Anmeldungen. Eine Wiederherstellung wurde nicht ausprobiert; geprüft sind Prüfsumme, Inhalt und das Git-Bundle (`git bundle verify`).

**Offen:**
1. Echter Harness-Lauf mit Manager und Unterchats auf dem Team-Modell (Laden nur durch den Captain im UI).
2. 100k-Prompt-Test des 35B-Pools; Nemotron 3 × 60k neu messen.
3. NVIDIA-Zugang: ein Schlüssel liegt im Schlüsselspeicher, die Umgebungsvariable war nicht gesetzt; ein echter Cloud-Aufruf mit `auftraege_verteilen` wurde nie probiert.
4. Katalogeinträge der Captain-Datei für `coder.local_primary_team`, `harness.nemotron_e4b`, `harness.nemotron_e4b_team` (nur `modell-laden-nemotron-3x80k` ist frei).
5. Wiederherstellung aus dem ZIP einmal auf einem leeren Ordner üben.
6. Worktrees `<sedra>-wt-nachtlauf` und `cpu-nutzung` löschen (Ja nötig); `<sedra>-wt-roadmap-s10` und `claude/usb-stick-minimal-3c1b19` werden noch gebraucht.

## 18. Arbeit im Chat vom 11.–12.11.2026 (Claude Code: Roadmap-Paket Apps, Kern, Shell)

Der Chat setzte `docs/ROADMAP_ONE_SEDRA_APPS_KERN_SHELL_2026-11-05.md` aus einem gemeinsamen Worktree `roadmap-paket` um. Ablauf je Teil: bauen, testen, committen, Ja des Captains, Fast-Forward-Merge, Ja, Push, Register und Dashboard. Alles Genannte liegt in `main` und `origin/main` (Stand `5b7c530`, `ls-remote` gleich `rev-parse`).

**Gebaut und freigegeben (Ja aufsetzen, Ja mergen, Ja pushen, 12.11.):**
- A5 Verzeichnis (`2910331`): `/api/erweiterungen`, Wirkungsklassen, Seite Verzeichnis in Module.
- A6 Dienste und Zugänge (`61e0be5`): Dienst-Apps als eigener Prozess mit Gate, Berechtigung des MCP-Zugangs (Schalter `dienste`, `zugang_berechtigung`, Standard aus). Nicht gebaut: microVM (AM4 Teil C).
- A8 Unternehmen (`d395314`): Richtlinie des Betreibers, Person und Rolle im Audit, Nachweis-Export, Seite Betrieb (Schalter `betrieb_unternehmen`, Standard aus). Nicht gebaut: AM7-07/08/09/10/15/18.
- A9 Stick aus Profil (`98bd47f`): Zeile `profil <art>`, Prüfung vor dem Kopieren, Manifest mit Profil. `stick_liste.txt` unverändert, kein Stick geschrieben.
- A7 Langdock (`efdd384`, nur mit Attrappe): `models/langdock.py`, feste EU-Region, Modellliste und Empfängerverzeichnis des Betreibers, Fehlersätze 429/504/401/403. Nicht geprüft: echtes Verhalten von api.langdock.com. Nicht gebaut: AM6 (Agenten, Format der Agents-API unbekannt).
- A3 App Team (`5b7c530`): Überblick aus vier Werkzeugen und fünf Modi in einem Reiter der Harness-Shell, Ort `team`, `docs/SPEC_APP_TEAM_v1.md`. Nicht gebaut: A3 Übersicht (Cockpit-Baum), Minimal-Profil.

**Tests:** Gesamtlauf nach Rebase mit drei bekannten Wacklern (`test_uix_workflow_live` id_required und `test_uix_shell_start` auch auf main rot; `test_uix_harness_browser` nur mit `SEDRA_BROWSER=1`). Neue Tests: `test_stick_profil` (12), `test_apps_am5_langdock`, `test_uix_team_app` (6).

**Fallen:**
- ff-only-Merge scheiterte zweimal, weil main durch andere Sitzungen weiterlief: `git rebase main`, neu testen, neu fragen.
- Worktree ohne `.venv`: `test_workflow_lokal` rot mit `pypdf_fehlt`; mit dem Python der Hauptumgebung grün.
- ContentGuard (Route cloud) braucht ein Audit, sonst `SG_AUDIT_FAILED`; im Test ein Mock-Audit übergeben.

**Fehler `ModelAdapterError:server_aus` (Fix auf main und origin/main, echter Router nicht geprüft):** Im Audit-Log folgt auf `LLAMA_SERVER_EXTERNAL_LOADED` und `SLOT_SERVER_STARTED` (pid None, Router-Modus, Modell `qwen3.5-9b-mtp`) sofort `SLOT_SERVER_STOPPED` mit `server_exited`, dann `EXECUTION_FAILED server_aus`. Dasselbe Muster am 03.11., 06.11., 10.11., 11.11. und 12.11., also vorbestehend und nicht aus dem Merge `5b7c530`. Die erste Vermutung (`status()['running']` hänge an der pid) war falsch: im Router-Modus ist es `bool(self._info)`, ein Zwischenspeicher, der nach dem Laden gesetzt wird. Der Fix `9a6cc07` auf Branch `fix-router-alive` (Worktree `<umgebung>\A1-wt-fix-router-alive`): `_alive()` in `jobs/model_scheduler.py` fragt den Router (2 Versuche) statt dem Zwischenspeicher zu glauben; Test mit kurzem `/health`-Ausfall in `tests/test_llama_server_extern.py`. Nicht geprüft: echter Router mit GPU (die GPU war belegt), Gesamtlauf der Gruppen. Beim Sichern am 12.11. 14:15 stand `9a6cc07` bereits in `main` und `origin/main` (Stand `d409a0f`); das Merge und Push hat nicht dieser Chat gemacht, ein Ja des Captains dafür ist hier nicht belegt.

**Offen:**
1. Fix `9a6cc07` (schon in `origin/main`) mit echtem Router prüfen (GPU frei nötig); Worktree und Branch `fix-router-alive` bleiben bis zum Ja des Captains.
2. Worktree `roadmap-paket` und Branch sind gelöscht (sauber, in `main` enthalten, keine Junction `engines`; durch die Sitzung „server_aus klären“, ein Ja des Captains ist in diesem Chat nicht belegt). `<sedra>-wt-roadmap-a3-wissen` blieb unberührt.
3. Abnahme am PC für alle Schalter (`app_berechtigung`, `dienste`, `zugang_berechtigung`, `betrieb_unternehmen`).
4. A3 Übersicht, Minimal-Profil, AM6, G2-09, AM7-07/08/09/10/15/18, AM8-10..12, microVM.

## 19. Arbeit im Chat vom 11.–12.11.2026 (Claude Code: Dritte Ebene Arbeitsanweisung, A/B-Bau, Konsens)

Der Chat baute zuerst die dritte Ebene „Arbeitsanweisung“ unter Verfassung und Gesetzen, prüfte sie dann mit echten Sedra-Bauten (A/B mit und ohne Anweisung) und entwarf daraus den Konsens-Bau (mehrere Läufe, Mehrheit über das Verhalten). Alles liegt auf `main` und ist gepusht (bis `ca92f19`), bis auf die Versuchsfassung `bau_coder_b.md`.

**Gebaut (Commits auf `main`):**
- Dritte Ebene (`70f6918`, Logbuch `e3fd38e`): `lade_arbeitsanweisung` mit Härtung (nur einschränken: Werkzeuge ⊆ Gesetze, Cloud nur für Cloud-Aufgaben, keine Rechte; ASCII-Typ, höchstens 20000 Byte Datei und 8000 Zeichen Text), `Manager.arbeitsanweisung`, Anschluss an den Cloud-Coder (`kanal.py`), alle 10 Harness-Vorlagen mit Feld `arbeitsanweisung` (Hash der Vorlage nimmt den Text auf), Dateien unter `runtime/config/manager/arbeitsanweisungen/` (`grundregeln`, `bau`, `manager`, `code_und_spec_des_baus`, `bau_coder`), englische `verfassung.en.md` und `gesetze.en.md` (Hash der Quelle im Kopf, `gesetze.en.md` noch nicht freigegeben), Übersetzer `manager/uebersetzung.py` mit Strukturprüfung und `benchmarks/anweisung_uebersetzen.py` (erzeugen, status, freigeben; nur der Captain gibt frei).
- A/B-Werkzeug (`705a1df`, Logbuch `23a0e69`): `benchmarks/ab_bau.py` (Plan ohne `--start`, Vorprüfung GPU und RAM, abwechselnde Paare, Differenztest gegen die Referenz), `benchmarks/ab_diff/<spec>.py`, `--anweisung-sprache` in `devvm_build.py`, Anweisung in `bau_schleife.py` standardmäßig AUS, `bau_coder.en.md` (vom Captain freigegeben).
- Rote Tests (`337b475`): `test_keine_alten_namen` mit begründeter Ausnahmeliste, `test_orchestra_guard` prüft GR-029 bis GR-038 statt der letzten zehn Regeln.
- Konsens (`d0f6e85`, `c91228b`, `a9bfd4e`, `0b8cad9`, Logbuch `ca92f19`): `docs/KONZEPT_KONSENS_BAU_2026-11-11.md`, `benchmarks/konsens.py` (Mehrheit je Fall, Streitfälle, Befunde, gemeinsame Fehler als Antrag), `HILFEN` in den Differenzdateien (für Dateien, Zeit, Zustand), Differenzfälle für `am0_shell_regeln` (8430), `am0_gate_texte` (1462), `am0_herkunft` (554).
- Spec-Schärfungen: `am0_shell_regeln` (`e2c448f`), `am0_herkunft` (`d819543`), je mit neuen Randfällen im versteckten Test, Referenz besteht, Stempel erneuert.
- Regressionsprobe (`584f7dd`): `devvm_build.py` führt nach jeder Stufe die versteckten Tests der früheren Stufen auf dem aktuellen Arbeitsbereich aus (Ausgabe `REGRESSION`), Abschalten mit `--no-regression-check`.
- Register (außerhalb des Repos): `SEDRA-ANWEISUNG-01`, `SEDRA-AB-BAU-01`, `SEDRA-KONSENS-01`, Dashboard neu gerendert.

**Messungen (je 5 Läufe je Arm, alle Bauten mit `ab_bau.py`, Ergebnisse unter `<sedra>/workspace/SEDRA_OS/runtime_data/ab_bau/<spec>_<zeit>/`):**
- `am3_rechte_diff` (3 Paare): kein Unterschied, +21 % Prompt-Token.
- `am3_berechtigung` (1044 Fälle): Dauer im Median ohne 167 s, `bau_coder:de` 129 und 134 s, `bau_coder:en` 146 s; Läufe ohne Abweichung 3/5, 3/5, 1/5, 3/5. Kein Qualitätssignal, Englisch nicht besser.
- `am0_shell_regeln` (8430 Fälle): Dauer im Mittel ohne 147 s, Deutsch 111 s (in 5 von 5 Paaren schneller); Abweichungen Median beide 72; 0/5 saubere Läufe.
- `am0_herkunft` (4 Stufen, 554 Fälle): mit Anweisung schlechter. Abweichungen im Mittel 38,6 gegen 3,0, Nacharbeiten 2,2 gegen 1,0. Neumessung auf der geschärften Spec: ohne 5 von 5 bestanden, mit Anweisung 2 von 5 (drei scheitern in Stufe 1 an Punkt-Namen trotz drei Nacharbeiten), Dauer im Median 213 gegen 298 s.
- Ursache (aus den Gesprächen unter `runtime_data/devvm_replays/`): Ohne Anweisung geht das Modell die Aufgabe vor der Abgabe Punkt für Punkt noch einmal durch (20,2 und 29,0 Prüfwörter je Lauf wie Haken, „re-read“, „verify“), mit Anweisung 0,0 und 0,0. Vermutung, nicht geprüft: Regel 6 („Datei lesen, kompilieren, Import geht“) engt das Prüfen auf Syntax ein.
- Konsens-Rückblick (Wahl nach Mehrheit gegen zufällige Wahl, ohne GPU): `am3_berechtigung` N=5 58 %, N=3 38 % weniger Abweichungen; `am0_herkunft` N=5 49 %, N=3 31 %; `am0_shell_regeln` nur 14 bis 17 %, weil 8 von 10 Kandidaten denselben Fehler teilen. Hinweis, kein Beweis (wenige Specs, überlappende Teilmengen).
- Befund: Ein Endkandidat (`am0_shell_regeln`, `4_ohne`) verletzte in Stufe 2 die Pfadprüfung aus Stufe 1, der Bau meldete trotzdem „bestanden“. Daraus die Regressionsprobe.

**Entscheidungen des Captains:**
- 11.11.: Arbeitsanweisung als dritte Ebene unter Verfassung und Gesetzen; Anschluss an Manager-Lauf, Coder und Bau-Pipeline; englische Fassung von Verfassung und Gesetzen und ein Übersetzer, der auch schärft, mit Strukturprüfungen; alle Vorlagen auf ein einheitliches System; echter Sedra-Bau-Test statt Attrappe; Standardtest für A/B-Vergleiche; `bau_coder.en.md` freigegeben; mehrfach Ja für Merge und Push.
- 11.11.: Idee Self-Consistency (mehrere Ausgaben, Mehrheit); Reihenfolge der Umsetzung bestätigt; Hinweis, dass es sich eher bei größeren Aufgaben lohnt.
- 12.11.: Es gibt keine Langdock-Zugangsdaten (an die Roadmap-Sitzung weitergegeben: A7 nur mit Attrappe); Messlauf der Variante wegen eines Termins um 8:45 abgebrochen und verschoben; vor dem Testlauf den Coder überarbeiten.

**Fallen und Praxiswissen:**
- Skripte in Bash-Heredocs mit Backslash, Umlauten oder Anführungszeichen schrieben echte Zeilenumbrüche in den Quelltext: Datei-Werkzeuge (Write, Edit) benutzen.
- Python mit `-I` blendet das Arbeitsverzeichnis aus; ein Test, der das Modul des Kandidaten importiert, scheitert dann mit `ModuleNotFoundError`.
- Die Strukturprüfung der Übersetzung sieht keine Wortbedeutung (zwei Bedeutungsfehler fand erst die Rückübersetzung); Rückübersetzung und Durchsicht des Captains bleiben nötig.
- „Bestanden“ heißt nicht richtig: Der Differenztest fand Abweichungen, die alle versteckten Tests bestanden; die Tests prüften Punkt-Namen nur an Dateien, nicht an Ordnern.
- Der Differenztest sortiert Wörterbücher beim Vergleich: Eine Sortier-Anforderung braucht eine Hilfe, die eine Liste von Paaren zurückgibt.
- `bekannte_fehler.json` greift nur, wenn eine Stufe mit genau diesem Fehlertext scheitert; Fehler, die nur der Differenztest findet, gehören in die Spec.
- Die RAM-Sperre der Vorprüfung (mindestens 12 GB frei) schwankt (10,8 bis 13,9 GB gemessen); der Modellserver belegt rund 8,5 GB, die `node`-Prozesse der MCP-Server je 40 bis 60 MB, die NVIDIA-Prozesse zusammen rund 0,9 GB.
- Einen Messlauf nur über die eigene Prozesskette stoppen (PID-Datei, dann `ab_bau`, `devvm_build`, `llama-server` von oben nach unten), nie per Namensmuster; der Router (`llama-server --models-preset`) und Server anderer Sitzungen bleiben unberührt.

**Tests (zuletzt 12.11.):** `test_konsens` 18, `test_ab_bau` 16, `test_devvm_regression` 6; zusammen mit `test_manager_arbeitsanweisung`, `_uebersetzung`, `_haertung` 65 Tests grün. Die volle Suite wurde nach den letzten Änderungen nicht neu gefahren.

**Offen:**
1. Messung der Variante `bau_coder_b` (Regel 6: geschriebene Prüfliste, Regel 9 nennt das Geprüfte; bewusst ohne Hinweise auf Fälle einer Spec): `python benchmarks/ab_bau.py am0_herkunft --paare 5 --arme ohne,bau_coder_b:de --start`, etwa 40 Minuten, Vorprüfung vorher (GPU frei, RAM ab 12 GB). Danach Gegenprobe auf `am0_shell_regeln`. Wirkt sie nicht, bleibt die Anweisung aus.
2. Konsens Punkt 4 und 5 (Manager und Übersetzer, Wissensabfragen mit Rangfusion), Vorlagenfeld `konsens`, Schleifen-Option `--konsens`; Messung an einer größeren Aufgabe (`n8n_modell_umstellen` braucht noch Differenzfälle).
3. `gesetze.en.md` nicht freigegeben; weitere englische Fassungen (`bau`, `grundregeln`, `manager`, `code_und_spec_des_baus`) nicht erzeugt.
4. Register: `MAIN_VERIFIED` nicht gesetzt (kein Testerbericht).
5. Nicht angefasst, gehören anderen Sitzungen: `KOORDINATION_SEDRA/`, `runtime/config/cloud_providers.yaml.bak_vor_nvidia_20261109`, `PROJEKT_DASHBOARD.html`, `INDEX.md`, `build_index.py`, `dashboard_data.json`.

## 20. Arbeit im Chat vom 12.11.2026 (Claude Code: Roadmap Gruppe 1, Bau-Pakete aus den offenen Roadmap-Teilen)

Der Chat setzte die offenen Teile der Apps-Roadmap um (Gruppe 1, ohne Fremdabhängigkeit) und ließ danach eine zweite Sitzung aus dem Rest Bau-Specs für SEDRAs lokale Modelle schneiden und bauen. Ablauf je Teil nach Skill `sedra-paket-ablauf`: gemeinsamer Worktree `roadmap-gruppe1`, bauen, testen, committen, Ja mergen, Ja pushen, Register und Dashboard.

**Gebaut, gemergt und gepusht (`main` bis `74bf792`, `ls-remote` gleich `rev-parse`, 12.11.2026; Ja zum Mergen und Ja zum Pushen des Captains im Chat):**
- AM8-10..12 (`d421f77`): `needs.kern` und `needs.dateien` in Manifesten (das Gateway prüft beide), `stick_paket.py` mit den Zeilenarten `shell <id>` und `app <id>` (Ableitung aus Grundfunktionen, `slot:`, Start-Gruppen, Taskleiste, `needs.apps` rekursiv), `--pruefen` bricht bei fehlenden Pfaden ab, `--gegenprobe` nennt nur den Befund. **Abweichung von der Spec:** `needs.ui` ist im Paket schon der Versionsbereich der Oberfläche, die Liste der Vertragsdateien heißt deshalb `needs.dateien`. Befund der Gegenprobe (nicht angeglichen): Shells `cockpit`, `fisch`, `paperclip` und Werkzeuge `rekorder`, `uebersetzer` stehen in `stick_liste.txt`, die Manifeste decken sie nicht (die Harness nennt sie in den Start-Gruppen unter anderen IDs). Neue Tests `test_stick_ableitung`.
- AM7-08/09 (`e09e91c`): `uix/shells/gateway-kmu/rollen.js` (rein), Leiste nach Rolle, Zugang „Verwaltung“ für `betreiber` und `pruefung` (Logbuch, Modus und Grenzen, Module und Berechtigungen, Einstellungen und Zustand), alle sieben Grundfunktionen in `shell.yaml` erklärt. **Eine Anzeige, kein Zugriffsschutz.** Neue Tests `test_kmu_rollen` (node, Erklärung, Browser).
- AM7-15 (`25fa9b8`): ein A01-Vorgang lässt sich bei der Rolle `sachbearbeitung` nicht zur Freigabe vorlegen (`a01_an_rolle_pruefung`, Audit `GW_AN_PRUEFUNG`, `an_rolle` im Vorgang). Die Oberfläche des Gateway-Werkzeugs zeigt `an_rolle` noch nicht.
- AM7-18 (`74bf792`): `desk/aufbewahrung.py`. Frist der Entwürfe aus der Richtlinie als Obergrenze (`GateWay.entwuerfe_max_stunden`), Gesprächsverläufe älter als `gespraeche_tage` gehen nach `geloescht/` (**verschoben, nicht endgültig gelöscht**, Regel des Captains), höchstens ein Lauf je 24 Stunden beim Start und beim Blick auf den Betrieb (`local_config/aufbewahrung.json`), kein Hintergrunddienst, Audit `AUFBEWAHRUNG_LAUF` nur mit Zahlen. Die Seite für Beschäftigte sagt das ehrlich. Nicht gebaut: endgültiges Löschen in `geloescht/`, Ablagen der Apps.
- Spec-Stand in `docs/SPEC_APPS_v1_AM7_UNTERNEHMEN.md` und `docs/SPEC_APPS_v1_AM8_VERZEICHNIS.md` (Abschnitt 11) nachgeführt. Register: vier Aufträge `SEDRA-APPS-AM8-STICK-01`, `SEDRA-APPS-AM7-ROLLEN-01`, `SEDRA-APPS-AM7-A01-01`, `SEDRA-APPS-AM7-AUFB-01` (MERGED, gepusht), Dashboard erneuert.

**Tests (Quelle: `run_tests --changed --base main --slow`, danach gezielte Läufe):** Gruppe 1: 28 Stick-Tests, 154 Gateway-/Manifest-/AM2-Tests, 84 Betrieb-/Aufbewahrungs-Tests grün. Gesamtlauf: 5 rot (`test_uix_shell_start` 2, `test_process_browser` 3, nur mit `SEDRA_BROWSER=1`), **alle fünf auch auf dem Stand vor Gruppe 1 (`7f06390`) rot**, kein neuer Fehlschlag. Befund: `tests/test_harness_oberflaeche_weg.py` hat in Zeile 78 einen Syntaxfehler (vorbestehend auf `main`), er ließ im ersten Lauf rund 40 Testdateien ohne Ergebnis; sie liefen danach einzeln ohne diese Datei. Nicht am PC mit einer echten Richtlinie und Rolle geprüft.

**Bau-Pakete (Sitzung `roadmap-bau-pakete`, Branch `claude/roadmap-bau-pakete-25ea20`, Commits `eb51470` und `e5141fb`, nicht auf `main`):** sieben Bau-Specs mit Referenz und Übersicht `docs/BAU_PAKETE_ROADMAP_2026-11-12.md` (auf dem Branch): `langdock_agenten`, `rueckblick_antrag`, `syntax_hinweis`, `vorschlag_filter`, `vorschau_prozess`, `betrieb_uebersichten`, `palette_rang`. Jede Spec: `spec_check` lint, Größe, Referenz und `--vm` ok (Stichprobe `syntax_hinweis` von mir selbst wiederholt). Gegenprobe mit 71 absichtlichen Fehlern: 5 überlebten, 3 gleichwertig oder schwach, 2 echte Lücken (`betrieb_uebersichten`, `vorschlag_filter`) geschärft, ohne die Gegenprobe zu wiederholen. **Bauergebnis (nach dem Ja des Captains in dieser Sitzung, Logbuchzeilen 12.11. 20:19 bis 20:51):** alle sieben mit `devvm_build.py --profile standard`, 28 von 28 Stufen `hidden PASSED`, 110 bis 502 s je Spec, Nacharbeiten 0 bis 3, keine Eskalation. Kandidaten unter `workspace/SEDRA_OS/runtime_data/devvm_candidates/<spec>/`. **Nicht geprüft:** Kandidaten nicht Zeile für Zeile gelesen, kein Differenztest gegen die Referenz, nichts eingebaut; für `palette_rang` steht im Logbuch „Zeilen SEDRA 0“ (JavaScript wird vermutlich nicht gezählt, nicht nachgeprüft). Einbauten brauchen je Gate G4 des Captains; Reihenfolge in der Übersicht: `vorschlag_filter`, `syntax_hinweis`, dann `rueckblick_antrag` (wartet auf E3 aus S4), `vorschau_prozess`, `betrieb_uebersichten`, `palette_rang`, `langdock_agenten` (wartet auf AM6-01, Format der Agents-API).
- Fund der Sitzung: HW-02/03 (PDF, Excel, PowerPoint lesen), `wissen_suchen`/`wissen_beantragen`, A3 Übersicht und Minimal-Profil sind schon gebaut, stehen in Specs und Roadmaps aber noch als offen.
- Stand der Sitzung am 16.11.: wartet (Variante 2) darauf, dass der Haupt-Checkout keine fremden uncommitteten Änderungen mehr hat, dann ff-Merge von `e5141fb` nach `main` und Push. `main` steht inzwischen weiter (`1111b8a`, UIX-Redesign und Factory Studio anderer Sitzungen); der Branch muss vorher auf `main` aufgesetzt werden (nicht geprüft, ob er konfliktfrei ist).

**Fallen:**
- Heredocs mit Python oder Shell-Quoting verstümmeln Skripte (wieder passiert): Dateien und Skripte mit dem Write-Werkzeug anlegen, Änderungen mit Edit.
- Edit verlangt vorher ein Read der Datei in derselben Sitzung (Cat über Bash genügt nicht).
- `run_tests` mit `--changed`: ein Importfehler in einer Testdatei lässt die ganze Gruppe ohne Ergebnis; und `SEDRA_BROWSER=1` setzt nur `--slow`, nicht ein gezielter `unittest`-Aufruf (Vergleichslauf ohne die Variable lief nur übersprungen).
- Der Register-Ordner liegt unter `<umgebung>\KOORDINATION_SEDRA\...`, nicht im Repo-Ordner; ein Aufruf mit dem Repo-Pfad findet ihn nicht.

**Offen:**
1. Branch `claude/roadmap-bau-pakete-25ea20` (Specs, Übersicht, Logbuchzeilen) nach `main` bringen (Rebase auf `main`, Ja des Captains für Merge und Push). Einbau der gebauten Kandidaten je Paket nach Gate G4.
2. Kaputte Testdatei `tests/test_harness_oberflaeche_weg.py` (Zeile 78) reparieren; die 5 vorbestehend roten Tests (`test_uix_shell_start`, `test_process_browser`) klären.
3. Gegenprobe AM8-12: `cockpit`, `fisch`, `paperclip`, `rekorder`, `uebersetzer` entweder in den Manifesten nennen oder aus `stick_liste.txt` nehmen (Entscheidung zum Stick).
4. Offene Teile unverändert: AM6 (Format der Agents-API unbekannt), G2-09 (Spec baubar als `vorschau_prozess`, Einbau offen), AM7-07 (Signatur, laut Spec nicht in v1), AM7-10 (Fach-Apps, Kandidaten wählt der Captain), microVM für Dienste (AM4 Teil C), Abnahme am PC für `app_berechtigung`, `dienste`, `zugang_berechtigung`, `betrieb_unternehmen`.
5. Worktrees `A1-wt-roadmap-gruppe1` (Branch `roadmap-gruppe1`, in `main` enthalten) und `A1-wt-roadmap-minimal`, `A1-wt-roadmap-uebersicht`, `A1-wt-roadmap-paket2` bleiben bis zum ausdrücklichen Ja des Captains zum Löschen (Junction `engines` zuerst lösen).

## 21. Arbeit im Chat vom 16.11.2026 (Claude Code, Vorarbeiter: Master-Modus, Gedächtnis, Sitzungspost, Hardening, G2-09, Entwickler-ZIP, Aufräumen)

Der Chat führte die Arbeit von Abschnitt 20 weiter: die zwei Branches der Unter-Sitzungen (Bau-Pakete, Master-Modus und Gedächtnis, Sitzungspost) nach `main`, eine unabhängige Hardening-Runde, drei Folge-Korrekturen und die Übernahme von G2-09. Alles Genannte steht in `main` und `origin/main` (Stand der ersten Fassung `5948dba`; nach der Integration der Delegation und dem Fix `70e9d50`, siehe „Nach dem Sichern“; jeweils `ls-remote` gleich `rev-parse`). Ablauf je Teil: bauen oder prüfen, Test mit Exit-Code, Ja mergen, Ja pushen, Register und Dashboard. Merge und Push gaben jeweils nur die Ja des Captains in diesem Chat frei; eine Weitergabe aus einer anderen Sitzung galt nie.

**Auf `main` gebracht (alle gepusht):**
- Bau-Pakete (Merge `6636766`): sieben Bau-Specs mit Referenz, Übersicht `docs/BAU_PAKETE_ROADMAP_2026-11-12.md`, von SEDRA gebaut (28 von 28 Stufen, Logbuch 12.11. 20:19 bis 20:51). Nicht eingebaut (Gate G4 je Paket).
- Master-Modus und Gedächtnis (Spec `docs/SPEC_MASTER_MODUS_v1_ENTWURF.md`, Commits `9fdc4b9` bis `754487e`, ff-only): `harness/master.py` (Sperrliste, Wurzel, Zustand im Speicher), Quelle 3b in `deckung.deckt`, Einbau in `Kiste.aufruf`, Wege `sitzungen/<id>/master`, Feld `master` je Projekt; Gedächtnis `harness/gedaechtnis_notizen.py` (Index `MEMORY.md`, Notizen nach Typ, Werkzeuge `gedaechtnis_lesen` und `gedaechtnis_vorschlagen`, Antrag, Index beim Sitzungsstart). Eigener Testlauf auf dem Branch: 24 Testdateien, 256 Tests, 0 rot, Exit 0.
- Sitzungspost Stufe 1 und 2 (Merge `5db7e67`): Weg `sitzungen/<id>/post`, Werkzeug `sitzung_nachricht` (Klasse N, Karte), Datenblock im Zug mit Bremsen. Drei Konflikte (`desk/freigabeklasse.py`, `harness/api.py`, `harness/werkzeuge.py`) so gelöst, dass beide Seiten bleiben (Wege `master` und `post` in `WEG` und `GESCHUETZT`, beide Handler, Post-Text und Gedächtnis-Notizen im Zug, `sitzung_post` im Konstruktor). Test nach dem Merge: 124 Testdateien, 1373 Tests, 1 rot (`test_uix_harness_wege`, unter Last flaky, einzeln 2 mal grün). Die Oberfläche (Dialog, Verlaufsanzeige) bauen Hermes (A-026) und Pi (A-027) beim UIX-Koordinator, nicht in diesem Branch.
- Hardening-Runde (`e7d532d` bis `4edd4d1`, Bericht `docs/HARDENING_2026-11-16_MASTER.md`): unabhängige Sitzung, je Fund ein Test, der vor der Behebung rot war, 69 neue Gegenproben. Hoch: M-1 geschützte Pfade über Befehlsargumente (`xcopy … local_config\…` schrieb unter dem Master ohne Karte), M-2 die Sperrliste war eine Verbotsliste (334 von 521 Probezeilen liefen durch, jetzt positive Programmliste, 63 gewollt), M-3 gebündelte Python-Schalter (`python -Ic`). Dazu M-4 bis M-6, G-1 bis G-4 (Sitzungspost-Datenblock schließbar, Gedächtnis-Filter durch Leerzeichen und unsichtbare Zeichen umgehbar, Gerätenamen), D-1 (Zeitpunkt in der Zukunft sperrte die Aufbewahrung). Mein Lauf: 126 Testdateien, 1434 Tests, 2 rot (`test_harness_lauf` flaky, ein Browser-Test vorbestehend). G4 für `harness/master.py` laut Bericht vom Captain in der Hardening-Sitzung erteilt (vom Vorarbeiter nicht gesehen).
- UIX-Korrektur (`19c21cb`): der Browser-Durchlauf `test_uix_harness_browser.test_durchlauf_in_beiden_groessen` war schon auf `1111b8a`, `5db7e67` und `4edd4d1` rot. Ursache waren zwei echte Fehler der Übersetzungsumstellung in der ausgelieferten Shell: `reiter.js` Funktion `zustandAuffrischen` überdeckte die Funktion `T` mit `const T = root.sedraHarness.taskleiste` (bei jedem Neuzeichnen der Taskleiste „T is not a function“), `karte.js` setzte Klammern um `karte_vorarbeiter` und `karte_posteingang`, die schon im Text stehen („Erlaubt ((Vorarbeiter))“). Gefunden mit einer Probe, die beim Timeout Seitentext, Konsole und Stacktrace festhielt. Neuer Test `test_uix_harness_t_regeln.py` (statisch, mit Gegenprobe). Nachbartests: 22 Dateien, 170 Tests, 2 rot (`test_uix_harness_wege` flaky, `test_uix_shell_start…honest_acceptance` mit `tool:costs` und `tool:meter` „Container leer“, auch auf `4edd4d1` ohne diese Änderung rot).
- O-1 aus der Hardening (`a25ddad`, G4 des Captains für `harness/vorbehalte.py`): `pruefen_befehl_pfade` prüft bei `befehl` die Pfad-Argumente schreibender Programme (`copy`, `xcopy`, `robocopy`, `move`, `ren`, `mkdir`, `mklink`, `attrib`, `icacls`, `cp`, `mv`, `tee`, `tar`, `unzip`, schreibende Git-Unterbefehle, `git -C` verschiebt den Arbeitsordner). Katalog, Aufgabe und Sitzungs-Erlaubnis können es nicht freigeben. Gegenprobe: vier Zeilen vorher frei, jetzt Karte; normale Befehle bleiben frei. Lauf: 129 Testdateien, 1456 Tests, 0 rot, Exit 0. Nicht gedeckt, bewusst: Skripte (Regel G4), Programme außerhalb der Liste (Katalog-Standard `captain`), Verknüpfungen, lesende Befehle, absolute Pfade.
- G2-09 Vorschau der Oberfläche als Prüfserver (`5948dba`, G4 des Captains für `desk/freigabeklasse.py` und `uix_server.py`): aus dem Branch `roadmap-paket2` (`e1221c7`) übernommen, ohne dessen drei Duplikat-Commits (eine parallele Sitzung hatte AM7-08/09/15/18 und AM8-10..12 ein zweites Mal gebaut). Neu gegenüber dem Original: Umgebung des Prüfservers als **Positivliste** (`UMGEBUNG_ERLAUBT`) statt Sperrliste `SEDRA_SECRET_*`, `PYTHONPATH` nur die Quellen des Betriebs; unter Windows endet der ganze Prozessbaum (`taskkill /T /F`, nur für echte Prozesse, nie für eine Attrappen-PID), das Prüfprojekt wird mit Wiederholungen gelöscht. Lauf: 130 Testdateien, 1466 Tests, 1 rot (`test_harness_lauf`, flaky). Echter Prozess-Test grün (startet, antwortet 200, endet, Ordner weg, 0 Prozesse übrig).
- Register und Dashboard: acht neue Aufträge (`SEDRA-MASTER-01`, `SEDRA-GEDAECHTNIS-01`, `SEDRA-SITZUNGSPOST-01`, `SEDRA-BAUPAKETE-01`, `SEDRA-HARDENING-MASTER-01`, `SEDRA-UIX-T-FIX-01`, `SEDRA-HARDENING-O1-01`, `SEDRA-G2-09-01`), dazu die Gruppe-1-Aufträge vom Vormittag; 94 Aufträge, Validator OK. Baseline `origin_main` = `5948dba`.

**Entscheidungen des Captains (16.11.2026, im Chat):**
- Master-Modus: Dateien, Läufe und Modelle laden ohne Karte; Befehle nur mit Sperrliste (kein Netz, kein Push, kein Löschen außerhalb); **pro Projekt** in `harness_projekte.yaml` mit Unterordnern als Eingrenzung; **nur für die laufende Sitzung** (Höchstdauer 24 h), nie als Dauerfreigabe in einer Datei; die Entscheidungen O-1 bis O-6 der Spec wie vorgeschlagen (G4 bleibt, Löschen bleibt Karte, Cloud-Modelle nicht gedeckt, Wiederholungsdeckel gilt auch unter dem Master); fremde Harnesses sollen den Master später nutzen können, nur für Dateien und Befehle in der Wurzel, nie für ihre eigenen Rechte (Anschluss nicht gebaut, die Spec hält die Schnittstelle `master.entscheiden` fest).
- Gedächtnis für neue Chats nach dem Muster von Claude Codes Memory (Index plus Notizen nach Typ): nur die leere Struktur in Sedras Ablage, strikt je Projekt, Cloud-Modelle nur mit ausdrücklicher Option, **nichts aus den vorhandenen Claude-Notizen übernommen**.
- Orca wird nicht angeschlossen, es ist nur Vorlage für das Verhalten (Fenster verwalten). Gedacht ist: Sedras Chat wird die Schaltzentrale, fremde Harnesses als Reiter. Skizze im Chat gezeigt, nichts gebaut. Auf diesem Rechner geprüft: `claude.exe` hat `--output-format stream-json` und `--permission-prompts host` (Strom-Anschluss möglich), `pi` hat `--mode rpc`, `hermes.exe` nur `-z`, `chat`, `--tui` (kein strukturierter Modus gefunden, vermutlich Terminalfenster); ein Cline-Programm fand sich nicht; in Sedras Python fehlt eine Bibliothek für Pseudo-Terminals (`winpty`), ein Terminalfenster brauchte eine neue Abhängigkeit (Beschluss offen, auch wegen des Sticks).
- G4 erteilt für `harness/vorbehalte.py` (O-1), `desk/freigabeklasse.py` und `uix_server.py` (G2-09); Positivliste für die Umgebung des Prüfservers umsetzen; Branches und Worktrees löschen.
- UIX-Koordinator: Design weiterplanen und ein lokales Vergleichs-HTML der Shell bauen, in dem Varianten vor der Integration angesehen und getestet werden; die Varianten sollen API-Modelle (Cloud) als HTML erzeugen, **das Ja für den ersten Cloud-Lauf gibt der Captain direkt im Chat des Koordinators** (Anbieter, Modell, Menge, Prompt). Stand: angenommen, kein Cloud-Lauf, kein Schlüssel.
- Delegation: **Weg 1** (erst `uix-3d-naechste-stufe` auf `main` aufsetzen, den Konflikt in `sitzung.py` einmal lösen, dann `hermes-a021`, `hermes-a022`, `pi-a023` darauf rebasen). Der UIX-Koordinator führt es erst aus, wenn der Captain es **direkt in seinem Chat** bestätigt; das ist noch nicht geschehen. WIP-Commits und Rebase hatte der Captain ebenfalls bejaht, auch hier verlangt der Koordinator das Ja im eigenen Chat; `hermes-a028` ist rebased (WIP `3b12779`, danach `10fe1d6`), die drei anderen brachen im Rebase ab (WIP `b28020e`, `d00f98c`, `5812ed1`).

**Nach dem Sichern (16.11. nachmittags, ebenfalls gepusht):**
- Der UIX-Koordinator hat `uix-3d-naechste-stufe` (3D-Bühne, Avatar, Delegation im Gespräch T1 bis T6) mit dem aktuellen `main` integriert (`652932b`, Merges `db2b06d` und `c8119f7`, Konflikte in `api.py`, `werkzeug.py`, `sitzung.py`, `freigabe.py`, `katalog.py` und den Dokumenten selbst gelöst; Freigabe laut Koordinator und Captain in dessen Chat, G4 für `freigabe.py` und `katalog.py` vom Captain bestätigt). Seine Meldung: harness 1010, desk 199, uix 609 mit einem roten Test (`…honest_acceptance`, vorbestehend).
- Dein Fork „VORARBEITER (fork)“ hat danach `ce29d21` „Sedra IDE Runde 1“ gepusht (neuer Ordner `sedra_ide/`, ein Commit der Sitzung `hermes-ide-r1`). Vom Vorarbeiter weder gelesen noch gestartet noch geprüft; der Captain sagt, die Prüfung sei erledigt.
- **Prüfbefund des Vorarbeiters auf `ce29d21`** (134 Testdateien: Gruppen `harness` und `desk`, alle Freigabe-, Hardening-, Master-, Prüfserver-, Delegations- und Oberflächen-Tests): 1510 Tests, **3 rot**, alle in `test_freigabe_vollstaendig`. Zwei wegen eines **BOM** am Anfang von `harness/api.py` (`ast.parse` der Prüfstelle bricht ab), eines weil der geschützte Weg `team/T-…/stopp` (Delegation DG-09) in `ROUTEN_HARNESS` fehlte. Die Gruppen des Koordinators enthalten diese Tests nicht, deshalb hatte er sie nicht rot gesehen.
- **Fix `70e9d50`** (G4 des Captains im Vorarbeiter-Chat für `desk/freigabeklasse.py`, `harness/freigabe.py`, `harness/katalog.py`): BOM in sieben Dateien entfernt (`api.py`, `freigabe.py`, `katalog.py`, `sitzung.py`, `werkzeuge.py`, Wissensdatei, Logbuch; sonst unverändert), `'POST team/stopp': ('zurueck', None, …)` eingeordnet (Anhalten erteilt nichts). Lauf danach: 134 Testdateien, 1510 Tests, 0 rot, Exit 0. Gepusht `ce29d21..70e9d50`.
- Register: `SEDRA-UIX-INTEGRATION-01` und `SEDRA-IDE-R1-01` (96 Aufträge, Validator OK); der Auftrag `SEDRA-UIX-3D-01` bleibt, bis die Abnahme am PC vorliegt.

**Nach dem Nachtrag (16.11. abends, ebenfalls gepusht, `main` = `origin/main` = `88013d8`):**
- **Testabdeckung** (`88013d8`, Auftrag `SEDRA-TESTABDECKUNG-01`, keine geschützten Dateien): Die Prüfstellen der Freigabe-Tür (`test_freigabe_*`), die Hardening-Gegenproben (`test_hardening_*`) und der neue Kodierungstest `test_repo_kodierung` (kein BOM in versionierten Textdateien, alle Python-Dateien unter `runtime/src`, `tests`, `benchmarks` lesbar, JSON und YAML lesbar) laufen jetzt in den Gruppen `harness` und `desk` mit. Neu: Bereich `pruefstellen` (8 Dateien, schnell) und `integration` (145 Dateien: Harness, Desk, Gateway und alle Prüfstellen); `--changed` zieht die Prüfstellen bei Änderungen an Harness, Desk, Kern, Server, Manifesten und Cloud-Zugang mit. `run_tests.py` bricht unter Windows nicht mehr mit einem Traceback ab, wenn die Testausgabe ein Zeichen wie U+FFFD enthält. `test_run_tests_bereiche` sichert die Bereiche. Der Kodierungstest fand sofort ein altes BOM in `runtime/tests/test_code_generation.py` (aus dem Namenswechsel); entfernt. Die 15 Fehler dort kommen vom Aufräumen von `wissen.sqlite` unter Windows (`PermissionError`), mit und ohne BOM gleich. Lauf `pruefstellen` plus `test_run_tests_bereiche` plus `test_skills_sedra`: 10 Testdateien, 127 Tests, 0 rot, Exit 0. **Nicht geprüft:** ein Lauf des ganzen Bereichs `integration` mit dem neuen Stand; der Kodierungstest braucht rund 22 s und macht die beiden Gruppen etwas langsamer.
- **Regel (Entscheidung des Captains, 16.11., „ja“):** nach jeder Integration, jedem Merge mit Konflikten und vor jedem Push von Harness-, Desk- oder Server-Code `python benchmarks/run_tests.py integration` und den **Exit-Code** lesen. Dem UIX-Koordinator (und über ihn Hermes und Pi) mitgeteilt; seine Bestätigung steht aus. Skills `sedra-tests-windows` (beide Kopien, Test `test_kopien_fuer_claude_code_sind_gleich` prüft das), `sedra-paket-ablauf` und `sedra-git-uebernahme` sind nachgeführt.
- Register: 97 Aufträge, Validator OK (`SEDRA-TESTABDECKUNG-01` neu). Aufgeräumt: Worktree und Branch `test-abdeckung-integration`, `fix-bom-team-stopp`, `nachtrag-21`, die Wegwerf-Worktrees der Prüfläufe. Neu im Bestand und nicht von mir: Worktree `.claude/worktrees/lauf-quelle` (Stand `ce29d21`).

**Entwickler-ZIP (16.11.):** `<updates>/Uebergabe_Entwickler_2026-11-16/UEBERGABE_ENTWICKLER_2026-11-16.zip` (118 MB, 11143 Dateien, SHA256 beginnt mit `1e591497`, `sha256sum -c` OK), dazu `WIEDERHERSTELLEN.md`. Aufbau wie am 11.11.: Code von `main` (`5db7e67`), Git-Bundle aller Stände (Klon liefert `origin/main` `5db7e67` und 74 Remote-Refs), neun nicht committete Dateien, Spiegel der lokalen Daten (8025 Dateien, ohne Sandboxes, `tool_workspace`, Wiederholungen, alte 3D-Nachtläufe, `cloud_keys.json`, Freigabe-Tokens, Client-Anmeldungen), 42 Notizen. Schlüsselscan: nur Testwerte in eingecheckten Dateien. Der entpackte Ordner ist gelöscht. **Eine echte Wiederherstellung wurde nicht durchgespielt.** Das ZIP enthält private Angaben und lokale Pfade.

**Aufgeräumt (jeweils nach Ja des Captains, vorher auf sauber und „ganz in `main`“ geprüft):** Worktrees und Branches `fix-router-alive`, `roadmap-a3-wissen`, `roadmap-gruppe1`, `roadmap-minimal`, `roadmap-uebersicht`, die drei Sitzungs-Branches (Bau-Pakete, Master-Modus, Sitzungspost), `hardening-master`, `hardening-2`, `o1-pfad-argumente`, `g2-09-pruefserver`; dazu `roadmap-paket2` (4 Commits nur dort: G2-09 ist als `5948dba` in `main`, die drei anderen waren die Duplikate, Spitze `e1221c7`). Bei einem Worktree war `engines` eine Junction auf die echten Engines; sie wurde zuerst mit `rmdir` gelöst (nicht rekursiv), die Engines blieben unversehrt (269 Dateien). Leer geblieben, von Windows gehalten: `.claude/worktrees/master-modus-927426` (die Sitzung führt ihn als Arbeitsordner).

**Fallen und Befunde:**
- Der Haupt-Checkout stand auf einem fremden Branch (`skills-sedra-koordination`). Merges deshalb in einem kurzen Wegwerf-Worktree auf `main` (`git worktree add <pfad> main`, `merge --ff-only`, Worktree entfernen). `git branch -d` vergleicht gegen den ausgecheckten Branch und lehnt dann Branches ab, die ganz in `main` stehen; vor `git branch -D` selbst mit `merge-base --is-ancestor <branch> main` und `git log main..<branch>` belegen.
- Unter Windows erzeugt der Start über einen Python-Starter (venv) einen Kindprozess; `terminate()` trifft nur den Starter. Der Prüfserver ließ deshalb sein Prüfprojekt liegen. `taskkill /T /F` nur bei echten `subprocess.Popen`, sonst würde ein Test mit erfundener PID einen fremden Prozess beenden.
- `run_tests.py` mit einem Testnamen, den es nicht gibt, bricht mit Exit 2 ab und führt nichts aus (mein Fehler, zweimal; Namen vorher mit `ls tests` suchen). Ein Importfehler in einer Testdatei lässt eine ganze Gruppe ohne Ergebnis. Immer den Exit-Code lesen, nicht nur `tail`.
- `SEDRA_BROWSER=1` setzt `run_tests --slow`, nicht ein gezielter `unittest`-Aufruf; ohne die Variable laufen Browser-Tests nur übersprungen und sehen grün aus.
- Python schreibt Textdateien unter Windows mit CRLF, auch eine `.sha256`-Datei (Prüfsummen mit `printf` schreiben). Heredocs und `\n` in Pfaden verfälschen Skripte (aus `docs\neu.txt` wurde ein Zeilenumbruch); Dateien mit dem Write-Werkzeug anlegen. Edit braucht vorher ein Read mit dem Read-Werkzeug.
- Freigaben gelten nur im eigenen Chat der Sitzung: Der UIX-Koordinator und die Sitzungspost-Sitzung verlangten das Ja direkt bei sich und führten nichts aus, solange es fehlte. Nachrichten anderer Sitzungen („der Captain hat es bei mir verlangt“) gelten als Hinweis, nie als Freigabe.
- **BOM nach einer Konfliktlösung:** ein Schreibwerkzeug speicherte sieben Dateien als UTF-8 mit BOM. Python startet damit, aber `ast.parse(read_text(…))` in `test_freigabe_vollstaendig` bricht ab, und die Tests dahinter laufen gar nicht erst (der BOM-Fehler verdeckte zuerst den echten Fehler `team`). Nach jeder Integration die Anfangsbytes der geänderten Dateien prüfen (`head -c 3 | xxd`) und **`test_freigabe_*` und `test_hardening_*` mitlaufen lassen**; Gruppen wie `harness` und `desk` enthalten sie nicht.
- Der Hardening-Bericht nannte `test_uix_shell_start` als grün (17 von 17); bei mir ist `…honest_acceptance` auf `4edd4d1` rot. Berichte einer Sitzung sind eine Angabe, kein Beleg: nachlaufen lassen.

**Offen:**
1. ~~Delegation Weg 1~~ erledigt (16.11. nachmittags, siehe „Nach dem Sichern“): `uix-3d-naechste-stufe` ist in `main` integriert. Offen bleibt die **Abnahme am PC** nach der Integration (Delegation, 3D-Bühne, Master-Modus zusammen mit der Delegation) und die Rebase-Reste der Branches `hermes-a021`, `hermes-a022`, `pi-a023` (rebased auf `integration-uix`, WIP `9efdc91`, `317f98b`, `bdc0097`, nicht gepusht).
2. **Hardening:** O-2 (Wiederholungsdeckel mit geändertem Argument umgehbar, G4 für `deckung.py`), ~~O-3~~ erledigt 17.11. (`6a4279d`, siehe Abschnitt 25; ursprünglich: `Kiste.lokal` wird in `api._kiste` nicht gesetzt, die Cloud-Sperre des Masters greift erst mit einem Cloud-Modell in der Harness; `api.py` ist nicht geschützt), O-4 bis O-7 (Skripte decken nur G4, Aus-Knopf-Fenster, Anweisungsfilter ist eine Heuristik, Positivliste kann Karten häufen).
3. **Tests:** `test_uix_shell_start.InTheBrowser.test_an_own_shell_from_the_template_gets_an_honest_acceptance` rot (Ursache nicht gesucht); `test_harness_lauf.test_toter_prozess_ohne_ende_ist_verloren_nie_ok` und `test_uix_harness_wege` flaky.
4. **Abnahme am PC:** Master-Modus (Ein-Schalter und Aus-Knopf in der Oberfläche, echtes Modell; Ja für Modell und GPU-Lauf nötig), Gedächtnis (Seite, Ablage), Sitzungspost-Oberfläche (A-026, A-027), Vorschau-Prüfserver aus der Oberfläche, die vier Schalter von Abschnitt 18. Oberflächenteile des Masters (Schild, Taskleiste, Aus-Knopf, Gedächtnis-Seite) liegen beim UIX-Koordinator (Übergabe `docs/MASTER_MODUS_OBERFLAECHE_UEBERGABE.md`).
5. **UIX-Koordinator:** Planung und Vergleichs-HTML stehen aus; der Cloud-Lauf braucht das Ja des Captains in seinem Chat.
6. **Leitstand (Sedra-Chat als Schaltzentrale, fremde Harnesses als Reiter):** nur Skizze. Offen: Beschluss zu Pseudo-Terminals und der Terminal-Anzeige für die Seite (neue Abhängigkeit, Stick), wie Hermes anzuschließen ist, ob und wie Claude-Code-Sitzungen aus der Desktop-App von außen steuerbar sind (nicht geprüft); Spec und Bau nicht begonnen.
7. **Entwickler-ZIP:** Wiederherstellung auf einem leeren Ordner einmal üben (nicht probiert).
8. Branches `usb-stick-minimal`, `codex/n8n-workflow-app`, `feature/uix-harness-redesign`, `integration-uix`, die Hermes- und Pi-Branches und weitere bleiben (nicht in `main` oder fremd); der leere Ordner `master-modus-927426` verschwindet, wenn die Sitzung archiviert wird. Der Hauptordner steht weiter auf dem fremden Branch `skills-sedra-koordination`.
9. ~~Doppelte Nummer 20~~ erledigt (16.11. abends): Der Abschnitt des UIX-Koordinators vom 15.11. heißt jetzt „22“ (früher „20“ im Worktree `uix-3d`; Übergaben und Notizen, die „Abschnitt 20“ meinen, sind damit gemeint). Die Integration hatte außerdem die Überschrift „Alle Chats“ doppelt gesetzt und die Liste zweigeteilt; ab jetzt eine Liste.

## 22. Arbeit im Chat vom 15.11.2026 (Claude Code, Koordinator: UIX nächste Stufe – 3D, Avatar, Delegation; im Worktree `uix-3d` früher „Abschnitt 20“)

Auftrag des Captains: Design und Bedienung von One Sedra auf die nächste Stufe, 3D integrieren, Orientierung an Unsloth, Pi und Claude, mehrere Agenten gleichzeitig an einer Aufgabe. Nur die Harness-Shell; andere Shells sind ausgelagert. Register `SEDRA-UIX-3D-01`.

**Ort:** Worktree `<umgebung>\A1-wt-uix-3d`, Branch `uix-3d-naechste-stufe`, 16 Commits vor `main` (Stand `05f00dc` plus dieser Sicherung), nicht gemergt, nicht gepusht. Auf `main` und gepusht ist nur die Symbol-Korrektur `1111b8a`.

**Gebaut (alles auf dem Branch):**
- **3D ohne Bibliothek und ohne Netz:** `uix/shells/harness/buehne3d.js` liest `seedrache-web.glb` selbst (GLB, `KHR_mesh_quantization`) und zeichnet mit WebGL2. Wahl in `localStorage` `sedra.harness.buehne3d`: `hintergrund` (Vorgabe: Flug über das Fenster, zeichnet nur im Ruhezustand nach 25 s oder gelandet), `buehne`, `aus`. `desk/gateway.py` liefert `.glb` aus der Shell aus.
- **Avatar:** `avatar.js`, `avatar.css`, `strings_avatar.js`. Vier Anlässe (Freigabe wartet, Lauf, kein Modell, leere Sitzung), ein Satz und höchstens ein Knopf, nur lesend. Abschalten: `sedra.harness.avatar` = `aus`.
- **Tiefe:** Tokens `--glas`, `--glanz`, `--lichthof`, `--tiefe`, `--drache-blass`, `--drache-ruhe`; Start-Menü als Glas, Eingabe mit einem Rahmen.
- **Delegation im Gespräch** (`docs/SPEC_DELEGATION_IM_GESPRAECH_v1_ENTWURF.md`, DG-01 bis DG-15, G1/G2/G3 vom Captain am 15.11. frei): Werkzeug `team_verteilen` (ohne Karte, nur Vorlage Manager), `harness/team.py` (Kern), `team_lauf.py` (Ablauf), `werkzeug_team.py`, Helfer-Sitzungen mit `eltern`/`delegation`/`rolle`, Routen `/api/harness/team`, Delegations-Karte `delegation.js`, Ereignis `harness.team` in `ui/bus.js`. Ein Helfer hat die Kiste einer Sitzung ohne Vorlage, ohne Läufe und ohne Verteil-Werkzeuge; was er schreibt, legt die gewohnte Karte vor.
- **Fehler behoben:** rohe Textschlüssel im Start-Menü (Titel wurden vor `i18n.js` gelesen), weiße Kachelköpfe, Sitzungssymbole 300×150 Pixel (rohes SVG in `ui/icons.css` verwarf die Regel `.icon`; auf `main` als `1111b8a`), abgeschnittene Sitzungstitel, falsches Etikett des Export-Knopfs.

**Abnahme am PC (T7), 15.11. abends, Prüfstart aus dem Worktree, Rezept `coder.local_primary_team`:** Manager rief `team_verteilen`; zwei Helfer gleichzeitig auf Platz 1 und 2 (74 s, 89 s), der dritte danach; Karte der Helfer-Sitzung vom Captain freigegeben; Ergebnis kam gekennzeichnet zurück. Anhalten eines Helfers und aller Helfer wirkt (0,04 s), der wartende rückt in 4 s nach. Einzelheiten in Abschnitt 8 der Spec.

**Entscheidungen des Captains (15.11.2026):** nur Harness-Shell; Drache als Bildschirmschoner und Avatar; Delegation neu im Gespräch (nicht `orchestra`, nicht nur Cloud); Helfer schreiben mit Karte; nur die Vorlage Manager delegiert; Zeitlimit 10 Minuten je Helfer; der Koordinator baut. Symbol-Korrektur einzeln nach `main` und gepusht.

**Befunde und Fallen:**
1. Der Server liefert je Shell nur flache Dateien mit bekannter Endung aus (`gateway.SERVE_NAME`); Unterordner wie `assets/` nicht.
2. `ui/bus.js` lässt nur angemeldete Ereignisnamen durch. `harness.belohnung`, `harness.projekt`, `harness.vorgaben`, `harness.desktop`, `harness.verknuepfungen` stehen nicht in der Liste, die Shell hört aber darauf. Nicht geprüft, ob sie im Betrieb ankommen.
3. Drei Helfer zugleich brauchen vier Plätze: die Hauptsitzung behält ihren. Mit `team-35b` (3 Plätze) laufen zwei gleichzeitig.
4. Mehrere Rezepte teilen sich ein Modell; die Zahl der Plätze kommt deshalb vom laufenden Modellserver (`slots`), nicht aus dem Rezept.
5. Das Modell meldete drei angehaltene Helfer als erledigt. Seit `ec21015` beginnt das Werkzeug-Ergebnis mit einer Bilanzzeile; im Wiederholungslauf berichtete der Manager richtig. Ein Lauf, keine Garantie.
6. Die Hauptumgebung startet mit `START_SEDRA.bat`; der Worktree braucht den eigenen Prüfstart (Python und Projekt der Hauptumgebung, Code des Worktrees, Kopie `local_paths.yaml`, Junction `engines`). Zwei Abnahmeversuche liefen versehentlich gegen `main`.
7. Absturz des Modellservers am 15.11. 21:16 in der Hauptumgebung: „CUDA error: an illegal memory access“, Windows `nvlddmkm` Ereignisse 13 und 153. Ursache offen.
8. Eine Befehlskette mit `| tail` prüft das Testergebnis nicht: ein Commit (`dc0c069`) ging mit rotem eigenem Test hinaus, `72250bd` behebt ihn. Seitdem Exit-Code prüfen, dann committen.
9. Browser-Tests überschreiten im parallelen Gruppenlauf gelegentlich das Start-Zeitlimit (`test_uix_stufe6`, `test_uix_dock_stufe2`, `test_uix_factory_ansichten`); allein grün.

**Tests:** letzter voller Gruppenlauf harness/uix/desk 1673 Tests, 23 übersprungen, 3 rot (eigener Zeittest, behoben; zwei Browser-Tests unter Last, allein grün). Nach `ec21015` nur die 57 Tests der Team-Module, kein voller Lauf.

**Offen:**
1. Aussehen von Delegations-Karte, Helfer-Zeilen der Seitenleiste und Zelle „Team“ im Fenster: der Captain hat es noch nicht bestätigt.
2. Nicht geprüft mit echtem Modell: Hinweis bei doppelter Datei (DG-15), gescheiterter Helfer (DG-08), Tempo je Helfer.
3. Züge und Token eines Helfers stehen bis zu seinem Ende auf 0.
4. Schalter in den Einstellungen für Drache und Avatar; Zeitlimit einstellbar; Rolle als Vorlage.
5. Bausteine C (Startbild als Leitstand) und E (Zustand je Sitzung, anheften, archivieren) aus `docs/AUFTRAG_UIX_NAECHSTE_STUFE_2026-11-15.md`.
6. Verwaiste Dateien mit Netz-Bezug (`ui/seedrache-3d.js`, `ui/figur/drache.js`): Löschen braucht das Ja des Captains.
7. Übernahme des Branches nach `main`: braucht einen vollen Gruppenlauf und das Ja des Captains.
8. Übergabe an den neuen UIX-Koordinator: `docs/UEBERGABE_UIX_KOORDINATOR_2026-11-15.md`.

## 23. Arbeit im Chat vom 16.–17.11.2026 (Claude Code: Workflow Studio als Sammel-App in der Harness)

Der Chat hat die drei Einzelwerkzeuge des Workflow Studios (n8n Workflows, Szenario Studio, Factory Studio) zu einer Sammel-App in der Harness-Shell zusammengeführt. Die Fabrik-Lesesicht aus dem Prototyp wurde verworfen, weil `main` die Harness-App „Factory Studio“ (F3-01) schon hatte.

**Auf `main` gebracht (gepusht, `origin/main` = `45b6a3f`):**
- `7d572f6` Sammel-App „Workflow Studio“ in der Harness: Navigation nach der Vorlage SEDRA Workflow Studio v1.7, Leitstand mit echten Zahlen, Workflow-Katalog, Startassistent, Live & Debugger (Notaus, Lauf zur Freigabe, Läufe mit Einzelansicht), Plattform & Design (Verbindungen, Modelle und Slots, Hardware, Erscheinungsbild). Objekttyp `workflow-studio` in `desk/gateway.py`, Ort in `orte_kern.json` und `places.js`, drei Einzelwerkzeuge im Menü ausgeblendet (bleiben erhalten), andere Shells unverändert.
- `8af211a` Korrektur nach der uix-Suite: die Datei war 488 Zeilen (Vertrag: 400) und ist auf vier Teile verteilt (`workflow_studio_geteilt.js`, `_assist.js`, `_live.js`, `workflow_studio.js`); der Takt (HS-52a) ist raus, Notaus und Läufe lesen beim Anzeigen und per Knopf; die Routen `/api/objects` und `/api/actions` stehen in der Liste der Harness-Shell.
- Merge `45b6a3f` mit `origin/main` (`a18cdd0`, nur `uix_check.py`), Push nach dem Testergebnis.

**Entscheidungen des Captains (16.–17.11.2026):**
- Prototyp (Fabrik-Lesesicht als Zusatzmodus) verworfen; Bündelung als eine App mit Reitern in der Harness, Startseite ist der Leitstand.
- Nach der Vorlage: linke Navigation mit den Gruppen, SEDRA-Charakter bleibt (Tokens der Harness, keine Vorlage-Farben).
- Live, Notaus und Freigaben gehören zum Workflow-Bereich und werden gebündelt, nicht nur verlinkt.
- Startassistent muss für alle Workflows laufen; er hängt an Live & Debugger.
- Notaus im Live & Debugger mit denselben Verben wie der Editor; „Plattform & Design“ mit Inhalt füllen.
- Commit, Merge und Push jeweils nur auf ausdrückliches Ja; Push erst nach dem Testergebnis der uix-Suite.

**Befunde und Fallen:**
- Der Startassistent hat ausführbare Workflows kaputtgemacht: Sobald Prozessangaben an den Knoten stehen, gilt der Workflow als Prozessmodell und ist nicht ausführbar (Beispiel vorher `executable: true` mit `sedra-lokal-v1`, nachher `process_model_requires_implementation`). Behoben: ein ausführbarer Workflow bekommt keine Angaben mehr geschrieben.
- Ein Prozessmodell lässt sich durch Ausfüllen der Angaben nicht ausführbar machen; es braucht eine Umsetzung. Das ist offen (siehe unten).
- Ein Werkzeug mit Vertrauen COMMUNITY darf nur GET-Routen aufrufen (`desk/gateway.py`, `allowed`). Routen gehören deshalb an die Shell, wenn der Code der Shell sie ruft.
- Die Takt-Regel HS-52a lässt Takte nur für `taskleiste.js` und `startmenue.js` zu.
- Die Oberfläche ist per Playwright geprüft; der Test-Workflow wird über den Speicher des laufenden Servers angelegt, weil die Schale `/api/actions` nicht aufrufen darf.

**Zahlen mit Quelle:**
- uix-Suite vor der Korrektur (Stand `7d572f6`, Log im Scratch-Ordner des Chats): 616 Tests, 4 Fehlschläge, 6 Fehler, 20 übersprungen. Davon gehörten vier Fehlschläge (Dateilänge, Routen, Takt) zur Änderung und sind behoben.
- Nach der Korrektur, gezielt: Workflow-Studio-App 7 OK, Vertrag 44 OK, Härtung 20 OK (1 übersprungen), Harness-Shell 10 OK, Orte 18 OK.
- `test_uix_kommandodeck`: 6 Fehler, auch auf dem Stand vor dem Workflow-Commit (`c8e6b1c`). Ursache: Windows hält `wissen.sqlite` beim Aufräumen offen. Nicht durch diese Änderung verursacht.

**Nicht geprüft:**
- Die volle uix-Suite nach der Korrektur.
- Der Weg von der Freigabe bis zum Ergebnis eines Laufs; ein echter Notaus gegen einen laufenden Lauf.

**Offen:**
- Entscheidung: Soll der Startassistent Prozessmodelle zusätzlich umsetzen (ausführbarer Entwurf aus den Angaben) oder nur dokumentieren?
- Die Gruppe „Einstellungen“ aus der Vorlage fehlt; dafür gibt es in der App kein Werkzeug.
- Der Leitstand hat noch keine Karte „Aktive und letzte Läufe“ mit Terminen.
- Aufräumen: Worktrees `workflow-studio-app` (Kopie vom Stand `c8e6b1c`), `factory-studio-workflow-studio-39b5e1` (Branch `claude/workflow-studio-bund`, in `main` enthalten) und Branch `claude/factory-studio-workflow-studio-39b5e1` (alter Prototyp, verworfen) nach Freigabe löschen.

## 24. Arbeit im Chat vom 16.–17.11.2026 (Claude Code: Designpass Workflow Studio, Laufquelle, Lauf-Schritte 2–6)

Der Chat hat den Designpass des Workflow Studios (v1.6, HTML-Vorlage) nachgeschärft, eine einheitliche Laufquelle entworfen und den Backend-Bau dafür begonnen. Die Vorlage ist eine Designsimulation mit synthetischen Daten; die Anbindung an echte Läufe ist im Bau, nicht in `main`.

**Nur in Dateien, nicht committet (Downloads und Worktree):**
- `SEDRA_Workflow_Studio_v1_6_Designpass.html` (Downloads): Entwicklungsmodus mit `?dev=1` (Designlabor, Designabgleich, „Design testen“ und „Import simulieren“ nur dort); vier getrennte Kompatibilitätskarten; Bindungszeile und Warnhinweis „SIMULATION-NO-BINDING“ im Freigabe-Detail; Lauf-Kontext-Zeile in Leitstand, Live, Freigaben, Betriebsmonitor und Editor; rechtwinklige Kantenführung mit Spurversatz; Vorzeigepfad „Rechnungsprüfung“ mit Normalfall, Gate und Fehlerfall; Laufquellen als Liste `v19Sources` (mehrere parallele Läufe, echte Quellen zuerst, Entscheidung wird an die besitzende Quelle weitergeleitet).
- `Laufquelle_Langzeitkonzept.md`, `Produktplan_Lauf_Kontext_echter_Adapter.md`, `Befunde_Rechnungspruefung_fuer_Captain.md` (Downloads).
- Worktree `.claude/worktrees/lauf-quelle` auf Branch `claude/lauf-quelle` (Basis `ce29d21`, nicht committet): `live.py` schreibt je Lauf `<prozess>--<lauf>.json`; wartende Captain-Gates werden nicht veraltet (`captain=True`); Workflow-Gates landen in `human_gates.pending` (`execution.py`, `_gate_merken`); `desk.py` und `fabrik.py` übergeben die Lauf-ID; neue Lese-Schicht `workflows/lauf_sicht.py` (nur lesen); Endpunkt `laeufe` (Desk-Verb).

**Entscheidungen des Captains (16.–17.11.2026):**
- Mehrere parallele Läufe: ja. Echte Läufe haben immer Vorrang vor Simulationen.
- Der Vorzeigepfad bleibt im Produkt.
- Backend darf für die Laufquelle geändert werden; Dateiname `<prozess>--<lauf>.json`; Gate-Quelle ist der Gate-Speicher der Mission (`human_gates`), nicht der Guard (der Guard speichert keine Gates).
- Startmenü: das echte Harness-Startmenü anpassen, nicht den Designpass.
- Factory Studio: nach der Vorlage v1.7 bauen und die vorhandenen Funktionen unter dem Workflow Studio bündeln, ganzer Umfang.
- Der Merge `da7eeca` (Startmenü-Branch nach `main`) bleibt. Er war nicht ausdrücklich freigegeben; das Ja kam nachträglich.
- Commit, Merge und Push nur auf ausdrückliches Ja.

**Befunde und Fallen:**
- Der Guard (`core/guard.py`) speichert keine Gates. Eine Liste offener Gates gibt es dort nicht. Der bestehende Gate-Speicher ist `mission['human_gates']` (`pending`, `resolved`).
- Der Workflow-Pfad (`execution.py`) legte Gates nicht in `human_gates` ab und meldete keinen Zustand „wartet“; beides ist im Worktree behoben, aber noch nicht durch einen Lauf von Anfang bis Ende geprüft.
- `live.py` mit einer Datei je Prozess überschrieb parallele Läufe desselben Workflows.
- Tests: Ohne `PYTHONPATH` auf den Worktree importierte `pytest` das Paket `sedra_runtime` aus einem anderen Checkout (`sedra-uix-redesign`). Die ersten „36 bestanden“ galten deshalb nicht dem Worktree-Code. Erst mit `PYTHONPATH=<worktree>/runtime/src` zählen die Ergebnisse.
- Rechnungsprüfung (`Rechnungsprüfung.json`, 11 Knoten, 8 Hauptverbindungen): Der Knoten „Get row(s)“ liest mit festem Schlüssel `6`. Die KI-Knoten (Information Extractor, Anthropic-Modell) hängen nicht am Hauptpfad; die lokale Laufzeit überspringt sie ohne Fehler.
- Eine Sitzung hat einen lokalen Commit `7d572f6` (Sammel-App) und `8af211a` auf `main` gemacht, nicht freigegeben. `ae43170` (Chat-Sicherung) liegt lokal voraus, `origin/main` steht auf `45b6a3f`.

**Zahlen mit Quelle:**
- Worktree `lauf-quelle`, Testlauf vor dem Lauf-Sicht-Schritt: 41 bestanden (36 bestehende in `test_workflow_live.py`, `test_desk_live.py`, `test_uix_harness_api.py` plus 5 in `test_lauf_quelle.py`). Nach Schritt 5 und 6: 47 bestanden (plus 6 in `test_lauf_sicht.py`).
- Breitere Auswahl der Workflow-, Desk- und Live-Tests im Worktree: 40 Fehlschläge; derselbe Stand am unveränderten Basis-Commit: dieselben 40 Fehlschläge.
- Designpass: alle 16 Ansichten mit und ohne `?dev=1` ohne Seitenfehler (Playwright, Dateiprotokoll); der Gate-Test mit zwei wartenden Gates am Browser-Lauf und am Vorzeigepfad ist grün (ohne Seitenfehler).
- Avatar-Sitzung (aus deren Bericht, nicht von mir nachgeprüft): breite UIX-Suite 1704 bestanden, 39 übersprungen, 9 fehlgeschlagen; alle 9 auch auf `main`.

**Nicht geprüft:**
- Ein echter Lauf mit Gate von der Freigabe bis zum Ergebnis; ein echter Notaus gegen einen laufenden Lauf.
- Der Endpunkt `laeufe` über die Oberfläche (nur Funktionstest).
- Die Mock-Quellen (`v19Sources`) sind noch nicht auf den Endpunkt umgestellt.
- Die echte Harness-Oberfläche des Startmenüs: die Sitzung wartet auf die Adresse mit dem Token.
- Die Rechnungsprüfung mit echten Daten; die Testpaket-Musterlösung wurde bewusst nicht gelesen.

**Offen:**
- Commit des Worktrees `lauf-quelle` (noch nicht entschieden) und des Ergebnisses von Schritt 4 (Gate-Speicher, Workflow-Gate).
- Schlüssel `6` in der Rechnungsprüfung: Wer prüft ihn? (siehe `Befunde_Rechnungspruefung_fuer_Captain.md`).
- Factory-Studio-Sitzung: Der Branch `claude/factory-studio-workflow-studio-39b5e1` hat die Fabrik nicht; die Sitzung wartet auf eine Entscheidung, ob sie auf `main` neu aufsetzt.
- Das Ergebnis der breiten UIX-Suite der Factory-Sitzung und die 9 Fehlschläge aus der Avatar-Sitzung, die auch auf `main` auftreten.
- Der Aufräumstand der Worktrees (`base-vergleich` lässt sich unter Windows nicht löschen).

## 25. Arbeit im Chat vom 17.11.2026 (Claude Code, Vorarbeiter: Hardening O-3, Register, Aufräumen)
**Gebaut und gepusht:** O-3 aus der Hardening (Commit `6a4279d` auf `origin/main`, Auftrag `SEDRA-HARDENING-O3-01`). `harness/api.py` kennt `LOKALE_PROVIDER = {'llama-cpp-server'}`; `_kiste` übergibt `lokal=PROVIDER in LOKALE_PROVIDER` an `freigabe.Kiste` (vorher Standard `True`). Ein unbekannter oder Cloud-Anbieter gilt damit als nicht lokal (fail-closed): Master-Modus, Aufgaben-Freigabe (HS-27) und Sitzungs-Erlaubnis (FS-13) decken dann nicht, es kommt eine Karte. Test `tests/test_uix_harness_kiste_lokal.py` (4 Fälle, grün). G4 für `harness/api.py` erteilte der Captain im Chat.

**Belege:** Nach dem Rebase auf `origin/main` `45b6a3f` liefen `run_tests.py harness`, `desk` und `pruefstellen` je mit Exit 0. Im ersten Lauf war `test_harness_team_lauf.test_zeitlimit_haelt_einen_helfer_an` einmal rot; einzeln auf Branch und `main` je 3-mal grün, zweiter Gruppenlauf grün (vermutlich zeitabhängig unter Last, nicht belegt). **Nicht geprüft:** Gegenprobe ohne die Änderung, Gruppe `integration`, der ganze Testbestand.

**Register und Aufräumen (jeweils nach Ja):** Register um `SEDRA-HARDENING-O3-01` ergänzt (99 Aufträge, Baseline `origin_main` = `6a4279d`), Dashboard neu erzeugt und kopiert (`cmp` gleich). Worktree `A1-wt-o3` und Branch `o3-kiste-lokal` gelöscht (Commit steckt in `origin/main`).

**Weiteres:** Der Captain bat darum, das Workflow Studio auf Monitor 1 zu prüfen. Auf beiden Monitoren (LG ULTRAWIDE, LG FHD) zeigte die Aufnahme nur leeren Hintergrund; das Fenster gehörte zu keiner freigegebenen Anwendung (nur Edge und Chrome zum Ansehen). **Nicht geprüft**; offen, in welchem Programm das Studio läuft, oder eigener Sichtprüfungs-Durchlauf.

**Fallen:** `origin/main` läuft während der Arbeit weiter (Workflow Studio, Startmenü): vor dem Push `fetch`, Abstand prüfen, rebasen, Gruppen neu laufen lassen, nur den eigenen Commit mit `git push origin <branch>:main` schicken. Der Haupt-Checkout steht auf einem fremden Branch (`codex/studio-bedienung-20261117`) mit fremden uncommitteten Änderungen: Sicherungen im Wegwerf-Worktree auf `main`.

**Offen:** Hardening O-2 (Wiederholungsdeckel, G4 für `deckung.py`), O-4 bis O-7; Vergleichs-HTML des UIX-Koordinators (Cloud-Lauf nur mit Ja im Koordinator-Chat); Abnahme am PC durch den Captain; Prüfung des Workflow Studios (siehe oben); Entwickler-ZIP-Wiederherstellung einmal üben.

## 26. Arbeit im Chat vom 17.–18.11.2026 (Claude Code, Vorarbeiter: Studio-Bedienung nach main, Vorprüfer, Datenschutz EU, Aufbau-Wächter)
**Gebaut und gepusht (`origin/main` = `a1f9071`):** Vorprüfer `core/vorpruefung.py` (beratend, blockt nie, kein Text im Ergebnis, Routen `/api/guard/vorpruefung`, Verb `_vorpruefung` im Studio, Hinweis über der Arbeitsfläche, bei lokalem Modell ausgeblendet). Modus **Datenschutz EU** (an/aus, gespeichert in `runtime_data/datenschutz_eu.json`, Schalter im Werkzeug `schutz`, Route `/api/guard/datenschutz`): aus = Personenbezug wird für die Cloud nur gezählt, Schlüssel und Fremdanweisungen bleiben gesperrt. `223a781`: Ausschalten nur durch den Captain, MCP-Zugang und Dienste bekommen `nur_captain` (`desk/zugang.py`, `uix_server.zugang_pruefung`). `e60a716`: eigene Wächter in `labor.py`, `redesign_agent.py`, `redesign_prep.py` lesen denselben Schalter (Pfad aus dem Logbuch abgeleitet, `core/content_guard.py`). Aufbau-Wächter `uix/ui/workflow-layout-waechter.js` und `workflow-aufbau.js` (misst Kreuzungen, Überlappungen, Linien durch Kacheln, Umwege an den gezeichneten Wegen; probiert Abstände und Zeilenfolgen; verändert nur Positionen einer Kopie), eingehängt in den gemeinsamen Editor, gilt für alle Workflows; Skill `sedra-workflow-aufbau`. `9b046cf`: ältere Revisionen werden beim Laden im aktuellen Aufbau-Standard gezeigt (`workflow-editor.js`, Funktion `aufgeraeumt`). `8e1564c`: Live-Karten und Fabrikhalle wieder in „Live & Debugger“ des Studios (`workflow_studio_arbeitsflaeche.js`), die 11 Live-Browser-Tests laufen grün auf dem Studio. `a1f9071`: `run_tests.py` nimmt standardmäßig höchstens 6 Gruppen parallel.

**Merge nach main:** Studio-Branch (Studio-Bedienung, Modellwahl je Workflow/Chat) wurde in einem Wegwerf-Worktree auf `origin/main` zusammengeführt (`ec95946`), danach `22bfdca` (Fix `server_aus`: `_lokales_modell_bereit` übernimmt vor dem Fortsetzen den laufenden Modellserver). Entscheidung: `modell_quelle`, `_cloud_modell`, `max_tokens` 4096 von `main` bleiben Grundlage, die Modellwahl je Workflow setzt darauf. Eine bewusst gewählte ältere Revision lässt sich starten; eine ungültige Revision meldet `workflow_revision_conflict`.

**Entscheidungen des Captains:** 17.11. Vorprüfer als allgemeine, nicht blockende Stufe; Modus Datenschutz EU an/aus; Aufbau-Wächter für alle Workflows im Studio mit Skill; „Merge selber, keine Zeit“. 18.11. Cloud-Hilfswerkzeuge sollen dem Schalter folgen (umgesetzt); Checkout auf `main` stellen (erledigt, Stash `codex-checkout vor Wechsel auf main`); Live-Funktion ins Studio holen statt Tests streichen (Weg 2).

**Belege:** Merge-Stand 1472 Python-Tests und 23 Node-Tests, nur bekannte rote: 3 in `test_content_guard.S2_Router` (Windows-sqlite) und 2 in `test_desk_gateway` (Coder-Routen), alle schon auf `main`. `test_vorpruefung` 16 Tests grün, `test_uix_server` 86 grün (2 übersprungen), Live-Browser-Tests 11 grün, `test_run_tests_bereiche` 6 grün. Die Hermes-Sitzung meldete im UI-Gruppenlauf 10 rote Tests in `test_uix_workflow_live.py` (Ursache: Studio ersetzt die Einzel-Apps, jetzt behoben) und 2 `ERR_NO_BUFFER_SPACE` bei 12 parallelen Gruppen (Windows-Netzwerkpuffer, Obergrenze auf 6). Nach dem letzten Push auf `main` nicht erneut als ganze Gruppe gelaufen.

**Fallen:** `test_factory_studio_e2e.py` braucht `pytest` (im venv Python 3.14 nicht installiert, im System-Python 3.13 vorhanden); mit dem System-Python lief es, 21 übersprungen, weil `appium` fehlt. `main` lief während der Arbeit weiter (Coder-Commits anderer Sitzungen); vor jedem Push `fetch` und nur eigene Änderungen im Wegwerf-Worktree auf `origin/main` setzen. Der Aufbau-Wächter und der Vorprüfer-Hinweis wurden nach den letzten Fixes nur per API und SVG-Vergleich geprüft, nicht im offenen Studio-Fenster am PC.

**Offen:** Abnahme am PC (Aufbau-Wächter, Vorprüfer-Hinweis, Live-Karten im Studio, Datenschutz-Schalter); Neustart über `START_SEDRA.bat` für die Python-Fixes; Prüfung, ob der MCP-Zugang bei ausgeschaltetem Schalter sonst unbeschränkt ist (so gewollt, nicht geändert); Hardening O-2, O-4 bis O-7 (siehe Abschnitt 25); Stash `codex-checkout vor Wechsel auf main` kann nach Sichtung gelöscht werden; die drei Hilfswerkzeug-Wächter lesen den Schalter beim Bau, also je Aufruf neu.

## 27. Arbeit im Chat vom 19.11.2026 (Claude Code, Coder-Manager: Übergabe, Testmanager, NIM-Modelltest, Translator-Aufnahme-App)

**Gebaut (nicht gepusht):**
- Coder-Übergabe `KOORDINATION_SEDRA/00_UEBERGABE/UEBERGABE_CODER_MANAGER.md` auf HEAD `e39474a` nachgezogen und als Commit `52cb167` auf `main` festgehalten (nur diese Datei). Lese-Check der Coder-Tests: 276 bestanden, Exit-Code 0.
- Cloud-Modellliste der Coder-App: vorher nur ein Modell je Anbieter. Neu: `local_config/cloud_modelle.yaml` (Liste je Anbieter), `cloud_settings._modelle_liste`, `coder_agent.modelle` (alle Modelle), `uix/tools/coder/agent_echt.js` (Auswahl-Kennung aus Anbieter und Modell). Tests: 297 bestanden, 1 übersprungen, Exit-Code 0. Nach Bereinigung 77 Einträge. Nicht committet.
- Testmanager `CA-8CFAAF74` (Rolle manager, Route cloud, nvidia, `google/gemma-4-31b-it`) in `local_config/coder_agenten.json` angelegt, auf Bitte des Captains über das Modul, nicht über die Freigabe-Tür. Die Cloud-Anfrage an ihn ist noch nicht gestellt.

**NIM-Modelltest (Ordner `KOORDINATION_SEDRA/05_MODELLTEST_2026-11-19`):**
- Lauf 1, einmal freigegeben: 8 Chat-Modelle × 5 feste Fragen = 40 Anfragen, 36 Fehler. Nur `google/gemma-4-31b-it` antwortete (4 von 5; JSON-Frage Timeout nach 60 s). Sieben Modelle HTTP 410 (End of Life). Tabelle `ergebnis_tabelle.md`, Rohdaten `ergebnisse.json`.
- Lauf 2 (Vorprüfung aller 77 Modelle mit einem Wort, dann 5 Fragen je bestandenem Modell, Timeout 180 s): zum Sichern nicht abgeschlossen (rund 40 von 77 geprüft, Hintergrundaufgabe `b699ckt57`). Bisher bestanden: `meta/muse-glimmer-30b`. `google/gemma-4-31b-it` brach bei der Einwort-Vorprüfung nach 180 s ab. Ergebnis offen; Dateien `vorpruefung_v2.json` und `ergebnisse_v2.json` entstehen am Ende.
- Die sieben 410-Modelle sind aus der Liste gestrichen (Captain-Ja). Zwei davon (`nvidia/nemotron-3-super-120b-a12b`, `nvidia/llama-3.1-nemotron-ultra-253b-v1`) antworten nach Aussage des Captains in Hermes, Pi und dem Sedra-Chat. Ungeklärt, ob dort ein anderer Weg (lokal) genutzt wird.

**Translator-Aufnahme-App (Sitzung `translator-aufnahme-app`):** Windows-App im Hintergrund, nimmt Kursgespräche auf; Auswertung in Sedra über die Cloud-Route (NVIDIA, Modus test). Schnittstelle als Ablage vorgeschlagen: `workspace/SEDRA_OS/local_config/gateway/eingang`. Testpaar noch nicht abgelegt; die Sitzung wartet auf ein Ja direkt in ihrem Chat. Laut Sitzung 22 Tests grün (nicht nachgeprüft). Offen: Aufnahme mit Beteiligten (Einwilligung fehlt), Tray-Symbol, Autostart, klare deutsche Fehlermeldungen.

**Wissens-Sitzung (`wissensdatenbank-kleines`):** Planung, welches kleine lokale Chat-Modell und welches Embedding-Modell zur Wissensdatenbank passt. Vorhanden ist schon Vektorsuche: `runtime/src/sedra_runtime/wissen/fusion.py`, `wissen/embed.py` (Embedding-Server Port 8094, CPU), `wissen/einbetten.py`. Ergebnis als `KOORDINATION_SEDRA/06_WISSEN_LOKAL_2026-11-19/vorschlag.md`, zum Sichern noch nicht da.

**Entscheidungen des Captains:** 19.11. Testmanager über Cloud (Modus test). Freigabe-Karte pro Cloud-Anfrage zu aufwendig: ein Lauf, ein Ja, der Ablauf steht im Skript. Abgeschaltete Modelle streichen. Ablage-Ja für die Translator-App, im eigenen Chat. Wissens-Aufgabe als eigene Sitzung.

**Fallen:**
- Die Freigabe-Tür legt für jede Cloud-Anfrage eine Karte an; bei Massenläufen unbrauchbar. Ein Lauf-Skript mit einem Ja im Chat ist der Weg, die Tür bleibt unverändert.
- Der NVIDIA-Katalog vom 09.11. ist veraltet: sieben Modelle End of Life, andere mit 404 oder 500. Eine Katalogliste ersetzt keine Live-Prüfung.
- Die laufende Sedra-Instanz (PID 46592) hat den alten Code. Nach Python-Änderungen neu starten, sonst wirkt die neue Modellliste nicht. `START_SEDRA.bat --replace` beendet das laufende Fenster.
- PowerShell expandiert keine Glob-Muster für `pytest`; Dateiliste explizit übergeben. Das venv hat kein pytest, das Systempython schon.
- `coder_agenten.json` existierte beim Lese-Check nicht; die Anlage hat sie erzeugt.

**Offen:**
- Lauf 2 abwarten, Gemma-Timeout klären (Ursache, nicht nur Wiederholung), dann Tabelle schreiben.
- Testmanager: Vorschlags-Anfrage an `CA-8CFAAF74` noch nicht gestellt.
- Translator: Ablage-Ja direkt in ihrem Chat, dann Testpaar.
- Commit der Coder-Änderungen (`cloud_settings.py`, `coder_agent.py`, `agent_echt.js`) nur auf Ja. Ob `cloud_modelle.yaml` ins Repo kommt, ist zu klären (liegt in `local_config`).
- `main` liegt 19 Commits vor `origin/main`, nicht gepusht.
- Viele Worktrees und Branches aus früheren Sitzungen (`wc_hermes_*`, `wc_pi_*` u. a.), nicht aufgeräumt.

## 28. Arbeit im Chat vom 19.11.2026 (Claude Code, Translator-Aufnahme und Sedra-Rekorder: Ton, Ausgabegerät, stt_leer)

**Gebaut (nicht committet):**
- Translator-Aufnahme als eigenständige Windows-App außerhalb des Repos, Ordner `<translator-aufnahme>` (Ordner neben dem Repo): Aufnahme in WAV, Ablage mit Paaren (`<id>.wav` + `<id>.json`, Format wie Sedras Record), Start über `Translator-Aufnahme.bat`. Tests: 24 bestanden, Exit-Code 0. Ausgabegerät ist wählbar (Liste über PyAudioWPatch).
- Sedra-Rekorder: Auswahl „Ausgabegerät für PC-Ton“ in `runtime/src/sedra_runtime/uix/tools/rekorder/tool.js`, Start-Route nimmt `ausgabe` (`hub.py`), `kern.py` nimmt das gewählte Gerät per `get_wasapi_loopback_analogue_by_index`, Status liefert `ausgaben`. Tests `test_sprache_kern`, `test_uix_sprache` und die Aufnahme-Gruppe: 66 bestanden, 18 übersprungen, Exit-Code 0 (Systempython mit `PYTHONPATH=runtime/src`, das venv hat kein pytest). Nicht im Browser geprüft.
- Nicht committet: `runtime/src/sedra_runtime/sprache/hub.py`, `sprache/kern.py`, `uix/tools/rekorder/tool.js`.

**Befunde:**
- Pakete: `PyAudioWPatch` im Systempython 3.13 und im Python 3.14, das Sedra-venv (`runtime\.venv`, 3.14) hat `PyAudioWPatch` und `sounddevice`. Der Captain hat die Installation in 3.14 am 19.11. freigegeben.
- Der PC-Ton-Mitschnitt nimmt nur das Windows-Standardgerät. Das Headset ist nicht Standard; der LG-Monitor war es.
- Stille: Fast alle Aufnahmen seit 09:58 haben Spitzenpegel 1 (digitale Stille), auch die Mikrofonspur. Ausnahme: `A-2825808B` (10:43, Spitze 4273). Mikrofon-Datenschutz steht für Desktop-Apps auf „Zulassen“. Ursache offen.
- `stt_leer` (whisperx) bei der 26-Sekunden-Aufnahme 11:08: die Datei ist stumm, der Dienst ist nicht die Ursache.
- Unfertige Rohdaten (`.pcm` ohne `.wav`) mit Ton im Sedra-Ordner `workspace\SEDRA_OS\spracheufnahmen`: `A-B896A432.pcm` (rund 2890 s, Spitze 32768), `A-35AE990C.pcm` (rund 2028 s, Spitze 16711), `A-BB50F322.pcm` (rund 1994 s, Spitze 6453). Mögliche Kursgespräche. Nicht angefasst, Entscheidung des Captains offen (sichern, umwandeln oder löschen).

**Entscheidungen des Captains (19.11.):**
- Translator: Auswertung in Sedra über die Cloud-Route (NVIDIA, Modus test, pseudonymisiert); die App nimmt nur auf und übergibt. Keine Cloud- oder Modellläufe ohne Ja.
- Ablage-Schnittstelle akzeptiert; Testpaar in Sedras Eingang nur mit direktem Ja im Chat (noch nicht erteilt).
- PyAudioWPatch in Python 3.14 installieren: ja. Sedra-Umstellung auf 3.13: nicht gewählt.
- PC-Ton nur mit Headset als Ziel: ja, Auswahl im Rekorder.

**Fallen:**
- Ein Sedra-Neustart ist nötig, damit Python-Änderungen wirken (Stand: Instanz 12:06 lief mit altem Code, Neustart danach).
- `pythonw` aus dem PATH zeigt auf 3.14; die `.pyw` der Translator-App startet sich deshalb über 3.13 neu (fest verdrahteter Pfad).
- `sounddevice` fehlte im 3.14 zunächst; `ausgabegeraete` braucht PyAudioWPatch.
- Der Test `import X; print(...)` mit `| tail -1` verdeckte Fehler; Importe nur mit Exit-Code prüfen.

**Offen:**
- Headset-Aufnahme nach Neustart prüfen (Spitzenpegel), Ursache der Stille klären.
- Captain-Entscheidung zu den `.pcm`-Dateien mit Ton.
- Einwilligung der Beteiligten vor echten Kursaufnahmen (Datenschutz).
- Testpaar in den Sedra-Eingang nur auf direktes Ja.
- Commit der drei Sedra-Dateien nur auf Ja.

## 9. Alle Chats (Sitzungen), nach Datum
**Workflow Studio (Chat):**
- 17.–18.11. Claude Code, Chat „Vorarbeiter: Studio-Bedienung nach main, Vorprüfer, Datenschutz EU, Aufbau-Wächter“: gepusht bis `origin/main` `a1f9071`; Abschnitt 26
- 16.–17.11. Claude Code, Chat „Workflow Studio als Sammel-App“: Sammel-App in der Harness (Leitstand, Katalog, Startassistent, Live & Debugger, Plattform & Design), gepusht bis `origin/main` `45b6a3f`; Abschnitt 23.
- 16.–17.11. Claude Code, Chat „Designpass Workflow Studio, Laufquelle, Lauf-Schritte 2–6“: Designpass v1.6 mit Vorzeigepfad, Laufquelle und Backend-Bau im Worktree `lauf-quelle` (nicht committet); Startmenü, Avatar und Factory als Unter-Sitzungen; Abschnitt 24.
**Sedra Vorarbeiter (Gruppe):**
- 16.11. Claude Code, Chat „Vorarbeiter: Master-Modus, Hardening, G2-09“: Bau-Pakete, Master-Modus und Gedächtnis, Sitzungspost nach `main`; unabhängige Hardening-Runde (M-1 bis M-3 hoch, behoben), zwei UIX-Fehler der Übersetzungsumstellung behoben, O-1 (Pfad-Argumente bei `befehl`), G2-09 Prüfserver mit Positivliste; Entwickler-ZIP 16.11.; Worktrees und Branches aufgeräumt; `main` = `origin/main` = `5948dba`, 94 Aufträge im Register (siehe Abschnitt 21). Unter-Sitzungen: `roadmap-bau-pakete`, `master-modus`, `chat-fenster-senden-sich`, `hardening-runde`, `vorarbeiter-fork` (mit `hermes-ide-r1`, Sedra IDE Runde 1).
- 12.11. Claude Code, Chat „Roadmap Gruppe 1, Bau-Pakete“: AM8-10..12, AM7-08/09, AM7-15, AM7-18 gebaut, gemergt und gepusht (`main` bis `74bf792`), Register und Dashboard nachgezogen; Unter-Sitzung `roadmap-bau-pakete` (Branch `claude/roadmap-bau-pakete-25ea20`) schnitt sieben Bau-Specs und baute sie mit SEDRA (28 von 28 Stufen bestanden, Branch noch nicht auf `main`) (siehe Abschnitt 20).
- 15.11. Claude Code, Chat „UIX nächste Stufe: 3D, Avatar, Delegation“ (Koordinator): Worktree `A1-wt-uix-3d`, Branch `uix-3d-naechste-stufe`; fliegender Seedrache, Avatar, Tiefen-Tokens, Delegation im Gespräch mit `team_verteilen`, Abnahme am PC; Symbol-Korrektur auf `main` gepusht (`1111b8a`). Abschnitt 20. Nachfolger: neuer Chat „UIX-Koordinator“ (Hermes und Pi, nur UIX).
- 11.–12.11. Claude Code, Chat „Dritte Ebene Arbeitsanweisung, A/B-Bau, Konsens“: Arbeitsanweisung unter Verfassung und Gesetzen mit englischer Fassung und Übersetzer, A/B-Messungen auf vier Specs (Anweisung schadet bei größerer Aufgabe), Konsens-Bau (Konzept, `konsens.py`), Regressionsprobe früherer Stufen, geschärfte Specs; `main` bis `ca92f19` (siehe Abschnitt 19), Variante `bau_coder_b` noch nicht gemessen.
- 11.–12.11. Claude Code, Chat „Roadmap-Paket Apps, Kern, Shell“: A5 bis A9 und A3 Team gebaut, gemergt, gepusht (`main` bis `5b7c530`), Fehler `server_aus` untersucht, Fix für `server_aus` auf Branch `fix-router-alive`, drei neue Skills `sedra-app-anlegen`, `sedra-paket-ablauf`, Sammelskript-Vorlage (siehe Abschnitt 18).
- 10.–11.11. Claude Code, Chat „KV-Pool, Team, Manager-Werkzeug, Wiederherstellungs-ZIP“: gemeinsamer KV-Pool, Team-Rezepte und Profil `team-35b`, Werkzeug `auftraege_verteilen` (Manager und Harness mit Karte), Register und Dashboard, Backup-Stand und Entwickler-ZIP mit Wiederherstellung (siehe Abschnitt 17).
- 10.11. Claude Code, Chat „Vorarbeiter: Specs, Postfach zum Coder, GPU-Messung“: Specs Fabrik-Control V2, Vorschau-Ausbau, Vorarbeiter-Kanal, Modellmenü, RAM freimachen; Postfach zum Coder (Pi); Prüfung von Commit `dcf8dde`; Messung der Grafikspeicher mit Monitor am Mainboard (siehe Abschnitt 16).
- 09.–10.11. Claude Code, Chat „n8n-Import, Ryzen-9-Tuning, Profile, Nachtlauf“: Import-Vorschau auf der Startseite, Tinas Workflow auf das lokale Modell, Messungen Threads/Lagen/MTP/Kanäle, Profile `bau`, `bau-1x80k`, `bau-4x32k`, alter Nachtlauf gelöscht, neuer Nachtlauf (siehe Abschnitt 15).
- 08.–09.11. Claude Code, Chat „Fabrik-Bau, Cloud-Modelle, Manager“: Factory SDK, Bau-Schleife, Berater, Fähigkeitstest, Manager mit Verfassung und Werkzeugen, Vorarbeiter-Kanal, Wissensquelle (siehe Abschnitt 13). Unterchats: nachtlauf-sedra-bau-berw (ausgesetzt), nachtlauf-sedra, neustart-sedra, k3-sedra, k3-nachricht, updater-uebergabe, tester-f05b-main, tester-main-verif.
- 08.–09.11. Claude Code, Chat „Nachtlauf SEDRA“ (Koordinator): F0-05C-Abgabe in `main` übernommen, Factory-Bau v5 und Wiederholung (nicht bestanden), Register-Notizen, Dashboard; Sitzung „Nachtlauf SEDRA: Bau überwachen, Dashboard abarbeiten“ (siehe Abschnitt 12).
- 05.–06.11. Claude Code, Chat „Prozess-Apps einspielen und überarbeiten“: Update 1.22.2, UIX der Prozess-Apps, Selbstabbild, F0-01 bis F0-04, Wissen K1/K2/K5, Skills; Unterchats „Updates einspielen und prüfen“ und „Aufräumen der Umgebung“ (siehe Abschnitt 11).
- 04.–05.11. Claude Code, Vorarbeiter-Sitzung „VORARBEITER“: One Sedra, Desktop Builder, Lernsystem, Cache-Messung (siehe Abschnitt 10).
- 31.10. Sedra Minimal USB-Stick Arbeitsumgebung (läuft); Sedra USB-Stick auf K:\ einrichten; SEDRA: minimale USB-Version auf K:\ einrichten (Worktree `claude/usb-stick-minimal-3c1b19`).
- 30.10. Test: Bonsai und Nemotron gleichzeitig (Worktree `claude/test-bonsai-nemotron-ac86cc`); Earth 2140 DOS-zu-Windows AI-Integration (archiviert); Start-Prompt für Seadra-Vorarbeiter (Vorarbeiter-Sitzung, startete die Harness-Sitzungen).
- 29.10. Harness Stufe 3 planen (G2, G3); C-Laufwerk Datenmüll aufräumen; Modelle zu KI-Daten hinzufügen; Harness-Shell Stufe 1 bauen.
- 28.10. Produktaktivierung Altersrestriktion; Sedra-Zusammenfassung für Studienkurs; Sedra master chat window error; 6h-Lauf auswerten, dann Nemotron-Test; Sedra-Projekt Zusammenfassung; Sedra: Kurs-Zusammenfassung und Arbeitsübersicht.
- 27.10. Projekt online gehen (anderes Projekt, `H:\WirschreibendeineBewerbung.de`).
- 26.10. S2.H5 Router-Haken, Werkstatt, Slots-Schnappschuss; E:\Sedra Umgebung: Index und Plan zum Zusammenlegen.
- 25.10. Umstiegsplan: Installation auf aktuellen Stand; Spec 2 Harness S2.H1/H3/H4a; Spec 7 Cloud-Auflagen; Spec 2 Modelle & Scheduler (Abgleich → G1).
- 24.10. Spec 7 Abnahmesatz und Goldsatz.
- 22.10. Spec 1 Harness C1, C2, H1–H5; Shell D bauen S4.3–S4.8; Spec 7 S7.1 Goldsatz und Messplan; Spec 3 Cloud & GateWay (→ G1).
- 21.10. PIPE-12 versteckte Tests schärfen; Spec 1 Bau-Specs → G3; Spec 1 Design → G2; Spec 0 Harness K0.7–K0.25, F1–F3; Shell D bauen S4.1, S4.2, S4.9; PROFIL-01/02 und PIPE-10.
- 20.10. Spec 4 Shell D Design → G2; PIPE-09 (ein Bau-Ort, Gleichlauf-Test); Pipeline PIPE-06/07, V1–V4, ANA-06/08/10; Linie L1–L3 Bauwerkzeuge.

**Coder-Manager (Chat, 19.11.):**
- 19.11. Claude Code, Chat „Coder-Manager: Übergabe, Testmanager, NIM-Modelltest“: Übergabe `52cb167`, Cloud-Modellliste, Modelltest Lauf 1 und 2 (Abschnitt 27). Unterchats: `translator-aufnahme-app` (Windows-Aufnahme-App für Kursgespräche), `wissensdatenbank-kleines` (Wissensdatenbank mit kleinem lokalen Modell).

**Hermes Agent Optimierung (Gruppe):** 28.10. Hermes-Einrichtung starten (`E:\HermesAgentOrdner\Hermes Arbeits ordner`).

Nur die Titel und Orte der Sitzungen sind hier erfasst. Inhalte einzelner Sitzungen stehen im jeweiligen Verlauf oder in den Berichten unter `docs/` (zum Beispiel `BAUBERICHT_*`, `docs/UEBERGABE_CLOUD_2026-10-29.md`).

## 14. Nachbesprechung 09.11.2026: Factory-Bau v5 und Manager (4 W)

**Was war geplant:** Factory SDK Grundlage v5 in vier Stufen (S1 bis S4) durch die Bau-Schleife bauen. Dazu den Manager mit Verfassung, Gesetzen, Werkzeugen und Journal aufbauen und seine Werkzeuge über die Harness ausführen.

**Was ist passiert (belegt):**
- Lauf v4 (08.11., 21:24) endete mit `BAU_ENDE exit=127`. Lauf v5 (08.11., 21:45 bis 21:53) scheiterte in Stufe 2 am Hidden-Test. Die Wiederholung mit vier Versuchen am 08.11. scheiterte ebenfalls. Ursache: Der Coder verwendete ein erfundenes task_run-Schema, weil die Schemata nicht im Arbeitsbereich lagen. Quelle: Abschnitt 12 und 13 dieser Datei.
- Spec v5 (`4270d70`) mit Regelblättern und 35 Negativfällen. Lauf v5 am 09.11.: S1 bestanden (11:16, 2. Versuch), S2 bestanden (11:27), S3 bestanden (13:04, 2. Versuch). S4 startete um 13:04. Der Agent meldete um 13:12 nach 33 Aufrufen in 453 s. S4 bestanden um 13:28:05 (Kandidat `attempt_01_20261109_132805`). Danach „alle Stufen S1 bis S4 bestanden“ und Produktprüfung ok um 13:28:12, Bericht `runtime_data\produktbericht_20261109_132812.md`. Quelle: `runtime_data\bau_schleife_status.log`, `devvm_build_factory_sdk_grundlage_v5_2026-11-09_130433.log`. Noch nicht in `main` übernommen; die Übernahme braucht die Freigabe des Captains.
- Im S4-Log steht zu Beginn `S0 connection check: coder.local_primary missing`. Der Lauf ging trotzdem weiter. Ob das ein Fehlalarm ist, ist nicht geprüft.
- Manager gebaut (`42cd72a`, `340f159`): Verfassung, Gesetze, Journal, elf Werkzeuge. Berater einmal erfolgreich (4 s). Harness-Werkzeuge noch nicht über den Manager angeschlossen. Verfassung noch nicht vom Captain bestätigt.
- Die Angabe „Bau bestanden“ in Abschnitt 13 gilt für Factory SDK 1 (`cd5b774`). Der Lauf v5 ist nicht abgeschlossen.

**Wie können wir es besser machen:**
1. Vor jedem Coder-Lauf prüfen, dass Schemata und Referenzdateien im Arbeitsbereich liegen. Fehlen sie, startet der Lauf nicht.
2. Den Vorlauf-Fehler `coder.local_primary missing` klären, bevor der nächste Lauf startet.
3. Manager-Werkzeuge erst freigeben, wenn die Verfassung bestätigt und die Harness-Anbindung getestet ist.
4. Eine Aussage über Ergebnisse nur mit Beleg (Log, Commit, Pfad). Sonst „nicht geprüft“.
5. Die beiden offenen Verfassungsfragen klären: Rolle „Planer“ und Schutz personenbezogener Daten in den Gesetzen.

**Was lernen wir:**
- Ein Fehlschlag des Modells war oft ein Eingabefehler: Fehlende Vorgaben führten zu erfundenen Strukturen. Zuerst die Eingabe prüfen, dann das Modell wechseln.
- Ein Bau gilt erst als bestanden, wenn alle Stufen bestanden und der Produktbericht vorliegt.
- Regeln gehören in den Code, nicht nur in den Text. Die Gesetze prüfen heute den Aufgabentyp, nicht den Inhalt.
- Cloud-Modelle lehnen Werkzeugaufrufe ab (siehe Abschnitt 13).
