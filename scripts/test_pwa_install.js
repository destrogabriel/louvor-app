/* Dependency-free behavior test of the installation controls (Node.js). */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = fs.readFileSync(path.join(__dirname, "../painel/static/painel/pwa/install.js"), "utf8");

function target() {
    const listeners = {};
    return {
        hidden: false, attrs: {},
        addEventListener(name, callback) { listeners[name] = callback; },
        setAttribute(name, value) { this.attrs[name] = value; },
        emit(name, event = {}) { return listeners[name]?.(event); },
    };
}
function control(banner) {
    const box = target(), button = target(), help = target(), dismiss = target();
    help.hidden = true;
    const instructions = ["android", "ios", "desktop"].map(platform => ({hidden: false, dataset: {louvorPlatform: platform}}));
    box.hasAttribute = name => banner && name === "data-louvor-install-banner";
    box.querySelector = selector => ({"[data-louvor-install-button]": button, "[data-louvor-install-help]": help, "[data-louvor-install-dismiss]": banner ? dismiss : null})[selector];
    box.querySelectorAll = () => instructions;
    return {box, button, help, dismiss, instructions};
}
function run({agent = "Android", standalone = false, dismissed = false} = {}) {
    const home = control(true), menu = control(false), window = target();
    const displayMode = target(); displayMode.matches = false;
    window.matchMedia = () => displayMode;
    window.isSecureContext = false;
    const sessionStorage = {value: dismissed ? "1" : null, getItem() { return this.value; }, setItem(_, value) { this.value = value; }};
    const document = {currentScript: null, querySelector: () => null, querySelectorAll: () => [menu.box, home.box]};
    vm.runInNewContext(source, {window, document, navigator: {userAgent: agent, standalone}, sessionStorage, console});
    return {home, menu, window, displayMode, sessionStorage};
}
(async () => {
    const android = run();
    assert.equal(android.home.box.hidden, false);
    assert.equal(android.menu.box.hidden, false);
    await android.home.button.emit("click");
    assert.equal(android.home.help.hidden, false);
    assert.equal(android.home.button.attrs["aria-expanded"], "true");
    assert.equal(android.home.instructions[0].hidden, false);
    assert.equal(android.home.instructions[1].hidden, true);
    android.home.dismiss.emit("click");
    assert.equal(android.home.box.hidden, true);
    assert.equal(android.menu.box.hidden, false);
    assert.equal(android.sessionStorage.value, "1");
    assert.equal(run({dismissed: true}).home.box.hidden, true);
    console.log("OK: Android fallback, dismiss, and persistent menu");
    let prompted = 0;
    android.window.emit("beforeinstallprompt", {preventDefault() {}, prompt() { prompted++; }, userChoice: Promise.resolve({outcome: "accepted"})});
    await android.menu.button.emit("click");
    assert.equal(prompted, 1);
    assert.equal(android.menu.box.hidden, true);
    assert.equal(android.home.box.hidden, true);
    console.log("OK: shared native prompt simulation and hide after acceptance");
    const ios = run({agent: "iPhone"});
    await ios.home.button.emit("click");
    assert.equal(ios.home.help.hidden, false);
    assert.equal(ios.home.instructions[1].hidden, false);
    assert.equal(ios.home.instructions[0].hidden, true);
    console.log("OK: iOS-specific manual instructions");
    const installed = run({standalone: true});
    assert.equal(installed.menu.box.hidden, true);
    assert.equal(installed.home.box.hidden, true);
    const dynamic = run();
    dynamic.displayMode.matches = true;
    dynamic.displayMode.emit("change");
    assert.equal(dynamic.home.box.hidden, true);
    assert.equal(dynamic.menu.box.hidden, true);
    console.log("OK: standalone and display-mode changes");
})().catch(error => { console.error(error); process.exitCode = 1; });
