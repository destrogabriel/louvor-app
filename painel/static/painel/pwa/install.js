/* Progressive enhancement: no external downloads, no personal data cached. */
(() => {
    "use strict";
    const loader = document.currentScript || document.querySelector("script[data-louvor-worker]");
    const controls = Array.from(document.querySelectorAll("[data-louvor-install]"));
    let promptEvent = null;
    let justInstalled = false;
    const displayMode = window.matchMedia("(display-mode: standalone)");
    const agent = navigator.userAgent || "";
    const platform = /iPhone|iPad|iPod/i.test(agent) || (/Mac/i.test(agent) && navigator.maxTouchPoints > 1)
        ? "ios" : /Android/i.test(agent) ? "android" : "desktop";
    const dismissKey = "louvor-install-dismissed-v1";
    let dismissed = false;
    try { dismissed = sessionStorage.getItem(dismissKey) === "1"; } catch (_) {}

    function syncInstalled() {
        const installed = justInstalled || displayMode.matches || navigator.standalone === true;
        for (const box of controls) {
            box.hidden = installed || (box.hasAttribute("data-louvor-install-banner") && dismissed);
        }
    }
    function toggleHelp(box, visible) {
        const help = box.querySelector("[data-louvor-install-help]");
        const button = box.querySelector("[data-louvor-install-button]");
        if (help) help.hidden = !visible;
        if (button) button.setAttribute("aria-expanded", String(visible));
    }
    if (displayMode.addEventListener) displayMode.addEventListener("change", syncInstalled);
    else if (displayMode.addListener) displayMode.addListener(syncInstalled);
    window.addEventListener("beforeinstallprompt", event => {
        event.preventDefault();
        promptEvent = event;
        for (const box of controls) toggleHelp(box, false);
    });
    window.addEventListener("appinstalled", () => {
        promptEvent = null;
        justInstalled = true;
        syncInstalled();
    });
    for (const box of controls) {
        const button = box.querySelector("[data-louvor-install-button]");
        const help = box.querySelector("[data-louvor-install-help]");
        for (const instruction of box.querySelectorAll("[data-louvor-platform]")) {
            instruction.hidden = instruction.dataset.louvorPlatform !== platform;
        }
        box.querySelector("[data-louvor-install-dismiss]")?.addEventListener("click", () => {
            dismissed = true;
            try { sessionStorage.setItem(dismissKey, "1"); } catch (_) {}
            syncInstalled();
        });
        button?.addEventListener("click", async () => {
            if (!promptEvent) {
                toggleHelp(box, Boolean(help?.hidden));
                return;
            }
            const pending = promptEvent;
            promptEvent = null;
            try {
                await pending.prompt();
                const result = await pending.userChoice;
                if (result.outcome === "accepted") {
                    justInstalled = true;
                    syncInstalled();
                }
            } catch (_) {
                toggleHelp(box, true);
            }
        });
    }
    syncInstalled();
    // Same-origin root worker, registered for logged-in and anonymous pages.
    if (window.isSecureContext && "serviceWorker" in navigator && loader?.dataset.louvorWorker) {
        const url = new URL(loader.dataset.louvorWorker, window.location.href);
        if (url.origin === window.location.origin) {
            const register = () => navigator.serviceWorker.register(url.href, {scope: "/", updateViaCache: "none"})
                .catch(error => console.warn("Louvor APP: service worker não registrado.", error));
            if (document.readyState === "complete") register();
            else window.addEventListener("load", register, {once: true});
        }
    }
})();
