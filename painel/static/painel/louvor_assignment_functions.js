(() => {
    "use strict";
    const form = document.getElementById("louvor-assignment-form");
    const source = document.getElementById("louvor-member-functions");
    if (!form || !source) return;
    const member = form.querySelector('[name="member"]');
    const func = form.querySelector('[name="function"]');
    if (!member || !func) return;
    let functions;
    try { functions = JSON.parse(source.textContent); }
    catch (error) { return; }

    function updateFunctions(preserveSelection) {
        const previous = preserveSelection ? func.value : "";
        const hasMember = member.value !== "" && Object.prototype.hasOwnProperty.call(functions, member.value);
        const choices = hasMember ? functions[member.value] : [];
        func.options.length = 0;
        const placeholder = !hasMember ? "Selecione um integrante primeiro" :
            choices.length ? "Selecione a função" : "Nenhuma função disponível";
        func.add(new Option(placeholder, ""));
        for (const [id, name] of choices) {
            func.add(new Option(name, id));
        }
        func.value = choices.some(([id]) => id === previous) ? previous : "";
        func.disabled = choices.length === 0;
    }
    member.addEventListener("change", () => updateFunctions(false));
    updateFunctions(true);
})();
