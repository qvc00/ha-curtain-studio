// Two pads on one device – pure logic of frontend/pady.js (no browser): `node tests/test_gry_pady.mjs`, exit 1 on error.
// The repo has no package.json, so Node would load a .js file as CommonJS: import the module's text as ES module.
import { readFileSync } from "node:fs";

const zrodlo = readFileSync(new URL("../custom_components/curtain_studio/frontend/pady.js", import.meta.url), "utf8");
const { PAD, polaczonePady, nazwaPada, przyciskiPada, przypiszStrony, zamienStrony, stronaPozostalego, doPuszczenia, Trzymane } =
  await import(`data:text/javascript;base64,${Buffer.from(zrodlo).toString("base64")}`);

let bledy = 0;
function sprawdz(opis, wynik, oczekiwane) {
  const a = JSON.stringify(wynik);
  const b = JSON.stringify(oczekiwane);
  if (a === b) console.log(`  ok  ${opis}`);
  else {
    bledy += 1;
    console.log(`BŁĄD  ${opis}\n      jest:      ${a}\n      oczekiwane: ${b}`);
  }
}

const przyciski = (wcisniete = []) => Array.from({ length: 17 }, (_, i) => ({ pressed: wcisniete.includes(i), value: 0 }));
const pad = (id, index, { wcisniete = [], osie = [0, 0, 0, 0], connected = true } = {}) =>
  ({ id, index, connected, mapping: "standard", buttons: przyciski(wcisniete), axes: osie });
const ID_A = "Pad A (STANDARD GAMEPAD Vendor: 0001 Product: 0001)";
const ID_B = "Pad B (Vendor: 0002 Product: 0002)";
const ID_C = "Pad C (STANDARD GAMEPAD Vendor: 0003 Product: 0003)";
const lista = (...pady) => polaczonePady(pady);

console.log("polaczonePady");
sprawdz("puste sloty i rozłączony pad pominięte, rosnąco po index",
  polaczonePady([null, pad(ID_B, 1), null, pad(ID_A, 3), pad(ID_C, 2, { connected: false })]).map((p) => [p.index, p.id]),
  [[1, ID_B], [3, ID_A]]);
sprawdz("brak listy → []", polaczonePady(undefined), []);
sprawdz("PAD bez zmian (A, B, Start, krzyżak)", PAD, { 0: "a", 1: "b", 9: "start", 12: "gora", 13: "dol", 14: "lewo", 15: "prawo" });

console.log("nazwaPada");
sprawdz("id Xboxa ze STANDARD GAMEPAD", nazwaPada("Xbox Wireless Controller (STANDARD GAMEPAD Vendor: 045e Product: 02fd)"),
  "Xbox Wireless Controller");
sprawdz("id bez STANDARD GAMEPAD", nazwaPada("PG-9087 (Vendor: 1949 Product: 0402)"), "PG-9087");
sprawdz("nazwa z nawiasem zostaje", nazwaPada("Pad (Bluetooth) (Vendor: 0001 Product: 0001)"), "Pad (Bluetooth)");
sprawdz("pusty → Pad", nazwaPada(""), "Pad");
sprawdz("pad bez nazwy → Pad", nazwaPada(" (STANDARD GAMEPAD Vendor: 0001 Product: 0001)"), "Pad");
sprawdz("undefined → Pad", nazwaPada(undefined), "Pad");

console.log("przyciskiPada");
sprawdz("przyciski 0, 9, 12", [...przyciskiPada(pad(ID_A, 0, { wcisniete: [0, 9, 12] }))].sort(), ["a", "gora", "start"]);
sprawdz("oś X -0,6 → lewo", [...przyciskiPada(pad(ID_A, 0, { osie: [-0.6, 0, 0, 0] }))], ["lewo"]);
sprawdz("oś X 0,4 → nic", [...przyciskiPada(pad(ID_A, 0, { osie: [0.4, 0, 0, 0] }))], []);
sprawdz("oś Y 0,7 → dol, oś X 0,9 → prawo", [...przyciskiPada(pad(ID_A, 0, { osie: [0.9, 0.7, 0, 0] }))].sort(), ["dol", "prawo"]);
sprawdz("przycisk spoza PAD (2 = X) → nic", [...przyciskiPada(pad(ID_A, 0, { wcisniete: [2, 3] }))], []);

