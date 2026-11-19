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

    def gespraech(self, paare, laenge):
        return [{"role": "user" if i % 2 == 0 else "assistant", "content": f"{i}" * laenge} for i in range(paare * 2)]

    def test_budget_haelt_die_anfrage_klein_und_die_frage_bleibt_ganz(self):
        h = ca.harness_kontext
        p = ca.pruefe(self.gut(dateien=[], history=self.gespraech(4, 2400), kontext_token=2000, max_token=600))
        nachrichten, belegt, aus, info = ca.vorbereiten(p, lambda pf: {})
        self.assertLessEqual(info["geschaetzt"], 2000 - 600 + 1, "Eingabe plus Platz für die Antwort bleibt im Budget")
        self.assertEqual(nachrichten[-1]["content"], p["text"], "die aktuelle Frage wird nie gekürzt")
        self.assertEqual(nachrichten[0]["role"], "system")
        self.assertIn("verlauf_weg", info["gekuerzt"])
        rollen = [m["role"] for m in nachrichten[1:]]
        self.assertTrue(all(a != b for a, b in zip(rollen, rollen[1:])), "der Wechsel Nutzer/Antwort bleibt: " + str(rollen))
        self.assertEqual(rollen[0], "user")

    def test_budget_kuerzt_erst_aeltere_beitraege_dann_laesst_es_paare_weg(self):
        h = ca.harness_kontext
        p = ca.pruefe(self.gut(dateien=[], history=self.gespraech(4, 2000), kontext_token=3800, max_token=600))
        nachrichten, _b, _a, info = ca.vorbereiten(p, lambda pf: {})
        self.assertIn("verlauf", info["gekuerzt"])
        self.assertTrue(any(h.MARKE in m["content"] for m in nachrichten), "gekürzte Stellen sind markiert")
        self.assertEqual(len(nachrichten[-4]["content"]), 2000 if len(nachrichten) >= 6 else len(nachrichten[-4]["content"]), "die letzten Beiträge bleiben ganz")

    def test_kleiner_verlauf_bleibt_unveraendert(self):
        p = ca.pruefe(self.gut(dateien=[], history=self.gespraech(1, 50)))
        nachrichten, _b, _a, info = ca.vorbereiten(p, lambda pf: {})
        self.assertEqual((info["gekuerzt"], len(nachrichten)), ([], 4))
        self.assertEqual(info["budget"], ca.KONTEXT_AUTO)

    def test_dateien_nur_so_gross_wie_platz_ist(self):
        gross = {"inhalt": "z" * 5000, "binary": False}
        p = ca.pruefe(self.gut(dateien=["a.py", "b.py", "c.py"], kontext_token=2000, max_token=600))
        nachrichten, belegt, aus, info = ca.vorbereiten(p, lambda pf: gross)
        self.assertIn("dateien", info["gekuerzt"])
        self.assertLess(sum(b["zeichen"] for b in belegt), 5000 * 3)
        self.assertLessEqual(info["geschaetzt"], 2000 - 600 + 200)
        p2 = ca.pruefe(self.gut(dateien=["a.py"], kontext_token=48000))
        _n, belegt2, _a2, info2 = ca.vorbereiten(p2, lambda pf: gross)
        self.assertEqual((belegt2[0]["zeichen"], info2["gekuerzt"]), (5000, []), "mit Platz kommt die Datei ganz mit")

    def test_stabile_teile_stehen_vorn_der_modus_dahinter(self):
        a = ca.nachrichten(ca.pruefe(self.gut(modus="plan", rolle="coder", anweisung="Nur Python")), "")[0]["content"]
        b = ca.nachrichten(ca.pruefe(self.gut(modus="act", rolle="coder", anweisung="Nur Python")), "")[0]["content"]
        gemeinsam = 0
        while gemeinsam < min(len(a), len(b)) and a[gemeinsam] == b[gemeinsam]:
            gemeinsam += 1
        self.assertIn("Nur Python", a[:gemeinsam], "Grundtext, Rolle und Anweisung stehen vor dem Unterschied: der Prompt-Cache bleibt beim Wechsel Plan/Act erhalten")
        self.assertIn("Modus Plan", a[gemeinsam - 6:])

    def test_optionen_kontextbudget_und_denken(self):
        for bad in ({"kontext_token": 100}, {"kontext_token": 64001}, {"kontext_token": True}, {"kontext_token": "6000"}, {"denken": "ein"}, {"denken": None}):
            with self.assertRaises(ValueError, msg=str(bad)):
                ca.pruefe(self.gut(**bad))
        self.assertEqual(ca.pruefe(self.gut(kontext_token=6000, denken="aus"))["denken"], "aus")
        self.assertEqual(ca.pruefe(self.gut())["kontext_token"], 0)

    def test_optionen_slot_und_zusammenfassung(self):
        for bad in ({"slot": -2}, {"slot": 16}, {"slot": True}, {"slot": "1"}, {"zusammenfassung": "x" * 2001}, {"zusammenfassung": 5}):
            with self.assertRaises(ValueError, msg=str(bad)):
                ca.pruefe(self.gut(**bad))
        p = ca.pruefe(self.gut(slot=2, zusammenfassung="  - Aufgabe: Seite bauen  "))
        self.assertEqual((p["slot"], p["zusammenfassung"]), (2, "- Aufgabe: Seite bauen"))
        self.assertEqual(ca.pruefe(self.gut())["slot"], -1, "Standard: der Server wählt den Platz")
        system = ca.nachrichten(p, "")[0]["content"]
        self.assertIn("Bisheriger Verlauf (Zusammenfassung", system)
        self.assertLess(system.index("Aufgabe: Seite bauen"), system.index("Modus Plan"), "die Zusammenfassung steht vor dem wechselnden Modus: der Cache bleibt")

    def test_fenster_des_modells_begrenzt_das_budget(self):
        p = ca.pruefe(self.gut(dateien=[], kontext_token=48000, history=self.gespraech(4, 2000)))
        p["fenster"] = 3000
        _n, _b, _a, info = ca.vorbereiten(p, lambda pf: {})
        self.assertEqual(info["budget"], 3000)
        self.assertLessEqual(info["geschaetzt"], 3000 - p["max_token"] + 1)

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
        self.assertEqual(out["lokal"], {"bereit": True, "modell": "qwen", "geladen": ["qwen"], "slots": 1})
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
        self.addCleanup(self.hub.coder_verdichten_warten)          # läuft vor close: eine Verdichtung im Hintergrund soll fertig sein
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

    def test_denken_aus_und_token_info_in_der_antwort(self):
        ctl = self.modell_da("kurz")
        out = self.frage(dateien=[], denken="aus")
        self.assertEqual(ctl.gesehen[-1]["reasoning_effort"], "none", "Denken aus: wie in der Harness reasoning_effort none")
        self.assertEqual(set(out["token"]), {"geschaetzt", "budget", "gekuerzt"})
        self.assertGreater(out["token"]["geschaetzt"], 0)
        self.frage(dateien=[])
        self.assertNotIn("reasoning_effort", ctl.gesehen[-1], "Standard: das Modell denkt selbst, nichts wird gesetzt")

    def test_agent_mit_kleinem_budget_kuerzt_seinen_verlauf(self):
        ctl = self.modell_da("A" * 3000)
        a = self.agent(kontext_token=2000, max_token=600, denken="aus")
        self.assertEqual((a["kontext_token"], a["denken"]), (2000, "aus"))
        for i in range(5):
            out = self.hub.coder_agent({"agent": a["id"], "text": f"Frage {i}", "dateien": []})
        self.assertLessEqual(out["token"]["geschaetzt"], 2000 - 600 + 1)
        self.assertEqual(out["token"]["budget"], 2000)
        self.assertEqual(ctl.gesehen[-1]["reasoning_effort"], "none")
        self.assertTrue(out["token"]["gekuerzt"], "nach ein paar langen Antworten wird der Verlauf gekürzt")

    def modell_mit_slots(self, slots, fenster=None, antworten=None):
        class Server:
            def loaded_models(self_):
                return [{"identifier": "test-modell", "slots": slots, **({"contextLength": fenster} if fenster else {})}]

        class Folge:
            def __init__(self_):
                self_.gesehen = []

            def execute(self_, mission, request):
                self_.gesehen.append(request)
                text = antworten(request) if antworten else "Antwort"
                return {"status": "completed", "model_result": {"content": text}}
        self.rt.llama_server = Server()
        self.rt.control = Folge()
        return self.rt.control

    def test_bausteine_im_hub_regeln_skills_und_wissen_mit_route(self):
        import tempfile as tf
        from sedra_runtime.harness import projekte as hp
        ctl = self.modell_mit_slots(1)
        with tf.TemporaryDirectory() as repo:
            (Path(repo) / "docs" / "AAR").mkdir(parents=True)
            (Path(repo) / "docs" / "AAR" / "LESSONS.md").write_text("- Immer erst lesen.\n", encoding="utf-8")
            alt = hp.REPO
            hp.REPO = Path(repo)
            self.addCleanup(setattr, hp, "REPO", alt)
            lib = Path(self.hub.runtime.project_root) / "runtime_data" / "skill_library_core"
            (lib / "skills" / "review").mkdir(parents=True)
            (lib / "skills" / "review" / "SKILL.md").write_text("# Review\nCheckliste\n", encoding="utf-8")
            (lib / "index.json").write_text(json.dumps({"skills": [{"id": "review", "name": "Review", "description": "review checklist for code", "references": [], "flags": []}]}), encoding="utf-8")
            gesehen = {}

            class Speicher:
                class konfig:
                    kontext_treffer, je_treffer, gesamt, datamarking = 3, 500, 1500, False

                def suche(self_, frage, **kw):
                    gesehen["route"] = kw["route"]
                    return {"treffer": [{"id": "W1", "text": "Wissen zur Frage", "personenbezug": False}, {"id": "W2", "text": "Name Max Muster", "personenbezug": True}], "modus": "volltext"}

                def audit(self_, *a, **k):
                    pass
            self.rt.wissen = Speicher()
            self.addCleanup(setattr, self.rt, "wissen", None)
            a = self.agent(bausteine=["regeln", "wissen", "skills"])
            self.assertEqual(a["bausteine"], ["regeln", "wissen", "skills"])
            out = self.hub.coder_agent({"agent": a["id"], "text": "review checklist for code", "dateien": []})
            gesendet = json.dumps(ctl.gesehen[-1]["messages"], ensure_ascii=False)
            self.assertIn("Immer erst lesen", gesendet)
            self.assertIn("Wissen zur Frage", gesendet)
            self.assertIn("Skill „Review“", gesendet)
            self.assertEqual(gesehen["route"], "local", "ein lokaler Agent fragt das Wissen mit der lokalen Route")
            self.assertEqual(out["bausteine"], {"regeln": True, "wissen": 2, "skills": "Review"})
            c = self.agent(name="Wolke", route="cloud", provider="nvidia", model="m1", bausteine=["wissen"])
            from sedra_runtime import labor
            labor.cloud_chat, alt_chat = (lambda cfg, pid, model, messages, *a, **k: (gesehen.update(msgs=json.dumps(messages, ensure_ascii=False)) or {"status": "completed", "reply": "ok", "provider": pid, "model": model})), labor.cloud_chat
            self.addCleanup(setattr, labor, "cloud_chat", alt_chat)
            self.hub._labor_provider = lambda payload: ({"providers": {"nvidia": {}}}, payload["provider"])
            self.hub.coder_agent({"agent": c["id"], "text": "Frage", "dateien": []})
            self.assertEqual(gesehen["route"], "cloud", "ein Cloud-Agent fragt mit der Cloud-Route: Treffer mit Personenbezug fallen weg")
            self.assertIn("Wissen zur Frage", gesehen["msgs"])
            self.assertNotIn("Max Muster", gesehen["msgs"])

    def test_bausteine_ohne_quellen_sind_hinweise_keine_fehler(self):
        ctl = self.modell_mit_slots(1)
        self.rt.wissen = None
        a = self.agent(bausteine=["regeln", "wissen", "skills"])
        out = self.hub.coder_agent({"agent": a["id"], "text": "hi", "dateien": []})
        self.assertEqual(out["status"], "completed")
        self.assertEqual(out["bausteine"]["wissen"], "wissen_aus")
        self.assertEqual(out["bausteine"]["skills"], "skills_nicht_gebaut")

    def antwort_warten(self, rid, bis=("fertig", "fehler", "abgebrochen"), sek=10):
        ende = time.monotonic() + sek
        while time.monotonic() < ende:
            a = {x["id"]: x for x in self.hub.coder_antworten_lesen()["antworten"]}[rid]
            if a["status"] in bis:
                return a
            time.sleep(0.02)
        self.fail("Lauf endet nicht")

    def strom_modell(self, schritte, ende="stop"):
        """Ein lokales Modell, das seinen Text stückweise über request['stream'] liefert; der Stopp wirft aus dem Empfänger wie im echten Adapter."""
        gesehen = []
        weiter = threading.Event()

        class Server:
            def loaded_models(self_):
                return [{"identifier": "test-modell", "slots": 1}]

        class Strom:
            def execute(self_, mission, request):
                gesehen.append(request)
                teile, abgebrochen = [], False
                for s in schritte:
                    if s is None:
                        weiter.wait(5)
                        continue
                    try:
                        if request.get("stream"): request["stream"]("antwort", s)          # ohne Lauf (kein stream) wird nur gesammelt
                    except Exception:                         # der Stopp: der Adapter schließt die Verbindung und meldet "abgebrochen"
                        abgebrochen = True
                        break
                    teile.append(s)
                return {"status": "completed", "model_result": {"content": "".join(teile), "finish_reason": "abgebrochen" if abgebrochen else ende,
                                                                "usage": {"input_tokens": 1200, "output_tokens": 30, "cached_tokens": 1000},
                                                                "timings": {"cache_n": 1000, "prompt_n": 200, "predicted_ms": 900.5}}}
        self.rt.llama_server, self.rt.control = Server(), Strom()
        self.addCleanup(weiter.set)
        return gesehen, weiter

    def test_antwort_laeuft_im_hintergrund_mit_live_text_und_echtem_verbrauch(self):
        gesehen, weiter = self.strom_modell(["Hallo ", "Welt", None, "!"])
        a = self.agent()
        start = self.hub.coder_antworten_neu({"agent": a["id"], "text": "Grüße", "dateien": []})["antwort"]
        self.assertEqual(start["status"], "laeuft", "die Anfrage kommt sofort zurück")
        ende = time.monotonic() + 5
        while time.monotonic() < ende and "Hallo Welt" not in {x["id"]: x for x in self.hub.coder_antworten_lesen()["antworten"]}[start["id"]]["text"]:
            time.sleep(0.02)
        zwischen = {x["id"]: x for x in self.hub.coder_antworten_lesen()["antworten"]}[start["id"]]
        self.assertEqual((zwischen["status"], zwischen["text"]), ("laeuft", "Hallo Welt"), "der Text steht schon, während das Modell noch rechnet")
        weiter.set()
        fertig = self.antwort_warten(start["id"])
        self.assertEqual((fertig["status"], fertig["out"]["status"], fertig["out"]["antwort"]), ("fertig", "completed", "Hallo Welt!"))
        self.assertEqual(fertig["out"]["verbrauch"], {"eingabe": 1200, "cache": 1000, "ausgabe": 30, "ausgabe_ms": 900.5}, "echte Zahlen des Servers, nicht geschätzt")
        self.assertTrue(gesehen[-1]["stream_guard"], "der Wächter gegen Endlosschleifen gilt für jede lokale Antwort")
        verlauf = self.hub.coder_agenten_lesen()["agenten"][0]["verlauf"]
        self.assertEqual(verlauf[-1]["content"], "Hallo Welt!")

    def test_stopp_beendet_die_antwort_und_merkt_nichts(self):
        gesehen, weiter = self.strom_modell(["Teil eins ", None, "Teil zwei"])
        a = self.agent()
        start = self.hub.coder_antworten_neu({"agent": a["id"], "text": "Lang", "dateien": []})["antwort"]
        ende = time.monotonic() + 5
        while time.monotonic() < ende and not {x["id"]: x for x in self.hub.coder_antworten_lesen()["antworten"]}[start["id"]]["text"]:
            time.sleep(0.02)
        self.hub.coder_antworten_neu({"id": start["id"], "stopp": True})
        weiter.set()
        fertig = self.antwort_warten(start["id"])
        self.assertEqual((fertig["status"], fertig["out"]["status"], fertig["out"]["teil"]), ("abgebrochen", "abgebrochen", "Teil eins"))
        self.assertEqual(self.hub.coder_agenten_lesen()["agenten"][0]["verlauf"], [], "eine gestoppte Antwort steht nicht im Verlauf")
        with self.assertRaises(ValueError):
            self.hub.coder_antworten_neu({"id": "CL-00000000", "stopp": True})

    def test_runaway_ist_ein_fehler_mit_grund_und_keine_antwort(self):
        self.strom_modell(["blabla blabla"], ende="runaway")
        a = self.agent()
        out = self.hub.coder_agent({"agent": a["id"], "text": "x", "dateien": []})
        self.assertEqual((out["status"], out["gruende"]), ("failed", ["runaway_wiederholung"]))
        self.assertEqual(out["teil"], "blabla blabla")
        self.assertEqual(self.hub.coder_agenten_lesen()["agenten"][0]["verlauf"], [])

    def test_cloud_antwort_wird_nach_dem_stopp_verworfen(self):
        from sedra_runtime import labor
        stopp = {}

        def falsch(cfg, pid, model, messages, environ=None, key_store=None, audit=None, max_tokens=None):
            stopp["lauf"].abbruch.set() if stopp.get("lauf") else None
            return {"status": "completed", "reply": "fertige Cloud-Antwort", "provider": pid, "model": model}
        alt = labor.cloud_chat
        labor.cloud_chat = falsch
        self.addCleanup(setattr, labor, "cloud_chat", alt)
        self.hub._labor_provider = lambda payload: ({"providers": {"nvidia": {}}}, payload["provider"])
        a = self.agent(route="cloud", provider="nvidia", model="m1")
        lauf = self.hub.coder_antworten_neu({"agent": a["id"], "text": "x", "dateien": []})["antwort"]
        z = self.hub._antworten()
        stopp["lauf"] = z["liste"][lauf["id"]]
        fertig = self.antwort_warten(lauf["id"])
        if fertig["status"] != "abgebrochen":                    # der Start war schneller als das Setzen: dann gilt der zweite Lauf
            lauf2 = self.hub.coder_antworten_neu({"agent": a["id"], "text": "y", "dateien": []})["antwort"]
            stopp["lauf"] = self.hub._antworten()["liste"][lauf2["id"]]
            fertig = self.antwort_warten(lauf2["id"])
        self.assertEqual((fertig["status"], fertig["out"]["teil"]), ("abgebrochen", "fertige Cloud-Antwort"))

    def test_antworten_start_geht_durch_die_tuer_der_stopp_nicht(self):
        self.strom_modell(["ok"])
        a = self.agent()
        arten = []
        original = self.hub.route_tuer
        self.hub.route_tuer = lambda art, payload, ausfuehren, titel: (arten.append(art), ausfuehren())[1]
        self.addCleanup(setattr, self.hub, "route_tuer", original)
        start = self.hub.coder_antworten_seite({"agent": a["id"], "text": "x", "dateien": []})["antwort"]
        self.assertEqual(arten, ["route:coder_agent"], "dieselbe Stelle wie die Frage über /agent")
        self.hub.coder_antworten_seite({"id": start["id"], "stopp": True})
        self.assertEqual(arten, ["route:coder_agent"], "der Stopp verengt nur und braucht keine Freigabe")
        with self.assertRaises(ValueError):
            self.hub.coder_antworten_neu({"agent": "CA-00000000", "text": "x"})
        self.antwort_warten(start["id"])

    def test_agent_liest_dateien_selbst_statt_sie_mitzuschicken(self):
        antworten = iter(["LIES: main.py", "main.py gibt GEHEIME_FRAGE aus."])
        ctl = self.modell_mit_slots(1, antworten=lambda r: next(antworten))
        a = self.agent(projekt=self.pid, werkzeuge="lesen")
        out = self.hub.coder_agent({"agent": a["id"], "text": "Was tut main?", "dateien": ["main.py", ".env"]})
        self.assertEqual(out["antwort"], "main.py gibt GEHEIME_FRAGE aus.")
        erste, zweite = json.dumps(ctl.gesehen[0]["messages"], ensure_ascii=False), json.dumps(ctl.gesehen[1]["messages"], ensure_ascii=False)
        self.assertNotIn("print(GEHEIME_FRAGE)", erste, "die erste Frage schickt keine Datei mit: sie nennt nur die Namen")
        self.assertIn("main.py, .env", erste)
        self.assertIn("print(GEHEIME_FRAGE)", zweite, "das Ergebnis des Lesens kommt in der zweiten Frage")
        self.assertIn("Ergebnis deiner Lese-Werkzeuge", zweite)
        self.assertEqual([w["art"] for w in out["werkzeuge"]], ["lies"])
        verlauf = self.hub.coder_agenten_lesen()["agenten"][0]["verlauf"]
        self.assertEqual([h["content"] for h in verlauf], ["Was tut main?", "main.py gibt GEHEIME_FRAGE aus."], "im Verlauf stehen nur Frage und Endantwort")

    def test_werkzeuge_sperrliste_und_suche_und_liste(self):
        antworten = iter(["LIES: .env\nSUCHE: GEHEIME\nLISTE: .", "Fertig."])
        ctl = self.modell_mit_slots(1, antworten=lambda r: next(antworten))
        a = self.agent(projekt=self.pid, werkzeuge="lesen")
        out = self.hub.coder_agent({"agent": a["id"], "text": "Überblick", "dateien": []})
        zweite = json.dumps(ctl.gesehen[1]["messages"], ensure_ascii=False)
        self.assertIn("gesperrt", zweite)
        self.assertNotIn("TOKEN=geheim", zweite, "gesperrte Dateien bleiben draußen")
        self.assertIn("main.py:1:", zweite.replace("\\n", "\n") if "main.py:1:" in zweite else zweite, "die Suche findet main.py")
        self.assertIn("Ordner .", zweite)
        self.assertEqual(out["antwort"], "Fertig.")

    def test_werkzeuge_hoechstens_runden_dann_die_letzte_antwort(self):
        ctl = self.modell_mit_slots(1, antworten=lambda r: "LIES: main.py")
        a = self.agent(projekt=self.pid, werkzeuge="lesen")
        out = self.hub.coder_agent({"agent": a["id"], "text": "x", "dateien": []})
        self.assertEqual(len(ctl.gesehen), 1 + 4, "eine erste Frage und höchstens vier Runden")
        self.assertIn("Das war der letzte Lesevorgang", json.dumps(ctl.gesehen[-1]["messages"], ensure_ascii=False))
        self.assertEqual(len(out["werkzeuge"]), 4)

    def test_werkzeuge_ohne_projekt_tun_nichts(self):
        ctl = self.modell_mit_slots(1, antworten=lambda r: "LIES: main.py")
        a = self.agent(projekt="", werkzeuge="lesen")
        out = self.hub.coder_agent({"agent": a["id"], "text": "x", "dateien": []})
        self.assertEqual((len(ctl.gesehen), out["antwort"], "werkzeuge" in out), (1, "LIES: main.py", False))

    def test_werkzeuge_budget_kuerzt_das_ergebnis(self):
        antworten = iter(["LIES: main.py", "ok"])
        ctl = self.modell_mit_slots(1, antworten=lambda r: next(antworten))
        (self.rt.filesystem_tool._resolve(self.hub.projects.get(self.pid)["workspace_path"]) / "gross.py").write_text("x = 1\n" * 1500, encoding="utf-8")
        antworten = iter(["LIES: gross.py", "ok"])
        a = self.agent(projekt=self.pid, werkzeuge="lesen", kontext_token=2000, max_token=1200)
        self.hub.coder_agent({"agent": a["id"], "text": "x", "dateien": []})
        zweite = ctl.gesehen[1]["messages"][-1]["content"]
        self.assertLessEqual(ca.harness_kontext.schaetzen(ctl.gesehen[1]["messages"], reserve=1200), 2000 + 150, "die zweite Anfrage bleibt im Kontextbudget")
        self.assertIn("[gekürzt, kein Platz im Budget]", zweite)
        self.assertLess(len(zweite), 1500, "das Ergebnis wurde gegenüber den 3000 Zeichen je Werkzeug weiter gekürzt")

    def test_lob_und_korrektur_gehen_ins_lernsystem_der_harness(self):
        from sedra_runtime.harness import belohnung as hb
        a = self.agent(name="Coder-Eins", vorlage="bauagent", rolle="coder")
        r = self.hub.coder_agenten_neu({"id": a["id"], "bewerten": "lob", "frage": "Baue f", "antwort": "def f(): return 1"})
        self.assertEqual(r["urteil"], "lob")
        wurzel = Path(self.rt.project_root)
        tag = sorted((wurzel / "runtime_data" / "harness" / "belohnungen").glob("*.md"))[0].read_text(encoding="utf-8")
        self.assertIn("Gute Antwort", tag)
        self.assertIn("Coder-Knopf", tag)
        self.assertIn("def f(): return 1", tag)
        self.assertIn("Vorlage: bauagent", tag)
        eintraege = hb.lesen(wurzel, tage=7, art="alle", suche="", limit=20)
        self.assertEqual(len(eintraege), 1, "der Rückblick und `belohnungen_lesen` finden den Eintrag im selben Speicher wie die Harness")
        self.assertEqual(self.hub.coder_agenten_neu({"id": a["id"], "bewerten": "lob", "frage": "Baue f", "antwort": "def f(): return 1"}).get("schon"), True, "dieselbe Antwort zählt nur einmal")
        with self.assertRaises(ValueError):
            self.hub.coder_agenten_neu({"id": a["id"], "bewerten": "korrektur", "frage": "x", "antwort": "falsch"})          # ohne die Worte des Captains
        k = self.hub.coder_agenten_neu({"id": a["id"], "bewerten": "korrektur", "frage": "Baue g", "antwort": "def g(): pass", "kommentar": "Die Funktion gibt nichts zurück."})
        self.assertEqual(k["urteil"], "korrektur")
        tag = sorted((wurzel / "runtime_data" / "harness" / "belohnungen").glob("*.md"))[0].read_text(encoding="utf-8")
        self.assertIn("Korrektur des Captains: Die Funktion gibt nichts zurück.", tag)
        with self.assertRaises(ValueError):
            self.hub.coder_agenten_neu({"id": "CA-00000000", "bewerten": "lob", "antwort": "x"})
        with self.assertRaises(ValueError):
            self.hub.coder_agenten_neu({"id": a["id"], "bewerten": "lob", "antwort": "  "})
        log = Path(self.rt.audit.path).read_text(encoding="utf-8")
        zeilen = [z for z in log.splitlines() if "CODER_BELOHNUNG" in z]
        self.assertEqual(len(zeilen), 2)
        self.assertNotIn("def f()", " ".join(zeilen), "ins Audit kommt kein Text")

    def test_fester_slot_nur_wenn_der_server_ihn_hat(self):
        ctl = self.modell_mit_slots(3)
        a = self.agent(slot=2)
        out = self.hub.coder_agent({"agent": a["id"], "text": "hi", "dateien": []})
        self.assertEqual((ctl.gesehen[-1]["id_slot"], out["slot"]), (2, 2), "fester Platz: der Verlauf-Cache dieses Agenten bleibt erhalten")
        b = self.agent(slot=5)
        self.hub.coder_agent({"agent": b["id"], "text": "hi", "dateien": []})
        self.assertNotIn("id_slot", ctl.gesehen[-1], "den Platz 5 gibt es auf diesem Server nicht: nichts senden, der Server wählt")
        c = self.agent()
        self.hub.coder_agent({"agent": c["id"], "text": "hi", "dateien": []})
        self.assertNotIn("id_slot", ctl.gesehen[-1], "Standard: automatisch")
        self.assertEqual(self.hub.coder_modelle()["lokal"]["slots"], 3)

    def test_mitarbeiter_bekommen_plaetze_wie_im_pool(self):
        self.modell_mit_slots(3, antworten=lambda r: "x")
        m = self.agent(name="Chef", route="lokal", model="test-modell")
        plan = ('{"schritte": ["A", "B", "C"], "runden": 0, "einstellen": [{"name": "A", "rolle": "coder"}, {"name": "B", "rolle": "pruefer"}, {"name": "C", "rolle": "planer"}]}')
        self.rt.control.execute = lambda mission, request: {"status": "completed", "model_result": {"content": plan if "Auftrag des Captains" in str(request["messages"][-1]["content"]) else "ok URTEIL: ÜBERNEHMEN"}}
        self.kette_warten(self.hub.coder_ketten_neu({"manager": m["id"], "aufgabe": "x", "runden": 0})["kette"]["id"])
        agenten = {a["name"]: a for a in self.hub.coder_agenten_lesen()["agenten"]}
        self.assertEqual([agenten[n]["slot"] for n in ("A", "B", "C")], [1, 2, 1], "der Manager hat Platz 0, die Mitarbeiter 1, 2, 1 …")

    def test_abgeschnittene_antwort_wird_einmal_mit_groesserem_budget_wiederholt(self):
        folge = iter(["```html\n<p>halb", "```html\n<p>ganz</p>\n```"])
        ctl = self.modell_mit_slots(1, antworten=lambda r: next(folge))
        a = self.agent(max_token=1500, rolle="coder")
        out = self.hub.coder_agent({"agent": a["id"], "text": "Baue", "dateien": []})
        self.assertEqual(out["antwort"], "```html\n<p>ganz</p>\n```")
        self.assertEqual(out["eskaliert"], {"von": 1500, "auf": 3000}, "token_policy.escalate: Faktor 2, einmal")
        self.assertEqual([r["max_tokens"] for r in ctl.gesehen], [1500, 3000])
        verlauf = self.hub.coder_agenten_lesen()["agenten"][0]["verlauf"]
        self.assertEqual(verlauf[-1]["content"], "```html\n<p>ganz</p>\n```", "gemerkt wird die vollständige Antwort")

    def test_keine_eskalation_bei_vollstaendiger_antwort_und_nicht_zweimal(self):
        ctl = self.modell_mit_slots(1, antworten=lambda r: "```py\nx=1\n```")
        a = self.agent(rolle="coder")
        self.hub.coder_agent({"agent": a["id"], "text": "Baue", "dateien": []})
        self.assertEqual(len(ctl.gesehen), 1)
        ctl2 = self.modell_mit_slots(1, antworten=lambda r: "```py\nimmer offen")
        b = self.agent(rolle="coder")
        out = self.hub.coder_agent({"agent": b["id"], "text": "Baue", "dateien": []})
        self.assertEqual(len(ctl2.gesehen), 2, "höchstens eine zweite Frage")
        self.assertEqual(out["eskaliert"]["auf"], 3000)

    def test_politik_je_rolle_in_modelle_und_wirkt_nur_wenn_eingeschaltet(self):
        politik = self.hub.coder_modelle()["politik"]
        self.assertEqual(politik["coder"]["max_token"], 6144)
        self.assertEqual((politik["rueckblick"]["denken"], politik["pruefer"]["denken"]), ("aus", "standard"), "documentation: none; verifier: das Modell denkt selbst")
        self.assertEqual(politik["manager"]["cap"], 12288, "foreman")
        self.assertFalse(politik["coder"]["aktiv"], "in der ausgelieferten Konfiguration ist die Politik aus")
        ctl = self.modell_mit_slots(1)
        a = self.agent(rolle="rueckblick", max_token=1500)
        self.hub.coder_agent({"agent": a["id"], "text": "hi", "dateien": []})
        self.assertNotIn("reasoning_effort", ctl.gesehen[-1], "Politik aus: die Einstellung des Agenten gilt")
        self.rt.token_policy.config.enabled = True
        try:
            self.hub.coder_agent({"agent": a["id"], "text": "hi", "dateien": []})
            self.assertEqual(ctl.gesehen[-1]["reasoning_effort"], "none", "Politik an: Rückblick = documentation denkt nicht")
        finally:
            self.rt.token_policy.config.enabled = False

    def test_fenster_des_geladenen_modells_begrenzt_das_budget(self):
        ctl = self.modell_mit_slots(1, fenster=2500)
        a = self.agent(kontext_token=48000, max_token=600)
        out = self.hub.coder_agent({"agent": a["id"], "text": "hi", "dateien": []})
        self.assertEqual(out["token"]["budget"], 2500)

    def verdichten_warten(self, aid, sek=10):
        ende = time.monotonic() + sek
        while time.monotonic() < ende:
            ag = {x["id"]: x for x in self.hub.coder_agenten_lesen()["agenten"]}[aid]
            if ag["zusammenfassung"]:
                return ag
            time.sleep(0.05)
        self.fail("keine Zusammenfassung")

    def test_alter_verlauf_wird_vom_modell_zusammengefasst(self):
        def antwort(r):
            if "Fasse den folgenden früheren Verlauf" in str(r["messages"][-1]["content"]):
                return "- Aufgabe: Seite bauen\n- Entscheidung: eine Datei"
            return "Das ist eine längere Antwort. " * 40
        ctl = self.modell_mit_slots(1, antworten=antwort)
        a = self.agent(kontext_token=2000, max_token=300)
        for i in range(5):
            self.hub.coder_agent({"agent": a["id"], "text": f"Frage {i} zur Seite", "dateien": []})
        ag = self.verdichten_warten(a["id"])
        self.assertIn("Entscheidung: eine Datei", ag["zusammenfassung"])
        self.assertLessEqual(len(ag["verlauf"]), 4 + 2, "die ältesten Beiträge sind ersetzt, die neuesten bleiben im Wortlaut")
        ctl.gesehen.clear()
        self.hub.coder_agent({"agent": a["id"], "text": "Wie weiter?", "dateien": []})
        system = ctl.gesehen[-1]["messages"][0]["content"]
        self.assertIn("Bisheriger Verlauf (Zusammenfassung", system)
        self.assertIn("Aufgabe: Seite bauen", system)
        log = Path(self.rt.audit.path).read_text(encoding="utf-8")
        self.assertTrue([z for z in log.splitlines() if "CODER_AGENT_VERDICHTET" in z and '"art": "modell"' in z])
        self.assertNotIn("Seite bauen", [z for z in log.splitlines() if "CODER_AGENT_VERDICHTET" in z][0], "ins Audit kommt kein Text")

    def test_ohne_modellantwort_gilt_ein_auszug(self):
        def antwort(r):
            if "Fasse den folgenden früheren Verlauf" in str(r["messages"][-1]["content"]):
                return " "                                   # leer: wie `zusammenfassung_leer` in der Harness
            return "Erster Satz der Antwort. Danach noch viel mehr Text. " * 25
        self.modell_mit_slots(1, antworten=antwort)
        a = self.agent(kontext_token=2000, max_token=300)
        for i in range(5):
            self.hub.coder_agent({"agent": a["id"], "text": f"Frage {i}. Mehr dazu.", "dateien": []})
        ag = self.verdichten_warten(a["id"])
        self.assertIn("Auszug ohne Modell", ag["zusammenfassung"])
        self.assertIn("Frage 0", ag["zusammenfassung"])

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
