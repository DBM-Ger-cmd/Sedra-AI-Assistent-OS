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
  S.eigeneAgenten = [];     /* [{ id, name, route, provider, model, projekt }] vom Server */
  S.agentWahl = null;       /* id des Agenten, dessen Chat gerade oben steht */
  S.agentChats = {};        /* id -> Liste der Zeilen (Chat) je Agent */
  S.agentLaeuft = {};       /* id -> true, solange eine Frage an diesen Agenten läuft */

  S.ladeWege = async function () {
    S.wege = []; S.wegeGeladen = false;
    if (!S.ctx || !S.ctx.api) return;                    /* die Modelle gibt es auch ohne Projekt */
    try {
      const m = await S.ctx.api(API + 'modelle');
      if (m.lokal && m.lokal.bereit) S.wege.push({ id: 'lokal', name: T('weg_lokal', m.lokal.modell), route: 'lokal' });
      ((m.cloud && m.cloud.anbieter) || []).forEach(function (a) {
        S.wege.push({ id: 'cloud:' + a.id, name: T('weg_cloud', a.id, a.modell), route: 'cloud', provider: a.id, model: a.modell });
      });
    } catch (e) { /* ohne Antwort bleibt die Liste leer, der Hinweis erklärt es */ }
    S.wegeGeladen = true;
    if (!S.wege.some(function (w) { return w.id === S.wegGewaehlt; })) S.wegGewaehlt = S.wege.length ? S.wege[0].id : null;
    S.melde('seite');
    S.ladeAgenten();
  };

  S.waehleWeg = function (id) { S.wegGewaehlt = id; S.melde('seite'); };

  /* Die eigenen Agenten vom Server holen. Vorhandene Chat-Zeilen bleiben, damit eine laufende Antwort nicht verschwindet. */
  S.ladeAgenten = async function () {
    if (!S.ctx || !S.ctx.api) return;
    try {
      const r = await S.ctx.api(API + 'agenten');
      S.eigeneAgenten = (r.agenten || []).map(function (a) {
        if (!S.agentChats[a.id]) S.agentChats[a.id] = a.verlauf.map(function (h) { return { von: h.role === 'user' ? T('ch_ich') : a.name, ich: h.role === 'user', text: h.content }; });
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
  S.neuerAgent = async function (wegId, name) {
    const weg = S.wege.filter(function (w) { return w.id === wegId; })[0];
    if (!weg) { S.sag(T('ag_kein_weg')); return null; }
    try {
      const r = await S.ctx.api(API + 'agenten', { method: 'POST', body: {
        name: String(name || '').trim() || T('ag_name_vorgabe', String(S.eigeneAgenten.length + 1)), route: weg.route, provider: weg.provider || '', model: weg.model || '',
        projekt: S.echt.projekt ? S.echt.projekt.id : '' } });          /* ohne Projekt: Agent ohne Dateikontext */
      S.eigeneAgenten.push(r.agent);
      S.agentChats[r.agent.id] = [];
      S.waehleAgent(r.agent.id);
      return r.agent.id;
    } catch (e) {
      S.sag(T('ag_fehler', String((e && e.message) || '?').slice(0, 80)));
      return null;
    }
  };

  /* Geöffnete Dateien, die es im Projekt wirklich gibt: die aktive zuerst. */
  function kontextDateien() {
    if (S.quelle !== 'echt') return [];                  /* ohne Projekt gibt es keinen Dateikontext */
    const g = S.gruppen[S.aktiveGruppe] || S.gruppen[0];
    const alle = [];
    if (g && g.aktiv) alle.push(g.aktiv);
    S.gruppen.forEach(function (x) { x.reiter.forEach(function (p) { if (alle.indexOf(p) < 0) alle.push(p); }); });
    return alle.filter(function (p) { return S.dateien[p] && p !== 'willkommen'; }).slice(0, KONTEXT_MAX);
  }

  function grundText(res) {
    if (res.status === 'no_model') return T('ag_kein_modell');
    if (res.status === 'blocked') return T('ag_gesperrt_schutz', (res.gruende || []).join(', '));
    return T('ag_fehler', (res.gruende || [res.status || '?']).join(', '));
  }

  function antworte(zeile, res) {
    const info = (res.kontext || []).length ? T('ag_kontext', res.kontext.length) : T('ag_ohne_kontext');
    const aus = (res.ausgelassen || []).length ? ' ' + T('ag_ausgelassen', res.ausgelassen.map(function (a) { return a.pfad + ' (' + T('ag_grund_' + a.grund) + ')'; }).join(', ')) : '';
    if (res.status === 'completed') {
      zeile.text = res.antwort;
      zeile.von = (res.modell || '?') + ' · ' + info + aus;
    } else { zeile.text = grundText(res); zeile.von = T('ag_hinweis') + aus; }
  }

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
    const zeile = { von: agent.name, ich: false, text: T('ag_denkt') };
    chat.push(zeile);
    S.agentLaeuft[id] = true;
    S.melde('chat'); S.melde('seite');
    const body = { agent: id, projekt: agent.projekt || '', text: text, modus: S.z.agentModus === 'act' ? 'act' : 'plan', dateien: kontextDateien() };
    try {
      const res = await S.ctx.api(API + 'agent', { method: 'POST', body: body });
      antworte(zeile, res);
    } catch (e) {
      zeile.von = T('ag_hinweis');
      zeile.text = T('ag_fehler', String((e && e.message) || '?').slice(0, 80));
    }
    S.agentLaeuft[id] = false;
    S.melde('chat'); S.melde('seite');
  };
})(window);
