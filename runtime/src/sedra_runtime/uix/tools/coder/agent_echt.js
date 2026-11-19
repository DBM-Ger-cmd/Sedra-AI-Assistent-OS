/* Sedra IDE: Agenten-Anbindung (echte Modelle). Nur Fragen und Antworten als Text, kein Schreibweg.
   Wege: das lokale Modell und eingeschaltete Cloud-Anbieter (Hauptschalter und Anbieter stellt der Captain in den Einstellungen ein).
   Eigene Agenten (coder_agenten.py): jeder Agent hat einen festen Weg und einen eigenen Verlauf; mehrere antworten nebeneinander.
   Als Kontext gehen die geöffneten Dateien mit (bis zu 5); gesperrte Dateien (Sperrliste) bleiben auf dem Server draußen. */
(function (root) {
  'use strict';
  const S = root.SIDE, T = S.T;
  const API = ['', 'api', 'uix', 'coder', ''].join('/');      /* zusammengesetzt, siehe echt.js */
  const KONTEXT_MAX = 5;
  const urspruenglich = S.sende;
  S.wege = [];              /* [{ id, name, route, provider, model }], nur bereite */
  S.wegGewaehlt = null;
  S.wegeGeladen = false;
  S.vorlagen = [];          /* [{ id, name, beschreibung, vorgabe, empfohlen: { rezept, modell } }] SEDRA-Rollen */
  S.slots = 1;              /* so viele Plätze (Slots) hat das geladene lokale Modell */
  S.politik = {};           /* Vorgaben der token_policy.yaml je Rolle: { denken, max_token, cap, aktiv } */
  S.lokalesModell = '';     /* Name des geladenen lokalen Modells */

  /* Sind zwei Modellnamen dasselbe Modell? Groß/klein und ein Ordnerteil davor (google/…) zählen nicht. */
  S.gleichesModell = function (a, b) {
    const n = function (x) { return String(x || '').toLowerCase().split('/').pop(); };
    const x = n(a), y = n(b);
    return !!x && !!y && (x === y || x.indexOf(y) >= 0 || y.indexOf(x) >= 0);
  };
  S.eigeneAgenten = [];     /* [{ id, name, route, provider, model, projekt }] vom Server */
  S.agentWahl = null;       /* id des Agenten, dessen Chat gerade oben steht */
  S.agentChats = {};        /* id -> Liste der Zeilen (Chat) je Agent */
  S.agentLauf = {};         /* id des Agenten -> Kennung des laufenden Antwort-Laufs (für den Stopp) */
  S.agentLaeuft = {};       /* id -> true, solange eine Frage an diesen Agenten läuft */

  S.ladeWege = async function () {
    S.wege = []; S.wegeGeladen = false;
    if (!S.ctx || !S.ctx.api) return;                    /* die Modelle gibt es auch ohne Projekt */
    try {
      const m = await S.ctx.api(API + 'modelle');
      S.lokalesModell = (m.lokal && m.lokal.modell) || '';
      /* Lokale Modelle: die geladenen zuerst, dazu die Modelle der Rezepte des Captains. Ein nicht geladenes darf gewählt werden; der Agent antwortet erst, wenn es geladen ist. */
      const geladen = (m.lokal && m.lokal.geladen) || (S.lokalesModell ? [S.lokalesModell] : []);
      const weitere = ((m.lokal && m.lokal.rezepte) || []).filter(function (r) { return !geladen.some(function (g) { return S.gleichesModell(g, r); }); });
      geladen.forEach(function (n) { S.wege.push({ id: 'lokal:' + n, name: T('weg_lokal', n), route: 'lokal', model: n, geladen: true, kurz: n }); });
      weitere.forEach(function (n) { S.wege.push({ id: 'lokal:' + n, name: T('weg_lokal', n) + ' – ' + T('weg_nicht_geladen'), route: 'lokal', model: n, geladen: false, kurz: n }); });
      ((m.cloud && m.cloud.anbieter) || []).forEach(function (a) {
        S.wege.push({ id: 'cloud:' + a.id, name: T('weg_cloud', a.id, a.modell), route: 'cloud', provider: a.id, model: a.modell, kurz: a.id + ' · ' + a.modell });
      });
      S.vorlagen = m.rollen || [];
      S.slots = (m.lokal && m.lokal.slots) || 1;
      S.politik = m.politik || {};                        /* SEDRA-Rollen (Harness-Vorlagen) zur Wahl beim Anlegen */
    } catch (e) { /* ohne Antwort bleibt die Liste leer, der Hinweis erklärt es */ }
    S.wegeGeladen = true;
    if (!S.wege.some(function (w) { return w.id === S.wegGewaehlt; })) S.wegGewaehlt = S.wege.length ? S.wege[0].id : null;
    S.melde('seite');
    S.ladeAgenten();
    if (S.ladeKetten) S.ladeKetten();
  };

  /* Der Weg (Modell), auf dem ein Agent läuft: lokal nach seinem Modellnamen (leer = das erste geladene), Cloud nach dem Anbieter. */
  S.wegVon = function (agent) {
    if (!agent) return null;
    if (agent.route === 'cloud') return S.wege.filter(function (w) { return w.provider === agent.provider; })[0] || null;
    const lokal = S.wege.filter(function (w) { return w.route === 'lokal'; });
    return (agent.model ? lokal.filter(function (w) { return S.gleichesModell(w.model, agent.model); })[0] : lokal.filter(function (w) { return w.geladen; })[0]) || null;
  };

  S.waehleWeg = function (id) { S.wegGewaehlt = id; S.melde('seite'); };

  /* Die eigenen Agenten vom Server holen. Vorhandene Chat-Zeilen bleiben, damit eine laufende Antwort nicht verschwindet. */
  S.ladeAgenten = async function () {
    if (!S.ctx || !S.ctx.api) return;
    try {
      const r = await S.ctx.api(API + 'agenten');
      S.eigeneAgenten = (r.agenten || []).map(function (a) {
        if (!S.agentChats[a.id]) {
          S.agentChats[a.id] = a.verlauf.map(function (h) { return { von: h.role === 'user' ? T('ch_ich') : a.name, ich: h.role === 'user', text: h.content }; });
          if (a.zusammenfassung) S.agentChats[a.id].unshift({ von: T('ag_zusammenfassung'), ich: false, text: a.zusammenfassung });          /* der verdichtete frühere Verlauf steht vorn */
        }
        return a;
      });
      if (S.agentWahl && !S.eigeneAgenten.some(function (a) { return a.id === S.agentWahl; })) S.agentWahl = null;
    } catch (e) { /* ohne Antwort bleibt die Liste leer */ }
    S.melde('seite');
  };

  /* Einen Agenten auswählen: sein Chat steht oben. */
  S.waehleAgent = function (id) {
    S.agentWahl = id;
    S.CHAT = S.agentChats[id] || (S.agentChats[id] = []);
    S.melde('seite'); S.melde('chat');
  };

  /* Einen neuen Agenten anlegen: Name und gewähltes Modell (wegId aus S.wege); Projekt ist das geöffnete. */
  S.neuerAgent = async function (wegId, name, opt) {
    const o = opt || {};                                  /* Optionen nach dem Hermes-Vorbild: Rolle, Anweisung, Temperatur, Antwortlänge */
    const weg = S.wege.filter(function (w) { return w.id === wegId; })[0];
    S.agentFehler = '';
    if (!weg) { S.agentFehler = T('ag_kein_weg'); S.sag(S.agentFehler); return null; }
    try {
      const r = await S.ctx.api(API + 'agenten', { method: 'POST', body: {
        name: String(name || '').trim() || T('ag_name_vorgabe', String(S.eigeneAgenten.length + 1)), route: weg.route, provider: weg.provider || '', model: weg.model || '',
        projekt: S.echt.projekt ? S.echt.projekt.id : '',          /* ohne Projekt: Agent ohne Dateikontext */
        rolle: o.rolle, anweisung: o.anweisung, temperatur: o.temperatur, max_token: o.max_token, vorlage: o.vorlage, zeitlimit: o.zeitlimit, kontext_token: o.kontext_token, denken: o.denken, slot: o.slot, bausteine: o.bausteine, werkzeuge: o.werkzeuge } });
      S.eigeneAgenten.push(r.agent);
      S.agentChats[r.agent.id] = [];
      S.waehleAgent(r.agent.id);
      return r.agent.id;
    } catch (e) {
      S.agentFehler = T('ag_anlegen_fehler', String((e && e.message) || '?').slice(0, 160));          /* das Formular zeigt den Grund, nicht nur die Statusleiste */
      S.sag(S.agentFehler);
      return null;
    }
  };

  /* Wie lange die IDE auf die Antwort eines Agenten wartet: sein Zeitlimit (0 = automatisch, nach der Antwortlänge) plus 30 s Luft. Cloud-Modelle brauchen oft länger. */
  S.fristFuer = function (agent) {
    const sekunden = (agent && agent.zeitlimit) || (60 + Math.round(((agent && agent.max_token) || 1500) / 15));
    return (sekunden + 30) * 1000;
  };

  /* Einen Agenten samt Verlauf entfernen. */
  S.entferneAgent = async function (id) {
    try {
      await S.ctx.api(API + 'agenten', { method: 'POST', body: { id: id, loeschen: true } });
      S.eigeneAgenten = S.eigeneAgenten.filter(function (a) { return a.id !== id; });
      delete S.agentChats[id]; delete S.agentLaeuft[id];
      if (S.agentWahl === id) S.agentWahl = null;
      S.melde('seite'); S.melde('rechts'); S.melde('chat');
    } catch (e) { S.sag(T('ag_fehler', String((e && e.message) || '?').slice(0, 80))); }
  };

  /* Geöffnete Dateien, die es im Projekt wirklich gibt: die aktive zuerst. */
  function kontextDateien() {
    if (S.quelle !== 'echt') return [];                  /* ohne Projekt gibt es keinen Dateikontext */
    const g = S.gruppen[S.aktiveGruppe] || S.gruppen[0];
    const alle = [];
    if (g && g.aktiv) alle.push(g.aktiv);
    S.gruppen.forEach(function (x) { x.reiter.forEach(function (p) { if (alle.indexOf(p) < 0) alle.push(p); }); });
    return alle.filter(function (p) { return S.dateien[p] && !S.istSonder(p); }).slice(0, KONTEXT_MAX);
  }

  function grundText(res) {
    if (res.status === 'no_model') return T('ag_kein_modell');
    if (res.status === 'model_not_loaded') return T('ag_modell_nicht_geladen', res.modell || '?');
    if ((res.gruende || []).indexOf('runaway_wiederholung') >= 0) return T('ag_runaway') + (res.teil ? '\n\n' + String(res.teil).slice(0, 300) + ' …' : '');
    if (res.status === 'blocked') return T('ag_gesperrt_schutz', (res.gruende || []).join(', '));
    return T('ag_fehler', (res.gruende || [res.status || '?']).join(', '));
  }

  /* Was die Bausteine zur Antwort beigetragen haben (oder warum nicht): „Wissen 3 · Regeln · Skill X“. */
  /* Was der Agent selbst gelesen hat: „Gelesen: a.py, Suche x“. */
  function werkzeugText(w) {
    if (!w || !w.length) return '';
    return ' · ' + T('wz_gelesen', w.map(function (x) { return x.art === 'suche' ? T('wz_suche', x.arg) : x.arg || '.'; }).slice(0, 4).join(', ') + (w.length > 4 ? ' …' : ''));
  }

  function bausteinText(b) {
    if (!b) return '';
    const teile = [];
    if ('regeln' in b) teile.push(b.regeln === true ? T('bb_regeln') : T('bb_regeln') + ' (' + T('bb_hinweis_' + b.regeln) + ')');
    if ('wissen' in b) teile.push(typeof b.wissen === 'number' ? T('bb_wissen_n', b.wissen) : T('bb_wissen') + ' (' + T('bb_hinweis_' + String(b.wissen).split(':')[0]) + ')');
    if ('skills' in b) teile.push(/^skills_/.test(b.skills) ? T('bb_skills') + ' (' + T('bb_hinweis_' + String(b.skills).split(':')[0]) + ')' : T('bb_skill_n', b.skills));
    return teile.length ? ' · ' + teile.join(' · ') : '';
  }

  /* Was die Anfrage gekostet hat: die echten Zahlen des Modellservers (Eingabe, davon aus dem Cache, Ausgabe), sonst die Schätzung. */
  function tokenText(res) {
    const z = function (n) { return Number(n).toLocaleString('de-DE'); };
    const g = res.token && (res.token.gekuerzt || []).length ? ' (' + T('ag_gekuerzt') + ')' : '';
    if (res.verbrauch && res.verbrauch.eingabe !== undefined) return ' · ' + T('ag_verbrauch', z(res.verbrauch.eingabe), z(res.verbrauch.cache || 0), z(res.verbrauch.ausgabe || 0)) + g;
    return res.token ? ' · ' + T('ag_token', z(res.token.geschaetzt)) + g : '';
  }

  /* Eine Antwort im Hintergrund abwarten und den Text live in die Blase schreiben; ein Stopp beendet den Lauf auf dem Server. */
  async function warteAufAntwort(rid, zeile) {
    for (;;) {
      await new Promise(function (ok) { setTimeout(ok, 700); });
      const r = await S.ctx.api(API + 'antworten');
      const a = (r.antworten || []).filter(function (x) { return x.id === rid; })[0];
      if (!a) return { status: 'failed', gruende: ['lauf_verschwunden'] };
      if (a.status === 'laeuft') {
        if (a.text) { zeile.text = a.text + ' ▍'; zeile.von = T('ag_antwortet'); S.melde('chat'); }
        continue;
      }
      return a.out || { status: 'failed', gruende: [a.status] };
    }
  }

  /* Lob (★) oder Korrektur (⚑) für eine Antwort: geht in das Lernsystem der Harness. Eine Korrektur braucht die Worte des Captains. */
  S.bewerte = async function (zeile, art, kommentar) {
    const b = zeile.bewertbar;
    if (!b || !b.antwort || zeile.bewertet) return;
    try {
      await S.ctx.api(API + 'agenten', { method: 'POST', body: { id: b.agent, bewerten: art, frage: b.frage, antwort: b.antwort, kommentar: kommentar || '' } });
      zeile.bewertet = art; zeile.korrekturOffen = false;
      S.sag(T(art === 'lob' ? 'ch_gemerkt_lob' : 'ch_gemerkt_korrektur'));
    } catch (e) { S.sag(T('ag_fehler', String((e && e.message) || '?').slice(0, 80))); }
    S.melde('chat');
  };

  S.stoppeAntwort = async function (agentId) {
    const rid = S.agentLauf[agentId];
    if (!rid) return;
    try { await S.ctx.api(API + 'antworten', { method: 'POST', body: { id: rid, stopp: true } }); } catch (e) { /* der nächste Abruf zeigt den Stand */ }
  };

  function antworte(zeile, res) {
    if (res.status === 'abgebrochen') {          /* Stopp: der bisherige Text bleibt zu sehen, gemerkt wird nichts */
      zeile.text = (res.teil ? res.teil + '\n\n' : '') + T('ag_abgebrochen');
      zeile.von = T('ag_hinweis');
      return;
    }
    const info = (res.kontext || []).length ? T('ag_kontext', res.kontext.length) : T('ag_ohne_kontext');
    const aus = (res.ausgelassen || []).length ? ' ' + T('ag_ausgelassen', res.ausgelassen.map(function (a) { return a.pfad + ' (' + T('ag_grund_' + a.grund) + ')'; }).join(', ')) : '';
    if (res.status === 'completed') {
      if (zeile.bewertbar) zeile.bewertbar.antwort = res.antwort;
      zeile.text = res.antwort;
      zeile.von = (res.modell || '?') + ' · ' + info + tokenText(res) + (res.eskaliert ? ' · ' + T('ag_eskaliert', res.eskaliert.auf) : '') + bausteinText(res.bausteine) + werkzeugText(res.werkzeuge) + aus;
    } else { zeile.text = grundText(res); zeile.von = T('ag_hinweis') + aus; }
  }

  /* Austausch: die letzte Antwort des Agenten vonId geht an den Agenten anId; dessen Antwort kommt zurück und steht in beiden Chats.
     Beim Absender legt der Server sie als Post ab; sie geht vor seine nächste Frage (coder_agenten.py). */
  S.leiteWeiter = async function (vonId, anId) {
    const von = S.eigeneAgenten.filter(function (a) { return a.id === vonId; })[0];
    const an = S.eigeneAgenten.filter(function (a) { return a.id === anId; })[0];
    if (!von || !an || vonId === anId) return;
    const quelle = (S.agentChats[vonId] || []).filter(function (z) { return !z.ich && z.text && z.text !== T('ag_denkt'); }).pop();
    if (!quelle) { S.sag(T('ag_nichts_weiter')); return; }
    if (S.agentLaeuft[anId]) { S.sag(T('ag_laeuft')); return; }
    const ziel = S.agentChats[anId];
    ziel.push({ von: T('ag_von', von.name), ich: true, text: quelle.text });
    const zeile = { von: an.name, ich: false, text: T('ag_denkt') };
    ziel.push(zeile);
    S.agentLaeuft[anId] = true;
    S.melde('chat'); S.melde('seite'); S.melde('rechts');
    try {
      const r = await S.ctx.api(API + 'agenten', { method: 'POST', body: { id: vonId, an: anId, weiterleiten: true, text: quelle.text, modus: S.z.agentModus === 'act' ? 'act' : 'plan' }, frist: S.fristFuer(an) });
      antworte(zeile, r.antwort);
      if (r.antwort && r.antwort.status === 'completed') S.agentChats[vonId].push({ von: T('ag_rueckmeldung', an.name), ich: false, text: r.antwort.antwort });
    } catch (e) {
      zeile.von = T('ag_hinweis');
      zeile.text = T('ag_fehler', String((e && e.message) || '?').slice(0, 80));
    }
    S.agentLaeuft[anId] = false;
    S.ladeAgenten();
    S.melde('chat'); S.melde('seite'); S.melde('rechts');
  };

  /* Eine Frage an einen Agenten. Verschiedene Agenten laufen nebeneinander; je Agent wartet die nächste Frage. */
  S.sende = async function (text) {
    if (S.z.beispiel && S.quelle !== 'echt') { urspruenglich(text); return; }          /* Beispielmodus: nur Attrappe */
    text = String(text || '').trim();
    if (!text) return;
    let id = S.agentWahl;
    if (!id) { id = await S.neuerAgent(S.wegGewaehlt, ''); if (!id) return; }
    if (S.agentLaeuft[id]) { S.sag(T('ag_laeuft')); return; }
    const agent = S.eigeneAgenten.filter(function (a) { return a.id === id; })[0];
    const chat = S.agentChats[id];
    chat.push({ von: T('ch_ich'), ich: true, text: text });
    const zeile = { von: agent.name, ich: false, text: T('ag_denkt'), bewertbar: { agent: id, frage: text, antwort: '' } };          /* ★ und ⚑ erscheinen, sobald es eine Antwort gibt */
    chat.push(zeile);
    S.agentLaeuft[id] = true;
    S.melde('chat'); S.melde('seite');
    const body = { agent: id, projekt: agent.projekt || '', text: text, modus: S.z.agentModus === 'act' ? 'act' : 'plan', dateien: kontextDateien() };
    try {
      const start = await S.ctx.api(API + 'antworten', { method: 'POST', body: body });          /* sofort zurück; der Text kommt live */
      S.agentLauf[id] = start.antwort.id;
      antworte(zeile, await warteAufAntwort(start.antwort.id, zeile));
    } catch (e) {
      zeile.von = T('ag_hinweis');
      zeile.text = T('ag_fehler', String((e && e.message) || '?').slice(0, 80));
    }
    S.agentLaeuft[id] = false;
    delete S.agentLauf[id];
    S.melde('chat'); S.melde('seite');
  };
})(window);
