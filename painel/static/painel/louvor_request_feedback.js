/* Native navigation feedback. Never resubmit or alter form data. */
(() => {
    "use strict";
    const overlay = document.getElementById("louvor-progress");
    const status = overlay && overlay.querySelector('[role="status"]');
    const close = overlay && overlay.querySelector("button");
    let pending = null;
    let slowTimer;
    function reset() {
        if (pending && pending.cancel) pending.cancel();
        clearTimeout(slowTimer);
        if (overlay) {
            overlay.hidden = true;
            status.textContent = "";
            close.hidden = true;
        }
        if (pending && pending.control) {
            pending.control.classList.remove("louvor-request-pending");
            if (pending.previousBusy === null) pending.control.removeAttribute("aria-busy");
            else pending.control.setAttribute("aria-busy", pending.previousBusy);
        }
        pending = null;
    }
    function start(control, write, key, cancel) {
        reset();
        pending = {control, write, key, cancel, previousBusy: control ? control.getAttribute("aria-busy") : null};
        if (overlay) {
            // Mobile browsers can suspend delayed timers once navigation begins.
            // Put the status in the visible viewport during the originating tap.
            const drawer = document.getElementById("louvor-mobile-menu");
            if (drawer && drawer.open) drawer.close();
            overlay.hidden = false;
            status.textContent = write ? "Processando…" : "Carregando…";
            // A stopped navigation or a lost connection must not trap the user.
            // Closing never sends a request or reports a successful write.
            slowTimer = setTimeout(() => {
                status.textContent = write
                    ? "Ainda sem resposta. Confira se a alteração foi salva antes de repetir."
                    : "A página está demorando. Verifique sua conexão.";
                close.hidden = false;
            }, 20000);
        }
        if (control) {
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
    // Give the browser one paint after dismissing the mobile menu. Navigating
    // in the original click can freeze the open dialog over the loading card.
    function navigateAfterPaint(url) {
        const request = pending;
        let frame;
        function cancel() {
            window.cancelAnimationFrame(frame);
            clearTimeout(fallback);
        }
        function go() {
            if (pending !== request || request.cancel !== cancel) return;
            cancel();
            request.cancel = null;
            window.location.assign(url);
        }
        request.cancel = cancel;
        // Background tabs and power saving may suspend animation frames.
        const fallback = setTimeout(go, 120);
        frame = window.requestAnimationFrame(() => {
            frame = window.requestAnimationFrame(go);
        });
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
        if (event.defaultPrevented || event.button > 0 ||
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
        const menuLink = anchor.closest(".sidebar, #louvor-mobile-nav, #louvor-mobile-header");
        start(anchor, false, url.href);
        if (menuLink && overlay && event.cancelable && window.requestAnimationFrame &&
            window.cancelAnimationFrame && !anchor.hasAttribute("referrerpolicy") &&
            !anchor.hasAttribute("rel")) {
            event.preventDefault();
            navigateAfterPaint(url.href);
        }
    });
    // Partial views finish explicitly. An old response cannot clear a newer request.
    window.louvorFeedback = {
        begin(control, key, cancel, write = false) {
            if (blocked(key)) return null;
            start(control, write, key, cancel);
            const request = pending;
            return () => {
                if (pending === request) {
                    request.cancel = null;
                    reset();
                }
            };
        }
    };
    // Back/forward cache can restore the old DOM after a successful submission.
    if (close) close.addEventListener("click", reset);
    window.addEventListener("pagehide", reset);
    window.addEventListener("pageshow", event => {
        if (!event || event.persisted) reset();
    });
})();
