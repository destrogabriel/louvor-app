(() => {
    const sprite = document.currentScript?.dataset.sprite;
    if (!sprite) return;
    const ns = "http://www.w3.org/2000/svg";
    const routes = {
        "/": ["home", "violet"], "/dashboard/": ["home", "violet"],
        "/agenda/": ["calendar", "blue"], "/agenda/calendario/": ["calendar", "blue"], "/minhas-escalas/": ["check", "green"],
        "/minha-disponibilidade/": ["availability", "amber"],
        "/gestao/substituicoes/": ["check", "violet"], "/notificacoes/": ["bell", "pink"], "/mural/": ["mail", "amber"], "/musicas/": ["music", "violet"],
        "/equipes/": ["users", "cyan"], "/integrantes/": ["users", "green"],
        "/ministerio/integrantes/": ["users", "green"],
        "/igrejas/": ["church", "blue"], "/funcoes/": ["function", "amber"],
        "/convites/": ["mail", "pink"], "/minha-conta/": ["user", "cyan"],
    };
    document.querySelectorAll("[data-louvor-nav]").forEach(nav => {
        const unread = Number(nav.dataset.unread || 0);
        nav.querySelectorAll("a[href]").forEach(link => {
            const url = new URL(link.href, location.href);
            if (url.origin !== location.origin) return;
            const config = routes[url.pathname];
            if (!config || link.querySelector(".louvor-nav-icon")) return;
            const [icon, color] = config;
            const svg = document.createElementNS(ns, "svg");
            svg.setAttribute("class", `louvor-nav-icon louvor-icon-${color}`);
            svg.setAttribute("aria-hidden", "true");
            svg.setAttribute("focusable", "false");
            svg.setAttribute("viewBox", "0 0 24 24");
            const use = document.createElementNS(ns, "use");
            use.setAttribute("href", `${sprite}#${icon}`);
            svg.append(use);
            link.prepend(svg);
            link.classList.add("louvor-nav-link");
            if (link.classList.contains("active")) link.setAttribute("aria-current", "page");
            if (icon === "bell" && unread > 0) {
                const count = document.createElement("span");
                count.className = "louvor-unread";
                count.textContent = unread > 99 ? "99+" : String(unread);
                count.setAttribute("aria-label", `${unread} notificações não lidas`);
                link.append(count);
            }
        });
    });
})();
