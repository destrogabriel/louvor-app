/* Update the calendar in place. Every link also works without JavaScript. */
(() => {
    "use strict";
    const panel = document.querySelector(".calendar-panel");
    const schedule = document.querySelector(".calendar-schedule");
    if (!panel || !schedule || !window.fetch || !window.AbortController || !history.pushState) return;
    const drafts = document.querySelector("a.agenda-drafts");
    let active = null;

    function updateCalendar(next, month, control) {
        const top = window.scrollY;
        if (month) {
            const focus = control === document.activeElement && control.dataset.calendarNav;
            panel.replaceChildren(...month.childNodes);
            if (focus) {
                const link = panel.querySelector('[data-calendar-nav="' + focus + '"]');
                if (link) link.focus({preventScroll: true});
            }
        } else {
            for (const item of panel.querySelectorAll("a.calendar-day")) {
                const selected = item.dataset.day === next.dataset.day;
                item.classList.toggle("is-selected", selected);
                const label = item.getAttribute("aria-label").replace(/, selecionado$/, "");
                item.setAttribute("aria-label", selected ? label + ", selecionado" : label);
            }
        }
        // A shorter month or event list must not clamp the previous scroll position.
        const scheduleTop = schedule.getBoundingClientRect().top + window.scrollY;
        schedule.style.minHeight = Math.max(0, top + window.innerHeight - scheduleTop) + "px";
        schedule.dataset.day = next.dataset.day;
        schedule.replaceChildren(...next.childNodes);
        if (drafts) {
            const target = new URL(drafts.href);
            target.searchParams.set("mes", next.dataset.day.slice(0, 7));
            target.searchParams.set("dia", next.dataset.day);
            drafts.href = target.href;
        }
        if (window.scrollY !== top) window.scrollTo(0, top);
    }

    async function select(control, url, push) {
        const day = control && control.dataset.day;
        const request = new AbortController();
        const finish = window.louvorFeedback.begin(control, url, () => request.abort());
        if (!finish) return;
        active = request;
        try {
            const response = await fetch(url, {
                signal: request.signal, cache: "no-store", mode: "same-origin",
                headers: {"X-Louvor-Calendar": day ? "day" : "month"}
            });
            if (!response.ok || response.redirected) throw new Error("navigation");
            const html = await response.text();
            if (request.signal.aborted) return;
            const template = document.createElement("template");
            template.innerHTML = html;
            const next = template.content.querySelector(".calendar-schedule");
            const month = template.content.querySelector(".calendar-panel");
            const selected = day || month?.querySelector("a.calendar-day.is-selected")?.dataset.day;
            if (!selected || next?.dataset.day !== selected) throw new Error("invalid calendar");
            if (push && location.href !== url) history.pushState({calendarDay: selected}, "", url);
            updateCalendar(next, month, control);
        } catch (_) {
            if (!request.signal.aborted) {
                if (push) window.location.assign(url);
                else window.location.reload();
            }
        } finally {
            if (active === request) active = null;
            finish();
        }
    }
    panel.addEventListener("click", event => {
        const link = event.target.closest("a.calendar-day, a[data-calendar-nav]");
        if (!link || !window.louvorFeedback || event.defaultPrevented || event.button > 0 ||
            event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        if (!active && link.dataset.day !== schedule.dataset.day) select(link, link.href, true);
    });
    window.addEventListener("popstate", event => {
        if (!window.louvorFeedback) return;
        const key = event.state?.calendarDay || new URL(location.href).searchParams.get("dia");
        if (key === schedule.dataset.day && !active) return;
        const day = Array.from(panel.querySelectorAll("a.calendar-day")).find(item => item.dataset.day === key);
        select(day, location.href, false);
    });
})();
