(() => {
    "use strict";
    const loader = document.currentScript || document.querySelector("script[data-louvor-worker]");
    const box = document.querySelector("[data-louvor-install]");
    const button = box?.querySelector("[data-louvor-install-button]");
    const help = box?.querySelector("[data-louvor-install-help]");
    let promptEvent = null;
    const displayMode = window.matchMedia("(display-mode: standalone)");
    function syncInstalled() {
        if (box) box.hidden = displayMode.matches || navigator.standalone === true;
    }
    syncInstalled();
    if (displayMode.addEventListener) displayMode.addEventListener("change", syncInstalled);
    if (button) {
        window.addEventListener("beforeinstallprompt", event => {
            event.preventDefault();
            promptEvent = event;
            if (help) help.hidden = true;
        });
        window.addEventListener("appinstalled", () => {
            promptEvent = null;
            box.hidden = true;
        });
        button.addEventListener("click", async () => {
            if (!promptEvent) {
                if (help) help.hidden = !help.hidden;
                button.setAttribute("aria-expanded", String(help && !help.hidden));
                return;
            }
            const pending = promptEvent;
            promptEvent = null;
            try {
                await pending.prompt();
                const result = await pending.userChoice;
                if (result.outcome === "accepted") box.hidden = true;
            } catch (_) {
                if (help) help.hidden = false;
                button.setAttribute("aria-expanded", "true");
            }
        });
    }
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
