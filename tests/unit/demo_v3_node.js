/* Bro mellem test_demo_v3_regler.py og demoens V3-regler i JavaScript.
   Testen skærer reglerne ud af api/demo_filer/index.html, gemmer dem i en midlertidig fil og kører:
     node demo_v3_node.js <regelfil> < opgaver.json
   Broen kører hver opgave gennem reglerne og skriver resultatet som JSON på stdout.
   Kør den ikke alene. */
const path = require('path');
const R = require(path.resolve(process.argv[2]));

function koer(besked, raa) {
  try {
    const { data, rettelser } = R.v3Fortolk(raa, besked.cv);
    const r = R.v3Beregn(besked, data);
    return { ok: true, score: r.score, delpoint: r.delpoint, afklar_skal: r.afklar_skal, rettelser };
  } catch (e) {
    if (e instanceof R.UgyldigtSvar) return { ok: false, fejl: e.message };
    return { nedbrud: String((e && e.stack) || e) };
  }
}

async function genforsoeg(t) {
  const sendt = [];
  let n = 0;
  const kald = async tekst => { sendt.push(tekst); return t.svar[n++]; };
  try {
    const { res } = await R.v3VurderEn(kald, t.besked);
    return { ok: true, score: res.score, delpoint: res.delpoint, afklar_skal: res.afklar_skal, sendt };
  } catch (e) {
    if (e instanceof R.VurderingFejl) return { ok: false, fejl: e.message, sendt };
    return { nedbrud: String((e && e.stack) || e), sendt };
  }
}

(async () => {
  // Hele input læses som UTF-8, så et tegn aldrig deles mellem to bidder.
  process.stdin.setEncoding('utf8');
  let ind = '';
  for await (const del of process.stdin) ind += del;
  const o = JSON.parse(ind);
  const ud = {
    sager: (o.sager || []).map(s => koer(s.besked, s.raa)),
    byg: (o.byg || []).map(x => R.v3BygOpgave(x)),
    cv: (o.cv || []).map(x => R.v3TjekCv(x, 'K1')),
    afrund: (o.afrund || []).map(([x, n]) => R.pyRound(x, n)),
    middel: (o.middel || []).map(R.pyMean),
    sum: (o.sum || []).map(R.pySum),
    dumps: (o.dumps || []).map(R.pyDumps),
    genforsoeg: [],
  };
  for (const t of o.genforsoeg || []) ud.genforsoeg.push(await genforsoeg(t));
  process.stdout.write(JSON.stringify(ud));
})();
