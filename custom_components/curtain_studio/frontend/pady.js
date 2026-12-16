// Curtain Studio – pads on the "Gry" page (qvc00 fork, 2.3.0+dk.9): pure logic, no DOM and no localStorage (the
// memory is passed in and returned), so `node tests/test_gry_pady.mjs` checks it without a browser.
// Two pads on one device: the first two connected pads get the two sides (1 = left, 2 = right). Chrome gives a pad
// the lowest free slot when it connects, so the slot changes when pads wake up in another order – the side follows
// the pad's id kept in the memory; the first time the lower slot is the left side. Two pads of the same model share
// one id: then only the slot order counts (and a swap flag that is not kept).
// No imports here: the Node test loads this file as a data: URL (no package.json, so a plain .js import would be
// CommonJS), and a relative import would not resolve there.

export const PAD = { 12: "gora", 13: "dol", 14: "lewo", 15: "prawo", 0: "a", 1: "b", 9: "start" };

const strona = (v) => (v === 1 || v === 2 ? v : 0); // 0 = no valid entry

/** getGamepads() → [{ index, id, pad }] of the connected pads, lowest slot first. */
export function polaczonePady(lista) {
  return Array.from(lista || [])
    .map((p, i) => (p && p.connected !== false
      ? { index: Number.isInteger(p.index) ? p.index : i, id: String(p.id || ""), pad: p } : null))
    .filter(Boolean)
    .sort((a, b) => a.index - b.index);
}

/** Short name for labels: the id without Chrome's "(STANDARD GAMEPAD Vendor: … Product: …)" part. */
export function nazwaPada(id) {
  const s = String(id || "");
  const i = s.lastIndexOf(" (");
  return (i >= 0 ? s.slice(0, i) : s).trim() || "Pad"; // a pad without a name: " (STANDARD GAMEPAD …)" → "Pad"
}

/** Buttons held on one pad (names from PAD) plus the left stick as directions. */
export function przyciskiPada(pad) {
  const teraz = new Set();
  for (const [i, p] of Object.entries(PAD)) if (pad?.buttons?.[i]?.pressed) teraz.add(p);
  const [ax = 0, ay = 0] = pad?.axes || [];
  if (ax < -0.5) teraz.add("lewo");
  if (ax > 0.5) teraz.add("prawo");
  if (ay < -0.5) teraz.add("gora");
  if (ay > 0.5) teraz.add("dol");
  return teraz;
}

/**
 * Sides of the first two pads (A = lowest slot, B = the next one; further pads get no side here – gry.js gives them
 * the device's side, so a third pad steers along with A or B).
 * → null with fewer than two pads (a pad then steers the device's side), else { strony: { [index]: 1 | 2 }, pamiec }.
 * The returned memory is the same object when nothing had to be written.
 */
export function przypiszStrony(pady, pamiec, zamiana = false) {
  const mem = pamiec && typeof pamiec === "object" && !Array.isArray(pamiec) ? pamiec : {};
  if (!pady || pady.length < 2) return null;
  const [A, B] = pady;
  let sA;
  let sB;
  if (A.id === B.id) {
    sA = zamiana ? 2 : 1;
    sB = 3 - sA;
    return { strony: { [A.index]: sA, [B.index]: sB }, pamiec: mem };
  }
  const mA = strona(mem[A.id]);
  const mB = strona(mem[B.id]);
  if (mA && mB && mA !== mB) return { strony: { [A.index]: mA, [B.index]: mB }, pamiec: mem };
  if (mA) [sA, sB] = [mA, 3 - mA]; // A known (also: both known with the same side) – A keeps it
  else if (mB) [sA, sB] = [3 - mB, mB];
  else [sA, sB] = [1, 2];
  return { strony: { [A.index]: sA, [B.index]: sB }, pamiec: { ...mem, [A.id]: sA, [B.id]: sB } };
}

