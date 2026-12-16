// Curtain Studio – "Gry" page (qvc00 fork, 2.3.0+dk.10): games on the curtain for every signed-in user, no admin.
// dk.10: hidden games (the menu on the curtain, opened by a pad hub with gra/menu) get no tile; while the menu is on
// the console says "Menu na kurtynie" and shows the menu's buttons.
// Two views: choosing (game, level, tempo, player, records) while nothing plays, the console (live view, joystick or
// arrows, A / B / Start, pad, keyboard) while a game runs. A game starts only with "Graj" – opening the page never
// starts one. URL parameters: gra=<id> marks a tile, dotyk=1/0 forces the touch / computer controls, kiosk=1 with
// powrot=<path> fills the screen and goes back after 120 s with no press.
// Two-player games (Paletki "we dwoje"): each phone picks its side ("Moja paletka", kept on the device) and sends it
// with every press; a game with modes (`tryby` from gra/lista) gets a "Tryb" row next to the level.
// Two pads on one device (pady.js): the first is the left paddle, the second the right one; the side is kept per pad
// name on the device, so it survives pads waking up in another order, and "⇄ Zamień" swaps them; when one of the two
// drops, the other keeps its paddle (the device's side follows it). One-player games: every pad steers.
const V = new URL(import.meta.url).search;
const { LedGrid, STYLE, esc, BLANK, WHITE, thumb } = await import(new URL(`./ui.js${V}`, import.meta.url).href);
const { polaczonePady, nazwaPada, przyciskiPada, przypiszStrony, zamienStrony, stronaPozostalego, doPuszczenia, Trzymane } =
  await import(new URL(`./pady.js${V}`, import.meta.url).href);

const KLUCZ_GRACZ = "curtain_studio.gry.gracz";
const KLUCZ_TEMPO = "curtain_studio.gry.tempo";
const KLUCZ_POZIOM = "curtain_studio.gry.poziom";
const KLUCZ_TRYB = "curtain_studio.gry.tryb";
const KLUCZ_STRONA = "curtain_studio.gry.strona";
const KLUCZ_PADY = "curtain_studio.gry.pady"; // { "<pad id>": 1 | 2 }
const KIOSK_MS = 120000;
const FAZY = { czeka: "Czeka na start", gra: "Gra", pauza: "Pauza", koniec: "Koniec" };
const ETAP = { cegly: "Plansza", obrona: "Fala", pamiec: "Runda", paletki: "Set" };
const ULEPSZENIA = { podwojny: "Podwójny strzał", szybki: "Szybki strzał", laser: "Laser", tarcza: "Tarcza" };
const KLAWISZE = {
  ArrowUp: "gora", ArrowDown: "dol", ArrowLeft: "lewo", ArrowRight: "prawo",
  Space: "a", KeyZ: "a", KeyX: "b", Enter: "start", NumpadEnter: "start", KeyP: "start",
};
const POLA = new Set(["INPUT", "SELECT", "TEXTAREA"]);

// Tile pictures: own drawings, 20 x 20, colour bytes as on the curtain.
function rys(f, x, y, wiersze, c) {
  wiersze.forEach((r, dy) => [...r].forEach((z, dx) => { if (z === "#") f[(y + dy) * 20 + x + dx] = c; }));
}
const pas = (n) => "#".repeat(n);
const MINIATURY = {
  waz(f) {
    rys(f, 4, 10, [pas(9)], 60);
    for (let y = 6; y < 10; y++) rys(f, 12, y, ["#"], 60);
    rys(f, 12, 5, ["#"], WHITE);
    rys(f, 6, 4, ["#"], 0);
  },
  cegly(f) {
    [150, 0, 15, 30].forEach((c, i) => rys(f, 0, 2 + i, [i === 3 ? "########....########" : pas(20)], c));
    rys(f, 8, 19, [pas(4)], 90);
    rys(f, 11, 13, ["#"], WHITE);
  },
  obrona(f) {
    for (const x of [2, 8, 14]) {
      rys(f, x, 2, ["###", "#.#"], 165);
      rys(f, x, 5, [".#.", "###"], 90);
      rys(f, x, 15, ["###", "###"], 15);
    }
    rys(f, 9, 18, [".#.", "###"], 60);
    rys(f, 10, 11, ["#"], WHITE);
  },
  paletki(f) {
    rys(f, 0, 7, ["#", "#", "#", "#"], 120);
    rys(f, 19, 10, ["#", "#", "#", "#"], 0);
    rys(f, 12, 9, ["#"], WHITE);
    rys(f, 0, 0, ["#.#"], 120);
    rys(f, 19, 0, ["#"], 0);
  },
  pamiec(f) {
    rys(f, 8, 1, ["..#..", ".###.", "#####"], 15);
    rys(f, 8, 16, ["#...#", ".....", "..#.."], 140);
    rys(f, 1, 8, ["..#", "...", "#..", "...", "..#"], 90);
    rys(f, 16, 8, ["#..", "...", "..#", "...", "#.."], 165);
    for (let y = 7; y < 13; y++) rys(f, 7, y, [pas(6)], 15);
  },
};
function miniatura(id) {
  const f = BLANK();
  MINIATURY[id]?.(f);
  return f;
}

function czytaj(klucz, domyslnie = "") {
  try {
    return localStorage.getItem(klucz) ?? domyslnie;
  } catch {
    return domyslnie;
  }
}
function zapisz(klucz, wartosc) {
  try {
    localStorage.setItem(klucz, wartosc);
  } catch {}
}
function czytajPady() {
  try {
    const m = JSON.parse(czytaj(KLUCZ_PADY, "{}"));
    return m && typeof m === "object" && !Array.isArray(m) ? m : {};
  } catch {
    return {};
  }
}
const data = (iso) => (iso && /^\d{4}-\d\d-\d\d$/.test(iso) ? iso.split("-").reverse().join(".") : esc(iso || ""));

