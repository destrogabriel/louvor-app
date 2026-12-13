/* Progressive enhancement: no external downloads, no personal data cached. */
(() => {
    "use strict";
    const loader = document.currentScript || document.querySelector("script[data-louvor-worker]");
    const controls = Array.from(document.querySelectorAll("[data-louvor-install]"));
    const notificationHint = document.querySelector("[data-louvor-installed-notification]");
    let promptEvent = null;
    let justInstalled = false;
    const displayMode = window.matchMedia("(display-mode: standalone)");
    const agent = navigator.userAgent || "";
    const platform = /iPhone|iPad|iPod/i.test(agent) || (/Mac/i.test(agent) && navigator.maxTouchPoints > 1)
        ? "ios" : /Android/i.test(agent) ? "android" : "desktop";
    const dismissKey = "louvor-install-dismissed-v2";
    const notificationDismissKey = "louvor-installed-notification-dismissed-v1";
    let dismissed = false;
    let notificationDismissed = false;
    try {
        dismissed = sessionStorage.getItem(dismissKey) === "1";
        notificationDismissed = sessionStorage.getItem(notificationDismissKey) === "1";
    } catch (_) {}

    function syncInstalled() {
        const standalone = displayMode.matches || navigator.standalone === true;
        const installed = justInstalled || standalone;
        for (const box of controls) {
            box.hidden = installed || (box.hasAttribute("data-louvor-install-banner") && dismissed);
        }
        if (notificationHint) {
            const canOfferPush = window.isSecureContext && "Notification" in window
                && "serviceWorker" in navigator && "PushManager" in window;
            notificationHint.hidden = !standalone || !canOfferPush || notificationDismissed
                || window.Notification.permission !== "default";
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
    window.addEventListener("pageshow", syncInstalled);
    window.addEventListener("focus", syncInstalled);
    notificationHint?.querySelector("[data-louvor-notification-dismiss]")?.addEventListener("click", () => {
        notificationDismissed = true;
        try { sessionStorage.setItem(notificationDismissKey, "1"); } catch (_) {}
        syncInstalled();
    });
    window.addEventListener("beforeinstallprompt", event => {
        event.preventDefault();
        if (platform === "ios") return;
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
        const iosLabel = button?.querySelector("[data-louvor-install-label]");
        if (platform === "ios") {
            if (iosLabel) iosLabel.textContent = "Como instalar no iPhone ou iPad";
            // iOS does not expose the Chromium installation prompt. Show the
            // actual manual steps immediately on the dashboard, not only on tap.
            if (box.hasAttribute("data-louvor-install-banner")) {
                box.setAttribute("data-louvor-install-ios", "");
                toggleHelp(box, true);
            }
        }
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
