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
        addEventListener(name, callback) { (listeners[name] ||= []).push(callback); },
        setAttribute(name, value) { this.attrs[name] = value; },
        async emit(name, event = {}) { for (const callback of listeners[name] || []) await callback(event); },
    };
}
function control(banner) {
    const box = target(), button = target(), help = target(), dismiss = target();
    const label = {textContent: "Instalar aplicativo"};
    help.hidden = true;
    const instructions = ["android", "ios", "desktop"].map(platform => ({hidden: false, dataset: {louvorPlatform: platform}}));
    box.hasAttribute = name => banner && name === "data-louvor-install-banner";
    button.querySelector = selector => selector === "[data-louvor-install-label]" ? label : null;
    box.querySelector = selector => ({"[data-louvor-install-button]": button, "[data-louvor-install-help]": help, "[data-louvor-install-dismiss]": banner ? dismiss : null})[selector];
    box.querySelectorAll = () => instructions;
    return {box, button, help, dismiss, instructions, label};
}
function run({agent = "Android", standalone = false, display = false, touch = 0,
              push = false, permission = "default", stored = {}, hintPresent = true,
              storageBlocked = false, controlsPresent = true} = {}) {
    const home = control(true), menu = control(false), window = target();
    const hint = target(), hintDismiss = target();
    hint.hidden = true;
    hint.querySelector = selector => selector === "[data-louvor-notification-dismiss]" ? hintDismiss : null;
    const displayMode = target(); displayMode.matches = display;
    window.matchMedia = () => displayMode;
    window.isSecureContext = push;
    const navigator = {userAgent: agent, standalone, maxTouchPoints: touch};
    if (push) {
        window.Notification = {permission, requestPermission() { throw Error("Unexpected permission prompt"); }};
        window.PushManager = {};
        navigator.serviceWorker = {};
    }
    const values = {...stored};
    const sessionStorage = {
        getItem(key) { if (storageBlocked) throw Error("Storage blocked"); return values[key] || null; },
        setItem(key, value) { if (storageBlocked) throw Error("Storage blocked"); values[key] = value; },
    };
    const document = {currentScript: null, querySelector: selector => selector === "[data-louvor-installed-notification]" && hintPresent ? hint : null,
        querySelectorAll: () => controlsPresent ? [menu.box, home.box] : []};
    vm.runInNewContext(source, {window, document, navigator, sessionStorage, console});
    return {home, menu, window, displayMode, values, hint, hintDismiss};
}
(async () => {
    const android = run();
    assert.equal(android.home.box.hidden, false);
    assert.equal(android.menu.box.hidden, false);
    assert.equal(android.home.help.hidden, true);
    await android.home.button.emit("click");
    assert.equal(android.home.help.hidden, false);
    assert.equal(android.home.button.attrs["aria-expanded"], "true");
    assert.equal(android.home.instructions[0].hidden, false);
    assert.equal(android.home.instructions[1].hidden, true);
    await android.home.dismiss.emit("click");
    assert.equal(android.home.box.hidden, true);
    assert.equal(android.menu.box.hidden, false);
    assert.equal(android.values["louvor-install-dismissed-v2"], "1");
    assert.equal(run({stored: android.values}).home.box.hidden, true);
    console.log("OK: Android fallback, dismiss, and persistent menu");
    let prompted = 0;
    await android.window.emit("beforeinstallprompt", {preventDefault() {}, prompt() { prompted++; }, userChoice: Promise.resolve({outcome: "accepted"})});
    await android.menu.button.emit("click");
    assert.equal(prompted, 1);
    assert.equal(android.menu.box.hidden, true);
    assert.equal(android.home.box.hidden, true);
    console.log("OK: shared native prompt and hide after acceptance");
    const cancelled = run();
    await cancelled.window.emit("beforeinstallprompt", {preventDefault() {}, prompt() {}, userChoice: Promise.resolve({outcome: "dismissed"})});
    await cancelled.home.button.emit("click");
    assert.equal(cancelled.home.box.hidden, false);
    await cancelled.home.button.emit("click");
    assert.equal(cancelled.home.help.hidden, false);
    console.log("OK: dismissed Android native prompt can fall back to help");
    for (const [agent, touch] of [["iPhone", 5], ["iPad", 5], ["Macintosh", 5]]) {
        const ios = run({agent, touch});
        assert.equal(ios.home.help.hidden, false);
        assert.equal(ios.home.button.attrs["aria-expanded"], "true");
        assert.equal(ios.home.instructions[1].hidden, false);
        assert.equal(ios.home.instructions[0].hidden, true);
        assert.match(ios.home.label.textContent, /iPhone/);
        assert.equal(ios.menu.help.hidden, true);
        await ios.home.button.emit("click");
        assert.equal(ios.home.help.hidden, true);
        await ios.menu.button.emit("click");
        assert.equal(ios.menu.help.hidden, false);
        await ios.home.dismiss.emit("click");
        assert.equal(ios.home.box.hidden, true);
        assert.equal(ios.menu.box.hidden, false);
    }
    console.log("OK: immediate Apple instructions, iPad desktop UA, and menu recovery");
    const ios = run({agent: "iPhone"});
    await ios.window.emit("beforeinstallprompt", {preventDefault() {}, prompt() { throw Error("Unexpected iOS prompt"); }});
    assert.equal(ios.home.help.hidden, false);
    console.log("OK: iOS does not offer a native installation prompt");
    const desktop = run({agent: "Macintosh", touch: 0});
    assert.equal(desktop.home.help.hidden, true);
    assert.equal(desktop.home.instructions[2].hidden, false);
    console.log("OK: desktop does not show iOS guide");
    for (const options of [{standalone: true}, {display: true}]) {
        const installed = run({agent: "iPhone", ...options, push: true});
        assert.equal(installed.menu.box.hidden, true);
        assert.equal(installed.home.box.hidden, true);
        assert.equal(installed.hint.hidden, false);
        await installed.hintDismiss.emit("click");
        assert.equal(installed.hint.hidden, true);
        assert.equal(run({agent: "iPhone", ...options, push: true, stored: installed.values}).hint.hidden, true);
    }
    console.log("OK: installed mode hides install controls and allows dismissal of notification guidance");
    for (const permission of ["denied", "granted"]) {
        assert.equal(run({standalone: true, push: true, permission}).hint.hidden, true);
    }
    assert.equal(run({standalone: true, push: false}).hint.hidden, true);
    assert.equal(run({standalone: false, push: true}).hint.hidden, true);
    const noHint = run({standalone: true, push: true, hintPresent: false});
    assert.equal(noHint.home.box.hidden, true);
    console.log("OK: no notification hint without supported, installed, unconfigured permission");
    const dynamic = run({push: true});
    dynamic.displayMode.matches = true;
    await dynamic.displayMode.emit("change");
    assert.equal(dynamic.home.box.hidden, true);
    assert.equal(dynamic.menu.box.hidden, true);
    assert.equal(dynamic.hint.hidden, false);
    dynamic.window.Notification.permission = "granted";
    await dynamic.window.emit("focus");
    assert.equal(dynamic.hint.hidden, true);
    console.log("OK: standalone transition and refreshed permission state");
    const blocked = run({agent: "iPhone", storageBlocked: true});
    await blocked.home.dismiss.emit("click");
    assert.equal(blocked.home.box.hidden, true);
    run({controlsPresent: false, hintPresent: false});
    console.log("OK: blocked storage and pages without installation controls");
})().catch(error => { console.error(error); process.exitCode = 1; });