const CSS = `
[hidden] { display:none !important; }
:host([kiosk]) { position:fixed; inset:0; z-index:5; overflow:auto; background: var(--primary-background-color); }
.top button.wroc { background:rgba(255,255,255,.18); color:inherit; border:none; border-radius:var(--fe-ctl-r); height:44px; padding:0 18px;
  font-size:18px; font-family:inherit; cursor:pointer; }
.top .pad { font-size:12px; opacity:.85; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:40vw; }
.wrap { max-width:1280px; margin:0 auto; padding:12px; display:flex; flex-direction:column; gap:12px; }
.card { padding:14px; }
.errbar:empty { display:none; }
/* choosing */
.wybor { display:grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap:12px; align-items:start; }
@media (max-width: 860px) { .wybor { grid-template-columns: 1fr; } }
.kafle { display:grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap:10px; }
@media (max-width: 520px) { .kafle { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.tile .d { -webkit-line-clamp:2; }
.opcje { display:grid; grid-template-columns: auto 1fr; gap:10px 12px; align-items:center; margin:14px 0; }
.opcje .lbl { font-size:14px; }
.opcje .seg { justify-self:start; }
.gracz { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
.gracz select, .gracz input { height:var(--fe-ctl-h); border-radius:var(--fe-ctl-r); border:1px solid var(--divider-color); padding:0 10px;
  background: var(--card-background-color); color: var(--primary-text-color); font:inherit; min-width:0; }
.gracz select { flex:1 1 140px; } .gracz input { flex:1 1 120px; }
button.graj { width:100%; height:56px; font-size:20px; }
.podglad canvas.grid { max-width:340px; margin:0 auto; }
/* records */
table.rek { width:100%; border-collapse:collapse; font-size:14px; }
table.rek td, table.rek th { padding:6px 8px; text-align:left; border-bottom:1px solid var(--divider-color); }
table.rek th { font-weight:500; color: var(--secondary-text-color); font-size:12px; }
table.rek td.w { text-align:right; font-weight:500; font-variant-numeric: tabular-nums; } table.rek th.w { text-align:right; }
table.rek tr.ja td { color: var(--primary-color); }
/* console */
.konsola { display:flex; flex-direction:column; gap:12px; }
.pasek { display:flex; flex-wrap:wrap; align-items:center; gap:8px 14px; }
.pasek .faza { font-size:18px; font-weight:500; }
.pasek .liczby { display:flex; gap:14px; font-size:15px; font-variant-numeric: tabular-nums; }
.pasek .grow { flex:1; }
.pasek .gracz { flex-wrap:nowrap; } .pasek .gracz .lbl { font-size:15px; color: var(--primary-text-color); }
.pasek .gracz select { flex:0 1 180px; }
.rekord { background:#f9a825; color:#000; border-radius:20px; padding:3px 12px; font-weight:500; font-size:14px; }
.pult { display:grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); grid-template-areas: "lewy ekran prawy"; gap:16px; align-items:center; }
.pult .ekran { grid-area: ekran; width:min(calc(100vh - 210px), 640px); min-width:240px; }
.pult .lewy { grid-area: lewy; display:flex; justify-content:center; }
.pult .prawy { grid-area: prawy; display:flex; justify-content:center; }
@media (orientation: portrait), (max-width: 700px) {
  .pult { grid-template-columns: 1fr 1fr; grid-template-areas: "ekran ekran" "lewy prawy"; gap:12px; }
  .pult .ekran { width:min(100%, calc(100vh - 380px)); min-width:200px; justify-self:center; }
}
.ster { touch-action:none; user-select:none; -webkit-user-select:none; -webkit-touch-callout:none; }
.ster button { touch-action:none; font-family:inherit; cursor:pointer; border:none; color: var(--primary-text-color); background: var(--secondary-background-color);
  box-shadow: 0 2px 4px rgba(0,0,0,.3); }
.ster button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
.ster .nieuzywany { opacity:.3; }
.krzyz { display:grid; grid-template-columns: repeat(3, 64px); grid-template-rows: repeat(3, 64px); gap:6px; }
.krzyz button { border-radius:14px; font-size:26px; }
.krzyz [data-p=gora] { grid-column:2; grid-row:1; } .krzyz [data-p=lewo] { grid-column:1; grid-row:2; }
.krzyz [data-p=prawo] { grid-column:3; grid-row:2; } .krzyz [data-p=dol] { grid-column:2; grid-row:3; }
.joy { position:relative; width:min(210px, 42vw); aspect-ratio:1; border-radius:50%; background: var(--secondary-background-color);
  box-shadow: inset 0 2px 8px rgba(0,0,0,.35); touch-action:none; }
.joy .galka { position:absolute; left:50%; top:50%; width:42%; aspect-ratio:1; margin:-21% 0 0 -21%; border-radius:50%;
  background: var(--primary-color); box-shadow: 0 3px 8px rgba(0,0,0,.4); pointer-events:none; }
.joy .zn { position:absolute; font-size:16px; opacity:.45; pointer-events:none; }
.przyciski { display:grid; grid-template-columns: auto auto; grid-template-areas: "b a" "start start"; gap:14px 18px; align-items:center; justify-items:center; }
.przyciski [data-p=a] { grid-area:a; width:min(104px, 24vw); aspect-ratio:1; border-radius:50%; font-size:34px; font-weight:500; }
.przyciski [data-p=b] { grid-area:b; width:min(70px, 16vw); aspect-ratio:1; border-radius:50%; font-size:24px; font-weight:500; margin-top:44px; }
.przyciski [data-p=start] { grid-area:start; height:44px; padding:0 26px; border-radius:22px; font-size:16px; }
.dotyk-tylko { display:none; } :host([dotyk]) .dotyk-tylko { display:block; } :host([dotyk]) .komputer-tylko { display:none; }
/* Phone (touch, a side under 600 px): no live view – the player looks at the curtain – and a big stick next to the
   buttons, so the left thumb steers and the right one fires (owner, 15.12). Kiosks keep the live view. */
@media (max-width: 600px), (max-height: 600px) {
  :host([dotyk]) .pult { grid-template-columns: minmax(0, 1fr) auto; grid-template-areas: "ekran ekran" "lewy prawy"; gap:10px 12px; }
  :host([dotyk]) .pult .ekran { width:auto; min-width:0; }
  :host([dotyk]) .pult .ekran canvas { display:none; }
  :host([dotyk]) .pult .lewy { justify-content:flex-start; } :host([dotyk]) .pult .prawy { justify-content:flex-end; }
  :host([dotyk]) .joy { width:min(62vw, calc(100vh - 170px), 380px); width:min(62vw, calc(100dvh - 170px), 380px); }
}
@media (max-width: 600px) {
  :host([dotyk]) .przyciski { grid-template-columns: auto; grid-template-areas: "a" "b" "start"; gap:14px; }
  :host([dotyk]) .przyciski [data-p=a] { width:min(104px, 27vw); }
  :host([dotyk]) .przyciski [data-p=b] { width:min(76px, 20vw); margin-top:0; }
}
.pasek .strona { display:flex; align-items:center; gap:8px; } .pasek .strona .lbl { font-size:15px; }
.pasek .strona .nazwa { max-width:16vw; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.pasek .siec { font-size:13px; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
.hint.klaw { text-align:center; }
`;

