(() => {
    "use strict";
    const root = document.documentElement;
    const key = "louvor-app-theme";
    const valid = value => ["light", "dark", "auto"].includes(value);
    const media = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
    let preference = "dark";
    try {
        const saved = window.localStorage.getItem(key);
        if (valid(saved)) preference = saved;
    } catch (_) { /* The app still works if browser storage is blocked. */ }

    function applyTheme() {
        const actual = preference === "auto" ? (media && media.matches ? "dark" : "light") : preference;
        root.dataset.louvorTheme = actual;
        root.dataset.louvorThemePreference = preference;
        document.querySelectorAll("[data-louvor-theme-select]").forEach(select => {
            select.value = preference;
        });
    }
    // Runs in the head, before rendering the page.
    applyTheme();
    function init() {
        document.querySelectorAll("[data-louvor-theme-control]").forEach(control => {
            const select = control.querySelector("[data-louvor-theme-select]");
            if (!select) return;
            select.value = preference;
            select.addEventListener("change", () => {
                if (!valid(select.value)) return;
                preference = select.value;
                try { window.localStorage.setItem(key, preference); } catch (_) {}
                applyTheme();
            });
            control.hidden = false;
        });
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, {once: true});
    else init();
    const onSystemChange = () => { if (preference === "auto") applyTheme(); };
    if (media) {
        if (typeof media.addEventListener === "function") media.addEventListener("change", onSystemChange);
        else if (typeof media.addListener === "function") media.addListener(onSystemChange);
    }
    window.addEventListener("storage", event => {
        if (event.key !== key && event.key !== null) return;
        preference = valid(event.newValue) ? event.newValue : "dark";
        applyTheme();
    });
})();
