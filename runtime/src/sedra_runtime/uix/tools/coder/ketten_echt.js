/* Sedra IDE: Ketten von Agenten (Factory-Ablauf Planer → Coder → Prüfer). Die Kette läuft auf dem Server im Hintergrund (coder_kette.py);
   hier startet, zeigt und stoppt man sie. Die Agenten tauschen Ergebnisse, Rückfragen und Nacharbeit selbst aus; es bleibt Text, nichts wird geschrieben. */
(function (root) {
  'use strict';
  const S = root.SIDE, el = S.el, T = S.T;
  const API = ['', 'api', 'uix', 'coder', ''].join('/');      /* zusammengesetzt, siehe echt.js */
  S.ketten = [];                                              /* die letzten Ketten vom Server */
  S.ketteForm = { schritte: [], aufgabe: '', runden: 2 };     /* der Entwurf im Formular bleibt beim Neuzeichnen erhalten */
  const gesehen = {};                                         /* Kette → Zahl der Protokolleinträge, die schon in den Chats stehen */
  let takt = null;

  function laeuft() { return S.ketten.some(function (k) { return k.status === 'laeuft'; }); }

  /* Neue Protokolleinträge in die Chats der beteiligten Agenten legen: wer gefragt hat, und die Antwort. */
  function inChats(k) {
    const n = gesehen[k.id] || 0;
    k.protokoll.slice(n).forEach(function (e) {
      if (e.art === 'einstellung') { if (S.ladeAgenten) S.ladeAgenten(); return; }          /* der Manager hat Mitarbeiter eingestellt: die Agentenliste neu holen */
      const chat = S.agentChats[e.agent] || (S.agentChats[e.agent] = []);
      chat.push({ von: T('ag_von', e.von), ich: true, text: e.frage });
      chat.push({ von: e.name, ich: false, text: e.status === 'ok' ? e.antwort : T('ag_fehler', e.grund || '?') });
    });
    gesehen[k.id] = k.protokoll.length;
  }

  /* Ketten vom Server holen; solange eine läuft, alle zwei Sekunden wieder. */
  S.ladeKetten = async function () {
    if (!S.ctx || !S.ctx.api) return;
    try {
      const r = await S.ctx.api(API + 'ketten');
      S.ketten = r.ketten || [];
      S.ketten.forEach(function (k) {
        if (gesehen[k.id] === undefined && k.status !== 'laeuft') gesehen[k.id] = k.protokoll.length;     /* alte, fertige Kette: steht schon im Verlauf */
        else inChats(k);
      });
    } catch (e) { /* ohne Antwort bleibt der alte Stand */ }
    S.melde('seite'); S.melde('chat'); S.melde('rechts');
    clearTimeout(takt); takt = null;
    if (laeuft()) takt = setTimeout(S.ladeKetten, 2000);
    else if (S.ladeAgenten) S.ladeAgenten();
  };

  S.starteKette = async function () {
    const f = S.ketteForm, schritte = f.schritte.filter(Boolean);
    if ((!f.manager && !schritte.length) || !f.aufgabe.trim()) { S.sag(T('ke_unvollstaendig')); return; }
    try {
      /* Mit Manager plant er die Schritte selbst (die Auswahl unten wird dann nicht gebraucht); ohne Manager gilt die Reihenfolge aus dem Formular. */
      const body = f.manager ? { manager: f.manager, aufgabe: f.aufgabe.trim(), runden: f.runden } : { schritte: schritte, aufgabe: f.aufgabe.trim(), runden: f.runden };
      const r = await S.ctx.api(API + 'ketten', { method: 'POST', body: body });
      gesehen[r.kette.id] = 0;
      S.ketten.push(r.kette);
      S.ladeKetten();
    } catch (e) { S.sag(T('ke_fehler', String((e && e.message) || '?').slice(0, 80))); }
  };

  S.stoppeKette = async function (id) {
    try { await S.ctx.api(API + 'ketten', { method: 'POST', body: { id: id, stopp: true } }); } catch (e) { /* die nächste Abfrage zeigt den Stand */ }
    S.ladeKetten();
  };

  /* Vorschlag für die Reihenfolge: Planer, Coder, Prüfer, wenn es sie gibt; sonst die ersten Agenten. */
  function vorschlag(agenten) {
    const wahl = ['planer', 'coder', 'pruefer'].map(function (r) { return (agenten.filter(function (a) { return a.rolle === r; })[0] || {}).id || ''; });
    return wahl.some(Boolean) ? wahl.filter(Boolean) : agenten.slice(0, 3).map(function (a) { return a.id; });
  }

  function kurz(t, n) { t = String(t || '').replace(/\s+/g, ' ').trim(); return t.length > n ? t.slice(0, n - 1) + '…' : t; }

  /* Das Formular „Kette“ und der Stand der letzten Kette. */
  S.ketteAnsicht = function () {
    const f = S.ketteForm, agenten = S.eigeneAgenten || [];
    const box = el('div', { class: 'agent-formular', style: 'padding:6px 4px;display:flex;flex-direction:column;gap:6px' });
    if (!agenten.length) { box.appendChild(el('div', { class: 'leer', text: T('ke_braucht_agenten') })); return box; }
    if (!f.schritte.length) f.schritte = vorschlag(agenten);
    if (f.manager === undefined) f.manager = (agenten.filter(function (a) { return a.vorlage === 'manager' || a.rolle === 'manager'; })[0] || {}).id || '';          /* ein Agent mit der SEDRA-Rolle Manager ist vorgewählt */
    if (f.manager && !agenten.some(function (a) { return a.id === f.manager; })) f.manager = '';
    const k = S.ketten[S.ketten.length - 1], an = !!k && k.status === 'laeuft';
    const manager = el('select', { class: 'feld', 'aria-label': T('ke_manager'), data: { fid: 'ke:manager' }, on: { change: function () { f.manager = manager.value; S.melde('seite'); } } },
      [el('option', { value: '', text: T('ke_kein_manager') })].concat(agenten.map(function (a) { return el('option', { value: a.id, text: a.name }); })));
    manager.value = f.manager;
    box.appendChild(el('span', { class: 'zeile-neben', text: T('ke_manager') }));
    box.appendChild(manager);
    if (f.manager) box.appendChild(el('span', { class: 'zeile-neben', text: T('ke_manager_hinweis') }));
    for (let i = 0; i < (f.manager ? 0 : 4); i++) {          /* mit Manager entfällt die Auswahl der Schritte: er legt sie fest */
      const s = el('select', { class: 'feld', 'aria-label': T('ke_schritt', i + 1), data: { fid: 'ke:s' + i }, on: { change: function () { f.schritte[i] = s.value; } } },
        [el('option', { value: '', text: T('ke_kein') })].concat(agenten.map(function (a) { return el('option', { value: a.id, text: a.name }); })));
      s.value = f.schritte[i] || '';
      box.appendChild(el('span', { class: 'zeile-neben', text: T('ke_schritt', i + 1) }));
      box.appendChild(s);
    }
    const aufgabe = el('textarea', { class: 'feld', rows: '3', maxlength: '3000', placeholder: T('ke_aufgabe_platz'), 'aria-label': T('ke_aufgabe_platz'), data: { fid: 'ke:aufgabe' },
      on: { input: function () { f.aufgabe = aufgabe.value; } } });
    aufgabe.value = f.aufgabe;
    const runden = el('select', { class: 'feld', 'aria-label': T('ke_runden'), data: { fid: 'ke:runden' }, on: { change: function () { f.runden = Number(runden.value); } } },
      [0, 1, 2, 3].map(function (n) { return el('option', { value: String(n), text: String(n) }); }));
    runden.value = String(f.runden);
    box.appendChild(aufgabe);
    box.appendChild(el('span', { class: 'zeile-neben', text: T('ke_runden') }));
    box.appendChild(runden);
    box.appendChild(an
      ? el('button', { type: 'button', data: { fid: 'ke:stopp' }, on: { click: function () { S.stoppeKette(k.id); } } }, [T('ke_stopp')])
      : el('button', { type: 'button', data: { fid: 'ke:start' }, on: { click: function () { S.starteKette(); } } }, [T('ke_start')]));
    if (k) {
      let status = T('ke_status_' + k.status);
      if (an && k.manager && k.phase) status += ' – ' + T('ke_phase_' + k.phase, k.manager);
      if (an && k.wartet) status += ' – ' + T('ke_wartet', k.wartet);
      else if (an && k.aktuell) status += ' – ' + T('ke_aktuell', k.aktuell);
      box.appendChild(el('div', { class: 'zeile-name', role: 'status', text: status + (k.grund ? ' (' + k.grund + ')' : '') }));
      if (k.plan) box.appendChild(el('div', { class: 'zeile-neben', text: T('ke_plan', k.plan.namen.join(' → '), k.plan.begruendung || '–') }));
      k.protokoll.forEach(function (e) {
        box.appendChild(el('div', { class: 'zeile-neben', text: e.name + ' ← ' + e.von + ': ' + kurz(e.status === 'ok' ? e.antwort : e.grund, 140) }));
      });
      if (!an && k.zusammenfassung) {
        box.appendChild(el('div', { class: 'zeile-name', text: T('ke_zusammenfassung', k.manager) }));
        box.appendChild(el('div', { class: 'karte-text', text: k.zusammenfassung }));
      }
      if (!an && k.ergebnis) {
        box.appendChild(el('div', { class: 'zeile-name', text: T('ke_ergebnis') + (k.urteil ? ' · ' + T('ke_urteil', k.urteil, k.runden) : '') }));
        box.appendChild(el('div', { class: 'karte-text', text: k.ergebnis }));
      }
    }
    return box;
  };
})(window);