class CurtainStudioGry extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.gry = [];
    this.gracze = [];
    this.rekordy = {};
    this.stan = null;
    this.wybrana = null;
    this.poziom = czytaj(KLUCZ_POZIOM, "normalny") === "latwy" ? "latwy" : "normalny";
    this.tempo = czytaj(KLUCZ_TEMPO, "100") === "150" ? 150 : 100;
    this.tryb = czytaj(KLUCZ_TRYB, "komputer") === "dwoje" ? "dwoje" : "komputer";
    this.strona = czytaj(KLUCZ_STRONA, "1") === "2" ? 2 : 1; // two-player games: the side of this device
    this.gracz = null; // "" = guest; null = not settled yet
    this._poOtwarciu = true; // the first package after opening / reconnecting (see _paczka)
    this._wybieram = false; // choosing another game while one runs ("Inna gra")
    this._trzymane = new Trzymane(); // held buttons per source: klaw, ekran, dotyk, pad0…pad3
    this._pamiecPadow = czytajPady(); // pad id → side, kept on the device
    this._zamiana = false; // two pads with the same id: swapped by "⇄ Zamień" (until reload)
    this._przypisanie = null; // two or more pads: { [slot]: side }
    this._padyKlucz = ""; // "slot:id|…" of the pads last seen
    this._joyKierunek = null;
    const q = new URLSearchParams(location.search);
    this.kiosk = q.get("kiosk") === "1";
    this.powrot = q.get("powrot") || "/";
    this.parGra = q.get("gra");
    const d = q.get("dotyk");
    this.dotyk = d === "1" || (d !== "0" && window.matchMedia?.("(pointer: coarse)").matches);
    this._onKey = (ev) => this._klawisz(ev);
    this._onVis = () => this._widocznosc();
    this._onPad = () => this._padStart();
    this._onPadOff = () => this._padSprawdz();
    // HA may set these before the element is upgraded; the own properties
    // would then hide the setters below, so re-apply them through the class.
    for (const key of ["narrow", "panel", "route", "hass"]) {
      if (Object.prototype.hasOwnProperty.call(this, key)) {
        const value = this[key];
        delete this[key];
        this[key] = value;
      }
    }
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.hass = hass;
    if (first) this._init();
  }
  get hass() {
    return this._hass;
  }
  set narrow(v) {
    this._narrow = v;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.narrow = v;
  }
  $(id) {
    return this.shadowRoot.getElementById(id);
  }

  // ------------------------------------------------------------------ setup
  async _init() {
    this.toggleAttribute("kiosk", this.kiosk);
    this.toggleAttribute("dotyk", !!this.dotyk);
    this._szkielet();
    try {
      const w = await this._hass.callWS({ type: "curtain_studio/gra/lista" });
      this.gry = w.gry || [];
      this._paczka(w);
    } catch (e) {
      this._blad(e);
      this._kioskZeruj(); // a kiosk still goes back after 2 minutes
      return;
    }
    const widoczne = this.gry.filter((g) => !g.ukryta);
    this.wybrana = widoczne.some((g) => g.id === this.parGra) ? this.parGra : widoczne[0]?.id;
    this._kafle();
    this._polacz();
    this._odswiez();
  }

  connectedCallback() {
    if (this._hass && this.gry.length && !this._unsubGra) {
      this._poOtwarciu = true;
      this._polacz();
    }
  }
  disconnectedCallback() {
    for (const k of ["_unsubGra", "_unsubKlatki"]) {
      this[k]?.then((u) => u()).catch(() => {});
      this[k] = null;
    }
    this._puscWszystko();
    window.removeEventListener("keydown", this._onKey, true);
    window.removeEventListener("keyup", this._onKey, true);
    document.removeEventListener("visibilitychange", this._onVis);
    window.removeEventListener("gamepadconnected", this._onPad);
    window.removeEventListener("gamepaddisconnected", this._onPadOff);
    cancelAnimationFrame(this._raf);
    this._raf = null;
    clearTimeout(this._kioskTimer);
    clearInterval(this._siecTimer);
    this._siecTimer = null;
  }

  _polacz() {
    const conn = this._hass.connection;
    this._unsubGra = conn.subscribeMessage((w) => this._paczka(w), { type: "curtain_studio/gra/subscribe" });
    this._unsubKlatki = conn.subscribeMessage((s) => {
      this.ekran?.set(s.frame);
      this.mini?.set(s.frame);
      const brak = s.link && s.link.available === false;
      this.shadowRoot.querySelectorAll(".niedostepna").forEach((e) => (e.hidden = !brak));
    }, { type: "curtain_studio/subscribe" });
    window.addEventListener("keydown", this._onKey, true);
    window.addEventListener("keyup", this._onKey, true);
    document.addEventListener("visibilitychange", this._onVis);
    window.addEventListener("gamepadconnected", this._onPad);
    window.addEventListener("gamepaddisconnected", this._onPadOff);
    this._padStart();
    this._kioskZeruj();
    clearInterval(this._siecTimer);
    this._siecTimer = setInterval(() => this._zmierzSiec(), 5000);
  }

  /** Round trip to Home Assistant, shown in the console bar: tells a slow network from a slow curtain. */
  async _zmierzSiec() {
    const c = this._hass?.connection;
    if (!c || typeof c.ping !== "function" || this.$("konsola").hidden || document.visibilityState !== "visible") return;
    const t0 = performance.now();
    try {
      await c.ping();
    } catch {
      return;
    }
    this.$("siec").textContent = `sieć ${Math.round(performance.now() - t0)} ms`;
  }

  _szkielet() {
    const krzyz = ["gora", "lewo", "prawo", "dol"]
      .map((p) => `<button data-p="${p}" aria-label="${p}">${{ gora: "▲", dol: "▼", lewo: "◀", prawo: "▶" }[p]}</button>`).join("");
    this.shadowRoot.innerHTML = `<style>${STYLE}${CSS}</style>
      <div class="top">${this.kiosk ? `<button class="wroc" id="wroc">← Wróć</button>` : "<ha-menu-button></ha-menu-button>"}
        <h1>Gry</h1><span class="pad" id="pad"></span></div>
      <div class="wrap">
        <div class="errbar" id="blad"></div>
        <div class="wybor" id="wybor" hidden>
          <div class="card">
            <div class="kafle" id="kafle"></div>
            <div class="opcje">
              <span class="lbl">Poziom</span>
              <div class="seg" id="poziom"><button data-v="latwy">Łatwy</button><button data-v="normalny">Normalny</button></div>
              <span class="lbl tryb-w">Tryb</span>
              <div class="seg tryb-w" id="tryb"><button data-v="komputer">Z komputerem</button><button data-v="dwoje">We dwoje</button></div>
              <span class="lbl">Tempo</span>
              <div class="seg" id="tempo"><button data-v="100">Zwykłe</button><button data-v="150">Wolniejsze</button></div>
              <span class="lbl gracz-w">Gracz</span>
              <div class="gracz gracz-w"><select id="gracz-w"></select><span id="usun-box"></span></div>
              <span class="gracz-w"></span>
              <div class="gracz gracz-w"><input id="imie" maxlength="20" placeholder="Imię nowego gracza"><button class="sec" id="dodaj">Dodaj gracza</button></div>
            </div>
            <button class="act graj" id="graj">Graj</button>
            <button class="link" id="wroc-gra" hidden style="margin-top:12px">← Wróć do trwającej gry</button>
          </div>
          <div style="display:flex; flex-direction:column; gap:12px; min-width:0">
            <div class="card"><h3 id="rek-tytul-w">Rekordy</h3><div id="rek-w"></div></div>
            <div class="card podglad"><h3>Kurtyna teraz</h3><canvas class="grid" id="mini"></canvas>
              <div class="hint niedostepna" hidden>Kurtyna jest teraz niedostępna.</div></div>
          </div>
        </div>
        <div class="konsola" id="konsola" hidden>
          <div class="card pasek">
            <span class="faza" id="faza"></span><span class="liczby" id="liczby"></span><span class="rekord" id="nowy" hidden>Nowy rekord!</span>
            <span class="siec" id="siec" title="Czas odpowiedzi Home Assistanta (ping co 5 s)"></span>
            <span class="grow"></span>
            <div class="strona" id="strona-box" hidden><span class="lbl">Moja paletka:</span>
              <div class="seg" id="strona"><button data-v="1">◀ Lewa</button><button data-v="2">Prawa ▶</button></div></div>
            <div class="strona" id="pady-box" hidden><span class="lbl">Pady:</span><span class="lbl nazwa" id="pad-l"></span>
              <span class="lbl">·</span><span class="lbl nazwa" id="pad-p"></span><button class="sec" id="zamien">⇄ Zamień</button></div>
            <div class="gracz" id="gracz-k-box"><span class="lbl">Gra:</span><select id="gracz-k"></select></div>
            <button class="sec" id="inna">Inna gra</button>
            <button class="warn" id="zakoncz">Zakończ grę</button>
          </div>
          <div class="pult">
            <div class="ekran"><canvas class="grid" id="ekran"></canvas>
              <div class="hint niedostepna" hidden>Kurtyna jest teraz niedostępna.</div></div>
            <div class="lewy ster">
              <div class="joy dotyk-tylko" id="joy"><span class="zn" style="top:6%;left:46%">▲</span><span class="zn" style="bottom:6%;left:46%">▼</span>
                <span class="zn" style="left:7%;top:44%">◀</span><span class="zn" style="right:7%;top:44%">▶</span><div class="galka" id="galka"></div></div>
              <div class="krzyz komputer-tylko">${krzyz}</div>
            </div>
            <div class="prawy ster"><div class="przyciski">
              <button data-p="b">B</button><button data-p="a">A</button><button data-p="start">Start</button></div></div>
          </div>
          <div class="hint klaw komputer-tylko">Klawiatura: strzałki · Spacja lub Z = A · X = B · Enter lub P = Start (pauza). Pad też działa.</div>
          <div class="card"><h3 id="rek-tytul-k">Rekordy</h3><div id="rek-k"></div></div>
        </div>
      </div>`;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) {
      menu.hass = this._hass;
      menu.narrow = this._narrow;
    }
    this.ekran = new LedGrid(this.$("ekran"));
    this.mini = new LedGrid(this.$("mini"));
    this.$("wroc")?.addEventListener("click", () => this._wroc());
    for (const id of ["poziom", "tempo", "tryb", "strona"]) {
      this.$(id).addEventListener("click", (ev) => {
        const b = ev.target.closest("button[data-v]");
        if (!b) return;
        if (id === "poziom") zapisz(KLUCZ_POZIOM, (this.poziom = b.dataset.v));
        else if (id === "tempo") zapisz(KLUCZ_TEMPO, String((this.tempo = Number(b.dataset.v))));
        else if (id === "tryb") zapisz(KLUCZ_TRYB, (this.tryb = b.dataset.v));
        else if (Number(b.dataset.v) !== this.strona) {
          this._puscWszystko(); // the old side lets go of everything before this device switches paddles
          this.strona = Number(b.dataset.v);
          zapisz(KLUCZ_STRONA, String(this.strona));
        }
        b.blur(); // arrows must steer the game, not these buttons
        this._odswiez();
      });
    }
    for (const id of ["gracz-w", "gracz-k"]) {
      this.$(id).addEventListener("change", (ev) => {
        this._ustawGracza(ev.target.value);
        ev.target.blur(); // arrows must steer the game, not this list
      });
    }
    this.$("dodaj").addEventListener("click", () => this._dodaj());
    this.$("imie").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") this._dodaj();
    });
    this.$("graj").addEventListener("click", (ev) => {
      ev.currentTarget.blur();
      this._graj();
    });
    this.$("inna").addEventListener("click", (ev) => {
      ev.currentTarget.blur();
      this._puscWszystko();
      this._wybieram = true;
      this._odswiez();
    });
    this.$("zamien").addEventListener("click", (ev) => {
      ev.currentTarget.blur(); // arrows must steer the game, not this button
      const lista = this._pady();
      const w = zamienStrony(lista, this._pamiecPadow, this._zamiana);
      this._zamiana = w.zamiana;
      this._zapiszPady(w.pamiec);
      this._padyZmiana(lista, true);
    });
    this.$("wroc-gra").addEventListener("click", () => {
      this._wybieram = false;
      this._odswiez();
    });
    this.$("zakoncz").addEventListener("click", (ev) => {
      ev.currentTarget.blur();
      this._ws({ type: "curtain_studio/gra/zakoncz" });
    });
    this._sterowanie();
    this.shadowRoot.addEventListener("pointerdown", () => this._kioskZeruj(), true);
  }

  _kafle() {
    this.$("kafle").innerHTML = this.gry
      .filter((g) => !g.ukryta)
      .map((g) => `<div class="tile" data-g="${esc(g.id)}" title="${esc(g.description)}"><canvas></canvas>
        <div class="t"><span>${esc(g.name)}</span></div><div class="d">${esc(g.description)}</div></div>`)
      .join("");
    this.$("kafle").querySelectorAll(".tile").forEach((t) => {
      thumb(t.querySelector("canvas"), miniatura(t.dataset.g));
      t.addEventListener("click", () => {
        this.wybrana = t.dataset.g;
        this._odswiez();
      });
    });
  }

  // ------------------------------------------------------------------ data
  _paczka(w) {
    if ("gracze" in w) this.gracze = w.gracze || [];
    if ("rekordy" in w) this.rekordy = w.rekordy || {};
    const byla = this.stan;
    // One-player game ↔ two-player game: let go of everything while the messages still follow the old game's sides.
    if ((byla?.strony ?? 1) !== (w.stan?.strony ?? 1)) this._puscWszystko();
    this.stan = w.stan ?? null;
    if (this.gracz === null && "gracze" in w) {
      const imie = (this._hass?.user?.name || "").toLowerCase();
      const ostatni = czytaj(KLUCZ_GRACZ, "");
      this.gracz = this.gracze.find((g) => g.toLowerCase() === imie) ?? (this.gracze.includes(ostatni) ? ostatni : "");
    }
    // Opened on a running game without a player (e.g. started by voice): the round's record goes to the player chosen
    // here. Only on opening and only then – a second open panel never takes over someone else's round.
    const otwarcie = this._poOtwarciu;
    this._poOtwarciu = false;
    if (otwarcie && this.stan && !this.stan.gracz && this.gracz) {
      this._wyslij({ type: "curtain_studio/gra/gracz", gracz: this.gracz });
    }
    if (!this.stan && byla) {
      this._puscWszystko();
      this._wybieram = false;
    }
    this._odswiez();
  }

  _odswiez() {
    if (!this.gry.length) return;
    const gra = !!this.stan && !this._wybieram;
    this.$("wroc-gra").hidden = !this.stan;
    this.$("wybor").hidden = gra;
    this.$("konsola").hidden = !gra;
    if (!gra && !this._ostre) {
      this._ostre = true; // tiles drawn while hidden are 80 px: redraw them at their real size once visible
      this.$("kafle").querySelectorAll(".tile canvas").forEach((c) => thumb(c, miniatura(c.closest(".tile").dataset.g)));
    }
    this.$("kafle").querySelectorAll(".tile").forEach((t) => t.classList.toggle("on", t.dataset.g === this.wybrana));
    for (const [id, v] of [["poziom", this.poziom], ["tempo", String(this.tempo)], ["tryb", this.tryb], ["strona", String(this.strona)]]) {
      this.$(id).querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.v === v));
    }
    const maTryby = this._tryby(this.wybrana).length > 0;
    const dwoje = maTryby && this.tryb === "dwoje";
    this.shadowRoot.querySelectorAll(".tryb-w").forEach((e) => (e.hidden = !maTryby));
    this.shadowRoot.querySelectorAll(".gracz-w").forEach((e) => (e.hidden = dwoje)); // two players: no records
    const opcje = [`<option value="">Gość</option>`, ...this.gracze.map((g) => `<option value="${esc(g)}">${esc(g)}</option>`)].join("");
    for (const id of ["gracz-w", "gracz-k"]) {
      const s = this.$(id);
      if (s.dataset.opcje !== opcje) {
        s.innerHTML = opcje;
        s.dataset.opcje = opcje;
      }
      s.value = gra ? (this.stan.gracz || "") : (this.gracz || "");
    }
    const usun = this._hass?.user?.is_admin && this.gracz
      ? `<button class="sec" id="usun" title="Usuń z listy (rekordy zostają)">Usuń</button>` : "";
    if (this.$("usun-box").innerHTML !== usun) {
      this.$("usun-box").innerHTML = usun;
      this.$("usun")?.addEventListener("click", (ev) => this._usun(ev.currentTarget));
    }
    const id = gra ? this.stan.gra : this.wybrana;
    const poziom = gra ? this.stan.poziom : this.poziom;
    const menu = gra && !!this.gry.find((g) => g.id === id)?.ukryta; // the menu on the curtain: no records
    const nazwa = this.gry.find((g) => g.id === id)?.name || (gra && this.stan.nazwa) || id;
    const tytul = menu ? "Menu na kurtynie" : `Rekordy: ${esc(nazwa)}, ${poziom === "latwy" ? "łatwy" : "normalny"}`;
    this.$(gra ? "rek-tytul-k" : "rek-tytul-w").innerHTML = tytul;
    const bezRekordow = gra ? this.stan.rekordy === false : dwoje;
    this.$(gra ? "rek-k" : "rek-w").innerHTML = menu
      ? `<div class="hint">Kierunki zmieniają grę, A albo Start ją włącza, B wraca do tego, co było na kurtynie.</div>`
      : (bezRekordow ? `<div class="hint">We dwoje wyniki nie trafiają do rekordów.</div>` : "")
        + this._tabela(id, poziom, gra ? this.stan.gracz : this.gracz);
    if (gra) this._konsola();
  }

  _tryby(id) {
    return this.gry.find((g) => g.id === id)?.tryby || [];
  }

  _tabela(gra, poziom, ja) {
    const lista = this.rekordy?.[gra]?.[poziom] || [];
    if (!lista.length) return `<div class="hint">Jeszcze nikt tu nie zagrał – pierwszy wynik będzie rekordem.</div>`;
    const gosc = (g) => (g === "Gość" ? "" : g);
    return `<table class="rek"><tr><th>#</th><th>Gracz</th><th class="w">Wynik</th><th>Kiedy</th></tr>${lista
      .slice(0, 10)
      .map((r, i) => `<tr class="${gosc(r.gracz) === (ja || "") ? "ja" : ""}"><td>${i + 1}</td><td>${esc(r.gracz)}</td>
        <td class="w">${Number(r.wynik)}</td><td>${data(r.kiedy)}</td></tr>`)
      .join("")}</table>`;
  }

  _konsola() {
    const s = this.stan;
    const menu = !!this.gry.find((g) => g.id === s.gra)?.ukryta;
    this.$("faza").textContent = menu
      ? `Menu na kurtynie${s.kafel_nazwa ? `: ${s.kafel_nazwa}` : ""}`
      : `${s.nazwa}: ${FAZY[s.faza] || s.faza}`;
    const liczby = Array.isArray(s.punkty)
      ? [`Wynik <b>${Number(s.punkty[0]) || 0} : ${Number(s.punkty[1]) || 0}</b>`]
      : [`Wynik <b>${Number(s.wynik) || 0}</b>`];
    if (s.zycia) liczby.push(`Życia <b>${Number(s.zycia)}</b>`);
    if (ETAP[s.gra] && s.tryb !== "dwoje") liczby.push(`${ETAP[s.gra]} <b>${Number(s.etap) || 1}</b>`);
    if (typeof s.bomby === "number") liczby.push(`Bomby <b>${s.bomby}</b>`);
    if (ULEPSZENIA[s.ulepszenie]) liczby.push(`<b>${ULEPSZENIA[s.ulepszenie]}</b>${s.ulepszenie_s ? ` ${Number(s.ulepszenie_s)} s` : ""}`);
    if (typeof s.boss === "number") liczby.push(`Boss <b>${s.boss} %</b>`);
    this.$("liczby").innerHTML = menu ? "" : liczby.join("");
    this.$("nowy").hidden = !s.nowy_rekord;
    this.$("strona-box").hidden = s.strony !== 2 || !!this._przypisanie; // two pads: their sides instead
    this.$("pady-box").hidden = s.strony !== 2 || !this._przypisanie;
    this.$("gracz-k-box").hidden = s.rekordy === false;
    const uzywa = new Set(this.gry.find((g) => g.id === s.gra)?.przyciski || []);
    this.shadowRoot.querySelectorAll(".ster [data-p]").forEach((b) => b.classList.toggle("nieuzywany", !uzywa.has(b.dataset.p)));
    this.$("joy").classList.toggle("nieuzywany", !["gora", "dol", "lewo", "prawo"].some((p) => uzywa.has(p)));
  }

  // ---------------------------------------------------------------- actions
  async _ws(msg) {
    try {
      this.$("blad").textContent = "";
      return await this._hass.callWS(msg);
    } catch (e) {
      this._blad(e);
      return null;
    }
  }
  _blad(e) {
    const el = this.$("blad");
    if (el) el.textContent = e?.message || String(e);
  }
  /** Fire and forget: the library gives it an id and drops the unawaited result. */
  _wyslij(msg) {
    try {
      this._hass.connection.sendMessage(msg);
    } catch (e) {
      console.warn("curtain_studio gry:", e);
    }
  }

  async _graj() {
    // While a game runs this starts the new one in its place (the curtain later brings back what was on before both).
    const msg = { type: "curtain_studio/gra/start", gra: this.wybrana, poziom: this.poziom, tempo: this.tempo, gracz: this.gracz || null };
    if (this._tryby(this.wybrana).includes(this.tryb)) msg.tryb = this.tryb;
    const w = await this._ws(msg);
    if (w) {
      this._wybieram = false;
      this._odswiez();
    }
  }

  _ustawGracza(g) {
    this.gracz = g;
    zapisz(KLUCZ_GRACZ, g);
    if (this.stan) this._wyslij({ type: "curtain_studio/gra/gracz", gracz: g || null });
    this._odswiez();
  }

  async _dodaj() {
    const pole = this.$("imie");
    const imie = pole.value.trim();
    if (!imie) return;
    const w = await this._ws({ type: "curtain_studio/gra/gracz_dodaj", imie });
    if (!w) return;
    pole.value = "";
    pole.blur();
    this.gracze = w.gracze;
    this._ustawGracza(this.gracze.find((g) => g.toLowerCase() === imie.toLowerCase()) || "");
  }

  async _usun(btn) {
    if (btn.dataset.pewne !== "1") {
      btn.dataset.pewne = "1";
      btn.textContent = "Na pewno?";
      setTimeout(() => {
        if (btn.isConnected) {
          btn.dataset.pewne = "";
          btn.textContent = "Usuń";
        }
      }, 3000);
      return;
    }
    const w = await this._ws({ type: "curtain_studio/gra/gracz_usun", imie: this.gracz });
    if (w) {
      this.gracze = w.gracze;
      this._ustawGracza("");
    }
  }

  _wroc() {
    history.pushState(null, "", this.powrot);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }
  _kioskZeruj() {
    if (!this.kiosk) return;
    clearTimeout(this._kioskTimer);
    this._kioskTimer = setTimeout(() => this.isConnected && this._wroc(), KIOSK_MS);
  }

  // ------------------------------------------------------------------ input
  /** The side a source plays: one-player games 1, a pad with an assigned side that one, else this device's side. */
  _stronaZrodla(zrodlo) {
    if (this.stan?.strony !== 2) return 1;
    const m = /^pad(\d)$/.exec(zrodlo);
    return (m && this._przypisanie?.[m[1]]) || this.strona;
  }
  /** One source (keyboard, a pad, touch stick, on-screen buttons) presses or releases; only changes go out. */
  _ustaw(zrodlo, przycisk, wcisniety) {
    const zmiany = this._trzymane.ustaw(zrodlo, przycisk, wcisniety, this._stronaZrodla(zrodlo));
    if (wcisniety) this._kioskZeruj();
    this._wyslijZmiany(zmiany, przycisk);
  }
  _wyslijZmiany(zmiany, przycisk = null) {
    for (const p of new Set([przycisk, ...zmiany.map((z) => z.przycisk)])) {
      if (p) this.shadowRoot.querySelectorAll(`.ster [data-p="${p}"]`).forEach((b) => b.classList.toggle("on", this._trzymane.trzyma(p)));
    }
    if (!this.stan || this._wybieram) return;
    for (const z of zmiany) {
      const msg = { type: "curtain_studio/gra/wejscie", przycisk: z.przycisk, wcisniety: z.wcisniety };
      if (this.stan.strony === 2) msg.strona = z.strona; // one-player games: no side (older servers know none)
      this._wyslij(msg);
    }
  }
  /** Lets go of the given sources (none given: all of them). */
  _puscWszystko(zrodla) {
    this._wyslijZmiany(this._trzymane.pusc(zrodla));
    if (!zrodla || zrodla.includes("dotyk")) this._joyKierunek = null;
  }
  /** Lets go of the pads in the given slots (none given: every pad). */
  _puscPady(sloty) {
    this._puscWszystko(sloty ? sloty.map((i) => `pad${i}`) : this._trzymane.zrodla().filter((z) => /^pad\d$/.test(z)));
  }

  _klawisz(ev) {
    if (ev.type === "keydown") this._kioskZeruj();
    const p = KLAWISZE[ev.code];
    if (!p || !this.stan || this.$("konsola").hidden) return;
    const cel = ev.composedPath?.()[0];
    if (cel && POLA.has(cel.tagName)) return;
    ev.preventDefault(); // no page scroll, and Space / Enter never click a focused button
    if (ev.type === "keydown") {
      if (!ev.repeat) this._ustaw("klaw", p, true);
    } else this._ustaw("klaw", p, false);
  }

  _widocznosc() {
    if (document.visibilityState === "visible") {
      this._padStart();
      return;
    }
    this._puscWszystko(); // a key or button let go on another tab never reaches us
    cancelAnimationFrame(this._raf);
    this._raf = null;
  }

  _sterowanie() {
    const root = this.shadowRoot;
    root.querySelectorAll(".ster").forEach((s) => s.addEventListener("contextmenu", (ev) => ev.preventDefault()));
    root.querySelectorAll(".ster button[data-p]").forEach((b) => {
      const p = b.dataset.p;
      b.addEventListener("pointerdown", (ev) => {
        ev.preventDefault();
        try {
          b.releasePointerCapture(ev.pointerId); // touch captures implicitly: without this no pointerleave
        } catch {}
        this._ustaw("ekran", p, true);
      });
      for (const typ of ["pointerup", "pointerleave", "pointercancel"]) b.addEventListener(typ, () => this._ustaw("ekran", p, false));
    });
    const joy = this.$("joy");
    const galka = this.$("galka");
    let aktywny = null;
    const ruch = (ev) => {
      const r = joy.getBoundingClientRect();
      const R = r.width * 0.29; // the knob stays inside the base
      let dx = ev.clientX - (r.left + r.width / 2);
      let dy = ev.clientY - (r.top + r.height / 2);
      const d = Math.hypot(dx, dy);
      if (d > R) {
        dx = (dx / d) * R;
        dy = (dy / d) * R;
      }
      galka.style.transform = `translate(${dx}px, ${dy}px)`;
      let k = null;
      if (d > 0.22 * R) k = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "prawo" : "lewo") : dy > 0 ? "dol" : "gora";
      if (k !== this._joyKierunek) {
        if (this._joyKierunek) this._ustaw("dotyk", this._joyKierunek, false);
        this._joyKierunek = k;
        if (k) this._ustaw("dotyk", k, true);
      }
    };
    const koniec = (ev) => {
      if (ev.pointerId !== aktywny) return;
      aktywny = null;
      galka.style.transform = "";
      this._puscWszystko(["dotyk"]);
    };
    joy.addEventListener("pointerdown", (ev) => {
      if (aktywny !== null) return;
      ev.preventDefault();
      aktywny = ev.pointerId;
      try {
        joy.setPointerCapture(ev.pointerId);
      } catch {}
      ruch(ev);
    });
    joy.addEventListener("pointermove", (ev) => ev.pointerId === aktywny && ruch(ev));
    for (const typ of ["pointerup", "pointercancel", "lostpointercapture"]) joy.addEventListener(typ, koniec);
  }

  // -------------------------------------------------------------------- pad
  _pady() {
    return polaczonePady(navigator.getGamepads ? navigator.getGamepads() : []);
  }
  _padStart() {
    if (this._raf || document.visibilityState !== "visible" || !this._pady().length) return;
    const krok = () => {
      this._raf = null;
      if (!this.isConnected || document.visibilityState !== "visible") return;
      const lista = this._pady();
      if (!lista.length) {
        this._padSprawdz();
        return;
      }
      try {
        this._padyZmiana(lista);
        for (const { index, pad } of lista) {
          const zrodlo = `pad${index}`; // every slot is its own source with its own side
          const teraz = przyciskiPada(pad);
          const bylo = this._trzymane.przyciski(zrodlo);
          for (const p of bylo) if (!teraz.has(p)) this._ustaw(zrodlo, p, false);
          for (const p of teraz) if (!bylo.has(p)) this._ustaw(zrodlo, p, true);
        }
      } catch (e) {
        // One bad frame must not stop reading the pads (held buttons would stay pressed on the curtain).
        if (!this._padBlad) console.warn("curtain_studio gry: pad", e);
        this._padBlad = true;
      }
      this._raf = requestAnimationFrame(krok);
    };
    this._raf = requestAnimationFrame(krok);
  }
  /** Pads came, went or were swapped: new sides, labels, and the sources that lost their slot or side let go. */
  _padyZmiana(lista, wymus = false) {
    const klucz = lista.map((p) => `${p.index}:${p.id}`).join("|");
    if (!wymus && klucz === this._padyKlucz) return;
    this._padyKlucz = klucz;
    const przed = new Map(this._trzymane.zrodla().map((z) => [z, this._stronaZrodla(z)]));
    const bylo = this._przypisanie;
    const w = przypiszStrony(lista, this._pamiecPadow, this._zamiana);
    if (w) this._zapiszPady(w.pamiec);
    this._przypisanie = w ? w.strony : null;
    // Two pads → one in a two-player game: the pad left keeps its paddle – this device's side follows it, as the
    // "Moja paletka" switch (back in the bar) then shows.
    const zostal = this.stan?.strony === 2 ? stronaPozostalego(lista, bylo) : 0;
    if (zostal && zostal !== this.strona) {
      this.strona = zostal;
      zapisz(KLUCZ_STRONA, String(zostal));
    }
    const sloty = new Set(lista.map((p) => `pad${p.index}`));
    this._puscWszystko(doPuszczenia(przed, sloty, (z) => this._stronaZrodla(z)));
    this._padyEtykiety(lista);
    if (!this.$("konsola").hidden) this._odswiez();
  }
  _zapiszPady(pamiec) {
    if (pamiec === this._pamiecPadow) return;
    this._pamiecPadow = pamiec;
    zapisz(KLUCZ_PADY, JSON.stringify(pamiec));
  }
  _padyEtykiety(lista) {
    const el = this.$("pad");
    const [A, B] = lista;
    let tekst = "";
    if (lista.length === 1) tekst = `Pad: ${nazwaPada(A.id)}`;
    else if (lista.length > 1) tekst = `Pady: ${nazwaPada(A.id)} · ${nazwaPada(B.id)}${lista.length > 2 ? ` +${lista.length - 2}` : ""}`;
    if (el.textContent !== tekst) el.textContent = tekst;
    el.title = lista.map((p) => p.id).join("\n"); // full ids: vendor and product for diagnosis
    const naStronie = (strona) => lista.find((p) => this._przypisanie?.[p.index] === strona);
    for (const [id, strona, f] of [["pad-l", 1, (n) => `◀ ${n}`], ["pad-p", 2, (n) => `${n} ▶`]]) {
      const pad = naStronie(strona);
      this.$(id).textContent = pad ? f(nazwaPada(pad.id)) : "";
      this.$(id).title = pad?.id || "";
    }
  }
  _padSprawdz() {
    if (this._pady().length) return;
    this._puscPady();
    cancelAnimationFrame(this._raf);
    this._raf = null;
    this._przypisanie = null;
    this._padyKlucz = "";
    this._padyEtykiety([]);
    if (!this.$("konsola").hidden) this._odswiez();
  }
}

if (!customElements.get("curtain-studio-gry")) customElements.define("curtain-studio-gry", CurtainStudioGry);
