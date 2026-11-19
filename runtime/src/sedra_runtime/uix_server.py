from __future__ import annotations

import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import hashlib
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser

import yaml

from . import factory_lesen
from . import coder_lesen
from . import coder_agent
from . import coder_agenten
from . import coder_bausteine
from . import coder_werkzeuge
from . import coder_kette
from . import coder_manager
from . import coder_speichern
from . import coder_verwalten
from . import coder_zustand
from . import uix_diag
from .models import gpu_preflight
from .jobs.job_supervisor import FINAL_STATES, JobError
from .core.mission import ALLOWED
from .core.errors import InvalidTransition
from .core.util import atomic_write_bytes, atomic_write_json, load_json, utcnow
from .local_switches import ALLOWED as SWITCH_ALLOWED, LocalSwitches
from . import cloud_settings, labor_runs
from .cloud_settings import CloudKeyStore
from .models.role_routing import RoutingConfig
from .jobs.rework_watch import ReworkWatch
from .models.model_loader import LoadError
from .jobs.testlab import TestLab, default_path
from .runtime import SedraRuntime

INSTALLATION = Path(__file__).resolve().parents[3]     # das Programmverzeichnis (runtime/src/sedra_runtime/..), Ziel der Updates


def quelle_pruefen(payload):
    """Der Ordner eines Imports, bevor irgendetwas gelesen wird. Liefert (Art, Ordner) oder wirft einen Satz mit dem nächsten Schritt.
    Eigener Schritt, damit der Import einheitlich prüft (Auftrag AUFTRAG_EINHEITLICHER_IMPORT_2026-10-16, Abschnitt 3.1)."""
    p = payload if isinstance(payload, dict) else {}
    kind = str(p.get('kind') or '').strip()
    if kind not in ('tool', 'shell'):
        raise ValueError('Bitte zuerst wählen, ob es eine Shell oder ein Werkzeug ist.')
    source = str(p.get('source') or '').strip()
    if not source:
        raise ValueError('Bitte den vollständigen Ordnerpfad eingeben, zum Beispiel D:\\Shells\\meine-shell.')
    folder = Path(source)
    if not folder.is_absolute() or '..' in folder.parts:
        raise ValueError('Der Ordnerpfad muss vollständig sein und darf kein „..“ enthalten, zum Beispiel D:\\Shells\\meine-shell.')
    if not folder.is_dir():
        raise ValueError(f'Dieser Ordner gibt es nicht: {folder}. Pfad prüfen oder den Ordner über den Dialog wählen.')
    if not (folder / f'{kind}.yaml').is_file():
        raise ValueError(f'In diesem Ordner fehlt die Datei {kind}.yaml. Ohne sie gibt es nichts zu importieren.')
    return kind, folder
from . import local_paths
from .desk import freigabeklasse, systemdialog
from .desk.bestaetigung import Bestaetigungen, BestaetigungFehler
from .models import model_add
from .chat_tools import ChatTools
from .devenv.model_tools import run_tool_loop
from .uix_library import LibraryDesk
from .desk import actions as desk_actions
from .desk import builtin_kinds as desk_builtin_kinds
from .desk import extensions as desk_extensions
from .desk import gated as desk_gated
from .desk import kinds as desk_kinds
from . import uix_clients
from .desk import boundaries as desk_boundaries
from .desk import vorgabe as desk_vorgabe
from .desk import gateway as desk_gateway
from .desk import install as desk_install
from .desk import herkunft as desk_herkunft
from .desk import app_speicher, app_update, berechtigung as app_berechtigung, rechte_diff as app_rechte_diff
from .desk.gateway import check_tool
from .desk import gate_texte as desk_gate_texte
from .desk.shell_regeln import pruefe_einbau
from .desk import intents as desk_intents
from .desk import decisions as desk_decisions
from .desk import registry as desk_registry
from .desk import live as desk_live
from .desk import objects as desk_objects
from .desk.events import EventStream, Poller
from .desk.gateway import Gateway


def _compact_mission(m):
    route = ((m.get('routing') or {}).get('route') or {})
    # SPEC_UIX_STUFE6 §2.5 (S6-E3): eine Definition von „offen“ für Baum, Aufgaben, Leiste und Arbeitsplatz. Ein Freigabe-Antrag
    # (desk/gated.py) ist keine Aufgabe – er steht im Posteingang und ist nach der Entscheidung weg.
    antrag = bool((m.get('context') or {}).get('gated_request'))
    status, phase = m.get('lifecycle', {}).get('status'), m.get('lifecycle', {}).get('phase')
    return {
        'antrag': antrag,
        'offen': status == 'active' and (phase or '') not in ('COMPLETE', 'FAILED') and not antrag,
        'mission_id': m.get('identity', {}).get('mission_id'),
        'created_at': m.get('identity', {}).get('created_at'),
        'mission_class': m.get('identity', {}).get('mission_class'),
        'intent': m.get('captain_intent', {}).get('original'),
        'objective': m.get('objective', {}).get('current'),
        'phase': m.get('lifecycle', {}).get('phase'),
        'status': m.get('lifecycle', {}).get('status'),
        'risk': m.get('risk', {}).get('level'),
        'pending_gates': len(m.get('human_gates', {}).get('pending', [])),
        # the Deck shows the gates and the sea chart without loading the whole record (Build 6)
        'gates': [{'gate_id': g.get('gate_id'), 'action': (g.get('request') or {}).get('exact_action'), 'targets': (g.get('request') or {}).get('targets', []),
                   'risks': (g.get('request') or {}).get('risks', []), 'rollback': bool((g.get('request') or {}).get('rollback_available')),
                   'request_digest': (g.get('request') or {}).get('request_digest')}
                  for g in m.get('human_gates', {}).get('pending', []) if isinstance(g, dict)],
        'steps': [str(st.get('description') or st.get('action') or st.get('id') or '') for st in ((m.get('plan') or {}).get('steps') or []) if isinstance(st, dict)][:12],
        'steps_done': len(((m.get('execution') or {}).get('results') or [])),
        # ARTIFACT_ONLY heißt: nur ein Plan-Artefakt, nichts ausgeführt – die Oberfläche darf das nicht „fertig“ nennen
        'qualification': (m.get('result') or {}).get('qualification'),
        'skills': [x.get('id') for x in route.get('skills', [])],
        'tools': [x.get('id') for x in route.get('tools', [])],
        'topic_gaps': route.get('topic_gaps', []),
    }


# AM0-04 (SPEC_APPS_v1_AM0_G2 §4): die Rahmenseite eines abgeschotteten Werkzeugs darf den Server nicht anfragen (connect-src none), nichts absenden,
# nichts einbetten, keine Worker – sie lädt nur ihre eigenen Dateien. `style-src 'unsafe-inline'` bleibt, weil Werkzeuge `style=` setzen.
RAHMEN_CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'none'; "
              "form-action 'none'; frame-src 'none'; worker-src 'none'; base-uri 'none'; frame-ancestors 'self'")
_KETTEN_INIT = threading.Lock()          # schützt nur das erstmalige Anlegen des Ketten-Zustands eines Hubs (coder_ketten_neu)


class _CoderLauf(dict):
    """Eine laufende Frage der Coder-Agenten: Stand, bisheriger Text und das Stopp-Zeichen. `on_delta` bekommt jedes Teilstück des lokalen Modells."""
    class Stopp(RuntimeError):
        """Geworfen aus on_delta, damit der Adapter die Verbindung schließt (der Server hört auf zu rechnen)."""

    def __init__(self, kennung, agent):
        super().__init__(id=kennung, agent=agent, status='laeuft', text=[], denken=[0], out=None, abbruch=threading.Event())

    @property
    def abbruch(self):
        return self['abbruch']

    def on_delta(self, kanal, stueck):
        if self['abbruch'].is_set(): raise _CoderLauf.Stopp('stopp')
        if kanal == 'antwort': self['text'].append(str(stueck))
        elif kanal == 'denken': self['denken'][0] += len(str(stueck))


class UIXHub:
    def __init__(self, project_root: Path, architecture_root: Path):
        self.project_root = Path(project_root).resolve()
        self.architecture_root = Path(architecture_root).resolve()
        self.runtime = SedraRuntime(self.project_root, self.architecture_root)
        try:
            self._initialize_services()
        except BaseException as exc:
            # The runtime has been created, but the desktop did not finish.
            # Release its resources without hiding the startup error.
            try:
                self.runtime.close()
            except Exception as cleanup_exc:
                exc.add_note(f'Runtime cleanup after UIX init failed: {type(cleanup_exc).__name__}')
            raise

    def _initialize_services(self):
        self.boot_state = self.runtime.boot()
        self.lock = threading.RLock()
        from .projects import ProjectRegistry
        self.projects = ProjectRegistry(self.runtime)
        # Models put on the GPU from the UIX follow the TESTLAB rule: the shared GPU lease is held for as long as the model is loaded.
        self.lab = TestLab(default_path(self.project_root))
        self.model_lock = threading.Lock()
        self._routing_boot = self._routing_values()           # the routing overlay as this process started with it
        self._switch_boot = {s: dict(v) for s, v in self.runtime.switches.values.items()}     # what this process started with
        self.sync_guard_mode()                                # Build 16: Schärfe des Inhaltsschutzes aus dem Modus des Projekts
        self._run = subprocess.run       # replaced in tests: no real PowerShell / taskkill / nvidia-smi
        self.gpu_token = None
        self._beat_stop = None
        self.library = LibraryDesk(self)                     # Bibliothek window: own capabilities, imported libraries, the Captain's own skills
        # The desk (Build 7): manifests and allowlist for the desktop modules, one decision list, one event stream instead of a poll per window.
        self.gateway = Gateway(self.project_root)
        self.gateway.entwicklung = self.runtime.switches.apply('entwicklung', 'enabled', False) is True    # Stufe 6 (S6-E4)
        from .harness.oberflaeche import Oberflaeche                                   # O3 G2: Abnahme vor Wirkung – nur dieser Betriebsserver liest den Zurückhalte-Stand
        self.oberflaeche = Oberflaeche(self.project_root / 'runtime_data' / 'harness' / 'oberflaeche', Path(__file__).resolve().parent / 'uix',
                                       audit=lambda e, p: self.runtime.audit.append(e, component='harness', payload=p))
        self.gateway.app_berechtigung = self.runtime.switches.apply('app_berechtigung', 'enabled', False) is True    # AM3, Standard aus
        from .desk.dienste import Dienste, KIND_DIENST                                  # AM4: Dienst-Apps; der Port kommt, sobald der Server hört
        self.dienste = Dienste(self.project_root, 0, audit=lambda e, p: self.runtime.audit.append(e, component='desk', payload=p))
        self.dienste_an = self.runtime.switches.apply('dienste', 'enabled', False) is True               # Standard aus
        from .desk import richtlinie as desk_richtlinie                               # AM7: die Richtlinie des Betreibers (Betriebsart A); Schalter betrieb_unternehmen, Standard aus
        self.betrieb_an = self.runtime.switches.apply('betrieb_unternehmen', 'enabled', False) is True
        self.richtlinie = desk_richtlinie.Richtlinie()
        if self.betrieb_an:
            self._richtlinie_laden()
        self.zugang_an = self.runtime.switches.apply('zugang_berechtigung', 'enabled', False) is True    # Standard aus (Übergang)
        self.gateway.herkunft_pruefen = self.runtime.switches.apply('herkunft_pruefen', 'enabled', True) is not False    # AM0-02
        self.gateway.melden = self._herkunft_melden
        self.events = EventStream()
        self.poller = Poller(self, self.events)
        # Gedächtnis der Oberfläche (SPEC_DOCK_OHNE_NEUAUFBAU_v1 §9.2, §10): Arbeitsstand, Ablage der Werkzeuge, Gesprächsverlauf.
        # Nur im Speicher dieses Prozesses – übersteht Neuladen und Shell-Wechsel, nicht den Neustart der Runtime.
        from .desk.arbeitsstand import Gedaechtnis
        self.gedaechtnis = Gedaechtnis()
        # Spec 0 (D1): Objekttypen und Verben stehen im Register. Die Erweiterungen docken einmal hier an, danach ist es zu –
        # über eine Anfrage kommt kein Typ dazu. Ein neuer Anwendungsfall ist ein Modul in desk/extensions.MODULES, keine Zeile hier.
        self.kinds = desk_builtin_kinds.new_registry()
        self.extensions = desk_extensions.load(self.kinds, self, desk_extensions.MODULES, audit=self._desk_audit)
        from .harness import antraege as harness_antraege               # Stufe 5: Katalog und Grenzen nur über einen Antrag mit Gate
        harness_antraege.registrieren(self.kinds)
        from .desk import dienste as desk_dienste                        # AM4-06: der Start eines Dienstes ist ein Antrag mit Gate
        desk_gated.register_applier(desk_dienste.KIND_DIENST, desk_dienste.anwenden, registry=self.kinds)
        self.kinds.freeze()
        try:                                                                       # AM8-07: Verben ohne Wirkungsklasse werden beim Start gemeldet (nur Anzeige, nichts wird verweigert)
            fehlend = desk_actions.ohne_wirkungsklasse(self.kinds.table())
            if fehlend:
                self.runtime.audit.append('WIRKUNGSKLASSE_FEHLT', component='desk', payload={'verben': fehlend[:40]})
        except Exception:
            pass
        self._extensions_started = None
        # Harness-Shell (SPEC_HARNESS_SHELL_v1 Stufe 1): Sitzungen, Antwort-Strom, Schleife – eigene Sperren, nie self.lock (K3)
        from .harness.api import HarnessApi
        self.harness = HarnessApi(self)
        try:
            self.harness.startbericht_pruefen()                                  # O3 G6-01: Bericht über Programmdateien, die die Harness geändert hat
        except Exception:                                                        # der Start darf nie an einem Bericht scheitern
            pass
        self._aufbewahrung()                                                     # AM7-18: Aufbewahrung der Richtlinie (höchstens einmal je 24 Stunden)
        self.bestaetigungen = Bestaetigungen()          # G9: Freigaben der Klasse H aus der Seite warten hier auf ein Ja außerhalb des Browsers
        sup = getattr(self.runtime, 'job_supervisor', None)
        if sup is not None:
            sup.in_use_extra = self.harness.modelle_in_gebrauch       # P0 M2 (1.11.): laufende Harness-Antworten halten ihr Modell (evict_idle)

    def _desk_audit(self, event, payload):
        self.runtime.audit.append(event, component='desk', payload=payload)

    def start_extensions(self):
        """Der Takt der Erweiterungen (z. B. der Herzschlag der Orchestrierung) läuft, solange die Oberfläche läuft – einmal je Hub."""
        if self._extensions_started is None:
            self._extensions_started = desk_extensions.start(self, self.extensions, audit=self._desk_audit)
        return self._extensions_started

    def status(self):
        rt = self.runtime
        return {
            'system_state': 'READY' if rt.observability.overall() == 'HEALTHY' else 'SAFE_MODE',
            'health': rt.observability.report(),
            'project': {
                'name': self.project_root.name,
                'path': str(self.project_root),
            },
            'tools': rt.tools.list(),
            'capability_router': {
                'healthy': rt.capability_router.health(),
                'skills': len(rt.registry.skills),
                'topics': len(rt.capability_router.topic_catalog()),
            },
            'hardware': rt.hardware.to_dict(),
            'hardware_manager': {
                'capabilities': rt.hardware_manager.capabilities(),
                'profile_state': rt.hardware_manager.state_record(),
            },
            'development_environment': rt.sandbox.doctor(),
            'recommended_model_profile': rt.recommended_model_profile,
            'model_runtimes': rt.model_router.status(check_health=False),
            'portable_model_runtime': rt.model_runtime.status(),
            'self_development': rt.self_development.view(),
        }

    def missions(self):
        return [_compact_mission(m) for m in self.runtime.missions.list()]

    # ---- the desk (Build 7): one list of decisions, one snapshot the event stream watches, the strip's instruments
    # ---- G9/G10 (SPEC_APPS_v1_O3PLUS_G9_G2): die eine Tür für Freigaben aus der Seite
    def _freigabe_ausserhalb(self):
        switches = getattr(self.runtime, 'switches', None)
        return not (switches is not None and switches.apply('freigabe_ausserhalb', 'enabled', True) is False)

    def freigabe_tuer(self, art, id, weg, binding, ausfuehren, *, kanal='seite', titel='', beschreibung='', aktuell=None):
        """Führt `ausfuehren()` aus – außer die Antwort ist Klasse H und kommt über die Seite: dann wartet sie auf den Systemdialog oder die
        Konsole (G9-02). Jede erteilte Freigabe steht mit Kanal im Audit (G10-01)."""
        kl = freigabeklasse.klasse(art, weg, binding)
        if kanal == 'seite' and kl == freigabeklasse.H:
            if self._freigabe_ausserhalb():
                text = freigabeklasse.text(art, id, weg, titel, beschreibung)
                bid = self.bestaetigungen.anlegen(art=art, id=id, weg=weg, binding=binding, text=text, ausfuehren=ausfuehren, aktuell=aktuell)
                dialog = systemdialog.zeigen('SEDRA – Freigabe bestätigen', text + f'\n\nKennung {bid}', lambda ja, b=bid: self._dialog_antwort(b, ja))
                self.runtime.audit.append('FREIGABE_WARTET', component='desk', payload={'art': art, 'id': str(id)[:120], 'weg': weg, 'bestaetigung': bid, 'dialog': dialog})
                self.events.publish('freigabe.wartet', {'bestaetigung': bid, 'art': art, 'id': str(id)[:120]})
                raise BestaetigungFehler(f'wartet_auf_bestaetigung: Diese Freigabe (Klasse H) bestätigst du außerhalb des Browsers – im Fenster von SEDRA'
                                         f'{"" if dialog else " (hier nicht verfügbar)"} oder mit „FREIGABE.bat freigeben {bid}“. Kennung {bid}.')
            self.runtime.audit.append('FREIGABE_KLASSE_H_AUS_DER_SEITE', component='desk', payload={'art': art, 'id': str(id)[:120], 'weg': weg})   # G9-11: Schalter aus
        out = ausfuehren()
        if weg not in freigabeklasse.IMMER_N:
            self.runtime.audit.append('FREIGABE_ERTEILT', component='desk', payload={'art': art, 'id': str(id)[:120], 'weg': weg, 'klasse': kl, 'kanal': kanal})
        return out

    def freigabe_bestaetigen(self, bid, ja, kanal):
        """Antwort außerhalb des Browsers (Systemdialog oder Konsole) auf eine wartende Freigabe (G9-02, G9-07)."""
        if kanal not in ('systemdialog', 'konsole'):
            raise ValueError('kanal_unbekannt')
        if not ja:
            self.bestaetigungen.verwerfen(bid)
            self.runtime.audit.append('FREIGABE_AUSSERHALB_ABGELEHNT', component='desk', payload={'bestaetigung': str(bid)[:20], 'kanal': kanal})
            return {'status': 'abgelehnt', 'bestaetigung': bid, 'hinweis': 'Die Entscheidung bleibt offen.'}
        b = self.bestaetigungen.nehmen(bid)
        out = b['ausfuehren']()
        self.runtime.audit.append('FREIGABE_ERTEILT', component='desk', payload={'art': b['art'], 'id': str(b['id'])[:120], 'weg': b['weg'], 'klasse': 'H',
                                                                               'kanal': kanal, 'bestaetigung': bid})
        self.events.publish('decision.answered', {'id': b['id'], 'kind': b['art'], 'way': b['weg']})
        return {'status': 'bestaetigt', 'bestaetigung': bid, 'ergebnis': out}

    def _dialog_antwort(self, bid, ja):
        try:
            self.freigabe_bestaetigen(bid, ja, 'systemdialog')
        except Exception as exc:
            self.runtime.audit.append('FREIGABE_DIALOG_FEHLER', component='desk', payload={'bestaetigung': bid, 'fehler': str(exc)[:200]})

    def freigabe_offen(self, payload=None):
        """POST /api/freigabe/offen – nur mit dem Token der Konsole (G9-07, G9-08)."""
        return {'offen': self.bestaetigungen.offen()}

    def freigabe_konsole(self, payload):
        """POST /api/freigabe/bestaetigen {id, antwort: ja|nein} – nur mit dem Token der Konsole."""
        antwort = str((payload or {}).get('antwort') or '')
        if antwort not in ('ja', 'nein'):
            raise ValueError('antwort_ja_oder_nein')
        return self.freigabe_bestaetigen(str((payload or {}).get('id') or ''), antwort == 'ja', 'konsole')

    # Seiten-Routen, die heute ohne Gate etwas der Klasse H tun (Befund N6, E12): dieselbe Tür
    def approve_gate_seite(self, payload):
        mid, gid = str((payload or {}).get('mission_id') or ''), str((payload or {}).get('gate_id') or '')
        return self.freigabe_tuer('gate', f'gate:{gid}', 'einmal', {'mission_id': mid, 'gate_id': gid}, lambda: self.approve_gate(payload),
                                  titel='Missions-Gate freigeben', beschreibung=f'Mission {mid}', aktuell=lambda: self._gate_offen(mid, gid))

    def _gate_offen(self, mid, gid):
        try:
            m = self.runtime.missions.load(mid)
        except Exception:
            return None
        return {'mission_id': mid, 'gate_id': gid} if any(g.get('gate_id') == gid for g in m['human_gates']['pending']) else None

    def route_tuer(self, art, payload, ausfuehren, titel):
        """Eine Route ohne eigenes Gate hinter der Tür (N6): gebunden an genau diese Nutzlast."""
        return self.freigabe_tuer(art, art, 'einmal', {'nutzlast': freigabeklasse.nutzlast_hash(payload)}, ausfuehren, titel=titel)

    def coder_agenten_seite(self, payload):
        return self.route_tuer('route:coder_agenten', payload, lambda: self.coder_agenten_neu(payload), 'App Coder: eigenen Agenten anlegen')

    def coder_ketten_seite(self, payload):
        return self.route_tuer('route:coder_ketten', payload, lambda: self.coder_ketten_neu(payload), 'App Coder: Agentenkette starten oder stoppen')

    def coder_antworten_seite(self, payload):
        """Start einer Frage im Hintergrund: dieselbe Stelle und dieselbe Tür wie `/api/uix/coder/agent`. Der Stopp verengt nur und geht nie durch die Tür."""
        if isinstance(payload, dict) and payload.get('stopp') is True: return self.coder_antworten_neu(payload)
        return self.route_tuer('route:coder_agent', payload, lambda: self.coder_antworten_neu(payload), 'App Coder: Frage an ein Modell (Cloud möglich)')

    def coder_agent_seite(self, payload):
        return self.route_tuer('route:coder_agent', payload, lambda: self.coder_agent(payload), 'App Coder: Frage an ein Modell (Cloud möglich)')

    def coder_speichern_anwenden_seite(self, payload):
        return self.route_tuer('route:coder_speichern_anwenden', payload, lambda: self.coder_speichern_anwenden(payload), 'App Coder: freigegebene Änderung schreiben')

    def coder_verwalten_anwenden_seite(self, payload):
        return self.route_tuer('route:coder_verwalten_anwenden', payload, lambda: self.coder_verwalten_anwenden(payload), 'App Coder: freigegebene Ordner-Änderung ausführen')

    def guard_datenschutz_seite(self, payload):
        return self.route_tuer('route:guard_datenschutz', payload, lambda: self.guard_datenschutz(payload), 'Modus Datenschutz EU an/aus')

    def cloud_save_seite(self, payload):
        return self.route_tuer('route:cloud_save', payload, lambda: self.cloud_save(payload), 'Cloud-Einstellungen speichern')

    def cloud_key_seite(self, payload):
        pid = str((payload or {}).get('provider') or '')[:40]
        return self.route_tuer('route:cloud_key', payload, lambda: self.cloud_key(payload), f'API-Schlüssel für {pid or "einen Anbieter"} setzen')

    def cloud_module_model_seite(self, payload):
        p = payload or {}
        return self.route_tuer('route:cloud_module_model', payload, lambda: self.cloud_module_model(payload),
                               f'Modul {str(p.get("module") or p.get("modul") or "")[:40]} auf ein Cloud-Modell stellen')

    def candidate_seite(self, payload):
        op = str((payload or {}).get('operation') or '')
        if op in ('test', 'test-verify'):           # Tests eines Kandidaten ausführen (accept/rollback haben ihr eigenes Gate)
            return self.route_tuer('route:candidate_test', payload, lambda: self.candidate_operation(payload), f'Tests eines Kandidaten ausführen ({op})')
        return self.candidate_operation(payload)

    def decisions_view(self):
        """Every open decision in one shape: mission gates and the change requests of chat, Werkstatt and Bibliothek."""
        items = desk_decisions.collect(self.missions(), self._open_requests(), self._open_crossings(), self._content_decisions(), self._scheduler_decisions(),
                                       self.harness.entscheidungen(), berichte=self.harness.startbericht_liste())            # Harness-Shell Stufe 2: Freigabe-Karten (HS-22); O3 G6: Start-Bericht
        return {'items': items, 'summary': desk_decisions.summary(items)}

    def _scheduler_decisions(self):
        """Spec 2 (D2.8, D2.10): the model scheduler's questions (cloud offer, locked server); none while it is off."""
        sched = self._scheduler()
        try: return sched.decisions() if sched is not None else []
        except Exception: return []

    def _answer_scheduler(self, decision, way):
        """The Captain's answer to a scheduler question. Accepting a cloud offer only marks the job `cloud_offload_approved`: what that
        does is Spec 3."""
        sched = self._scheduler()
        if sched is None: raise ValueError('unknown_decision')
        out = sched.answer(decision['id'], way)
        if out.get('approved'):
            sup = getattr(self.runtime, 'job_supervisor', None)
            if sup is not None:
                try:
                    with sup.store.mutate(out['run_id']) as job: job['cloud_offload_approved'] = True
                except Exception: self.runtime.audit.append('SLOT_CLOUD_MARK_FAILED', component='uix', payload={'run_id': out['run_id']})
            self.runtime.audit.append('CLOUD_OFFLOAD_APPROVED', component='uix', payload={'run_id': out['run_id']})
        return out

    # ---- Build 16: der Inhaltsschutz (core/content_guard.py) – seine Entscheidungen, sein Modus, sein Zustand
    @property
    def content_guard(self):
        return getattr(self.runtime.model_router, 'content_guard', None)

    def _content_decisions(self):
        guard = self.content_guard
        return guard.decisions() if guard is not None else []

    def sync_guard_mode(self):
        """S5: der Modus des aktiven Projekts entscheidet die Schärfe. Nichts bestätigt = scharf (G-04, Ticket B6-G-01); Beobachten nur als
        bestätigter Modus des Projekts."""
        guard = self.content_guard
        if guard is None:
            return None
        try:
            view = self.boundaries_view()
        except Exception:
            view = {}
        mode = view.get('mode') if view.get('confirmed') else 'sandbox'      # G-04 (B6-G-01): nichts bestätigt = scharf
        if mode != guard.mode:
            guard.set_mode(mode)
            self.runtime.audit.append('SG_MODE_SET', component='content-guard', payload={'mode': guard.mode, 'project_id': view.get('project_id')})
        return guard.mode

    def guard_status(self, payload=None):
        """GET /api/guard/status – was das Werkzeug „schutz“ zeigt: Gruppen, Schärfe, Zählungen, die letzten Ereignisse. Kein Text."""
        guard = self.content_guard
        if guard is None:
            return {'enabled': False, 'note': 'Kein Inhaltsschutz in dieser Runtime.'}
        self.sync_guard_mode()
        view = self.boundaries_view()
        return {'enabled': True, **guard.status(), 'project_id': view.get('project_id'), 'confirmed': bool(view.get('confirmed')),
                'sentence': ('Sandbox: alle Regeln scharf.' if guard.mode == 'sandbox' else
                             'Beobachten: Funde werden gezählt und gezeigt; was den Rechner verlässt und der Grundschutz sind scharf.'),
                'limits': 'Pseudonymisierung ist keine Anonymisierung. Was mit welcher Rechtsgrundlage an einen Anbieter darf, entscheidet ihr – SEDRA zeigt und bindet die Entscheidung, es trifft sie nicht.'}

    def decide(self, payload):
        """Answer one decision the way it offers (§10.3). Approve, reject and apply stay the calls they were: the guard's
        once-only token and content binding are untouched; this only puts them behind one door."""
        did = str(payload.get('id') or '').strip()
        way = str(payload.get('way') or '').strip()
        items = self.decisions_view()['items']
        decision = next((d for d in items if d['id'] == did), None)
        desk_decisions.check_answer(decision, way)
        if decision['kind'] in ('harness_freigabe', 'harness_aufgabe'):          # die Harness hat ihre Tür in harness/api.beantworten (Karte und Posteingang)
            return self._decide_jetzt(decision, did, way, payload)
        # G9: Klasse H aus der Seite wartet auf ein Ja außerhalb des Browsers (SPEC_APPS_v1_O3PLUS_G9_G2 §3.2)
        return self.freigabe_tuer(decision['kind'], did, way, decision.get('binding'), lambda: self._decide_jetzt(decision, did, way, payload),
                                  titel=decision.get('title') or '', beschreibung=decision.get('describe') or '',
                                  aktuell=lambda: self._entscheidung_bindung(did, way))

    def _entscheidung_bindung(self, did, way):
        """Die Bindung einer offenen Entscheidung, solange sie diesen Weg noch anbietet – sonst None (G9-04)."""
        d = next((x for x in self.decisions_view()['items'] if x['id'] == did), None)
        return d.get('binding') if d is not None and way in (d.get('ways') or []) else None

    def _decide_jetzt(self, decision, did, way, payload):
        if decision['kind'] == 'boundary':
            crossing = self.open_crossings.get(did)
            if crossing is None:
                raise ValueError('unknown_decision')
            out = self._answer_crossing(crossing, way)
            self.events.publish('decision.answered', {'id': did, 'kind': 'boundary', 'way': way})
            return out
        if decision['kind'] in ('cloud_offload', 'slot_server'):
            result = self._answer_scheduler(decision, way)
            self.events.publish('decision.answered', {'id': did, 'kind': decision['kind'], 'way': way})
            return {'status': 'answered', 'id': did, 'way': way, 'result': result}
        if decision['kind'] == 'startbericht':                                    # O3 G6-03: nur zur Kenntnis, macht nichts gesehen
            result = self.harness.startbericht_gelesen()
            self.events.publish('decision.answered', {'id': did, 'kind': 'startbericht', 'way': way})
            return {'status': 'answered', 'id': did, 'way': way, 'result': result}
        if decision['kind'] in ('harness_freigabe', 'harness_aufgabe'):          # Harness-Shell Stufe 2/3 (HS-22): dieselbe Tür wie die Karte im Verlauf
            result = self.harness.beantworten(did.removeprefix('harness:'), way, payload.get('note'), ueber='posteingang')
            return {'status': 'answered', 'id': did, 'way': way, 'result': result}
        if decision['kind'] == 'content':
            result = self.content_guard.answer(did, way)
            self.events.publish('decision.answered', {'id': did, 'kind': 'content', 'way': way})
            return {'status': 'answered', 'id': did, 'way': way, 'result': result}
        mission_id, gate_id = decision['mission_id'], decision['gate_id']
        if decision['apply'] is None and desk_gated.applier(decision['kind'].removeprefix('request:')):    # Spec 1, D1.3.3 (G2-S1-09)
            out = desk_gated.decide(self, mission_id) if way == 'freigeben_und_anwenden' else desk_gated.reject(self, mission_id)
            self.events.publish('decision.answered', {'id': did, 'kind': decision['kind'], 'way': way})
            return {'status': 'answered', 'id': did, 'way': way, 'result': out}
        if way == 'ablehnen':
            out = self.reject_gate({'mission_id': mission_id, 'gate_id': gate_id})
            if decision['kind'] == 'request:gateway':
                vid = ((decision.get('binding') or {}).get('vorgang_id'))
                if vid:
                    try: self.gw.abgelehnt(vid)
                    except Exception: pass
        else:
            out = self.approve_gate({'mission_id': mission_id, 'gate_id': gate_id})
            if way == 'freigeben_und_anwenden':
                apply = {'/api/switch/apply': self.switch_apply, '/api/routing-config/apply': self.routing_apply,
                         '/api/model/add/apply': self.model_add_apply, '/api/library/custom/apply': self.library.custom_apply,
                         '/api/boundaries/apply': self.boundaries_apply, '/api/uix/install/apply': self.install_apply,
                         '/api/uix/trust/apply': self.trust_apply, '/api/uix/zugaenge/rechte/apply': self.zugang_rechte_apply, '/api/uix/apps/rechte/apply': self.apps_rechte_apply, '/api/gateway/apply': self.gateway_apply,
                         '/api/update/uebernehmen': self.update_uebernehmen, '/api/cloud/base-url/apply': self.cloud_base_url_apply}.get(decision['apply'])
                if apply is None:
                    raise ValueError('decision_cannot_be_applied')
                out = apply({'mission_id': mission_id})
        self.events.publish('decision.answered', {'id': did, 'kind': decision['kind'], 'way': way})
        return {'status': 'answered', 'id': did, 'way': way, 'result': out}

    # ---- Build 9: Vorhaben (Regel 8) – Gesprächsgegenstand, aus dem Aufgaben werden
    @property
    def intents(self):
        store = self.__dict__.get('_intents')
        if store is None:
            store = self.__dict__['_intents'] = desk_intents.Store(self.project_root)
        return store

    def intent_create(self, payload):
        """Ein Vorhaben anlegen. Ohne Gate – es wird nichts ausgeführt, es ist der Satz, um den es geht.
        Mit `stufen` (Liste) oder `vorlage` (Kennung aus GET /api/intent/vorlagen) bekommt es seine Stufen (19.10.2026)."""
        from .desk import vorhaben_vorlagen as vv
        project = self._active_project(payload.get('project_id'))
        stufen, vorlage = payload.get('stufen'), payload.get('vorlage')
        title, text = payload.get('title'), payload.get('text')
        if vorlage and vorlage != 'leer':
            v = vv.finde(vorlage)
            if v is None:
                raise ValueError('unknown_vorlage')
            stufen = stufen or v['stufen']
            title, text = title or v['titel'], text or v['satz']
        entry = self.intents.add(title, text, (project or {}).get('project_id'), utcnow(), stufen=stufen, vorlage=vorlage)
        self.runtime.audit.append('INTENT_CREATED', component='desk', payload={'id': entry['id'], 'title': entry['title'][:80],
                                                                                'stufen': len(entry.get('stufen') or [])})
        self.events.publish('tools.refresh', {})
        return entry

    def intent_vorlagen(self, payload=None):
        """GET /api/intent/vorlagen – die Vorlagen für Vorhaben mit Stufen. Nur Text, legt nichts an."""
        from .desk import vorhaben_vorlagen as vv
        return {'vorlagen': vv.liste()}

    def intent_to_task(self, intent_id, extra=None, stufe=None):
        """SEDRA macht aus dem Vorhaben eine Aufgabe: geplant, nicht ausgeführt – wie jede Aufgabe aus dem Gespräch.
        Mit `stufe` (Index) wird die Stufe zur Aufgabe: ihr Text ist der Auftrag, das Vorhaben der Rahmen; die Aufgabe hängt an der Stufe."""
        entry = self.intents.get(intent_id)
        if entry is None:
            raise ValueError('unknown_intent')
        stufen = entry.get('stufen') or []
        if stufe is not None:
            try:
                stufe = int(stufe)
            except (TypeError, ValueError):
                raise ValueError('unknown_stufe')
            if not 0 <= stufe < len(stufen):
                raise ValueError('unknown_stufe')
            s = stufen[stufe]
            text = f"{entry['title']} – Stufe {stufe + 1} von {len(stufen)}: {s.get('name')}. " + (str(extra or '').strip() or s.get('text') or '')
        else:
            text = (str(extra or '').strip() or entry['text'] or entry['title'])
        out = self.create_chat_mission({'intent': text[:400], 'project_id': entry.get('project_id')})
        mission_id = out['mission']['mission_id']
        self.intents.attach(entry['id'], mission_id, stufe=stufe)
        self.runtime.audit.append('INTENT_TASK_CREATED', component='desk', payload={'intent': entry['id'], 'mission_id': mission_id,
                                                                                     'stufe': stufe})
        return {'intent': entry['id'], 'mission_id': mission_id, 'mission': out['mission'], 'stufe': stufe}

    def _intent_object(self, entry):
        missions = {m['mission_id']: m for m in self.missions()}
        state, summary = desk_intents.state_of(entry, missions)
        obj = desk_objects.intent_object(entry, state, summary)
        obj['stufen'] = desk_intents.stufen_of(entry, missions)
        obj['vorlage'] = entry.get('vorlage') or ''
        if obj['stufen']:
            done = sum(1 for s in obj['stufen'] if s['state'] == 'fertig')
            cur = next((s for s in obj['stufen'] if s['current']), None)
            obj['summary'] = entry['title'] + f" – {done} von {len(obj['stufen'])} Stufen fertig" + (f" · jetzt: {cur['name']}" if cur else '')
            if state == 'noch keine Aufgabe':
                obj['state'] = 'offen'
        return obj

    # ---- Build 9: ein fremdes Modul einbauen (Vertrag §6 „Installation“, §7)
    INSTALL_ACTION = 'install_module'

    def install_request(self, payload):
        """Ein Modul zur Freigabe vorlegen: Manifest, jede Datei mit Hash, und was die Durchsicht gefunden hat.

        Geschrieben wird hier nichts. Der Ordner wird gelesen, geprüft und beschrieben; eingebaut wird er erst nach der Freigabe."""
        kind, folder = quelle_pruefen(payload)
        area = 'tools' if kind == 'tool' else 'shells'
        read = desk_install.read_module(folder, area)
        doc = yaml.safe_load((folder / (f'{kind}.yaml')).read_text(encoding='utf-8'))
        check = desk_gateway.check_tool if kind == 'tool' else desk_gateway.check_shell
        vorab = pruefe_einbau(kind, doc.get(kind) if isinstance(doc, dict) else None)      # AM0-06: eine fremde Shell kommt nur als Vorgabe durch das Gate
        if vorab:
            raise ValueError('Das Manifest wurde abgelehnt: ' + ', '.join(vorab) + '. Eine fremde Shell ist nur eine Vorgabe (vorgabe: in shell.yaml), ohne eigenen Code.')
        # Was durch das Gate kommt, hat nicht der Captain geschrieben: es ist COMMUNITY, egal was das Manifest behauptet.
        # Bis zum 15.10.2026 galt das Vertrauen aus der Datei – ein fremdes Modul mit `trust: CAPTAIN` hätte seine Schreibrouten
        # behalten. Gefunden mit der ersten externen Lieferung. Wer es hochstufen will, tut das bewusst in der Datei.
        if isinstance(doc, dict) and isinstance(doc.get(kind), dict):
            doc[kind]['trust'] = 'COMMUNITY'
        manifest, errors = check(doc, folder, 'local')
        if errors:
            raise ValueError('Das Manifest wurde abgelehnt: ' + ', '.join(errors)[:300] + '. Die Angaben in ' + kind + '.yaml korrigieren und erneut vorlegen.')
        update = None
        if kind == 'tool' and self.gateway.app_berechtigung and (self.project_root / 'local_config' / 'tools' / manifest['id'] / 'tool.yaml').is_file():
            update = self._app_update_vorbereiten(folder, manifest, read)                # AM3-13/14: gleiche id eines eingebauten Moduls = Update
        elif manifest['id'] in (self.gateway.tools() if kind == 'tool' else self.gateway.shells()):
            raise ValueError(f'Die Kennung „{manifest["id"]}“ ist schon vergeben (eingebaute {"Shell" if kind == "shell" else "Werkzeug"} oder früherer Import). '
                             f'Im Manifest eine andere id setzen oder die alte Fassung zuerst entfernen.')
        describe = (f'Update von „{manifest["name"]}“ ({manifest["id"]}) {update["von"]} → {update["nach"]} · {len(update["datei_diff"])} Datei(en) geändert, '
                    f'{sum(1 for r in update["rechte_diff"] if r["richtung"] == "neu")} Recht(e) neu, {sum(1 for r in update["rechte_diff"] if r["richtung"] == "entfallen")} entfallen · {desk_install.summary(read["findings"])}'
                    if update else f'Modul „{manifest["name"]}“ ({manifest["id"]}) einbauen · {len(read["files"])} Datei(en) · '
                    f'als COMMUNITY, Leserouten: {len(manifest["api"])} · {desk_install.summary(read["findings"])}'
                    + (' · bringt eigene Objekttypen: ' + ', '.join(manifest.get('own_types') or []) if manifest.get('own_types') else ''))
        binding = {'kind': kind, 'id': manifest['id'], 'source': str(folder), 'trust': manifest['trust'],
                   'files': read['files'], 'routes': manifest['api'], 'findings': read['findings'], 'describe': describe}
        if update:
            binding['update'] = update
        with self.lock:
            m = self.runtime.brain.create_mission(describe[:160], None, 'S1')
            self._guard_vor_gate(m, self.INSTALL_ACTION, f'{area}:{manifest["id"]}')
            gate = self.runtime.guard.create_gate(m['identity']['mission_id'], self.INSTALL_ACTION, f'{area}:{manifest["id"]}',
                                                  risks=desk_gate_texte.risiken(kind, manifest['api'], [f['flag'] + ' in ' + f['file'] for f in read['findings'][:6]])     # AM0-07
                                                  + ([f'Update {update["von"]} → {update["nach"]}: ' + ', '.join(d['art'] + ' ' + d['pfad'] for d in update['datei_diff'][:8])]
                                                     + [f'Recht {r["richtung"]}: {r["faehigkeit"]} (Stufe {r["stufe"]})' for r in update['rechte_diff'][:12]] if update else []),
                                                  rollback_available=True, request_binding=binding)
            m['human_gates']['pending'].append(gate)
            m['context']['install_request'] = binding
            self.runtime.missions.save(m)
        return self._remember('install', {'mission_id': m['identity']['mission_id'], 'gate': gate, 'binding': binding})

    def _guard_vor_gate(self, m, action, target):
        """Apps v1 AM0-08 (G3 S9): `create_gate` wertet keine Regel aus. Hier läuft die Auswertung des Guard für die Aktion vor dem Gate: ein BLOCK bricht ab (die Mission wird geschlossen,
        es entsteht kein Gate), sonst – CAPTAIN_REQUIRED, ebenso ein ALLOW, das jemand der Regel gäbe – geht es zum Gate; der Einbau und jede Rechte-Erhöhung brauchen immer den Captain.
        Das Audit bekommt so je Antrag eine Zeile mit der Regel (GR-039, GR-040)."""
        ergebnis = self.runtime.guard.evaluate(action, mission_id=m['identity']['mission_id'], target=target)
        if ergebnis['decision'] == 'BLOCK':
            m['lifecycle']['status'] = 'closed'
            self.runtime.missions.save(m)
            raise ValueError('guard_blocked:' + str(ergebnis.get('rule_id')))
        return ergebnis

    def install_apply(self, payload):
        """Nach der Freigabe: die Dateien kopieren – aber nur, wenn jede noch genau den Hash hat, der im Gate stand."""
        mission_id = str(payload.get('mission_id') or '').strip()
        if not mission_id:
            raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            binding = (m.get('context') or {}).get('install_request')
            token = (m.get('execution') or {}).get('approval_token')
            if not binding:
                raise ValueError('not_an_install_request')
            if not token:
                raise ValueError('captain_approval_required')
            area = 'tools' if binding['kind'] == 'tool' else 'shells'
            if not rt.guard.authorize(token, mission_id=mission_id, action=self.INSTALL_ACTION,
                                      target=f"{area}:{binding['id']}", request_binding=binding)['authorized']:
                raise ValueError('captain_approval_invalid')
            source = Path(binding['source'])
            for record in binding['files']:          # genau die Dateien, genau diese Fassung
                path = source / record['path']
                if not path.is_file() or desk_install.sha256(path) != record['sha256']:
                    raise ValueError('module_changed_since_the_request:' + record['path'])
            target = self.project_root / 'local_config' / area / binding['id']
            update = binding.get('update')
            if update:
                if not target.is_dir() or app_speicher.manifest_hash(target / 'tool.yaml') != update['alt_manifest_sha256']:
                    raise ValueError('app_changed_since_the_request')                       # die alte Fassung ist nicht mehr die, die das Gate sah
            elif target.exists():
                raise ValueError('module_id_already_installed')
            # Erst daneben bauen, dann an seinen Platz rücken: bricht etwas ab, bleibt kein halbes Modul liegen, das beim
            # nächsten Öffnen geladen würde. Und nach dem Kopieren wird noch einmal gehasht – geprüft ist, was jetzt dort steht.
            staging = target.with_name(target.name + '.im-bau')
            if staging.exists():
                shutil.rmtree(staging)
            staging.mkdir(parents=True)
            try:
                for record in binding['files']:
                    destination = staging / record['path']
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source / record['path'], destination)
                    if desk_install.sha256(destination) != record['sha256']:
                        raise ValueError('module_changed_while_copying:' + record['path'])
                # nach der Hashprüfung: das eingebaute Manifest sagt, was gilt – COMMUNITY. Die Quelle bleibt unverändert.
                man_name = 'tool.yaml' if binding['kind'] == 'tool' else 'shell.yaml'
                man_doc = yaml.safe_load((staging / man_name).read_text(encoding='utf-8'))
                man_doc[binding['kind']]['trust'] = 'COMMUNITY'
                (staging / man_name).write_text(yaml.safe_dump(man_doc, allow_unicode=True, sort_keys=False), encoding='utf-8')
                # AM0-02: die Herkunft über die Dateien, wie sie danach liegen (mit dem umgeschriebenen Manifest), außerhalb des Modulordners
                desk_herkunft.schreiben(self.project_root, area, binding['id'], staging, quelle=binding['source'], mission_id=mission_id, vertrauen='COMMUNITY')
                if update:                                                                  # AM3-15: die alte Fassung bleibt als <id> unter local_config/apps/vorher bis zum nächsten Update
                    vorher = self.project_root / 'local_config' / 'apps' / 'vorher' / binding['id']
                    vorher.parent.mkdir(parents=True, exist_ok=True)
                    if vorher.exists():
                        shutil.rmtree(vorher)
                    shutil.move(str(target), str(vorher))
                    try:
                        staging.replace(target)
                    except BaseException:
                        shutil.move(str(vorher), str(target))
                        raise
                else:
                    staging.replace(target)
            except BaseException:
                shutil.rmtree(staging, ignore_errors=True)
                if update and target.is_dir():                                              # die Herkunft der alten Fassung wieder herstellen
                    desk_herkunft.schreiben(self.project_root, area, binding['id'], target, quelle=binding['source'], mission_id=mission_id, vertrauen='COMMUNITY')
                else:
                    desk_herkunft.entfernen(self.project_root, area, binding['id'])
                raise
            herkunft_datei = desk_herkunft.pfad(self.project_root, area, binding['id'])
            if update:
                self._app_eintrag_aktualisieren(binding['id'], update)
            else:
                self._app_eintrag_anlegen(area, binding['id'])
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'install', 'id': binding['id'], 'area': area, 'files': len(binding['files'])}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('UIX_MODULE_INSTALLED', component='desk', mission_id=mission_id,
                            payload={'kind': binding['kind'], 'id': binding['id'], 'trust': binding['trust'],
                                     'files': len(binding['files']), 'findings': len(binding['findings']),
                                     'herkunft_sha256': desk_install.sha256(herkunft_datei)})
        self.events.publish('tools.refresh', {})
        return {'status': 'updated' if update else 'installed', 'id': binding['id'], 'area': area, 'files': len(binding['files']),
                'note': 'Das Modul liegt jetzt unter local_config – die Oberfläche lädt es beim nächsten Öffnen.'}

    # ---- AM3: Gewährung und Aktivierung fremder Apps (SPEC_APPS_v1_AM3_BERECHTIGUNG §2.2)
    def _app_eintrag_anlegen(self, area, mid):
        """Nach dem Einbau (AM3-07, AM3-28): nur die Werkseinstellung (Stufe A), inaktiv. Ohne Schalter oder ohne `rechte` geschieht nichts."""
        if area != 'tools' or not self.gateway.app_berechtigung:
            return
        pfad = self.project_root / 'local_config' / 'tools' / mid / 'tool.yaml'
        try:
            doc = yaml.safe_load(pfad.read_text(encoding='utf-8'))['tool']
            man, fehler = check_tool({'tool': doc}, pfad.parent, 'local')
        except (OSError, KeyError, TypeError, yaml.YAMLError):
            return
        if not man or man.get('rechte') is None:
            return
        eintrag = app_berechtigung.eintrag_neu(app_speicher.manifest_hash(pfad), 'COMMUNITY',
                                               app_berechtigung.werkseinstellung(man['faehigkeiten'], man.get('own_types') or []))
        app_speicher.aendern(self.project_root, mid, lambda _alt: eintrag)
        self.runtime.audit.append('UIX_APP_RIGHTS_SET', component='desk', payload={'id': mid, 'gewaehrt': eintrag['gewaehrt']})

    def _app_update_vorbereiten(self, quelle, manifest, read):
        """AM3-13/14: das Update einer eingebauten App – Version, Datei-Diff, Rechte-Diff. Schreibt nichts."""
        alt = self.project_root / 'local_config' / 'tools' / manifest['id']
        try:
            alt_doc = yaml.safe_load((alt / 'tool.yaml').read_text(encoding='utf-8'))['tool']
        except (OSError, KeyError, TypeError, yaml.YAMLError):
            raise ValueError('update_alte_fassung_unlesbar')
        if alt_doc.get('trust') != 'COMMUNITY':
            raise ValueError('update_nur_fuer_fremde_apps')
        if not app_update.version_hoeher(alt_doc.get('version'), manifest['version']):
            raise ValueError('update_version_nicht_hoeher')
        alt_read = desk_install.read_module(alt, 'tools')
        diff = app_update.datei_diff(alt, quelle, alt_read['files'], read['files'])
        rdiff = app_rechte_diff.rechte_diff(alt_doc.get('rechte'), (manifest.get('rechte')))
        return {'von': alt_doc.get('version'), 'nach': manifest['version'], 'alt_manifest_sha256': app_speicher.manifest_hash(alt / 'tool.yaml'),
                'datei_diff': diff, 'rechte_diff': rdiff,
                'rechte_schluessel': app_rechte_diff.rechte_schluessel([r['faehigkeit'] for r in rdiff if r['richtung'] == 'neu'])}

    def _app_eintrag_aktualisieren(self, mid, update):
        """AM3-15: nach dem Update gilt die Gewährung für die neue Fassung: Entfallenes weg, neu Beantragtes (das Gate nannte es) dazu, `aktiv` bleibt."""
        pfad = self.project_root / 'local_config' / 'tools' / mid / 'tool.yaml'
        neu_hash = app_speicher.manifest_hash(pfad)
        beantragt = set(self.gateway.apps_uebersicht_beantragt(mid))
        neu = [r['faehigkeit'] for r in update['rechte_diff'] if r['richtung'] == 'neu']

        def f(alt):
            if alt is None:
                return app_berechtigung.eintrag_neu(neu_hash, 'COMMUNITY', neu)
            e = dict(alt)
            e['manifest_sha256'] = neu_hash
            e['gewaehrt'] = sorted({x for x in (alt.get('gewaehrt') or []) if x in beantragt} | set(neu))
            return e
        app_speicher.aendern(self.project_root, mid, f)
        self.runtime.audit.append('UIX_APP_UPDATED', component='desk', payload={'id': mid, 'von': update['von'], 'nach': update['nach'], 'rechte_schluessel': update['rechte_schluessel']})

    AUDIT_APP = 20                                              # AM3-25: die letzten 20 Einträge je App

    def _app_audit(self, ids):
        """Die letzten Audit-Einträge je App (nur Art, Zeit und Listen aus der Nutzlast – nie Inhalte): {id: [..]}. Liest den Schwanz der Audit-Datei."""
        erg = {i: [] for i in ids}
        try:
            pfad = self.runtime.audit.path
            groesse = pfad.stat().st_size
            with pfad.open('rb') as f:
                f.seek(max(0, groesse - 1048576))
                zeilen = f.read().decode('utf-8', errors='ignore').splitlines()
        except OSError:
            return erg
        for z in reversed(zeilen):
            if not z.startswith('{'):
                continue
            try:
                e = json.loads(z)
            except ValueError:
                continue
            art = e.get('event_type') or ''
            if not (art.startswith('UIX_APP_') or art.startswith('UIX_MODULE_')):
                continue
            nutz = e.get('payload') or {}
            wer = nutz.get('id') or nutz.get('app')
            if wer in erg and len(erg[wer]) < self.AUDIT_APP:
                erg[wer].append({'zeit': e.get('timestamp'), 'art': art, 'grund': nutz.get('grund'), 'faehigkeiten': (nutz.get('faehigkeiten') or [])[:10]})
        return erg

    def apps_view(self, payload=None):
        apps = self.gateway.apps_uebersicht()
        audit = self._app_audit([a['id'] for a in apps])
        for a in apps:
            a['audit'] = audit.get(a['id'], [])
        return {'schalter': bool(self.gateway.app_berechtigung), 'apps': apps}

    def erweiterungen_view(self, payload=None):
        from .desk import verzeichnis
        return verzeichnis.verzeichnis(self)

    def erweiterungen_export(self, payload=None):
        from .desk import verzeichnis
        return verzeichnis.export(self)

    def apps_verzeichnis(self, payload=None):
        """AM3-26: alle fremden Apps mit ihren Gewährungen als JSON (Nachweis, später AM7/AM8). Nur die Shell-Seite: eine App kann die Route nicht aufrufen (`/api/uix/` ist gesperrt)."""
        speicher = app_speicher.lesen(self.project_root)
        apps = []
        for a in self.gateway.apps_uebersicht():
            e = speicher.get(a['id']) or {}
            apps.append({'id': a['id'], 'name': a['name'], 'version': a['version'], 'vertrauen': e.get('vertrauen') or 'COMMUNITY', 'aktiv': a['aktiv'],
                         'manifest_sha256': e.get('manifest_sha256'), 'beantragt': [b['faehigkeit'] for b in a['beantragt']], 'gewaehrt': sorted(e.get('gewaehrt') or []),
                         'laedt': a['laedt'], 'grund': a['grund']})
        return {'schalter': bool(self.gateway.app_berechtigung), 'apps': apps}

    def _app_id(self, payload):
        mid = str((payload or {}).get('id') or '').strip()
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,39}', mid):
            raise ValueError('id_invalid')
        return mid

    RECHTE_ACTION = 'grant_app_rights'

    def apps_rechte_request(self, payload):
        """AM3-07: Fähigkeiten, die die App beantragt hat, dem Captain vorlegen – einzeln mit Stufe. Stufe C wird ohne Gate abgewiesen, schon Gewährtes nicht noch einmal gefragt."""
        mid = self._app_id(payload)
        wunsch = (payload or {}).get('faehigkeiten')
        if not isinstance(wunsch, list) or not wunsch or not all(isinstance(f, str) for f in wunsch):
            raise ValueError('faehigkeiten_invalid')
        app = next((a for a in self.gateway.apps_uebersicht() if a['id'] == mid), None)
        if app is None:
            raise ValueError('app_unknown')
        beantragt = {b['faehigkeit']: b for b in app['beantragt']}
        fremd = sorted(f for f in set(wunsch) if f not in beantragt)
        if fremd:
            raise ValueError('nicht_beantragt:' + ','.join(fremd))
        stufe_c = sorted(f for f in set(wunsch) if beantragt[f]['stufe'] == 'C')
        if stufe_c:
            raise ValueError('stufe_c_abgewiesen:' + ','.join(stufe_c))
        offen = sorted(f for f in set(wunsch) if not beantragt[f]['gewaehrt'])
        if not offen:
            raise ValueError('schon_gewaehrt')
        pfad = self.project_root / 'local_config' / 'tools' / mid / 'tool.yaml'
        describe = f'„{app["name"]}“ ({mid}) darf danach: ' + ', '.join(f'{f} (Stufe {beantragt[f]["stufe"]})' for f in offen)
        binding = {'id': mid, 'faehigkeiten': offen, 'manifest_sha256': app_speicher.manifest_hash(pfad),
                   'rechte_schluessel': app_rechte_diff.rechte_schluessel(offen), 'describe': describe}
        with self.lock:
            m = self.runtime.brain.create_mission(describe[:160], None, 'S1')
            self._guard_vor_gate(m, self.RECHTE_ACTION, f'app:{mid}')
            gate = self.runtime.guard.create_gate(m['identity']['mission_id'], self.RECHTE_ACTION, f'app:{mid}',
                                                  risks=['fremder Code nutzt danach diese Fähigkeiten'] + [f'{f} (Stufe {beantragt[f]["stufe"]})' for f in offen],
                                                  rollback_available=True, request_binding=binding)
            m['human_gates']['pending'].append(gate)
            m['context']['apps_rechte_request'] = binding
            self.runtime.missions.save(m)
        self.runtime.audit.append('UIX_APP_RIGHTS_REQUESTED', component='desk', payload={'id': mid, 'faehigkeiten': offen, 'rechte_schluessel': binding['rechte_schluessel']})
        return self._remember('apps_rechte', {'mission_id': m['identity']['mission_id'], 'gate': gate, 'binding': binding})

    def apps_rechte_apply(self, payload):
        """Nach der Freigabe: genau die Liste aus dem Gate gewähren – nur, wenn das Manifest noch dasselbe ist (AM3-06). Eine veraltete Gewährung wird hier nicht erneuert (das ist das Update, AM3-14)."""
        mission_id = str((payload or {}).get('mission_id') or '').strip()
        if not mission_id:
            raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            binding = (m.get('context') or {}).get('apps_rechte_request')
            token = (m.get('execution') or {}).get('approval_token')
            if not binding:
                raise ValueError('not_an_app_rights_request')
            if not token:
                raise ValueError('captain_approval_required')
            if not rt.guard.authorize(token, mission_id=mission_id, action=self.RECHTE_ACTION, target=f"app:{binding['id']}", request_binding=binding)['authorized']:
                raise ValueError('captain_approval_invalid')
            pfad = self.project_root / 'local_config' / 'tools' / binding['id'] / 'tool.yaml'
            hash_jetzt = app_speicher.manifest_hash(pfad)
            if hash_jetzt is None or hash_jetzt != binding['manifest_sha256']:
                raise ValueError('manifest_changed_since_the_request')
            if app_rechte_diff.rechte_schluessel(binding['faehigkeiten']) != binding['rechte_schluessel']:
                raise ValueError('rechteliste_changed_since_the_request')

            def neu(alt):
                if alt is None:
                    return app_berechtigung.eintrag_neu(hash_jetzt, 'COMMUNITY', binding['faehigkeiten'])
                if alt.get('manifest_sha256') != hash_jetzt:
                    raise ValueError('gewaehrung_veraltet')
                return app_berechtigung.gewaehren(alt, binding['faehigkeiten'])
            app_speicher.aendern(self.project_root, binding['id'], neu)
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'apps_rechte', 'id': binding['id'], 'faehigkeiten': binding['faehigkeiten']}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('UIX_APP_RIGHTS_GRANTED', component='desk', mission_id=mission_id, payload={'id': binding['id'], 'faehigkeiten': binding['faehigkeiten'], 'rechte_schluessel': binding['rechte_schluessel']})
        self.events.publish('tools.refresh', {})
        return {'status': 'granted', 'id': binding['id'], 'faehigkeiten': binding['faehigkeiten'], 'note': 'Die App darf diese Fähigkeiten jetzt nutzen, sobald sie aktiviert ist.'}

    # ---- AM7: Betrieb im Unternehmen (Betriebsart A)
    def _richtlinie_laden(self):
        """Liest die Richtlinie, protokolliert eine Änderung (AM7-06), lässt sie über der Gewährung gelten (AM7-05) und setzt Person und Rolle in jeden Audit-Eintrag (AM7-12).
        Eine ungültige Datei lässt SEDRA nicht abstürzen, wird aber protokolliert (RICHTLINIE_UNGUELTIG) und in der Anzeige genannt."""
        from .desk import richtlinie as desk_richtlinie
        rl = desk_richtlinie.laden(self.project_root)
        self.richtlinie = rl
        desk_richtlinie.aenderung_pruefen(self.project_root, rl, audit=lambda e, p: self.runtime.audit.append(e, component='desk', payload=p))
        if rl.vorhanden and not rl.aktiv:
            self.runtime.audit.append('RICHTLINIE_UNGUELTIG', component='desk', payload={'fehler': rl.fehler[:10]})
        self.gateway.richtlinie = rl
        if rl.aktiv:
            start = rl.start_shell()
            if start and start in self.gateway.shells():
                self.gateway.registry.shell_override = start
            audit = self.runtime.audit
            if not getattr(audit, '_mit_person', False):
                original = audit.append
                person, rolle = rl.person, rl.rolle

                def mit_person(event_type, *, component='sedra-core', mission_id=None, actor='system', payload=None):
                    p = dict(payload or {})
                    p.setdefault('person', person)             # AM7-12: aus der Richtlinie, nie vom Aufrufer (ein mitgegebener Wert wird überschrieben)
                    p['person'], p['rolle'] = person, rolle
                    return original(event_type, component=component, mission_id=mission_id, actor=actor, payload=p)
                audit.append = mit_person
                audit._mit_person = True

    def _aufbewahrung(self):
        """AM7-18: ein Lauf der Aufbewahrung; scheitert er, bleibt es beim Start und beim Blick auf den Betrieb ohne Folgen (der Fehler steht im Audit)."""
        if not getattr(self, 'betrieb_an', False):
            return None
        try:
            from .desk import aufbewahrung
            return aufbewahrung.lauf(self)
        except Exception as exc:
            try:
                self.runtime.audit.append('AUFBEWAHRUNG_FEHLER', component='desk', payload={'art': type(exc).__name__})
            except Exception:
                pass
            return None

    def betrieb_view(self, payload=None):
        from .desk import betrieb
        self._aufbewahrung()
        return betrieb.ansicht(self)

    def betrieb_export(self, payload=None):
        from .desk import betrieb
        return betrieb.export(self)

    def betrieb_eingaben(self, payload=None):
        from .desk import betrieb
        return betrieb.eingaben_text(self)

    # ---- AM4: Zugänge (mcp, cli) und Dienste
    def zugang_view(self, payload=None):
        """AM4-01/04: je Zugang, was er lesen und rufen darf – und der Satz zur Grenze auf dem Host."""
        from .desk import zugang
        gewaehrt = app_speicher.zugaenge_lesen(self.project_root)
        mcp = zugang.eintrag_normal(gewaehrt.get('mcp', zugang.MCP_VORGABE))
        return {'schalter': bool(self.zugang_an), 'satz': zugang.SATZ_HOST,
                'zugaenge': {'mcp': dict(mcp, vorgabe='mcp' not in gewaehrt, wirkt=bool(self.zugang_an)),
                             'cli': {'lesen': zugang.ALLE, 'verben': 'alle', 'vorgabe': True, 'wirkt': True}}}

    def zugang_pruefung(self, token_class, path, payload):
        """AM4-02/03/08: der Körper einer Anfrage mit Client-Token gegen die Berechtigung. `cli` unbeschränkt, `mcp` nur mit dem Schalter, `dienst:<id>` immer (nach seinem Manifest). None = in Ordnung."""
        from .desk import zugang
        if path == '/api/guard/datenschutz' and isinstance(payload, dict) and payload.get('an') is False:
            return 'nur_captain'                              # Datenschutz EU lockert nur der Captain in der Oberfläche, auch bei ausgeschaltetem Schalter
        if token_class == 'mcp' and self.zugang_an:
            return zugang.pruefe(app_speicher.zugaenge_lesen(self.project_root).get('mcp', zugang.MCP_VORGABE), path, payload)
        if str(token_class).startswith('dienst:'):
            d = self.dienste.dienst_von_klasse(token_class)
            if d is None:
                return 'dienst_token_ungueltig'
            man = (self.gateway.tools().get(str(token_class)[7:]) or (None, {}))[1]
            return zugang.pruefe(zugang.aus_rechten(man.get('rechte')), path, payload)
        return None

    ZUGANG_ACTION = 'grant_app_rights'

    def zugang_rechte_request(self, payload):
        """AM4-02: Verben für den Zugang `mcp` beantragen – Gate `grant_app_rights`, je `typ.verb` (`verb:typ.verb`); die vier Verben mit Gate bleiben Stufe C."""
        from .desk import zugang
        name = str((payload or {}).get('zugang') or '')
        if name != 'mcp':
            raise ValueError('zugang_unbekannt: nur mcp hat eine Berechtigung (cli ist unbeschränkt)')
        wunsch = (payload or {}).get('faehigkeiten')
        if not isinstance(wunsch, list) or not wunsch or not all(isinstance(f, str) and f.startswith('verb:') and '.' in f for f in wunsch):
            raise ValueError('faehigkeiten_invalid: verb:<typ.verb>')
        stufe_c = sorted(f for f in set(wunsch) if app_rechte_diff.stufe(f) == 'C')
        if stufe_c:
            raise ValueError('stufe_c_abgewiesen:' + ','.join(stufe_c))
        aktuell = zugang.eintrag_normal(app_speicher.zugaenge_lesen(self.project_root).get('mcp', zugang.MCP_VORGABE))
        offen = sorted(f for f in set(wunsch) if f[5:] not in aktuell['verben'])
        if not offen:
            raise ValueError('schon_gewaehrt')
        binding = {'zugang': 'mcp', 'faehigkeiten': offen, 'rechte_schluessel': app_rechte_diff.rechte_schluessel(offen),
                   'describe': 'Zugang mcp darf danach: ' + ', '.join(f'{f} (Stufe B)' for f in offen)}
        with self.lock:
            m = self.runtime.brain.create_mission(binding['describe'][:160], None, 'S1')
            self._guard_vor_gate(m, self.ZUGANG_ACTION, 'zugang:mcp')
            gate = self.runtime.guard.create_gate(m['identity']['mission_id'], self.ZUGANG_ACTION, 'zugang:mcp', risks=['jedes Programm unter deinem Konto kann diesen Zugang nutzen'] + [f'{f} (Stufe B)' for f in offen],
                                                  rollback_available=True, request_binding=binding)
            m['human_gates']['pending'].append(gate)
            m['context']['zugang_rechte_request'] = binding
            self.runtime.missions.save(m)
        self.runtime.audit.append('UIX_ZUGANG_RIGHTS_REQUESTED', component='desk', payload={'zugang': 'mcp', 'faehigkeiten': offen})
        return self._remember('zugang_rechte', {'mission_id': m['identity']['mission_id'], 'gate': gate, 'binding': binding})

    def zugang_rechte_apply(self, payload):
        from .desk import zugang
        mission_id = str((payload or {}).get('mission_id') or '').strip()
        if not mission_id:
            raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            binding = (m.get('context') or {}).get('zugang_rechte_request')
            token = (m.get('execution') or {}).get('approval_token')
            if not binding:
                raise ValueError('not_a_zugang_request')
            if not token:
                raise ValueError('captain_approval_required')
            if not rt.guard.authorize(token, mission_id=mission_id, action=self.ZUGANG_ACTION, target='zugang:mcp', request_binding=binding)['authorized']:
                raise ValueError('captain_approval_invalid')
            if app_rechte_diff.rechte_schluessel(binding['faehigkeiten']) != binding['rechte_schluessel']:
                raise ValueError('rechteliste_changed_since_the_request')
            alt = zugang.eintrag_normal(app_speicher.zugaenge_lesen(self.project_root).get('mcp', zugang.MCP_VORGABE))
            neu = {'lesen': alt['lesen'], 'verben': sorted(set(alt['verben']) | {f[5:] for f in binding['faehigkeiten']})}
            app_speicher.zugang_schreiben(self.project_root, 'mcp', neu)
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'zugang_rechte', 'zugang': 'mcp', 'verben': neu['verben']}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('UIX_ZUGANG_RIGHTS_GRANTED', component='desk', mission_id=mission_id, payload={'zugang': 'mcp', 'faehigkeiten': binding['faehigkeiten']})
        return {'status': 'granted', 'zugang': 'mcp', 'verben': neu['verben'], 'note': 'Wirkt, solange der Schalter zugang_berechtigung an ist.'}

    def dienste_view(self, payload=None):
        """AM4: die Dienst-Apps (kind: dienst) mit Zustand; die abgewiesenen mit Grund."""
        ok, abgelehnt = self.gateway._load('tools')
        zustand = self.dienste.zustand()
        liste = [{'id': mid, 'name': man.get('name'), 'version': man.get('version'), 'vertrauen': man.get('trust'), 'ort': (man.get('dienst') or {}).get('ort'),
                  'neustart': (man.get('dienst') or {}).get('neustart'), **zustand.get(mid, {'laeuft': False, 'pid': None, 'seit': None, 'grund': None})}
                 for mid, (_f, man) in sorted(ok.items()) if man.get('kind') == 'dienst']
        return {'schalter': bool(self.dienste_an), 'dienste': liste,
                'abgewiesen': [{'id': r['id'], 'gruende': r['reasons']} for r in abgelehnt if any(str(g).startswith('dienst_') for g in r['reasons'])]}

    def dienst_start_antrag(self, payload):
        """AM4-06: Start nur mit Gate (Klasse H) – ein Programm auf dem Rechner. Gebunden an die Fassung des Manifests."""
        from .desk.dienste import KIND_DIENST
        if not self.dienste_an:
            raise ValueError('dienste_aus: der Schalter dienste steht auf aus (switches.yaml)')
        mid = str((payload or {}).get('id') or '').strip()
        eintrag = self.gateway._load('tools')[0].get(mid)
        if eintrag is None or eintrag[1].get('kind') != 'dienst':
            raise ValueError('dienst_unbekannt')
        if mid in self.dienste.laufend:
            raise ValueError('dienst_laeuft_schon')
        folder, man = eintrag
        binding = {'id': mid, 'manifest_sha256': app_speicher.manifest_hash(folder / 'tool.yaml'), 'start': man['dienst']['start'], 'vertrauen': man['trust'],
                   'describe': f'Dienst „{man["name"]}“ ({mid}) starten: ' + ' '.join(man['dienst']['start'])}
        risks = ['ein Programm läuft auf deinem Rechner mit den Rechten deines Windows-Kontos', 'es spricht danach nur über Objekte und Verben des Desk, mit eigenem Token',
                 'Befehl: ' + ' '.join(man['dienst']['start']), 'Neustart: ' + man['dienst']['neustart'], 'du stoppst es jederzeit; ohne Stopp endet es mit dem Server']
        req = desk_gated.request(self, KIND_DIENST, 'DIENST_STARTEN', 'dienst:' + mid, binding, risks=risks, exact=True, describe=binding['describe'])
        return {'mission_id': req['mission_id']}

    def dienst_stopp(self, payload):
        mid = str((payload or {}).get('id') or '').strip()
        if not self.dienste.stop(mid, 'captain'):
            raise ValueError('dienst_laeuft_nicht')
        return {'status': 'gestoppt', 'id': mid}

    def apps_aktivieren(self, payload):
        """AM3-08: aktivieren oder deaktivieren; kein Gate. Aktivieren geht nur mit einer vorhandenen Gewährung. Wirkt ab der nächsten Anfrage (AM3-09)."""
        mid = self._app_id(payload)
        aktiv = (payload or {}).get('aktiv', True)
        if aktiv is not True and aktiv is not False:
            raise ValueError('aktiv_invalid')
        if not any(a['id'] == mid for a in self.gateway.apps_uebersicht()):
            raise ValueError('app_unknown')
        if mid not in app_speicher.lesen(self.project_root):
            raise ValueError('keine_gewaehrung')
        app_speicher.aendern(self.project_root, mid, lambda alt: app_berechtigung.aktivieren(alt, aktiv))
        self.runtime.audit.append('UIX_APP_ACTIVATED' if aktiv else 'UIX_APP_DEACTIVATED', component='desk', payload={'id': mid})
        self.events.publish('tools.refresh', {})
        return {'status': 'activated' if aktiv else 'deactivated', 'id': mid}

    def apps_entziehen(self, payload):
        """AM3-09: Fähigkeiten entziehen, ohne Gate, sofort wirksam (die App lädt nicht mehr, wenn sie mehr beantragt, als gewährt ist)."""
        mid = self._app_id(payload)
        liste = (payload or {}).get('faehigkeiten')
        if not isinstance(liste, list) or not liste or not all(isinstance(f, str) for f in liste):
            raise ValueError('faehigkeiten_invalid')
        if mid not in app_speicher.lesen(self.project_root):
            raise ValueError('keine_gewaehrung')
        app_speicher.aendern(self.project_root, mid, lambda alt: app_berechtigung.entziehen(alt, liste))
        self.runtime.audit.append('UIX_APP_RIGHTS_REVOKED', component='desk', payload={'id': mid, 'faehigkeiten': liste[:20]})
        self.events.publish('tools.refresh', {})
        return {'status': 'revoked', 'id': mid, 'faehigkeiten': liste}

    # ---- Build 12: die Module sichtbar machen (Spec SHELL_E_UND_MODULE §2.3)
    # Diese vier schreiben nur `local_config` – nie den Projektordner. Sie berühren deshalb keine Grenze aus Build 9, und das
    # steht auch im Werkzeug. Fremder Code bleibt ein Gate; eigene Form (Shell wechseln, an/aus, Vorlage) ist Audit
    # (Captain-Entscheidung 14.10.2026): ein Gate an dieser Stelle würde die Freigabe zur Gewohnheit machen.

    # ---- Factory Studio (F3-01): nur lesen, aus der Registry und dem Evidence Store (factory_lesen.py)
    def factory_health(self, payload=None):
        return factory_lesen.health(self.project_root)

    def factory_typen(self, payload=None):
        return factory_lesen.typen(self.project_root)

    def factory_runs(self, payload=None):
        return factory_lesen.runs(self.project_root)

    def factory_benchmarks(self, payload=None):
        return factory_lesen.benchmarks(self.project_root)

    # ---- App Coder (Runde 5, R1 bis R3): Projekte, Ordner und Dateitext nur lesen; die Sperrliste steht in coder_lesen.py
    def coder_projekte(self, payload=None):
        return coder_lesen.projekte(self.projects.list())

    def coder_dateien(self, projekt, pfad):
        if coder_lesen.pfad_gesperrt(pfad): raise ValueError('access_blocked')
        return coder_lesen.dateien(pfad, self.project_files({'project_id': projekt, 'path': pfad}))

    def coder_datei(self, projekt, pfad):
        if not pfad or coder_lesen.pfad_gesperrt(pfad): raise ValueError('access_blocked' if pfad else 'invalid_path')
        return coder_lesen.datei(pfad, self.project_file({'project_id': projekt, 'path': pfad, 'grenze': self.CODER_DATEI_BYTES}))

    def coder_aenderungen(self, projekt):
        """R4 (E2): Zweig und geänderte Dateien, nur lesen (`git status`, feste Form, 2 s). Gesperrte Namen erscheinen nicht."""
        proj = self.projects.get(projekt)
        if not proj: raise ValueError('unknown_project')
        ws = self.runtime.filesystem_tool._resolve(proj['workspace_path'], must_exist=True)
        return coder_lesen.aenderungen(ws)

    def _coder_zustand_datei(self):
        return Path(self.runtime.project_root) / 'local_config' / 'coder_zustand.json'

    def coder_zustand_lesen(self, payload=None):
        """Gemerkter Zustand des Coders (Projekt, Chat, offene Anträge, Schriftgröße). Fehlt die Datei oder ist sie kaputt: leerer Zustand."""
        try: roh = json.loads(self._coder_zustand_datei().read_text(encoding='utf-8'))
        except Exception: roh = {}
        return {'quelle': 'ok', 'zustand': coder_zustand.bereinige(roh)}

    def coder_zustand_sichern(self, payload):
        """Merkt den Zustand (nur die festen Felder, mit Grenzen). Schreibt nur diese eine lokale Datei, nie etwas im Projekt."""
        z = coder_zustand.bereinige((payload or {}).get('zustand'))
        with self.lock:
            atomic_write_json(self._coder_zustand_datei(), z)
        return {'quelle': 'ok'}

    def coder_original(self, projekt, pfad):
        """R5 (Diff-Ansicht): Stand der Datei im letzten Commit, nur lesen. Gesperrte Namen und Pfade mit .. werden abgewiesen."""
        proj = self.projects.get(projekt)
        if not proj: raise ValueError('unknown_project')
        ws = self.runtime.filesystem_tool._resolve(proj['workspace_path'])
        return coder_lesen.original(ws, pfad)

    def coder_suche(self, projekt, frage):
        """R6 (Suche im Projekt): Treffer je Zeile, nur lesen. Gesperrte Dateien, Binärdateien und große Dateien erscheinen nicht; 2 s Obergrenze."""
        proj = self.projects.get(projekt)
        if not proj: raise ValueError('unknown_project')
        ws = self.runtime.filesystem_tool._resolve(proj['workspace_path'])
        return coder_lesen.suche(ws, frage)

    def coder_speichern_antrag(self, payload):
        """E4: Speichern nur als Antrag. Legt einen Auftrag mit einer Freigabe an (genau diese Änderung an genau dieser Datei); geschrieben wird nichts."""
        from .core.request_binding import file_request
        projekt, pfad, inhalt = coder_speichern.pruefe(payload)
        rel, parts = self._project_path({'project_id': projekt, 'path': pfad})
        if not parts: raise ValueError('invalid_path')
        p = self.runtime.filesystem_tool._resolve(rel)
        alt = ''
        if p.exists():
            if not p.is_file(): raise ValueError('ziel_ist_ordner')
            if p.stat().st_size > self.CODER_DATEI_BYTES: raise ValueError('datei_zu_gross')
            try: alt = p.read_bytes().decode('utf-8')          # Bytes, damit CRLF erkennbar bleibt
            except (UnicodeDecodeError, OSError): raise ValueError('datei_nicht_lesbar')
        inhalt = coder_speichern.zeilenenden(alt, inhalt)
        if p.exists() and alt == inhalt: raise ValueError('keine_aenderung')
        fsargs = {'path': rel, 'content': inhalt}
        if p.exists(): fsargs['expected_sha256'] = hashlib.sha256(p.read_bytes()).hexdigest()
        aktion = 'overwrite_existing' if p.exists() else 'create_new_artifact'
        hinzu, weg = coder_speichern.zaehle(alt, inhalt)
        name = '/'.join(parts)
        binding = file_request('write_text', fsargs, p)
        risiken = [f'{"ändert" if p.exists() else "legt neu an"}: {name} (+{hinzu} / −{weg} Zeilen)', 'Der Coder hat die Datei im Editor geändert; geschrieben wird erst nach deiner Freigabe']
        res = self._gate_request(f'Coder: {name} speichern', aktion, str(p), binding, risiken, 'coder_speichern_binding')
        with self.runtime.missions.execution_lock(res['mission_id']):
            m = self.runtime.missions.load(res['mission_id'])
            m['context'][coder_speichern.KONTEXT] = {'projekt': projekt, 'pfad': name, 'fsargs': fsargs, 'aktion': aktion, 'ziel': str(p), 'binding': binding, 'hinzu': hinzu, 'weg': weg}
            self.runtime.missions.save(m)
        self.runtime.audit.append('CODER_SPEICHERN_ANTRAG', component='uix', mission_id=res['mission_id'], payload={'projekt': projekt, 'pfad': name, 'aktion': aktion, 'hinzu': hinzu, 'weg': weg})
        return {'status': 'wartet', 'mission_id': res['mission_id'], 'gate_id': res['gate']['gate_id'], 'pfad': name, 'neu': aktion == 'create_new_artifact', 'hinzu': hinzu, 'weg': weg}

    def coder_speichern_stand(self, mission_id):
        """Stand eines Antrags (wartet, abgelehnt, freigegeben, angewendet). Nur lesen, kein Dateitext."""
        mid = coder_speichern.auftrag_gueltig(mission_id)
        try: m = self.runtime.missions.load(mid)
        except Exception: raise ValueError('unknown_mission')
        ctx = m.get('context') or {}
        req = ctx.get(coder_speichern.KONTEXT) or ctx.get(coder_verwalten.KONTEXT)
        if not req: raise ValueError('not_a_matching_request')
        return {'status': coder_speichern.zustand(m), 'mission_id': mid, 'pfad': req['pfad'], 'art': req.get('art', 'speichern')}

    def coder_verwalten_antrag(self, payload):
        """Ausbau: neuer Ordner, Umbenennen oder Löschen nur als Antrag an die Freigaben. Gelöscht werden nur Dateien und leere Ordner. Geschrieben wird nichts."""
        from .core.request_binding import file_request
        art, projekt, pfad, ziel = coder_verwalten.pruefe(payload)
        rel, parts = self._project_path({'project_id': projekt, 'path': pfad})
        fs = self.runtime.filesystem_tool
        p = fs._resolve(rel)
        if art == 'ordner':
            if p.exists(): raise ValueError('ziel_existiert')
            op, fsargs, aktion, ziel_text, binding = 'mkdir', {'path': rel}, 'create_new_artifact', str(p), file_request('mkdir', {'path': rel}, p)
            titel, risiken = f'Coder: Ordner {pfad} anlegen', ['legt einen neuen Ordner im Projekt an']
        elif art == 'umbenennen':
            rel2, parts2 = self._project_path({'project_id': projekt, 'path': ziel})
            q = fs._resolve(rel2)
            if not p.exists(): raise ValueError('nicht_gefunden')
            if q.exists(): raise ValueError('ziel_existiert')
            op, fsargs, aktion = 'move', {'src': rel, 'dst': rel2}, 'filesystem_move'
            ziel_text, binding = f'{p}->{q}', file_request('move', fsargs, p, q)
            titel, risiken = f'Coder: {pfad} umbenennen in {ziel}', ['benennt eine bestehende Datei oder einen Ordner um (verschiebt sie)']
        else:
            if not p.exists(): raise ValueError('nicht_gefunden')
            if p.is_dir() and any(p.iterdir()): raise ValueError('ordner_nicht_leer')
            op, fsargs, aktion, ziel_text, binding = 'delete', {'path': rel}, 'file_delete', str(p), file_request('delete', {'path': rel}, p)
            titel, risiken = f'Coder: {pfad} löschen', ['löscht eine Datei oder einen leeren Ordner', 'nicht rückholbar']
        res = self._gate_request(titel, aktion, ziel_text, binding, risiken, 'coder_verwalten_binding')
        with self.runtime.missions.execution_lock(res['mission_id']):
            m = self.runtime.missions.load(res['mission_id'])
            m['context'][coder_verwalten.KONTEXT] = {'art': art, 'projekt': projekt, 'pfad': pfad, 'ziel': ziel, 'op': op, 'fsargs': fsargs, 'aktion': aktion, 'ziel_text': ziel_text, 'binding': binding}
            self.runtime.missions.save(m)
        self.runtime.audit.append('CODER_VERWALTEN_ANTRAG', component='uix', mission_id=res['mission_id'], payload={'projekt': projekt, 'art': art, 'pfad': pfad, 'ziel': ziel})
        return {'status': 'wartet', 'mission_id': res['mission_id'], 'gate_id': res['gate']['gate_id'], 'art': art, 'pfad': pfad, 'ziel': ziel}

    def coder_verwalten_anwenden(self, payload):
        """Führt die freigegebene Änderung über das Dateiwerkzeug aus. Ohne Zustimmung, bei geändertem Zustand oder zum zweiten Mal geschieht nichts."""
        from .tools.base import ToolError
        mid = coder_speichern.auftrag_gueltig((payload or {}).get('mission_id'))
        rt = self.runtime
        with rt.missions.execution_lock(mid):
            m = rt.missions.load(mid)
            req = (m.get('context') or {}).get(coder_verwalten.KONTEXT)
            if not req: raise ValueError('not_a_matching_request')
            if coder_speichern.zustand(m) == 'angewendet': raise ValueError('already_applied')
            token = (m.get('execution') or {}).get('approval_token')
            if not token: raise ValueError('captain_approval_required')
            for teil in (req['pfad'], req.get('ziel')):
                if teil:
                    try: coder_verwalten._pfad(teil)
                    except ValueError: raise ValueError('access_blocked')
            check = rt.guard.check_token(token, mission_id=mid, action=req['aktion'], target=req['ziel_text'], request_binding=req['binding'])
            if not check['authorized']: raise ValueError('captain_approval_invalid')
            try:
                out = rt.filesystem_tool.execute(mid, req['op'], req['fsargs'], token)
            except ToolError as exc:
                text = str(exc)
                raise ValueError('ziel_existiert' if 'target_exists' in text else 'ordner_nicht_leer' if 'not_empty' in text else 'write_failed')
            if out.get('status') != 'completed': raise ValueError('file_changed_repeat_request')
            if token.get('status') == 'active':
                rt.guard.authorize(token, mission_id=mid, action=req['aktion'], target=req['ziel_text'], request_binding=req['binding'])
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'coder_verwalten', 'art': req['art'], 'pfad': req['pfad'], 'ziel': req.get('ziel')}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('CODER_VERWALTEN', component='uix', mission_id=mid, payload={'projekt': req['projekt'], 'art': req['art'], 'pfad': req['pfad'], 'ziel': req.get('ziel')})
        return {'status': 'angewendet', 'art': req['art'], 'pfad': req['pfad'], 'ziel': req.get('ziel')}

    def coder_speichern_anwenden(self, payload):
        """E4: schreibt die freigegebene Änderung über das Dateiwerkzeug. Ohne Zustimmung des Captains, bei geänderter Datei oder zweiten Mal geschieht nichts."""
        from .tools.base import ToolError
        mid = coder_speichern.auftrag_gueltig((payload or {}).get('mission_id'))
        rt = self.runtime
        with rt.missions.execution_lock(mid):
            m = rt.missions.load(mid)
            req = (m.get('context') or {}).get(coder_speichern.KONTEXT)
            if not req: raise ValueError('not_a_matching_request')
            if coder_speichern.zustand(m) == 'angewendet': raise ValueError('already_applied')
            token = (m.get('execution') or {}).get('approval_token')
            if not token: raise ValueError('captain_approval_required')
            if coder_lesen.pfad_gesperrt(req['pfad']): raise ValueError('access_blocked')
            check = rt.guard.check_token(token, mission_id=mid, action=req['aktion'], target=req['ziel'], request_binding=req['binding'])
            if not check['authorized']: raise ValueError('captain_approval_invalid')
            try:
                out = rt.filesystem_tool.execute(mid, 'write_text', req['fsargs'], token)
            except ToolError as exc:
                raise ValueError('file_changed_repeat_request' if 'precondition' in str(exc) else 'write_failed')
            if out.get('status') != 'completed': raise ValueError('file_changed_repeat_request')
            if token.get('status') == 'active':          # die Regel hätte ohne Freigabe erlaubt: die Freigabe trotzdem verbrauchen
                rt.guard.authorize(token, mission_id=mid, action=req['aktion'], target=req['ziel'], request_binding=req['binding'])
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': coder_speichern.KONTEXT, 'pfad': req['pfad'], 'hinzu': req['hinzu'], 'weg': req['weg']}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('CODER_SPEICHERN', component='uix', mission_id=mid, payload={'projekt': req['projekt'], 'pfad': req['pfad'], 'hinzu': req['hinzu'], 'weg': req['weg']})
        return {'status': 'angewendet', 'pfad': req['pfad']}

    def coder_modelle(self, payload=None):
        """Welche Wege der Coder-Agent hat (lokales Modell geladen, Cloud-Anbieter bereit). Nur lesen, keine Schlüssel."""
        server = getattr(self.runtime, 'llama_server', None)
        geladen = server.loaded_models() if server is not None else []
        out = coder_agent.modelle(cloud_settings.view(self.runtime.project_root, self.runtime.cloud_key_store, os.environ), geladen)
        out['rollen'] = self._coder_rollen()
        try: rezepte = sorted({str(r['model']) for r in self._routing_recipes() if r.get('model') and r.get('enabled', True)})          # lokale Modelle der Rezepte des Captains
        except Exception: rezepte = []
        out['politik'] = {r: self._coder_politik(r) for r in coder_agent.POLITIK_ROLLE}          # Vorgaben aus token_policy.yaml je Rolle (die IDE setzt sie beim Wählen der Rolle)
        out['lokal']['rezepte'] = rezepte          # auch nicht geladene: ein Agent darf eines davon wählen, es muss beim Fragen geladen sein
        return out

    def _coder_rollen(self):
        """Die SEDRA-Rollen (Harness-Vorlagen: Manager, Prüfer, Bauagent …) mit Name und Beschreibung; ohne Systemtext, ohne Werkzeuge, ungültige fehlen."""
        from .harness import vorlagen as harness_vorlagen
        try: alle = harness_vorlagen.liste(self.project_root)
        except Exception: return []
        try: rezepte = {r['id']: r for r in self._routing_recipes()}          # die Rezepte des Captains: Vorlage nennt die Rezept-ID, das Rezept das Modell
        except Exception: rezepte = {}
        return [{'id': v['id'], 'name': v['name'], 'beschreibung': str(v.get('beschreibung') or '')[:300],
                 'vorgabe': coder_agent.ROLLEN_VORGABEN.get(v['id'], {}), 'unabhaengig_von': list(coder_agent.UNABHAENGIG_VON.get(v['id'], ())),
                 'empfohlen': {'rezept': str(v.get('modell') or ''), 'modell': str((rezepte.get(v.get('modell')) or {}).get('model') or '')}}
                for v in alle if not v.get('fehler')]

    def _coder_agenten_datei(self):
        return Path(self.runtime.project_root) / 'local_config' / 'coder_agenten.json'

    def _coder_agenten_laden(self):
        """Die gemerkten Agenten (coder_agenten.py); fehlt die Datei oder ist sie kaputt, gibt es eben keine."""
        try: roh = json.loads(self._coder_agenten_datei().read_text(encoding='utf-8'))
        except (OSError, ValueError): roh = None
        return coder_agenten.bereinige(roh or {})

    def coder_agenten_lesen(self, payload=None):
        """Die eigenen Agenten des Coders mit ihrem Verlauf. Nur lesen, keine Schlüssel."""
        with coder_agenten.LOCK: z = self._coder_agenten_laden()
        return {'quelle': 'ok', 'agenten': coder_agenten.sicht(z)}

    def coder_agenten_neu(self, payload):
        """Einen Agenten anlegen (Name, Weg, Modell, Projekt, Rolle, Anweisung, Temperatur, Antwortlänge); mit `id` ändern, mit `id` und
        `loeschen` entfernen. Der Schalter des Captains für die Cloud gilt beim Fragen, nicht hier."""
        aid = payload.get('id') if isinstance(payload, dict) else None
        if aid and payload.get('bewerten') in ('lob', 'korrektur'):          # Lob und Korrektur (Lernsystem der Harness); geht durch dieselbe Tür wie das Anlegen
            return self.coder_agenten_bewerten(payload)
        if aid and payload.get('weiterleiten') is True:          # Austausch zwischen Agenten (ruft die Frage auf, darum außerhalb der Sperre)
            return self.coder_agenten_weiter(payload)
        with coder_agenten.LOCK:
            z = self._coder_agenten_laden()
            if aid and payload.get('loeschen') is True:
                z = coder_agenten.entfernen(z, aid)
                atomic_write_json(self._coder_agenten_datei(), z)
                return {'quelle': 'ok', 'entfernt': aid}
            if aid:
                z = coder_agenten.aendern(z, aid, payload)
                a = coder_agenten.finde(z, aid)
            else:
                z, a = coder_agenten.anlegen(z, coder_agenten.pruefe_neu(payload))
            atomic_write_json(self._coder_agenten_datei(), z)
        return {'quelle': 'ok', 'agent': coder_agenten.sicht({'agenten': [a]})[0]}

    @staticmethod
    def _coder_verbrauch(usage, timings):
        """Die echten Zahlen des Modellservers: Eingabe, davon aus dem Cache, Ausgabe, Denken, Zeiten in ms; leer, wenn er keine meldet."""
        out = {}
        if isinstance(usage, dict):
            for k, n in (('input_tokens', 'eingabe'), ('cached_tokens', 'cache'), ('output_tokens', 'ausgabe'), ('reasoning_tokens', 'denken')):
                if type(usage.get(k)) is int: out[n] = usage[k]
        if isinstance(timings, dict):
            if 'cache' not in out and type(timings.get('cache_n')) is int: out['cache'] = timings['cache_n']
            for k, n in (('prompt_ms', 'eingabe_ms'), ('predicted_ms', 'ausgabe_ms')):
                if isinstance(timings.get(k), (int, float)): out[n] = timings[k]
        return out

    def _coder_politik(self, rolle):
        """Die Vorgaben der token_policy.yaml für eine Rolle des Agenten: {'denken': 'aus'|'standard', 'max_token', 'cap', 'aktiv'}; None ohne Politik."""
        pol = getattr(self.runtime, 'token_policy', None)
        if pol is None: return None
        regel = pol.for_role(coder_agent.POLITIK_ROLLE.get(rolle)) if coder_agent.POLITIK_ROLLE.get(rolle) else dict(pol.config.default)
        return {'denken': 'aus' if regel.get('reasoning_effort') == 'none' else 'standard', 'max_token': int(regel['max_output_tokens']), 'cap': int(regel['output_cap']),
                'aktiv': bool(pol.enabled)}

    def _coder_slots(self):
        """So viele Plätze (Slots) hat das geladene lokale Modell; ohne Angabe 1. Ein fester Platz wird nur gesendet, wenn es ihn gibt."""
        server = getattr(self.runtime, 'llama_server', None)
        try: return max([int(m.get('slots') or 1) for m in (server.loaded_models() if server is not None else []) if isinstance(m, dict)] or [1])
        except Exception: return 1

    def _coder_bausteinquellen(self, route):
        """Woher die Bausteine kommen: die Regeldatei des Entwicklungsprojekts, die Wissensdatenbank (Route lokal oder Cloud), die Skill-Bibliothek des Projekts."""
        from .harness import projekte as harness_projekte
        speicher = getattr(self.runtime, 'wissen', None)
        wissen_route = 'local' if route == 'lokal' else 'cloud'

        def suche(frage):
            if speicher is None: return '', [], 'wissen_aus'
            from .wissen import dienst
            from .wissen.speicher import CAPTAIN
            a = dienst.fragen(speicher, frage[:dienst.MAX_FRAGE], leser=CAPTAIN, route=wissen_route)          # Cloud: Treffer mit Personenbezug fallen weg (A-9)
            teile = dienst.block(speicher, a) if a.treffer else []
            if len(teile) < 2: return '', [], a.hinweis or a.code or 'keine_treffer'
            return teile[0]['content'] + '\n' + teile[1]['content'], a.ids, ''
        return {'regeln_wurzel': harness_projekte.REPO, 'wissen_suche': suche, 'skill_verzeichnis': Path(self.runtime.project_root).joinpath(*coder_bausteine.BIBLIOTHEK)}

    def coder_agent(self, payload, lauf=None):
        """Eine Frage an ein Modell mit Dateien des Projekts als Kontext (Sperrliste gilt). Nur Text zurück, kein Schreibweg.
        Lokal über den Control Master, Cloud über den Inhaltsschutz (nur wenn der Captain den Anbieter eingeschaltet hat).
        Mit `agent` (eigener Agent, coder_agenten.py) gelten Weg, Modell, Verlauf und Zusammenfassung des Agenten; die Antwort wird dort gemerkt.
        Token sparen (wie in der Harness): Kontextbudget (begrenzt durch das Fenster des Modells), Denken aus, fester Slot, Vorgaben der token_policy je Rolle, eine
        bedingte zweite Frage mit größerem Budget, wenn die Antwort abgeschnitten wurde, und die Verdichtung des alten Verlaufs.
        Mit `lauf` (coder_antworten_neu) wird der lokale Text live weitergereicht und lässt sich stoppen; der Wächter gegen Endlosschleifen gilt für jede lokale Antwort.
        Ins Audit kommen Weg, Anbieter, Modell, Zahl der Dateien und Ausgang, nie Fragen- oder Dateitext."""
        ag = None
        vorspann = ''
        aid = payload.get('agent') if isinstance(payload, dict) else None
        if aid:
            with coder_agenten.LOCK: ag = coder_agenten.finde(self._coder_agenten_laden(), aid)
            if ag is None: raise ValueError('invalid_agent')
            frage_roh = str(payload.get('text') or '')
            vorspann = coder_agenten.post_vorspann(ag, coder_agent.TEXT_MAX - len(frage_roh))          # Rückmeldungen anderer Agenten vor die Frage
            if vorspann: payload = {**payload, 'text': vorspann + frage_roh}
            payload = {**payload, 'route': ag['route'], 'provider': ag['provider'], 'model': ag['model'], 'projekt': ag['projekt'],
                       'history': ag['verlauf'][-coder_agent.VERLAUF_MAX:], 'rolle': ag['rolle'], 'anweisung': ag['anweisung'],
                       'temperatur': ag['temperatur'], 'max_token': ag['max_token'], 'vorlage': ag['vorlage'], 'zeitlimit': ag['zeitlimit'],
                       'kontext_token': ag['kontext_token'], 'denken': ag['denken'], 'slot': ag['slot'], 'zusammenfassung': ag.get('zusammenfassung', ''), 'bausteine': ag['bausteine'], 'werkzeuge': ag['werkzeuge']}
        p = coder_agent.pruefe(payload)
        if p['vorlage']:                                     # SEDRA-Rolle: der Systemtext der Harness-Vorlage (nur Text, ohne ihre Werkzeuge)
            from .harness import vorlagen as harness_vorlagen
            try: v = harness_vorlagen.laden(self.project_root, p['vorlage'])
            except harness_vorlagen.VorlageFehler: raise ValueError('invalid_template')
            p['vorlage_text'] = coder_agent.rollentext(v, str(v.get('system') or ''))
        rt = self.runtime
        politik = self._coder_politik(p['rolle'])
        if politik and politik['aktiv']:                     # token_policy eingeschaltet: Obergrenze der Rolle und deren Denk-Vorgabe gelten
            p['max_token'] = min(p['max_token'], politik['cap'])
            if p['denken'] == 'standard' and politik['denken'] == 'aus': p['denken'] = 'aus'
        server = getattr(rt, 'llama_server', None)
        geladen = (server.loaded_models() if server is not None else []) if p['route'] == 'lokal' else []
        passend = [m for m in geladen if coder_agent.modell_gleich(p['model'], m.get('identifier') or m.get('modelKey'))] if p['model'] else geladen
        if passend and passend[0].get('contextLength'): p['fenster'] = int(passend[0]['contextLength'])          # das Fenster je Slot begrenzt das Budget
        bausteine = {}
        if p['bausteine']:                                  # Regeln, Wissen, Skills aus der Harness (coder_bausteine.py); zählen gegen das Kontextbudget
            gesammelt = coder_bausteine.sammeln(p['bausteine'], p['text'], self._coder_bausteinquellen(p['route']))
            p['regeln_text'], p['wissen_text'], p['skills_text'] = gesammelt['regeln'], gesammelt['wissen'], gesammelt['skills']
            bausteine = gesammelt['info']
        messages, belegt, ausgelassen, token = coder_agent.vorbereiten(p, lambda pf: self.coder_datei(p['projekt'], pf))          # Kontextbudget: Dateien, Verlauf gekürzt
        kopf = {'route': p['route'], 'modus': p['modus'], 'kontext': belegt, 'ausgelassen': ausgelassen, 'token': token, **({'bausteine': bausteine} if bausteine else {})}

        def frage_modell(max_token):
            if p['route'] == 'cloud':
                from . import labor
                cfg, pid = self._labor_provider({'provider': p['provider']})
                eintrag = (cfg.get('providers') or {}).get(pid)
                if isinstance(eintrag, dict):          # eine lange Antwort (viele Token) braucht mehr als die 60 s Standard; nur für diesen Aufruf, die Einstellung des Captains bleibt
                    automatisch = max(int(eintrag.get('timeout_s', 60)), 60 + max_token // 15)
                    eintrag['timeout_s'] = p['zeitlimit'] or automatisch          # der Agent legt es fest (auch niedriger); 0 = automatisch
                try:
                    res = labor.cloud_chat(cfg, pid, p['model'], list(messages), os.environ, rt.cloud_key_store, audit=rt.audit, max_tokens=max_token)
                except ValueError: raise
                except Exception as exc:          # ein Fehler des Anbieters (Zeitlimit, 5xx, Netz) ist eine Antwort mit Grund, kein Absturz: Kette und Manager können damit umgehen
                    res = {'status': 'failed', 'reasons': [str(exc)[:80] or type(exc).__name__], 'model': p['model']}
                out = {**kopf, 'status': res.get('status'), 'modell': res.get('model') or p['model'], 'anbieter': pid}
                if res.get('status') == 'completed': out['antwort'] = res.get('reply') or ''
                else: out['gruende'] = [str(x)[:80] for x in (res.get('reasons') or [])]
                return out
            wunsch = p['model']                                       # ein Agent mit eigenem lokalem Modell: nur dieses antwortet, ein anderes nie stillschweigend
            if not geladen:
                return {**kopf, 'status': 'no_model', 'modell': None}
            if not passend:
                return {**kopf, 'status': 'model_not_loaded', 'modell': wunsch, 'gruende': ['model_not_loaded']}
            modell = passend[0].get('identifier') or passend[0].get('modelKey')
            with self.lock:
                mission = rt.brain.create_mission('Coder-Agent: Frage an das lokale Modell', None, 'S1')
                anfrage = {'action': 'model_inference', 'provider': 'llama-cpp-server', 'model': modell, 'temperature': p['temperatur'],
                           'max_tokens': max_token, 'messages': list(messages)}          # eine Kopie: die Lese-Werkzeuge hängen später Nachrichten an
                if p['denken'] == 'aus': anfrage['reasoning_effort'] = 'none'          # Denken aus: weit weniger Ausgabe-Token, schneller (wie in der Harness)
                if 0 <= p['slot'] < int(passend[0].get('slots') or 1): anfrage['id_slot'] = p['slot']          # fester Platz: der Verlauf-Cache dieses Agenten bleibt erhalten
                anfrage['stream_guard'] = True          # der Wächter (runaway_guard.py) schließt die Verbindung, wenn sich das Modell nur noch wiederholt
                if lauf is not None: anfrage['stream'] = lauf.on_delta          # live: jedes Teilstück geht an den Lauf; ein Stopp wirft daraus und schließt die Verbindung
                res = rt.control.execute(mission, anfrage)
            if res.get('status') != 'completed':
                return {**kopf, 'status': 'failed', 'modell': modell, 'gruende': [str(res.get('reason_code') or res.get('error') or res.get('status'))[:60]]}
            r = res['model_result']
            antwort = str(r.get('content') or (r.get('message') or {}).get('content') or '').strip()
            ende = r.get('finish_reason')
            if ende == 'abgebrochen': return {**kopf, 'status': 'abgebrochen', 'modell': modell, 'teil': antwort}          # Stopp des Captains: nichts wird gemerkt
            if ende == 'runaway': return {**kopf, 'status': 'failed', 'modell': modell, 'gruende': ['runaway_wiederholung'], 'teil': antwort[:2000]}          # nur noch Wiederholung: das Modell wurde gestoppt
            out = {**kopf, 'status': 'completed' if antwort else 'failed', 'modell': modell, 'antwort': antwort, '_ende': ende,
                   **({} if antwort else {'gruende': ['model_answer_empty']})}
            verbrauch = self._coder_verbrauch(r.get('usage'), r.get('timings'))          # was der Server wirklich gerechnet hat (nie geschätzt)
            if verbrauch: out['verbrauch'] = verbrauch
            if 'id_slot' in anfrage: out['slot'] = anfrage['id_slot']
            return out

        out = frage_modell(p['max_token'])
        # Lese-Werkzeuge: besteht die Antwort nur aus LIES/LISTE/SUCHE-Zeilen, liest der Server (nur lesen, Sperrliste) und fragt mit dem Ergebnis noch einmal; höchstens RUNDEN_MAX Runden.
        gelesen = []
        if p['werkzeuge'] == 'lesen' and p['projekt']:
            leser = {'lies': lambda pf: self.coder_datei(p['projekt'], pf), 'liste': lambda pf: self.coder_dateien(p['projekt'], pf), 'suche': lambda q: self.coder_suche(p['projekt'], q)}
            for runde in range(coder_werkzeuge.RUNDEN_MAX):
                aufrufe = coder_werkzeuge.erkenne(out.get('antwort')) if out.get('status') == 'completed' else []
                if not aufrufe: break
                ergebnis, protokoll = coder_werkzeuge.ausfuehren(aufrufe, leser)
                gelesen += protokoll
                letzte = runde == coder_werkzeuge.RUNDEN_MAX - 1
                frei_zeichen = int((token['budget'] - p['max_token'] - coder_agent.harness_kontext.schaetzen(messages)) * coder_agent.harness_kontext.ZEICHEN_JE_TOKEN) - 400
                if frei_zeichen < 200:          # kein Platz mehr im Kontextbudget: die Antwort bleibt, wie sie ist
                    out['werkzeug_hinweis'] = 'kein_platz'
                    break
                if len(ergebnis) > frei_zeichen: ergebnis = ergebnis[:frei_zeichen] + ' … [gekürzt, kein Platz im Budget]'
                messages.append({'role': 'assistant', 'content': out['antwort']})
                messages.append({'role': 'user', 'content': 'Ergebnis deiner Lese-Werkzeuge:\n' + ergebnis + '\n\n' + ('Das war der letzte Lesevorgang. ' if letzte else '') + 'Antworte jetzt auf die Frage.'})
                out = frage_modell(p['max_token'])
            if gelesen: out['werkzeuge'] = gelesen[:20]
        # Abgeschnitten (Ende wegen Länge, oder ein Codeblock bleibt offen)? Dann genau eine zweite Frage mit größerem Budget (token_policy.escalate), nie blind dasselbe noch einmal.
        if out.get('status') == 'completed' and (out.get('_ende') == 'length' or str(out.get('antwort') or '').count('```') % 2 == 1):
            pol = getattr(rt, 'token_policy', None)
            if pol is not None:
                regel = pol.for_role(coder_agent.POLITIK_ROLLE.get(p['rolle'])) if coder_agent.POLITIK_ROLLE.get(p['rolle']) else dict(pol.config.default)
                groesser = pol.escalate({'max_tokens': p['max_token'], 'output_cap': min(regel['output_cap'], coder_agent.TOKEN[1])}, 0)
                if groesser:
                    zweite = frage_modell(groesser['max_tokens'])
                    if zweite.get('status') == 'completed':
                        out = {**zweite, 'eskaliert': {'von': p['max_token'], 'auf': groesser['max_tokens']}}
        out.pop('_ende', None)
        if lauf is not None and lauf.abbruch.is_set() and out.get('status') == 'completed':          # Cloud lässt sich nicht mitten im Satz stoppen: die fertige Antwort wird verworfen
            out = {**kopf, 'status': 'abgebrochen', 'modell': out.get('modell'), 'teil': str(out.get('antwort') or '')}
        rt.audit.append('CODER_AGENT', component='uix', payload={'route': p['route'], 'anbieter': out.get('anbieter'), 'modell': out.get('modell'),
                                                                'dateien': len(belegt), 'ausgelassen': len(ausgelassen), 'status': out.get('status'), 'modus': p['modus'],
                                                                'token': token['geschaetzt'], 'gekuerzt': token['gekuerzt'], 'eskaliert': bool(out.get('eskaliert'))})
        if ag is not None and out.get('status') == 'completed':
            with coder_agenten.LOCK:
                z = coder_agenten.verlauf_anhaengen(self._coder_agenten_laden(), aid, p['text'], out.get('antwort') or '')
                if vorspann: z = coder_agenten.post_leeren(z, aid)          # der Post ist mit dieser Antwort zugestellt
                atomic_write_json(self._coder_agenten_datei(), z)
            self._coder_verdichten_pruefen(aid, token['budget'])
        return out

    # ---- Verdichten: wird der gemerkte Verlauf eines Agenten zu lang, fasst das Modell die ältesten Beiträge zusammen (sonst ein Auszug ohne Modell, wie in der Harness)
    VERDICHTEN_ANTEIL = 0.35          # ab diesem Anteil des Kontextbudgets (in Zeichen) wird verdichtet
    VERDICHTEN_BEHALTEN = 4           # so viele neueste Beiträge bleiben im Wortlaut

    def _coder_verdichten_pruefen(self, aid, budget):
        with _KETTEN_INIT:
            if not hasattr(self, '_coder_verdichtet'): self._coder_verdichtet = set()
            if aid in self._coder_verdichtet: return
        with coder_agenten.LOCK: ag = coder_agenten.finde(self._coder_agenten_laden(), aid)
        if ag is None or len(ag['verlauf']) <= self.VERDICHTEN_BEHALTEN + 1: return
        grenze = int(budget * coder_agent.harness_kontext.ZEICHEN_JE_TOKEN * self.VERDICHTEN_ANTEIL)
        if sum(len(h['content']) for h in ag['verlauf']) <= grenze: return
        with _KETTEN_INIT: self._coder_verdichtet.add(aid)
        threading.Thread(target=self._coder_verdichten, args=(aid,), daemon=True, name='coder-verdichten').start()

    def _coder_verdichten(self, aid):
        try:
            with coder_agenten.LOCK: ag = coder_agenten.finde(self._coder_agenten_laden(), aid)
            if ag is None: return
            zu = ag['verlauf'][:-self.VERDICHTEN_BEHALTEN]
            if not zu: return
            zeilen = [('Frage: ' if h['role'] == 'user' else 'Antwort: ') + h['content'][:1200] for h in zu]
            text = ('Fasse den folgenden früheren Verlauf in höchstens 8 knappen Stichpunkten zusammen: Aufgabe, getroffene Entscheidungen, offene Punkte, wichtige Namen '
                    '(Dateien, Funktionen). Keine Einleitung, keine neuen Aussagen.\n\nBisherige Zusammenfassung: ' + (ag.get('zusammenfassung') or '(keine)')
                    + '\n\nNeuer Verlauf:\n' + '\n'.join(zeilen))[:coder_agent.TEXT_MAX]
            antwort = ''
            try:
                out = self.coder_agent({'text': text, 'route': ag['route'], 'provider': ag['provider'], 'model': ag['model'], 'projekt': '', 'dateien': [], 'modus': 'plan',
                                        'rolle': 'rueckblick', 'max_token': 700, 'temperatur': 0.1, 'denken': 'aus', 'zeitlimit': ag['zeitlimit'], 'kontext_token': ag['kontext_token']})
                if out.get('status') == 'completed': antwort = str(out.get('antwort') or '').strip()
            except Exception: antwort = ''
            art = 'modell'
            if not antwort:                                   # leer oder Fehler: ein Auszug ohne Modell (erste Sätze), damit der Verlauf trotzdem nicht ungebremst wächst
                from .harness import auszug as harness_auszug
                antwort = harness_auszug.auszug(ag.get('zusammenfassung') or '', [{'typ': 'captain' if h['role'] == 'user' else 'modell', 'text': h['content']} for h in zu],
                                                maximal=coder_agent.ZUSAMMENFASSUNG_MAX)
                art = 'auszug'
            with coder_agenten.LOCK:
                z = self._coder_agenten_laden()
                if coder_agenten.verdichten_anwenden(z, aid, zu, antwort): atomic_write_json(self._coder_agenten_datei(), z)
            self.runtime.audit.append('CODER_AGENT_VERDICHTET', component='uix', payload={'beitraege': len(zu), 'zeichen': len(antwort), 'art': art})
        finally:
            with _KETTEN_INIT: self._coder_verdichtet.discard(aid)

    # ---- Antwort-Läufe: eine Frage im Hintergrund mit Live-Text und Stopp (die IDE fragt den Stand ab); kein Warten mehr auf eine ganze Antwort
    ANTWORTEN_BEHALTEN = 20

    def _antworten(self):
        with _KETTEN_INIT:
            if not hasattr(self, '_coder_antworten_zustand'):
                self._coder_antworten_zustand = {'lock': threading.Lock(), 'liste': {}}
        return self._coder_antworten_zustand

    def coder_antworten_neu(self, payload):
        """Eine Frage starten (wie `/api/uix/coder/agent`, aber sofort zurück mit einer Kennung) oder mit `id` und `stopp` den Lauf anhalten."""
        z = self._antworten()
        if isinstance(payload, dict) and payload.get('stopp') is True:
            with z['lock']:
                lauf = z['liste'].get(str(payload.get('id') or ''))
                if lauf is None: raise ValueError('invalid_run')
                lauf['abbruch'].set()
                return {'quelle': 'ok', 'antwort': self._antwort_sicht(lauf)}
        if not isinstance(payload, dict): raise ValueError('invalid_payload')
        if payload.get('agent'):
            with coder_agenten.LOCK: vorhanden = coder_agenten.finde(self._coder_agenten_laden(), payload['agent']) is not None
            if not vorhanden: raise ValueError('invalid_agent')
        lauf = _CoderLauf('CL-' + secrets.token_hex(4).upper(), str(payload.get('agent') or ''))
        with z['lock']:
            z['liste'][lauf['id']] = lauf
            for alt in [k for k, v in z['liste'].items() if v['status'] != 'laeuft'][:-self.ANTWORTEN_BEHALTEN]: z['liste'].pop(alt, None)

        def lauf_ausfuehren():
            try:
                lauf['out'] = self.coder_agent(payload, lauf=lauf)
                lauf['status'] = {'abgebrochen': 'abgebrochen'}.get((lauf['out'] or {}).get('status'), 'fertig')
            except Exception as exc:
                lauf['out'] = {'status': 'failed', 'gruende': [str(exc)[:80] or type(exc).__name__]}
                lauf['status'] = 'fehler'
        threading.Thread(target=lauf_ausfuehren, daemon=True, name='coder-antwort').start()
        return {'quelle': 'ok', 'antwort': self._antwort_sicht(lauf)}

    @staticmethod
    def _antwort_sicht(lauf):
        return {'id': lauf['id'], 'agent': lauf['agent'], 'status': lauf['status'], 'text': ''.join(lauf['text'])[-20000:], 'denken': lauf['denken'][0], 'out': lauf['out']}

    def coder_antworten_lesen(self, payload=None):
        z = self._antworten()
        with z['lock']:
            return {'quelle': 'ok', 'antworten': [self._antwort_sicht(v) for v in z['liste'].values()]}

    def coder_verdichten_warten(self, sek=10):
        """Wartet, bis keine Verdichtung mehr läuft (beim Beenden und in Tests): der Hintergrundlauf soll keine Datei offen halten."""
        ende = time.monotonic() + sek
        while getattr(self, '_coder_verdichtet', None) and time.monotonic() < ende:
            time.sleep(0.02)

    BEWERTEN_TEXT = 4000          # Zeichen je Frage oder Antwort, die ins Lernsystem gehen (die Harness kürzt beim Eintragen weiter)

    def coder_agenten_bewerten(self, payload):
        """Lob (★) oder Korrektur (⚑) für eine Antwort eines Agenten: derselbe Speicher wie in der Harness (harness/belohnung.py, `runtime_data/harness/belohnungen`), den der Rückblick
        und das Werkzeug `belohnungen_lesen` auslesen. Eine Korrektur braucht die Worte des Captains (sie sind die Lehre). Dieselbe Antwort zählt nur einmal. Ins Audit kommt kein Text."""
        from .harness import belohnung as harness_belohnung
        art = payload['bewerten']
        with coder_agenten.LOCK: ag = coder_agenten.finde(self._coder_agenten_laden(), payload.get('id'))
        if ag is None: raise ValueError('invalid_agent')
        frage = str(payload.get('frage') or '').strip()[:self.BEWERTEN_TEXT]
        antwort = str(payload.get('antwort') or '').strip()[:self.BEWERTEN_TEXT]
        kommentar = str(payload.get('kommentar') or '').strip()[:600]
        if not antwort: raise ValueError('answer_required')
        if art == 'korrektur' and not kommentar: raise ValueError('comment_required')
        schluessel = (ag['id'], art, hash(antwort))
        with _KETTEN_INIT:
            if not hasattr(self, '_coder_bewertet'): self._coder_bewertet = set()
            if schluessel in self._coder_bewertet: return {'quelle': 'ok', 'urteil': art, 'schon': True}
            self._coder_bewertet.add(schluessel)
        satz = harness_belohnung.vermerken(self.project_root, 'Coder-Knopf', {'antwort_id': 'CA-' + ag['id'][3:] + '-' + str(abs(hash(antwort)) % 100000), 'text': antwort}, {'text': frage},
                                           sitzung_id=ag['id'], titel='Coder: ' + ag['name'], vorlage=ag['vorlage'] or None, modell=ag['model'] or ag['route'], quelle='knopf',
                                           art_urteil='korrektur' if art == 'korrektur' else 'lob', korrektur_text=kommentar if art == 'korrektur' else None)
        self.runtime.audit.append('CODER_BELOHNUNG', component='uix', payload={'urteil': art, 'rolle': ag['rolle'], 'vorlage': ag['vorlage'], 'route': ag['route']})
        return {'quelle': 'ok', 'urteil': satz['urteil'], 'zeit': satz['zeit']}

    def coder_agenten_weiter(self, payload):
        """Austausch: die Nachricht des Agenten `id` geht an den Agenten `an`; dessen Antwort kommt zurück und liegt als Post beim Absender
        (außer `zurueck` ist false). Beide Seiten bleiben Text; es gibt keine Werkzeuge und keinen Schreibweg."""
        von, an = payload.get('id'), payload.get('an')
        text = str(payload.get('text') or '').strip()[:coder_agent.TEXT_MAX - 400]
        if not text: raise ValueError('text_invalid')
        if von == an: raise ValueError('same_agent')
        with coder_agenten.LOCK:
            z = self._coder_agenten_laden()
            a_von, a_an = coder_agenten.finde(z, von), coder_agenten.finde(z, an)
        if a_von is None or a_an is None: raise ValueError('invalid_agent')
        rolle = a_von['name'] + (' · ' + a_von['vorlage'] if a_von['vorlage'] else '')
        out = self.coder_agent({'agent': an, 'text': f'Nachricht von Agent „{rolle}“:\n{text}', 'modus': payload.get('modus') or 'plan', 'dateien': []})
        if out.get('status') == 'completed' and payload.get('zurueck') is not False:
            with coder_agenten.LOCK:
                z = coder_agenten.post_ablegen(self._coder_agenten_laden(), von, a_an['name'], out.get('antwort') or '')
                atomic_write_json(self._coder_agenten_datei(), z)
        self.runtime.audit.append('CODER_AGENT_WEITER', component='uix', payload={'status': out.get('status'), 'zurueck': payload.get('zurueck') is not False})
        return {'quelle': 'ok', 'antwort': out}

    # ---- Ketten (coder_kette.py): Agenten arbeiten nacheinander und tauschen Ergebnisse und Rückfragen selbst aus; die Kette läuft im Hintergrund
    KETTEN_BEHALTEN = 10
    KETTE_WARTEN_S = 600          # so lange wartet eine Kette auf ein Modell, das der Captain laden muss (nichts wird von selbst geladen)
    KETTE_TAKT_S = 3
    KETTE_WIEDERHOLEN = 2          # so oft wird eine Frage nach einem vorübergehenden Cloud-Fehler wiederholt

    def _ketten(self):
        with _KETTEN_INIT:
            if not hasattr(self, '_coder_ketten_zustand'):
                self._coder_ketten_zustand = {'lock': threading.Lock(), 'liste': {}}
        return self._coder_ketten_zustand

    @staticmethod
    def _kette_sicht(k):
        return {key: k[key] for key in ('id', 'status', 'schritte', 'namen', 'aufgabe', 'protokoll', 'ergebnis', 'grund', 'urteil', 'runden', 'wartet', 'aktuell',
                                        'manager', 'phase', 'plan', 'zusammenfassung')}

    def _coder_bereitschaft(self, agenten):
        """Je Agent: der Weg als Text und ob sein Modell antworten kann (lokal: geladen; Cloud: Anbieter eingeschaltet und bereit). Der Manager bekommt das zum Planen."""
        server = getattr(self.runtime, 'llama_server', None)
        try: geladen = [m.get('identifier') or m.get('modelKey') for m in (server.loaded_models() if server is not None else [])]
        except Exception: geladen = []
        try: cloud = {a['id'] for a in self.coder_modelle()['cloud']['anbieter']}
        except Exception: cloud = set()
        out = {}
        for a in agenten:
            if a['route'] == 'cloud':
                out[a['id']] = {'weg': f'Cloud {a["provider"]} {a["model"]}', 'bereit': a['provider'] in cloud}
            else:
                bereit = any(coder_agent.modell_gleich(a['model'], g) for g in geladen) if a['model'] else bool(geladen)
                out[a['id']] = {'weg': 'lokal ' + (a['model'] or (str(geladen[0]) if geladen else '?')), 'bereit': bereit}
        return out

    def coder_ketten_lesen(self, payload=None):
        z = self._ketten()
        with z['lock']:
            return {'quelle': 'ok', 'ketten': [self._kette_sicht(k) for k in z['liste'].values()]}

    def coder_ketten_neu(self, payload):
        """Eine Kette starten (`schritte`: Agenten-Kennungen in der Reihenfolge, `aufgabe`, `runden`) oder mit `id` und `stopp` anhalten.
        Es läuft höchstens eine Kette zugleich: das lokale Modell antwortet ohnehin nacheinander."""
        z = self._ketten()
        if isinstance(payload, dict) and payload.get('stopp') is True:
            with z['lock']:
                k = z['liste'].get(str(payload.get('id') or ''))
                if k is None: raise ValueError('invalid_chain')
                k['stopp'] = True
                return {'quelle': 'ok', 'kette': self._kette_sicht(k)}
        with coder_agenten.LOCK: agenten = self._coder_agenten_laden()['agenten']
        bereit = self._coder_bereitschaft(agenten)
        teilnehmer = {a['id']: {'name': a['name'], 'rolle': a['rolle'], 'vorlage': a['vorlage'], **bereit[a['id']]} for a in agenten}
        mit_manager = isinstance(payload, dict) and bool(payload.get('manager'))          # mit `manager` plant dieser Agent die Kette und wertet sie aus (coder_manager.py)
        eingabe = coder_manager.pruefe_start(payload, teilnehmer) if mit_manager else coder_kette.pruefe_start(payload, teilnehmer)
        with z['lock']:
            if any(k['status'] == 'laeuft' for k in z['liste'].values()): raise ValueError('chain_running')
            kid = 'CK-' + secrets.token_hex(4).upper()
            schritte = [] if mit_manager else eingabe['schritte']
            k = {'id': kid, 'status': 'laeuft', 'stopp': False, 'schritte': schritte, 'namen': [teilnehmer[s]['name'] for s in schritte],
                 'aufgabe': eingabe['aufgabe'][:300], 'protokoll': [], 'ergebnis': '', 'grund': '', 'urteil': '', 'runden': 0, 'wartet': '', 'aktuell': '',
                 'manager': teilnehmer[eingabe['manager']]['name'] if mit_manager else '', 'phase': 'planung' if mit_manager else '', 'plan': None, 'zusammenfassung': ''}
            z['liste'][kid] = k
            for alt in list(z['liste'])[:-self.KETTEN_BEHALTEN]: z['liste'].pop(alt, None)
            sicht = self._kette_sicht(k)
        beteiligt = teilnehmer if mit_manager else {s: teilnehmer[s] for s in eingabe['schritte']}
        threading.Thread(target=self._kette_ausfuehren, args=(k, eingabe, beteiligt), daemon=True, name='coder-kette').start()
        return {'quelle': 'ok', 'kette': sicht}

    def _kette_audit(self, schritte, status, runden, manager):
        self.runtime.audit.append('CODER_KETTE', component='uix', payload={'schritte': schritte, 'status': status, 'runden': runden, 'manager': manager})

    def _kette_ausfuehren(self, k, eingabe, teilnehmer):
        lock = self._ketten()['lock']

        def frage(aid, text):
            modus = 'plan' if teilnehmer[aid]['rolle'] in ('planer', 'manager') else 'act'
            ende = time.monotonic() + self.KETTE_WARTEN_S
            versuche = 0
            while True:
                if k['stopp']: return {'status': 'abgebrochen'}
                out = self.coder_agent({'agent': aid, 'text': text, 'modus': modus, 'dateien': []})
                if out.get('status') == 'failed' and versuche < self.KETTE_WIEDERHOLEN and any(str(g).startswith(('cloud_api_error', 'cloud_api_http_429', 'cloud_api_http_5')) for g in out.get('gruende') or []):
                    versuche += 1                          # ein vorübergehender Fehler des Cloud-Anbieters (Zeitlimit, Überlast): noch einmal
                    time.sleep(self.KETTE_TAKT_S)
                    continue
                if out.get('status') not in ('model_not_loaded', 'no_model'):
                    with lock: k['wartet'] = ''
                    return out
                with lock: k['wartet'] = str(out.get('modell') or '')          # das Modell des Agenten ist nicht geladen: warten, der Captain lädt es
                if time.monotonic() >= ende: return out
                time.sleep(self.KETTE_TAKT_S)

        def melde(eintrag):
            with lock: k['protokoll'].append(eintrag); k['aktuell'] = eintrag['name']

        def phase(name, daten):
            with lock:
                k['phase'] = name
                if daten.get('plan'):                                   # der Plan des Managers: wer in welcher Reihenfolge und warum
                    k['plan'] = {'namen': daten['plan']['namen'], 'begruendung': daten['plan']['begruendung']}
                    k['schritte'], k['namen'] = daten['plan']['schritte'], daten['plan']['namen']

        def einstellen(neue):
            """Der Manager stellt Mitarbeiter ein: neue Agenten auf seinem Modell (Weg, Anbieter, Projekt), mit der Rolle und der Anweisung aus seinem Plan.
            Alles oder nichts: ein Fehler (zum Beispiel zu viele Agenten) legt keinen an."""
            with coder_agenten.LOCK:
                z = self._coder_agenten_laden()
                basis = coder_agenten.finde(z, eingabe['manager'])
                if basis is None: raise ValueError('invalid_manager')
                angelegt = {}
                slots = self._coder_slots() if basis['route'] == 'lokal' else 1
                for i, n in enumerate(neue):
                    eing = coder_agenten.pruefe_neu({'name': n['name'], 'route': basis['route'], 'provider': basis['provider'], 'model': basis['model'], 'projekt': basis['projekt'],
                                                     'rolle': n['rolle'], 'anweisung': n['anweisung'], 'temperatur': 0.3, 'max_token': 6000 if n['rolle'] == 'coder' else 1500,
                                                     'zeitlimit': basis['zeitlimit'], 'kontext_token': basis['kontext_token'], 'denken': basis['denken'],
                                                     'slot': (1 + i % (slots - 1)) if slots > 1 else -1})          # Pool wie in der Harness: der Manager hat Platz 0, die Angestellten 1, 2 …          # Mitarbeiter erben das Zeitlimit des Managers
                    z, a = coder_agenten.anlegen(z, eing)
                    t = teilnehmer[eingabe['manager']]
                    angelegt[n['name'].lower()] = (a['id'], {'name': a['name'], 'rolle': a['rolle'], 'vorlage': '', 'weg': t.get('weg'), 'bereit': t.get('bereit', True)})
                atomic_write_json(self._coder_agenten_datei(), z)
            return angelegt

        mit_manager = 'manager' in eingabe
        try:
            if mit_manager:
                res = coder_manager.lauf(eingabe['manager'], teilnehmer, eingabe['aufgabe'], frage, runden_max=eingabe['runden'], melde=melde, abbruch=lambda: k['stopp'], phase=phase,
                                         einstellen=einstellen)
            else:
                res = coder_kette.lauf(teilnehmer, eingabe['schritte'], eingabe['aufgabe'], frage, melde=melde, abbruch=lambda: k['stopp'], runden_max=eingabe['runden'])
            self._kette_audit(len(k['schritte']), res['status'], res['runden'], mit_manager)          # erst ins Audit, dann sichtbar fertig: wer auf das Ende wartet, findet den Eintrag
            with lock:
                k.update(status=res['status'], ergebnis=res['ergebnis'], grund=res['grund'], urteil=res['urteil'], runden=res['runden'], aktuell='', wartet='',
                         zusammenfassung=res.get('zusammenfassung', ''), phase='fertig' if mit_manager else '')
        except Exception as exc:
            self._kette_audit(len(k['schritte']), 'fehler', k['runden'], mit_manager)
            with lock: k.update(status='fehler', grund=type(exc).__name__[:40], aktuell='', wartet='')

    def modules_view(self, payload=None):
        """Was geladen ist, was abgelehnt wurde und warum, welche Shell läuft – die eine Liste, die das Werkzeug zeichnet."""
        manifest = self.gateway.manifest()
        config = self.gateway.registry.config()
        shells, _ = self.gateway._load('shells')
        tools, _ = self.gateway._load('tools')

        def public(folder, man, enabled=True):
            return {'id': man['id'], 'name': man.get('name') or man['id'], 'description': man.get('description') or '',
                    'version': man.get('version'), 'trust': man.get('trust'), 'origin': man.get('origin'),
                    'kind': man.get('kind'), 'slot': man.get('slot'), 'handles': man.get('handles') or [],
                    'routes': man.get('api') or [], 'folder': str(folder), 'enabled': enabled,
                    'required': man['id'] in self.REQUIRED_TOOLS,
                    'own_types': man.get('own_types') or [],
                    'gruppe': man.get('gruppe'), 'zweck': man.get('zweck'),        # Stufe 4: das Start-Menü der Harness ordnet danach ein
                    'umschalter': man.get('umschalter'),
                    'shells': man.get('shells'), 'profile': man.get('profile'), 'zelle': man.get('zelle'),       # Vertrag 1.1 (AM1)
                    'rollen': man.get('rollen') or [], 'shell_app': man.get('shell_app'), 'needs_apps': man.get('needs_apps') or {}, 'grundfunktionen': man.get('grundfunktionen'), 'grundfunktion': man.get('grundfunktion'), 'gf_warnungen': man.get('grundfunktionen_warnungen') or [],   # AM2-14/15
                    'preview': (Path(folder) / 'preview.png').is_file()}      # die Start-Shell fragt nicht ins Leere
        disabled = set(config['disabled'])
        return {'shell': manifest['config']['shell'],
                'shell_available': manifest['shell'] is not None,
                'shells': [dict(public(folder, man, man['id'] == config['shell']),
                                default=(man['id'] == self.gateway.registry.config()['shell']))     # Standard = uix.yaml, nicht die laufende Wahl
                           for folder, man in (shells[i] for i in sorted(shells))],
                'tools': [public(folder, man, man['id'] not in disabled) for folder, man in
                          (tools[i] for i in sorted(tools))],
                'rejected': manifest['rejected'],
                'templates': [str(self.gateway.registry.package_dir / 'tools' / '_template'),
                              str(self.gateway.registry.package_dir / 'shells' / '_template')],
                'note': 'Einbauen und Entfernen ändert nur local_config – der Projektordner wird dabei nie angefasst.'}

    def shell_standard(self, payload):
        """„Zum Standard machen“ in der Übersicht: schreibt die Shell in uix.yaml, ohne die laufende Ansicht zu wechseln.
        Kein Gate (eigene Form, wie die Wahl der Shell), aber im Audit."""
        from .uix_start import write_standard_shell
        wanted = str((payload or {}).get('shell') or '').strip()
        try:
            name = write_standard_shell(self.runtime.project_root, wanted)
        except ValueError:
            raise ValueError('unknown_shell')
        self.runtime.audit.append('UIX_STANDARD_SET', component='desk', payload={'shell': wanted})
        return {'status': 'set', 'shell': wanted, 'name': name,
                'note': f'{name} startet ab jetzt ohne Wahl. Die laufende Ansicht bleibt.'}

    def shell_set(self, payload):
        """Die aktive Shell wechseln. Kein Gate: eigene Form, mit einem Klick zurück – aber im Audit."""
        wanted = str((payload or {}).get('shell') or '').strip()
        shells = self.gateway.shells()
        if wanted not in shells:
            raise ValueError('unknown_shell')
        before = self.gateway.registry.config()['shell']
        if (payload or {}).get('nur_jetzt'):
            # Build 19: „Zur Übersicht“ aus einer Oberfläche – wie `START_SEDRA` ohne Argument: nur für diesen Lauf, die Wahl in
            # uix.yaml bleibt. Wer in der Übersicht eine Oberfläche nimmt, wählt ausdrücklich, und das hebt den Override auf.
            self.gateway.registry.shell_override = wanted
            self.runtime.audit.append('UIX_SHELL_VISIT', component='desk', payload={'from': before, 'to': wanted})
            self.events.publish('tools.refresh', {})
            return {'status': 'visit', 'shell': wanted, 'before': before,
                    'note': 'Nur für diesen Lauf – die gewählte Oberfläche bleibt in uix.yaml stehen.'}
        self.gateway.registry.save_config(shell=wanted)
        self.gateway.registry.shell_override = None     # eine ausdrückliche Wahl schlägt START_SEDRA <id> / --uebersicht dieses Starts
        self.runtime.audit.append('UIX_SHELL_CHANGED', component='desk', payload={'from': before, 'to': wanted})
        self.events.publish('tools.refresh', {})
        return {'status': 'set', 'shell': wanted, 'before': before,
                'note': 'Beim nächsten Öffnen der Seite ist die neue Shell da – der Loader lädt genau eine beim Start.'}

    def clients_view(self):
        """GET /api/uix/clients – die externen Clients (cli, mcp): vorhanden, Port, PID, Zeit; der Token bleibt in der Datei (G3 Stufe 5 N3)."""
        from . import uix_clients
        return {'clients': uix_clients.status(self.project_root), 'ordner': str(uix_clients.clients_dir(self.project_root))}

    def shelf_view(self):
        """GET /api/uix/shelf – die eigenen Ablagen je Shell (Build 19). Leer heißt: die Shell zeigt ihre Vorgabe."""
        return {'shelf': self.gateway.registry.shelf(), 'max': self.gateway.registry.SHELF_MAX,
                'chosen': str(self.gateway.registry._raw().get('shell') or desk_registry.DEFAULT_SHELL)}

    def shelf_save(self, payload):
        """POST /api/uix/shelf {shell, items|null} – eigene Form: Audit, kein Gate (Captain-Entscheidung 14.10.). Kein Eintrag
        führt etwas aus: ein Ort öffnet ein Fenster, ein Auftrag geht als Satz ins Gespräch und dort den gewohnten Weg."""
        shell = str((payload or {}).get('shell') or '').strip()
        if shell not in self.gateway.shells():
            raise ValueError('unknown_shell')
        items = (payload or {}).get('items')
        try:
            saved = self.gateway.registry.save_shelf(shell, items)
        except desk_registry.UixConfigError as exc:
            raise ValueError(str(exc)) from exc
        self.runtime.audit.append('UIX_SHELF_SAVED', component='desk',
                                  payload={'shell': shell, 'count': len(saved), 'reset': items is None,
                                           'kinds': sorted({e['kind'] for e in saved})})
        return {'status': 'saved' if items is not None else 'reset', 'shell': shell, 'items': saved}

    def tool_enabled(self, payload):
        """Ein Werkzeug an- oder abschalten (uix.yaml). Kein Gate, Audit – rückgängig mit demselben Knopf."""
        tool = str((payload or {}).get('id') or '').strip()
        on = bool((payload or {}).get('enabled'))
        if tool not in self.gateway.tools():
            raise ValueError('unknown_tool')
        if not on and tool in self.REQUIRED_TOOLS:
            # Ohne Gespräch gibt es kein Eingabefeld (Regel 1); ohne „Module“ käme der Captain nur über die Datei zurück.
            raise ValueError('tool_is_required:' + tool)
        config = self.gateway.registry.config()
        disabled = set(config['disabled'])
        disabled.discard(tool) if on else disabled.add(tool)
        self.gateway.registry.save_config(disabled=sorted(disabled))
        self.runtime.audit.append('UIX_TOOL_ENABLED' if on else 'UIX_TOOL_DISABLED', component='desk', payload={'id': tool})
        self.events.publish('tools.refresh', {})
        return {'status': 'on' if on else 'off', 'id': tool, 'disabled': sorted(disabled)}

    SCAFFOLD_ID = re.compile(r'^[a-z0-9-]{2,40}$')
    REQUIRED_TOOLS = ('talk', 'modules')      # das Gespräch (Vertrag) und der Weg zurück zu dieser Liste

    def module_scaffold(self, payload):
        """Aus der Vorlage ein eigenes Modul anlegen: kopieren, `id` auf den Ordnernamen setzen, prüfen, Audit.

        Kein Gate: der Inhalt ist unsere eigene Vorlage, kein fremder Code. Geprüft wird trotzdem – ein Modul, das gar nicht
        geladen würde, soll nicht erst entstehen."""
        kind = 'tools' if str((payload or {}).get('kind') or 'tool') == 'tool' else 'shells'
        mid = str((payload or {}).get('id') or '').strip()
        if not self.SCAFFOLD_ID.match(mid):
            raise ValueError('id_invalid')
        if mid in (self.gateway.tools() if kind == 'tools' else self.gateway.shells()):
            raise ValueError('module_id_already_installed')
        # Build 17: eine Shell aus Vorgabe (SPEC_SHELL_AUS_VORGABE_v1) – `vorgabe: true` nimmt die Vorlage, ein Objekt ist die Vorgabe selbst
        vorgabe = (payload or {}).get('vorgabe')
        if vorgabe is not None and kind != 'shells':
            raise ValueError('vorgabe_is_for_shells')
        if vorgabe is not None and not (vorgabe is True or isinstance(vorgabe, dict)):
            raise ValueError('vorgabe_invalid')
        template = self.gateway.registry.package_dir / kind / ('_vorgabe' if vorgabe is not None else '_template')
        if not template.is_dir():
            raise ValueError('template_missing')
        target = self.project_root / 'local_config' / kind / mid
        if target.exists():
            raise ValueError('folder_exists')
        # Gebaut wird in einem Ordner, der schon den richtigen Namen trägt: die Prüfung verlangt `id` = Ordnername, und ein
        # Zwischenname wie „routinen.im-bau“ fällt genau darüber. Der Punkt davor hält den Halter aus der Registrierung.
        holder = target.parent / ('.im-bau-' + mid)
        shutil.rmtree(holder, ignore_errors=True)
        staging = holder / mid
        staging.mkdir(parents=True)
        try:
            name = 'tool.yaml' if kind == 'tools' else 'shell.yaml'
            for item in sorted(template.iterdir()):
                if item.is_file():
                    shutil.copy2(item, staging / item.name)
            doc = yaml.safe_load((staging / name).read_text(encoding='utf-8'))
            key = 'tool' if kind == 'tools' else 'shell'
            doc[key]['id'] = mid
            doc[key]['name'] = (payload or {}).get('name') or mid
            doc[key]['trust'] = 'CAPTAIN'
            (staging / name).write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding='utf-8')
            if vorgabe is not None:
                vfile = staging / desk_gateway.VORGABE_FILE
                v = yaml.safe_load(vfile.read_text(encoding='utf-8')) if vorgabe is True else dict(vorgabe)
                if not isinstance(v, dict):
                    raise ValueError('vorgabe_invalid')
                v['id'] = mid; v['name'] = doc[key]['name']
                vfile.write_text(yaml.safe_dump(v, allow_unicode=True, sort_keys=False), encoding='utf-8')
            else:
                js = (staging / ('tool.js' if kind == 'tools' else 'shell.js'))
                js.write_text(js.read_text(encoding='utf-8').replace("id: 'beispiel'", f"id: '{mid}'")
                              .replace("'t-beispiel'", f"'t-{mid}'").replace("'sh-beispiel", f"'sh-{mid}"), encoding='utf-8')
                css = (staging / ('tool.css' if kind == 'tools' else 'shell.css'))
                if css.is_file():
                    css.write_text(css.read_text(encoding='utf-8').replace('.t-beispiel', f'.t-{mid}').replace('.sh-beispiel', f'.sh-{mid}'), encoding='utf-8')
            check = desk_gateway.check_tool if kind == 'tools' else desk_gateway.check_shell
            man, errors = check(yaml.safe_load((staging / name).read_text(encoding='utf-8')), staging, 'local')
            if errors:
                raise ValueError('scaffold_would_not_load:' + ','.join(errors)[:160])
            staging.replace(target)
        finally:
            shutil.rmtree(holder, ignore_errors=True)
        self.runtime.audit.append('UIX_MODULE_SCAFFOLDED', component='desk', payload={'kind': kind, 'id': mid, 'vorgabe': vorgabe is not None})
        self.events.publish('tools.refresh', {})
        note = ('Die Oberfläche steht – aus der Vorgabe, ohne Code. Nimm sie im Einstieg oder im Werkzeug „Module“; uix_check --shell ' + mid + ' prüft sie ganz.'
                if vorgabe is not None else 'Der Ordner liegt in local_config. Öffne ihn, schreib dein Werkzeug hinein, dann uix_check --tool ' + mid + '.')
        return {'status': 'created', 'id': mid, 'kind': kind, 'folder': str(target), 'note': note}

    # ---- Build 17: der Creator – aus Worten eine Vorgabe (desk/vorgabe.py); angelegt wird sie mit module_scaffold(vorgabe=…)
    def vorgaben_view(self, payload=None):
        """GET /api/uix/vorgaben – die drei Vorlagen (Reiter · Fenster · Seiten) mit Satz; und ob ein Modell für den Satz-Weg da ist."""
        try:
            self.runtime.model_router.choose(); model = True
        except Exception:
            model = False
        return {'templates': desk_vorgabe.templates(), 'model': model,
                'note': None if model else 'Kein Modell geladen – die drei Vorlagen gehen auch ohne.'}

    def vorgabe_propose(self, payload):
        """POST /api/uix/vorgabe {text, id, name} – SEDRA macht aus dem Satz eine Vorgabe, gegen das Schema erzwungen und geprüft.
        Legt nichts an: der Captain sieht Satz und Skizze und sagt „So anlegen“."""
        p = payload or {}
        mid = str(p.get('id') or 'meine').strip()
        if not self.SCAFFOLD_ID.match(mid):
            raise ValueError('id_invalid')
        out = desk_vorgabe.propose(self.runtime.model_router, p.get('text'), shell_id=mid, name=(p.get('name') or '').strip() or None)
        self.runtime.audit.append('UIX_VORGABE_PROPOSED', component='desk', payload={'id': mid, 'rounds': out['rounds'], 'chars': len(str(p.get('text') or ''))})
        return out

    def guard_datenschutz(self, payload):
        """POST /api/guard/datenschutz {an} – Modus „Datenschutz EU“ an/aus. Ohne `an` nur der Zustand. Aus = Personenbezug und besondere
        Daten gehen für die Cloud nicht mehr in die Sperre (Logbuch zählt weiter); Schlüssel und Fremdanweisungen bleiben gesperrt."""
        guard = self.content_guard
        if guard is None:
            raise ValueError('no_guard')
        p = payload or {}
        if 'an' in p:
            if not isinstance(p['an'], bool):
                raise ValueError('an_bool_required')
            guard.set_datenschutz_eu(p['an'], wer='captain')
        return {'datenschutz_eu': guard.datenschutz_eu,
                'satz': ('Datenschutz EU ist an: Personenbezug und besondere Daten gehen nicht in die Cloud.' if guard.datenschutz_eu else
                         'Datenschutz EU ist aus: Personenbezug wird für die Cloud nur gezählt, nicht gesperrt. Schlüssel und Fremdanweisungen bleiben gesperrt.')}

    def vorpruefung(self, payload):
        """POST /api/guard/vorpruefung {text, route, model} – beratend, blockt nie, liefert nie den Text zurück."""
        from .core.vorpruefung import vorpruefen
        guard = self.content_guard
        p = payload or {}
        return vorpruefen(p.get('text'), str(p.get('route') or 'local'), str(p.get('model') or ''),
                          datenschutz_eu=getattr(guard, 'datenschutz_eu', True))

    def guard_probe(self, payload):
        """POST /api/guard/probe {text, trust, route} – was der Inhaltsschutz täte. Kein Modell, kein Speicher, keine Zählung."""
        from .gateway.probe import probe
        guard = self.content_guard
        if guard is None:
            raise ValueError('no_guard')
        p = payload or {}
        try:
            return probe(guard, p.get('text'), str(p.get('trust') or 'untrusted'), str(p.get('route') or 'local'))
        except ValueError as exc:
            raise ValueError(str(exc))

    # ---- Build 19: das KI GateWay (gateway/vorgang.py, SPEC_GATEWAY_VORGANG_v1) – ein Vorgang nach dem Studio Flow
    GATEWAY_ACTION = 'gateway_release'

    @property
    def gw(self):
        store = self.__dict__.get('_gateway')
        if store is None:
            from .gateway.vorgang import GateWay
            store = self.__dict__['_gateway'] = GateWay(self.project_root, self.runtime.audit)
            store.entwuerfe_max_stunden = lambda: (self.richtlinie.daten['aufbewahrung'].get('entwuerfe_stunden') if self.richtlinie.aktiv else None)    # AM7-18: die Richtlinie ist die Obergrenze
        return store

    @property
    def gw_wissen(self):
        """Die Wissensbasis des GateWay (gateway/wissen.py): Regelbuch, Leitfaden, Live-Zustand – SEDRAs Blick auf seine Arbeitsumgebung."""
        w = self.__dict__.get('_gw_wissen')
        if w is None:
            from .gateway.wissen import GatewayWissen
            w = self.__dict__['_gw_wissen'] = GatewayWissen(self.project_root, self.gw)
        return w

    @property
    def fisch(self):
        """Der Fisch (19.10.2026, fisch/hub.py): Übersetzer, Nachrichten aus gegebenen Quellen, Transkripte – die Werkzeuge der Shell „Fisch“."""
        f = self.__dict__.get('_fisch')
        if f is None:
            from .fisch.hub import FischHub
            f = self.__dict__['_fisch'] = FischHub(self)
        return f

    @property
    def sprache(self):
        """Der Kern „Sprache“ (19.10.2026, sprache/hub.py): Aufnehmen und Sprache → Text für jede Shell – Provider auf dem Rechner (whisperx, whisper-ctranslate2, whisper)."""
        s = self.__dict__.get('_sprache')
        if s is None:
            from .sprache.hub import SpracheHub
            s = self.__dict__['_sprache'] = SpracheHub(self)
        return s

    @property
    def arbeitsplatz(self):
        """Build 24 (B6-G-06, Klaus 15.10. 19:22): die Wissensbasis über den Arbeitsplatz – die Oberflächen, ihre Orte und Anleitungen,
        und was gerade wartet. Wie gw_wissen: deterministisch, vor dem Modell, nichts läuft von allein."""
        w = self.__dict__.get('_arbeitsplatz')
        if w is None:
            from .desk.arbeitsplatz import ArbeitsplatzWissen, module_aus_registry
            w = self.__dict__['_arbeitsplatz'] = ArbeitsplatzWissen(self.project_root, self.arbeitsplatz_stand, module_aus_registry(self.gateway.registry))
            if w.befunde:
                self.runtime.audit.append('UIX_ARBEITSPLATZ_BEFUND', component='uix', payload={'befunde': w.befunde[:20]})
        return w

    def aktive_shell(self):
        try:
            return self.gateway.registry.config().get('shell')
        except Exception:
            return None

    def arbeitsplatz_stand(self):
        """Der Live-Stand des Arbeitsplatzes aus den Lesewegen, die es schon gibt – nur Zahlen und Namen, kein Text eines Vorgangs."""
        def safe(fn, default):
            try: return fn()
            except Exception: return default
        decisions = safe(lambda: self.decisions_view().get('items') or [], [])
        missions = safe(self.missions, [])
        boundaries = safe(lambda: self.boundaries_view(), {})
        models = safe(self.models_view, {})
        vorgaenge = safe(lambda: self.gw.liste(), [])
        loaded = next((r['id'] for r in (models.get('recipes') or []) if r.get('loaded')), None)
        return {'shell': self.aktive_shell(), 'entscheidungen': len(decisions),
                'gateway_gesamt': len(vorgaenge), 'gateway_wartend': sum(1 for v in vorgaenge if v.get('zustand') in ('GEPRUEFT', 'WARTET', 'ENTWURF')),
                'aufgaben_offen': sum(1 for m in missions if m.get('offen')),
                'aufgaben_wartend': sum(1 for m in missions if m.get('offen') and (m.get('pending_gates') or 0) > 0),
                'grenzen_bestaetigt': bool(boundaries.get('confirmed')) if boundaries.get('project_id') else None,
                'modell_geladen': loaded, 'projekte': len(safe(self.projects.list, []))}

    def gateway_frage(self, payload):
        """POST /api/gateway/frage {frage, vorgang?} – die Antwort der Wissensbasis, ohne Modell. Audit ohne Text."""
        p = payload or {}
        frage = str(p.get('frage') or '').strip()
        if not frage or len(frage) > 20000:
            raise ValueError('frage_required')
        out = self.gw_wissen.antwort(frage, (str(p['vorgang']) if p.get('vorgang') else None))
        self.runtime.audit.append('UIX_CHAT_GATEWAY_WISSEN', component='gateway', payload={'art': out['art'], 'actions': len(out['ui_actions']), 'via': 'frage'})
        return out

    def gateway_wissen_eintrag(self, payload):
        """POST /api/gateway/wissen {frage, antwort} – eigener Eintrag des Nutzers (Klaus 15.10.: ohne Gate, nur Audit). Kein Vorgangstext."""
        p = payload or {}
        frage, antwort = str(p.get('frage') or '').strip(), str(p.get('antwort') or '').strip()
        if not frage or not antwort or len(frage) > 300 or len(antwort) > 2000:
            raise ValueError('eintrag_invalid')
        self.gw_wissen.eintragen(frage, antwort)
        self.runtime.audit.append('GW_WISSEN_EINTRAG', component='gateway', payload={'laenge_frage': len(frage), 'laenge_antwort': len(antwort)})
        return {'status': 'gemerkt'}

    def _gw_error(self, exc):
        from .gateway.vorgang import GatewayError
        if isinstance(exc, GatewayError):
            raise ValueError(str(exc))
        raise exc

    def update_suche(self, payload=None):
        """POST /api/update/suche – nur nachsehen, auf Klick: die Versions-Tags des öffentlichen Repositorys. Schreibt nichts."""
        from .update_suche import suche
        r = suche()
        self.runtime.audit.append('UPDATE_SUCHE', component='update', payload={'status': r['status'], 'neueste': r['neueste']})
        return r

    def update_vorschau(self, payload=None):
        """POST /api/update/vorschau – lädt den gewählten Release-Tag in den Staging-Ordner (nicht ins Programm), prüft das Manifest
        und nennt Dateien und Rechteänderungen. Übernommen wird erst mit /api/update/uebernehmen und der Rechte-Bestätigung."""
        from .update_holen import herunterladen
        from .update_anwenden import MANIFEST, plan
        tag = str((payload or {}).get('tag') or '')
        stand = herunterladen(INSTALLATION, tag)
        manifest = stand / MANIFEST
        if not manifest.is_file():
            raise ValueError('update_manifest_fehlt')
        manifest_text = manifest.read_text(encoding='utf-8')
        p = plan(stand, INSTALLATION, manifest_text)
        self.runtime.audit.append('UPDATE_VORSCHAU', component='update', payload={'tag': tag, 'geaendert': len(p['dateien_geaendert']), 'rechte': len(p['rechte'])})
        # Härtung E1 (30.10.): die Übernahme ist ein Gate mit Einmal-Token – gebunden an Tag, Manifest-Hash und die gezeigte Rechteliste.
        # Vorher reichten zwei POSTs mit dem Browser-Token (der Rechte-Schlüssel stand in der Vorschau-Antwort) für einen Programmtausch.
        binding = {'tag': tag, 'file_sha256': hashlib.sha256(manifest_text.encode('utf-8')).hexdigest(), 'rechte_schluessel': p['rechte_schluessel'],
                   'rechte': list(p['rechte']), 'geaendert': len(p['dateien_geaendert']), 'entfallen': len(p['dateien_entfallen']),
                   'describe': f'Update {tag} übernehmen: {len(p["dateien_geaendert"])} Dateien geändert, {len(p["dateien_entfallen"])} entfallen'}
        req = self._gate_request(binding['describe'], self.UPDATE_ACTION, 'update:' + tag, binding,
                                 risks=['Programmdateien werden ersetzt (Sicherung liegt daneben; Rückweg /api/update/zurueck)', 'wirkt nach dem Neustart von SEDRA']
                                       + [f'Rechte: {r}' for r in p['rechte'][:8]], context_key='update_request')
        self._remember('update', req)
        return {'tag': tag, 'anzahl': p['anzahl'], 'geaendert': p['dateien_geaendert'], 'entfallen': p['dateien_entfallen'],
                'rechte': p['rechte'], 'rechte_schluessel': p['rechte_schluessel'], 'wirkt': 'nach dem Neustart von SEDRA',
                'mission_id': req['mission_id'], 'gate_id': req['gate']['gate_id']}

    UPDATE_ACTION = 'update_apply'

    def update_uebernehmen(self, payload=None):
        """POST /api/update/uebernehmen {mission_id} – übernimmt den vorbereiteten Stand nach „Freigeben und anwenden“ (Härtung E1):
        Einmal-Token, Bindung an Tag und Manifest-Hash; die Rechteliste ist die aus der Vorschau (`rechte_schluessel` in der Bindung)."""
        from .update_anwenden import MANIFEST, anwenden
        mission_id = str((payload or {}).get('mission_id') or '').strip()
        if not mission_id:
            raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            binding = (m.get('context') or {}).get('update_request')
            if not binding:
                raise ValueError('not_an_update_request')
            tag = binding['tag']
            stand = INSTALLATION / 'local_config' / 'update' / 'staging' / tag
            if not (stand / MANIFEST).is_file():
                raise ValueError('update_nicht_vorbereitet')
            manifest_text = (stand / MANIFEST).read_text(encoding='utf-8')
            binding = self._spend_approval(m, mission_id, 'update_request', self.UPDATE_ACTION, lambda b: 'update:' + b['tag'],
                                           hashlib.sha256(manifest_text.encode('utf-8')).hexdigest())
            bestaetigt = str((payload or {}).get('rechte_schluessel') or binding['rechte_schluessel'])
            r = anwenden(stand, INSTALLATION, manifest_text, bestaetigt, tag)
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'update', 'tag': tag, 'geaendert': r['geaendert'], 'entfallen': r['entfallen'], 'sicherung': r['sicherung']}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
        self.runtime.audit.append('UPDATE_UEBERNOMMEN', component='update', mission_id=mission_id, payload={'tag': tag, 'geaendert': r['geaendert'], 'entfallen': r['entfallen']})
        self.events.publish('decision.answered', {'id': 'request:' + mission_id, 'kind': 'request:update', 'way': 'freigeben_und_anwenden'})
        return r

    def update_zurueck(self, payload=None):
        """POST /api/update/zurueck – stellt die letzte Sicherung wieder her. Wirkung nach dem Neustart."""
        from .update_anwenden import zurueck
        r = zurueck(INSTALLATION)
        self.runtime.audit.append('UPDATE_ZURUECKGESETZT', component='update', payload={'version': r['version']})
        return r

    def gateway_cloud(self):
        """Der Cloudweg des GateWay. `anbieter`: die eingeschalteten Cloud-Anbieter (config/cloud_providers.yaml, Schlüssel per Umgebungsvariable),
        `bereit`: die davon, deren Schlüssel gesetzt ist (health() liest nur den Schlüssel, kein Netzwerk). Ohne Anbieter ist es die Simulation."""
        adapters = [a for a in self.runtime.model_router.adapters.values() if getattr(a, 'route', 'local') == 'cloud']
        ready = [a.id for a in adapters if a.health()]
        return {'modus': 'anbieter' if adapters else 'simuliert', 'anbieter': [a.id for a in adapters], 'bereit': ready,
                'fehler': getattr(self.runtime, 'cloud_providers_error', None)}

    def gateway_list(self, payload=None):
        """GET /api/gateway/vorgaenge – die Vorgänge, die Vorgaben und die Textdateien des Projekts, die ein Vorgang mitnehmen darf."""
        from .gateway import klassen, wissen
        from .gateway.vorgang import LESBAR
        files = []
        project = self._active_project()
        if project:
            try:
                ws = self.runtime.filesystem_tool._resolve(project['workspace_path'], must_exist=True)
                for p in sorted(ws.rglob('*')):
                    if p.is_file() and p.suffix.lower() in LESBAR and '/.' not in p.as_posix()[len(ws.as_posix()):] and len(files) < 200:
                        files.append({'pfad': p.relative_to(ws).as_posix(), 'bytes': p.stat().st_size})
            except Exception:
                files = []
        # Das geladene Modell aus dem Serverstatus, nicht über choose(): choose() prüft jeden Anbieter mit Zeitlimit (2 s ohne Modell)
        try:
            server = getattr(self.runtime, 'llama_server', None)
            loaded = server.loaded_models() if server is not None else []
            model = (loaded[0].get('identifier') or loaded[0].get('modelKey')) if loaded else None
        except Exception:
            model = None
        # Hochgeladene Dateien (Eingang) stehen vor den Projektdateien; ihr Name ist der Schlüssel, unter dem sie geprüft werden
        eingang = [{'pfad': p.name, 'bytes': p.stat().st_size, 'eingang': True} for p in sorted(self.gateway_eingang().iterdir()) if p.is_file()]
        files = eingang + files
        return {'vorgaenge': self.gw.liste(), 'vorgaben': self.gw.vorgaben(), 'dateien': files, 'modell': model, 'zwecke': self.gw.zwecke(),
                'cloud': self.gateway_cloud(),
                'merkmale': [{'id': k, 'name': v[0], 'klasse': v[1], 'manuell': k in klassen.MANUELL} for k, v in klassen.MERKMALE.items()],
                'klassen': [{'id': k, 'name': klassen.KLASSE_WORT[k]} for k in klassen.KLASSEN],
                'regeln': [klassen.regel(r) for r in klassen.REGELN], 'policy_version': klassen.POLICY_VERSION, 'regelwerk': klassen.REGELWERK,
                'leitfaden': wissen.leitfaden(), 'schritt_von_zustand': dict(wissen.SCHRITT_VON_ZUSTAND),
                'nicht_im_mvp': ['Kein Versand – der Entwurf bleibt hier.',
                                 'Cloud nur über einen eingeschalteten Anbieter; ohne Anbieter bleibt es bei der Simulation. Personenbezug geht nie in die Cloud (R-01).',
                                 'Anhänge nur .md, .txt und .docx; PDF und .doc sind nicht dabei.', 'Keine Rollen: der Nutzer ist die Prüfung.',
                                 'MCP/Agenten nur dokumentiert, nicht angebunden.']}

    def gateway_get(self, vid):
        try:
            v = self.gw.get(vid)
        except Exception as exc:
            self._gw_error(exc)
        e = self.gw.entwurf(v.id)
        out = v.oeffentlich()
        out['entwurf'] = None if e is None else {'text': e.text, 'sha256': e.sha256, 'weg': e.weg, 'modell': e.modell, 'erstellt': e.erstellt,
                                                 'loeschen_am': e.loeschen_am, 'pruefung': e.pruefung, 'rechecks': e.rechecks,
                                                 'kennzeichnung': e.kennzeichnung or e.kennzeichnen()}
        out['freigabe_offen'] = v.mission_id if v.zustand == 'WARTET' else None
        out['an_rolle'] = 'pruefung' if self._a01_an_pruefung(v) else None             # AM7-15: wer hier entscheidet
        return out

    def _a01_an_pruefung(self, v):
        """AM7-15: wahr, wenn eine Richtlinie die Rolle `sachbearbeitung` setzt und der Vorgang den Merkmal A01 trägt (R-13, von Hand gesetzt). Die Rolle `pruefung` (und `betreiber`) entscheidet selbst."""
        rl = self.richtlinie
        return bool(rl.aktiv and rl.rolle == 'sachbearbeitung' and v.einstufung and any(m.get('id') == 'A01' for m in v.einstufung.get('merkmale') or []))

    def gateway_new(self, payload):
        try:
            v = self.gw.neu((payload or {}).get('titel'), (payload or {}).get('wunsch') or 'local')
        except Exception as exc:
            self._gw_error(exc)
        self.events.publish('tools.refresh', {})
        return self.gateway_get(v.id)

    def gateway_eingang(self):
        """Der Eingang des GateWay für Dateien, die der Nutzer hochlädt (ohne Projekt). Liegt unter local_config, nie in git."""
        folder = self.project_root / 'local_config' / 'gateway' / 'eingang'
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def gateway_upload(self, payload):
        """POST /api/gateway/upload {name, data} – eine Datei (.md, .txt, .docx, bis 2 MB, Base64) in den Eingang des GateWay legen.
        Nichts wird ausgeführt. Ist der Text nicht lesbar, wird die Datei sofort wieder entfernt."""
        import base64, binascii
        from .gateway.dokumente import lies_datei, DokumentFehler
        p = payload or {}
        name = Path(str(p.get('name') or '').strip()).name
        if not name or name.startswith('.') or Path(name).suffix.lower() not in ('.md', '.txt', '.docx'):
            raise ValueError('dateityp_nicht_erlaubt')
        try:
            raw = base64.b64decode(str(p.get('data') or ''), validate=True)
        except (binascii.Error, ValueError):
            raise ValueError('daten_ungueltig')
        if not raw or len(raw) > 2_000_000:
            raise ValueError('datei_zu_gross_oder_leer')
        target = self.gateway_eingang() / name
        target.write_bytes(raw)
        try:
            lies_datei(target)
        except DokumentFehler as exc:
            target.unlink(missing_ok=True)
            raise ValueError('dokument_nicht_lesbar:' + str(exc)[:80])
        self.runtime.audit.append('GW_DATEI_HOCHGELADEN', component='gateway', payload={'endung': target.suffix.lower(), 'bytes': len(raw)})
        return {'name': name, 'bytes': len(raw)}

    # ---- Vorschau und Ausgabe (Spezifikation Gateway, Abschnitt 3): nur das Original wird gelesen; die Ausgabe geht in den Ausgang
    GW_REGEL = {'ORT': 'O-1', 'ADDRESS': 'O-1', 'PERSON': 'R-01', 'COMPANY': 'R-01', 'EMAIL': 'R-01', 'PHONE': 'R-01',
                'CUSTOMER_ID': 'R-01', 'TERM': 'R-01'}

    def _gw_fundstellen(self, name):
        """(Dateiname, Text, Fundstellen) eines Originals im Eingang. Dieselbe Erkennung wie beim Prüfen (b6core)."""
        from .gateway import ablage
        from .gateway.dokumente import lies_datei, DokumentFehler
        from .core.b6core import pseudo
        from .core.b6core.normalize import normalize
        from .core.b6core.privacy import scan_text
        try:
            path = self.gateway_eingang() / ablage.sicherer_name(name)
        except ablage.AblageFehler as exc:
            raise ValueError(str(exc))
        if not path.is_file(): raise ValueError('original_nicht_gefunden')
        try: raw = lies_datei(path)
        except DokumentFehler as exc: raise ValueError('dokument_nicht_lesbar:' + str(exc)[:80])
        text = normalize(raw).clean
        spans = pseudo.collect_spans(text, scan_text('GW', text))
        # Gemerkte Vorgaben gelten vor den Regeln (Spezifikation 6b): jedes Vorkommen eines gemerkten Textes wird Fundstelle,
        # auch wenn die Regeln es übersehen. Überlappt eine Regel-Fundstelle, bleibt die Regel.
        import re as _re
        from .gateway import vorgaben_text as _vt
        try:
            gemerkt = _vt.laden(self.project_root)
        except _vt.VorgabeFehler:
            gemerkt = []
        for e in gemerkt:
            if not e.get('text'): continue
            for m in _re.finditer(_re.escape(e['text']), text, _re.IGNORECASE):
                a, b = m.start(), m.end()
                if any(a < sb and sa < b for sa, sb, _ in spans): continue
                spans.append((a, b, e.get('typ', 'TERM')))
        spans.sort()
        fund = [{'id': i, 'start': a, 'end': b, 'text': text[a:b], 'typ': t, 'regel': 'Vorgabe' if any(e.get('typ') == t and str(e.get('text', '')).casefold() == text[a:b].casefold() for e in gemerkt) else self.GW_REGEL.get(t, '')} for i, (a, b, t) in enumerate(spans)]
        return path.name, text, fund

    # ---- gemerkte Vorgaben (Spezifikation 5.3): global, Vorschlag statt stiller Ersetzung; das Audit nennt nie den Text
    def gateway_vorgaben_liste(self, payload=None):
        from .gateway import vorgaben_text as vt
        try:
            return {'vorgaben': vt.laden(self.project_root)}
        except vt.VorgabeFehler as exc:
            raise ValueError(str(exc))

    def gateway_vorgabe_merken(self, payload):
        from .gateway import vorgaben_text as vt
        p = payload or {}
        try:
            e = vt.merken(self.project_root, str(p.get('text') or ''), str(p.get('typ') or ''), str(p.get('art') or ''),
                          str(p.get('platzhalter') or ''))
        except vt.VorgabeFehler as exc:
            raise ValueError(str(exc))
        self.runtime.audit.append('GW_VORGABE_GEMERKT', component='gateway', payload={'typ': e['typ'], 'art': e['art']})
        return e

    def gateway_vorgabe_loeschen(self, payload):
        from .gateway import vorgaben_text as vt
        vid = str((payload or {}).get('id') or '')
        try:
            ok = vt.loeschen(self.project_root, vid)
        except vt.VorgabeFehler as exc:
            raise ValueError(str(exc))
        if not ok: raise ValueError('vorgabe_nicht_gefunden')
        self.runtime.audit.append('GW_VORGABE_GELOESCHT', component='gateway', payload={'id': vid})
        return {'status': 'geloescht', 'id': vid}

    def gateway_vorschau(self, payload):
        """POST /api/gateway/vorschau {name} – der Text des Originals mit allen Fundstellen. Nur lesen, kein Modell."""
        from .gateway import vorgaben_text as vt
        name, text, fund = self._gw_fundstellen(str((payload or {}).get('name') or ''))
        try:
            vorschlaege = vt.vorschlaege(vt.laden(self.project_root), fund)
        except vt.VorgabeFehler as exc:
            raise ValueError(str(exc))
        return {'name': name, 'text': text, 'fundstellen': fund, 'vorschlaege': vorschlaege}

    def gateway_ausgabe(self, payload):
        """POST /api/gateway/ausgabe {name, auswahl:[{id, art}], ziel} – gewählte Stellen ersetzen (art: ersetzen | behalten | entfernen),
        gleicher Text wird überall gleich ersetzt, und die Fassung geht in den Ausgang. Das Original bleibt unverändert."""
        from .gateway import ablage
        p = payload or {}
        name, text, fund = self._gw_fundstellen(str(p.get('name') or ''))
        by_id = {f['id']: f for f in fund}
        ersatz, nummern, vorgaben = {}, {}, []
        for sel in (p.get('auswahl') or []):
            try:
                f = by_id[int(sel.get('id'))]
            except (TypeError, ValueError, KeyError):
                raise ValueError('fundstelle_unbekannt')
            art = str(sel.get('art') or '')
            if art not in ('ersetzen', 'behalten', 'entfernen'): raise ValueError('vorgabe_unbekannt')
            key = (f['typ'], f['text'].casefold())
            if art == 'behalten':
                vorgaben.append({'art': 'behalten', 'typ': f['typ']}); continue
            if art == 'entfernen':
                repl = ''
            else:
                if key not in nummern:
                    nummern[key] = sum(1 for k in nummern if k[0] == f['typ']) + 1
                repl = '<%s_%03d>' % (f['typ'], nummern[key])
            vorgaben.append({'art': art, 'typ': f['typ'], 'platzhalter': repl})
            for g in fund:                                   # für alle gleichen Stellen im Dokument
                if (g['typ'], g['text'].casefold()) == key: ersatz[g['start']] = (g['end'], repl)
        out = text
        for a in sorted(ersatz, reverse=True):
            b, repl = ersatz[a]
            out = out[:a] + repl + out[b:]
        try:
            v = ablage.speichern_unter(self.project_root, name, out, str(p.get('ziel') or ''), vorgaben)
        except ablage.AblageFehler as exc:
            raise ValueError(str(exc))
        self.runtime.audit.append('GW_AUSGABE_GESPEICHERT', component='gateway',
                                  payload={'ziel': v['name'], 'original_sha256': v['original_sha256'], 'vorgaben': len(vorgaben)})
        return {'name': v['name'], 'ordner': 'Ausgang', 'vermerk': v}

    def gateway_arbeitskopie(self, payload):
        """POST /api/gateway/arbeitskopie {name} – eine Arbeitskopie des Originals (Original bleibt, bekommt einen Vermerk)."""
        from .gateway import ablage
        try:
            kopie = ablage.arbeitskopie(self.project_root, str((payload or {}).get('name') or ''))
        except ablage.AblageFehler as exc:
            raise ValueError(str(exc))
        self.runtime.audit.append('GW_ARBEITSKOPIE', component='gateway', payload={'endung': kopie.suffix.lower()})
        return {'name': kopie.name, 'ordner': 'Arbeitskopien'}

    def gateway_speichern_unter(self, payload):
        """POST /api/gateway/speichern-unter {quelle, ziel, text, vorgaben} – die bearbeitete Fassung in den Ausgang, mit Vermerk.
        Das Audit enthält Namen, Prüfsumme und die Art der Vorgaben, nie den Text."""
        from .gateway import ablage
        p = payload or {}
        try:
            v = ablage.speichern_unter(self.project_root, str(p.get('quelle') or ''), str(p.get('text') or ''),
                                       str(p.get('ziel') or ''), p.get('vorgaben') or [])
        except ablage.AblageFehler as exc:
            raise ValueError(str(exc))
        self.runtime.audit.append('GW_AUSGABE_GESPEICHERT', component='gateway',
                                  payload={'ziel': v['name'], 'original_sha256': v['original_sha256'], 'vorgaben': len(v['vorgaben'])})
        return {'name': v['name'], 'ordner': 'Ausgang', 'vermerk': v}

    def gateway_pruefen(self, payload):
        """POST /api/gateway/pruefen {id, anfrage, dokument?, wunsch?, manuell?, zweck?, verantwortlich?} – liest die Datei aus dem Projekt;
        nichts verlässt den Rechner. Zweck und verantwortliche Person (G-05) werden Teil der Bindung."""
        p = payload or {}
        vid = str(p.get('id') or '').strip()
        dokument = None
        name = str(p.get('dokument') or '').strip()
        if name:
            eingang = self.gateway_eingang()
            if Path(name).name == name and (eingang / name).is_file():
                path = eingang / name                 # eine hochgeladene Datei hat Vorrang vor dem Projekt
            else:
                project = self._active_project()
                if not project:
                    raise ValueError('no_project')
                ws = self.runtime.filesystem_tool._resolve(project['workspace_path'], must_exist=True)
                path = (ws / name)
                try:
                    if not path.resolve().is_relative_to(ws.resolve()) or not path.is_file():
                        raise ValueError('dokument_nicht_gefunden')
                except ValueError:
                    raise
                except Exception:
                    raise ValueError('dokument_nicht_gefunden')
            from .gateway.dokumente import lies_datei, DokumentFehler
            try:
                dokument = (name, lies_datei(path))
            except DokumentFehler:
                raise ValueError('dokument_nicht_lesbar')
        try:
            v = self.gw.get(vid)
            if p.get('wunsch') in ('local', 'cloud'):
                v.wunsch = p['wunsch']
            self.gw.pruefen(vid, p.get('anfrage'), dokument, manuell=[str(m) for m in (p.get('manuell') or [])],
                            zweck=(str(p['zweck']) if p.get('zweck') is not None else None),
                            verantwortlich=(self.richtlinie.person if self.richtlinie.aktiv else (str(p['verantwortlich']) if p.get('verantwortlich') is not None else None)))      # AM7-03: bei aktiver Richtlinie die Person aus der Richtlinie, nicht frei eingebbar
        except Exception as exc:
            self._gw_error(exc)
        return self.gateway_get(vid)

    def gateway_freigabe(self, payload):
        """POST /api/gateway/freigabe {id, weg} – legt das Gate vor: Bindung über Anfrage, Dokument, Policy, Klasse, Merkmale, Weg, Übergabeprompt,
        Zweck und verantwortliche Person (G-05)."""
        from .gateway import klassen
        from .gateway.vorgang import ZWECKE
        p = payload or {}
        vid, weg = str(p.get('id') or '').strip(), str(p.get('weg') or '').strip()
        try:
            v = self.gw.get(vid)
            binding_payload, binding = self.gw.bindung(vid, weg)
        except Exception as exc:
            self._gw_error(exc)
        e = v.einstufung
        if self._a01_an_pruefung(v):                         # AM7-15: Hochrisiko-Kontext (R-13) entscheidet die Rolle pruefung, nicht die Sachbearbeitung
            self.runtime.audit.append('GW_AN_PRUEFUNG', component='gateway', payload={'vorgang': vid, 'regel': 'R-13'})
            raise ValueError('a01_an_rolle_pruefung')
        review = e['review'] == 'PENDING'
        cloud = self.gateway_cloud()
        if weg != 'LOCAL_ONLY' and cloud['modus'] == 'anbieter' and not cloud['bereit']:
            # fail-closed: ein Cloudweg, dessen Anbieter keinen Schlüssel hat, wird gar nicht erst zur Freigabe vorgelegt
            raise ValueError('cloud_anbieter_nicht_bereit')
        describe = (f'Vorgang „{v.titel}“ freigeben: {klassen.WEG_WORT[weg]} · {e["klasse"]} {e["klasse_wort"]} · '
                    + (', '.join(m['id'] for m in e['merkmale']) or 'keine Merkmale') + ' · ' + e['policy_wort']
                    + f' · Zweck: {ZWECKE.get(v.zweck, v.zweck)} · verantwortlich: {v.verantwortlich}'
                    + (' – deine Prüfung (R1) ist die Freigabe' if review else ''))
        if weg == 'LOCAL_ONLY':
            cloud_risk = []
        elif cloud['modus'] == 'anbieter':
            cloud_risk = [f'Cloud-Anbieter {cloud["bereit"][0]}: der Übergabeprompt verlässt den Rechner (nach Inhaltsschutz und Regelwerk).']
        else:
            cloud_risk = ['Cloud ist simuliert (kein Anbieter eingeschaltet): nichts verlässt den Rechner.']
        risks = list(e['gruende'])[:4] + cloud_risk
        full = dict(binding_payload, describe=describe, binding=binding, vorgang_id=vid)
        with self.lock:
            m = self.runtime.brain.create_mission(describe[:160], None, 'S1')
            gate = self.runtime.guard.create_gate(m['identity']['mission_id'], self.GATEWAY_ACTION, f'gateway:{vid}', risks=risks,
                                                  rollback_available=True, request_binding=full)
            m['human_gates']['pending'].append(gate)
            m['context']['gateway_request'] = full
            self.runtime.missions.save(m)
        self.gw.vorgemerkt(vid, weg, m['identity']['mission_id'], binding)
        self.events.publish('decision.pending', {'id': 'request:' + m['identity']['mission_id'], 'kind': 'request:gateway', 'title': describe[:120],
                                                 'describe': describe, 'mission_id': m['identity']['mission_id'], 'gate_id': gate.get('gate_id')})
        return self._remember('gateway', {'mission_id': m['identity']['mission_id'], 'gate': gate, 'binding': full})

    def gateway_apply(self, payload):
        """Nach der Freigabe: der Aufruf – lokal oder über den Cloud-Anbieter, jeweils durch den Inhaltsschutz (Router). Ohne Anbieter
        bleibt es bei der Simulation. Mit Einmal-Token und Bindungsprüfung."""
        mission_id = str((payload or {}).get('mission_id') or '').strip()
        if not mission_id:
            raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            full = (m.get('context') or {}).get('gateway_request')
            token = (m.get('execution') or {}).get('approval_token')
            if not full:
                raise ValueError('not_a_gateway_request')
            if not token:
                raise ValueError('captain_approval_required')
            if not rt.guard.authorize(token, mission_id=mission_id, action=self.GATEWAY_ACTION, target=f"gateway:{full['vorgang_id']}",
                                      request_binding=full)['authorized']:
                raise ValueError('captain_approval_invalid')
            vid, weg = full['vorgang_id'], full['weg']
            model = None
            def complete_local(messages):
                nonlocal model
                out = rt.model_router.chat(mission_id, messages, slot_owner='captain-chat')
                model = out.get('model') or out.get('provider')
                return out.get('content') or ''
            cloud = self.gateway_cloud()
            complete_cloud = None
            if weg != 'LOCAL_ONLY' and cloud['modus'] == 'anbieter':
                # Der Anbieter, der bereit ist – sonst den ersten, damit der Router den Fehler sichtbar macht (kein stiller Rückfall)
                provider = (cloud['bereit'] or cloud['anbieter'])[0]
                def complete_cloud(messages):
                    nonlocal model
                    out = rt.model_router.chat(mission_id, messages, provider=provider)
                    model = f'{provider} · {out.get("model") or provider}'
                    return out.get('content') or ''
            try:
                e = self.gw.ausfuehren(vid, weg, full['binding'], complete_local, complete_cloud=complete_cloud)
            except Exception as exc:
                m['execution'].pop('approval_token', None)
                m['result'] = {'kind': 'gateway', 'status': 'fehler', 'grund': str(exc)[:200]}
                m['lifecycle']['status'] = 'closed'
                rt.missions.save(m)
                # Jeder Fehler des Aufrufs – auch ein Anbieterfehler oder ein Inhaltsschutz-Stopp – wird ein Vorgangsfehler mit Grund,
                # nicht eine rohe Ausnahme beim Aufrufer (vorher ging _gw_error hier durch und ließ alles Fremde unbehandelt).
                raise ValueError('gateway_fehler:' + str(exc)[:160]) from None
            if model and e.modell in ('lokales Modell', 'Cloud'):
                e.modell = (('Cloud · ' + str(model)) if e.modell == 'Cloud' else str(model))
                e.kennzeichnen(); self.gw._entwurf_speichern(e)
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'gateway', 'vorgang': vid, 'weg': weg, 'entwurf_sha256': e.sha256}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
        self.events.publish('decision.answered', {'id': 'request:' + mission_id, 'kind': 'request:gateway', 'way': 'freigeben_und_anwenden'})
        self.events.publish('tools.refresh', {})
        return {'status': 'applied', **self.gateway_get(vid)}

    def gateway_pruefung(self, payload):
        p = payload or {}
        try:
            self.gw.pruefung(str(p.get('id') or ''), str(p.get('urteil') or ''))
        except Exception as exc:
            self._gw_error(exc)
        return self.gateway_get(str(p.get('id')))

    def gateway_verwerfen(self, payload):
        p = payload or {}
        vid = str(p.get('id') or '')
        try:
            v = self.gw.get(vid)
            if v.zustand == 'WARTET' and v.mission_id:
                try: self.reject_gate({'mission_id': v.mission_id, 'gate_id': None})
                except Exception: pass
            self.gw.verwerfen(vid)
        except Exception as exc:
            self._gw_error(exc)
        return self.gateway_get(vid)

    # ---- Schreibrouten freigeben (Captain-Entscheidung 15.10.2026, 02:12): ein fremdes Modul kommt als COMMUNITY mit Leserouten.
    # Schreiben darf es erst, wenn der Captain genau die Routen gesehen und freigegeben hat – ein Gate, kein Häkchen.
    TRUST_ACTION = 'grant_module_write_routes'

    def trust_request(self, payload):
        """Vorlegen: welche POST-Routen das Modul in seinem Manifest nennt. Erst nach der Freigabe wird das Vertrauen CAPTAIN."""
        kind = 'tools' if str((payload or {}).get('kind') or 'tool') == 'tool' else 'shells'
        mid = str((payload or {}).get('id') or '').strip()
        loaded = self.gateway.tools() if kind == 'tools' else self.gateway.shells()
        if mid not in loaded:
            raise ValueError('unknown_module')
        folder, man = loaded[mid]
        if man.get('origin') != 'local':
            raise ValueError('only_a_local_module_can_be_raised')
        if man.get('trust') != 'COMMUNITY':
            raise ValueError('module_is_not_community')
        name = 'tool.yaml' if kind == 'tools' else 'shell.yaml'
        doc = yaml.safe_load((folder / name).read_text(encoding='utf-8'))
        key = 'tool' if kind == 'tools' else 'shell'
        wanted = [r for r in (doc.get(key) or {}).get('api') or [] if isinstance(r, str) and not r.startswith('GET ')]
        if not wanted:
            raise ValueError('module_asks_for_no_write_route')
        own = man.get('own_types') or []
        describe = (f'„{man["name"]}“ ({mid}) darf schreiben: ' + ', '.join(wanted)
                    + (f' · eigene Objekttypen: {", ".join(own)}' if own else ''))
        binding = {'kind': kind, 'id': mid, 'routes': wanted, 'manifest_sha256': desk_install.sha256(folder / name), 'describe': describe}
        with self.lock:
            m = self.runtime.brain.create_mission(describe[:160], None, 'S1')
            self._guard_vor_gate(m, self.TRUST_ACTION, f'{kind}:{mid}')
            gate = self.runtime.guard.create_gate(m['identity']['mission_id'], self.TRUST_ACTION, f'{kind}:{mid}',
                                                  risks=['fremder Code schreibt danach über diese Routen in die Runtime'] + wanted,
                                                  rollback_available=True, request_binding=binding)
            m['human_gates']['pending'].append(gate)
            m['context']['trust_request'] = binding
            self.runtime.missions.save(m)
        return self._remember('trust', {'mission_id': m['identity']['mission_id'], 'gate': gate, 'binding': binding})

    def trust_apply(self, payload):
        """Nach der Freigabe: das Manifest auf CAPTAIN setzen – nur, wenn es noch dasselbe ist wie im Gate."""
        mission_id = str((payload or {}).get('mission_id') or '').strip()
        if not mission_id:
            raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            binding = (m.get('context') or {}).get('trust_request')
            token = (m.get('execution') or {}).get('approval_token')
            if not binding:
                raise ValueError('not_a_trust_request')
            if not token:
                raise ValueError('captain_approval_required')
            if not rt.guard.authorize(token, mission_id=mission_id, action=self.TRUST_ACTION,
                                      target=f"{binding['kind']}:{binding['id']}", request_binding=binding)['authorized']:
                raise ValueError('captain_approval_invalid')
            folder = self.project_root / 'local_config' / binding['kind'] / binding['id']
            name = 'tool.yaml' if binding['kind'] == 'tools' else 'shell.yaml'
            if not (folder / name).is_file() or desk_install.sha256(folder / name) != binding['manifest_sha256']:
                raise ValueError('manifest_changed_since_the_request')     # was freigegeben wurde, ist nicht mehr da
            doc = yaml.safe_load((folder / name).read_text(encoding='utf-8'))
            key = 'tool' if binding['kind'] == 'tools' else 'shell'
            doc[key]['trust'] = 'CAPTAIN'
            tmp = folder / (name + '.tmp')
            tmp.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding='utf-8')
            tmp.replace(folder / name)
            desk_herkunft.aktualisieren(self.project_root, binding['kind'], binding['id'], folder)       # AM0-02: das Manifest hat sich geändert, die Herkunft zieht im selben Schritt nach
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'trust', 'id': binding['id'], 'routes': binding['routes']}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('UIX_MODULE_WRITE_ROUTES_GRANTED', component='desk', mission_id=mission_id,
                            payload={'kind': binding['kind'], 'id': binding['id'], 'routes': binding['routes']})
        self.events.publish('tools.refresh', {})
        return {'status': 'granted', 'id': binding['id'], 'routes': binding['routes'],
                'note': 'Das Modul darf jetzt über diese Routen schreiben – beim nächsten Laden der Seite.'}

    def _herkunft_melden(self, kind, mid, gruende):
        """AM0-02: ein eingebautes Modul wurde nach dem Einbau verändert – einmal je Prozess und Grund ins Audit (nur Namen, nie Inhalt)."""
        self.runtime.audit.append('UIX_MODULE_TAMPERED', component='desk', payload={'kind': kind, 'id': mid, 'gruende': gruende})

    def install_remove(self, payload):
        """Entfernen ist kein Gate (§6), nur Audit – was weg ist, kann nichts mehr tun."""
        kind = 'tools' if str(payload.get('kind') or 'tool') == 'tool' else 'shells'
        mid = str(payload.get('id') or '').strip()
        if not re.fullmatch(r'[a-z0-9-]{2,40}', mid):
            raise ValueError('id_invalid')
        folder = self.project_root / 'local_config' / kind / mid
        if not folder.is_dir():
            raise ValueError('module_not_installed')
        if folder.is_symlink():                      # eine Verknüpfung wird gelöst, nicht ihr Ziel ausgeräumt
            raise ValueError('module_folder_is_a_symlink')
        gewaehlt = str(self.gateway.registry._raw().get('shell') or '')    # Härtung 30.10.: auch die in uix.yaml gewählte Shell, nicht nur der Start-Override
        if kind == 'shells' and mid in (self.gateway.registry.config()['shell'], gewaehlt):
            raise ValueError('shell_is_active')      # erst eine andere nehmen – sonst steht die Seite beim nächsten Laden leer
        shutil.rmtree(folder)
        desk_herkunft.entfernen(self.project_root, kind, mid)
        self.runtime.audit.append('UIX_MODULE_REMOVED', component='desk', payload={'kind': kind, 'id': mid})
        self.events.publish('tools.refresh', {})
        return {'status': 'removed', 'id': mid}

    # ---- Build 9: Modus und die vier Grenzen je Projekt (COCKPIT_MODUL_v1 §3, Regel 7)
    BOUNDARY_ACTION = 'set_project_boundaries'
    ONCE_SECONDS = 600            # eine Einmal-Erlaubnis gilt zehn Minuten – danach wird wieder gefragt
    MAX_OPEN_CROSSINGS = 50       # offene Grenzfragen; mehr heißt, dass etwas im Kreis läuft

    @property
    def boundaries(self):
        store = self.__dict__.get('_boundaries')
        if store is None:
            store = self.__dict__['_boundaries'] = desk_boundaries.Store(self.project_root)
        return store

    def _active_project(self, project_id=None):
        """Das Projekt, um das es geht: das genannte, sonst das einzige, sonst das zuletzt angelegte."""
        projects = self.projects.list()
        if project_id:
            return next((p for p in projects if p.get('project_id') == project_id), None)
        return projects[-1] if projects else None

    def _most_expensive_task(self):
        """Die bisher teuerste Aufgabe in Token – daraus kommt die vorläufige Kostengrenze, bis gemessen ist."""
        manager = getattr(self.runtime, 'context_manager', None)
        if manager is None:
            return None
        most = 0
        for m in self.missions():
            try:
                summary = manager.metrics.summary(m['mission_id'])
            except Exception:
                continue
            most = max(most, (summary.get('input_tokens') or 0) + (summary.get('output_tokens') or 0))
        return most or None

    def boundaries_view(self, payload=None):
        """Modus und Grenzen dieses Projekts – oder der Vorschlag, wenn noch nichts bestätigt ist (§3: kein Standard im Code)."""
        project = self._active_project((payload or {}).get('project_id'))
        if project is None:
            return {'project_id': None, 'confirmed': False, 'note': 'Noch kein Projekt angelegt – Grenzen gehören zu einem Projekt.'}
        pid = project['project_id']
        current = self.boundaries.get(pid)
        measured = desk_boundaries.measured_limit(self._most_expensive_task())
        if current:
            return {'project_id': pid, 'name': project.get('name'), 'confirmed': True, 'mode': current['mode'],
                    'boundaries': current['boundaries'], 'confirmed_at': current.get('confirmed_at'),
                    'sentence': desk_boundaries.sentence(current['mode'], current['boundaries']),
                    'measured_limit': measured,
                    'note': None if measured else 'Die Kostengrenze wird gemessen, nicht geraten – zwei Wochen Guppy-Meter.'}
        try:
            path = self.runtime.filesystem_tool._resolve(project['workspace_path'], must_exist=True)
        except Exception:
            path = Path(project.get('workspace_path') or '.')
        proposal = desk_boundaries.propose(desk_boundaries.look_at(path))
        return {'project_id': pid, 'name': project.get('name'), 'confirmed': False, 'mode': proposal['mode'],
                'boundaries': proposal['boundaries'], 'reason': proposal['reason'], 'measured_limit': measured,
                'sentence': desk_boundaries.sentence(proposal['mode'], proposal['boundaries']),
                'note': 'Noch nicht bestätigt: bis du einmal zustimmst, läuft nichts, was eine Grenze berührt.'}

    def boundaries_request(self, payload):
        """Modus und Grenzen festlegen – immer über ein Gate, auch beim ersten Mal (§3: der Captain bestätigt einmal)."""
        view = self.boundaries_view(payload)
        if not view.get('project_id'):
            raise ValueError('no_project')
        mode = str(payload.get('mode') or view['mode'])
        values = desk_boundaries.check_values(mode, payload.get('boundaries') or view['boundaries'])
        pid = view['project_id']
        describe = ('Modus und Grenzen für „' + str(view.get('name') or pid) + '“ festlegen: '
                    + desk_boundaries.sentence(mode, values))
        binding = {'project_id': pid, 'mode': mode, 'boundaries': values, 'describe': describe,
                   'old': (self.boundaries.get(pid) or {}).get('mode')}
        with self.lock:
            m = self.runtime.brain.create_mission(describe[:160], None, 'S1')
            gate = self.runtime.guard.create_gate(m['identity']['mission_id'], self.BOUNDARY_ACTION, f'project:{pid}',
                                                  risks=['gilt für alles, was in diesem Projekt passiert'],
                                                  rollback_available=True, request_binding=binding)
            m['human_gates']['pending'].append(gate)
            m['context']['boundaries_request'] = binding
            self.runtime.missions.save(m)
        return self._remember('boundaries', {'mission_id': m['identity']['mission_id'], 'gate': gate, 'binding': binding})

    def boundaries_apply(self, payload):
        """Nach der Freigabe: schreiben, mit derselben Prüfung des Einmal-Tokens wie bei den Schaltern."""
        mission_id = str(payload.get('mission_id') or '').strip()
        if not mission_id:
            raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            binding = (m.get('context') or {}).get('boundaries_request')
            token = (m.get('execution') or {}).get('approval_token')
            if not binding:
                raise ValueError('not_a_boundaries_request')
            if not token:
                raise ValueError('captain_approval_required')
            if not rt.guard.authorize(token, mission_id=mission_id, action=self.BOUNDARY_ACTION,
                                      target=f"project:{binding['project_id']}", request_binding=binding)['authorized']:
                raise ValueError('captain_approval_invalid')
            saved = self.boundaries.put(binding['project_id'], binding['mode'], binding['boundaries'], utcnow())
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'boundaries', **saved}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('PROJECT_BOUNDARIES_SET', component='desk', mission_id=mission_id,
                            payload={'project_id': binding['project_id'], 'mode': binding['mode'], 'boundaries': binding['boundaries']})
        self.events.publish('decision.answered', {'id': 'request:' + mission_id, 'kind': 'request:boundaries', 'way': 'freigeben_und_anwenden'})
        self.sync_guard_mode()                                   # Build 16: der neue Modus ist sofort die Schärfe des Inhaltsschutzes
        return {'status': 'applied', **saved}

    def _open_crossings(self):
        return list(self.__dict__.setdefault('open_crossings', {}).values())

    def cross_boundary(self, kind, what, project_id=None, amount=None):
        """Eine Handlung berührt eine Grenze. Ergebnis: 'frei', oder eine Entscheidung, die an der Werkbank wartet (Regel 7).

        Eine Einmal-Erlaubnis gilt für genau diese eine Handlung und wird beim Verbrauch gelöscht – wie der Einmal-Token des Guard."""
        view = self.boundaries_view({'project_id': project_id} if project_id else None)
        if not view.get('project_id'):
            return {'verdict': 'frei', 'note': 'ohne Projekt gibt es keine Grenze'}
        pid = view['project_id']
        once = self.__dict__.setdefault('boundary_once', {})
        key = f'{pid}:{kind}:{what}'
        granted = once.pop(key, None)
        if granted is not None:
            # Härtung: eine Einmal-Erlaubnis, die liegen bleibt, ist nach ONCE_SECONDS keine mehr. Sonst gilt ein „ja“ von
            # heute früh noch am Abend für eine Handlung, an die beim Zustimmen niemand mehr denkt.
            if time.time() - granted <= self.ONCE_SECONDS:
                self.runtime.audit.append('BOUNDARY_PASSED_ONCE', component='desk', payload={'project_id': pid, 'boundary': kind, 'what': str(what)[:120]})
                return {'verdict': 'frei', 'once': True}
            self.runtime.audit.append('BOUNDARY_ONCE_EXPIRED', component='desk',
                                      payload={'project_id': pid, 'boundary': kind, 'what': str(what)[:120],
                                               'after_seconds': int(time.time() - granted)})
        if not view['confirmed']:
            return {'verdict': 'unbestätigt', 'decision': None,
                    'note': 'Für dieses Projekt sind Modus und Grenzen noch nicht bestätigt – das ist der erste Schritt.'}
        crossing = desk_boundaries.crossing(pid, kind, what, view['boundaries'], amount)
        if crossing is None:
            return {'verdict': 'frei'}
        open_now = self.__dict__.setdefault('open_crossings', {})
        # Härtung: dieselbe Handlung ist eine Entscheidung, nicht zehn. Fragt ein Werkzeug in einer Schleife, wächst weder
        # die Liste des Captains noch der Speicher – er sieht einmal, worum es geht.
        same = next((c for c in open_now.values()
                     if c['project_id'] == pid and c['boundary'] == kind and c['describe'] == crossing['describe']), None)
        if same is not None:
            return {'verdict': same['verdict'], 'decision': same, 'again': True}
        if len(open_now) >= self.MAX_OPEN_CROSSINGS:
            raise ValueError('too_many_open_boundary_decisions')
        open_now[crossing['id']] = crossing
        self.runtime.audit.append('BOUNDARY_CROSSED', component='desk',
                                  payload={'project_id': pid, 'boundary': kind, 'what': str(what)[:120], 'verdict': crossing['verdict']})
        self.events.publish('decision.pending', {'id': crossing['id'], 'kind': 'boundary', 'title': crossing['title'],
                                                 'describe': crossing['describe'], 'mission_id': None, 'gate_id': None})
        return {'verdict': crossing['verdict'], 'decision': crossing}

    def _answer_crossing(self, crossing, way):
        """Die drei Wege an der Grenze. `aendern` beantwortet die Entscheidung nicht – es öffnet die, die darüber entscheidet."""
        self.open_crossings.pop(crossing['id'], None)
        if way == 'einmal':
            self.__dict__.setdefault('boundary_once', {})[f"{crossing['project_id']}:{crossing['boundary']}:{crossing['describe']}"] = time.time()
            self.runtime.audit.append('BOUNDARY_OPENED_ONCE', component='desk',
                                      payload={'project_id': crossing['project_id'], 'boundary': crossing['boundary'], 'what': crossing['describe'][:120]})
            return {'status': 'answered', 'id': crossing['id'], 'way': way,
                    'result': {'note': 'Einmal geöffnet – die Handlung kann jetzt genau einmal laufen.'}}
        if way == 'aendern':
            self.runtime.audit.append('BOUNDARY_CHANGE_REQUESTED', component='desk',
                                      payload={'project_id': crossing['project_id'], 'boundary': crossing['boundary']})
            return {'status': 'answered', 'id': crossing['id'], 'way': way,
                    'result': {'open': {'type': 'boundary', 'id': crossing['project_id'], 'title': 'Modus und Grenzen'},
                               'note': 'Die Grenze ändert der Captain – die Änderung selbst ist wieder eine Freigabe.'}}
        self.runtime.audit.append('BOUNDARY_REFUSED', component='desk',
                                  payload={'project_id': crossing['project_id'], 'boundary': crossing['boundary'], 'what': crossing['describe'][:120]})
        return {'status': 'answered', 'id': crossing['id'], 'way': 'ablehnen', 'result': {'note': 'Abgelehnt. Nichts ist passiert.'}}

    # ---- Build 8: ein Objektmodell, Verben statt Routen, Live-Zeilen
    def object_view(self, kind, oid):
        """Ein Objekt in der einen Form (§10.1); welcher Typ was liest, steht im Register (desk/builtin_kinds.py, Erweiterungen)."""
        return self.kinds.view(self, kind, oid)

    def objects_view(self, payload):
        """`POST /api/objects {type, id}` für ein Objekt, ohne `id` die Liste des Typs."""
        return self.kinds.request(self, payload)

    def act(self, payload, client='shell'):
        """`POST /api/actions {type, id, verb, args}` (§10.2): ein Weg für dieselbe Handlung aus Gespräch, Werkzeug und Palette.
        Die Gates darunter bleiben, wie sie sind – `run` ruft genau die Hub-Methoden, die auch die alten Routen rufen.
        `client` setzt der Server aus dem Token (Spec 0, D2), nie der Aufrufer; es steht nur im Audit."""
        kind = str(payload.get('type') or '').strip()
        oid = str(payload.get('id') or '').strip()
        verb = str(payload.get('verb') or '').strip()
        if oid:
            out = desk_actions.run(self, kind, oid, verb, payload.get('args') or {})
        else:                                           # ein Verb ohne Objekt („anlegen“) nur, wenn der Typ es hat; sonst id_required
            out = desk_actions.run_type(self, kind, verb, payload.get('args') or {})
        self.runtime.audit.append('UIX_ACTION', component='desk', payload={'type': kind, 'id': oid[:60], 'verb': verb, 'client': client})
        return out

    def live_view(self, payload):
        """Die Live-Zeilen einer Aufgabe; `since` liefert nur das Neue (der Strom schickt dasselbe von sich aus)."""
        mid = str(payload.get('task_id') or payload.get('id') or '').strip()
        if not mid:
            raise ValueError('task_id_required')
        try:
            mission = self.runtime.missions.load(mid)
        except Exception:
            return {'task_id': mid, 'lines': [], 'total': 0, 'note': 'Diese Aufgabe gibt es nicht mehr.'}
        all_lines = desk_live.lines(mission, self.audit_view()['events'])
        since = payload.get('since') or 0
        if type(since) is not int or since < 0:
            raise ValueError('since_must_be_a_number')
        return {'task_id': mid, 'lines': desk_live.tail(all_lines, since, limit=200), 'total': len(all_lines)}

    DIFF_BYTES = 64_000

    def _candidate_report(self, mid):
        """Der Bericht, den die Kandidatenvorbereitung selbst geschrieben hat (`candidate-report.json`): Diff, statische Prüfungen,
        Teststand, Unveränderlichkeit. Er ist die Quelle – die Oberfläche denkt sich nichts dazu."""
        path = self.runtime.control.workspace / mid / 'candidate-report.json'
        if not path.is_file():
            return None
        try:
            return load_json(path)
        except Exception:
            return None

    QUALIFICATION_WORDS = {
        'PREPARED_NOT_TESTED': 'vorbereitet, noch nicht getestet – die Tests liefen nicht, der Diff ist geprüft',
        'TESTED_IN_VM': 'in der Entwicklungsumgebung getestet',
        'TESTED_ON_HOST': 'auf diesem Rechner getestet (nicht isoliert)',
        'FAILED': 'die Prüfung ist fehlgeschlagen',
    }

    def candidate_report(self, payload):
        """Was über diesen Kandidaten nachgewiesen ist – für die Spalte „Nachweise“ (Cockpit-Regel 5)."""
        mid = str(payload.get('mission_id') or payload.get('id') or '').strip()
        if not mid:
            raise ValueError('mission_id_required')
        report = self._candidate_report(mid)
        if report is None:
            return {'mission_id': mid, 'exists': False,
                    'note': 'Für diese Aufgabe gibt es keinen Kandidatenbericht; sie ändert keine Dateien.'}
        precheck = report.get('sandbox_precheck') or {}
        return {'mission_id': mid, 'exists': True,
                'qualification': report.get('qualification'),
                'qualification_text': self.QUALIFICATION_WORDS.get(report.get('qualification'), str(report.get('qualification') or '')),
                'ready_for_merge': bool(report.get('ready_for_merge')),
                'tests_executed': bool(report.get('tests_executed')),
                'host_code_executed': bool(report.get('host_code_executed')),
                'source_modified': bool(report.get('source_modified')),
                'static_checks': [c for c in (report.get('static_checks') or []) if isinstance(c, dict)][:50],
                'files': report.get('candidate_files') or [],
                'execution_ready': bool(precheck.get('execution_ready')) if precheck else None,
                'blockers': (precheck.get('blockers') or []) if precheck else [],
                'commands': ((report.get('sandbox_plan') or {}).get('request') or {}).get('commands') or [],
                'created_at': report.get('created_at')}

    def candidate_diff(self, payload):
        """Alter und neuer Text der Dateien, die ein Kandidat ändern will – nur lesen, nichts vorbereiten.

        Die Übernahme-Vorschau (`candidate_acceptance.preview`) ist der genaue Weg, aber sie ist ein Schritt im Übernahmeweg und
        lehnt ab, sobald eine Übernahme läuft. Zum Ansehen genügt, was in der Mission gebunden steht (der neue Inhalt mit dem
        erwarteten Hash der alten Datei) plus die Datei, wie sie jetzt auf der Platte liegt."""
        mid = str(payload.get('mission_id') or payload.get('id') or '').strip()
        if not mid:
            raise ValueError('mission_id_required')
        mission = self.runtime.missions.load(mid)
        binding = (((mission.get('plan') or {}).get('steps') or [{}])[0] or {}).get('binding') or {}
        inputs = binding.get('inputs') or {}
        root = inputs.get('project_path') or ''
        files = []
        for change in (inputs.get('changes') or [])[:12]:
            path = (root + '/' + change['path']) if root else change['path']
            before, note = '', None
            try:
                source = self.runtime.filesystem_tool._resolve(path, must_exist=True)
                if self.runtime.guard.evaluate('read_project_file', mission_id=mid, target=str(source))['decision'] != 'ALLOW':
                    note = 'Die alte Fassung darf hier nicht gelesen werden; der Diff zeigt nur den neuen Text.'
                else:
                    raw = source.read_bytes()[:self.DIFF_BYTES]
                    before = raw.decode('utf-8', 'replace')
                    if change.get('expected_sha256') and hashlib.sha256(source.read_bytes()).hexdigest() != change['expected_sha256']:
                        note = 'Achtung: die Datei auf der Platte stimmt nicht mehr mit dem Stand überein, auf den sich der Kandidat bezieht.'
            except Exception as exc:
                note = f'Alte Fassung nicht lesbar ({type(exc).__name__}) – wahrscheinlich eine neue Datei.'
            files.append({'path': change['path'], 'before': before, 'after': str(change.get('content') or '')[:self.DIFF_BYTES], 'note': note})
        acceptance = (mission.get('execution') or {}).get('candidate_acceptance') or {}
        report = self._candidate_report(mid) or {}
        return {'mission_id': mid, 'files': files, 'unified': [d for d in (report.get('diff') or []) if isinstance(d, str)][:12],
                'state': acceptance.get('status') or ('vorgeschlagen' if files else 'keiner')}

    def cost_view(self, payload):
        """Was eine Aufgabe gekostet hat (Cockpit-Regel 5, „Münzloch“).

        Die Zahlen stehen schon da: der Control Master meldet jeden Modellaufruf an den Kontext-Manager, und der verbucht ihn unter
        der Missions-ID. Was der Anbieter gemeldet hat, ist exakt; was geschätzt wurde, sagt das Feld `quellen` – geschätzt und
        gemessen werden hier nie vermischt."""
        mid = str(payload.get('task_id') or payload.get('id') or '').strip()
        if not mid:
            raise ValueError('task_id_required')
        manager = getattr(self.runtime, 'context_manager', None)
        summary = None
        if manager is not None:
            try:
                summary = manager.metrics.summary(mid)
            except Exception:
                summary = None
        if summary and not summary.get('attempts'):
            summary = None
        out = {'task_id': mid, 'attempts': (summary or {}).get('attempts', 0),
               'input_tokens': (summary or {}).get('input_tokens') or 0,
               'output_tokens': (summary or {}).get('output_tokens') or 0,
               'quellen': (summary or {}).get('usage_sources') or [],
               'peak_fill': (summary or {}).get('peak_fill')}
        out['tokens'] = (out['input_tokens'] or 0) + (out['output_tokens'] or 0)
        if summary is None:
            out['note'] = 'Für diese Aufgabe ist noch kein Modellaufruf verbucht – entweder lief keiner, oder der Kontext-Manager ist aus.'
        try:
            meter = self.meter_view()
            today = ((meter.get('tokens') or {}).get('ranges') or {}).get('today') or {}
            out['today'] = {'tokens': today.get('tokens') or 0, 'runs': today.get('runs') or 0}
        except Exception:
            out['today'] = None
        return out

    def _live_signatures(self):
        """Wie viele Zeilen jede laufende Aufgabe hat – mehr braucht der Strom nicht, um das Neue zu erkennen."""
        out = {}
        for m in self.missions():
            if m.get('status') != 'active':
                continue
            try:
                mission = self.runtime.missions.load(m['mission_id'])
            except Exception:
                continue
            out[m['mission_id']] = desk_live.signature(desk_live.lines(mission))
        return out

    def desk_snapshot(self):
        """What the event stream compares (desk/events.py). Cheap: the views it reads are the ones the routes already read.
        Die Erweiterungen legen ihre Felder bei (Spec 4, D4.3.2); einen eingebauten Schlüssel überschreiben sie nicht."""
        models = self.models_view()
        server = models.get('server') or {}
        slots = self.slots_view()
        return {**desk_extensions.snapshot(self, self.extensions), **({'slots': slots} if slots is not None else {}), 'missions': self.missions(), 'decisions': self.decisions_view()['items'],
                'model': {'running': bool(server.get('running')), 'model': server.get('model'), 'context': server.get('context')},
                'live': self._live_signatures(),
                'state': 'READY' if self.runtime.observability.overall() == 'HEALTHY' else 'SAFE_MODE'}

    def slots_view(self):
        """Slots, occupancy and queue for the desk (Spec 2, D2.9; shape: Spec 4 D4.2.4): `ModelScheduler.view()` plus the task titles, or None
        when the scheduler is off (the field is then missing and Shell D shows its interim state). Never raises."""
        sched = self._scheduler()
        if sched is None: return None
        view = sched.view()
        if view.get('error'): return None
        orch = getattr(self.runtime, 'orchestra', None)
        def titel(task_id):
            try: return (orch.issue(task_id) or {}).get('title') if orch is not None and task_id else None
            except Exception: return None
        view['belegt'] = [dict(b, titel=titel(b.get('task_id'))) for b in view.get('belegt') or []]
        return view

    def scheduler_poll(self):
        """One scheduler step per tick of the desk poller (D2.7: no service of its own): a crashed server, a waiting benchmark. Never raises."""
        sched = self._scheduler()
        if sched is None: return
        try: sched.poll()
        except Exception as exc: self.runtime.audit.append('SLOT_POLL_FAILED', component='uix', payload={'error': type(exc).__name__})

    def _slots_gauge(self):
        view = self.slots_view()
        if view is None: return None
        total, held, queue = view.get('gesamt') or 0, len(view.get('belegt') or []), len(view.get('schlange') or [])
        server = (view.get('server') or {}).get('state')
        hint = f"{queue} wartet" if queue else ('Modellserver ' + str(server) if server not in (None, 'bereit') else 'frei')
        tone = 'warn' if view.get('warnung') or server in ('gesperrt', 'drain', 'exklusiv') else ('ok' if total else 'off')
        return {'value': f'{held}/{total}', 'hint': hint, 'tone': tone}

    def _mode_gauge(self):
        """Das Instrument „Modus“ (Regel 7): der Modus dieses Projekts und die vier Grenzen in Worten – oder der Hinweis,
        dass noch nichts bestätigt ist. Es behauptet nichts, was nicht gilt."""
        try:
            view = self.boundaries_view()
        except Exception as exc:
            return {'value': '–', 'hint': f'Grenzen nicht lesbar ({type(exc).__name__})', 'tone': 'warn'}
        if not view.get('project_id'):
            return {'value': '–', 'hint': 'kein Projekt', 'tone': 'off'}
        values = view['boundaries']
        short = ' · '.join(f"{desk_boundaries.KIND_WORD[k]}: {values[k] if not isinstance(values[k], int) else str(values[k]) + ' Token'}" for k in desk_boundaries.KINDS)
        if not view['confirmed']:
            return {'value': 'nicht bestätigt', 'hint': 'Vorschlag: ' + view['mode'] + ' · ' + short, 'tone': 'warn'}
        return {'value': view['mode'].capitalize(), 'hint': short, 'tone': 'off'}

    def strip_view(self):
        """The instruments of the Cockpit strip in one call: state, model, GPU, decisions, tasks, mode and boundaries."""
        snap = self.desk_snapshot()
        models = self.models_view()
        hw = self.runtime.hardware.to_dict()
        lease = models.get('lease')
        running = [m for m in snap['missions'] if m.get('offen', m.get('status') == 'active' and (m.get('phase') or '') not in ('COMPLETE', 'FAILED'))]
        waiting = [m for m in running if (m.get('pending_gates') or 0)]          # Stufe 6: Anträge warten im Posteingang, nicht hier
        loaded = next((r for r in models['recipes'] if r.get('loaded')), None)
        return {'state': {'value': snap['state'],
                          'hint': f"{len(self.runtime.registry.skills)} Fähigkeiten · Audit " + ('intakt' if self.audit_view()['chain_ok'] else 'prüfen'),
                          'tone': 'ok' if snap['state'] == 'READY' else 'warn'},
                'model': {'value': (loaded or {}).get('id') or snap['model'].get('model') or 'keins geladen',
                          'hint': ('Kontext ' + str(snap['model'].get('context')) if snap['model'].get('context') else 'Werkstatt öffnet die Modelle'),
                          'tone': 'ok' if snap['model'].get('running') else 'off'},
                'gpu': self._gpu_zelle(hw, lease),
                'decisions': {'value': len(snap['decisions']), 'hint': (snap['decisions'][0]['title'][:48] if snap['decisions'] else 'nichts wartet'),
                              'tone': 'warn' if snap['decisions'] else 'ok'},
                'tasks': {'value': len(running),
                          'hint': f"{len(running)} {'läuft' if len(running) == 1 else 'laufen'} · {len(waiting)} {'wartet' if len(waiting) == 1 else 'warten'} auf dich",
                          'tone': 'warn' if waiting else 'off'},
                'cloud': self._cloud_gauge(),
                'mode': self._mode_gauge(),
                **({'slots': gauge} if (gauge := self._slots_gauge()) is not None else {}),
                **({'wissen': zelle} if (zelle := self._wissen_gauge() ) is not None else {}),
                # Harness Stufe 4 (HS-32, G3 N2): RAM, Modellserver und Scheduler-Zustand – nur, wenn es die Quelle gibt
                **({'ram': zelle} if (zelle := self._ram_zelle()) is not None else {}),
                **({'server': zelle} if (zelle := self._server_zelle(models.get('server'))) is not None else {}),
                **({'scheduler': zelle} if (zelle := self._scheduler_zelle()) is not None else {})}

    # ---- Harness Stufe 4: Zellen des Statusbereichs aus der Probe des Hardware-Managers (SPEC_HARNESS_SHELL_v1 G2 Stufe 4 §5, K6).
    # Keine eigene Messung: `hardware_manager.get_state()` ist die Probe, die der Hardware-Manager ohnehin nimmt (nvidia-smi, Board-
    # Sensoren über LibreHardwareMonitor, RAM), zwischengespeichert; die Leiste fragt sie höchstens alle 10 s neu.
    HARDWARE_PROBE_S = 10
    LHM_SATZ = 'Board-Sensoren: LibreHardwareMonitor nicht gestartet oder ohne Webserver – mit Administratorrechten starten und unter Options „Remote Web Server“ einschalten (Port 8085), dann erscheinen sie hier.'

    def _hardware_probe(self):
        hm = getattr(self.runtime, 'hardware_manager', None)
        if hm is None:
            return None
        now = time.monotonic()
        cached = getattr(self, '_hw_probe', None)
        if cached is not None and now - cached[0] < self.HARDWARE_PROBE_S:
            return cached[1]
        try:
            probe = hm.get_state()
        except Exception:
            probe = None
        self._hw_probe = (now, probe)
        return probe

    @staticmethod
    def _wert(metric):
        v = (metric or {}).get('value') if isinstance(metric, dict) else None
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    @classmethod
    def gpu_temperatur(cls, probe):
        """(°C, Quelle) nach K6: (1) Board-Sensor über LibreHardwareMonitor, dessen Name „GPU“ trägt, (2) nvidia-smi, (3) keine.
        Rein – die Tests rufen es mit Attrappen."""
        if not isinstance(probe, dict):
            return None, 'keine'
        for sensor in probe.get('sensors') or []:
            if isinstance(sensor, dict) and sensor.get('type') == 'Temperature' and 'gpu' in str(sensor.get('name') or '').lower():
                wert = cls._wert(sensor.get('reading'))
                if wert is not None:
                    return wert, 'LHM'
        for gpu in probe.get('gpus') or []:
            wert = cls._wert((gpu or {}).get('temperature_core'))
            if wert is not None:
                return wert, 'nvidia-smi'
        return None, 'keine'

    def _gpu_zelle(self, hw, lease):
        probe = self._hardware_probe()
        temperatur, quelle = self.gpu_temperatur(probe)
        gpus = (probe or {}).get('gpus') or []
        belegt = self._wert((gpus[0] or {}).get('vram_used')) if gpus else None
        gesamt = self._wert((gpus[0] or {}).get('vram_total')) if gpus else None
        thermisch = (probe or {}).get('thermal_state')
        if gesamt is None and hw.get('vram_gb'):
            gesamt = hw.get('vram_gb')
        teile = []
        if temperatur is not None:
            teile.append(f'{round(temperatur)} °C')
        if belegt is not None and gesamt:
            teile.append(f'{belegt:.1f}/{gesamt:.0f} GB')
        elif gesamt:
            teile.append(f'{gesamt} GB')
        value = ' · '.join(teile) if teile else '–'
        hinweis = [hw.get('gpu_name') or 'keine GPU erkannt']
        if temperatur is not None:
            hinweis.append('Temperatur: ' + quelle)
        if probe is not None and str((probe.get('provider_status') or {}).get('sensors') or '').startswith('LibreHardwareMonitor'):
            hinweis.append(self.LHM_SATZ)          # auch wenn nvidia-smi die Temperatur liefert: die Board-Sensoren fehlen, und so bekommt man sie (D-S3)
        hinweis.append('Sperre ' + ('belegt: ' + str(lease.get('purpose'))[:40] if lease else 'frei'))
        if thermisch:
            hinweis.append('Zustand ' + str(thermisch))
        tone = 'off'
        if lease and not lease.get('mine'):
            tone = 'warn'
        if thermisch in ('WARM',):
            tone = 'warn'
        elif thermisch in ('HOT', 'CRITICAL', 'SENSOR_FAULT'):
            tone = 'bad'
        elif tone == 'off' and (temperatur is not None or belegt is not None):
            tone = 'ok'
        return {'value': value, 'hint': ' · '.join(hinweis), 'tone': tone,
                **({'temperatur': temperatur, 'quelle': quelle} if temperatur is not None else {}),
                **({'vram_belegt': belegt} if belegt is not None else {}), **({'thermisch': thermisch} if thermisch else {})}

    def _ram_zelle(self):
        probe = self._hardware_probe()
        mem = (probe or {}).get('memory') or {}
        frei, gesamt = self._wert(mem.get('available')), self._wert(mem.get('total'))
        if frei is None or not gesamt:
            return None
        return {'value': f'{frei:.1f}/{gesamt:.0f} GB', 'hint': 'Arbeitsspeicher frei/gesamt', 'tone': 'warn' if frei < 2 else 'ok'}

    @staticmethod
    def _server_zelle(server):
        if not isinstance(server, dict):
            return None
        running = bool(server.get('running'))
        port = ''
        try:
            port = ' · Port ' + str(urlsplit(str(server.get('endpoint') or '')).port or '')
        except ValueError:
            port = ''
        build = server.get('engine_build')
        check = server.get('engine_check')
        hint = ('Engine ' + str(build) if build else 'Engine') + port + (' · ' + str(check) if check and check != 'ok' else '')
        return {'value': 'bereit' if running else 'aus', 'hint': hint.strip(' ·'), 'tone': 'ok' if running else 'off'}

    def _scheduler_zelle(self):
        view = self.slots_view()
        if view is None or not view.get('enabled'):
            return {'value': 'aus', 'hint': 'Scheduler nicht eingeschaltet', 'tone': 'off'}
        if view.get('error'):
            return {'value': 'Fehler', 'hint': str(view['error']), 'tone': 'bad'}
        belegt, queue = len(view.get('belegt') or []), len(view.get('schlange') or [])
        if belegt or queue:
            return {'value': f'{belegt} in Arbeit', 'hint': f'{queue} wartet' if queue else 'Slots belegt', 'tone': 'warn' if queue else 'ok'}
        return {'value': 'bereit', 'hint': 'keine Slots belegt', 'tone': 'ok'}

    def _wissen_gauge(self):
        """SPEC_SHELL_WISSEN_v1 §4.3: Modus, Abdeckung und offene Vorschläge; ohne Schalter `wissen` keine Zelle (das Instrument sagt „aus“)."""
        from .wissen import desk_basis
        try:
            return desk_basis.strip_zelle(getattr(self.runtime, 'wissen', None))
        except Exception:
            return None

    def _cloud_gauge(self):
        """Die Online-KI in der Leiste: bereit (Schlüssel gesetzt), Schlüssel fehlt, oder kein Anbieter eingeschaltet."""
        c = self.gateway_cloud()
        if c['bereit']:
            return {'value': 'Cloud · ' + c['bereit'][0], 'hint': 'Anbieter bereit · Klick schaltet die Gesprächsauswahl', 'tone': 'ok'}
        if c['anbieter']:
            return {'value': 'Cloud · ohne Schlüssel', 'hint': 'Anbieter ' + c['anbieter'][0] + ' braucht einen Schlüssel', 'tone': 'warn'}
        return {'value': 'Cloud · aus', 'hint': 'kein Anbieter eingeschaltet', 'tone': 'off'}

    def route(self, payload):
        return self.runtime.capability_router.route(
            payload.get('intent', ''),
            payload.get('objective'),
            payload.get('mission_class', 'S1'),
            payload.get('topic'),
        )

    def create_chat_mission(self, payload):
        intent = str(payload.get('intent') or '').strip()
        if not intent:
            raise ValueError('intent_required')
        mission_class = payload.get('mission_class', 'S1')
        objective = payload.get('objective')
        with self.lock:
            project=self.projects.get(payload['project_id']) if payload.get('project_id') else None
            m = self.runtime.brain.create_mission(intent, objective, mission_class)
            if project:
                m['context']['refs'].append({'project_id':project['project_id'],'workspace_path':project['workspace_path']})
                self.runtime.missions.save(m)
            # Advance only through UNDERSTAND and PLAN. No execution happens here.
            m = self.runtime.brain.run(m['identity']['mission_id'], max_steps=3)
        return {
            'mission': _compact_mission(m),
            'full_phase': m.get('lifecycle', {}),
            'route': ((m.get('routing') or {}).get('route') or {}),
            'plan': m.get('plan', {}),
            'message': 'Mission vorbereitet. Noch keine Ausführung gestartet.',
        }

    CHAT_SYSTEM = ('Du bist SEDRA, der Assistent des Captains. Antworte kurz und auf Deutsch, in einfachem Text. '
                   'Du bewegst dich in der Oberfläche über deine Werkzeuge: Fenster öffnen (open_place, open_object), nachsehen, was mit '
                   'einem Objekt geht (list_actions), und Handlungen vorschlagen (propose_action, propose_intent). Was du vorschlägst, '
                   'bekommt der Captain als Knopf; erst sein Klick führt es aus, und was eine Freigabe braucht, läuft danach über die '
                   'Entscheidungen. Du änderst keine Dateien und startest keine Programme außerhalb dieser Handlungen. '
                   'Dateien und Ordner siehst du nur, wenn der Captain sie anhängt; dann steht ihr Inhalt in der Nachricht. '
                   'Behaupte nie, etwas getan zu haben – sag, was du vorgeschlagen oder geöffnet hast.')

    # Der Planungstisch (19.10.2026): ein Assistent in einer Rolle plant mit dem Captain – jede Festlegung ist ein Vorschlag (Knopf)
    PLANUNG_SYSTEM = ('Du bist {rolle} am Planungstisch der Firma und planst mit dem Captain. Antworte kurz und auf Deutsch, in einfachem Text. '
                      'Deine Aufgabe: aus dem Gespräch Ziele und Aufträge machen. Ein Ziel mit mehreren Schritten legst du mit propose_intent an '
                      '(Titel, Satz, und die Stufen in der Reihenfolge, 2 bis 12); einen einzelnen Auftrag mit klarem Ergebnis mit propose_task. '
                      'Frag nach, wenn das Ziel oder das Ergebnis unklar ist – aber höchstens eine Rückfrage, dann schlag vor. '
                      'Was du vorschlägst, bekommt der Captain als Knopf; erst sein Klick legt es an, und es wird nichts ausgeführt. '
                      'Behaupte nie, etwas angelegt zu haben. Wo du stehst, siehst du mit arbeitsplatz_stand und list_missions.')
    PLANUNG_ROLLEN = {'planner': 'der Planer', 'researcher': 'der Rechercheur', 'coder': 'der Entwickler', 'reviewer': 'der Prüfer',
                      'documentation': 'der Dokumentar', 'context curator': 'der Kontextpfleger'}

    def planung_reply(self, payload):
        """POST /api/planung/reply {text, history, rolle, mission_id} – das Gespräch am Planungstisch: derselbe Weg wie chat_reply
        (Control Master, Audit, Inhaltsschutz), nur mit dem Systemsatz der Rolle und den Werkzeugen des Planens (chat_tools.PLANUNG_TOOLS)."""
        rolle = str(payload.get('rolle') or 'planner').strip().lower()[:40]
        return self.chat_reply(dict(payload, modus='planung', rolle=rolle))

    CHAT_STATE_WORDS = ('modell', 'kontext', 'profil', 'schalter', 'geladen', 'läuft', 'laeuft', 'gpu', 'grafikspeicher', 'einstellung', 'kv-cache',
                        'projekt', 'karte', 'mission', 'audit', 'verlauf', 'doku', 'dokument',
                        'gateway', 'vorgang', 'regel', 'leitfaden', 'schutzklasse', 'merkmal', 'entwurf',   # B6-G-03: nachschlagen, nicht raten
                        'oberfläche', 'oberflaeche', 'arbeitsplatz', 'teststrecke', 'posteingang', 'umschalter')   # Build 24: der Arbeitsplatz
    # Build 19: ein Satz, der etwas öffnen oder tun will, muss über ein Werkzeug laufen – sonst sagt ein kleines Modell „das kann ich nicht“
    CHAT_MOVE_WORDS = ('öffne', 'oeffne', 'fenster', 'zeig', 'lade', 'entlade', 'starte', 'führe', 'fuehre', 'ausführ', 'ausfuehr',
                       'teste', 'übernimm', 'uebernimm', 'vorhaben', 'aufgabe', 'freigabe', 'entscheidung')
    CHAT_TOOL_NOTE = (' Will der Captain ein Fenster sehen, rufe open_place (Orte aus list_places) oder open_object. Will er etwas tun lassen '
                      '(Modell laden, Aufgabe ausführen, Kandidat testen), rufe erst list_actions und dann propose_action. Ein größerer '
                      'Auftrag wird mit propose_intent ein Vorhaben. Sag nie „das kann ich nicht“, wenn eines dieser Werkzeuge passt.'
                      ' Du weißt nichts über deine Umgebung, bis du es nachschaust. Fragt der Captain nach dem geladenen Modell, dem Kontext, '
                      'den Modellen, dem Profil, den Schaltern, Projekten, Karten, dem Verlauf (Audit) oder der Doku, rufe das passende Werkzeug auf '
                      'und antworte danach aus dessen Ergebnis. Nenne nur Werte, die ein Werkzeug geliefert hat; was als Maximum gilt, sagt das Rezept (context_maximum), '
                      'nicht eine Messung. Fragt der Captain nach dem KI GateWay, einem Vorgang (GW-…), einer Regel (R-01…R-16), einem Merkmal, '
                      'dem Ablauf oder einem Fehlercode, rufe erst gateway_status, gateway_vorgang, gateway_regel oder gateway_leitfaden; einen Text, '
                      'den er dir gibt, prüfst du mit gateway_pruefe_text. Du siehst nie den Anfragetext eines Vorgangs – sag das, statt ihn zu erfinden. '
                      'Fragt der Captain, wo etwas in der Oberfläche ist, wie er etwas tut (Projekt anlegen, Modell hinzufügen, Teststrecke, Freigabe) '
                      'oder was als Nächstes ansteht, rufe arbeitsplatz_wissen bzw. arbeitsplatz_stand und antworte daraus. '
                      'Rate nie. Will der Captain etwas ändern (zum Beispiel den Kontext), schlage es mit propose_routing_change oder '
                      'propose_switch vor. Das wird erst wirksam, wenn der Captain im Fenster Modelle freigibt. Sag nie, dass etwas geändert ist, '
                      'bevor es freigegeben wurde; sag stattdessen, dass der Vorschlag im Fenster Modelle zur Freigabe liegt.')

    ATTACH_LIST_LIMIT = 150
    ATTACH_DEPTH = 4
    ATTACH_FILE_BYTES = 12_000
    ATTACH_MAX = 5
    # Files that hold secrets are never read into a model prompt, whatever the Captain types (hardening 2026-10-14; the list follows .gitignore).
    SECRET_NAMES = re.compile(r'^(\.env(\..*)?|tokens\.json|cloud_keys\.json|(cli|mcp)\.json|.*\.token|id_(rsa|ed25519|ecdsa)(\.pub)?|.*\.(pem|key|pfx|p12|kdbx))$', re.I)
    SECRET_DIRS = frozenset({'.ssh', '.gnupg', '.aws', '.azure', '.kube', '.docker', 'clients'})     # Härtung 30.10.: Client-Token (runtime_data/uix/clients) und Cloud-Schlüssel

    def _refuse_secret(self, path):
        parts = {p.lower() for p in path.parts}
        if parts & self.SECRET_DIRS or self.SECRET_NAMES.match(path.name): raise ValueError('secret_file_refused')

    def chat_attach(self, payload):
        """Read-only look at a file or folder the captain names in the chat: kind, size, folder listing or a text excerpt.
        Nothing is changed; the result is shown to the captain and sent along as context with the next message."""
        raw = str(payload.get('path') or '').strip().strip('"')
        if not raw or len(raw) > 500 or chr(0) in raw: raise ValueError('path_required')
        path = Path(raw)
        if not path.is_absolute(): raise ValueError('absolute_path_required')
        try:
            path = path.resolve(strict=True)
        except OSError:
            raise ValueError('path_not_found')
        self._refuse_secret(path)
        if path.is_dir():
            # Subfolders are listed too (model folders keep their files two levels down), depth-limited and bounded.
            entries, truncated = [], False
            for root, dirs, files in os.walk(path):
                rel = Path(root).relative_to(path)
                dirs[:] = sorted(d for d in dirs if d not in self.HIDDEN_NAMES)
                if len(rel.parts) >= self.ATTACH_DEPTH: dirs[:] = []
                dirs[:] = [d for d in dirs if d.lower() not in self.SECRET_DIRS]
                for f in sorted(files, key=str.lower):
                    if self.SECRET_NAMES.match(f): continue
                    if len(entries) >= self.ATTACH_LIST_LIMIT: truncated = True; break
                    try: size = os.path.getsize(os.path.join(root, f))
                    except OSError: size = None
                    entries.append({'name': (rel / f).as_posix(), 'type': 'file', 'size': size})
                if truncated: break
            self.runtime.audit.append('UIX_CHAT_ATTACH', component='uix', payload={'kind': 'dir', 'path': str(path), 'entries': len(entries)})
            return {'path': str(path), 'kind': 'dir', 'entries': entries, 'truncated': truncated}
        if not path.is_file(): raise ValueError('path_not_found')
        out = {'path': str(path), 'kind': 'file', 'size': path.stat().st_size}
        try:
            with open(path, 'rb') as fh: data = fh.read(self.ATTACH_FILE_BYTES + 1)
            out['excerpt'] = data[:self.ATTACH_FILE_BYTES].decode('utf-8')
            out['truncated'] = len(data) > self.ATTACH_FILE_BYTES
        except UnicodeDecodeError:
            out['binary'] = True
        except OSError:
            raise ValueError('access_blocked')
        self.runtime.audit.append('UIX_CHAT_ATTACH', component='uix', payload={'kind': 'file', 'path': str(path), 'bytes': out['size'], 'binary': bool(out.get('binary'))})
        return out

    def _attachment_context(self, attachments):
        """Context block for the model: what the captain attached, re-read here (the client's text is not trusted)."""
        if not attachments: return ''
        if not isinstance(attachments, list) or len(attachments) > self.ATTACH_MAX or not all(isinstance(a, str) for a in attachments): raise ValueError('invalid_attachments')
        parts = []
        for raw in attachments:
            info = self.chat_attach({'path': raw})
            if info['kind'] == 'dir':
                listing = '\n'.join('- ' + e['name'] + (' (' + str(round(e['size'] / 2**20)) + ' MB)' if e.get('size') else '') for e in info['entries'])
                parts.append('Ordner ' + info['path'] + ' enthält diese Dateien (inkl. Unterordner):\n' + listing + ('\n... (gekürzt)' if info['truncated'] else ''))
            elif info.get('binary'):
                parts.append('Datei ' + info['path'] + ' (' + str(info['size']) + ' Bytes, kein Text)')
            else:
                parts.append('Datei ' + info['path'] + ':\n' + info['excerpt'] + ('\n... (gekürzt)' if info['truncated'] else ''))
        return 'Vom Captain angehängt (nur Lesezugriff, nichts davon wurde verändert):\n' + '\n\n'.join(parts) + '\n\n'

    def chat_reply(self, payload):
        """Text answer of the loaded local model to a chat message. Goes through the Control Master like every model call
        (feasibility, audit, usage metrics) and is bound to the mission that was created for this message. No tools, no execution."""
        mission_id = str(payload.get('mission_id') or '').strip()      # empty: the first reply of a chat opens its session mission
        text = str(payload.get('text') or '').strip()
        if not text or len(text) > 8000: raise ValueError('text_required')
        history = payload.get('history') or []
        if not isinstance(history, list) or len(history) > 20: raise ValueError('invalid_history')
        attached = self._attachment_context(payload.get('attachments'))
        # Ticket B6-G-03 (Klaus 15.10. 14:27: „Wissensbasis kommt vor Modellwissen“): Fragen an das GateWay beantwortet die Wissensbasis
        # deterministisch – auch ohne Modell, und im Studio auch dann, wenn eines geladen ist. Kein Modellaufruf, kein Text im Audit.
        from .gateway.wissen import GatewayWissen
        from .desk import arbeitsplatz as desk_arbeitsplatz
        shell = self.aktive_shell()
        if GatewayWissen.zustaendig(text, shell):
            out = self.gw_wissen.antwort(text, (str(payload['vorgang']) if payload.get('vorgang') else None))
            self.runtime.audit.append('UIX_CHAT_GATEWAY_WISSEN', component='gateway', payload={'art': out['art'], 'shell': shell, 'actions': len(out['ui_actions']), 'via': 'chat'})
            return {'status': 'completed', 'reply': out['reply'], 'model': 'gateway-wissen', 'truncated': False, 'mission_id': mission_id,
                    'tools_used': [], 'proposals': [], 'ui_actions': out['ui_actions'], 'quelle': out['quelle']}
        # Build 24 (B6-G-06): Fragen nach dem Arbeitsplatz – wo etwas ist, wie man es tut, was als Nächstes ansteht – beantwortet die
        # Arbeitsplatz-Wissensbasis aus Code und Live-Stand; im Studio bleibt „was als Nächstes“ beim GateWay (oben).
        if desk_arbeitsplatz.zustaendig(text, shell):
            out = self.arbeitsplatz.antwort(text, shell)
            self.runtime.audit.append('UIX_CHAT_ARBEITSPLATZ_WISSEN', component='uix', payload={'art': out['art'], 'shell': shell, 'actions': len(out['ui_actions']), 'via': 'chat'})
            return {'status': 'completed', 'reply': out['reply'], 'model': 'arbeitsplatz-wissen', 'truncated': False, 'mission_id': mission_id,
                    'tools_used': [], 'proposals': [], 'ui_actions': out['ui_actions'], 'quelle': out['quelle']}
        turns = []
        for h in history[-8:]:
            if not isinstance(h, dict) or h.get('role') not in ('user', 'assistant') or not isinstance(h.get('content'), str): raise ValueError('invalid_history')
            turns.append({'role': h['role'], 'content': h['content'][:4000]})
        rt = self.runtime
        server = getattr(rt, 'llama_server', None)
        loaded = server.loaded_models() if server is not None else []
        # SPEC_SHELL_WISSEN_v1 §4.6 (W-E4): „Frag das Wissen“ – nur, wenn die Shell es einschaltet (gespraech.wissen); nur lokal, Stufe 6
        wissen = None
        if payload.get('wissen') is True and getattr(rt, 'wissen', None) is not None:
            from .wissen import desk_basis
            wissen_extra, wissen = desk_basis.kontext(rt.wissen, text, mission_id or None)
            if not loaded:
                return {'status': 'completed', 'reply': desk_basis.ohne_modell(wissen), 'model': 'wissen', 'truncated': False, 'mission_id': mission_id,
                        'tools_used': [], 'proposals': [], 'ui_actions': [], 'wissen': desk_basis.nachweis(wissen)}
        if not loaded:
            # Befund M1 (Architekturreview): ein ungültiger Wert in der Konfiguration schaltet den Server still ab – der Grund gehört in den Chat
            grund = getattr(rt, 'llama_server_error', None)
            return {'status': 'no_model', 'message': 'Kein Modell geladen.' + (' Grund: ' + str(grund) if grund else '')}
        model = loaded[0].get('identifier') or loaded[0].get('modelKey')
        with self.lock:
            if not mission_id:
                # One mission carries all model calls of a chat window (audit, usage). It is not planned: a plan is made only on request.
                mission = rt.brain.create_mission('Chat-Sitzung mit dem lokalen Modell', None, 'S1')
                mission_id = mission['identity']['mission_id']
            else:
                mission = rt.missions.load(mission_id)
            # The model may call the read-only environment tools (chat_tools.py) before it answers. Every model turn goes through the
            # Control Master like a plain chat call (feasibility, usage, audit); the tool calls are audited below.
            planung = payload.get('modus') == 'planung'
            if planung:
                from .chat_tools import PLANUNG_TOOLS
                box = ChatTools(self, PLANUNG_TOOLS)
                rolle = str(payload.get('rolle') or 'planner')
                system = self.PLANUNG_SYSTEM.format(rolle=self.PLANUNG_ROLLEN.get(rolle, 'der Assistent „' + rolle[:40] + '“')) + ' ' + self.arbeitsplatz.beschreibung(shell)
            else:
                box = ChatTools(self)
                # Build 24: das Modell weiß, in welcher Oberfläche es arbeitet (Zonen, eigene Wörter, Wege) – aus dem Code, nicht geraten
                system = self.CHAT_SYSTEM + ' ' + self.arbeitsplatz.beschreibung(shell) + self.CHAT_TOOL_NOTE
            messages = [{'role': 'system', 'content': system}, *turns, {'role': 'user', 'content': attached + text}]
            if wissen is not None and wissen_extra:
                from .wissen import lauf as wissen_lauf
                messages = wissen_lauf.nachrichten_mit(messages, wissen_extra)

            # A question about the system (model, context, profile, switches) must be looked up: the first turn then forces a tool call.
            # Without this a small model answers from memory (2026-10-14: a right-looking context value that no tool had read).
            low = text.lower()
            asks_state = any(k in low for k in self.CHAT_STATE_WORDS) or any(k in low for k in self.CHAT_MOVE_WORDS)
            turn_no = [0]

            def post(body):
                turn_no[0] += 1
                choice = 'required' if asks_state and turn_no[0] == 1 else 'auto'
                out = rt.control.execute(mission, {'action': 'model_inference', 'provider': 'llama-cpp-server', 'model': body['model'],
                                                   'temperature': body['temperature'], 'max_tokens': body['max_tokens'],
                                                   'messages': body['messages'], 'tools': body['tools'], 'tool_choice': choice})
                if out.get('status') != 'completed': raise RuntimeError(str(out.get('reason_code') or out.get('error') or out.get('status')))
                r = out['model_result']
                usage = r.get('usage') or {}
                return {'choices': [{'message': r.get('message') or {'content': r.get('content') or ''}, 'finish_reason': r.get('finish_reason')}],
                        'usage': {'prompt_tokens': usage.get('input_tokens') or 0}}

            res = run_tool_loop(post, model, messages, box, {'temperature': 0.7}, max_tokens=2048 if attached else 1024)   # the model reasons first; answers about attachments are longer
        self.runtime.audit.append('UIX_CHAT_TOOLS', component='uix', payload={'model': model, 'calls': box.calls, 'turns': res.get('turns'), 'finish': res.get('finish'),
                                                                             'offered': [a['kind'] for a in box.ui_actions], 'modus': 'planung' if planung else 'gespraech'})
        if res.get('error'):
            return {'status': 'failed', 'message': str(res['error'])[:300]}
        content = res.get('content')
        if not isinstance(content, str) or not content.strip():
            return {'status': 'failed', 'message': 'model_answer_truncated' if res.get('finish') == 'length' else 'model_answer_empty'}
        out = {'status': 'completed', 'reply': content.strip(), 'model': model, 'truncated': res.get('finish') == 'length', 'mission_id': mission_id,
               'tools_used': box.calls, 'proposals': box.proposals, 'ui_actions': box.ui_actions}
        if wissen is not None:                                   # Zitatprüfung wie bei den Agenten (D7.6, WIS-07)
            from .wissen import desk_basis, lauf as wissen_lauf
            if wissen.get('treffer'):
                out['reply'] = wissen_lauf.nachbereite(out['reply'], wissen, mission_id=mission_id, audit=rt.wissen.audit)
            out['wissen'] = desk_basis.nachweis(wissen)
        return out

    def run_mission(self, payload):
        mission_id = str(payload.get('mission_id') or '').strip()
        if not mission_id:
            raise ValueError('mission_id_required')
        max_steps = payload.get('max_steps',20)
        if type(max_steps) is not int or not 1 <= max_steps <= 32: raise ValueError('max_steps_out_of_range')
        with self.lock:
            m = self.runtime.brain.run(mission_id, max_steps=max_steps)
        return {'mission': _compact_mission(m), 'full_phase': m.get('lifecycle', {}), 'pending_gates': m.get('human_gates', {}).get('pending', [])}

    def mission_lifecycle(self, mission_id, aktion):
        """Schließen, Beenden und Archivieren einer Aufgabe (Verben in desk/actions.py). Ohne Gate: es wird nichts ausgeführt,
        nur der Stand gesetzt. Beenden folgt der Phasentabelle (FAILED nur, wo sie es erlaubt); jede Änderung steht im Audit."""
        with self.lock:
            m = self.runtime.missions.load(mission_id)
            status, phase = m['lifecycle']['status'], m['lifecycle']['phase']
            if aktion == 'schliessen':
                if status != 'active' or phase in ('EXECUTE', 'VERIFY', 'REWORK'): raise ValueError('nicht_schliessbar_jetzt')
                m['lifecycle']['status'] = 'closed'
            elif aktion == 'beenden':
                if status != 'active': raise ValueError('nicht_beendbar_jetzt')
                try: self.runtime.missions.transition(m, 'FAILED')
                except InvalidTransition as exc: raise ValueError('phase_erlaubt_kein_beenden') from exc
                m['result'] = {'kind': m.get('result', {}).get('kind'), 'qualification': 'BEENDET', 'accepted': False, 'tests_executed': False}
                self.runtime.missions.save(m)
            elif aktion == 'archivieren':
                if status != 'closed': raise ValueError('nicht_archivierbar_jetzt')
                m['lifecycle']['status'] = 'archived'
                m['lifecycle']['archived_at'] = utcnow()
            else:
                raise ValueError('unknown_lifecycle_action')
            if aktion != 'beenden': self.runtime.missions.save(m)
            self.runtime.audit.append('MISSION_LIFECYCLE', component='desk', mission_id=mission_id,
                                      payload={'aktion': aktion, 'von': status, 'nach': m['lifecycle']['status'], 'phase': m['lifecycle']['phase']})
        return {'status': 'done', 'mission_id': mission_id, 'lifecycle': m['lifecycle']}

    def approve_gate(self, payload):
        mission_id = str(payload.get('mission_id') or '').strip()
        gate_id = payload.get('gate_id')
        if not isinstance(gate_id,str) or not gate_id: raise ValueError('exact_gate_id_required')
        if not mission_id:
            raise ValueError('mission_id_required')
        with self.runtime.missions.execution_lock(mission_id):
            m = self.runtime.missions.load(mission_id)
            pending = m.get('human_gates', {}).get('pending', [])
            if not pending:
                raise ValueError('no_pending_human_gate')
            index = 0
            if gate_id:
                index = next((i for i, g in enumerate(pending) if g.get('gate_id') == gate_id), None)
                if index is None:
                    raise ValueError('gate_id_not_pending')
            gate = pending[index]
            token = self.runtime.guard.approve(gate)
            m['human_gates']['pending'].pop(index)
            m['human_gates']['resolved'].append(gate)
            m['execution']['approval_token'] = token
            self.runtime.missions.save(m)
        return {'status': 'approved', 'mission_id': mission_id, 'gate_id': gate.get('gate_id')}

    def reject_gate(self, payload):
        mission_id = str(payload.get('mission_id') or '').strip()
        gate_id = payload.get('gate_id')
        if not isinstance(gate_id,str) or not gate_id: raise ValueError('exact_gate_id_required')
        if not mission_id: raise ValueError('mission_id_required')
        with self.runtime.missions.execution_lock(mission_id):
            m = self.runtime.missions.load(mission_id)
            pending = m.get('human_gates', {}).get('pending', [])
            index = next((i for i, g in enumerate(pending) if g.get('gate_id') == gate_id), None)
            if index is None: raise ValueError('gate_id_not_pending')
            gate = self.runtime.guard.reject(pending.pop(index))
            m['human_gates']['resolved'].append(gate)
            # a denied mission waits instead of running on; where PAUSED is not allowed the phase stays as it is
            if 'PAUSED' in ALLOWED.get(m['lifecycle']['phase'], set()): self.runtime.missions.transition(m, 'PAUSED')
            else: self.runtime.missions.save(m)
        return {'status': 'rejected', 'mission_id': mission_id, 'gate_id': gate_id}

    def mission_details(self, payload):
        return self.runtime.missions.load(payload['mission_id'])

    # ---- machine-local switches (local_config/switches.yaml): changed only behind a Captain gate, effective at the next start
    SWITCH_ACTION = 'change_switch'

    def _switch_path(self):
        return self.runtime.project_root / 'local_config' / 'switches.yaml'

    def _switch_values(self):
        path = self._switch_path()
        return LocalSwitches.load(path).values if path.exists() else {}

    def _switch_digest(self):
        path = self._switch_path()
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None

    def switches_view(self):
        values = self._switch_values()
        items = [{'section': s, 'key': k, 'value': values.get(s, {}).get(k)} for s in SWITCH_ALLOWED for k in sorted(SWITCH_ALLOWED[s])]
        return {'items': items, 'restart_needed': values != self._switch_boot,
                'error': getattr(self.runtime, 'switches_error', None)}

    def _check_switch(self, payload):
        section, key, value = payload.get('section'), payload.get('key'), payload.get('value')
        if section not in SWITCH_ALLOWED or key not in SWITCH_ALLOWED[section]: raise ValueError('unknown_switch')
        if type(value) is not bool: raise ValueError('switch_value_must_be_boolean')
        return section, key, value

    def switch_request(self, payload):
        section, key, value = self._check_switch(payload)
        old = self._switch_values().get(section, {}).get(key)
        binding = {'section': section, 'key': key, 'old': old, 'new': value, 'file_sha256': self._switch_digest()}
        target = f'switch:{section}.{key}'
        with self.lock:
            m = self.runtime.brain.create_mission(f'Schalter {section}.{key} auf {"an" if value else "aus"} stellen', None, 'S1')
            gate = self.runtime.guard.create_gate(m['identity']['mission_id'], self.SWITCH_ACTION, target,
                                                  risks=['wirkt erst nach Neustart der SEDRA-Oberfläche'], rollback_available=True, request_binding=binding)
            m['human_gates']['pending'].append(gate)
            m['context']['switch_request'] = binding
            self.runtime.missions.save(m)
        return self._remember('switch', {'mission_id': m['identity']['mission_id'], 'gate': gate, 'binding': binding})

    def _remember(self, kind, res):
        """Keeps a change request open until its gate is decided, so the Modelle window can show it even when the chat made it."""
        self.__dict__.setdefault('open_requests', {})[res['mission_id']] = dict(res, kind=kind)
        return res

    def _open_requests(self):
        out = []
        for mid, req in list(self.__dict__.get('open_requests', {}).items()):
            try: m = self.runtime.missions.load(mid)
            except Exception: self.open_requests.pop(mid, None); continue
            pending = {g.get('gate_id') for g in (m.get('human_gates') or {}).get('pending', [])}
            if req['gate'].get('gate_id') in pending: out.append({'kind': req['kind'], 'mission_id': mid, 'gate': req['gate'], 'binding': req['binding']})
            else: self.open_requests.pop(mid, None)
        # Nach einem Neustart ist die Merkliste leer, das Gate aber steht noch in der Mission. Offene GateWay-Freigaben daher
        # zusätzlich aus den Missionen lesen – sonst zeigt der Knopf „Jetzt freigeben“ auf eine Entscheidung, die es nicht gibt.
        known = {r['mission_id'] for r in out}
        for m in self.runtime.missions.list():
            mid = (m.get('identity') or {}).get('mission_id')
            binding = (m.get('context') or {}).get('gateway_request')
            if not mid or mid in known or not binding: continue
            for gate in (m.get('human_gates') or {}).get('pending', []):
                if isinstance(gate, dict) and gate.get('gate_id'):
                    out.append({'kind': 'gateway', 'mission_id': mid, 'gate': gate, 'binding': binding})
                    break
        out += desk_gated.pending(self, {r['mission_id'] for r in out})     # Spec 1: gated-Anträge nach einem Neustart (G2-S1-09)
        return out

    @staticmethod
    def _edit_switch_text(text, section, key, value):
        """Changes one boolean in the inline-mapping layout of switches.yaml; comments and every other line stay as they are."""
        word = 'true' if value else 'false'
        line = re.compile(r'^(\s+' + re.escape(section) + r':\s*\{)([^}]*)(\}.*)$', re.M)
        m = line.search(text)
        if m:
            pairs = [p.strip() for p in m.group(2).split(',') if p.strip()]
            found = False
            for i, p in enumerate(pairs):
                if p.split(':')[0].strip() == key: pairs[i] = f'{key}: {word}'; found = True
            if not found: pairs.append(f'{key}: {word}')
            return text[:m.start()] + m.group(1) + ', '.join(pairs) + m.group(3) + text[m.end():]
        entry = f'  {section}: {{{key}: {word}}}'
        head = re.search(r'^switches:[ \t]*\r?$', text, re.M)
        if head: return text[:head.end()] + '\n' + entry + text[head.end():]
        return text.rstrip('\n') + '\nswitches:\n' + entry + '\n'

    def switch_apply(self, payload):
        mission_id = str(payload.get('mission_id') or '').strip()
        if not mission_id: raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            binding = (m.get('context') or {}).get('switch_request')
            token = (m.get('execution') or {}).get('approval_token')
            if not binding: raise ValueError('not_a_switch_request')
            if not token: raise ValueError('captain_approval_required')
            if binding['file_sha256'] != self._switch_digest(): raise ValueError('switch_file_changed_repeat_request')
            target = f"switch:{binding['section']}.{binding['key']}"
            if not rt.guard.authorize(token, mission_id=mission_id, action=self.SWITCH_ACTION, target=target, request_binding=binding)['authorized']:
                raise ValueError('captain_approval_invalid')
            path = self._switch_path()
            old_text = path.read_text(encoding='utf-8') if path.exists() else ''
            backup = None
            if path.exists():
                backup = self._sicherung(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._write_raw(path, self._edit_switch_text(old_text, binding['section'], binding['key'], binding['new']))
            try: LocalSwitches.load(path)
            except ValueError as exc:                      # never leave a file the runtime would refuse
                self._write_raw(path, old_text); raise ValueError(str(exc))
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'switch_change', 'section': binding['section'], 'key': binding['key'], 'old': binding['old'], 'new': binding['new'],
                           'backup': backup.name if backup else None, 'effective': 'next_start'}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('LOCAL_SWITCH_CHANGED', component='uix', mission_id=mission_id, payload={k: m['result'][k] for k in ('section', 'key', 'old', 'new')})
        return {'status': 'applied', 'section': binding['section'], 'key': binding['key'], 'new': binding['new'], 'effective': 'next_start'}

    # ---- role routing overlay (local_config/role_routing.yaml): a few fields of the Captain's own recipes, behind a Captain gate
    ROUTING_ACTION = 'change_routing'
    ROUTING_FIELDS = {'enabled': 'Aktiv', 'context_recommended': 'Kontext', 'n_cpu_moe': 'Experten im Arbeitsspeicher', 'kv_cache_type': 'KV-Cache-Genauigkeit'}
    KV_TYPES = ('f16', 'q8_0')

    def _routing_path(self):
        return self.runtime.project_root / 'local_config' / 'role_routing.yaml'

    @staticmethod
    def _read_raw(path):
        with open(path, encoding='utf-8', newline='') as f: return f.read()

    @staticmethod
    def _write_raw(path, text):
        atomic_write_bytes(Path(path), text.encode('utf-8'))   # Härtung 30.10.: Temp + replace – nie eine halbe Datei; Zeilenenden bleiben, wie sie sind

    @staticmethod
    def _sicherung(path):
        """Kopie mit Zeitstempel bis zur Sekunde (Härtung 30.10.: zwei Änderungen am selben Tag überschrieben sich die Sicherung)."""
        ziel = path.with_name(path.name + '.bak-' + utcnow()[:19].replace(':', '').replace('T', '-') + '-uix')
        shutil.copy2(path, ziel)
        return ziel

    def _routing_recipes(self):
        path = self._routing_path()
        if not path.exists(): return []
        data = (yaml.safe_load(self._read_raw(path)) or {}).get('role_routing') or {}
        out = []
        for cap in data.get('capabilities') or []:
            profile = cap.get('profile') or {}
            context = profile.get('context') or {}
            server = profile.get('server') or {}
            out.append({'id': cap['id'], 'model': cap.get('model'), 'enabled': cap.get('enabled', True),
                        'context_recommended': context.get('recommended'), 'context_tiers': context.get('tiers') or [],
                        'n_cpu_moe': server.get('n_cpu_moe'), 'kv_cache_type': server.get('kv_cache_type'), 'has_server': 'server' in profile})
        return out

    def _routing_values(self):
        try: return {r['id']: {k: r[k] for k in ('enabled', 'context_recommended', 'n_cpu_moe', 'kv_cache_type')} for r in self._routing_recipes()}
        except Exception: return {}

    def routing_config_view(self):
        return {'recipes': self._routing_recipes(), 'restart_needed': self._routing_values() != self._routing_boot,
                'fields': self.ROUTING_FIELDS}

    def _check_routing_change(self, payload):
        rid, field, value = payload.get('recipe_id'), payload.get('field'), payload.get('value')
        recipe = next((r for r in self._routing_recipes() if r['id'] == rid), None)
        if recipe is None: raise ValueError('unknown_recipe')
        if field not in self.ROUTING_FIELDS: raise ValueError('unknown_field')
        if field == 'enabled':
            if type(value) is not bool: raise ValueError('value_must_be_boolean')
        elif field == 'context_recommended':
            if type(value) is not int or value not in recipe['context_tiers']: raise ValueError('context_must_be_one_of_the_tiers')
        elif field == 'n_cpu_moe':
            if type(value) is not int or not 0 <= value <= 48 or not recipe['has_server']: raise ValueError('n_cpu_moe_must_be_0_to_48')
        elif field == 'kv_cache_type':
            if value not in self.KV_TYPES or not recipe['has_server']: raise ValueError('kv_cache_type_must_be_f16_or_q8_0')
        return recipe, field, value

    @staticmethod
    def _recipe_span(lines, rid):
        start = next((i for i, l in enumerate(lines) if re.fullmatch(r'    - id:\s*' + re.escape(rid) + r'\s*', l.rstrip('\r\n'))), None)
        if start is None: raise ValueError('recipe_not_in_file')
        end = len(lines)
        for i in range(start + 1, len(lines)):
            t = lines[i].rstrip('\r\n')
            if re.match(r'    - id:', t) or (t.strip() and not t.lstrip().startswith('#') and len(t) - len(t.lstrip()) <= 2): end = i; break
        return start, end

    @classmethod
    def _edit_routing_text(cls, text, rid, field, value, stamp):
        lines = text.splitlines(keepends=True)
        start, end = cls._recipe_span(lines, rid)
        eol = '\r\n' if lines[start].endswith('\r\n') else '\n'
        word = 'true' if value is True else 'false' if value is False else str(value)
        span = range(start + 1, end)
        if field == 'enabled':
            for i in span:
                if re.match(r'      enabled:\s*(true|false)', lines[i]):
                    lines[i] = f'      enabled: {word}   # set in the UIX {stamp}{eol}'; break
            else:
                lines.insert(start + 1, f'      enabled: {word}   # set in the UIX {stamp}{eol}')
        elif field == 'context_recommended':
            for i in span:
                new, n = re.subn(r'(context:\s*\{recommended:\s*)\d+', lambda m: m.group(1) + word, lines[i], count=1)
                if n: lines[i] = new; break
            else: raise ValueError('context_line_not_found')
        else:
            for i in span:
                if re.match(r'\s+server:\s*\{', lines[i]):
                    new, n = re.subn(r'(\b' + field + r':\s*)[A-Za-z0-9_.]+', lambda m: m.group(1) + word, lines[i], count=1)
                    if not n: new = re.sub(r'\}(\s*(?:#.*)?)$', lambda m: f', {field}: {word}' + '}' + m.group(1), lines[i].rstrip('\r\n'), count=1) + eol
                    lines[i] = new; break
            else: raise ValueError('server_line_not_found')
        return ''.join(lines)

    def routing_request(self, payload):
        recipe, field, value = self._check_routing_change(payload)
        old = recipe['enabled'] if field == 'enabled' else recipe[field]
        describe = f"{recipe['id']}: {self.ROUTING_FIELDS[field]} {old if old is not None else 'nicht gesetzt'} → {value}"
        binding = {'recipe_id': recipe['id'], 'field': field, 'old': old, 'new': value, 'file_sha256': self._file_digest(self._routing_path()), 'describe': describe}
        return self._remember('routing', self._gate_request(f'Routing ändern: {describe}', self.ROUTING_ACTION, f"routing:{recipe['id']}.{field}", binding,
                                  ['wirkt beim nächsten Laden des Modells (ohne Neustart)', 'ändert, welches Modell wie geladen wird'], 'routing_request'))

    def routing_apply(self, payload):
        mission_id = str(payload.get('mission_id') or '').strip()
        if not mission_id: raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            binding = self._spend_approval(m, mission_id, 'routing_request', self.ROUTING_ACTION,
                                           lambda b: f"routing:{b['recipe_id']}.{b['field']}", self._file_digest(self._routing_path()))
            path = self._routing_path()
            old_text = self._read_raw(path)
            backup = self._sicherung(path)
            self._write_raw(path, self._edit_routing_text(old_text, binding['recipe_id'], binding['field'], binding['new'], utcnow()[:10]))
            try: RoutingConfig.load(rt.config_root / 'role_routing.yaml', path)
            except Exception as exc:            # never leave an overlay the runtime would refuse
                self._write_raw(path, old_text); raise ValueError(f'routing_overlay_invalid:{exc}')
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'routing_change', **{k: binding[k] for k in ('recipe_id', 'field', 'old', 'new')}, 'backup': backup.name, 'effective': 'naechstes_laden'}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('ROUTING_OVERLAY_CHANGED', component='uix', mission_id=mission_id, payload={k: m['result'][k] for k in ('recipe_id', 'field', 'old', 'new')})
            rt.reload_role_routing()          # ohne Neustart: die Änderung gilt beim nächsten Laden
            self._routing_boot = self._routing_values()     # damit die Ansicht nicht „Neustart nötig“ zeigt
        return {'status': 'applied', 'recipe_id': binding['recipe_id'], 'field': binding['field'], 'new': binding['new'], 'effective': 'naechstes_laden'}

    # ---- a new model the short way (Captain 2026-10-14): pick the GGUF, see the proposed recipe, approve once, load, test
    PICK_TIMEOUT_S = 600
    BROWSE_LIMIT = 400

    def _models_root(self):
        root = local_paths.load().get('modelle')
        return Path(root) if root and Path(root).is_dir() else None

    def model_pick(self, payload):
        """The file dialog of this PC (Explorer on Windows, Finder on macOS, zenity on Linux when installed); the server runs in the Captain's
        session, so the dialog appears on the desktop. Returns the chosen path, or why there is none; the caller then offers the folder list."""
        root = self._models_root()
        start = str(root) if root else ''
        ps_start = start.replace("'", "''")                      # the folder is quoted into a PowerShell / AppleScript literal: escape its quotes
        as_start = start.replace('\\', '\\\\').replace('"', '\\"')
        try:
            if sys.platform == 'win32':
                script = ("Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.OpenFileDialog; "
                          "$d.Filter = 'GGUF-Modelle (*.gguf)|*.gguf'; $d.Title = 'Modell waehlen (GGUF)'; " + (f"$d.InitialDirectory = '{ps_start}'; " if start else '') +
                          "if ($d.ShowDialog() -eq 'OK') { Write-Output $d.FileName }")
                out = self._run(['powershell', '-NoProfile', '-STA', '-Command', script], capture_output=True, text=True, timeout=self.PICK_TIMEOUT_S)
            elif sys.platform == 'darwin':
                where = f' default location POSIX file "{as_start}"' if start else ''
                out = self._run(['osascript', '-e', f'POSIX path of (choose file with prompt "Modell wählen (GGUF)" of type {{"gguf"}}{where})'],
                                capture_output=True, text=True, timeout=self.PICK_TIMEOUT_S)
            elif shutil.which('zenity'):
                out = self._run(['zenity', '--file-selection', '--title=Modell wählen (GGUF)', '--file-filter=*.gguf'] + ([f'--filename={start}/'] if start else []),
                                capture_output=True, text=True, timeout=self.PICK_TIMEOUT_S)
            else:
                return {'picked': False, 'reason': 'no_dialog', 'root': start or None}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {'picked': False, 'reason': 'dialog_failed:' + type(exc).__name__, 'root': start or None}
        chosen = (out.stdout or '').strip().splitlines()
        if not chosen or not chosen[-1].strip():
            return {'picked': False, 'reason': 'cancelled', 'root': start or None}
        return {'picked': True, 'path': chosen[-1].strip(), 'root': start or None}

    def model_browse(self, payload):
        """Folders and .gguf files under the model folder of this PC (local_paths.yaml: modelle), read-only and confined to it."""
        root = self._models_root()
        if root is None:
            return {'root': None, 'path': '', 'entries': [], 'note': 'Kein Modellordner eingetragen (runtime/config/local_paths.yaml: modelle). Pfad direkt eingeben oder den Dialog nutzen.'}
        sub = payload.get('path') or ''
        if not isinstance(sub, str) or len(sub) > 300 or sub.startswith(('/', '\\')) or ':' in sub: raise ValueError('invalid_path')
        parts = [p for p in sub.replace('\\', '/').split('/') if p not in ('', '.')]
        if '..' in parts: raise ValueError('invalid_path')
        folder = root.joinpath(*parts)
        try:
            if folder.resolve() != root.resolve() and root.resolve() not in folder.resolve().parents: raise ValueError('invalid_path')
            items = sorted(folder.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        except OSError:
            raise ValueError('folder_not_readable')
        entries, truncated = [], False
        for p in items:
            if p.name.startswith('.') or p.name.startswith('_sedra_entfernt'): continue
            if p.is_dir(): entries.append({'name': p.name, 'type': 'dir'})
            elif p.suffix.lower() == '.gguf':
                try: size = round(p.stat().st_size / 2 ** 30, 2)
                except OSError: size = None
                entries.append({'name': p.name, 'type': 'file', 'size_gb': size, 'path': str(p)})
            if len(entries) >= self.BROWSE_LIMIT: truncated = True; break
        return {'root': str(root), 'path': '/'.join(parts), 'entries': entries, 'truncated': truncated}

    def _existing_recipe_ids(self):
        router = self.runtime.role_router
        ids = {r['id'] for r in (router.config.recipes if router is not None else [])}
        ids |= {r['id'] for r in self._routing_recipes()}
        return ids

    def _proposal(self, payload):
        raw = str(payload.get('path') or '').strip().strip('"')
        if not raw or len(raw) > 500: raise ValueError('path_required')
        path = Path(raw)
        if not path.is_absolute(): raise ValueError('absolute_path_required')
        try: info = model_add.gguf_info(path)
        except model_add.GgufError as exc: raise ValueError(str(exc))
        except OSError: raise ValueError('path_not_found')
        roles = payload.get('roles')
        recipe = model_add.propose_recipe(info, path, self._existing_recipe_ids(), roles if isinstance(roles, list) else None)
        rid = payload.get('recipe_id')
        if rid is not None:
            if not isinstance(rid, str) or not re.fullmatch(r'[a-z][a-z0-9_]{1,40}\.[a-z][a-z0-9_]{1,60}', rid): raise ValueError('recipe_id_invalid')
            if rid in self._existing_recipe_ids(): raise ValueError('recipe_id_taken')
            recipe['id'] = rid
        ctx = payload.get('context_recommended')
        if ctx is not None:
            if type(ctx) is not int or ctx not in recipe['profile']['context']['tiers']: raise ValueError('context_must_be_one_of_the_tiers')
            recipe['profile']['context']['recommended'] = ctx
        root = self._models_root()
        in_root = bool(root) and (root.resolve() in path.resolve().parents)
        return info, recipe, in_root

    def model_inspect(self, payload):
        """What the file says about itself and the recipe that would be written; nothing is changed."""
        info, recipe, in_root = self._proposal(payload)
        return {'info': info, 'recipe': recipe, 'yaml': model_add.recipe_yaml(recipe), 'in_models_root': in_root,
                'models_root': str(self._models_root()) if self._models_root() else None, 'overlay': str(self._routing_path()),
                'overlay_exists': self._routing_path().exists()}

    def model_add_request(self, payload):
        """A mission with one gate for exactly this recipe block; the block is written only after the Captain approves it."""
        info, recipe, in_root = self._proposal(payload)
        block = model_add.recipe_yaml(recipe)
        describe = f"Neues Modell {recipe['id']}: {info['name']} ({info.get('quantization') or '?'}, {info['size_gb']} GB, Kontext bis {recipe['profile']['context']['maximum']})"
        binding = {'recipe_id': recipe['id'], 'path': str(Path(payload['path'])), 'block': block, 'block_sha256': hashlib.sha256(block.encode('utf-8')).hexdigest(),
                   'file_sha256': self._file_digest(self._routing_path()), 'describe': describe}
        return self._remember('model_add', self._gate_request(describe, self.ROUTING_ACTION, f"routing:add:{recipe['id']}", binding,
                                  ['schreibt ein Rezept in local_config/role_routing.yaml', 'das Modell kann danach geladen werden'], 'model_add_request'))

    def model_add_apply(self, payload):
        mission_id = str(payload.get('mission_id') or '').strip()
        if not mission_id: raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            binding = self._spend_approval(m, mission_id, 'model_add_request', self.ROUTING_ACTION,
                                           lambda b: f"routing:add:{b['recipe_id']}", self._file_digest(self._routing_path()))
            if binding['recipe_id'] in self._existing_recipe_ids(): raise ValueError('recipe_id_taken')
            path = self._routing_path()
            old_text = self._read_raw(path) if path.exists() else ''
            backup = None
            if path.exists():
                backup = self._sicherung(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            recipe = yaml.safe_load('x:\n' + binding['block'])['x'][0]        # the approved block, parsed back: what is written is what was shown
            new_text = model_add.insert_recipe(old_text, recipe)
            self._write_raw(path, new_text)
            try:
                config = RoutingConfig.load(rt.config_root / 'role_routing.yaml', path)
            except Exception as exc:            # never leave an overlay the runtime would refuse
                self._write_raw(path, old_text) if old_text else path.unlink(missing_ok=True)
                raise ValueError(f'routing_overlay_invalid:{exc}')
            if rt.role_router is not None:
                rt.role_router.config = config        # the recipe is usable now, not only after a restart
            self._routing_boot = self._routing_values()
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'routing_recipe_added', 'recipe_id': binding['recipe_id'], 'path': binding['path'], 'backup': backup.name if backup else None, 'effective': 'now'}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('ROUTING_RECIPE_ADDED', component='uix', mission_id=mission_id, payload={'recipe_id': binding['recipe_id'], 'block_sha256': binding['block_sha256']})
        return {'status': 'applied', 'recipe_id': binding['recipe_id'], 'effective': 'now'}

    TEST_PROMPT = 'Antworte in einem kurzen deutschen Satz: Welches Sprachmodell bist du und wofür eignest du dich? Danach schreibe die Zahlen 1 bis 5 durch Komma getrennt.'

    def model_test(self, payload):
        """One short request to the loaded model of a recipe through the Control Master (audited like every call): answer, seconds, tokens per second."""
        rid = payload.get('recipe_id')
        if not isinstance(rid, str) or not rid: raise ValueError('recipe_id_required')
        rt = self.runtime
        recipe = next((r for r in self.models_view()['recipes'] if r['id'] == rid), None)
        if recipe is None: raise ValueError('unknown_recipe')
        if not recipe['loaded']: raise ValueError('model_not_loaded')
        with self.lock:
            mission = rt.brain.create_mission(f'Modelltest {rid}', None, 'S1')
            started = time.monotonic()
            out = rt.control.execute(mission, {'action': 'model_inference', 'provider': recipe['provider'], 'model': recipe['model'], 'temperature': 0.2, 'max_tokens': 120,
                                               'messages': [{'role': 'user', 'content': self.TEST_PROMPT}]})
            seconds = round(time.monotonic() - started, 2)
        if out.get('status') != 'completed':
            return {'status': out.get('status', 'failed'), 'message': str(out.get('reason_code') or out.get('error') or 'model_call_failed')[:300], 'seconds': seconds}
        result = out['model_result']; usage = result.get('usage') or {}
        completion = usage.get('completion_tokens') or usage.get('completion')
        reply = str(result.get('content') or '').strip()
        return {'status': 'completed', 'recipe_id': rid, 'reply': reply[:600], 'seconds': seconds, 'completion_tokens': completion,
                'tokens_per_s': round(completion / seconds, 1) if completion and seconds else None, 'numbers_ok': all(n in reply for n in ('1', '2', '3', '4', '5')),
                'mission_id': mission['identity']['mission_id']}

    # ---- Einstellungen: Cloud-Modelle mit API-Schlüssel (cloud_settings.py). Speichern ist der Klick des Captains; wirkt nach dem Neustart.
    # Ein Schlüssel verlässt den Server nie: die Antwort sagt nur, ob er per Umgebung, gespeichert oder gar nicht da ist.
    def cloud_view(self):
        rt = self.runtime
        view = cloud_settings.view(rt.project_root, rt.cloud_key_store, os.environ)
        view['restart_needed'] = cloud_settings.signature(rt.project_root, rt.cloud_key_store, os.environ) != rt.cloud_boot_signature
        # Was der laufende Server wirklich hat: nur diese Anbieter können antworten (ohne Neustart nichts Neues).
        live = sorted(aid for aid, a in rt.model_router.adapters.items() if getattr(a, 'route', 'local') == 'cloud')
        view['live'] = live
        for p in view['providers']:
            p['live'] = p['id'] in live
        view['error'] = getattr(rt, 'cloud_providers_error', None)
        view['key_store_available'] = CloudKeyStore.available()
        return view

    CLOUD_URL_ACTION = 'cloud_base_url_change'

    def cloud_save(self, payload):
        """Einstellungen schreiben (Captain-Klick, Audit, atomar). Härtung E2 (30.10.): eine geänderte Anbieter-Adresse (`base_url`) wird
        nicht geschrieben, sondern als Antrag mit Gate vorgelegt – der Schlüssel ginge sonst an einen Host, den niemand freigegeben hat."""
        aenderungen = cloud_settings.base_url_aenderungen(self.runtime.project_root, payload)
        res = cloud_settings.save(self.runtime.project_root, cloud_settings.ohne_base_url(payload) if aenderungen else payload)
        self.runtime.audit.append('CLOUD_SETTINGS_SAVED', component='desk',
                                  payload={'enabled': res['enabled'], 'providers': sorted((payload.get('providers') or {}).keys()), 'sicherung': res.get('sicherung')})
        antraege = []
        for a in aenderungen:
            binding = {'provider': a['provider'], 'old': a['alt'], 'new': a['neu'], 'file_sha256': self._file_digest(cloud_settings.settings_path(self.runtime.project_root)),
                       'describe': f"Cloud-Adresse von {a['provider']} ändern: {a['alt'] or '–'} → {a['neu']}"}
            req = self._gate_request(binding['describe'], self.CLOUD_URL_ACTION, 'cloud:' + a['provider'], binding,
                                     risks=['der API-Schlüssel dieses Anbieters geht danach an diesen Host', 'wirkt nach dem Neustart'], context_key='cloud_url_request')
            antraege.append(self._remember('cloud_url', req)['mission_id'])
        return {'saved': True, 'restart_needed': True, 'antraege': antraege, 'sicherung': res.get('sicherung')}

    def cloud_base_url_apply(self, payload):
        """POST /api/cloud/base-url/apply {mission_id} – nach der Freigabe genau diese eine Adresse schreiben (Einmal-Token, Datei-Hash)."""
        mission_id = str(payload.get('mission_id') or '').strip()
        if not mission_id:
            raise ValueError('mission_id_required')
        rt = self.runtime
        with rt.missions.execution_lock(mission_id):
            m = rt.missions.load(mission_id)
            pfad = cloud_settings.settings_path(rt.project_root)
            binding = self._spend_approval(m, mission_id, 'cloud_url_request', self.CLOUD_URL_ACTION, lambda b: 'cloud:' + b['provider'], self._file_digest(pfad))
            cfg = cloud_settings.load_config(rt.project_root)
            res = cloud_settings.save(rt.project_root, {'enabled': bool(cfg.get('enabled')), 'providers': {binding['provider']: {'base_url': binding['new']}}})
            m['execution'].pop('approval_token', None)
            m['result'] = {'kind': 'cloud_url', 'provider': binding['provider'], 'old': binding['old'], 'new': binding['new'], 'sicherung': res.get('sicherung')}
            m['lifecycle']['status'] = 'closed'
            rt.missions.save(m)
            rt.audit.append('CLOUD_BASE_URL_CHANGED', component='desk', mission_id=mission_id, payload={'provider': binding['provider'], 'old': binding['old'], 'new': binding['new']})
        self.events.publish('decision.answered', {'id': 'request:' + mission_id, 'kind': 'request:cloud_url', 'way': 'freigeben_und_anwenden'})
        return {'status': 'applied', 'restart_needed': True, **m['result']}

    def cloud_models(self, payload):
        """Die Modelle eines Anbieters beim Anbieter abfragen (nur lesen; kein Prompt geht hinaus). Auf Klick, nie automatisch."""
        from .models.cloud_api import provider_models
        pid = payload.get('provider') if isinstance(payload, dict) else None
        cfg = cloud_settings.load_config(self.runtime.project_root)
        if not isinstance(pid, str) or pid not in (cfg.get('providers') or {}) or not cloud_settings.PROVIDER_ID.match(pid):
            raise ValueError('unknown_provider')
        models = provider_models(cfg, pid, os.environ, self.runtime.cloud_key_store, self.runtime.project_root)
        self.runtime.audit.append('CLOUD_MODELS_QUERIED', component='desk', payload={'provider': pid, 'count': len(models)})
        from . import modell_zustand
        out = {'provider': pid, 'models': models, 'zustand': modell_zustand.fuer_anbieter(self.runtime.project_root, pid)}
        if pid == 'langdock':                    # AM5-04: was Langdock anbietet, gegen die Liste des Betreibers – der Rest gilt als „nicht geprüft“
            from .models import langdock
            out['abgleich'] = langdock.abgleich(langdock.modelle_laden(self.runtime.project_root), models)
        return out

    def _labor_provider(self, payload):
        pid = payload.get('provider') if isinstance(payload, dict) else None
        cfg = cloud_settings.load_config(self.runtime.project_root)
        if not isinstance(pid, str) or pid not in (cfg.get('providers') or {}) or not cloud_settings.PROVIDER_ID.match(pid):
            raise ValueError('unknown_provider')
        return cfg, pid

    def labor_connection(self, payload):
        """KI Labor: die Kette vom Schlüssel bis zu einer beantworteten Testnachricht, in Schritten. Auf Klick."""
        from . import labor
        cfg, pid = self._labor_provider(payload)
        res = labor.connection_test(cfg, pid, os.environ, self.runtime.cloud_key_store, audit=self.runtime.audit)
        self.runtime.audit.append('LABOR_CONNECTION_TEST', component='desk', payload={'provider': pid, 'ok': res['ok']})
        return res

    def chat_cloud(self, payload):
        """Das Gespräch mit einem Cloud-Modell, auf Wahl im Gespräch. Geht durch den Inhaltsschutz; nur wenn eingeschaltet.
        Der Text selbst kommt nie ins Audit, nur Anbieter, Modell und Ergebnis."""
        from . import labor
        cfg, pid = self._labor_provider(payload)
        text = str((payload or {}).get('text') or '').strip()
        if not text or len(text) > 4000: raise ValueError('text_invalid')
        history = [h for h in ((payload or {}).get('history') or [])[-10:]
                   if isinstance(h, dict) and h.get('role') in ('user', 'assistant') and isinstance(h.get('content'), str)]
        messages = history + [{'role': 'user', 'content': text}]
        from . import modell_zustand
        modell = str((payload or {}).get('model') or '')
        t0 = time.monotonic()
        try:
            res = labor.cloud_chat(cfg, pid, modell, messages, os.environ, self.runtime.cloud_key_store, audit=self.runtime.audit)
        except Exception:
            # ein Anbieterfehler ist ein Befund über das Modell: rot. Eine Sperre des Inhaltsschutzes ist keiner (siehe unten).
            modell_zustand.merken(self.runtime.project_root, pid, modell, False, (time.monotonic() - t0) * 1000)
            raise
        if res.get('status') == 'completed':
            modell_zustand.merken(self.runtime.project_root, pid, modell, True, (time.monotonic() - t0) * 1000)
        self.runtime.audit.append('CLOUD_CHAT', component='desk', payload={'provider': pid, 'model': res.get('model'), 'status': res.get('status')})
        return res

    def chat_kombi(self, payload):
        """Lokal + KI in einem Fenster: das lokale Modell erstellt den ersten Entwurf (wie im normalen Gespräch), die Cloud prüft
        und verbessert ihn. Beide Schritte gehen durch den Inhaltsschutz. Sperrt der Inhaltsschutz den Cloud-Schritt, bleibt der
        lokale Entwurf, und die Antwort sagt warum. Das Audit enthält nur Anbieter, Modell und Ausgang, nie den Text."""
        from .core.content_guard import ContentGuardStop
        p = payload or {}
        text = str(p.get('text') or '').strip()
        if not text or len(text) > 4000: raise ValueError('text_invalid')
        provider, model = str(p.get('provider') or ''), str(p.get('model') or '')
        if not provider or not model: raise ValueError('cloud_model_required')
        history = (p.get('history') or [])[-8:]
        local = self.chat_reply({'text': text, 'history': history, 'mission_id': p.get('mission_id') or ''})
        if local.get('status') != 'completed':
            return {'status': 'no_local', 'local': None, 'cloud': None, 'reason': local.get('message') or local.get('status')}
        draft = str(local.get('reply') or '')[:3000]
        prompt = ('Aufgabe des Nutzers:\n' + text + '\n\nErster Entwurf des lokalen Modells:\n' + draft +
                  '\n\nPrüfe den Entwurf, verbessere ihn und nenne offene Punkte ausdrücklich als offen.')
        try:
            cloud = self.chat_cloud({'text': prompt, 'history': history, 'provider': provider, 'model': model})
        except ContentGuardStop as exc:
            self.runtime.audit.append('KOMBI_CLOUD_GESPERRT', component='uix', payload={'provider': provider, 'grund': str(exc)[:80]})
            return {'status': 'cloud_gesperrt', 'local': draft, 'cloud': None, 'reason': 'Der Inhaltsschutz hat den Cloud-Schritt gesperrt; der lokale Entwurf bleibt.'}
        except ValueError as exc:
            return {'status': 'cloud_fehler', 'local': draft, 'cloud': None, 'reason': str(exc)[:160]}
        if cloud.get('status') != 'completed':
            # Der Inhaltsschutz sperrt meist als Ergebnis, nicht als Ausnahme (labor.cloud_chat): dann bleibt der lokale Entwurf
            status = 'cloud_gesperrt' if cloud.get('status') == 'blocked' else 'cloud_fehler'
            self.runtime.audit.append('KOMBI_CLOUD_' + status.upper(), component='uix', payload={'provider': provider, 'grund': ','.join(cloud.get('reasons') or [])[:80]})
            reason = ('Der Inhaltsschutz hat den Cloud-Schritt gesperrt; der lokale Entwurf bleibt.' if status == 'cloud_gesperrt'
                      else 'Der Cloud-Schritt ist nicht gelaufen; der lokale Entwurf bleibt.')
            return {'status': status, 'local': draft, 'cloud': None, 'reason': reason, 'reasons': list(cloud.get('reasons') or [])}
        self.runtime.audit.append('KOMBI_CHAT', component='uix', payload={'provider': provider, 'model': model, 'status': cloud.get('status')})
        return {'status': 'completed', 'local': draft, 'cloud': cloud.get('reply'), 'model': model, 'provider': provider,
                'local_model': local.get('model')}

    # ---- Gedächtnis der Oberfläche (SPEC_DOCK_OHNE_NEUAUFBAU_v1 §9.2, §10) ------------------------------------------------
    # Nichts davon kommt ins Audit außer Zahlen; Inhalte bleiben im Speicher dieses Prozesses.

    def arbeitsstand_view(self):
        """GET /api/arbeitsstand – die offenen Objekte und welches vorn liegt; eine neue Shell übernimmt sie (§10.4)."""
        return self.gedaechtnis.arbeitsstand()

    def arbeitsstand_melden(self, payload, shell=None):
        """POST /api/arbeitsstand {offen, vorn, geschlossen} – eine Shell meldet, was sie offen hat (§10.2)."""
        p = payload if isinstance(payload, dict) else {}
        return self.gedaechtnis.melden(p.get('offen') or [], p.get('vorn'), p.get('geschlossen') or [], shell)

    def gedaechtnis_leeren(self, payload=None):
        """POST /api/arbeitsstand/leeren – „Gedächtnis leeren“ im Umschalter: Arbeitsstand, Ablage und Gesprächsverlauf (§10.5)."""
        zahlen = self.gedaechtnis.leeren()
        self.runtime.audit.append('GEDAECHTNIS_GELEERT', component='uix', payload=zahlen)
        return dict(zahlen, status='geleert')

    def ablage_lesen(self, werkzeug, payload):
        """POST /api/ablage/lesen {objekt} – nur die Einträge des rufenden Werkzeugs (Kopf X-SEDRA-Tool, §10.3)."""
        if not werkzeug: raise ValueError('ablage_nur_fuer_werkzeuge')
        return self.gedaechtnis.ablage_lesen(werkzeug, str((payload or {}).get('objekt') or ''))

    def ablage_schreiben(self, werkzeug, payload):
        """POST /api/ablage/schreiben {objekt, werte} – ersetzt die Werte des rufenden Werkzeugs an diesem Objekt (§10.3)."""
        if not werkzeug: raise ValueError('ablage_nur_fuer_werkzeuge')
        p = payload or {}
        grenze = self.gateway.ablage_grenze(werkzeug)
        if grenze is not None:                                       # AM3: eine App mit `rechte` darf höchstens so viel ablegen, wie ihr gewährt ist (höchstens 1 MB)
            try:
                neu = len(json.dumps(p.get('werte') or {}, ensure_ascii=False).encode('utf-8'))
            except (TypeError, ValueError):
                raise ValueError('ablage_ungueltig')
            if self.gedaechtnis.ablage_summe(werkzeug, str(p.get('objekt') or '')) + neu > grenze:
                raise ValueError('ablage_zu_gross')
        return self.gedaechtnis.ablage_schreiben(werkzeug, str(p.get('objekt') or ''), p.get('werte'))

    def chat_verlauf(self):
        """GET /api/chat/verlauf – was der Captain im Gespräch gefragt und gesehen hat (§9.2)."""
        return self.gedaechtnis.verlauf()

    def chat_verlauf_leeren(self, payload=None):
        n = self.gedaechtnis.verlauf_leeren()
        self.runtime.audit.append('CHAT_VERLAUF_GELEERT', component='uix', payload={'eintraege': n})
        return {'status': 'geleert', 'eintraege': n}

    def _verlauf(self, art, payload, out):
        """Hält fest, was über eine Route des Gesprächs ging – nur über die Route, damit interne Aufrufe (Planungstisch, Kombi)
        nichts doppelt schreiben. Bei der Cloud steht die Antwort nach dem Inhaltsschutz da: das, was der Captain gesehen hat."""
        try:
            p = payload if isinstance(payload, dict) else {}
            text = str(p.get('text') or '').strip()
            o = out if isinstance(out, dict) else {}
            if not text:
                return out
            if art == 'reply' and o.get('status') == 'completed':
                # eine Antwort mit Personenbezug aus dem Wissen bleibt lokal: nach dem Neuladen geht sie in keinen Cloud-Weg (§4.6)
                lokal = 'ja' if (o.get('wissen') or {}).get('personenbezug') else ''
                self.gedaechtnis.verlauf_merken('user', text, nur_lokal=lokal)
                self.gedaechtnis.verlauf_merken('assistant', o.get('reply') or '', o.get('model'), nur_lokal=lokal)
            elif art == 'cloud' and o.get('status') == 'completed':
                self.gedaechtnis.verlauf_merken('user', text)
                self.gedaechtnis.verlauf_merken('assistant', o.get('reply') or '', o.get('model'))
            elif art == 'kombi' and o.get('local'):
                self.gedaechtnis.verlauf_merken('user', text)
                self.gedaechtnis.verlauf_merken('assistant', o.get('cloud') or o.get('local') or '', o.get('model') or o.get('local_model'),
                                                 entwurf=o.get('local') if o.get('cloud') else '', hinweis=o.get('reason') or '')
        except ValueError:
            pass                      # der Verlauf darf eine Antwort nie verhindern
        return out

    def vorarbeiter(self, payload):
        """Vorarbeiter-Aktion aus dem Entwurfsfenster: feste Liste, für Cloud- und lokale Modelle gleich."""
        from . import vorarbeiter
        p = payload if isinstance(payload, dict) else {}
        return vorarbeiter.aktion(self.runtime.project_root, str(p.get('aktion') or ''), p.get('args'), audit=self.runtime.audit)

    def entwurf_save(self, payload):
        from . import entwurf
        p = payload if isinstance(payload, dict) else {}
        name = str(p.get('name') or '') or entwurf.new_name(str(p.get('ext') or 'html'))
        return entwurf.save(self.runtime.project_root, name, p.get('content'))

    def entwurf_read(self, payload):
        from . import entwurf
        return entwurf.read(self.runtime.project_root, str((payload or {}).get('name') or ''))

    def entwurf_list(self, payload=None):
        from . import entwurf
        return {'entwuerfe': entwurf.listing(self.runtime.project_root)}

    def labor_model_test(self, payload):
        """KI Labor: jedes Modell des Anbieters einmal ansprechen. Kostet Anbieter-Tokens; deshalb nur auf Klick."""
        from . import labor
        cfg, pid = self._labor_provider(payload)
        res = labor.model_test(cfg, pid, os.environ, self.runtime.cloud_key_store, audit=self.runtime.audit)
        from . import modell_zustand
        for r in res.get('results') or []:
            # der Test ist ein Befund über jedes Modell: die Auswahl zeigt danach den Stand. Sperren des Inhaltsschutzes zählen nicht.
            if str(r.get('detail') or '').startswith('Inhaltsschutz'): continue
            modell_zustand.merken(self.runtime.project_root, pid, r.get('model') or '', bool(r.get('ok')), r.get('ms') or 0)
        self.runtime.audit.append('LABOR_MODEL_TEST', component='desk', payload={'provider': pid, 'passed': res.get('passed'), 'total': res.get('total')})
        return res

    def cloud_module_model(self, payload):
        """Welches Modell ein Modul nutzt (KI Labor). Provider None löscht die Zuordnung. Wirkt sofort für neue Aufrufe."""
        p = payload if isinstance(payload, dict) else {}
        models = cloud_settings.set_module_model(self.runtime.project_root, str(p.get('module') or ''),
                                                 p.get('provider') or None, p.get('model'))
        self.runtime.audit.append('CLOUD_MODULE_MODEL_SET', component='desk', payload={'module': p.get('module'), 'provider': p.get('provider') or None})
        return {'module_models': models}

    def cloud_key(self, payload):
        pid = payload.get('provider') if isinstance(payload, dict) else None
        known = (cloud_settings.load_config(self.runtime.project_root).get('providers') or {})
        if not isinstance(pid, str) or pid not in known or not cloud_settings.PROVIDER_ID.match(pid): raise ValueError('unknown_provider')
        store = self.runtime.cloud_key_store
        if payload.get('clear'):
            store.delete(pid); action = 'deleted'
        else:
            store.set(pid, cloud_settings.check_key_value(payload.get('value')))
            action = 'stored'
        self.runtime.audit.append('CLOUD_KEY_CHANGED', component='desk', payload={'provider': pid, 'action': action})     # ohne Wert
        return {'provider': pid, 'key': 'gespeichert' if store.has(pid) else 'fehlt', 'restart_needed': True}

    # ---- shared by the gated file changes (switches, routing)
    @staticmethod
    def _file_digest(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest() if Path(path).exists() else None

    def _gate_request(self, title, action, target, binding, risks, context_key):
        """A mission that carries one gate for exactly this change; nothing is written until the Captain approves it."""
        with self.lock:
            m = self.runtime.brain.create_mission(title, None, 'S1')
            gate = self.runtime.guard.create_gate(m['identity']['mission_id'], action, target, risks=risks, rollback_available=True, request_binding=binding)
            m['human_gates']['pending'].append(gate)
            m['context'][context_key] = binding
            self.runtime.missions.save(m)
        return {'mission_id': m['identity']['mission_id'], 'gate': gate, 'binding': binding}

    def _spend_approval(self, m, mission_id, context_key, action, target_of, current_digest):
        """The bound request of a mission, once its single-use approval checks out and the file is still the one the Captain saw."""
        binding = (m.get('context') or {}).get(context_key)
        token = (m.get('execution') or {}).get('approval_token')
        if not binding: raise ValueError('not_a_matching_request')
        if not token: raise ValueError('captain_approval_required')
        if binding['file_sha256'] != current_digest: raise ValueError('file_changed_repeat_request')
        if not self.runtime.guard.authorize(token, mission_id=mission_id, action=action, target=target_of(binding), request_binding=binding)['authorized']:
            raise ValueError('captain_approval_invalid')
        return binding

    # ---- project files (read-only view through the filesystem tool: confined to the project root, guarded, audited)
    HIDDEN_NAMES = frozenset({'__pycache__', '.git', 'node_modules', '.venv', '.mypy_cache', '.pytest_cache'})
    FILE_PREVIEW_BYTES = 100_000
    CODER_DATEI_BYTES = 2_000_000          # Coder (Entscheidung des Captains 17.11.): Dateien bis 2 MB öffnen und als Antrag speichern

    def _project_path(self, payload):
        project = self.projects.get(payload.get('project_id'))
        sub = payload.get('path') or ''
        if not isinstance(sub, str) or len(sub) > 300 or sub.startswith(('/', '\\')) or ':' in sub: raise ValueError('invalid_path')
        parts = [p for p in sub.replace('\\', '/').split('/') if p not in ('', '.')]
        if '..' in parts: raise ValueError('invalid_path')
        return '/'.join([project['workspace_path'], *parts]), parts

    def project_files(self, payload):
        from .tools.base import ToolError
        rel, parts = self._project_path(payload)
        try:
            out = self.runtime.filesystem_tool.execute('M-UIX-VIEW', 'list_dir', {'path': rel, 'bounded': True, 'limit': 300})
        except ToolError as exc:
            raise ValueError(str(exc))
        if out.get('status') != 'completed': raise ValueError('access_blocked')
        entries = [{'name': e['name'], 'type': e['type'], 'size': e['size']} for e in out['entries']
                   if e['name'] not in self.HIDDEN_NAMES and e['type'] in ('dir', 'file')]
        entries.sort(key=lambda e: (e['type'] != 'dir', e['name'].lower()))
        return {'path': '/'.join(parts), 'entries': entries, 'truncated': bool(out.get('truncated'))}

    def project_file(self, payload):
        from .tools.base import ToolError
        rel, parts = self._project_path(payload)
        if not parts: raise ValueError('invalid_path')
        try:
            out = self.runtime.filesystem_tool.execute('M-UIX-VIEW', 'read_text', {'path': rel, 'max_bytes': int(payload.get('grenze') or self.FILE_PREVIEW_BYTES)})
        except ToolError as exc:
            if str(exc) == 'file_not_decodable': return {'path': '/'.join(parts), 'binary': True}
            if str(exc) == 'file_too_large': return {'path': '/'.join(parts), 'too_large': True}
            raise ValueError(str(exc))
        if out.get('status') != 'completed': raise ValueError('access_blocked')
        return {'path': '/'.join(parts), 'content': out['content'], 'bytes': out['bytes']}

    def new_project(self, payload):
        with self.lock: return self.projects.create(payload.get('name'))

    def candidate_operation(self, payload):
        from .selfdev.candidate_tests import run_candidate_tests, verify_candidate_tests
        from .selfdev.candidate_acceptance import command
        op=payload['operation'];mid=payload['mission_id']
        if op=='test':return run_candidate_tests(self.runtime,mid)
        if op=='test-verify':return verify_candidate_tests(self.runtime,mid)
        if op not in {'accept-preview','accept','rollback-preview','rollback'}:raise ValueError('unsupported_candidate_operation')
        return command(self.runtime,mid,op,payload.get('plan'))

    def generate_candidate(self, payload):
        from .selfdev.code_generation import generate
        project=self.projects.get(payload['project_id'])
        with self.lock:
            m=self.runtime.brain.create_mission('Ändere Code als Kandidat: '+str(payload['intent']),inputs=None)
            m['context']['refs']=[{'project_id':project['project_id'],'workspace_path':project['workspace_path']}];self.runtime.missions.save(m)
            # Bound selection is processed by Control Master; model has no tool dispatch.
            out=generate(self.runtime,m,project,payload.get('files'))
        return dict(out,mission_id=m['identity']['mission_id'])

    def audit_view(self):
        """Read-only: chain state plus the newest events without their payloads."""
        audit = self.runtime.audit
        lines = audit.path.read_text(encoding='utf-8').splitlines()[-40:] if audit.path.exists() else []
        events = [json.loads(l) for l in lines if l.strip()]
        return {'chain_ok': audit.verify_chain(),
                'events': [{'event_id': e.get('event_id'), 'timestamp': e.get('timestamp'), 'event_type': e.get('event_type'),
                            'component': (e.get('source') or {}).get('component'), 'mission_id': (e.get('source') or {}).get('mission_id')}
                           for e in events]}

    # ---- models and routing profile (read, load, unload, switch profile)
    LEASE_OWNER = 'sedra-uix'

    def models_view(self):
        rt = self.runtime
        router = rt.role_router
        managed = rt.llama_server.status() if getattr(rt, 'llama_server', None) else None
        loaded_key = (managed or {}).get('model') if (managed or {}).get('running') else None
        recipes = []
        for r in (router.config.recipes if router is not None else []):
            ctx = (r.get('profile') or {}).get('context') or {}
            recipes.append({'id': r['id'], 'model': r['model'], 'roles': r['roles'], 'provider': r['provider'], 'enabled': r['enabled'],
                            'location': r['location'], 'size_gb': r.get('model_size_gb'), 'min_vram_gb': r.get('min_vram_gb'),
                            'context_recommended': ctx.get('recommended'), 'context_maximum': ctx.get('maximum'),
                            'loaded': bool(loaded_key and r['provider'] == 'llama-cpp-server' and r['model'] == loaded_key)})
        holder = self.lab.holder()
        profiles = rt.routing_profiles.view() if rt.routing_profiles else None
        return {'recipes': recipes, 'zuletzt': self._last_recipe(),
                'server': managed,
                'lease': ({'owner': holder['owner'], 'purpose': holder['purpose'], 'stale': holder['stale'], 'mine': self._lease_is_mine(holder)}
                          if holder else None),
                'profiles': ({'active': profiles['active'], 'items': {n: {'description': p.get('description', ''), **{k: (v.get('prefer') or []) for k, v in p.items() if isinstance(v, dict)}}
                                                                       for n, p in profiles['profiles'].items()}} if profiles else None),
                'loader_enabled': bool(getattr(rt, 'model_loader', None) and rt.model_loader.enabled),
                'open_requests': self._open_requests()}

    # ---- Standardtest (models/standard_test.py): stability, token speed, read/write speed and coder power of the loaded model.
    # Only one test at a time; it reloads the model with other contexts; the result is a recommendation (see standard_test_apply in the UI).
    def standard_test_status(self):
        return dict(self.__dict__.get('std_test') or {'state': 'bereit'})

    def standard_test_start(self, payload):
        from .models import standard_test as stest
        duration, criteria = payload.get('duration'), payload.get('criteria')
        if not isinstance(criteria, list): raise ValueError('criteria_required')
        with self.lock:
            if (self.__dict__.get('std_test') or {}).get('state') == 'läuft': raise ValueError('standard_test_running')
            server = getattr(self.runtime, 'llama_server', None)
            loaded = server.loaded_models() if server is not None else []
            if not loaded: raise ValueError('no_model_loaded')
            key = loaded[0].get('modelKey')
            recipe = next((r for r in self._routing_recipes() if r.get('model') == key and r.get('provider') == 'llama-cpp-server'), None)
            if recipe is None: raise ValueError('recipe_for_model_missing')
            ctx = (recipe.get('profile') or {}).get('context') or {}
            test_plan = stest.plan(duration, criteria, ctx.get('tiers') or [], ctx.get('recommended'))
            self.std_test = {'state': 'läuft', 'duration': duration, 'recipe_id': recipe['id'], 'model': key, 'progress': [], 'plan': test_plan}
        threading.Thread(target=self._standard_test_worker, args=(key, recipe['id'], test_plan), daemon=True).start()
        return self.standard_test_status()

    def _standard_test_worker(self, key, recipe_id, test_plan):
        from .models import standard_test as stest
        server = self.runtime.llama_server
        adapter = self.runtime.model_router.adapters['llama-cpp-server']
        def post(path, body): return adapter._request('POST', path, body)
        def reload(ctx):
            try:
                server.unload_model(all_models=True)
                server.load_model(key, context_length=ctx)
                return bool(server.loaded_models())
            except Exception: return False
        def progress(p): self.std_test['progress'].append(p)
        try:
            out = stest.run(test_plan, post, reload, on_progress=progress)
            out.update(recipe_id=recipe_id, model=key, finished_at=utcnow())
            folder = self.runtime.project_root / 'runtime_data' / 'standard_tests'
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{recipe_id}-{int(time.time())}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
            self.runtime.audit.append('UIX_STANDARD_TEST', component='uix', payload={'recipe_id': recipe_id, 'duration': test_plan['duration'], 'recommendation': out['recommendation']})
            self.std_test.update(state='fertig', result=out)
        except Exception as exc:
            self.std_test.update(state='fehler', error=type(exc).__name__)

    # ---- read-only views for the chat tools (chat_tools.py): projects, cards (missions), the audit log and the docs of this package
    DOCS_DIR = Path(__file__).resolve().parents[3] / 'docs'

    def chat_projects(self):
        return [{'name': p.get('display_name'), 'id': p.get('project_id')} for p in self.projects.list()][:50]

    def chat_missions(self, limit):
        return [_compact_mission(m) for m in self.runtime.missions.list()[:limit]]

    def chat_audit(self, limit, such=None):
        """Die letzten Ereignisse mit kurzem Auszug des Inhalts (Grund, Rezept, Zahlen). `such`: nur Ereignisse, deren Typ oder Inhalt den Text enthält (z. B. FAILED, qwen) –
        ohne Filter versinkt eine Meldung von vor einer Stunde unter hunderten Modellaufrufen, ohne Inhalt bleibt ihr Grund unsichtbar (Testgespräch 04.11.2026)."""
        lines = Path(self.runtime.audit.path).read_text(encoding='utf-8', errors='replace').splitlines()
        # Wörter des Filters: jedes muss vorkommen, ohne Gross/Klein und ohne Trennzeichen („qwen 3.5 9b mtp“ findet qwen3.5-9b-mtp)
        worte = [w for w in (re.sub(r'[^a-z0-9]', '', x) for x in str(such or '').lower().split()) if w]
        out = []
        for line in reversed(lines[-20000:] if worte else lines[-limit:]):
            try: e = json.loads(line)
            except ValueError: continue
            inhalt = json.dumps(e.get('payload') or {}, ensure_ascii=False)
            if worte:
                heu = re.sub(r'[^a-z0-9]', '', (str(e.get('event_type') or '') + inhalt).lower())
                if not all(w in heu for w in worte): continue
            out.append({'time': e.get('timestamp'), 'event': e.get('event_type'), 'component': (e.get('source') or {}).get('component'),
                        'inhalt': inhalt if len(inhalt) <= 240 else inhalt[:239] + '…'})
            if len(out) >= limit: break
        if worte and not out:
            return [{'hinweis': f'Kein Ereignis passt zu „{such}“ (alle Wörter müssen vorkommen). Kürzer filtern, z. B. FAILED, DENIED oder ein Modellname, oder ohne Filter die letzten ansehen.'}]
        return list(reversed(out))

    def chat_docs(self):
        return sorted(p.name for p in self.DOCS_DIR.glob('*.md'))

    def chat_doc(self, name):
        if not isinstance(name, str) or '/' in name or '\\' in name or not name.endswith('.md'): raise ValueError('doc_name_invalid')
        path = self.DOCS_DIR / name
        if not path.is_file(): raise ValueError('doc_not_found')
        return path.read_text(encoding='utf-8', errors='replace')[:6000]

    def _start_lease_beat(self):
        stop = threading.Event()
        self._beat_stop = stop
        token = self.gpu_token

        def beat():
            while not stop.wait(30):
                if not self.lab.heartbeat(token):        # taken over: stop pretending we own the GPU
                    self.gpu_token = None
                    return
                server = getattr(self.runtime, 'llama_server', None)
                if server is not None and not server.loaded_models():    # the server ended on its own: give the GPU back
                    with self.model_lock:
                        self._release_gpu()
                    return
        threading.Thread(target=beat, daemon=True).start()

    def _scheduler(self):
        """The model scheduler when it is on (Spec 2, D2.6): then the workshop goes through it and holds no lease of its own. None: as before (D2.1)."""
        sched = getattr(self.runtime, 'model_scheduler', None)
        return sched if sched is not None and sched.enabled else None

    def _lease_is_mine(self, holder):
        sched = self._scheduler()
        if sched is not None: return holder['owner'] == sched.owner
        return self.gpu_token is not None and holder['owner'] == self.LEASE_OWNER

    def _release_gpu(self):
        if self._beat_stop is not None:
            self._beat_stop.set(); self._beat_stop = None
        if self.gpu_token is not None:
            self.lab.release(self.gpu_token); self.gpu_token = None

    def _last_file(self):
        return Path(self.runtime.project_root) / 'local_config' / 'zuletzt_geladen.json'

    def _last_recipe(self):
        # das zuletzt erfolgreich geladene Rezept; fehlt die Datei oder ist sie kaputt, gibt es keine Vorgabe
        try: return str(json.loads(self._last_file().read_text(encoding='utf-8')).get('recipe_id') or '')
        except Exception: return ''

    def _last_kontext(self, recipe_id):
        # die Fensterwahl, mit der dieses Rezept zuletzt geladen wurde; ohne Wahl 'auto' (das groesste Fenster, das passt)
        try:
            d = json.loads(self._last_file().read_text(encoding='utf-8'))
            k = d.get('kontext')
            return k if d.get('recipe_id') == recipe_id and (k == 'auto' or type(k) is int) else 'auto'
        except Exception: return 'auto'

    def _remember_recipe(self, recipe_id, kontext=None):
        try:
            path = self._last_file(); path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({'recipe_id': recipe_id, 'kontext': kontext}, ensure_ascii=False), encoding='utf-8')
        except Exception: pass                                  # die Merkhilfe darf das Laden nicht verhindern

    def _log_load_failure(self, recipe_id, resolution, exc):
        # Ein Fehlschlag mit allem, was man zur Ursache braucht: Rezept, geprüfter Pfad, ob die Datei da ist, Ausnahme
        try:
            # 2026-10-16: the server profile is in load_profile; 'profile' is the routing profile's NAME, so this lookup always logged gguf ''
            server = ((resolution or {}).get('load_profile') or {}).get('server') or {}
            gguf = str(server.get('gguf') or '')
            self.runtime.audit.append('MODEL_LOAD_FAILED', component='uix', payload={
                'recipe_id': recipe_id, 'gguf': gguf, 'gguf_exists': bool(gguf) and Path(gguf).is_file(),
                'provider': (resolution or {}).get('provider_ref'), 'exception': type(exc).__name__, 'detail': str(exc)[:300]})
        except Exception:
            pass                                                    # das Protokoll darf das Laden nicht zusätzlich brechen

    @staticmethod
    def _ablehnung(exc):
        """Der Grund einer abgelehnten Auflösung als Anhang „:Satz“ – bei dynamischen Rezepten mit den Zahlen (SPEC_DYNAMISCHE_REZEPTE_v1 DR-04)."""
        gruende = (getattr(exc, 'detail', None) or {}).get('considered') or []
        grund = gruende[0].get('reason') if gruende and isinstance(gruende[0], dict) else None
        return f':{grund}' if grund else ''

    def _speicher_jetzt(self):
        sched = getattr(self.runtime, 'resource_scheduler', None)
        try: return sched.stand(fresh=True, nur_messung=True) if sched is not None and sched.enabled else None
        except Exception: return None

    def _messwert_merken(self, recipe_id, out, vorher, nachher):
        """DR-07: was die gewählte Einstellung wirklich an VRAM und RAM gekostet hat (Unterschied des freien Speichers vor und nach dem Laden), nur unter runtime_data."""
        wahl, messwerte = (out or {}).get('auswahl'), getattr(self.runtime, 'messwerte', None)
        if not wahl or messwerte is None or not vorher or not nachher or (out or {}).get('action') not in ('loaded', 'reloaded'): return
        try:
            if messwerte.merken(recipe_id, wahl['lagen'], wahl['kontext'], vorher['frei_vram_gb'] - nachher['frei_vram_gb'], vorher['frei_ram_gb'] - nachher['frei_ram_gb']):
                self.runtime.audit.append('MODEL_LOAD_MEASURED', component='uix', payload={'recipe_id': recipe_id, 'lagen': wahl['lagen'], 'kontext': wahl['kontext'],
                                          'vram_gb': round(vorher['frei_vram_gb'] - nachher['frei_vram_gb'], 3), 'ram_gb': round(vorher['frei_ram_gb'] - nachher['frei_ram_gb'], 3)})
        except Exception: pass

    def load_model(self, payload):
        recipe_id = payload.get('recipe_id') or self._last_recipe()          # ohne Auswahl: das zuletzt geladene Modell
        if not isinstance(recipe_id, str) or not recipe_id: raise ValueError('recipe_id_required')
        kontext = payload['kontext'] if 'kontext' in payload else self._last_kontext(recipe_id)      # 'auto': das groesste Fenster, das passt (Standard) | Zahl: genau diese Stufe | None: das kleinste, das reicht
        if kontext is not None and kontext != 'auto' and (type(kontext) is not int or not 256 <= kontext <= 1_048_576): raise ValueError('kontext_invalid')
        rt = self.runtime
        if rt.role_router is None or getattr(rt, 'model_loader', None) is None or not rt.model_loader.enabled: raise ValueError('model_loader_unavailable')
        from .models.role_routing import ResolutionError
        sched = self._scheduler()
        if sched is not None: return self._load_via_scheduler(sched, recipe_id, kontext)
        with self.model_lock:
            try: resolution = rt.role_router.resolve_recipe(recipe_id, kontext=kontext)
            except ResolutionError as exc:
                # A switch: the model this UIX loaded still holds the VRAM the new one needs. Free it and check again; if the new model
                # is still not usable, the old one stays unloaded (the caller is told).
                server = getattr(rt, 'llama_server', None)
                if 'hardware_pressure' in str(exc) and self.gpu_token is not None and server is not None and server.loaded_models():
                    server.unload_model(all_models=True); time.sleep(2)
                    try: resolution = rt.role_router.resolve_recipe(recipe_id, kontext=kontext)
                    except ResolutionError as again: raise ValueError(f'recipe_not_usable:{again}{self._ablehnung(again)}')
                else: raise ValueError(f'recipe_not_usable:{exc}{self._ablehnung(exc)}')
            took_lease = self.gpu_token is None
            if took_lease:
                token = self.lab.try_acquire(self.LEASE_OWNER, f'Modell {recipe_id} (UIX)', ttl_s=600)
                if token is None:
                    h = self.lab.holder() or {}
                    raise ValueError(f"gpu_lease_busy:{h.get('owner')}:{h.get('purpose')}")
                self.gpu_token = token; self._start_lease_beat()
            try:
                server = getattr(rt, 'llama_server', None)
                if server is not None and server.loaded_models() and resolution['provider_ref'] == 'llama-cpp-server':
                    server.unload_model(all_models=True)          # one model on the GPU at a time
                vorher = self._speicher_jetzt()
                out = rt.model_loader.ensure(resolution)
                self._messwert_merken(recipe_id, out, vorher, self._speicher_jetzt())
            except LoadError as exc:
                self._log_load_failure(recipe_id, resolution, exc)
                self._release_gpu() if not (getattr(rt, 'llama_server', None) and rt.llama_server.loaded_models()) else None
                raise ValueError(str(exc))
            except Exception as exc:
                self._log_load_failure(recipe_id, resolution, exc)
                self._release_gpu()
                raise
            self._remember_recipe(recipe_id, kontext)
        return dict(out, recipe_id=recipe_id, **self._fenster_angepasst(resolution))

    def _load_via_scheduler(self, sched, recipe_id, kontext=None):
        """Werkstatt `model laden` with the scheduler on (D2.6): `ensure_server`, no lease and no beat of this process (SCH-11)."""
        from .jobs.model_scheduler import SchedulerError
        from .models.role_routing import ResolutionError
        rt = self.runtime
        with self.model_lock:
            view = sched.view()
            running = view.get('modell')
            if running and running != recipe_id and (view.get('server') or {}).get('state') == 'bereit':      # in drain/exklusiv/gesperrt `ensure_server` says no
                # A switch: the Captain asked for another model, so the running one goes first (not while runs are active).
                stopped = sched.stop_server(owner='werkstatt')
                if stopped['status'] == 'leases_active': raise ValueError('leases_active:' + ','.join(stopped['active']))
                time.sleep(2)
            # Dasselbe Modell mit anderem Kontextfenster: die alte Instanz haelt den Speicher (Router oder Scheduler) und muss weg, bevor die Pruefung und das Laden gelten.
            modell = next((r.get('model') for r in getattr(getattr(rt.role_router, 'config', None), 'recipes', None) or [] if r['id'] == recipe_id), None)
            def eigene_instanz():
                server = getattr(rt, 'llama_server', None)
                try: geladen = server.loaded_models() if server is not None and modell else []
                except Exception: geladen = []
                return [i for i in geladen if modell in (i.get('modelKey'), i.get('identifier')) or str(modell).rsplit('/', 1)[-1] in (i.get('modelKey'), i.get('identifier'))]

            def anhalten():
                if (sched.view().get('server') or {}).get('state') == 'bereit':
                    stopped = sched.stop_server(owner='werkstatt')
                    if stopped['status'] == 'leases_active': raise ValueError('leases_active:' + ','.join(stopped['active']))
                else: rt.llama_server.unload_model(all_models=True)
                time.sleep(2)
            try: resolution = rt.role_router.resolve_recipe(recipe_id, kontext=kontext)
            except ResolutionError as exc:
                if not ('hardware_pressure' in str(exc) and eigene_instanz()): raise ValueError(f'recipe_not_usable:{exc}')
                anhalten()
                try: resolution = rt.role_router.resolve_recipe(recipe_id, kontext=kontext)
                except ResolutionError as again: raise ValueError(f'recipe_not_usable:{again}')
            inst = eigene_instanz()
            if inst and (inst[0].get('contextLength') != resolution.get('context_window')):
                anhalten()
                try: resolution = rt.role_router.resolve_recipe(recipe_id, kontext=kontext)
                except ResolutionError as exc: raise ValueError(f'recipe_not_usable:{exc}')
            vorher = self._speicher_jetzt()
            try: out = sched.ensure_server(resolution, owner='werkstatt')
            except SchedulerError as exc:
                self._log_load_failure(recipe_id, resolution, exc)
                raise ValueError(exc.reason)
            self._remember_recipe(recipe_id, kontext)
            self._messwert_merken(recipe_id, out['load'], vorher, self._speicher_jetzt())      # Live-Fund 30.10.: im Weg mit Scheduler wurde nichts gemerkt
        return dict(out['load'], recipe_id=recipe_id, **self._fenster_angepasst(resolution))

    @staticmethod
    def _fenster_angepasst(resolution):
        """Passte das gewählte Fenster nicht in den Speicher, hat der Router die nächstkleinere Stufe genommen (Router `fenster_angepasst`); die Antwort sagt es, die Oberfläche zeigt es."""
        a = ((resolution or {}).get('estimated_resources') or {}).get('fenster_angepasst')
        return {'fenster_angepasst': a} if a else {}

    def unload_model(self, payload):
        sched = self._scheduler()
        if sched is not None:
            # `erzwingen` (the Captain's button) marks the active leases `unterbrochen` and stops the server; without it, active runs only give a hint.
            with self.model_lock:
                out = sched.stop_server(owner='werkstatt', force=payload.get('erzwingen') is True)
            if out['status'] == 'leases_active': raise ValueError('leases_active:' + ','.join(out['active']))
            if out['status'] == 'gesperrt': raise ValueError('server_gesperrt')
            return {'status': 'unloaded', 'detail': out['status'], 'interrupted': out['interrupted']}
        server = getattr(self.runtime, 'llama_server', None)
        with self.model_lock:
            out = server.unload_model(all_models=True) if server is not None else {'output': 'no managed server'}
            self._release_gpu()
        return {'status': 'unloaded', 'detail': out.get('output')}

    def use_profile(self, payload):
        name = payload.get('name')
        profiles = self.runtime.routing_profiles
        if not isinstance(name, str) or not name or profiles is None: raise ValueError('routing_profile_required')
        try: profiles.use(name)
        except Exception as exc: raise ValueError(str(exc))
        self.runtime.audit.append('ROUTING_PROFILE_CHANGED', component='uix', payload={'profile': name})
        return {'active': profiles.active}

    # ---- what runs on this PC: llama-servers, SEDRA runs, supervisor jobs; and stopping them on the Captain's request
    def _process_rows(self):
        script = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'llama-server.exe','python.exe','pythonw.exe' } | "
                  "Select-Object ProcessId,ParentProcessId,Name,ExecutablePath,CommandLine,@{n='Started';e={$_.CreationDate.ToString('s')}} | ConvertTo-Json -Compress")
        text = gpu_preflight._powershell(script, self._run)
        data = json.loads(text) if text else []
        return data if isinstance(data, list) else [data]

    @staticmethod
    def _short(cmd, limit=170):
        """The command line without the interpreter path: what the process is doing."""
        cmd = (cmd or '').strip()
        if cmd.startswith('"') and cmd.count('"') >= 2: rest = cmd.split('"', 2)[2]
        else: rest = cmd.split(' ', 1)[1] if ' ' in cmd else cmd
        return rest.strip().replace(chr(92), '/')[:limit]

    def processes_view(self):
        rt = self.runtime
        try:
            rows = self._process_rows()
        except FileNotFoundError:        # no PowerShell (macOS, Linux): the window says so instead of showing an error
            managed = rt.llama_server.status() if getattr(rt, 'llama_server', None) else {}
            servers = [{'pid': managed.get('pid'), 'alias': managed.get('model') or '?', 'port': managed.get('port'), 'context': managed.get('context'), 'started': None, 'ours': True, 'parent_pid': None, 'parent': None}] if managed.get('running') else []
            return {'servers': servers, 'runs': [], 'jobs': [], 'expected': [], 'mismatch': False, 'vram_used_gb': None,
                    'note': 'Die Liste fremder Prozesse gibt es nur unter Windows; hier erscheint nur der eigene Modell-Server.'}
        by_pid = {int(r['ProcessId']): r for r in rows}
        managed = rt.llama_server.status() if getattr(rt, 'llama_server', None) else {}
        own_pid = managed.get('pid') if managed.get('running') else None
        runtime_root = str(Path(__file__).resolve().parents[2]).lower().replace('/', '\\')
        servers, runs = [], []
        for r in rows:
            pid = int(r['ProcessId']); cmd = r.get('CommandLine') or ''
            info = {'name': r.get('Name') or '', 'path': r.get('ExecutablePath') or '', 'cmd': cmd}
            parent = by_pid.get(int(r.get('ParentProcessId') or 0))
            if info['name'].lower() == 'llama-server.exe':
                if not gpu_preflight.is_sedra_server(info): continue       # LM Studio's own engine and others are never listed
                toks = cmd.split()
                def opt(flag):
                    return toks[toks.index(flag) + 1] if flag in toks and toks.index(flag) + 1 < len(toks) else None
                servers.append({'pid': pid, 'alias': opt('--alias') or '?', 'port': opt('--port'), 'context': opt('-c'), 'started': r.get('Started'),
                                'ours': pid == own_pid, 'parent_pid': parent and int(parent['ProcessId']),
                                'parent': self._short(parent.get('CommandLine')) if parent else None})
            elif pid != os.getpid() and runtime_root in cmd.lower().replace('/', '\\') and any(k in cmd for k in ('benchmarks', 'job_worker', 'e1_golden')) and 'uix_server' not in cmd:
                runs.append({'pid': pid, 'cmd': self._short(cmd), 'started': r.get('Started')})
        jobs = []
        sup = getattr(rt, 'job_supervisor', None)
        if sup is not None:
            try:
                jobs = [j for j in sup.view()['jobs'] if j['state'] not in FINAL_STATES]
            except Exception:
                jobs = []
        # what the active routing profile wants on the GPU, against what is there
        expected = []
        profiles, router = rt.routing_profiles, rt.role_router
        if profiles is not None and profiles.active and router is not None:
            models = {r['id']: r['model'] for r in router.config.recipes}
            for purpose in ('coder', 'verifier'):
                for rid in profiles.prefer(purpose)[:1]:
                    expected.append({'purpose': purpose, 'recipe_id': rid, 'model': models.get(rid)})
        loaded = [s['alias'] for s in servers]
        mismatch = bool(loaded) and bool(expected) and not any(e['model'] in loaded for e in expected)
        try: vram = gpu_preflight.vram_used_gb(self._run)
        except Exception: vram = None
        view = {'servers': servers, 'runs': runs, 'jobs': jobs, 'expected': expected, 'mismatch': mismatch, 'vram_used_gb': vram}
        if sys.platform != 'win32' and self._run is subprocess.run:      # no PowerShell inventory: say so instead of showing an empty list as the truth
            view['note'] = 'Die Liste fremder Prozesse gibt es nur unter Windows; hier erscheint nur der eigene Modell-Server.'
        return view

    def _still_running(self, pid, started):
        try: rows = self._process_rows()
        except Exception: return False
        return any(int(r['ProcessId']) == pid and r.get('Started') == started for r in rows)

    def stop_process(self, payload):
        pid = payload.get('pid')
        if type(pid) is not int or payload.get('confirm') is not True: raise ValueError('pid_and_confirm_required')
        view = self.processes_view()
        server = next((s for s in view['servers'] if s['pid'] == pid), None)
        run = next((r for r in view['runs'] if r['pid'] == pid), None)
        if server is None and run is None: raise ValueError('pid_not_stoppable')       # only SEDRA's own llama-servers and runs, never an arbitrary pid
        stopped = []
        with self.model_lock:
            # The pid was read a moment ago; Windows reuses pids. Kill only a process that still started at the same time as the one listed.
            if not self._still_running(pid, (server or run).get('started')): raise ValueError('process_changed_or_gone')
            if server is not None and server['ours']:
                self.runtime.llama_server.unload_model(all_models=True); self._release_gpu(); stopped.append(pid)
            else:
                if run is not None:      # a run takes the servers it started down with it, otherwise they stay on the GPU
                    for s in view['servers']:
                        if s['parent_pid'] == pid and not s['ours']:
                            gpu_preflight._stop(s['pid'], self._run); stopped.append(s['pid'])
                gpu_preflight._stop(pid, self._run); stopped.append(pid)
        self.runtime.audit.append('UIX_PROCESS_STOPPED', component='uix', payload={'pid': pid, 'kind': 'server' if server else 'run', 'stopped': stopped,
                                                                                    'what': (server or run).get('alias') or (server or run).get('cmd')})
        return {'status': 'stopped', 'stopped': stopped}

    def cancel_job(self, payload):
        job_id = payload.get('job_id')
        sup = getattr(self.runtime, 'job_supervisor', None)
        if not isinstance(job_id, str) or not job_id or sup is None: raise ValueError('job_id_required')
        try: out = sup.cancel(job_id, requested_by='captain-uix', reason='cancelled in the UIX')
        except JobError as exc: raise ValueError(str(exc))
        return {'status': out['status']}

    # ---- rework watch (plan 2026-10-04): a rework that keeps failing for the same cause waits for the Captain's hint
    def _e1_states(self):
        base = self.project_root / 'runtime_data' / 'e1_golden_path'
        for path in sorted(base.glob('**/state.json')) if base.is_dir() else []:
            try: state = load_json(path, {})
            except Exception: continue
            if isinstance(state, dict) and state.get('job_id') and state.get('rework_watch'):
                yield path, state

    def _stalled_supervisor_jobs(self):
        sup = getattr(self.runtime, 'job_supervisor', None)
        if sup is None: return []
        try: jobs, _ = sup.store.scan()
        except Exception: return []
        return [j for j in jobs if j.get('state') == 'BLOCKED' and (j.get('supervisor_flags') or {}).get('escalated_to') == 'captain'
                and (j.get('last_error') or {}).get('reason_code') == 'rework_stalled']

    def meter_view(self):
        """Read-only. Guppy meter: lines of code written by SEDRA and by Claude (git log of the project folder and the build candidates)."""
        from .agent_manager.meter_service import meter_view
        return meter_view(Path(__file__).resolve().parents[3], self.project_root)

    def agents_view(self):
        """Read-only. Agent manager: imported templates (always UNVERIFIED) and assignments of the fake runtime, marked as demo."""
        from .agent_manager.view import agents_view
        return agents_view(self.project_root / 'runtime_data' / 'agent_manager' / 'registry.sqlite')

    def rework_view(self):
        """Read-only. Every job whose rework the watch has stopped, with what it saw and the hint already given."""
        stalled = []
        for job in self._stalled_supervisor_jobs():
            retry = job.get('retry') or {}
            verdict = ReworkWatch(retry.get('watch')).check(retry.get('captain_hint'))
            stalled.append({'kind': 'supervisor', 'job_id': job['job_id'], 'detector': verdict['detector'], 'count': verdict['count'],
                            'failure': verdict['repeated_failure'], 'hint': retry.get('captain_hint')})
        for path, state in self._e1_states():
            verdict = ReworkWatch.load(state).check(state.get('captain_hint'))
            if not verdict['stuck']: continue
            try:
                if self.runtime.self_development.jobs.load(state['job_id'])['state'] in FINAL_STATES | {'ACTIVATED'}: continue
            except Exception: pass
            stalled.append({'kind': 'e1', 'job_id': state['job_id'], 'scenario': state.get('scenario'), 'detector': verdict['detector'],
                            'count': verdict['count'], 'failure': verdict['repeated_failure'], 'hint': state.get('captain_hint')})
        return {'stalled': stalled}

    def rework_hint(self, payload):
        """The Captain's hint for a stalled rework. A supervisor job returns to REWORK; an E1 run gets `captain_hint` in its state, which
        lets the next `generate` run. Anything that is not stalled is refused."""
        job_id, text = payload.get('job_id'), payload.get('text')
        if not isinstance(job_id, str) or not job_id: raise ValueError('job_id_required')
        if not isinstance(text, str) or not text.strip() or len(text) > 2000: raise ValueError('invalid_hint')
        text = text.strip()
        with self.lock:
            if any(j['job_id'] == job_id for j in self._stalled_supervisor_jobs()):
                try: self.runtime.job_supervisor.give_hint(job_id, text, resolved_by='captain-uix')
                except JobError as exc: raise ValueError(str(exc))
                kind = 'supervisor'
            else:
                found = next(((path, state) for path, state in self._e1_states() if state['job_id'] == job_id
                              and ReworkWatch.load(state).check(state.get('captain_hint'))['stuck']), None)
                if found is None: raise ValueError('no_stalled_rework')
                path, state = found
                if text == (state.get('captain_hint') or ''): raise ValueError('hint_not_new')
                state['captain_hint'] = text
                atomic_write_json(path, state)
                kind = 'e1'
            self.runtime.audit.append('UIX_REWORK_HINT_GIVEN', component='uix', payload={'job_id': job_id, 'kind': kind, 'chars': len(text)})
        return {'status': 'hint_given', 'kind': kind, 'job_id': job_id}

    def close(self):
        """Window closed: Shutdown in F0-05C Reihenfolge.

        Stufen (nach SPEC F0-05C):
          1. Annahme sperren (Quiesce, F0-05B) + Poller stoppen
          2. Worker-Drain via runtime.close() -> DRAINED oder SHUTDOWN_PENDING
          3. Wissen + Datenbank schliessen (erst nach DRAINED)
          4. Modellserver + GPU freigeben (erst nach DRAINED)

        Rueckgabe: {'status': 'DRAINED'|'SHUTDOWN_PENDING', 'stufen': [...]}
        Nie vorzeitig GPU/Modell freigeben, nie Wissen vor Drain schliessen.
        """
        stufen = []
        self.poller.stop()
        stufen.append('poller_stop')
        try:
            self.harness.vorschau_beenden('ende')                                 # G2-09: ein Prüfserver überlebt den Betriebsserver nicht
        except Exception:
            pass
        try:
            self.dienste.stop_alle('ende')                                      # AM4: ein Dienst ueberlebt den Server nicht
        except Exception:
            pass
        stufen.append('dienste_stop')

        # Stufe 2: Worker-Drain zuerst. Wissen, DB, GPU werden erst danach angeruehrt.
        try:
            drain = self.runtime.close()
        except Exception as exc:
            # close() meldet Fehler im Ergebnis; diese Absicherung gilt einem Fehler davor.
            self.runtime.audit.append('RUNTIME_SHUTDOWN_ERROR', component='uix',
                                      payload={'fehler': type(exc).__name__})
            return {'status': 'SHUTDOWN_PENDING', 'stufen': stufen + ['runtime_close_error'],
                    'grund': 'runtime_close_error'}
        stufen.append('runtime_close:' + str(drain.get('status', '?')))
        if drain.get('status') != 'DRAINED':
            # SHUTDOWN_PENDING: Ressourcen bleiben belegt, Zustand sichtbar machen.
            self._audit_shutdown_pending(drain)
            return {'status': 'SHUTDOWN_PENDING', 'stufen': stufen, 'grund': drain.get('grund')}

        # Stufe 3: Wissen schliessen (erst nach DRAINED).
        for key in ('_gw_wissen', '_arbeitsplatz'):
            w = self.__dict__.get(key)
            if w is not None:
                try:
                    w.close()
                except Exception as exc:
                    self.runtime.audit.append('UIX_SHUTDOWN_WISSEN_FEHLER', component='uix',
                                              payload={'key': key, 'fehler': str(exc)[:120]})
        stufen.append('wissen_schliessen')

        # Stufe 4: Modellserver und GPU freigeben (erst nach DRAINED).
        sched = self._scheduler()
        if sched is not None:
            try:
                sched.stop_server(owner='werkstatt-close')
            except Exception as exc:
                self.runtime.audit.append('UIX_SHUTDOWN_SERVER_FEHLER', component='uix',
                                          payload={'fehler': str(exc)[:120]})
        if self.gpu_token is not None:
            try:
                self.unload_model({})
            except Exception:
                self._release_gpu()
        stufen.append('gpu_modell_freigegeben')

        return {'status': 'DRAINED', 'stufen': stufen}

    def _audit_shutdown_pending(self, drain):
        try:
            self.runtime.audit.append('RUNTIME_SHUTDOWN_PENDING', component='uix',
                                      payload={'grund': drain.get('grund'), 'stufen': drain.get('stufen', [])})
        except Exception:
            pass

    def dev_environment(self):
        rt = self.runtime
        return {
            'doctor': rt.sandbox.doctor(),
            'history': rt.sandbox.history()[-20:],
            'ui_name': 'SEDRA Entwicklungsumgebung',
            'technical_backend': 'sandbox',
        }


STATIC_FILE = re.compile(r'/uix/(css|js)/([a-z_]+)\.\1')
STATIC_TYPES = {'css': 'text/css; charset=utf-8', 'js': 'text/javascript; charset=utf-8'}
# Files of the desktop modules (Build 7): /uix/ui/<file>, /uix/ui/schema/<file>, /uix/shells/<id>/<file>, /uix/tools/<id>/<file>
MODULE_FILE = re.compile(r'/uix/(ui|shells|tools)/(?:([a-z0-9_-]{2,40})/)?([a-z0-9_.-]{1,60})')
FRAME_PAGE = re.compile(r'/uix/frame/([a-z0-9-]{2,40})')


def make_server(hub: UIXHub, port=0):
    token = secrets.token_urlsafe(32)
    # Spec 0 (D2): je externem Client ein eigener Token; die Zuordnung Token → Client steht nur hier im Speicher.
    client_tokens = {c: secrets.token_urlsafe(32) for c in uix_clients.CLIENTS}
    html_path = Path(__file__).parent / 'uix' / 'desk.html'
    html = html_path.read_bytes()
    retro_html = (Path(__file__).parent / 'uix' / 'retro_desktop.html').read_bytes()     # Build 6's desktop, kept in the archive under /retro
    hardware_html = (Path(__file__).parent / 'hardware_manager' / 'dashboard.html').read_bytes()    # the Hardware Manager view, shown in a UIX window

    class Handler(BaseHTTPRequestHandler):
        server_version = 'SEDRA-UIX/1.0'
        timeout = 30          # a client that stops sending does not keep a thread forever (hardening 2026-10-14)

        def log_message(self, *_args):
            pass

        def _same_origin_ok(self):
            host = f'127.0.0.1:{self.server.server_port}'
            if self.headers.get('Host') != host:
                return False
            origin = self.headers.get('Origin')
            return not origin or origin == 'http://' + host

        def _authorized(self):
            supplied = self.headers.get('X-SEDRA-Token', '')
            if not supplied and urlsplit(self.path).path == '/api/events':
                # EventSource cannot send headers; for this one read-only stream the token may ride in the query. It never leaves the
                # machine (loopback, Referrer-Policy: no-referrer) and opens nothing a GET route would not.
                supplied = parse_qs(urlsplit(self.path).query).get('token', [''])[0]
            if not supplied:
                return None
            geliefert = supplied.encode('utf-8', 'surrogateescape')          # Härtung 30.10.: Nicht-ASCII im Kopf darf keinen TypeError werfen
            if hmac.compare_digest(geliefert, token.encode('utf-8')):
                return 'browser'
            klasse = next((c for c, t in client_tokens.items() if hmac.compare_digest(geliefert, t.encode('utf-8'))), None)
            return klasse or hub.dienste.klasse(supplied)                    # AM4-08: der Token eines laufenden Dienstes (`dienst:<id>`) oder None

        def _client(self, token_class):
            """Die Herkunft für das Audit: `shell`, `chat`, `cli` oder `mcp`. Gerufen erst nach `_module_allowed`: ein Kopf
            `X-SEDRA-Tool`, der bis hierher kommt, hat die Allowlist für genau diese Route bestanden."""
            tool = self.headers.get('X-SEDRA-Tool')
            return desk_kinds.client_for(token_class, tool, tool_ok=bool(tool))

        def _module_allowed(self, method, path):
            """A call that names its module (X-SEDRA-Tool / X-SEDRA-Shell) may only use the routes of that manifest (§6).
            Without such a header the call comes from the shell's own page and is checked by token and origin as before."""
            for header, kind in (('X-SEDRA-Tool', 'tool'), ('X-SEDRA-Shell', 'shell')):
                module = self.headers.get(header)
                if not module:
                    continue
                if not hub.gateway.allowed(kind, module, method, path):
                    hub.runtime.audit.append('UIX_TOOL_DENIED', component='desk',
                                             payload={'kind': kind, 'module': module[:40], 'method': method, 'path': path[:120]})
                    grund = hub.gateway.abgelehnt_grund(kind, module) if hub.gateway.app_berechtigung else None
                    if grund == 'app_inaktiv':
                        self._send(403, {'error': 'app_inaktiv', 'message': f'Die App „{module[:40]}“ ist nicht aktiviert.'})
                        return False
                    self._send(403, {'error': 'tool_route_not_allowed', 'message': f'Das Werkzeug „{module[:40]}“ darf {method} {path} nicht aufrufen.'})
                    return False
            return True

        def _app_rechte(self, path, payload):
            modul = self.headers.get('X-SEDRA-Tool')
            if not modul:
                return True
            fehler = hub.gateway.app_pruefung(modul, path, payload)
            if fehler is None:
                return True
            p = payload if isinstance(payload, dict) else {}
            hub.runtime.audit.append('UIX_APP_VERB_DENIED', component='desk',
                                     payload={'app': modul[:40], 'path': path, 'type': str(p.get('type') or '')[:40], 'verb': str(p.get('verb') or '')[:40], 'grund': fehler})
            self._send(403, {'error': fehler, 'message': f'Die App „{modul[:40]}“ hat dafür keine Berechtigung.'})
            return False

        def _module_file(self, path):
            """Serves a file of ui/, a shell or a tool; returns True when it answered."""
            m = MODULE_FILE.fullmatch(path)
            if not m:
                return False
            file = hub.gateway.file(m.group(1), m.group(2), m.group(3))
            if file is None:
                self.send_error(404)
                return True
            from .desk.gateway import SERVE_TYPES
            gehalten, bestaetigt = hub.oberflaeche.gehalten(file)       # G2-03: eine zurückgehaltene Datei liefert der Server in der bestätigten Fassung (neu = 404)
            if gehalten and bestaetigt is None:
                self.send_error(404)
                return True
            self._send(200, bestaetigt if gehalten else file.read_bytes(), SERVE_TYPES[file.suffix.lstrip('.')])
            return True

        def _coder(self, path):
            """/api/uix/coder/projekte, …/dateien/<projekt>[/<pfad>], …/datei/<projekt>/<pfad> (Pfad url-codiert). Fehler nur als Kennwort, nie ein Pfad des Rechners."""
            try:
                if path == '/api/uix/coder/projekte': out = hub.coder_projekte()
                elif path == '/api/uix/coder/modelle': out = hub.coder_modelle()
                elif path == '/api/uix/coder/zustand': out = hub.coder_zustand_lesen()
                elif path == '/api/uix/coder/agenten': out = hub.coder_agenten_lesen()
                elif path == '/api/uix/coder/ketten': out = hub.coder_ketten_lesen()
                elif path == '/api/uix/coder/antworten': out = hub.coder_antworten_lesen()
                elif path.startswith(coder_lesen.PRAEFIX_SUCHE + '/'): out = hub.coder_suche(*coder_lesen.zerlege(path, coder_lesen.PRAEFIX_SUCHE))
                elif path.startswith(coder_lesen.PRAEFIX_ORIGINAL + '/'): out = hub.coder_original(*coder_lesen.zerlege(path, coder_lesen.PRAEFIX_ORIGINAL))
                elif path.startswith(coder_lesen.PRAEFIX_SPEICHERN + '/'): out = hub.coder_speichern_stand(coder_lesen.zerlege(path, coder_lesen.PRAEFIX_SPEICHERN)[0])
                elif path.startswith(coder_lesen.PRAEFIX_AENDERUNGEN + '/'): out = hub.coder_aenderungen(coder_lesen.zerlege(path, coder_lesen.PRAEFIX_AENDERUNGEN)[0])
                elif path.startswith(coder_lesen.PRAEFIX_DATEIEN + '/'): out = hub.coder_dateien(*coder_lesen.zerlege(path, coder_lesen.PRAEFIX_DATEIEN))
                elif path.startswith(coder_lesen.PRAEFIX_DATEI + '/'): out = hub.coder_datei(*coder_lesen.zerlege(path, coder_lesen.PRAEFIX_DATEI))
                else:
                    self.send_error(404)
                    return
            except ValueError as exc:
                text = str(exc)
                self._send(400, {'error': text if re.fullmatch(r'[a-z_]{3,40}', text) else 'read_failed'})
                return
            except Exception as exc:
                self._send(503, {'error': type(exc).__name__})
                return
            self._send(200, out)

        def _events(self):
            """/api/events: one Server-Sent-Events stream for every tool (§10.4). Reconnect with Last-Event-ID."""
            try:
                last = int(parse_qs(urlsplit(self.path).query).get('last', [''])[0] or self.headers.get('Last-Event-ID') or 0)
            except ValueError:
                last = 0
            self.send_response(200)
            for name, value in (('Content-Type', 'text/event-stream; charset=utf-8'), ('Cache-Control', 'no-store'), ('X-Accel-Buffering', 'no'),
                                ('Connection', 'close'), ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer')):
                self.send_header(name, value)
            self.end_headers()
            hub.poller.start()
            self.connection.settimeout(None)
            from .desk.events import stream_to
            try:
                stream_to(self.wfile, hub.events, last, stop=getattr(self.server, 'desk_stop', None))
            except (BrokenPipeError, ConnectionResetError, OSError, ValueError):
                pass                                    # the Captain closed the window or the tab slept: nothing to report

        def _herkunft_ok(self):
            """S7 (harness/herkunft.py): Freigaben beantwortet nicht, wer aus einem Harness-Prozess (befehl, Lauf) anfragt – auch nicht mit gültigem Token."""
            h = hub.harness.herkunft_pruefen(self.client_address, self.server.server_port)
            if not h['ok']:
                self._send(403, {'error': 'herkunft_abgelehnt', 'code': 'herkunft_abgelehnt',
                                 'message': 'Diese Antwort darf nur vom Captain kommen, nicht aus einem Prozess der Harness (befehl, Lauf).'})
                return False
            return True

        def _harness(self, method, path, payload=None):
            """/api/harness/… (harness/api.py): die Wege der Harness-Shell; der Strom einer Antwort als SSE wie _events."""
            if hub.harness.herkunft_verlangt(method, path) and not self._herkunft_ok():
                return
            try:
                out = hub.harness.handle(method, path, urlsplit(self.path).query, payload)
            except ValueError as exc:
                self._send(400, {'error': 'bad_request', 'message': FRIENDLY_400.get(str(exc), str(exc)), 'code': str(exc)})
                return
            except LookupError as exc:
                self._send(404, {'error': 'not_found', 'message': str(exc)})
                return
            except Exception as exc:
                self._send(503, {'error': type(exc).__name__, 'message': str(exc)})
                return
            if out[0] != 'sse':
                self._send(out[0], out[1])
                return
            try:
                last = int(self.headers.get('Last-Event-ID') or out[2] or 0)
            except ValueError:
                last = out[2]
            self.send_response(200)
            for name, value in (('Content-Type', 'text/event-stream; charset=utf-8'), ('Cache-Control', 'no-store'), ('X-Accel-Buffering', 'no'),
                                ('Connection', 'close'), ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer')):
                self.send_header(name, value)
            self.end_headers()
            self.connection.settimeout(None)
            from .harness.strom import schreiben
            try:
                schreiben(self.wfile, out[1], last, stop=getattr(self.server, 'desk_stop', None))
            except (BrokenPipeError, ConnectionResetError, OSError, ValueError):
                pass

        def _harness_write(self, method):
            """PATCH und DELETE gibt es nur unter /api/harness/ (sitzungen/<id>, vorarbeiter) – dieselben Prüfungen wie POST (Herkunft, Token, Allowlist)."""
            path = urlsplit(self.path).path
            if not self._same_origin_ok() or self._authorized() != 'browser':
                self.send_error(403)
                return
            if not path.startswith('/api/harness/'):
                self.send_error(404)
                return
            if not self._module_allowed(method, path):
                return
            try:
                payload = self._json_body() if method == 'PATCH' else {}
            except ValueError as exc:
                self._send(400, {'error': 'bad_request', 'message': str(exc)})
                return
            self._harness(method, path, payload)

        def do_PATCH(self):
            self._harness_write('PATCH')

        def do_DELETE(self):
            self._harness_write('DELETE')

        def _send(self, code, body, kind='application/json; charset=utf-8', frame_self=False, inline_script=False, csp=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')
            elif isinstance(body, str):
                body = body.encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            # Härtung E3 (30.10.): kein Inline-Script mehr (Vertrag §6) – nur der archivierte Desktop (/retro) hat noch onclick-Attribute
            if csp is not None:            # AM0-04: die Rahmenseite eines abgeschotteten Werkzeugs bekommt eine eigene, strenge Richtlinie (kein connect-src)
                self.send_header('Content-Security-Policy', csp)
            else:
                self.send_header('Content-Security-Policy', "default-src 'self' blob: data:; script-src 'self'" + (" 'unsafe-inline'" if inline_script else "")
                                 + "; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; frame-ancestors '" + ("self" if frame_self else "none") + "'; base-uri 'none'")
            try:
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, OSError):       # Härtung 30.10.: der Browser hat zugemacht (Neuladen) – kein Traceback, kein zweites _send
                self._abgebrochen = True

        def _json_body(self):
            try: length = int(self.headers.get('Content-Length', '0'))
            except ValueError: raise ValueError('bad_content_length') from None
            if not 0 <= length <= 1024 * 1024 or self.headers.get('Transfer-Encoding'):
                raise ValueError('request_too_large')
            self.connection.settimeout(10)
            raw = self.rfile.read(length)
            if len(raw)!=length: raise ValueError('incomplete_request')
            value = json.loads(raw or b'{}')
            if not isinstance(value, dict):
                raise ValueError('json_object_required')
            return value

        def do_GET(self):
            if not self._same_origin_ok():
                self.send_error(403)
                return
            path = urlsplit(self.path).path
            if path == '/':
                self._send(200, html, 'text/html; charset=utf-8')
                return
            if path == '/retro':          # Build 6's desktop, kept so the Captain can compare; not the way in any more
                self._send(200, retro_html, 'text/html; charset=utf-8', inline_script=True)       # Archiv (Build 6): Inline-Handler, bewusst nicht umgebaut
                return
            static = STATIC_FILE.fullmatch(path)
            if static:           # the page's own styles and scripts (uix/css, uix/js): code only, no data, read at request time
                file = Path(__file__).parent / 'uix' / static.group(1) / (static.group(2) + '.' + static.group(1))
                gehalten, bestaetigt = hub.oberflaeche.gehalten(file)       # G2-03 auch für uix/css und uix/js
                if (not file.is_file() and not gehalten) or (gehalten and bestaetigt is None):
                    self.send_error(404)
                    return
                self._send(200, bestaetigt if gehalten else file.read_bytes(), STATIC_TYPES[static.group(1)])
                return
            if path == '/hardware':          # the page itself carries no data; its reads need the token like every other API call
                self._send(200, hardware_html, 'text/html; charset=utf-8', frame_self=True)
                return
            # Files of ui/, of the active shell and of the tools: code and styles, never data – and a <script src> cannot carry the
            # token header. Like the page's own uix/css and uix/js they are served before the token check; only registered folders,
            # no '..', and only the file types the gateway allows.
            if self._module_file(path):
                return
            frame = FRAME_PAGE.fullmatch(path)
            if frame:           # Stufe C: die Seite eines abgeschotteten Werkzeug-Rahmens; ohne Token, ohne Daten (siehe desk/gateway.frame_page)
                try: page = hub.gateway.frame_page(frame.group(1))
                except Exception as exc:                 # Härtung 30.10.: kaputte uix.yaml → 503 mit Satz, kein toter Thread
                    self._send(503, {'error': type(exc).__name__, 'message': str(exc)}); return
                if page is None:
                    self.send_error(404)
                    return
                self._send(200, page, 'text/html; charset=utf-8', frame_self=True, csp=RAHMEN_CSP)
                return
            if self._authorized() != 'browser':          # CLI- und MCP-Token öffnen keine GET-Route (uix_clients.ROUTES)
                self.send_error(403)
                return
            if not self._module_allowed('GET', path):
                return
            if path == '/api/events':
                self._events()
                return
            if path.startswith('/api/harness/'):          # projekte, sitzungen[/<id>], antworten/<id>/strom (harness/api.py)
                self._harness('GET', path)
                return
            if path.startswith('/api/uix/coder/'):         # App Coder: nur lesen (coder_lesen.py)
                self._coder(path)
                return
            try:
                routes = {
                    '/uix/manifest': hub.gateway.manifest,                  # read-only: active shell and usable tools
                    '/api/decisions': hub.decisions_view,                   # read-only: one list for gates and change requests
                    '/api/strip': hub.strip_view,                           # read-only: the instruments of the Cockpit strip
                    '/api/arbeitsstand': hub.arbeitsstand_view,             # read-only: offene Objekte für die nächste Shell (§10)
                    '/api/chat/verlauf': hub.chat_verlauf,                  # read-only: der Gesprächsverlauf (§9.2), nur im Speicher
                    '/api/boundaries': lambda: hub.boundaries_view(),        # read-only: Modus und Grenzen dieses Projekts
                    '/api/guard/status': hub.guard_status,                  # read-only: der Inhaltsschutz (Build 16) – nie Text
                    '/api/intent/vorlagen': hub.intent_vorlagen,            # read-only: Vorlagen für Vorhaben mit Stufen (19.10.2026)
                    '/api/fisch/rollen': hub.fisch.rollen,                  # read-only: Rollen des Übersetzers (Fisch)
                    '/api/fisch/profil': hub.fisch.profil,                  # read-only: das News-Profil des Projekts (Fisch)
                    '/api/fisch/transkripte': hub.fisch.transkripte,        # read-only: die Transkripte und die Auskunft zum STT-Provider (Fisch)
                    '/api/sprache/status': hub.sprache.status,             # read-only: der STT-Provider dieses Rechners (Kern Sprache)
                    '/api/sprache/aufnahmen': hub.sprache.aufnahmen,       # read-only: die Aufnahmen (ohne Daten)
                    '/api/sprache/kern/stand': hub.sprache.kern_stand,     # read-only: läuft eine Aufnahme im Kern (überlebt den Shell-Wechsel)
                    '/api/gateway/vorgaben': hub.gateway_vorgaben_liste,    # read-only: die gemerkten Vorgaben – das Werkzeug liest sie per GET (tool.yaml), bisher stand die Route nur unter POST
                    '/api/uix/vorgaben': hub.vorgaben_view,                 # read-only: die drei Vorlagen einer Shell aus Vorgabe (Build 17)
                    '/api/gateway/vorgaenge': hub.gateway_list,             # read-only: Vorgänge, Vorgaben, Textdateien des Projekts (Build 19)
                    '/api/projects': hub.projects.list,
                    '/api/status': hub.status,
                    '/api/missions': hub.missions,
                    '/api/dev-environment': hub.dev_environment,
                    # Hardware Manager, read-only (same routes and shapes as its own dashboard server; no route can change hardware)
                    '/api/state': lambda: {'state': hub.runtime.hardware_manager.get_state(), 'history': hub.runtime.hardware_manager.history(120)},
                    '/api/inventory': hub.runtime.hardware_manager.inventory,
                    '/api/profiles': hub.runtime.hardware_manager.profiles,
                    '/api/capabilities': hub.runtime.hardware_manager.capabilities,
                    '/api/audit': hub.audit_view,                           # read-only
                    '/api/switches': hub.switches_view,                     # read-only
                    '/api/cloud': hub.cloud_view,                           # read-only: Einstellungen Cloud-Modelle, ohne Schlüssel
                    '/api/labor/runs': lambda: {'runs': labor_runs.list_runs(hub.runtime.project_root)},   # read-only: was die Läufe tun
                    '/api/routing-config': hub.routing_config_view,         # read-only
                    '/api/models': hub.models_view,                         # read-only
                    '/api/standard-test': hub.standard_test_status,         # read-only: progress and result of the Standardtest
                    '/api/processes': hub.processes_view,                   # read-only
                    '/api/rework': hub.rework_view,                         # read-only
                    '/api/agents': hub.agents_view,                         # read-only
                    '/api/meter': hub.meter_view,                           # read-only
                    '/api/library': hub.library.view,                       # read-only: own capabilities, libraries, the Captain's skills (Bibliothek window)
                    '/api/diagnose': lambda: uix_diag.view(hub),            # read-only
                    '/api/skills': lambda: {k: v.get('data', {}) for k, v in hub.runtime.registry.skills.items()},
                    '/api/tools': hub.runtime.tools.list,
                    '/api/topics': hub.runtime.capability_router.topic_catalog,
                    '/api/self-development': hub.runtime.self_development.view,
                    '/api/supervisor': hub.runtime.job_supervisor_status,   # read-only
                    '/api/context': hub.runtime.context_status,             # read-only
                    '/api/routing': hub.runtime.routing_status,             # read-only
                    '/api/permissions': hub.runtime.permission_status,      # read-only
                    '/api/resources': hub.runtime.resource_status,          # read-only
                    '/api/erweiterungen': hub.erweiterungen_view,            # AM8-01: das Verzeichnis aller Erweiterungen (nur lesen, nur die Shell-Seite)
                    '/api/erweiterungen/export': hub.erweiterungen_export,   # AM8-04: JSON und lesbarer Text für Nachweis und Prüfung
                    '/api/uix/betrieb': hub.betrieb_view,                    # AM7: Zustand der Richtlinie (nur lesen; es gibt keine Route, sie zu ändern, AM7-06)
                    '/api/uix/betrieb/export': hub.betrieb_export,           # AM7-13: Nachweis für die Prüfung (JSON und Text, ohne Inhalte)
                    '/api/uix/betrieb/eingaben': hub.betrieb_eingaben,       # AM7-14: Was SEDRA mit deinen Eingaben tut
                    '/api/uix/zugaenge': hub.zugang_view,                    # AM4-01/04: Berechtigung der Zugänge mcp und cli
                    '/api/uix/dienste': hub.dienste_view,                    # AM4: Dienst-Apps mit Zustand
                    '/api/uix/apps/verzeichnis': hub.apps_verzeichnis,      # AM3-26: Nachweis aller Apps mit Gewährungen
                    '/api/uix/apps': hub.apps_view,                          # read-only: fremde Apps mit beantragten und gewährten Rechten (AM3)
                    '/api/uix/modules': hub.modules_view,                   # read-only: Shell, Werkzeuge, Abgelehnte, Vorlagen
                    '/api/uix/factory/health': hub.factory_health,           # F3-01: Registry und Evidence Store erreichbar? (nur lesen)
                    '/api/uix/factory/typen': hub.factory_typen,             # F3-01: die registrierten Factory-Typen (nur lesen)
                    '/api/uix/factory/runs': hub.factory_runs,               # F3-01: die letzten Läufe aus dem Evidence Store (nur lesen)
                    '/api/uix/factory/benchmarks': hub.factory_benchmarks,   # F3-01: gespeicherte Benchmark-Vergleiche (nur lesen)
                    '/api/uix/shelf': hub.shelf_view,                       # read-only: die eigenen Ablagen je Shell (Build 19)
                    '/api/uix/clients': hub.clients_view,                   # read-only: CLI/MCP-Client vorhanden, Port, PID – nie der Token (Harness Stufe 5)
                }
                fn = routes.get(path)
                if fn is None:
                    self.send_error(404)
                    return
                self._send(200, fn())
            except Exception as exc:
                if not getattr(self, '_abgebrochen', False): self._send(503, {'error': type(exc).__name__, 'message': str(exc)})

        def do_POST(self):
            token_class = self._authorized() if self._same_origin_ok() else None
            path = urlsplit(self.path).path
            if token_class is None or (token_class != 'browser' and not uix_clients.erlaubt(token_class, path)) \
                    or (token_class == 'browser' and path in uix_clients.NUR_KONSOLE):        # G9-08: die Seite bestätigt sich nicht selbst
                self.send_error(403)
                return
            if not self._module_allowed('POST', path):
                return
            try:
                payload = self._json_body()
                if not self._app_rechte(path, payload):                 # AM3-11: Lesen und Verben einer fremden App gegen ihre gewährten Rechte
                    return
                if token_class not in ('browser', 'cli') and path in ('/api/objects', '/api/actions', '/api/guard/datenschutz'):          # AM4-02/08: mcp und Dienste gegen ihre Berechtigung
                    fehler = hub.zugang_pruefung(token_class, path, payload)
                    if fehler:
                        p = payload if isinstance(payload, dict) else {}
                        hub.runtime.audit.append('UIX_APP_VERB_DENIED', component='desk', payload={'app': str(token_class)[:60], 'path': path, 'type': str(p.get('type') or '')[:40], 'verb': str(p.get('verb') or '')[:40], 'grund': fehler})
                        self._send(403, {'error': fehler, 'message': f'Der Zugang „{str(token_class)[:60]}“ hat dafür keine Berechtigung.'})
                        return
                if path.startswith('/api/harness/'):      # sitzungen, sitzungen/<id>/nachricht, antworten/<id>/stopp (harness/api.py)
                    self._harness('POST', path, payload)
                    return
                if HERKUNFT_WEGE.fullmatch(path) and not self._herkunft_ok():       # S7: jede Entscheidung über ein Gate – Posteingang, Missionen, jedes apply, Verben (Härtung 30.10.)
                    return
                client = self._client(token_class)
                if path in uix_clients.ROUTES and isinstance(payload, dict) and 'client' in payload:
                    hub.runtime.audit.append('UIX_CLIENT_REFUSED', component='desk', payload={'path': path, 'client': client})
                    desk_kinds.refuse_client_field(payload)     # 400 client_is_set_by_server
                routes = {
                    '/api/decisions/answer': hub.decide,
                    '/api/freigabe/offen': hub.freigabe_offen,             # G9: nur der Konsolen-Token (uix_clients.ROUTEN_JE_CLIENT)
                    '/api/freigabe/bestaetigen': hub.freigabe_konsole,
                    '/api/objects': hub.objects_view,               # read-only: ein Objekt oder die Liste eines Typs (§10.1)
                    '/api/actions': lambda p: hub.act(p, client=client),   # Verben statt Routen (§10.2); die Gates darunter bleiben
                    '/api/live': hub.live_view,                     # read-only: die Zeilen einer Aufgabe
                    '/api/candidate/diff': hub.candidate_diff,      # read-only: alter und neuer Text der Kandidatendateien
                    '/api/candidate/report': hub.candidate_report,  # read-only: Nachweise aus candidate-report.json
                    '/api/cost': hub.cost_view,                     # read-only: Token und Aufrufe dieser Aufgabe
                    '/api/intent/create': hub.intent_create,        # ein Vorhaben anlegen – ohne Gate, es führt nichts aus
                    '/api/boundaries': hub.boundaries_view,         # read-only: Modus und Grenzen (oder der Vorschlag)
                    '/api/boundaries/request': hub.boundaries_request,
                    '/api/boundaries/apply': hub.boundaries_apply,
                    '/api/uix/shell': hub.shell_set,                # eigene Form: Audit, kein Gate
                    '/api/uix/standard': hub.shell_standard,        # zum Standard machen: uix.yaml, ohne Wechsel der Ansicht; Audit
                    '/api/uix/enabled': hub.tool_enabled,
                    '/api/uix/shelf': hub.shelf_save,               # eigene Ablage: Audit, kein Gate (Build 19)
                    '/api/uix/scaffold': hub.module_scaffold,
                    '/api/uix/vorgabe': hub.vorgabe_propose,        # SEDRA schlägt eine Vorgabe vor – legt nichts an
                    '/api/guard/datenschutz': hub.guard_datenschutz_seite,   # Modus Datenschutz EU an/aus: über die Tür (Antrag), Audit, im Logbuch
                    '/api/guard/vorpruefung': hub.vorpruefung,         # beratend, blockt nie
                    '/api/guard/probe': hub.guard_probe,            # read-only in der Sache: prüft nur, ruft kein Modell, speichert nichts
                    '/api/gateway/vorgang': lambda p: hub.gateway_get(str((p or {}).get('id') or '')),   # read-only: ein Vorgang mit Entwurf
                    '/api/gateway/neu': hub.gateway_new,
                    '/api/gateway/vorgaben': hub.gateway_vorgaben_liste,
                    '/api/gateway/vorgabe/merken': hub.gateway_vorgabe_merken,
                    '/api/gateway/vorgabe/loeschen': hub.gateway_vorgabe_loeschen,
                    '/api/update/suche': hub.update_suche,
                    '/api/update/vorschau': hub.update_vorschau,         # lädt in den Staging-Ordner, schreibt nichts ins Programm
                    '/api/update/uebernehmen': hub.update_uebernehmen,   # braucht die Rechte-Bestätigung aus der Vorschau
                    '/api/update/zurueck': hub.update_zurueck,
                    '/api/gateway/vorschau': hub.gateway_vorschau,
                    '/api/gateway/ausgabe': hub.gateway_ausgabe,
                    '/api/gateway/arbeitskopie': hub.gateway_arbeitskopie,
                    '/api/gateway/speichern-unter': hub.gateway_speichern_unter,
                    '/api/gateway/upload': hub.gateway_upload,      # Datei in den Eingang des GateWay legen (ohne Projekt)
                    '/api/gateway/pruefen': hub.gateway_pruefen,    # Datenschutz prüfen: lokal, nichts verlässt den Rechner
                    '/api/gateway/freigabe': hub.gateway_freigabe,  # legt das Gate vor
                    '/api/gateway/apply': hub.gateway_apply,
                    '/api/gateway/pruefung': hub.gateway_pruefung,  # R2: geprüft / verworfen
                    '/api/gateway/verwerfen': hub.gateway_verwerfen,
                    '/api/gateway/frage': hub.gateway_frage,        # Wissensbasis: Antwort ohne Modell, nichts läuft (Ticket B6-G-03)
                    '/api/gateway/wissen': hub.gateway_wissen_eintrag,   # eigener Eintrag des Nutzers, nur Audit
                    '/api/uix/install': hub.install_request,        # legt vor, baut nicht ein
                    '/api/uix/install/apply': hub.install_apply,
                    '/api/uix/trust': hub.trust_request,            # Schreibrouten freigeben: Gate, kein Häkchen
                    '/api/uix/trust/apply': hub.trust_apply,
                    '/api/uix/apps/rechte': hub.apps_rechte_request,        # AM3-07: Rechte beantragen: Gate grant_app_rights, kein Häkchen
                    '/api/uix/apps/rechte/apply': hub.apps_rechte_apply,
                    '/api/uix/zugaenge/rechte': hub.zugang_rechte_request,   # AM4-02: Verben für mcp beantragen (Gate grant_app_rights)
                    '/api/uix/dienste/start': hub.dienst_start_antrag,       # AM4-06: Start nur mit Gate
                    '/api/uix/dienste/stopp': hub.dienst_stopp,              # AM4-06: stoppt sofort, entzieht den Token
                    '/api/uix/apps/aktivieren': hub.apps_aktivieren,        # AM3-08: kein Gate, Audit
                    '/api/uix/apps/entziehen': hub.apps_entziehen,          # AM3-09: kein Gate, Audit, sofort
                    '/api/uix/remove': hub.install_remove,
                    '/api/project/create': hub.new_project,
                    '/api/standard-test/start': hub.standard_test_start,
                    '/api/mission/details': hub.mission_details,
                    '/api/candidate': hub.candidate_seite,
                    '/api/code/generate': hub.generate_candidate,
                    '/api/route': hub.route,
                    '/api/chat': hub.create_chat_mission,
                    '/api/project/files': hub.project_files,        # read-only
                    '/api/project/file': hub.project_file,          # read-only
                    '/api/chat/reply': lambda p: hub._verlauf('reply', p, hub.chat_reply(p)),     # §9.2: hält den Verlauf fest
                    '/api/chat/verlauf/leeren': hub.chat_verlauf_leeren,
                    '/api/arbeitsstand': lambda p: hub.arbeitsstand_melden(p, self.headers.get('X-SEDRA-Shell')),
                    '/api/arbeitsstand/leeren': hub.gedaechtnis_leeren,     # „Gedächtnis leeren“ im Umschalter (§10.5)
                    '/api/ablage/lesen': lambda p: hub.ablage_lesen(self.headers.get('X-SEDRA-Tool'), p),          # §10.3
                    '/api/ablage/schreiben': lambda p: hub.ablage_schreiben(self.headers.get('X-SEDRA-Tool'), p),
                    '/api/planung/reply': hub.planung_reply,
                    # Fisch (19.10.2026): Übersetzung und Brief rufen das Modell (Mission, Audit, Inhaltsschutz); Transkripte schreiben nur ins Projekt
                    '/api/fisch/uebersetzen': hub.fisch.uebersetzen,
                    '/api/fisch/profil/speichern': hub.fisch.profil_speichern,
                    '/api/fisch/brief': hub.fisch.brief,
                    '/api/fisch/transkript': hub.fisch.transkript,
                    '/api/fisch/transkript/import': hub.fisch.transkript_import,
                    '/api/fisch/transkript/suche': hub.fisch.transkript_suche,
                    '/api/fisch/transkript/pseudonymisieren': hub.fisch.transkript_pseudonymisieren,
                    '/api/fisch/transkript/status': hub.fisch.transkript_status,
                    '/api/fisch/transkript/export': hub.fisch.transkript_export,
                    '/api/fisch/transkript/erkenntnisse': hub.fisch.transkript_erkenntnisse,   # SEDRA liest die Fassung: Zusammenfassung, Entscheidungen, Fragen, Aufgaben
                    '/api/sprache/aufnahme': hub.sprache.abspielen,                    # read-only: ein Record mit den Daten (Kern Sprache, 19.10.2026)
                    '/api/sprache/kern/start': hub.sprache.kern_start,
                    '/api/sprache/kern/pause': hub.sprache.kern_pause,
                    '/api/sprache/kern/weiter': hub.sprache.kern_weiter,
                    '/api/sprache/kern/stopp': hub.sprache.kern_stopp,
                    '/api/sprache/kern/verwerfen': hub.sprache.kern_verwerfen,
                    '/api/sprache/aufnahme/beginnen': hub.sprache.beginnen,
                    '/api/sprache/aufnahme/stueck': hub.sprache.stueck,
                    '/api/sprache/aufnahme/beenden': hub.sprache.beenden,
                    '/api/sprache/aufnahme/loeschen': hub.sprache.loeschen,
                    '/api/sprache/aufnahme/transkribieren': hub.sprache.transkribieren,   # Provider im Hintergrund oder Abschrift von Hand        # der Planungstisch (19.10.2026): Rolle, Werkzeuge des Planens, sonst wie chat_reply
                    '/api/chat/attach': hub.chat_attach,            # read-only
                    '/api/diagnose/explain': uix_diag.explain,      # read-only
                    '/api/diagnose/command': lambda payload: uix_diag.command(hub, payload),      # reads; only `/rebind ja` changes the hardware binding
                    '/api/mission/run': hub.run_mission,
                    '/api/mission/approve': hub.approve_gate_seite,          # G9: Missions-Gate aus der Seite = Klasse H
                    '/api/mission/reject': hub.reject_gate,
                    '/api/switch/request': hub.switch_request,
                    '/api/switch/apply': hub.switch_apply,
                    '/api/cloud/save': hub.cloud_save_seite,                      # Einstellungen schreiben (Captain-Klick, wirkt nach Neustart); base_url nur als Antrag (E2)
                    '/api/cloud/base-url/apply': hub.cloud_base_url_apply,  # nach der Freigabe (Härtung E2)
                    '/api/cloud/models': hub.cloud_models,          # Modellliste beim Anbieter abfragen (auf Klick, nur lesen)
                    '/api/labor/connection': hub.labor_connection,  # KI Labor: Verbindungstest in Schritten (auf Klick)
                    '/api/labor/models-test': hub.labor_model_test, # KI Labor: alle Modelle einmal testen (auf Klick)
                    '/api/vorarbeiter/aktion': hub.vorarbeiter,     # feste Vorarbeiter-Aktionen (Entwurfsfenster)
                    '/api/entwurf/save': hub.entwurf_save,         # Entwurf speichern (nur im Entwurfsordner)
                    '/api/entwurf/read': hub.entwurf_read,
                    '/api/entwurf/list': hub.entwurf_list,
                    '/api/chat/kombi': lambda p: hub._verlauf('kombi', p, hub.chat_kombi(p)),              # Lokal + KI: erst das lokale Modell, dann die Cloud prüft (ein Fenster)
                    '/api/uix/coder/speichern': hub.coder_speichern_antrag,         # App Coder: Speichern nur als Antrag an die Freigaben (coder_speichern.py)
                    '/api/uix/coder/speichern/anwenden': hub.coder_speichern_anwenden_seite,
                    '/api/uix/coder/zustand': hub.coder_zustand_sichern,               # App Coder: kleiner gemerkter Zustand (coder_zustand.py)
                    '/api/uix/coder/verwalten': hub.coder_verwalten_antrag,           # App Coder: neuer Ordner, Umbenennen, Löschen nur als Antrag (coder_verwalten.py)
                    '/api/uix/coder/verwalten/anwenden': hub.coder_verwalten_anwenden_seite,
                    '/api/uix/coder/agent': hub.coder_agent_seite,                      # App Coder: Frage an ein Modell mit Dateikontext, nur Text zurück (coder_agent.py)
                    '/api/uix/coder/agenten': hub.coder_agenten_seite,              # App Coder: eigene Agenten anlegen (coder_agenten.py)
                    '/api/uix/coder/antworten': hub.coder_antworten_seite,         # App Coder: eine Frage im Hintergrund mit Live-Text starten (hinter der Tür) oder stoppen
                    '/api/uix/coder/ketten': hub.coder_ketten_seite,                # App Coder: Kette von Agenten starten oder stoppen (coder_kette.py)
                    '/api/chat/cloud': lambda p: hub._verlauf('cloud', p, hub.chat_cloud(p)),              # Gespräch mit einem Cloud-Modell (Wahl neben Senden); Inhaltsschutz
                    '/api/cloud/key': hub.cloud_key_seite,
                    '/api/cloud/module-model': hub.cloud_module_model_seite,   # welches Modell ein Modul nutzt (KI Labor)                        # Schlüssel verschlüsselt ablegen oder löschen; nie zurückgeben
                    '/api/routing-config/request': hub.routing_request,
                    '/api/routing-config/apply': hub.routing_apply,
                    '/api/model/pick': hub.model_pick,              # opens the file dialog of this PC, reads nothing else
                    '/api/model/browse': hub.model_browse,          # read-only, confined to the model folder
                    '/api/model/inspect': hub.model_inspect,        # read-only
                    '/api/model/add/request': hub.model_add_request,
                    '/api/model/add/apply': hub.model_add_apply,
                    '/api/model/test': hub.model_test,
                    '/api/library/search': hub.library.search,               # read-only
                    '/api/library/read': hub.library.read,                   # read-only, one page
                    '/api/library/text': hub.library.full_text,              # read-only, the whole SKILL.md
                    '/api/library/custom/request': hub.library.custom_request,
                    '/api/library/custom/apply': hub.library.custom_apply,
                    '/api/model/load': hub.load_model,
                    '/api/model/unload': hub.unload_model,
                    '/api/process/stop': hub.stop_process,
                    '/api/job/cancel': hub.cancel_job,
                    '/api/rework/hint': hub.rework_hint,
                    '/api/routing-profile': hub.use_profile,
                }
                fn = routes.get(path)
                if fn is None:
                    self.send_error(404)
                    return
                self._send(200, fn(payload))
            except ValueError as exc:
                self._send(400, {'error': 'bad_request', 'message': FRIENDLY_400.get(str(exc), str(exc)), 'code': str(exc)})     # Härtung 30.10.: `code` immer
            except Exception as exc:
                if not getattr(self, '_abgebrochen', False): self._send(503, {'error': type(exc).__name__, 'message': str(exc)})

    class Server(ThreadingHTTPServer):
        request_queue_size = 64    # Standard 5: eine Seite lädt viele Skripte zugleich; bei mehreren Browsern lehnte Windows Verbindungen ab (29.10.2026)

        def handle_error(self, request, client_address):
            # Härtung 30.10.: eine vom Browser abgebrochene Verbindung ist kein Fehler des Servers – kein Traceback auf stderr
            import socket
            exc = sys.exc_info()[1]
            if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, socket.timeout, TimeoutError)):
                return
            super().handle_error(request, client_address)

    server = Server(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    hub.start_extensions()
    server.desk_stop = threading.Event()          # set when the server stops: open event streams end instead of hanging
    hub.dienste.port = server.server_port                                   # AM4-08: `SEDRA_DESK_PORT` der Dienste
    for c, t in client_tokens.items():
        uix_clients.write(hub.project_root, c, t, server.server_port)
    _close = server.server_close

    def server_close():
        server.desk_stop.set()
        for c in client_tokens:
            uix_clients.remove(hub.project_root, c)
        _close()
    server.server_close = server_close
    return server, 'http://127.0.0.1:' + str(server.server_port) + '/#' + token


# macOS app bundles and the usual Linux names; the same app-mode arguments work for all Chromium-based browsers.
POSIX_BROWSERS = ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
                  '/Applications/Chromium.app/Contents/MacOS/Chromium', '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser')
POSIX_BROWSER_NAMES = ('google-chrome', 'google-chrome-stable', 'microsoft-edge', 'chromium', 'chromium-browser', 'brave-browser')


def open_app_window(url):
    """Start SEDRA's UIX as its own window (the integrated uix_window capability: Edge/Chrome in app mode). The capability only builds the
    argument list and refuses any URL but SEDRA's own loopback UIX; starting the process is done here. Returns the process, or None."""
    import os, shutil, subprocess, sys, tempfile
    from .capabilities.uix_window import browser_candidates, pick_browser, window_argv
    if sys.platform == 'win32':
        # Windows upper-cases the names in os.environ, the capability looks them up as Windows documents them.
        env = {n: os.environ.get(n, '') for n in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA')}
        browser = pick_browser(browser_candidates(env), os.path.isfile)
    else:
        browser = pick_browser(POSIX_BROWSERS, os.path.isfile) or next((p for p in map(shutil.which, POSIX_BROWSER_NAMES) if p), None)
    if not browser:
        return None
    profile = str(Path(tempfile.gettempdir()) / 'sedra-uix-window-profile')    # its own profile: the normal browser profile stays untouched
    return subprocess.Popen(window_argv(browser, url, profile))


def choose_start_shell(hub, shell):
    """START_SEDRA <id> oder START_SEDRA --uebersicht: die Shell nur für diesen Start. `None` = wie in uix.yaml.
    Eine unbekannte Shell ist ein Fehler mit Satz, kein stiller Rückfall – der Captain wollte genau diese."""
    if not shell:
        return None
    available = sorted(hub.gateway.shells())
    if shell not in available:
        raise ValueError(f'Die Oberfläche „{shell}“ gibt es nicht. Vorhanden: {", ".join(available)}.')
    hub.gateway.registry.shell_override = shell
    return shell


FRIENDLY_400 = {      # code -> sentence for the Captain; `code` keeps the code
    'unknown_decision': 'Diese Frage ist nicht mehr offen: sie wurde schon beantwortet oder hat sich erledigt. Die Liste zeigt den aktuellen Stand.',
    'way_not_offered': 'Diese Antwort bietet die Frage nicht an. Die Liste zeigt, was möglich ist.',
    'request_too_large': 'Die Anfrage ist zu groß (höchstens 1 MiB).',
    'bad_content_length': 'Die Länge der Anfrage ist nicht lesbar.',
    'captain_approval_required': 'Dafür fehlt die Freigabe des Captains – erst im Posteingang entscheiden.',
    'captain_approval_invalid': 'Die Freigabe passt nicht mehr zu dieser Änderung (Einmal-Token verbraucht oder Inhalt geändert) – bitte neu beantragen.',
    'unknown_shell': 'Diese Oberfläche gibt es nicht im Paket.',
    'module_changed_since_the_request': 'Das Modul hat sich seit dem Antrag geändert – bitte neu beantragen.',
    'binding_stale': 'Der Stand hat sich seit dem Antrag geändert – nichts wurde angewendet; bitte neu beantragen.',
    # Harness (A6, 1.11.): die Codes aus harness/api.py und harness/sitzung.py als Sätze
    'antwort_laeuft': 'In dieser Sitzung läuft noch eine Antwort – erst abwarten oder stoppen.',
    'zu_viele_antworten': 'Es laufen schon zu viele Antworten gleichzeitig – eine davon abwarten oder stoppen.',
    'karte_offen': 'Erst die offene Freigabe-Karte entscheiden – dann geht es weiter.',
    'text_required': 'Die Nachricht ist leer oder zu lang (höchstens 8 000 Zeichen).',
    'titel_leer': 'Der Titel darf nicht leer sein.',
    'projekt_unbekannt': 'Dieses Projekt gibt es nicht (mehr) – die Projektwahl zeigt den Stand.',
    'sitzung_unbekannt': 'Diese Sitzung gibt es nicht (mehr).',
    'karte_schon_beantwortet': 'Diese Karte ist schon beantwortet.',
    'weg_unbekannt': 'Diese Antwort gibt es für eine Karte nicht.',
    'erlaubnis_unbekannt': 'Diese Erlaubnis ist schon zurückgenommen.',
    'zweck_fehlt': 'Eine Aufgabe braucht einen Zweck (einen Satz, warum).',
    'entwurf_unveraendert': 'Der Entwurf ist derselbe wie der geltende Katalog – nichts zu beantragen.',
    'grenze_unveraendert': 'Die Grenze ist schon so eingestellt.',
    'keine_datei_des_captains': 'Es gibt keine eigene Katalog-Datei – die Vorlage gilt schon.',
    'vorgabe_fehlt: rezept_standard oder projekt_standard': 'Keine Vorgabe angegeben.',
}
# S7 (Harness Stufe 3, Härtung 30.10.): aus einem Harness-Prozess (befehl, Lauf) darf keine Entscheidung über ein Gate kommen – auf keinem Weg
HERKUNFT_WEGE = re.compile(r'/api/(?:decisions/answer|freigabe/bestaetigen|mission/(?:approve|reject)|actions|update/uebernehmen|model/(?:load|unload)|[a-z0-9_/-]+/apply)')   # A2 (1.11.): auch Modelle


def serve(project_root: Path, architecture_root: Path, port=0, open_browser=False, window=False, shell=None):
    hub = UIXHub(project_root, architecture_root)
    server = None
    try:
        try:
            chosen = choose_start_shell(hub, shell)
        except ValueError as exc:
            print(str(exc), flush=True)
            return 4
        server, url = make_server(hub, port)
        hub.poller.start()      # scheduler's step runs with the desk poller, not the browser
        print('SEDRA Desktop (UIX):', url, flush=True)
        if chosen:
            print(f'Oberfläche für diesen Start: {chosen} (die Wahl in uix.yaml bleibt unverändert).', flush=True)
        print('Loopback-only. Captain gates remain enforced by the runtime.', flush=True)
        if window:
            proc = open_app_window(url)
            if proc is None:
                print('Kein Edge, Chrome oder Chromium gefunden: die Oberfläche öffnet im Standardbrowser. Beenden mit Strg+C (macOS: ctrl+C) im Terminal.', flush=True)
                webbrowser.open(url)
            else:
                def stop_with_window():
                    proc.wait()      # the window was closed
                    server.shutdown()
                threading.Thread(target=stop_with_window, daemon=True).start()
        elif open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass
        return 0
    finally:
        # Failures while choosing a shell, binding a port, or starting the
        # poller must not leave the runtime or an allocated socket alive.
        try:
            hub.close()
        finally:
            if server is not None:
                server.server_close()


def main(argv=None):
    p = argparse.ArgumentParser(prog='sedra-uix')
    p.add_argument('--root', default='.')
    p.add_argument('--architecture', required=True)
    p.add_argument('--port', type=int, default=0)
    p.add_argument('--open', action='store_true')
    p.add_argument('--window', action='store_true', help='open the UIX as its own window (Edge/Chrome app mode); closing the window stops the server')
    p.add_argument('--shell', help='start in this shell (this start only; uix.yaml stays)')
    args = p.parse_args(argv)
    return serve(Path(args.root), Path(args.architecture), args.port, args.open, args.window, shell=args.shell) or 0


if __name__ == '__main__':
    raise SystemExit(main())
