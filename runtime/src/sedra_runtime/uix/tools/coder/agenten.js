/* Sedra IDE: Agenten-Ansicht links (Agentenliste, Verlauf "Letzte", Eingabe, Plan/Act, Auto-Freigabe). Attrappe. */
(function (root) {
  'use strict';
  const S = root.SIDE, el = S.el, T = S.T;
  S.agentGewaehlt = 'hermes';
  let entwurf = '';

  /* Nachricht in den Beispiel-Chat legen. Es wird nichts gesendet. */
  S.sende = function (text) {
    text = String(text || '').trim();
    if (!text) return;
    S.CHAT.push({ von: T('ch_ich'), ich: true, text: text });
    S.CHAT.push({ von: 'Hermes', ich: false, text: T('ch_antwort', T(S.z.agentModus === 'plan' ? 'ag_plan' : 'ag_act')) });
    S.melde('chat');
  };
  S.zeigeAgent = function (id) {
    S.agentGewaehlt = id;
    S.z.seiteRechts = true;
    S.z.rechtsReiter = 'detail';
    S.merke();
    S.melde('layout');
    S.melde('rechts');
    S.melde('seite');
  };

  function agentZeile(a) {
    return el('div', {
      class: 'listen-zeile' + (a.id === S.agentGewaehlt ? ' gewaehlt' : ''), role: 'listitem', tabindex: '0', data: { fid: 'ag:' + a.id },
      on: { click: function () { S.zeigeAgent(a.id); }, keydown: function (ev) { if (ev.key === 'Enter') S.zeigeAgent(a.id); } }
    }, [
      S.sym('agent', 14),
      el('span', { class: 'zeile-name', text: a.name }),
      el('span', { class: 'zustand ' + a.zustand, text: T('zs_' + a.zustand) })
    ]);
  }

  /* Eigener Agent (echt): Zeile mit Name und Zustand; mehrere können gleichzeitig antworten. */
  function eigenerAgent(a) {
    const laeuft = !!S.agentLaeuft[a.id];
    const weg = S.wegVon(a);
    const bereit = !weg || weg.route !== 'lokal' || weg.geladen;          /* ein lokaler Agent antwortet nur, wenn sein Modell geladen ist */
    return el('div', {
      class: 'listen-zeile' + (a.id === S.agentWahl ? ' gewaehlt' : ''), role: 'listitem', tabindex: '0', data: { fid: 'ca:' + a.id },
      on: { click: function () { S.waehleAgent(a.id); }, keydown: function (ev) { if (ev.key === 'Enter') S.waehleAgent(a.id); } }
    }, [
      S.sym('agent', 14),
      el('span', { class: 'zeile-name', text: a.name }),
      el('span', { class: 'zustand ' + (laeuft ? 'aktiv' : (bereit ? 'bereit' : 'wartet')), text: T(laeuft ? 'ag_denkt' : (bereit ? 'weg_bereit' : 'weg_nicht_geladen')) })
    ]);
  }

  /* Formular „Neuer Agent“: Name und das Modell, mit dem er laufen soll (Auswahl aus den bereiten Wegen). */
  function neuerAgentFormular() {
    const name = el('input', { type: 'text', class: 'feld', placeholder: T('ag_name_platz'), 'aria-label': T('ag_name_platz'), data: { fid: 'ca:name' } });
    const modell = el('select', { class: 'feld', 'aria-label': T('ag_modell_wahl'), data: { fid: 'ca:modell' } },
      S.wege.map(function (w) { return el('option', { value: w.id, text: w.name }); }));
    modell.value = S.wegGewaehlt || '';
    /* Optionen nach dem Hermes-Vorbild: Rolle (Planer, Coder, Prüfer, Rückblick), eigene Anweisung, Temperatur, Antwortlänge */
    function wahl(fid, label, werte, vorgabe) {
      const s = el('select', { class: 'feld', 'aria-label': T(label), data: { fid: fid } },
        werte.map(function (w) { return el('option', { value: String(w[0]), text: T(w[1]) }); }));
      s.value = String(vorgabe);
      return [el('span', { class: 'zeile-neben', text: T(label) }), s];
    }
    /* SEDRA-Rolle (Harness-Vorlage): Manager, Prüfer, Bauagent …; der Rollentext kommt vom Server, die Beschreibung steht darunter */
    const vorlage = el('select', { class: 'feld', 'aria-label': T('ag_vorlage'), data: { fid: 'ca:vorlage' } },
      [el('option', { value: '', text: T('ag_vorlage_keine') })].concat((S.vorlagen || []).map(function (v) { return el('option', { value: v.id, text: v.name }); })));
    const vorlageInfo = el('span', { class: 'zeile-neben', text: '' });
    const rolle = wahl('ca:rolle', 'ag_rolle', [['allgemein', 'ro_allgemein'], ['planer', 'ro_planer'], ['coder', 'ro_coder'], ['pruefer', 'ro_pruefer'], ['rueckblick', 'ro_rueckblick']], 'allgemein');
    const temp = wahl('ca:temp', 'ag_temperatur', [[0.1, 'te_genau'], [0.3, 'te_ausgewogen'], [0.7, 'te_kreativ']], 0.3);
    const laenge = wahl('ca:laenge', 'ag_laenge', [[600, 'la_kurz'], [1500, 'la_normal'], [3000, 'la_lang']], 1500);
    /* Unabhängigkeit (WQ-2): ein Prüfer soll nicht auf demselben Modell laufen wie ein Bau-Agent; die Warnung erscheint, sonst nichts */
    const warnung = el('span', { class: 'zeile-neben', role: 'status', text: '' });
    function pruefeUnabhaengig() {
      const v = (S.vorlagen || []).filter(function (x) { return x.id === vorlage.value; })[0];
      const gleich = v && (v.unabhaengig_von || []).length && (S.eigeneAgenten || []).some(function (a) {
        const weg = S.wegVon(a);
        return (v.unabhaengig_von.indexOf(a.vorlage) >= 0) && !!weg && weg.id === modell.value;
      });
      warnung.textContent = gleich ? T('ag_unabhaengig') : '';
    }
    const empfehlung = el('span', { class: 'zeile-neben', role: 'status', text: '' });
    vorlage.addEventListener('change', function () {            /* die Vorgaben der SEDRA-Rolle setzen; der Captain kann sie danach ändern */
      const v = (S.vorlagen || []).filter(function (x) { return x.id === vorlage.value; })[0];
      vorlageInfo.textContent = v ? v.beschreibung : '';
      const emp = v && v.empfohlen && v.empfohlen.modell;           /* das Modell, das die Vorlage empfiehlt (aus dem Rezept des Captains) */
      const passend = emp ? S.wege.filter(function (w) { return w.route === 'lokal' && S.gleichesModell(w.model, emp); })[0] : null;          /* der lokale Weg mit diesem Modell */
      const gleich = !!passend && passend.geladen;
      empfehlung.textContent = emp ? T('ag_empfohlen', emp) + ' · ' + (gleich ? T('ag_geladen_ja') : T('ag_geladen_nein', S.lokalesModell || '–')) : '';
      if (passend) modell.value = passend.id;                        /* auch ein noch nicht geladenes Modell wird vorgewählt: der Agent wartet darauf */
      if (v && v.vorgabe && v.vorgabe.rolle) { rolle[1].value = v.vorgabe.rolle; temp[1].value = String(v.vorgabe.temperatur); laenge[1].value = String(v.vorgabe.max_token); }
      pruefeUnabhaengig();
    });
    modell.addEventListener('change', pruefeUnabhaengig);
    const anweisung = el('textarea', { class: 'feld', rows: '3', maxlength: '1500', placeholder: T('ag_anweisung_platz'), 'aria-label': T('ag_anweisung_platz'), data: { fid: 'ca:anweisung' } });
    const anlegen = el('button', { type: 'button', data: { fid: 'ca:anlegen' }, on: { click: async function () {
      const id = await S.neuerAgent(modell.value, name.value, { rolle: rolle[1].value, anweisung: anweisung.value, temperatur: Number(temp[1].value), max_token: Number(laenge[1].value), vorlage: vorlage.value });
      if (id) { S.agentFormOffen = false; S.melde('seite'); }
    } } }, [T('ag_anlegen')]);
    const hinweis = S.wege.length ? null : el('div', { class: 'leer', text: T('weg_keine') });
    return el('div', { class: 'agent-formular', style: 'padding:6px 4px;display:flex;flex-direction:column;gap:6px' }, [
      el('span', { class: 'zeile-name', text: T('ag_modell_wahl') }), modell, name,
      el('span', { class: 'zeile-neben', text: T('ag_vorlage') }), vorlage, vorlageInfo, empfehlung, ...rolle, ...temp, ...laenge, warnung, anweisung, anlegen, hinweis
    ]);
  }

  S.ansichten.agenten = function () {
    const agenten = el('div', { role: 'list' });
    if (S.quelle === 'echt' || !S.z.beispiel) {          /* Produktivmodus: echte Agenten, auch ohne Projekt */
      (S.eigeneAgenten || []).forEach(function (a) { agenten.appendChild(eigenerAgent(a)); });
      agenten.appendChild(el('button', {
        class: 'listen-zeile', type: 'button', role: 'listitem', data: { fid: 'ca:neu' }, style: 'width:100%;padding-left:4px',
        'aria-expanded': S.agentFormOffen ? 'true' : 'false',
        on: { click: function () { S.agentFormOffen = !S.agentFormOffen; S.melde('seite'); } }
      }, [S.sym('agent', 14), el('span', { class: 'zeile-name', text: T('ag_neu') })]));
      if (S.agentFormOffen) agenten.appendChild(neuerAgentFormular());
      S.wege.forEach(function (w) {
        agenten.appendChild(el('div', {
          class: 'listen-zeile' + (w.id === S.wegGewaehlt ? ' gewaehlt' : ''), role: 'listitem', tabindex: '0', data: { fid: 'weg:' + w.id },
          on: { click: function () { S.waehleWeg(w.id); }, keydown: function (ev) { if (ev.key === 'Enter') S.waehleWeg(w.id); } }
        }, [S.sym('agent', 14), el('span', { class: 'zeile-name', text: w.name }), el('span', { class: 'zustand ' + (w.route === 'lokal' && !w.geladen ? 'wartet' : 'aktiv'), text: T(w.route === 'lokal' && !w.geladen ? 'weg_nicht_geladen' : 'weg_bereit') })]));
      });
      if (!S.wege.length) agenten.appendChild(el('div', { class: 'leer', text: T(S.wegeGeladen ? 'weg_keine' : 'weg_laedt') }));
      if (S.quelle !== 'echt') agenten.appendChild(el('div', { class: 'leer', text: T('ag_ohne_projekt') }));
    } else {
      S.AGENTEN.forEach(function (a) { agenten.appendChild(agentZeile(a)); });
    }

    const letzte = el('div', { role: 'list' });
    (S.z.beispiel ? S.SITZUNGEN : []).forEach(function (s) {
      letzte.appendChild(el('button', {
        class: 'karte', type: 'button', role: 'listitem', data: { fid: 'lz:' + s.id },
        on: { click: function () { S.z.seiteRechts = true; S.z.rechtsReiter = 'sitzungen'; S.merke(); S.melde('layout'); S.melde('rechts'); } }
      }, [
        el('div', { class: 'karte-kopf' }, [el('span', { text: s.titel }), el('span', { class: 'zeile-neben', text: s.zeit })]),
        el('div', { class: 'karte-text', text: s.agent + ': ' + s.text })
      ]));
    });
    if (!letzte.childElementCount) letzte.appendChild(el('div', { class: 'leer', text: T('leer_sitzungen') }));

    const feld = el('textarea', {
      class: 'feld', placeholder: T('ag_platz'), 'aria-label': T('ag_platz'), data: { fid: 'ag:feld' },
      on: {
        input: function () { entwurf = feld.value; },
        keydown: function (ev) { if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); ab(); } }
      }
    });
    feld.value = entwurf;
    function ab() {
      if (!feld.value.trim()) return;
      S.sende(feld.value);
      entwurf = ''; feld.value = '';
      S.z.seiteRechts = true; S.z.rechtsReiter = 'chat'; S.merke();
      S.melde('layout'); S.melde('rechts');
    }
    function modus(m) {
      return el('button', {
        type: 'button', 'aria-pressed': S.z.agentModus === m ? 'true' : 'false', data: { fid: 'ag:m:' + m },
        on: { click: function () { S.z.agentModus = m; S.merke(); S.melde('seite'); } }
      }, [T('ag_' + m)]);
    }
    const auto = el('button', {
      class: 'listen-zeile', type: 'button', 'aria-pressed': S.z.autoFreigabe ? 'true' : 'false', data: { fid: 'ag:auto' },
      style: 'width:100%;padding-left:4px',
      on: { click: function () { S.z.autoFreigabe = !S.z.autoFreigabe; S.merke(); S.melde('seite'); } }
    }, [
      el('span', { class: 'zeile-name', text: T('ag_auto') + ' ' + T(S.z.autoFreigabe ? 'ag_auto_an' : 'ag_auto_aus') }),
      S.sym(S.z.autoFreigabe ? 'haken' : 'pfeilR', 12)
    ]);
    const fuss = el('div', { class: 'seite-fuss' }, [
      auto, feld,
      el('div', { class: 'knopf-reihe', style: 'margin-top:6px;justify-content:space-between' }, [
        el('span', { class: 'umschalter', role: 'group', 'aria-label': T('ag_modus') }, [modus('plan'), modus('act')]),
        S.symKnopf('senden', T('ch_senden'), ab, { data: { fid: 'ag:senden' } })
      ])
    ]);

    const inhalt = el('div', { class: 'seite-inhalt' }, [
      el('div', { class: 'agent-kopf' }, [S.sym('agent', 44), el('span', { text: T('ag_frage') }),
        S.z.beispiel ? el('span', { class: 'beispiel-marke', text: T('beispiel') }) : null]),
      S.abschnitt('abs:agenten', T('ag_liste'), agenten, el('span', { class: 'zahl', text: String(S.quelle === 'echt' || !S.z.beispiel ? (S.eigeneAgenten || []).length : S.AGENTEN.length) })),
      S.quelle === 'echt' || !S.z.beispiel ? S.abschnitt('abs:kette', T('ke_titel'), S.ketteAnsicht()) : null,
      S.abschnitt('abs:letzte', T('ag_letzte'), letzte)
    ]);
    return { titel: T('an_agenten'), inhalt: inhalt, fuss: fuss };
  };
})(window);
