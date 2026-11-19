// UI contract – Stufe C, die Seite im Rahmen. Läuft im abgeschotteten iframe eines Nicht-CORE-Werkzeugs (sandbox ohne allow-same-origin).
// Kein Token, kein Zugriff auf die Seite der Shell. Alles geht über postMessage zur Brücke des Kerns (ui/bruecke.js).
// Das Werkzeug bekommt denselben ctx wie in der Seite: api(), bus, shell (open, notify; decide wirft einen Fehler).
// Klassisches Script: definiert window.sedra (nur die Registrierung) und window.sedraRahmen.start(manifest).

(function(){
  const root = window;
  const registriert = [];
  root.sedra = {registerTool(mod){ registriert.push(mod); return mod; }};

  const offen = new Map();
  const hoerer = new Map();
  let nr = 0;

  const FRIST_MS = 15000;                         // Härtung 30.10. (HU-L15): ohne Antwort des Kerns hängt das Werkzeug nicht still
  const FRIST_MAX_MS = 30 * 60 * 1000;            // eine Frage an ein Cloud-Modell darf länger dauern: das Werkzeug nennt seine Frist (ctx.api … {frist: ms}), höchstens 30 Minuten
  function senden(op, extra, frist){
    const grenze = Math.min(Math.max(Number(frist) || FRIST_MS, FRIST_MS), FRIST_MAX_MS);
    return new Promise((ok, bad)=>{
      const id = 'r' + (++nr);
      const t = setTimeout(()=>{ if(offen.delete(id)) bad(new Error('Keine Antwort vom Kern (' + op + ')')); }, grenze);
      offen.set(id, {ok: v=>{ clearTimeout(t); ok(v); }, bad: e=>{ clearTimeout(t); bad(e); }});
      window.parent.postMessage(Object.assign({id, op}, extra), '*');
    });
  }

  window.addEventListener('message', e=>{
    if(e.source !== window.parent) return;          // nur der Kern spricht hier
    const d = e.data || {};
    if(d.antwort){
      const p = offen.get(d.id);
      if(!p) return;
      offen.delete(d.id);
      if(d.ok) p.ok(d.daten); else p.bad(new Error(d.fehler || 'Unbekannter Fehler'));
      return;
    }
    if(d.ereignis){
      (hoerer.get(d.ereignis) || []).slice().forEach(fn=>{ try{ fn(d.daten); }catch(_err){} });
    }
  });

  function kontext(manifest){
    return {
      object: null,
      api: (path, optionen)=>{
        const o = optionen || {};
        return senden('api', {path, method: String(o.method || 'GET').toUpperCase(), body: o.body}, o.frist);
      },
      bus: {
        // ein Rahmen sendet keine Ereignisse; er hört nur die, die sein Manifest listet
        emit(){},
        on(name, fn){
          if(!hoerer.has(name)) hoerer.set(name, []);
          hoerer.get(name).push(fn);
          return ()=>{ const l = hoerer.get(name) || []; const i = l.indexOf(fn); if(i >= 0) l.splice(i, 1); };
        }
      },
      shell: {
        open: obj=>senden('shell', {name: 'open', args: [obj]}),
        notify: (text, ton)=>senden('shell', {name: 'notify', args: [text, ton]}),
        decide: ()=>Promise.reject(new Error('Freigaben erteilt nur der Kern, nicht ein Modul.'))
      },
      tokens: getComputedStyle(document.documentElement),
      manifest,
      _offs: []
    };
  }

  // Härtung E3 (30.10.): die Seite trägt das Manifest als Attribut; nach dem Laden aller Skripte (das Werkzeug registriert sich beim Laden) startet der Rahmen selbst
  window.addEventListener('DOMContentLoaded', ()=>{
    const el = document.getElementById('werk');
    if(!el || !el.dataset.manifest) return;
    let manifest = null;
    try{ manifest = JSON.parse(el.dataset.manifest); }catch(_e){ el.textContent = 'Das Manifest des Rahmens ist nicht lesbar.'; return; }
    root.sedraRahmen.start(manifest);
  });

  root.sedraRahmen = {
    start(manifest){
      const mod = registriert[registriert.length - 1];
      const el = document.getElementById('werk');
      if(!mod || !el){ document.body.textContent = 'Werkzeug nicht geladen: ' + (manifest && manifest.id); return; }
      const zeigen = err=>{ el.textContent = 'Fehler im Werkzeug: ' + (err && err.message || err); };
      try{ Promise.resolve(mod.mount(el, kontext(manifest))).catch(zeigen); }
      catch(err){ zeigen(err); }
    }
  };
})();
