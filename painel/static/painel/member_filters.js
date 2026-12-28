(() => {
    "use strict";
    const data = document.getElementById("member-role-choices");
    const form = document.querySelector(".louvor-member-search");
    if (!form || !data) return;
    const roles = JSON.parse(data.textContent);
    const team = form.elements.namedItem("team");
    const category = form.elements.namedItem("category");
    const role = form.elements.namedItem("function");
    const allRoles = Object.assign({}, ...Object.values(roles));
    const categories = Array.from(category.options);
    const functions = Array.from(role.options);

    // Rebuild the native selects: mobile pickers may still show hidden options.
    function update(select, options, allowed) {
        const previous = select.value;
        const visible = options.filter(item => !item.value || allowed(item.value));
        select.replaceChildren(...visible);
        select.value = visible.some(item => item.value === previous) ? previous : "";
    }
    function refresh() {
        const choices = team.value ? roles[team.value] || {} : allRoles;
        const types = new Set(Object.values(choices));
        update(category, categories, value => !team.value || types.has(value));
        update(role, functions, id => choices[id] && (!category.value || category.value === choices[id]));
    }
    team.addEventListener("change", refresh);
    category.addEventListener("change", refresh);
    window.addEventListener("pageshow", refresh);
    refresh();
})();
