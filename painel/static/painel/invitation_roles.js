(() => {
    "use strict";
    const team = document.getElementById("id_team");
    const group = document.getElementById("invite-functions");
    const options = document.getElementById("invite-options");
    const empty = document.getElementById("invite-empty");
    const roles = JSON.parse(document.getElementById("invite-team-roles").textContent);

    function render(preserve) {
        const checked = new Set(preserve
            ? Array.from(options.querySelectorAll("input:checked"), input => input.value)
            : []);
        const choices = roles[team.value] || [];
        group.hidden = !team.value;
        empty.hidden = choices.length !== 0;
        options.replaceChildren();
        for (const [id, name] of choices) {
            const label = document.createElement("label");
            const input = document.createElement("input");
            input.type = "checkbox";
            input.name = "functions";
            input.value = id;
            input.checked = checked.has(id);
            label.append(input, document.createTextNode(name));
            options.append(label);
        }
    }
    team.addEventListener("change", () => render(false));
    render(true);
})();
