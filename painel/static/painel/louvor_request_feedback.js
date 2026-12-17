/* Native navigation feedback. Never resubmit or alter form data. */
(() => {
    "use strict";
    const notice = document.getElementById("louvor-request-feedback");
    if (!notice) return;
    let pending = null;
    let slowTimer;
    function reset() {
        clearTimeout(slowTimer);
        if (pending && pending.control) {
            pending.control.classList.remove("louvor-request-pending");
            if (pending.previousBusy === null) pending.control.removeAttribute("aria-busy");
            else pending.control.setAttribute("aria-busy", pending.previousBusy);
        }
        pending = null;
        notice.hidden = true;
        notice.textContent = "";
    }
    function start(control, write) {
        pending = {control, previousBusy: control ? control.getAttribute("aria-busy") : null};
        if (control) {
            control.classList.add("louvor-request-pending");
            control.setAttribute("aria-busy", "true");
        }
        notice.hidden = false;
        notice.textContent = write ? "Processando… aguarde." : "Carregando…";
        slowTimer = setTimeout(() => {
            notice.textContent = "Ainda carregando. Aguarde a resposta antes de tentar novamente.";
        }, 8000);
    }
    function sameWindow(target) {
        return !target || target.toLowerCase() === "_self";
    }
    function localAction(raw) {
        try {
            const url = new URL(raw, window.location.href);
            return url.origin === window.location.origin && /^https?:$/.test(url.protocol);
        } catch (_) { return false; }
    }
    document.addEventListener("submit", event => {
        // Native constraint validation and inline confirmations run first.
        if (event.defaultPrevented) return;
        const form = event.target;
        const button = event.submitter;
        if (form.hasAttribute("data-louvor-no-feedback")) return;
        const target = (button && button.getAttribute("formtarget")) || form.getAttribute("target");
        const method = ((button && button.getAttribute("formmethod")) || form.method || "get").toLowerCase();
        const action = (button && button.getAttribute("formaction")) || form.action;
        if (!sameWindow(target) || !["get", "post"].includes(method) || !localAction(action)) return;
        if (pending) {
            event.preventDefault();
            return;
        }
        // aria-busy is visual/semantic only: disabling a submitter here would
        // remove its name/value from Django's POST (e.g. action=apply).
        start(button || form, method === "post");
    });
    document.addEventListener("click", event => {
        if (event.defaultPrevented || event.button !== 0 ||
            event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
        const anchor = event.target.closest && event.target.closest("a[href]");
        if (!anchor || anchor.hasAttribute("download") || anchor.hasAttribute("data-louvor-no-feedback") ||
            !sameWindow(anchor.getAttribute("target"))) return;
        const raw = anchor.getAttribute("href");
        if (!raw || raw.startsWith("#") || !localAction(anchor.href)) return;
        const url = new URL(anchor.href);
        // Same-document fragments do not cause a load; no pending state.
        if (url.hash && url.pathname === location.pathname && url.search === location.search) return;
        if (pending) {
            event.preventDefault();
            return;
        }
        start(anchor, false);
    });
    // Back/forward cache can restore the old DOM after a successful submission.
    window.addEventListener("pageshow", reset);
})();
