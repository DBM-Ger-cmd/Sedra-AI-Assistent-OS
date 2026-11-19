"""App Coder: Agenten-Anbindung. Eingabe, Dateikontext mit Sperrliste, lokale und Cloud-Wege (ohne echtes Modell, mit Attrappen),
Audit ohne Text, nur Antworten (kein Schreibweg)."""
import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from host_isolation import setUpModule, tearDownModule  # noqa: F401

from sedra_runtime import coder_agent as ca
from sedra_runtime.uix_server import UIXHub, make_server

ARCH = Path(__file__).resolve().parents[2] / "architecture/SEDRA_Architecture_v1.17_RUNTIME_SYNC"


class Rein(unittest.TestCase):
    def gut(self, **kw):
        p = {"projekt": "PRJ-1", "text": "Was macht main?", "dateien": ["src/main.py"]}
        p.update(kw)
        return p

    def test_pruefe_normalfall_und_standard(self):
        p = ca.pruefe(self.gut())
        self.assertEqual((p["route"], p["modus"], p["dateien"]), ("lokal", "plan", ["src/main.py"]))

    def test_pruefe_ohne_projekt_nur_ohne_dateien(self):
        p = ca.pruefe(self.gut(projekt="", dateien=[]))
        self.assertEqual((p["projekt"], p["dateien"]), ("", []))
        with self.assertRaises(ValueError):
            ca.pruefe(self.gut(projekt="", dateien=["src/main.py"]))

    def test_pruefe_lehnt_schlechtes_ab(self):
        for kw in ({"text": ""}, {"text": "x" * 12001}, {"route": "mond"}, {"modus": "zerstoere"}, {"projekt": "a/b"}, {"projekt": ""},
                   {"dateien": ["a"] * 6}, {"dateien": [1]}, {"dateien": "a"}, {"history": [{"role": "system", "content": "x"}]},
                   {"route": "cloud"}, {"route": "cloud", "provider": "NVIDIA!", "model": "m"}, {"route": "cloud", "provider": "nvidia", "model": ""}):
            with self.assertRaises(ValueError, msg=str(kw)):
                ca.pruefe(self.gut(**kw))
        with self.assertRaises(ValueError):
            ca.pruefe("kein dict")

    def test_langer_verlauf_wird_von_vorn_gekuerzt(self):
        verlauf = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"{i}" * 6000} for i in range(8)]
        p = ca.pruefe(self.gut(history=verlauf))
        self.assertLessEqual(sum(len(h["content"]) for h in p["history"]), ca.VERLAUF_GESAMT)
        self.assertTrue(p["history"][-1]["content"].startswith("7"), "die neuesten Beiträge bleiben")
        self.assertLess(len(p["history"]), 8)

    def test_kontext_sperrliste_binaer_gross_kuerzung(self):
        daten = {"a.py": {"inhalt": "x" * 9000}, "b.bin": {"binary": True}, "c.txt": {"too_large": True}, "d.md": {"inhalt": "hallo"}}

        def lese(pfad):
            if pfad == "weg.py":
                raise ValueError("nope")
            return daten[pfad]
        text, belegt, aus = ca.kontext([".env", "a.py", "b.bin", "c.txt", "d.md", "weg.py", "local_config/x.yaml"], lese)
        self.assertEqual([b["pfad"] for b in belegt], ["a.py", "d.md"])
        self.assertTrue(belegt[0]["gekuerzt"])
        self.assertEqual(belegt[0]["zeichen"], ca.DATEI_ZEICHEN)
        self.assertEqual({a["pfad"]: a["grund"] for a in aus},
                         {".env": "gesperrt", "b.bin": "binaer", "c.txt": "zu_gross", "weg.py": "nicht_lesbar", "local_config/x.yaml": "gesperrt"})
        self.assertIn("hallo", text)

    def test_kontext_gesamtgrenze(self):
        _, belegt, aus = ca.kontext(["a", "b", "c", "d", "e"], lambda p: {"inhalt": "y" * ca.DATEI_ZEICHEN})
        self.assertLessEqual(sum(b["zeichen"] for b in belegt), ca.GESAMT_ZEICHEN)
        self.assertTrue(aus and all(a["grund"] == "kein_platz" for a in aus))

    def test_nachrichten_form(self):
        p = ca.pruefe(self.gut(modus="act", history=[{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]))
        m = ca.nachrichten(p, "--- Datei: x ---\ncode")
        self.assertEqual([x["role"] for x in m], ["system", "user", "assistant", "user"])
        self.assertIn("Modus Act", m[0]["content"])
        self.assertTrue(m[-1]["content"].endswith("Was macht main?"))
        self.assertIn("code", m[-1]["content"])

    def test_modelle_nur_bereite_und_keine_schluessel(self):
        view = {"enabled": True, "providers": [
            {"id": "nvidia", "enabled": True, "status": "bereit", "default_model": "m1", "key": "gespeichert"},
            {"id": "openai", "enabled": True, "status": "nicht bereit", "default_model": "m2"},
            {"id": "aus", "enabled": False, "status": "aus", "default_model": "m3"}]}
        out = ca.modelle(view, [{"identifier": "qwen"}])
        self.assertEqual(out["cloud"]["anbieter"], [{"id": "nvidia", "modell": "m1"}])
        self.assertEqual(out["lokal"], {"bereit": True, "modell": "qwen", "geladen": ["qwen"]})
        self.assertNotIn("gespeichert", json.dumps(out))
        self.assertEqual(ca.modelle({"enabled": False, "providers": view["providers"]}, [])["cloud"], {"an": False, "anbieter": []})
        self.assertFalse(ca.modelle(view, [])["lokal"]["bereit"])


class FalschesModell:
    """Attrappe für rt.control: merkt sich die Anfragen, antwortet fest."""

    def __init__(self, antwort="Antwort aus dem Test"):
        self.antwort, self.gesehen = antwort, []

    def execute(self, mission, request):
        self.gesehen.append(request)
        return {"status": "completed", "model_result": {"content": self.antwort}}


class Hub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hub = UIXHub(Path(self.tmp.name) / "project", ARCH)
        self.addCleanup(self.hub.close)
        self.pid = self.hub.new_project({"name": "Agent"})["project_id"]
        ws = self.hub.runtime.filesystem_tool._resolve(self.hub.projects.get(self.pid)["workspace_path"])
        (ws / "main.py").write_text("GEHEIME_FRAGE = 1\nprint(GEHEIME_FRAGE)\n", encoding="utf-8")
        (ws / ".env").write_text("TOKEN=geheim\n", encoding="utf-8")
        self.rt = self.hub.runtime

    def modell_da(self, antwort="Antwort aus dem Test"):
        class Server:
            def loaded_models(self):
                return [{"identifier": "test-modell"}]
        self.rt.llama_server = Server()
        self.rt.control = FalschesModell(antwort)
        return self.rt.control

    def frage(self, **kw):
        p = {"projekt": self.pid, "text": "Erkläre main", "dateien": ["main.py", ".env"]}
        p.update(kw)
        return self.hub.coder_agent(p)

    def test_lokal_antwort_kontext_und_sperrliste(self):
        ctl = self.modell_da()
        out = self.frage()
        self.assertEqual((out["status"], out["antwort"], out["modell"], out["route"]), ("completed", "Antwort aus dem Test", "test-modell", "lokal"))
        self.assertEqual([k["pfad"] for k in out["kontext"]], ["main.py"])
        self.assertEqual(out["ausgelassen"], [{"pfad": ".env", "grund": "gesperrt"}])
        gesendet = json.dumps(ctl.gesehen[0]["messages"])
        self.assertIn("GEHEIME_FRAGE", gesendet)
        self.assertNotIn("TOKEN=geheim", gesendet)
        self.assertNotIn("tools", ctl.gesehen[0], "das Modell bekommt keine Werkzeuge: nur Text")

    def test_kein_modell_geladen(self):
        class Leer:
            def loaded_models(self):
                return []
        self.rt.llama_server = Leer()
        self.assertEqual(self.frage()["status"], "no_model")

    def test_leere_antwort_ist_ein_fehler(self):
        self.modell_da("   ")
        out = self.frage()
        self.assertEqual((out["status"], out["gruende"]), ("failed", ["model_answer_empty"]))

    def test_cloud_unbekannter_anbieter(self):
        with self.assertRaises(ValueError):
            self.frage(route="cloud", provider="gibtsnicht", model="m")

    def test_cloud_weg_gibt_text_zurueck_und_inhaltsschutz_stoppt(self):
        from sedra_runtime import labor
        gesehen = {}

        def falsch(cfg, pid, model, messages, environ=None, key_store=None, audit=None, max_tokens=None):
            gesehen.update(pid=pid, model=model, messages=messages, max_tokens=max_tokens)
            return {"status": "completed", "reply": "Cloud sagt hallo", "provider": pid, "model": model}
        alt = labor.cloud_chat
        labor.cloud_chat = falsch
        self.addCleanup(setattr, labor, "cloud_chat", alt)
        self.hub._labor_provider = lambda payload: ({}, payload["provider"])
        out = self.frage(route="cloud", provider="nvidia", model="m1")
        self.assertEqual((out["status"], out["antwort"], out["anbieter"]), ("completed", "Cloud sagt hallo", "nvidia"))
        self.assertNotIn("TOKEN=geheim", json.dumps(gesehen["messages"]))
        self.assertEqual(gesehen["max_tokens"], ca.ANTWORT_TOKEN)
        labor.cloud_chat = lambda *a, **k: {"status": "blocked", "reasons": ["SG_PERSONAL_CLOUD"], "provider": "nvidia", "model": "m1"}
        out = self.frage(route="cloud", provider="nvidia", model="m1")
        self.assertEqual((out["status"], out["gruende"]), ("blocked", ["SG_PERSONAL_CLOUD"]))
        self.assertNotIn("antwort", out)

    def test_cloud_fehler_ist_eine_antwort_mit_grund_und_das_zeitlimit_waechst_mit_den_token(self):
        from sedra_runtime import labor
        from sedra_runtime.models.base import ModelAdapterError
        gesehen = []

        def falsch(cfg, pid, model, messages, environ=None, key_store=None, audit=None, max_tokens=None):
            gesehen.append(cfg["providers"][pid]["timeout_s"])
            raise ModelAdapterError("cloud_api_error:TimeoutError")
        alt = labor.cloud_chat
        labor.cloud_chat = falsch
        self.addCleanup(setattr, labor, "cloud_chat", alt)
        self.hub._labor_provider = lambda payload: ({"providers": {"nvidia": {"timeout_s": 60}}}, payload["provider"])
        out = self.frage(route="cloud", provider="nvidia", model="m1", dateien=[], max_token=3000)
        self.assertEqual((out["status"], out["gruende"]), ("failed", ["cloud_api_error:TimeoutError"]))
        self.assertEqual(gesehen, [260], "60 s plus 3000 Token / 15; die Einstellung des Captains wird nur für diesen Aufruf angehoben")
        self.frage(route="cloud", provider="nvidia", model="m1", dateien=[], max_token=600)
        self.assertEqual(gesehen[-1], 100)
        self.frage(route="cloud", provider="nvidia", model="m1", dateien=[], max_token=3000, zeitlimit=900)
        self.assertEqual(gesehen[-1], 900, "ein festes Zeitlimit des Agenten gilt, auch über der Automatik")
        self.frage(route="cloud", provider="nvidia", model="m1", dateien=[], max_token=3000, zeitlimit=45)
        self.assertEqual(gesehen[-1], 45, "und auch darunter: der Captain bestimmt es")
        a = self.agent(route="cloud", provider="nvidia", model="m1", projekt="", zeitlimit=600)
        self.assertEqual(a["zeitlimit"], 600)
        self.hub.coder_agent({"agent": a["id"], "text": "hi", "dateien": []})
        self.assertEqual(gesehen[-1], 600, "das Zeitlimit des Agenten kommt aus seiner Einstellung")

    def test_kette_wiederholt_nach_voruebergehendem_cloud_fehler(self):
        from sedra_runtime import labor
        from sedra_runtime.models.base import ModelAdapterError
        aufrufe = []

        def falsch(cfg, pid, model, messages, environ=None, key_store=None, audit=None, max_tokens=None):
            aufrufe.append(1)
            if len(aufrufe) == 1:
                raise ModelAdapterError("cloud_api_error:TimeoutError")
            return {"status": "completed", "reply": "Jetzt geht es", "provider": pid, "model": model}
        alt = labor.cloud_chat
        labor.cloud_chat = falsch
        self.addCleanup(setattr, labor, "cloud_chat", alt)
        self.hub._labor_provider = lambda payload: ({"providers": {"nvidia": {}}}, payload["provider"])
        self.hub.KETTE_TAKT_S = 0.01
        a = self.agent(name="Cloud", route="cloud", provider="nvidia", model="m1")
        k = self.kette_warten(self.hub.coder_ketten_neu({"schritte": [a["id"]], "aufgabe": "x"})["kette"]["id"])
        self.assertEqual((k["status"], k["ergebnis"], len(aufrufe)), ("fertig", "Jetzt geht es", 2))

    def test_audit_ohne_frage_und_dateitext(self):
        self.modell_da()
        self.frage(text="Sehr eigene Frage XYZ")
        log = Path(self.rt.audit.path).read_text(encoding="utf-8")
        zeilen = [z for z in log.splitlines() if "CODER_AGENT" in z]
        self.assertEqual(len(zeilen), 1)
        for verboten in ("XYZ", "GEHEIME_FRAGE", "Antwort aus dem Test"):
            self.assertNotIn(verboten, zeilen[0])

    def test_modelle_zeigt_lokal(self):
        self.modell_da()
        out = self.hub.coder_modelle()
        self.assertEqual(out["lokal"]["modell"], "test-modell")

    def test_modelle_nennt_sedra_rollen_mit_empfehlung(self):
        rollen = {r["id"]: r for r in self.hub.coder_modelle()["rollen"]}
        self.assertIn("pruefer", rollen)
        self.assertEqual(rollen["pruefer"]["vorgabe"]["rolle"], "pruefer")
        self.assertIn("bauagent", rollen["pruefer"]["unabhaengig_von"])
        self.assertEqual(rollen["pruefer"]["empfohlen"]["rezept"], "verifier.llama_gemma")
        self.assertNotIn("system", rollen["pruefer"], "der Rollentext bleibt auf dem Server")

    def agent(self, **kw):
        eingabe = {"name": "A", "route": "lokal", "projekt": self.pid}
        eingabe.update(kw)
        return self.hub.coder_agenten_neu(eingabe)["agent"]

    def test_agent_antwortet_mit_rolle_optionen_und_merkt_verlauf(self):
        ctl = self.modell_da("Plan steht")
        a = self.agent(vorlage="pruefer", rolle="pruefer", anweisung="nur Belege", temperatur=0.1, max_token=800)
        out = self.hub.coder_agent({"agent": a["id"], "text": "Prüfe main", "dateien": ["main.py"]})
        self.assertEqual(out["status"], "completed")
        gesehen = ctl.gesehen[0]
        system = gesehen["messages"][0]["content"]
        self.assertIn("SEDRA-Rolle", system)
        self.assertIn("Rolle Prüfer", system)
        self.assertIn("nur Belege", system)
        self.assertEqual((gesehen["temperature"], gesehen["max_tokens"]), (0.1, 800))
        verlauf = self.hub.coder_agenten_lesen()["agenten"][0]["verlauf"]
        self.assertEqual([h["role"] for h in verlauf], ["user", "assistant"])

    def test_austausch_leitet_weiter_und_legt_post_ab(self):
        ctl = self.modell_da("Antwort von B")
        a, b = self.agent(name="Planer"), self.agent(name="Coder")
        out = self.hub.coder_agenten_neu({"id": a["id"], "an": b["id"], "weiterleiten": True, "text": "Schritt 1 umsetzen"})
        self.assertEqual(out["antwort"]["antwort"], "Antwort von B")
        self.assertIn("Nachricht von Agent „Planer“", json.dumps(ctl.gesehen[0]["messages"], ensure_ascii=False))
        agenten = {x["id"]: x for x in self.hub.coder_agenten_lesen()["agenten"]}
        self.assertEqual((agenten[a["id"]]["post"], agenten[b["id"]]["post"]), (1, 0))
        self.assertEqual(len(agenten[b["id"]]["verlauf"]), 2, "der Empfänger hat die Nachricht und seine Antwort im Verlauf")
        # die nächste Frage des Absenders bekommt den Post vorangestellt; danach ist er zugestellt
        self.hub.coder_agent({"agent": a["id"], "text": "Wie weiter?", "dateien": []})
        frage = ctl.gesehen[-1]["messages"][-1]["content"]
        self.assertIn("Rückmeldungen anderer Agenten", frage)
        self.assertIn("Antwort von B", frage)
        self.assertTrue(frage.endswith("Wie weiter?"))
        self.assertEqual({x["id"]: x["post"] for x in self.hub.coder_agenten_lesen()["agenten"]}[a["id"]], 0)

    def kette_warten(self, kid, bis=("fertig", "fehler", "abgebrochen", "nicht_uebernommen"), sek=10):
        ende = time.monotonic() + sek
        while time.monotonic() < ende:
            k = {x["id"]: x for x in self.hub.coder_ketten_lesen()["ketten"]}[kid]
            if k["status"] in bis:
                return k
            time.sleep(0.02)
        self.fail("Kette endet nicht: " + json.dumps(k, ensure_ascii=False)[:400])

    def test_kette_planer_coder_pruefer_end_zu_ende(self):
        class Folge:
            def __init__(self, antworten):
                self.rest, self.gesehen = list(antworten), []

            def execute(self, mission, request):
                self.gesehen.append(request)
                return {"status": "completed", "model_result": {"content": self.rest.pop(0)}}

        class Server:
            def loaded_models(self):
                return [{"identifier": "test-modell"}]
        self.rt.llama_server = Server()
        self.rt.control = ctl = Folge(["Plan: eine Funktion", "def f(): pass", "Gut. URTEIL: ÜBERNEHMEN"])
        p = self.agent(name="Planer", rolle="planer")
        c = self.agent(name="Coder", rolle="coder")
        r = self.agent(name="Prüfer", rolle="pruefer", vorlage="pruefer")
        start = self.hub.coder_ketten_neu({"schritte": [p["id"], c["id"], r["id"]], "aufgabe": "Baue f"})["kette"]
        k = self.kette_warten(start["id"])
        self.assertEqual((k["status"], k["urteil"], k["runden"], k["namen"]), ("fertig", "uebernehmen", 0, ["Planer", "Coder", "Prüfer"]))
        self.assertEqual([e["name"] for e in k["protokoll"]], ["Planer", "Coder", "Prüfer"])
        self.assertEqual(k["ergebnis"], "Gut. URTEIL: ÜBERNEHMEN")
        text = json.dumps(ctl.gesehen[1]["messages"], ensure_ascii=False)
        self.assertIn("Nachricht von Agent „Planer“", text)
        self.assertIn("Plan: eine Funktion", text)
        agenten = {x["id"]: x for x in self.hub.coder_agenten_lesen()["agenten"]}
        self.assertTrue(all(len(agenten[a["id"]]["verlauf"]) == 2 for a in (p, c, r)), "jeder Agent hat die Frage und seine Antwort im Verlauf")
        log = Path(self.rt.audit.path).read_text(encoding="utf-8")
        self.assertEqual(len([z for z in log.splitlines() if "CODER_KETTE" in z]), 1)
        self.assertNotIn("Baue f", log)

    def test_manager_plant_verbindet_und_wertet_aus(self):
        class Folge:
            def __init__(self, antworten):
                self.rest, self.gesehen = list(antworten), []

            def execute(self, mission, request):
                self.gesehen.append(request)
                return {"status": "completed", "model_result": {"content": self.rest.pop(0)}}

        class Server:
            def loaded_models(self):
                return [{"identifier": "test-modell"}]
        plan = '```json\n{"schritte": ["Planer", "Coder"], "runden": 0, "begruendung": "zwei genügen"}\n```'
        self.rt.llama_server = Server()
        self.rt.control = ctl = Folge([plan, "Plan steht", "Code steht", "ENTSCHEIDUNG: FERTIG\nAuftrag erledigt."])
        m = self.agent(name="Manager", vorlage="manager")
        p = self.agent(name="Planer", rolle="planer")
        c = self.agent(name="Coder", rolle="coder", model="cloud-modell-aus", route="lokal")
        self.hub.coder_agenten_neu({"id": c["id"], "model": ""})          # der Coder läuft auf dem geladenen Modell
        start = self.hub.coder_ketten_neu({"manager": m["id"], "aufgabe": "Baue f"})["kette"]
        self.assertEqual((start["manager"], start["phase"]), ("Manager", "planung"))
        k = self.kette_warten(start["id"])
        self.assertEqual((k["status"], k["phase"], k["zusammenfassung"]), ("fertig", "fertig", "Auftrag erledigt."))
        self.assertEqual(k["plan"], {"namen": ["Planer", "Coder"], "begruendung": "zwei genügen"})
        self.assertEqual(k["namen"], ["Planer", "Coder"])
        self.assertEqual(k["ergebnis"], "Code steht")
        self.assertEqual([e["name"] for e in k["protokoll"]], ["Manager", "Planer", "Coder", "Manager"])
        plan_frage = json.dumps(ctl.gesehen[0]["messages"], ensure_ascii=False)
        self.assertIn("Planer (Rolle planer", plan_frage)
        self.assertIn("Modell lokal test-modell, bereit", plan_frage)
        self.assertNotIn("- Manager (", plan_frage)
        log = Path(self.rt.audit.path).read_text(encoding="utf-8")
        self.assertIn('"manager": true', [z for z in log.splitlines() if "CODER_KETTE" in z][0])
        with self.assertRaises(ValueError):
            self.hub.coder_ketten_neu({"manager": "CA-00000000", "aufgabe": "x"})
        with self.assertRaises(ValueError):
            self.hub.coder_ketten_neu({"manager": m["id"], "aufgabe": ""})

    def test_manager_stellt_zwei_mitarbeiter_ein_auf_seinem_modell(self):
        class Folge:
            def __init__(self, antworten):
                self.rest, self.gesehen = list(antworten), []

            def execute(self, mission, request):
                self.gesehen.append(request)
                return {"status": "completed", "model_result": {"content": self.rest.pop(0)}}

        class Server:
            def loaded_models(self):
                return [{"identifier": "test-modell"}]
        plan = ('```json\n{"schritte": ["Entwickler", "Kontrolle"], "runden": 0, "begruendung": "zwei neue",'
                ' "einstellen": [{"name": "Entwickler", "rolle": "coder", "anweisung": "Nur eine Datei index.html"}, {"name": "Kontrolle", "rolle": "pruefer"}]}\n```')
        self.rt.llama_server = Server()
        self.rt.control = ctl = Folge([plan, "<html>Seite</html>", "Gut. URTEIL: ÜBERNEHMEN", "ENTSCHEIDUNG: FERTIG\nSeite ist fertig."])
        m = self.agent(name="Chef", vorlage="manager", route="lokal", model="test-modell")
        k = self.kette_warten(self.hub.coder_ketten_neu({"manager": m["id"], "aufgabe": "Baue eine Seite"})["kette"]["id"])
        self.assertEqual((k["status"], k["zusammenfassung"], k["namen"]), ("fertig", "Seite ist fertig.", ["Entwickler", "Kontrolle"]))
        self.assertEqual(k["ergebnis"], "Gut. URTEIL: ÜBERNEHMEN")
        agenten = {a["name"]: a for a in self.hub.coder_agenten_lesen()["agenten"]}
        self.assertEqual(sorted(agenten), ["Chef", "Entwickler", "Kontrolle"], "die eingestellten Agenten bleiben bestehen")
        e = agenten["Entwickler"]
        self.assertEqual((e["rolle"], e["anweisung"], e["max_token"], e["route"], e["model"]), ("coder", "Nur eine Datei index.html", 6000, "lokal", "test-modell"))
        self.assertEqual((agenten["Kontrolle"]["rolle"], agenten["Kontrolle"]["max_token"]), ("pruefer", 1500))
        self.assertIn("Nur eine Datei index.html", json.dumps(ctl.gesehen[1]["messages"], ensure_ascii=False), "die Anweisung des Managers steht im Systemtext des Mitarbeiters")
        self.assertIn("einstellung", [e["art"] for e in k["protokoll"]])

    def test_agent_mit_eigenem_lokalen_modell_nur_wenn_geladen(self):
        self.modell_da("Antwort")
        a = self.agent(model="anderes-modell")
        out = self.hub.coder_agent({"agent": a["id"], "text": "hi", "dateien": []})
        self.assertEqual((out["status"], out["modell"]), ("model_not_loaded", "anderes-modell"))
        b = self.agent(model="TEST-Modell")            # Groß/klein zählt nicht
        self.assertEqual(self.hub.coder_agent({"agent": b["id"], "text": "hi", "dateien": []})["status"], "completed")
        self.assertEqual(self.hub.coder_modelle()["lokal"]["geladen"], ["test-modell"])

    def test_kette_wartet_auf_modell_und_endet_mit_grund(self):
        self.modell_da()
        self.hub.KETTE_WARTEN_S, self.hub.KETTE_TAKT_S = 0.3, 0.05
        a = self.agent(name="A", model="nicht-da")
        kid = self.hub.coder_ketten_neu({"schritte": [a["id"]], "aufgabe": "x"})["kette"]["id"]
        gesehen = set()
        ende = time.monotonic() + 5
        while time.monotonic() < ende:
            k = {x["id"]: x for x in self.hub.coder_ketten_lesen()["ketten"]}[kid]
            gesehen.add(k["wartet"])
            if k["status"] != "laeuft":
                break
            time.sleep(0.02)
        self.assertIn("nicht-da", gesehen, "die Oberfläche kann zeigen, auf welches Modell gewartet wird")
        self.assertEqual((k["status"], k["grund"]), ("fehler", "model_not_loaded"))

    def test_kette_eine_zugleich_und_stopp(self):
        freigabe = threading.Event()

        class Haengt:
            def execute(self, mission, request):
                freigabe.wait(5)
                return {"status": "completed", "model_result": {"content": "ok"}}

        class Server:
            def loaded_models(self):
                return [{"identifier": "test-modell"}]
        self.rt.llama_server, self.rt.control = Server(), Haengt()
        self.addCleanup(freigabe.set)
        a, b = self.agent(name="A"), self.agent(name="B")
        kid = self.hub.coder_ketten_neu({"schritte": [a["id"], b["id"]], "aufgabe": "x"})["kette"]["id"]
        with self.assertRaises(ValueError):
            self.hub.coder_ketten_neu({"schritte": [a["id"]], "aufgabe": "y"})
        self.hub.coder_ketten_neu({"id": kid, "stopp": True})
        freigabe.set()
        k = self.kette_warten(kid)
        self.assertEqual(k["status"], "abgebrochen")
        with self.assertRaises(ValueError):
            self.hub.coder_ketten_neu({"id": "CK-00000000", "stopp": True})
        with self.assertRaises(ValueError):
            self.hub.coder_ketten_neu({"schritte": ["CA-00000000"], "aufgabe": "x"})

    def test_austausch_fehler_und_ohne_rueckgabe(self):
        self.modell_da()
        a, b = self.agent(name="A"), self.agent(name="B")
        for bad in ({"id": a["id"], "an": a["id"]}, {"id": a["id"], "an": "CA-00000000"}, {"id": a["id"], "an": b["id"], "text": ""}):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.hub.coder_agenten_neu({**bad, "weiterleiten": True, **({"text": "x"} if "text" not in bad else {})})
        self.hub.coder_agenten_neu({"id": a["id"], "an": b["id"], "weiterleiten": True, "text": "hallo", "zurueck": False})
        self.assertEqual({x["id"]: x["post"] for x in self.hub.coder_agenten_lesen()["agenten"]}[a["id"]], 0)


class Http(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hub = UIXHub(Path(self.tmp.name) / "project", ARCH)
        self.addCleanup(self.hub.close)
        self.pid = self.hub.new_project({"name": "Http"})["project_id"]
        server, url = make_server(self.hub)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port, self.token = server.server_port, url.split("#")[1]

    def senden(self, methode, pfad, body=None, werkzeug="coder"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            kopf = {"X-SEDRA-Token": self.token, "Content-Type": "application/json"}
            if werkzeug:
                kopf["X-SEDRA-Tool"] = werkzeug
            c.request(methode, pfad, json.dumps(body) if body is not None else None, kopf)
            r = c.getresponse()
            return r.status, r.read().decode("utf-8")
        finally:
            c.close()

    def test_modelle_get_und_agent_post_ueber_das_gate(self):
        status, text = self.senden("GET", "/api/uix/coder/modelle")
        self.assertEqual(status, 200)
        self.assertIn("lokal", text)
        status, text = self.senden("POST", "/api/uix/coder/agent", {"projekt": self.pid, "text": "hi", "dateien": []})
        self.assertEqual(status, 200)
        self.assertIn(json.loads(text)["status"], ("no_model", "completed", "failed"))

    def test_agent_anlegen_wie_die_ide_es_sendet(self):
        """Genau der Körper, den das Formular der IDE schickt (Cloud-Weg, Standardwerte), über das Gate des Coder-Werkzeugs."""
        body = {"name": "Agent 1", "route": "cloud", "provider": "nvidia", "model": "google/gemma-4-31b-it", "projekt": "",
                "rolle": "allgemein", "anweisung": "", "temperatur": 0.3, "max_token": 1500, "vorlage": ""}
        status, text = self.senden("POST", "/api/uix/coder/agenten", body)
        self.assertEqual(status, 200, text)
        agent = json.loads(text)["agent"]
        self.assertEqual((agent["name"], agent["route"], agent["provider"], agent["model"], agent["projekt"]), ("Agent 1", "cloud", "nvidia", "google/gemma-4-31b-it", ""))
        status, text = self.senden("GET", "/api/uix/coder/agenten")
        self.assertEqual((status, [a["id"] for a in json.loads(text)["agenten"]]), (200, [agent["id"]]))
        lokal = dict(body, route="lokal", provider="", model="qwen3.5-9b-mtp", name="Agent 2", vorlage="pruefer", rolle="pruefer")
        status, text = self.senden("POST", "/api/uix/coder/agenten", lokal)
        self.assertEqual(status, 200, text)
        self.assertEqual(self.senden("GET", "/api/uix/coder/ketten")[0], 200)
        self.assertEqual(self.senden("POST", "/api/uix/coder/agenten", dict(body, route="mond"))[0], 400)
        self.assertEqual(self.senden("POST", "/api/uix/coder/agenten", body, werkzeug="anderes")[0], 403)

    def test_fremdes_werkzeug_und_schlechte_eingabe(self):
        self.assertEqual(self.senden("POST", "/api/uix/coder/agent", {"projekt": self.pid, "text": "hi"}, werkzeug="anderes")[0], 403)
        status, _ = self.senden("POST", "/api/uix/coder/agent", {"projekt": self.pid, "text": ""})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