/** "⇄ Zamień": different ids swap their sides in the memory, the same id flips the swap flag. → { pamiec, zamiana } */
export function zamienStrony(pady, pamiec, zamiana) {
  const teraz = przypiszStrony(pady, pamiec, zamiana);
  if (!teraz) return { pamiec, zamiana };
  const [A, B] = pady;
  if (A.id === B.id) return { pamiec: teraz.pamiec, zamiana: !zamiana };
  return {
    pamiec: { ...teraz.pamiec, [A.id]: 3 - teraz.strony[A.index], [B.id]: 3 - teraz.strony[B.index] },
    zamiana,
  };
}

/**
 * Two pads → one (the other fell asleep or lost Bluetooth): the side the pad left had, so it keeps its paddle;
 * 0 when there is not exactly one pad or it had no side. `przed` = the assignment before ({ [index]: 1 | 2 } or null).
 */
export function stronaPozostalego(pady, przed) {
  return pady?.length === 1 ? strona(przed?.[pady[0].index]) : 0;
}

/**
 * Sources to let go of after the pads or the device's side changed: a pad whose slot is gone, and any source whose
 * side is now different. `przed` = Map source → side before (sources holding something), `sloty` = Set of "pad<i>"
 * still connected, `stronaPo(source)` = the side now. → source names. A pad still holding a button gets it pressed
 * again on its new side in the next frame.
 */
export function doPuszczenia(przed, sloty, stronaPo) {
  return [...przed]
    .filter(([z, s]) => (/^pad\d$/.test(z) && !sloty.has(z)) || stronaPo(z) !== s)
    .map(([z]) => z);
}

/**
 * Buttons held by each source (keyboard, screen, touch stick, pad0…pad3), each source on one side. A (side, button)
 * is pressed while any source on that side holds it; only changes of that state are returned, to be sent.
 */
export class Trzymane {
  constructor() {
    this._z = new Map(); // source → { strona, przyciski: Set }
  }

  _wcisniety(strona, przycisk) {
    for (const z of this._z.values()) if (z.strona === strona && z.przyciski.has(przycisk)) return true;
    return false;
  }

  _zmien(z, przycisk, wcisniety) {
    const przed = this._wcisniety(z.strona, przycisk);
    z.przyciski[wcisniety ? "add" : "delete"](przycisk);
    const po = this._wcisniety(z.strona, przycisk);
    return przed === po ? [] : [{ przycisk, wcisniety: po, strona: z.strona }];
  }

  /** → [{ przycisk, wcisniety, strona }]. A new side first lets go of everything the source held on the old one. */
  ustaw(zrodlo, przycisk, wcisniety, strona) {
    let z = this._z.get(zrodlo);
    if (!z) {
      z = { strona, przyciski: new Set() };
      this._z.set(zrodlo, z);
    }
    const zmiany = [];
    if (z.strona !== strona) {
      for (const p of [...z.przyciski]) zmiany.push(...this._zmien(z, p, false));
      z.strona = strona;
    }
    zmiany.push(...this._zmien(z, przycisk, wcisniety));
    return zmiany;
  }

  /** Lets go of everything the given sources hold (no argument: all sources). → list of changes */
  pusc(zrodla) {
    const zmiany = [];
    for (const nazwa of zrodla ?? [...this._z.keys()]) {
      const z = this._z.get(nazwa);
      if (z) for (const p of [...z.przyciski]) zmiany.push(...this._zmien(z, p, false));
    }
    return zmiany;
  }

  przyciski(zrodlo) {
    return new Set(this._z.get(zrodlo)?.przyciski || []);
  }

  /** Any source holds the button, on any side (lights the on-screen button). */
  trzyma(przycisk) {
    for (const z of this._z.values()) if (z.przyciski.has(przycisk)) return true;
    return false;
  }

  zrodla() {
    return [...this._z].filter(([, z]) => z.przyciski.size).map(([nazwa]) => nazwa);
  }
}
