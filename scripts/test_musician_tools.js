const assert = require("node:assert/strict");
const { pitch, key, chord, transpose, plan, renderParts } = require("../painel/static/painel/louvor_music_tools.js");
const cases = [
    () => assert.equal(transpose("C", 2), "D"),
    () => assert.equal(transpose("G/B", 2), "A/C#"),
    () => assert.equal(transpose("Am7", 2), "Bm7"),
    () => assert.equal(transpose("Cmaj7(#11)", -2, true), "Bbmaj7(#11)"),
    () => assert.equal(transpose("F#sus4/C#", 1), "Gsus4/D"),
    () => assert.equal(transpose("Bbadd9", 0, false), "Bbadd9"),
    () => assert.equal(transpose("[Refrão]", 5), "[Refrão]"),
    () => assert.equal(chord("Bridge"), null),
    () => assert.equal(key("H"), null),
    () => assert.equal(pitch("B#"), 0),
    () => assert.equal(pitch("D♭"), 1),
    () => assert.equal(plan("C", "D").offset, 2),
    () => assert.equal(plan("Am", "Bm").offset, 2),
    () => { assert.equal(plan("Am", "C").offset, 0); assert.ok(plan("Am", "C").warning); },
    () => assert.equal(plan("C", "").destination.text, "C"),
    () => assert.equal(plan("", "D").source, null),
    () => assert.deepEqual(renderParts("[C] texto [Refrão]\n[G/B] <b>", 2, false), [
        {text:"D",chord:true},{text:" texto ",chord:false},{text:"[Refrão]",chord:false},{text:"\n",chord:false},{text:"A/C#",chord:true},{text:" <b>",chord:false}
    ]),
    () => { for (let n=-12;n<=12;n++) assert.equal(pitch(transpose("C", n)), ((n % 12)+12)%12); },
];
cases.forEach(test => test());
console.log(`${cases.length} testes de ferramentas musicais: OK`);