console.log("przypiszStrony");
sprawdz("1 pad → null", przypiszStrony(lista(pad(ID_A, 0)), {}), null);
sprawdz("0 padów → null", przypiszStrony([], {}), null);
let w = przypiszStrony(lista(pad(ID_A, 0), pad(ID_B, 1)), {});
sprawdz("pierwszy raz: niższy slot = lewa, pamięć zapisana", w, { strony: { 0: 1, 1: 2 }, pamiec: { [ID_A]: 1, [ID_B]: 2 } });
const pamiec = w.pamiec;
w = przypiszStrony(lista(pad(ID_B, 0), pad(ID_A, 1)), pamiec);
sprawdz("odwrócone sloty z pamięcią → strony za id", w.strony, { 0: 2, 1: 1 });
sprawdz("odwrócone sloty: ta sama pamięć (nic do zapisu)", w.pamiec === pamiec, true);
w = przypiszStrony(lista(pad(ID_A, 0), pad(ID_C, 2)), { [ID_C]: 1 });
sprawdz("tylko drugi w pamięci: on swoją, pierwszy przeciwną", w, { strony: { 0: 2, 2: 1 }, pamiec: { [ID_C]: 1, [ID_A]: 2 } });
w = przypiszStrony(lista(pad(ID_A, 1), pad(ID_C, 3)), { [ID_A]: 2 });
sprawdz("tylko pierwszy w pamięci", w, { strony: { 1: 2, 3: 1 }, pamiec: { [ID_A]: 2, [ID_C]: 1 } });
w = przypiszStrony(lista(pad(ID_A, 0), pad(ID_B, 1)), { [ID_A]: 2, [ID_B]: 2 });
sprawdz("oba w pamięci z tą samą stroną: pierwszy swoją", w, { strony: { 0: 2, 1: 1 }, pamiec: { [ID_A]: 2, [ID_B]: 1 } });
w = przypiszStrony(lista(pad(ID_A, 0), pad(ID_A, 1)), {});
sprawdz("to samo id: kolejność slotów, pamięć bez zmian", w, { strony: { 0: 1, 1: 2 }, pamiec: {} });
w = przypiszStrony(lista(pad(ID_A, 0), pad(ID_A, 1)), {}, true);
sprawdz("to samo id + zamiana", w.strony, { 0: 2, 1: 1 });
w = przypiszStrony(lista(pad(ID_A, 0), pad(ID_B, 1), pad(ID_C, 2)), {});
sprawdz("trzeci pad bez strony", w.strony, { 0: 1, 1: 2 });
sprawdz("trzeci pad poza pamięcią", Object.keys(w.pamiec).sort(), [ID_A, ID_B].sort());
w = przypiszStrony(lista(pad(ID_A, 0), pad(ID_B, 1)), { [ID_A]: "x", [ID_B]: 3 });
sprawdz("niepoprawna pamięć (\"x\", 3) = brak wpisu", w, { strony: { 0: 1, 1: 2 }, pamiec: { [ID_A]: 1, [ID_B]: 2 } });
w = przypiszStrony(lista(pad(ID_A, 0), pad(ID_B, 1)), { [ID_A]: "2" });
sprawdz("tekst \"2\" w pamięci = brak wpisu", w.strony, { 0: 1, 1: 2 });
sprawdz("pamięć null → jak pusta", przypiszStrony(lista(pad(ID_A, 0), pad(ID_B, 1)), null).strony, { 0: 1, 1: 2 });

