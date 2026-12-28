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
    const doc = {}, win = {}, browser = {};
    const overlay = element(), status = element(), close = element();
    overlay.querySelector = query => query === "button" ? close : status;
    close.addEventListener = (type, fn) => close[type] = fn;
    const drawer = {open:false, close(){this.open=false;}};
    const visits = [], frames = new Set();
    const paint = () => {
        for (const fn of [...frames]) { frames.delete(fn); fn(); }
    };
    const timers = new Map();
    const advance = time => {
        for (const [fn, delay] of timers) if (delay <= time) {
            timers.delete(fn); fn();
        }
    };
    const loc = new URL("https://app.test/agenda/");
    loc.assign = url => visits.push(url);
    browser.requestAnimationFrame = fn => {frames.add(fn); return fn;};
    browser.cancelAnimationFrame = fn => frames.delete(fn);
    vm.runInNewContext(src, {
        setTimeout: (fn, delay) => {timers.set(fn, delay); return fn;},
        clearTimeout: fn => timers.delete(fn),
        document: {getElementById: id => id==="louvor-progress" ? overlay : drawer, addEventListener: (type, fn) => doc[type] = fn},
        window: Object.assign(browser, {location: loc, addEventListener: (type, fn) => win[type] = fn}),
        location: loc, URL
    });
    const button = element({name:"action", value:"apply"});
    const form = Object.assign(element(), {method:"post", action:loc.href});
    const submit = (overrides = {}) => {
        const e = {target:form, submitter:button, defaultPrevented:false, preventDefault(){this.defaultPrevented=true;}, ...overrides};
        doc.submit(e); return e;
    };
    const click = (href, attrs = {}, overrides = {}, menu = false) => {
        const a = Object.assign(element({href, ...attrs}), {href:new URL(href,loc).href});
        a.closest = () => menu ? drawer : null;
        const e = {target:{closest:()=>a}, cancelable:true, button:0, defaultPrevented:false, preventDefault(){this.defaultPrevented=true;}, ...overrides};
        doc.click(e); return {e,a};
    };
    return {drawer, visits, paint, button, form, submit, click, overlay, status, close, advance, feedback:browser.louvorFeedback, reset:win.pageshow, hide:win.pagehide};
}
let count = 0;
function test(name, fn) {fn(); count++; console.log("OK", name);}
test("POST preserva submitter e bloqueia segundo envio",()=>{
    const s=setup();
    assert.equal(s.submit().defaultPrevented,false);
    assert.equal(s.button.getAttribute("aria-busy"),"true");
    assert.equal(s.button.getAttribute("name"),"action");
    assert.equal(s.button.getAttribute("value"),"apply");
    assert.equal(s.button.hasAttribute("disabled"),false);
    assert.equal(s.submit().defaultPrevented,true);
    assert.equal(s.click("/integrantes/").e.defaultPrevented,true);
});
test("confirmação cancelada não trava página",()=>{
    const s=setup(); s.submit({defaultPrevented:true});
    assert.equal(s.button.getAttribute("aria-busy"),null);
    assert.equal(s.submit().defaultPrevented,false);
});
test("links comuns, repetidos e restauração",()=>{
    const s=setup(); const {e,a}=s.click("/integrantes/");
    assert.equal(e.defaultPrevented,false);
    assert.equal(a.getAttribute("aria-busy"),"true");
    assert.equal(a.classList.contains("louvor-request-pending"),true);
    assert.equal(s.click("/integrantes/").e.defaultPrevented,true);
    s.reset(); assert.equal(s.button.getAttribute("aria-busy"),null);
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
        assert.equal(s.button.getAttribute("aria-busy"),null);
    }
});
test("demora não repete escrita automaticamente",()=>{
    const s=setup();s.submit();
    assert.equal(s.button.getAttribute("aria-busy"),"true");
    assert.equal(s.submit().defaultPrevented,true);
    s.reset();assert.equal(s.submit().defaultPrevented,false);
});
test("formulários externos, nova aba e opt-out",()=>{
    const s=setup();s.form.action="https://outro.test/";
    assert.equal(s.submit().defaultPrevented,false);
    assert.equal(s.button.getAttribute("aria-busy"),null);
    s.form.action="https://app.test/agenda/";
    s.button.setAttribute("formtarget","_blank");
    s.submit();assert.equal(s.button.getAttribute("aria-busy"),null);
    s.button.removeAttribute("formtarget");
    s.form.setAttribute("data-louvor-no-feedback","");
    s.submit();assert.equal(s.button.getAttribute("aria-busy"),null);
});
test("GET nativo sem botão e envio pelo teclado",()=>{
    const s=setup();s.form.method="get";
    const e=s.submit({submitter:null});assert.equal(e.defaultPrevented,false);
    assert.equal(s.form.getAttribute("aria-busy"),"true");
    assert.equal(s.submit({submitter:null}).defaultPrevented,true);
    s.reset();assert.equal(s.form.getAttribute("aria-busy"),null);
});
test("navegação GET diferente não fica presa a uma navegação anterior",()=>{
    const s=setup();
    assert.equal(s.click("/integrantes/").e.defaultPrevented,false);
    assert.equal(s.click("/agenda/").e.defaultPrevented,false);
    assert.equal(s.click("/agenda/").e.defaultPrevented,true);
});
test("navegação exibe o aviso já no toque e limpa ao voltar",()=>{
    const s=setup(); s.click("/integrantes/");
    assert.equal(s.overlay.hidden,false); assert.equal(s.status.textContent,"Carregando…");
    s.hide(); s.advance(1000); assert.equal(s.overlay.hidden,true);
    s.click("/agenda/"); s.advance(180);
    assert.equal(s.overlay.hidden,false);
    assert.equal(s.status.textContent,"Carregando…");
    s.reset(); assert.equal(s.overlay.hidden,true);
});
test("POST mostra aviso imediato e protege contra reenvio até em conexão lenta",()=>{
    const s=setup();
    s.submit();
    assert.equal(s.overlay.hidden,false);
    assert.equal(s.status.textContent,"Processando…");
    assert.equal(s.close.hidden,true);
    s.advance(20000); assert.equal(s.close.hidden,false);
    assert.equal(s.submit().defaultPrevented,true);
    s.close.click(); assert.equal(s.overlay.hidden,true);
    assert.equal(s.button.getAttribute("aria-busy"),null);
});
test("troca de página restaura o indicador e cancela os temporizadores antigos",()=>{
    const s=setup();
    const first=s.click("/agenda/").a;
    const second=s.click("/integrantes/").a;
    assert.equal(first.getAttribute("aria-busy"),null);
    assert.equal(first.classList.contains("louvor-request-pending"),false);
    assert.equal(second.getAttribute("aria-busy"),"true");
    s.hide(); s.advance(20000);
    assert.equal(s.overlay.hidden,true);
    assert.equal(s.status.textContent,"");
    assert.equal(second.getAttribute("aria-busy"),null);
});
test("confirmação cancelada e ações locais não exibem aviso",()=>{
    const s=setup();
    s.submit({defaultPrevented:true});
    s.click("#ajuda");
    s.click("/arquivo/",{download:""});
    s.advance(20000);
    assert.equal(s.overlay.hidden,true);
    assert.equal(s.status.textContent,"");
});
test("atualização parcial não duplica e não apaga um envio posterior",()=>{
    const s=setup();
    let cancelled=0;
    const finish=s.feedback.begin(s.button, "day1", ()=>cancelled++);
    assert.equal(s.overlay.hidden,false);
    assert.equal(s.feedback.begin(s.button, "day1"),null);
    s.submit();
    assert.equal(cancelled,1);
    finish();
    assert.equal(s.status.textContent,"Processando…");
    assert.equal(s.feedback.begin(s.button, "day2"),null);
    s.reset();
    s.feedback.begin(s.button,"day3")();
    assert.equal(s.overlay.hidden,true);
});
test("Mais fecha e mostra o aviso antes de abrir a página uma única vez",()=>{
    const s=setup();
    s.drawer.open=true;
    const {e}=s.click("/convites/", {}, {}, true);
    assert.equal(e.defaultPrevented,true);
    assert.equal(s.drawer.open,false);
    assert.equal(s.status.textContent,"Carregando…");
    assert.equal(s.overlay.hidden,false);
    s.paint();
    assert.equal(s.visits.length,0);
    assert.equal(s.click("/convites/", {}, {}, true).e.defaultPrevented,true);
    s.paint();
    s.advance(200);
    assert.deepEqual(s.visits,["https://app.test/convites/"]);
    s.reset();
    assert.equal(s.overlay.hidden,true);
});
test("menu não depende de animação e uma saída cancela a navegação pendente",()=>{
    const s=setup();
    s.click("/mural/", {}, {}, true);
    s.advance(150);
    s.paint();s.paint();
    assert.deepEqual(s.visits,["https://app.test/mural/"]);
    s.click("/convites/", {}, {}, true);
    s.hide();
    s.paint();s.paint();s.advance(200);
    assert.equal(s.visits.length,1);
    assert.equal(s.overlay.hidden,true);
});
test("links com modificador e nova aba preservam o menu e a navegação nativa",()=>{
    const s=setup();
    s.drawer.open=true;
    assert.equal(s.click("/convites/", {}, {metaKey:true}, true).e.defaultPrevented,false);
    assert.equal(s.click("/mural/", {target:"_blank"}, {}, true).e.defaultPrevented,false);
    s.paint();s.paint();s.advance(250);
    assert.equal(s.visits.length,0);
    assert.equal(s.overlay.hidden,true);
    assert.equal(s.drawer.open,true);
});
test("envio do menu e ações assíncronas usam Processando sem duplicação",()=>{
    const s=setup();
    s.drawer.open=true;
    assert.equal(s.submit().defaultPrevented,false);
    assert.equal(s.drawer.open,false);
    assert.equal(s.status.textContent,"Processando…");
    s.reset();
    const done=s.feedback.begin(s.button,"push",null,true);
    assert.equal(s.status.textContent,"Processando…");
    assert.equal(s.feedback.begin(s.button,"push",null,true),null);
    assert.equal(s.click("/agenda/").e.defaultPrevented,true);
    done();
    assert.equal(s.overlay.hidden,true);
});
console.log(count+" grupos aprovados.");
