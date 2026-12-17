const H = require("./statblock-handoff.js");
const assert = (c, m) => { if (!c) { console.error("FAIL", m); process.exit(1); } console.log("ok", m); };

const monster = JSON.stringify({ name: "Krenko Iron-Grip (Gorukai)", desc: "50% & more #1" });
assert(H.monsterText("#monster=" + encodeURIComponent(monster)) === monster, "round-trips encoded monster JSON");
assert(H.monsterText("") === null, "empty fragment");
assert(H.monsterText("#other=1") === null, "unrelated fragment");
assert(H.monsterText(undefined) === null, "missing fragment");
let threw = false;
try { H.monsterText("#monster=%E0%A4%A"); } catch (e) { threw = /damaged/.test(e.message); }
assert(threw, "damaged encoding explains itself");
