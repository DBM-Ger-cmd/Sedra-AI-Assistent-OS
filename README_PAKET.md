# SEDRA – Entwickler-Paket: Build 26 / v1.23.0 (Kandidat)

Kandidat-Stand vom 19.12.2026 aus dem Branch `build/build26-v1.23` (Basis `main @ f82fc092`, 19.11.).
**Nicht abgenommen, nicht getaggt** – Merge nach main, Tag `v1.23.0` und Push erst mit dem Ja des
Captains (Rezept: `docs/BETRIEB.md`, Abschnitt „Release"). Das Vorgänger-Paket war Build 25 vom
19.10.2026 (frühere Fassung dieses README in der Git-Historie; Beschreibung dort und in
`docs/BUILD_20_FEINSCHLIFF_2026-10-19.md`).

Enthalten: alle versionierten Dateien des Repositorys im Release-Stand – damit der unter „Nach
1.22.0" dokumentierte Entwicklungsstand (u. a. Host-Isolation der Tests, relative Ordner unter
macOS/Linux, Coder-Ausbau und Ketten, Engine b12359 als Standard, Hardware-Dashboard) – sowie
BUILD.txt (Build 26, v1.23.0) und dieses README.

**Nicht enthalten** (Auslassregeln in `runtime/benchmarks/make_build.py`): Modelle (*.gguf),
llama.cpp-Engine, `runtime/.venv` und `runtime/portable`, lokale Konfiguration (`local_config`,
`runtime/config/local_paths.yaml`), Laufzeitdaten (`runtime_data`, `workspace`), Git-Historie,
Archivordner, Token- und Geheimnisdateien und alle Zip-Dateien.

Prüfsummen: `PACKAGE_CHECKSUMS.sha256` im Zip (eine Zeile pro Datei). Der Hash des Zips selbst
steht in der Abgabe-Notiz unter `KOORDINATION_SEDRA\05_ABGABEN\2026-12-19_BUILD26_v1.23.0\`.
Updater-Manifest: `release/MANIFEST.sha256` (aus dem Release-Commit erzeugt; gilt nur für den
getaggten Stand, nicht für den Arbeitsstand von main).