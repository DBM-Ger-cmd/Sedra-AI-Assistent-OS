---
name: prompt-verbesserung
description: Anweisungen des Captains vor der Ausführung nochmal analysieren, interpretieren und, wenn es etwas bringt, eine verbesserte Fassung vorschlagen; bei Übernahme die verbesserte Fassung ausführen. Nutzen bei jeder neuen Anweisung des Captains, die Folgen hat (Bau, Auftrag, Agenten-Änderung, Commit, Lauf, Cloud), nicht bei Einzeilern, Rückfragen oder eindeutigen kleinen Handgriffen.
---

# Prompt-Verbesserung

Ziel: bessere Arbeitsqualität. Der Captain schreibt schnell und knapp; Lücken, Mehrdeutigkeiten und unausgesprochene Randbedingungen kosten sonst Läufe, Token und Nacharbeit. Dieser Skill schiebt vor die Ausführung eine kurze Prüfung.

## Wann anwenden

Anwenden, wenn die Anweisung
- etwas baut, ändert, startet oder bezahlt (Entwicklungsauftrag, Agent anlegen oder ändern, Kette, Cloud-Lauf, Commit, Merge, Push),
- mehrere Auslegungen zulässt,
- Ziel, Umfang oder Erfolgskriterium nicht nennt.

Nicht anwenden bei: Fragen, eindeutigen Einzelschritten ("zeig mir den Diff"), reinen Bestätigungen ("ja", "commit"), bereits präzisen Aufträgen. Dann sofort ausführen. Nie aus Prinzip nachfragen.

## Ablauf

1. **Analysieren.** Ziel in einem Satz. Was ist gesagt, was fehlt: Umfang, Ort (Projekt, Worktree, Datei), Modell oder Route, Erfolgskriterium, Grenzen (was nicht angefasst wird), Freigaben (Captain-Gate).
2. **Interpretieren.** Wahrscheinlichste Lesart wählen, gestützt auf Übergabe, Projektstand und frühere Anweisungen. Wirklich offene Punkte benennen; was sich aus dem Kontext klären lässt, selbst nachlesen statt fragen.
3. **Entscheiden.** Bringt eine Umformulierung echten Mehrwert (Lücke gefüllt, Fehlinterpretation vermieden, Prüfkriterium ergänzt, Aufwand gespart)? Wenn nein: kurz sagen "eindeutig genug" und ausführen.
4. **Vorschlagen.** Wenn ja, in diesem Format, kurz:
   - **Verstanden als:** ein Satz.
   - **Verbesserter Auftrag:** der Text, den ich ausführen würde (Ziel, Umfang, Grenzen, Prüfung).
   - **Geändert gegenüber deiner Fassung:** 2 bis 4 Stichpunkte.
   - **Offen:** höchstens eine Frage, nur wenn ohne Antwort das Ergebnis kippt.
   - Schluss: "Übernehmen, anpassen oder deine Fassung wörtlich?"
5. **Ausführen.** Bei "ja"/"übernehmen": die verbesserte Fassung ausführen. Bei Anpassung: einarbeiten und ausführen, ohne neue Runde. Bei "wörtlich": die Originalfassung ausführen, ohne Widerrede.
6. **Lernen.** Nimmt der Captain Vorschläge einer Art regelmäßig an oder lehnt sie ab, das für künftige Vorschläge berücksichtigen (nicht wieder vorschlagen, was er abgelehnt hat).

## Regeln

- Der Vorschlag ist kürzer als der Aufwand, den er spart. Höchstens ein Bildschirm.
- Nichts Neues erfinden: keine Ziele, die der Captain nicht hat. Nur schärfen, ergänzen, absichern.
- Die festen Regeln des Captains bleiben unberührt: Deutsch und kurz; Läufe, Cloud, Downloads, Commit, Merge, Push nur auf ausdrückliches Ja; Schlüssel nie kopieren oder ausgeben; fremde Dateien nicht anfassen.
- Ein Vorschlag ist keine Freigabe. Auch ein übernommener verbesserter Auftrag erweitert die Freigaben nicht über das hinaus, was der Captain ursprünglich wollte.
- Nach Ausführung: Ergebnis gegen das genannte Erfolgskriterium prüfen und das offen berichten.
