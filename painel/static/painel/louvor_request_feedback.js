/* Native navigation feedback. Never resubmit or alter form data. */
(() => {
    "use strict";
    let pending = null;
    function reset() {
        if (pending && pending.write && pending.control) {
            pending.control.classList.remove("louvor-request-pending");
            if (pending.previousBusy === null) pending.control.removeAttribute("aria-busy");
            else pending.control.setAttribute("aria-busy", pending.previousBusy);
        }
        pending = null;
    }
    function start(control, write, key) {
        reset();
        pending = {control, write, key, previousBusy: control ? control.getAttribute("aria-busy") : null};
        // Ordinary navigation is silent. Only writing actions have local feedback.
        if (write && control) {
            control.classList.add("louvor-request-pending");
            control.setAttribute("aria-busy", "true");
        }
    }
    function blocked(key) {
        return pending && (pending.write || pending.key === key);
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
        if (blocked(form)) {
            event.preventDefault();
            return;
        }
        // aria-busy is visual/semantic only: disabling a submitter here would
        // remove its name/value from Django's POST (e.g. action=apply).
        start(button || form, method === "post", form);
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
        if (blocked(url.href)) {
            event.preventDefault();
            return;
        }
        start(anchor, false, url.href);
    });
    // Back/forward cache can restore the old DOM after a successful submission.
    window.addEventListener("pageshow", reset);
})();
