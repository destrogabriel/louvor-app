"use strict";
// No extra dependencies. Run: node scripts/test_request_feedback.js
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const src = fs.readFileSync(path.join(__dirname, "../painel/static/painel/louvor_request_feedback.js"), "utf8");

function element(attrs = {}) {
    const classes = new Set();
    return {
        hidden: true, textContent: "", classList: {add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c)},
        getAttribute: key => attrs[key] ?? null, hasAttribute: key => key in attrs,
        setAttribute: (key, value) => attrs[key] = value, removeAttribute: key => delete attrs[key]
    };
}
function setup() {
    const doc = {}, win = {}, notice = element();
    const loc = new URL("https://app.test/agenda/");
    let slow = null;
    vm.runInNewContext(src, {
        document: {getElementById: () => notice, addEventListener: (type, fn) => doc[type] = fn},
        window: {location: loc, addEventListener: (type, fn) => win[type] = fn},
        location: loc, URL, setTimeout: fn => {slow = fn; return 1;}, clearTimeout: () => {slow = null;}
    });
    const button = element({name:"action", value:"apply"});
    const form = Object.assign(element(), {method:"post", action:loc.href});
    const submit = (overrides = {}) => {
        const e = {target:form, submitter:button, defaultPrevented:false, preventDefault(){this.defaultPrevented=true;}, ...overrides};
        doc.submit(e); return e;
    };
    const click = (href, attrs = {}, overrides = {}) => {
        const a = Object.assign(element({href, ...attrs}), {href:new URL(href,loc).href});
        const e = {target:{closest:()=>a}, button:0, defaultPrevented:false, preventDefault(){this.defaultPrevented=true;}, ...overrides};
        doc.click(e); return {e,a};
    };
    return {notice, button, form, submit, click, reset:win.pageshow, slow:()=>slow()};
}
let count = 0;
function test(name, fn) {fn(); count++; console.log("OK", name);}
test("POST preserva submitter e bloqueia segundo envio",()=>{
    const s=setup();
    assert.equal(s.submit().defaultPrevented,false);
    assert.equal(s.notice.hidden,false);
    assert.equal(s.button.getAttribute("name"),"action");
    assert.equal(s.button.getAttribute("value"),"apply");
    assert.equal(s.button.hasAttribute("disabled"),false);
    assert.equal(s.submit().defaultPrevented,true);
    assert.equal(s.click("/integrantes/").e.defaultPrevented,true);
});
test("confirmação cancelada não trava página",()=>{
    const s=setup(); s.submit({defaultPrevented:true});
    assert.equal(s.notice.hidden,true);
    assert.equal(s.submit().defaultPrevented,false);
});
test("links comuns, repetidos e restauração",()=>{
    const s=setup(); const {e,a}=s.click("/integrantes/");
    assert.equal(e.defaultPrevented,false);
    assert.equal(a.getAttribute("aria-busy"),"true");
    assert.equal(s.click("/integrantes/").e.defaultPrevented,true);
    s.reset(); assert.equal(s.notice.hidden,true);
    assert.equal(a.getAttribute("aria-busy"),null);
    assert.equal(s.click("/integrantes/").e.defaultPrevented,false);
});
test("links externos, nova aba, download e fragmentos não bloqueiam",()=>{
    const s=setup();
    for(const [url,attrs,extra] of [
        ["https://outro.test/",{},{}], ["/agenda/",{target:"_blank"},{}],
        ["/arquivo/",{download:""},{}], ["#seccao",{},{}], ["/agenda/#sec",{},{}],
        ["/integrantes/",{},{ctrlKey:true}], ["/integrantes/",{"data-louvor-no-feedback":""},{}]
    ]) {
        assert.equal(s.click(url,attrs,extra).e.defaultPrevented,false);
        assert.equal(s.notice.hidden,true);
    }
});
test("demora não repete escrita automaticamente",()=>{
    const s=setup();s.submit();s.slow();
    assert.match(s.notice.textContent,/Aguarde/);
    assert.equal(s.submit().defaultPrevented,true);
    s.reset();assert.equal(s.submit().defaultPrevented,false);
});
test("formulários externos, nova aba e opt-out",()=>{
    const s=setup();s.form.action="https://outro.test/";
    assert.equal(s.submit().defaultPrevented,false);
    assert.equal(s.notice.hidden,true);
    s.form.action="https://app.test/agenda/";
    s.button.setAttribute("formtarget","_blank");
    s.submit();assert.equal(s.notice.hidden,true);
    s.button.removeAttribute("formtarget");
    s.form.setAttribute("data-louvor-no-feedback","");
    s.submit();assert.equal(s.notice.hidden,true);
});
test("GET nativo sem botão e envio pelo teclado",()=>{
    const s=setup();s.form.method="get";
    const e=s.submit({submitter:null});assert.equal(e.defaultPrevented,false);
    assert.equal(s.notice.textContent,"Carregando…");
    assert.equal(s.form.getAttribute("aria-busy"),"true");
    s.reset();assert.equal(s.form.getAttribute("aria-busy"),null);
});
console.log(count+" grupos aprovados.");
