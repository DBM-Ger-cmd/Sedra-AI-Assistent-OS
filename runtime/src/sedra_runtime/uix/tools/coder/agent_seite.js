/* Sedra IDE: die Seite „Neuer Agent“ im mittleren Bereich (ein Sonder-Reiter, siehe S.SONDER in zustand.js).
   Modell, Name, SEDRA-Rolle, Rolle, Temperatur, Antwortlänge und eigene Anweisung; unten der Knopf „Jetzt Agenten anlegen“.
   Der Entwurf steht in S.agentForm und überlebt jedes Neuzeichnen; ein Fehler beim Anlegen steht direkt unter dem Knopf. */
(function (root) {
  'use strict';
  const S = root.SIDE, el = S.el, T = S.T;
  S.sonderBau = S.sonderBau || {};
  const F = S.agentForm = { wegId: '', name: '', vorlage: '', rolle: 'allgemein', temperatur: '0.3', laenge: '1500', zeit: '0', slot: '-1', bausteine: [], werkzeuge: 'aus', kontext: '0', denken: 'standard', anweisung: '', fehler: '', laeuft: false };

  function neuzeichnen() { S.melde('editor'); }

  /* Ein Feld mit Beschriftung darüber und einem Hinweis darunter. */
  function feld(label, steuerelement, hinweis) {
    return el('label', { class: 'agent-feld' }, [
      el('span', { class: 'zeile-name', text: T(label) }), steuerelement, hinweis ? el('span', { class: 'zeile-neben', text: hinweis }) : null
    ]);
  }

  function auswahl(fid, label, werte, aktuell, bei) {
    const s = el('select', { class: 'feld', 'aria-label': T(label), data: { fid: fid } },
      werte.map(function (w) { return el('option', { value: String(w[0]), text: w[1] }); }));
    s.value = String(aktuell);
    s.addEventListener('change', function () { bei(s.value); });
    return s;
  }

  /* Die Vorgaben der token_policy.yaml für die gewählte Rolle (Denken, Ausgabebudget) übernehmen; der Captain kann sie danach ändern. */
  function politikAnwenden(rolle) {
    const pol = (S.politik || {})[rolle];
    if (!pol) return;
    F.denken = pol.denken;
    F.laenge = String([600, 1500, 3000, 6000].filter(function (o) { return o <= pol.max_token; }).pop() || 600);
  }

  /* Bausteine aus der Harness (Regeln, Wissen, Skills): drei Kästchen; was angekreuzt ist, kommt als Text in den Prompt und zählt gegen das Kontextbudget. */
  function bausteinWahl() {
    const zeilen = ['regeln', 'wissen', 'skills'].map(function (b) {
      const box = el('input', { type: 'checkbox', data: { fid: 'an:bb:' + b } });
      box.checked = F.bausteine.indexOf(b) >= 0;
      box.addEventListener('change', function () { F.bausteine = ['regeln', 'wissen', 'skills'].filter(function (x) { return x === b ? box.checked : F.bausteine.indexOf(x) >= 0; }); });
      return el('label', { class: 'agent-baustein', style: 'display:flex;gap:6px;align-items:center' }, [box, el('span', { text: T('bb_' + b) + ' – ' + T('bb_' + b + '_text') })]);
    });
    return el('div', { class: 'agent-feld' }, [el('span', { class: 'zeile-name', text: T('ag_bausteine') })].concat(zeilen, [el('span', { class: 'zeile-neben', text: T('ag_bausteine_hinweis') })]));
  }

  function vorlageVon(id) { return (S.vorlagen || []).filter(function (v) { return v.id === id; })[0] || null; }

  /* Gilt für diese Wahl die Unabhängigkeitsregel (ein Prüfer nicht auf dem Modell eines Bau-Agenten)? */
  function unabhaengigVerletzt() {
    const v = vorlageVon(F.vorlage);
    return !!v && (v.unabhaengig_von || []).length > 0 && (S.eigeneAgenten || []).some(function (a) {
      const weg = S.wegVon(a);
      return v.unabhaengig_von.indexOf(a.vorlage) >= 0 && !!weg && weg.id === F.wegId;
    });
  }

  /* Die SEDRA-Rolle wurde gewählt: ihre Vorgaben übernehmen und, wenn es das empfohlene Modell als Weg gibt, diesen vorwählen. */
  function vorlageGewaehlt(id) {
    F.vorlage = id;
    const v = vorlageVon(id);
    if (v && v.vorgabe && v.vorgabe.rolle) { F.rolle = v.vorgabe.rolle; politikAnwenden(F.rolle); F.temperatur = String(v.vorgabe.temperatur); F.laenge = String(v.vorgabe.max_token); }
    const emp = v && v.empfohlen && v.empfohlen.modell;
    const passend = emp ? S.wege.filter(function (w) { return w.route === 'lokal' && S.gleichesModell(w.model, emp); })[0] : null;
    if (passend) F.wegId = passend.id;
    neuzeichnen();
  }

  async function anlegen() {
    if (F.laeuft) return;
    F.fehler = ''; F.laeuft = true; neuzeichnen();
    let id = null;
    try {
      id = await S.neuerAgent(F.wegId, F.name, { rolle: F.rolle, anweisung: F.anweisung, temperatur: Number(F.temperatur), max_token: Number(F.laenge), vorlage: F.vorlage, zeitlimit: Number(F.zeit), kontext_token: Number(F.kontext), denken: F.denken, slot: Number(F.slot), bausteine: F.bausteine.slice(), werkzeuge: F.werkzeuge });
    } catch (e) { S.agentFehler = T('ag_anlegen_fehler', String((e && e.message) || '?').slice(0, 160)); }
    F.laeuft = false;
    if (id) {
      const neu = (S.eigeneAgenten || []).filter(function (a) { return a.id === id; })[0];
      F.name = ''; F.anweisung = ''; F.vorlage = ''; F.rolle = 'allgemein'; F.temperatur = '0.3'; F.laenge = '1500'; F.zeit = '0'; F.slot = '-1'; F.bausteine = []; F.werkzeuge = 'aus'; F.kontext = '0'; F.denken = 'standard';
      S.sag(T('ag_angelegt', neu ? neu.name : ''));
      S.schliesse('agent-neu');                                  /* der neue Agent ist gewählt: sein Chat steht rechts */
      S.z.seiteRechts = true; S.z.rechtsReiter = 'chat'; S.merke(); S.melde('layout'); S.melde('rechts');
    } else { F.fehler = S.agentFehler || T('ag_kein_weg'); neuzeichnen(); }
  }

  S.sonderBau['agent-neu'] = function () {
    if (!S.wege.some(function (w) { return w.id === F.wegId; })) F.wegId = S.wegGewaehlt || (S.wege[0] || {}).id || '';
    const v = vorlageVon(F.vorlage), emp = v && v.empfohlen && v.empfohlen.modell;
    const gleich = !!emp && S.wege.some(function (w) { return w.geladen && w.route === 'lokal' && S.gleichesModell(w.model, emp); });

    const name = el('input', { type: 'text', class: 'feld', maxlength: '40', placeholder: T('ag_name_vorgabe', String((S.eigeneAgenten || []).length + 1)), 'aria-label': T('ag_name_platz'), data: { fid: 'an:name' } });
    name.value = F.name;
    name.addEventListener('input', function () { F.name = name.value; });
    const anweisung = el('textarea', { class: 'feld', rows: '5', maxlength: '1500', placeholder: T('ag_anweisung_platz'), 'aria-label': T('ag_anweisung_platz'), data: { fid: 'an:anweisung' } });
    anweisung.value = F.anweisung;
    anweisung.addEventListener('input', function () { F.anweisung = anweisung.value; });

    /* Die Modelle als zwei Listen nebeneinander: links die Cloud-Modelle, rechts die lokalen (mit „nicht geladen“); ein Klick wählt. */
    function modellListe(titel, wege) {
      const liste = el('div', { class: 'agent-modelle-liste', role: 'listbox', 'aria-label': T(titel) },
        wege.length ? wege.map(function (w) {
          const an = w.id === F.wegId, wartet = w.route === 'lokal' && !w.geladen;
          return el('button', { class: 'listen-zeile' + (an ? ' gewaehlt' : ''), type: 'button', role: 'option', 'aria-selected': an ? 'true' : 'false', data: { fid: 'an:weg:' + w.id },
            on: { click: function () { F.wegId = w.id; neuzeichnen(); } } },
            [S.sym('agent', 14), el('span', { class: 'zeile-name', text: w.kurz || w.name }), el('span', { class: 'zustand ' + (wartet ? 'wartet' : 'aktiv'), text: T(wartet ? 'weg_nicht_geladen' : 'weg_bereit') })]);
        }) : [el('div', { class: 'leer', text: T('ag_modelle_keine') })]);
      return el('div', { class: 'agent-modelle-spalte' }, [el('span', { class: 'zeile-name', text: T(titel) + ' (' + wege.length + ')' }), liste]);
    }
    const modelle = el('div', { class: 'agent-modelle breit' }, [
      modellListe('ag_modelle_cloud', S.wege.filter(function (w) { return w.route === 'cloud'; })),
      modellListe('ag_modelle_lokal', S.wege.filter(function (w) { return w.route === 'lokal'; }))]);
    const vorlage = auswahl('an:vorlage', 'ag_vorlage', [['', T('ag_vorlage_keine')]].concat((S.vorlagen || []).map(function (x) { return [x.id, x.name]; })), F.vorlage, vorlageGewaehlt);
    const rolle = auswahl('an:rolle', 'ag_rolle', [['allgemein', T('ro_allgemein')], ['manager', T('ro_manager')], ['planer', T('ro_planer')], ['coder', T('ro_coder')], ['pruefer', T('ro_pruefer')], ['rueckblick', T('ro_rueckblick')]], F.rolle, function (x) { F.rolle = x; politikAnwenden(x); neuzeichnen(); });
    const temp = auswahl('an:temp', 'ag_temperatur', [['0.1', T('te_genau')], ['0.3', T('te_ausgewogen')], ['0.7', T('te_kreativ')]], F.temperatur, function (x) { F.temperatur = x; });
    const laenge = auswahl('an:laenge', 'ag_laenge', [['600', T('la_kurz')], ['1500', T('la_normal')], ['3000', T('la_lang')], ['6000', T('la_sehr_lang')]], F.laenge, function (x) { F.laenge = x; });

    const zeit = auswahl('an:zeit', 'ag_zeitlimit', [['0', T('zl_auto')]].concat([60, 120, 240, 480, 900, 1800].map(function (s) { return [String(s), T('zl_min', s / 60)]; })), F.zeit, function (x) { F.zeit = x; });
    const kontextBudget = auswahl('an:kontext', 'ag_kontext', [['0', T('kb_auto')], ['6000', T('kb_sparsam')], ['24000', T('kb_gross')], ['48000', T('kb_sehr_gross')]], F.kontext, function (x) { F.kontext = x; });
    const denken = auswahl('an:denken', 'ag_denken', [['standard', T('dk_standard')], ['aus', T('dk_aus')]], F.denken, function (x) { F.denken = x; });
    const slotWahl = auswahl('an:slot', 'ag_slot', [['-1', T('sl_auto')]].concat(Array.from({ length: Math.max(S.slots || 1, 1) }, function (_x, i) { return [String(i), T('sl_nr', i)]; })), F.slot, function (x) { F.slot = x; });
    const werkzeugeWahl = auswahl('an:werkzeuge', 'ag_werkzeuge', [['aus', T('wz_aus')], ['lesen', T('wz_lesen')]], F.werkzeuge, function (x) { F.werkzeuge = x; });
    const knopf = el('button', { class: 'knopf', type: 'button', disabled: F.laeuft || !S.wege.length, data: { fid: 'an:anlegen' }, on: { click: anlegen } },
      [T(F.laeuft ? 'ag_wird_angelegt' : 'ag_jetzt_anlegen')]);

    /* Zwei Spalten, damit die Seite auch in dem niedrigen mittleren Bereich nicht lang wird; der Knopf steht in einer festen Fußzeile und ist immer zu sehen. */
    const spalten = el('div', { class: 'agent-seite-spalten' }, [
      el('div', { class: 'breit' }, [el('span', { class: 'zeile-name', text: T('ag_modell_wahl') }), modelle, S.wege.length ? null : el('span', { class: 'zeile-neben', text: T('weg_keine') })]),
      feld('ag_name_platz', name),
      feld('ag_vorlage', vorlage, v ? v.beschreibung : ''),
      feld('ag_rolle', rolle),
      emp ? el('span', { class: 'zeile-neben breit', role: 'status', text: T('ag_empfohlen', emp) + ' · ' + (gleich ? T('ag_geladen_ja') : T('ag_geladen_nein', S.lokalesModell || '–')) }) : null,
      unabhaengigVerletzt() ? el('span', { class: 'zeile-neben breit', role: 'alert', text: T('ag_unabhaengig') }) : null,
      feld('ag_temperatur', temp), feld('ag_laenge', laenge),
      feld('ag_zeitlimit', zeit, T('ag_zeitlimit_hinweis')),
      feld('ag_kontext', kontextBudget, T('ag_kontext_hinweis')), feld('ag_denken', denken, T('ag_denken_hinweis')), feld('ag_slot', slotWahl, T('ag_slot_hinweis')), feld('ag_werkzeuge', werkzeugeWahl, T('ag_werkzeuge_hinweis')),
      el('div', { class: 'breit' }, [bausteinWahl()]),
      el('div', { class: 'breit' }, [feld('ag_anweisung_platz', anweisung)])
    ]);
    return el('div', { class: 'agent-seite', role: 'tabpanel', 'aria-label': T('ag_neu') }, [
      el('div', { class: 'agent-seite-body' }, [
        el('h1', { text: T('ag_neu') }),
        el('p', { class: 'zeile-neben', text: S.quelle === 'echt' ? T('ag_seite_unter_projekt') : T('ag_ohne_projekt') }),
        spalten
      ]),
      el('div', { class: 'agent-seite-fuss' }, [knopf, F.fehler ? el('div', { class: 'zustand fehler', role: 'alert', text: F.fehler }) : null])
    ]);
  };
})(window);
