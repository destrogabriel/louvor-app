/* Keep the month grid, the focused day and the scroll position in place. */
(() => {
    "use strict";
    const grid = document.querySelector(".calendar-grid");
    const schedule = document.querySelector(".calendar-schedule");
    if (!grid || !schedule || !window.fetch || !window.AbortController || !history.pushState) return;
    const days = Array.from(grid.querySelectorAll("a.calendar-day"));
    const initial = schedule.dataset.day;
    let active = null;

    async function select(day, url, push) {
        if (active) active.abort();
        const request = new AbortController();
        const finish = window.louvorFeedback.begin(day, url, () => request.abort());
        if (!finish) return;
        active = request;
        try {
            const response = await fetch(url, {
                signal: request.signal, cache: "no-store", mode: "same-origin",
                headers: {"X-Louvor-Calendar": "day"}
            });
            if (!response.ok || response.redirected) throw new Error("navigation");
            const html = await response.text();
            if (request.signal.aborted) return;
            const template = document.createElement("template");
            template.innerHTML = html;
            const next = template.content.querySelector(".calendar-schedule");
            if (!next || next.dataset.day !== day.dataset.day) throw new Error("invalid day");
            if (push) history.pushState(null, "", url);
            for (const item of days) {
                item.classList.toggle("is-selected", item === day);
                const label = item.getAttribute("aria-label").replace(/, selecionado$/, "");
                item.setAttribute("aria-label", item === day ? label + ", selecionado" : label);
            }
            // A shorter list must not force the viewport upwards on mobile.
            const top = window.scrollY;
            schedule.style.minHeight = Math.max(0, window.innerHeight - schedule.getBoundingClientRect().top) + "px";
            schedule.dataset.day = next.dataset.day;
            schedule.replaceChildren(...next.childNodes);
            if (window.scrollY !== top) window.scrollTo(0, top);
        } catch (_) {
            // The original URL also works with expired sessions or without JS.
            if (!request.signal.aborted) window.location.assign(url);
        } finally {
            if (active === request) active = null;
            finish();
        }
    }
    grid.addEventListener("click", event => {
        const day = event.target.closest("a.calendar-day");
        if (!day || !window.louvorFeedback || event.defaultPrevented || event.button > 0 ||
            event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        if (!active && day.dataset.day !== schedule.dataset.day) select(day, day.href, true);
    });
    window.addEventListener("popstate", () => {
        const key = new URL(location.href).searchParams.get("dia") || initial;
        const day = days.find(item => item.dataset.day === key);
        if (day && window.louvorFeedback && (key !== schedule.dataset.day || active)) {
            select(day, day.href, false);
        }
    });
})();
