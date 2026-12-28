(() => {
    "use strict";
    const form = document.getElementById("availability-form");
    const start = form.elements.start_date;
    const end = form.elements.end_date;
    const week = document.getElementById("av-week");
    const help = document.getElementById("av-shift-help");
    const hints = {
        MORNING: "Até 12h. Você continua disponível à noite.",
        NIGHT: "A partir das 18h. Você continua disponível de manhã."
    };
    function update(event) {
        const mode = form.elements.mode.value;
        const single = mode === "single";
        document.getElementById("av-start-label").textContent = single ? "Data" : "Data inicial";
        document.getElementById("av-end").hidden = single;
        end.disabled = single;
        end.required = !single;
        end.min = start.value || start.min;
        if (event && (event.target === start || event.target.name === "mode") && end.value < start.value) {
            end.value = start.value;
        }
        week.disabled = week.hidden = mode !== "weekly";
        help.textContent = hints[form.elements.shift.value] || "";
        help.hidden = !help.textContent;
    }
    form.addEventListener("change", update);
    window.addEventListener("pageshow", () => update());
    update();
})();
