(() => {
    "use strict";
    const sidebar = document.querySelector(".app-shell > .sidebar");
    const drawer = document.getElementById("louvor-mobile-menu");
    const header = document.getElementById("louvor-mobile-header");
    const nav = document.getElementById("louvor-mobile-nav");
    const more = document.getElementById("louvor-mobile-more");
    const close = document.getElementById("louvor-mobile-close");
    if (!sidebar || !drawer || !header || !nav || !more || !close ||
        typeof drawer.showModal !== "function" || typeof window.matchMedia !== "function") return;

    const root = document.documentElement;
    const breakpoint = window.matchMedia("(max-width: 767px)");
    const anchor = document.createComment("Louvor desktop sidebar");
    sidebar.before(anchor);

    function syncLayout() {
        if (breakpoint.matches) {
            drawer.appendChild(sidebar);
            root.classList.add("louvor-mobile-ready");
            header.hidden = false;
            nav.hidden = false;
        } else {
            if (drawer.open) drawer.close();
            anchor.after(sidebar);
            root.classList.remove("louvor-mobile-ready", "louvor-mobile-menu-open");
            header.hidden = true;
            nav.hidden = true;
            more.setAttribute("aria-expanded", "false");
        }
    }

    more.addEventListener("click", () => {
        if (!breakpoint.matches || drawer.open) return;
        drawer.showModal();
        root.classList.add("louvor-mobile-menu-open");
        more.setAttribute("aria-expanded", "true");
        close.focus();
    });
    close.addEventListener("click", () => drawer.close());
    drawer.addEventListener("close", () => {
        root.classList.remove("louvor-mobile-menu-open");
        more.setAttribute("aria-expanded", "false");
        if (breakpoint.matches) more.focus();
    });
    drawer.addEventListener("click", event => {
        if (event.target !== drawer) return;
        const rect = drawer.getBoundingClientRect();
        if (event.clientX < rect.left || event.clientX > rect.right ||
            event.clientY < rect.top || event.clientY > rect.bottom) drawer.close();
    });
    if (typeof breakpoint.addEventListener === "function") breakpoint.addEventListener("change", syncLayout);
    else if (typeof breakpoint.addListener === "function") breakpoint.addListener(syncLayout);
    syncLayout();
})();