console.log("zamienStrony");
let z = zamienStrony(lista(pad(ID_A, 0), pad(ID_B, 1)), { [ID_A]: 1, [ID_B]: 2 }, false);
sprawdz("różne id: pamięć zamieniona, zamiana bez zmian", z, { pamiec: { [ID_A]: 2, [ID_B]: 1 }, zamiana: false });
sprawdz("po zamianie przypisanie odwrócone", przypiszStrony(lista(pad(ID_A, 0), pad(ID_B, 1)), z.pamiec).strony, { 0: 2, 1: 1 });
z = zamienStrony(lista(pad(ID_A, 0), pad(ID_B, 1)), {}, false);
sprawdz("różne id bez pamięci: zapis zamienionych", z.pamiec, { [ID_A]: 2, [ID_B]: 1 });
z = zamienStrony(lista(pad(ID_A, 0), pad(ID_A, 1)), {}, false);
sprawdz("to samo id: zamiana odwrócona, pamięć bez zmian", z, { pamiec: {}, zamiana: true });
z = zamienStrony(lista(pad(ID_A, 0), pad(ID_A, 1)), {}, true);
sprawdz("to samo id drugi raz: zamiana wraca", z.zamiana, false);
z = zamienStrony(lista(pad(ID_A, 0)), { [ID_A]: 1 }, false);
sprawdz("1 pad: nic", z, { pamiec: { [ID_A]: 1 }, zamiana: false });

console.log("stronaPozostalego");
sprawdz("lewy pad zasnął: prawy (slot 1) zostaje przy 2", stronaPozostalego(lista(pad(ID_B, 1)), { 0: 1, 1: 2 }), 2);
sprawdz("prawy zasnął: lewy (slot 0) zostaje przy 1", stronaPozostalego(lista(pad(ID_A, 0)), { 0: 1, 1: 2 }), 1);
sprawdz("wcześniej bez przypisania → 0", stronaPozostalego(lista(pad(ID_A, 0)), null), 0);
sprawdz("dwa pady → 0", stronaPozostalego(lista(pad(ID_A, 0), pad(ID_B, 1)), { 0: 1, 1: 2 }), 0);
sprawdz("pad w slocie bez strony → 0", stronaPozostalego(lista(pad(ID_C, 2)), { 0: 1, 1: 2 }), 0);

console.log("doPuszczenia");
const strony = (m) => (zr) => m[zr];
sprawdz("pad zasnął z wciśniętym przyciskiem → puszczony; drugi bez zmiany zostaje",
  doPuszczenia(new Map([["pad0", 1], ["pad1", 2]]), new Set(["pad1"]), strony({ pad0: 1, pad1: 2 })), ["pad0"]);
sprawdz("odwrócone sloty (obudzone w innej kolejności) → oba puszczone",
  doPuszczenia(new Map([["pad0", 1], ["pad1", 2]]), new Set(["pad0", "pad1"]), strony({ pad0: 2, pad1: 1 })), ["pad0", "pad1"]);
sprawdz("„⇄ Zamień” przy trzymaniu → puszczony pad, który zmienił stronę",
  doPuszczenia(new Map([["pad1", 2]]), new Set(["pad0", "pad1"]), strony({ pad1: 1 })), ["pad1"]);
sprawdz("klawiatura bez zmiany strony zostaje",
  doPuszczenia(new Map([["klaw", 1], ["pad0", 1]]), new Set(["pad0"]), strony({ klaw: 1, pad0: 1 })), []);
sprawdz("strona urządzenia poszła za pozostałym padem → klawiatura i ekran puszczone, pad zostaje",
  doPuszczenia(new Map([["klaw", 1], ["ekran", 1], ["pad1", 2]]), new Set(["pad1"]), strony({ klaw: 2, ekran: 2, pad1: 2 })),
  ["klaw", "ekran"]);
sprawdz("nic nie trzymane → nic", doPuszczenia(new Map(), new Set(), strony({})), []);

