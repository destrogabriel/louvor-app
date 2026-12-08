document.addEventListener("DOMContentLoaded", () => {
    const field = document.getElementById("share-url");
    const button = document.getElementById("copy-invite");
    const status = document.getElementById("copy-invite-status");
    if (!field || !button || !status) return;

    button.addEventListener("click", async () => {
        try {
            if (!navigator.clipboard) throw new Error("Clipboard unavailable");
            await navigator.clipboard.writeText(field.value);
            status.textContent = "Link copiado!";
        } catch {
            field.focus();
            field.select();
            status.textContent = "Link selecionado. Copie usando Ctrl+C ou o menu do celular.";
        }
    });
});
