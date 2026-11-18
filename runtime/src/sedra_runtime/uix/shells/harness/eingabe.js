// Harness-Shell – das Eingabefeld (HS-17, HS-53): mehrzeilig, Enter sendet, Umschalt+Enter neue Zeile; Stopp-Knopf (und Esc, shell.js).
// Daneben: „+“ (Datei des Projekts anhängen – Stufe 6, anhang.js), das Schild (wer in dieser Sitzung freigibt), das Modell (Steuerung aus modell.js), das Mikrofon
// (öffnet den Rekorder in den Einstellungen). `/` zeigt die Befehle, `@` die Dateien. Ohne geladenes Modell steht
// „Kein Modell geladen – Modell wählen“ da, statt still zu scheitern. In einer leeren Sitzung steht darunter die Projektwahl (HS-04).

(function(){
  const root = typeof window !== 'undefined' ? window : globalThis;
  const d = ()=>root.sedraDom;
  const EINKLAPP_SCHLUESSEL = 'sedra.harness.eingabe.zu';
  const BEFEHLE = [['/neu', 'neue Sitzung'], ['/stopp', 'laufende Antwort abbrechen'], ['/titel Name', 'Sitzung umbenennen'], ['/slot 0|1|2|auto', 'Platz im Modellserver (Pool: Manager 0, Angestellte 1 und 2)'], ['/seite', 'Seitenleiste ein/aus'], ['/start', 'Start-Menü (Apps, Oberflächen)'], ['/einstellungen', 'Einstellungen'], ['/export', 'Sitzung als Markdown speichern']];

  function mount(S){
    const box = S.el.eingabe;
    const feld = d().el('textarea', 'hs-feld');
    feld.rows = 1;
    feld.placeholder = 'Nachricht an SEDRA – Enter sendet, Umschalt+Enter neue Zeile, / für Befehle';
    feld.setAttribute('aria-label', 'Nachricht an SEDRA');
    feld.maxLength = 8000;
    const vorschlag = d().el('div', 'hs-vorschlag'); vorschlag.hidden = true;
    const plus = d().el('button', 'hs-rund', '+'); plus.type = 'button';
    plus.title = 'Datei des Projekts anhängen (oder @ tippen)'; plus.setAttribute('aria-label', 'Datei anhängen');
    plus.onclick = ()=>root.sedraHarness.anhang.oeffnen(S);                          // Stufe 6 (HS-82)
    const schild = d().el('button', 'hs-schild', '⛨ Captain gibt frei'); schild.type = 'button';
    schild.setAttribute('aria-expanded', 'false'); schild.setAttribute('aria-haspopup', 'true');
    schild.title = 'Wer in dieser Sitzung freigibt: der Captain (Karte im Verlauf oder Posteingang). Aufgaben-Freigaben stehen im Reiter „Freigaben“. Klick: Optionen zur Gesprächsführung (Denken, Gedanken ans Modell, Budget).';
    const optionen = root.sedraHarness.gespraechsoptionen.panel(S);                    // aufklappbar unter dem Schild (03.11.2026)
    schild.onclick = ()=>optionen.umschalten(schild);
    S.api('/api/harness/katalog').then(k=>{                    // HS-17/HS-26: das Schild sagt, wer freigibt und nach welchem Katalog
      if(k.fehler){ schild.textContent = '⛨ Katalog ungültig'; schild.classList.add('warn'); schild.title = 'Freigabe-Katalog: ' + k.fehler + ' – nur lesende Werkzeuge.'; return; }
      schild.textContent = '⛨ Captain gibt frei · Katalog ' + k.regeln.length + ' Regeln' + (k.quelle === 'vorlage' ? ' (Vorlage)' : '');
      S._eingabe.schildBasis = schild.textContent; S._eingabe.katalog = k;
      schildZeigen(S);
      schild.title = 'Freigabe-Katalog: ' + k.regeln.map(r=>r.id + ' = ' + r.stufe).join(', ') + '. Ohne Regel entscheidet der Captain; feste Vorbehalte gehen immer an ihn.';
    }).catch(()=>{});
    const modell = d().el('button', 'hs-modell', '…'); modell.type = 'button';
    modell.onclick = ()=>modellMenue(S);
    const kontext = d().el('span', 'hs-kontext', ''); kontext.hidden = true; kontext.setAttribute('role', 'status');          // Füllstand des Kontextfensters (02.11.2026)
    const mikro = d().el('button', 'hs-rund', '🎙'); mikro.type = 'button';
    mikro.title = 'Rekorder (Aufnahme) öffnen'; mikro.setAttribute('aria-label', 'Rekorder öffnen');
    // A3 (1.11.): mit `umschalter: menue` gibt es keinen Hub-Chip – der Rekorder ist der Punkt Sprache → Rekorder der Einstellungen (eingehängtes Werkzeug `aufnahme`)
    mikro.onclick = ()=>root.sedraHarness.einstellungen.oeffnen(S, 'sprache/rekorder');
    const senden = d().el('button', 'hs-senden p', 'Senden'); senden.type = 'button';
    senden.setAttribute('aria-label', 'Senden');
    const projekt = d().el('select', 'hs-projektwahl'); projekt.setAttribute('aria-label', 'Projekt der neuen Sitzung');
    const projektZeile = d().el('label', 'hs-projektzeile');
    const baustein = (id, ...kinder)=>{ const g = d().el('span', 'hs-baustein-gruppe'); g.dataset.baustein = id; g.append(...kinder); return g; };      // Baukasten (bausteine.js): Kennung je Teil
    projektZeile.append(baustein('projekt', d().el('span', 'hs-leise', 'Projekt'), projekt));
    const vorlage = d().el('select', 'hs-projektwahl'); vorlage.setAttribute('aria-label', 'Vorlage der neuen Sitzung');
    projektZeile.append(baustein('vorlage', d().el('span', 'hs-leise', 'Vorlage'), vorlage));
    const kein = d().el('div', 'hs-kein-modell'); kein.hidden = true;
    const zeile = d().el('div', 'hs-eingabe-zeile');
    const werkzeuge = d().el('div', 'hs-eingabe-leiste');
    const vormerk = d().el('button', 'hs-vormerk-knopf', 'Vormerken'); vormerk.type = 'button'; vormerk.hidden = true;          // nur während einer Antwort, mit Text im Feld
    vormerk.title = 'Die Nachricht geht raus, sobald die Antwort fertig ist (Enter)';
    werkzeuge.append(plus, schild, modell, kontext, d().el('span', 'hs-luecke'), mikro, vormerk, senden);
    [['plus', plus], ['schild', schild], ['modell', modell], ['mikro', mikro], ['senden', senden]].forEach(([id, el])=>{ el.dataset.baustein = id; });          // Baukasten (bausteine.js)
    zeile.append(feld, werkzeuge);
    const vorlageHinweis = d().el('div', 'hs-vorlage-hinweis'); vorlageHinweis.hidden = true; vorlageHinweis.setAttribute('role', 'note');       // Wofür die gewählte Vorlage da ist (MasterChat u. a.)
    const vorgemerkt = d().el('div', 'hs-vorgemerkt'); vorgemerkt.id = 'hs-vorgemerkt'; vorgemerkt.hidden = true; vorgemerkt.setAttribute('role', 'status');
    const zurueck = d().el('button', 'hs-knopf hs-klein', 'Zurücknehmen'); zurueck.type = 'button';
    vorgemerkt.append(d().el('span', null, 'Vorgemerkt – geht raus, sobald die Antwort fertig ist. Du kannst den Text noch ändern.'), zurueck);
    zurueck.onclick = ()=>{ vormerken(S, false); feld.focus(); };
    vormerk.onclick = ()=>absenden(S);
    // Einklappen (Captain): der Knopf oben am Eingabebereich klappt Feld, Leisten und Hinweise zu einer schmalen Zeile zusammen. Der Zustand bleibt je Gerät erhalten.
    const zuKnopf = d().el('button', 'hs-eingabe-knopf', '▾ Eingabe einklappen'); zuKnopf.type = 'button';
    zuKnopf.setAttribute('aria-expanded', 'true'); zuKnopf.title = 'Eingabebereich ein- und ausklappen';
    box.append(zuKnopf, kein, vorschlag, optionen.el, zeile, vorgemerkt, projektZeile, vorlageHinweis);
    S._eingabe = {box, feld, senden, vormerk, vorgemerkt, modell, kontext, projekt, vorlage, vorlageHinweis, projektZeile, kein, vorschlag, schild, schildBasis: schild.textContent, zuKnopf};
    zuKnopf.onclick = ()=>eingabeZu(S, !box.classList.contains('hs-eingabe-zu'));
    let gemerkt = false;
    try{ gemerkt = localStorage.getItem(EINKLAPP_SCHLUESSEL) === '1'; }catch(_e){}
    if(gemerkt) eingabeZu(S, true);
    S._eingabe.ordner = root.sedraHarness.projekt ? root.sedraHarness.projekt.knoepfe(S, projektZeile, projekt) : null;    // P0 M3: Ordner öffnen, Vorgabe merken
    vorlage.addEventListener('change', ()=>root.sedraHarness.vorlagenhinweis.zeigen(S));
    projekt.addEventListener('change', ()=>{ if(S._eingabe.ordner) S._eingabe.ordner.zeigen(); const a = S.aktive(); if(a && a.zeigeLeer && a.leer()) a.zeigeLeer(); });

    const groesse = ()=>{ feld.style.height = 'auto'; feld.style.height = Math.min(feld.scrollHeight, Math.round(root.innerHeight * 0.4)) + 'px'; };
    feld.addEventListener('input', ()=>{ groesse(); hilfe(S); if(S._vormerk && !feld.value.trim()) vormerken(S, false); zustand(S); });       // Text weg → die Vormerkung auch
    feld.addEventListener('keydown', e=>{
      if(e.key === 'Tab' && !e.shiftKey && root.sedraHarness.vorschlaege && root.sedraHarness.vorschlaege.erstenUebernehmen(S)){ e.preventDefault(); return; }       // Tab übernimmt den ersten Vorschlag
      if(e.key === 'Enter' && !e.shiftKey && !e.isComposing){ e.preventDefault(); absenden(S); }
    });
    senden.onclick = ()=>{ const a = S.aktive(); if(a && a.laeuft()) a.stoppen(); else absenden(S); };
    S._groesse = groesse;
  }

  function hilfe(S){
    const e = S._eingabe, t = e.feld.value;
    e.vorschlag.replaceChildren();
    if(t.startsWith('/') && !t.includes('\n')){
      BEFEHLE.filter(([b])=>b.startsWith(t.split(' ')[0]) || t === '/').forEach(([b, was])=>{
        const r = d().clickable(d().el('div', 'hs-vorschlag-zeile'), ()=>{ e.feld.value = b.split(' ')[0] + (b.includes(' ') ? ' ' : ''); e.feld.focus(); hilfe(S); });
        r.append(d().el('b', null, b), d().el('small', 'hs-leise', was));
        e.vorschlag.append(r);
      });
    }else if(/(^|\s)@\S*$/.test(t)){
      root.sedraHarness.anhang.vorschlaege(S, t.match(/(^|\s)@(\S*)$/)[2] || '');          // Stufe 6 (HS-84): Dateien des Projekts vorschlagen
    }else if(root.sedraHarness.vorschlaege){
      root.sedraHarness.vorschlaege.planen(S);                                              // Vorhersagen aus gelobten und korrigierten Antworten (vorschlaege.js)
    }
    e.vorschlag.hidden = !e.vorschlag.childNodes.length;
  }

  async function befehl(S, text){
    const [b, ...rest] = text.trim().split(/\s+/);
    const a = S.aktive();
    if(b === '/neu'){ root.sedraHarness.reiter.neu(S); return true; }
    if(b === '/stopp'){ if(a) a.stoppen(); return true; }
    if(b === '/seite'){ S.seiteUmschalten(); return true; }
    if(b === '/start'){ root.sedraHarness.startmenue.oeffnen(S); return true; }        // Stufe 4 (HS-40)
    if(b === '/einstellungen'){ root.sedraHarness.einstellungen.oeffnen(S, rest[0]); return true; }   // Stufe 5 (HS-42): /einstellungen [gruppe/punkt]
    if(b === '/export'){                                                               // V6 (1.11.)
      if(!a || !/^S-/.test(a.id)){ S.hinweis('Erst eine Nachricht senden – dann gibt es die Sitzung.'); return true; }
      await root.sedraHarness.seite.exportieren(S, a.id); return true;
    }
    if(b === '/slot'){                                                                 // Pool: feste Plätze für Manager (0) und Angestellte (1, 2); auto = der Server wählt
      if(!a || !/^S-/.test(a.id)){ S.hinweis('Erst eine Nachricht senden – dann gibt es die Sitzung.'); return true; }
      const w = (rest[0] || '').toLowerCase();
      if(w !== 'auto' && !/^\d{1,2}$/.test(w)){ S.hinweis('Benutzung: /slot 0, /slot 1, /slot 2 oder /slot auto.', 'bad'); return true; }
      await S.api('/api/harness/sitzungen/' + a.id, {method: 'PATCH', body: {slot: w === 'auto' ? null : Number(w)}});
      S.hinweis(w === 'auto' ? 'Slot: der Server wählt.' : 'Slot ' + w + ' gilt ab der nächsten Nachricht.');
      return true;
    }
    if(b === '/titel'){
      if(!a || !/^S-/.test(a.id)){ S.hinweis('Erst eine Nachricht senden – dann gibt es die Sitzung.'); return true; }
      await S.api('/api/harness/sitzungen/' + a.id, {method: 'PATCH', body: {titel: rest.join(' ')}});
      await S.sitzungenLaden();
      return true;
    }
    return false;
  }

  async function absenden(S){
    const e = S._eingabe, a = S.aktive();
    const text = e.feld.value.trim();
    if(!text || !a) return;
    if(a.laeuft()){                                       // Eingabe während der Antwort: Befehle gehen sofort (/stopp), alles andere wird vorgemerkt und bleibt bis zum Absenden änderbar
      if(text.startsWith('/') && !text.includes('\n')){
        try{ if(await befehl(S, text)){ e.feld.value = ''; hilfe(S); S._groesse(); zustand(S); } }
        catch(err){ S.hinweis('Befehl fehlgeschlagen: ' + err.message, 'bad'); }
        return;
      }
      vormerken(S, true); return;
    }
    if(text.startsWith('/') && !text.includes('\n')){
      try{ if(await befehl(S, text)){ e.feld.value = ''; hilfe(S); S._groesse(); return; } }
      catch(err){ S.hinweis('Befehl fehlgeschlagen: ' + err.message, 'bad'); return; }
    }
    e.feld.value = ''; hilfe(S); S._groesse();
    const ok = await a.senden(text, e.projekt.value || undefined, e.vorlage.value || undefined);
    if(!ok && !e.feld.value) e.feld.value = text;        // nichts verloren, wenn es nicht ging
    S._groesse();
    zustand(S);
  }

  // eine Nachricht für nach der Antwort vormerken (an) oder zurücknehmen (aus); gesendet wird in zustand(), wenn die Antwort der Sitzung fertig ist
  function vormerken(S, an){
    const e = S._eingabe, a = S.aktive();
    S._vormerk = an && a ? {sid: a.id} : null;
    e.vorgemerkt.hidden = !S._vormerk;
    e.feld.setAttribute('aria-describedby', S._vormerk ? 'hs-vorgemerkt' : '');
  }

  function zustand(S){
    const e = S._eingabe; if(!e) return;
    const a = S.aktive();
    const laeuft = !!(a && a.laeuft());
    e.vormerk.hidden = !(laeuft && e.feld.value.trim() && !S._vormerk);
    if(S._vormerk && !laeuft){
      const gleich = !!a && S._vormerk.sid === a.id && !!e.feld.value.trim();
      vormerken(S, false);
      if(gleich) setTimeout(()=>absenden(S), 0);          // die Antwort ist fertig: die vorgemerkte Nachricht geht jetzt raus
    }
    e.senden.textContent = laeuft ? 'Stopp' : 'Senden';
    e.senden.classList.toggle('stopp', laeuft);
    e.senden.title = laeuft ? 'Antwort abbrechen (Esc)' : 'Senden (Enter)';
    e.senden.setAttribute('aria-label', laeuft ? 'Antwort abbrechen' : 'Senden');
    e.projektZeile.hidden = !(a && !/^S-/.test(a.id));
    if(e.ordner){ e.ordner.zeigen(); if(e.projektZeile.hidden) e.ordner.formular.schliessen(); }
  }

  function fuer(S, a){
    S.el.eingabe.classList.toggle('hs-aus', !!a && /^(aufgaben|lauf|diff|app|einstellungen|builder):/.test(String(a.id)));      // in Aufgaben-, Lauf-, Diff-, App- und Einstellungs-Reitern gibt es nichts zu schreiben
    zustand(S); fokus(S); schildZeigen(S); kontextZeigen(S);modellZeigen(S);
    if(S.tokenLaden) S.tokenLaden();
  }

  // Wie voll das Fenster der aktiven Sitzung ist (aus der letzten Antwort: `kontext`-Ereignis live, danach die Sitzungszeile). Warnung ab 80 %, deutlich ab 90 %.
  function kontextZeigen(S){
    const e = S._eingabe; if(!e || !e.kontext) return;
    const a = S.aktive(), k = S.kontextStand;
    if(!a || !k || k.sitzung !== a.id || !k.fenster){ e.kontext.hidden = true; return; }
    const pro = Math.min(100, Math.round(100 * k.belegt / k.fenster));
    const zahl = n=>Number(n).toLocaleString('de-DE');
    e.kontext.hidden = false;
    e.kontext.textContent = 'Kontext ' + pro + ' %';
    e.kontext.title = zahl(k.belegt) + ' von ' + zahl(k.fenster) + ' Token belegt' + (pro >= 80 ? ' – es wird eng: bei 90 % kürzt SEDRA alte Ergebnisse, bei 95 % antwortet es ohne Werkzeuge. Neue Sitzung oder größeres Fenster erwägen.' : '.');
    e.kontext.classList.toggle('warn', pro >= 80 && pro < 90);
    e.kontext.classList.toggle('bad', pro >= 90);
  }

  // HS-17/HS-26/HS-27: das Schild sagt, wer in dieser Sitzung freigibt – der Captain, der Vorarbeiter für Stufe „vorarbeiter“ – und welche Aufgabe gilt.
  function schildZeigen(S){
    const e = S._eingabe; if(!e) return;
    const a = S.aktive();
    const sid = a && /^S-/.test(a.id) ? a.id : null;
    const s = sid && S.sitzung(sid);
    const vorarbeiter = S.vorarbeiter && s ? S.vorarbeiter[s.projekt] : null;
    let text = e.schildBasis, hinweis = e.schild.title;
    if(vorarbeiter && vorarbeiter.sitzung_id === sid){ text = '⚑ Du bist Vorarbeiter · was dem Captain vorbehalten ist, bleibt bei ihm'; }     // A21: Sätze statt Stufen-Namen
    else if(vorarbeiter){ text = text.replace('Captain gibt frei', 'Vorarbeiter gibt frei, was der Katalog ihm überlässt'); }
    const aufgabe = (S.aufgaben || []).find(x=>x.status === 'aktiv' && sid && x.sitzungen.indexOf(sid) >= 0);
    if(aufgabe){
      const rest = [aufgabe.rest_aufrufe !== null && aufgabe.rest_aufrufe !== undefined ? 'Rest ' + aufgabe.rest_aufrufe : null, aufgabe.rest_min !== null && aufgabe.rest_min !== undefined ? root.sedraHarness.aufgabe.minuten(aufgabe) : null].filter(Boolean).join(', ');
      text += ' · Aufgabe ' + aufgabe.id + (rest ? ' (' + rest + ')' : '');
      hinweis = 'Aufgabe „' + aufgabe.titel + '“ gilt für diese Sitzung: ' + aufgabe.erlaubt.map(x=>x.werkzeug + ' ' + x.muster).join('; ');
    }
    if(!e.katalog || !e.katalog.fehler){ e.schild.textContent = text; if(aufgabe || vorarbeiter) e.schild.title = hinweis; }
    e.schild.classList.toggle('aufgabe', !!aufgabe);
    e.schild.classList.toggle('vorarbeiter', !!vorarbeiter);
  }

  function vorlagenwahl(S){
    const e = S._eingabe; if(!e) return;
    const vorher = e.vorlage.value;
    const keine = document.createElement('option'); keine.value = ''; keine.textContent = 'ohne Vorlage';
    e.vorlage.replaceChildren(keine, ...(S.vorlagen || []).filter(v=>!v.fehler).map(v=>{ const o = document.createElement('option'); o.value = v.id; o.textContent = v.name; o.title = v.beschreibung || ''; return o; }));
    if(vorher) e.vorlage.value = vorher;
    root.sedraHarness.vorlagenhinweis.zeigen(S);
  }

  function fokus(S){ const e = S._eingabe; if(e) setTimeout(()=>e.feld.focus(), 0); }

  // Einklappen: nur die Kopfzeile bleibt sichtbar (CSS: .hs-eingabe-zu). zu = true klappt zu, false klappt auf.
  function eingabeZu(S, zu){
    const e = S._eingabe; if(!e) return;
    e.box.classList.toggle('hs-eingabe-zu', !!zu);
    e.zuKnopf.textContent = zu ? '▴ Eingabe anzeigen' : '▾ Eingabe einklappen';
    e.zuKnopf.setAttribute('aria-expanded', String(!zu));
    try{ localStorage.setItem(EINKLAPP_SCHLUESSEL, zu ? '1' : '0'); }catch(_e){}
    if(!zu) fokus(S);
  }

  function modellZeigen(S){
    const e = S._eingabe; if(!e) return;
    const a=S.aktive(),wahl=a && a.modellWahl;
    const m = wahl ? {name:(wahl.provider==='nvidia'?'NVIDIA · ':'Lokal · ')+(wahl.model || (S.modell && S.modell.name) || 'geladenes Modell')} : S.modell;
    e.modell.textContent = m ? m.name : 'kein Modell';
    e.modell.title = m ? ('Modell dieses Chats: ' + m.name + (m.kontext ? ' · Kontext ' + Number(m.kontext).toLocaleString('de-DE') : '') + ' – Klick: Chat-Modell wählen')
                       : 'Kein Modell geladen – Klick: Modell laden';
    e.modell.classList.toggle('aus', !m);
    // 1.11. (Captain): die Modellsteuerung steht nicht mehr als Streifen über dem Eingabefeld (und hängt nicht an der Werkstatt), sondern öffnet als kleines
    // Fenster über der Statusleiste – Klick auf den Modell-Chip hier, auf „Modell“ in der Statusleiste oder auf „Modell wählen“ der Erststart-Anleitung
    e.kein.hidden = true;
  }

  function modellMenue(S, an){
    if(!S._eingabe) return;
    root.sedraHarness.modell.menue(S, an);
  }

  function projektwahl(S){
    const e = S._eingabe; if(!e) return;
    const vorher = e.projekt.value;
    e.projekt.replaceChildren(...S.projekte.map(p=>{ const o = document.createElement('option'); o.value = p.id; o.textContent = p.name + (p.quelle === 'laufzeit' ? ' (geöffnet)' : ''); return o; }));
    const vorgabe = S.vorgaben && S.vorgaben.projekt_standard;                 // P0 M3: die Vorgabe ist der Standard neuer Sitzungen
    if(vorher && S.projekte.some(p=>p.id === vorher)) e.projekt.value = vorher;
    else if(vorgabe && S.projekte.some(p=>p.id === vorgabe)) e.projekt.value = vorgabe;
    zustand(S);
  }

  root.sedraHarness = root.sedraHarness || {};
  root.sedraHarness.eingabe = {mount, zustand, absenden, vormerken, fuer, fokus, modellZeigen, modellMenue, projektwahl, schildZeigen, kontextZeigen, vorlagenwahl, eingabeZu, BEFEHLE};
})();