console.log("Trzymane");
let t = new Trzymane();
sprawdz("jednostronna: pad0 a → zmiana", t.ustaw("pad0", "a", true, 1), [{ przycisk: "a", wcisniety: true, strona: 1 }]);
sprawdz("jednostronna: pad1 a → bez zmiany", t.ustaw("pad1", "a", true, 1), []);
sprawdz("jednostronna: puszczenie pad1 → bez zmiany", t.ustaw("pad1", "a", false, 1), []);
sprawdz("trzyma a (pad0)", t.trzyma("a"), true);
sprawdz("jednostronna: puszczenie pad0 → zmiana", t.ustaw("pad0", "a", false, 1), [{ przycisk: "a", wcisniety: false, strona: 1 }]);
sprawdz("po puszczeniu nikt nie trzyma a", t.trzyma("a"), false);
sprawdz("puszczenie nietrzymanego → bez zmiany", t.ustaw("pad0", "a", false, 1), []);

t = new Trzymane();
sprawdz("dwie strony: pad0 gora na 1", t.ustaw("pad0", "gora", true, 1), [{ przycisk: "gora", wcisniety: true, strona: 1 }]);
sprawdz("dwie strony: pad1 gora na 2 → osobna zmiana", t.ustaw("pad1", "gora", true, 2), [{ przycisk: "gora", wcisniety: true, strona: 2 }]);
sprawdz("dwie strony: puszczenie pad1 → zmiana tylko strony 2", t.ustaw("pad1", "gora", false, 2),
  [{ przycisk: "gora", wcisniety: false, strona: 2 }]);
sprawdz("strona 1 dalej trzyma (podświetlenie)", t.trzyma("gora"), true);

t = new Trzymane();
t.ustaw("pad0", "gora", true, 1);
t.ustaw("pad0", "a", true, 1);
sprawdz("zmiana strony źródła: puszczenie pod starą + naciśnięcie pod nową", t.ustaw("pad0", "gora", true, 2), [
  { przycisk: "gora", wcisniety: false, strona: 1 },
  { przycisk: "a", wcisniety: false, strona: 1 },
  { przycisk: "gora", wcisniety: true, strona: 2 },
]);
sprawdz("po zmianie strony źródło trzyma tylko nowy przycisk", [...t.przyciski("pad0")], ["gora"]);
sprawdz("zmiana strony nie rusza innego źródła na starej stronie", (() => {
  const u = new Trzymane();
  u.ustaw("klaw", "dol", true, 1);
  u.ustaw("pad0", "dol", true, 1);
  return u.ustaw("pad0", "a", true, 2); // dol stays held by klaw on side 1 → no release of side 1
})(), [{ przycisk: "a", wcisniety: true, strona: 2 }]);

t = new Trzymane();
t.ustaw("pad0", "a", true, 1);
t.ustaw("pad1", "gora", true, 2);
t.ustaw("klaw", "start", true, 1);
sprawdz("zrodla() – kto coś trzyma", t.zrodla().sort(), ["klaw", "pad0", "pad1"]);
sprawdz("pusc([\"pad1\"]) – tylko pad1", t.pusc(["pad1"]), [{ przycisk: "gora", wcisniety: false, strona: 2 }]);
sprawdz("pad0 dalej trzyma a", [...t.przyciski("pad0")], ["a"]);
sprawdz("pusc() nieznanego źródła – nic", t.pusc(["pad3"]), []);
sprawdz("pusc() – wszystko", t.pusc(), [
  { przycisk: "a", wcisniety: false, strona: 1 },
  { przycisk: "start", wcisniety: false, strona: 1 },
]);
sprawdz("po pusc() nikt nic nie trzyma", t.zrodla(), []);
sprawdz("przyciski() to kopia", (() => {
  const u = new Trzymane();
  u.ustaw("pad0", "a", true, 1);
  u.przyciski("pad0").clear();
  return u.trzyma("a");
})(), true);

if (bledy) {
  console.log(`\n${bledy} błędów`);
  process.exit(1);
}
console.log("\nOK");
