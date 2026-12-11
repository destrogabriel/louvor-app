/* Explicit lookup and review; never automatically save a song. */
(function () {
    "use strict";
    function selectedUpdates(metadata, fields, choices) {
        const updates = {};
        if (choices.title && metadata.title && fields.title !== metadata.title) updates.title = metadata.title;
        if (choices.channel && metadata.channel && fields.artist !== metadata.channel) updates.artist = metadata.channel;
        return updates;
    }
    if (typeof module !== "undefined" && module.exports) module.exports = {selectedUpdates};
    if (typeof document === "undefined") return;
    const panel = document.querySelector("[data-youtube-import]");
    if (!panel || typeof fetch !== "function") return;
    const form = panel.closest("form");
    const url = form.querySelector("#id_youtube_url");
    const title = form.querySelector("#id_title");
    const artist = form.querySelector("#id_artist");
    const csrf = form.querySelector("[name=csrfmiddlewaretoken]");
    if (!url || !title || !artist || !csrf) return;
    const fetchButton = panel.querySelector("[data-youtube-fetch]");
    const message = panel.querySelector("[data-youtube-message]");
    const preview = panel.querySelector("[data-youtube-preview]");
    const useTitle = panel.querySelector("[data-youtube-use-title]");
    const useChannel = panel.querySelector("[data-youtube-use-channel]");
    const apply = panel.querySelector("[data-youtube-apply]");
    let result = null, source = "", busy = false, revision = 0;
    const showMessage = text => { message.textContent = text; message.hidden = !text; };
    function syncButtons() {
        fetchButton.disabled = busy || !url.value.trim();
        apply.disabled = !result || (!useTitle.checked && !useChannel.checked);
    }
    function clearPreview() {
        revision++;
        result = null;
        preview.hidden = true;
        showMessage("");
        syncButtons();
    }
    url.addEventListener("input", clearPreview);
    useTitle.addEventListener("change", syncButtons);
    useChannel.addEventListener("change", syncButtons);
    fetchButton.hidden = false;
    syncButtons();
    fetchButton.addEventListener("click", async () => {
        if (busy || !url.value.trim()) return;
        clearPreview();
        const attempt = revision;
        const requested = url.value.trim();
        busy = true;
        syncButtons();
        showMessage("Consultando o YouTube…");
        const controller = typeof AbortController === "function" ? new AbortController() : null;
        const timer = controller ? setTimeout(() => controller.abort(), 12000) : null;
        try {
            const response = await fetch(panel.dataset.endpoint, {
                method: "POST", credentials: "same-origin", cache: "no-store",
                headers: {"X-CSRFToken": csrf.value, "Accept": "application/json"},
                body: new URLSearchParams({url: requested}),
                ...(controller ? {signal: controller.signal} : {}),
            });
            if (attempt !== revision || requested !== url.value.trim()) return;
            const data = await response.json();
            if (attempt !== revision || requested !== url.value.trim()) return;
            if (!response.ok || typeof data.title !== "string" || !data.title) {
                showMessage(typeof data.error === "string" ? data.error : "Não foi possível consultar o vídeo. Preencha os campos manualmente.");
                return;
            }
            result = data;
            source = requested;
            panel.querySelector("[data-youtube-title]").textContent = data.title;
            panel.querySelector("[data-youtube-channel]").textContent = data.channel || "Não informado";
            useTitle.checked = !title.value.trim();
            useChannel.checked = false;
            useChannel.disabled = !data.channel;
            preview.hidden = false;
            showMessage("Dados encontrados. Selecione o que deseja importar.");
        } catch (_) {
            if (attempt === revision) showMessage("Não foi possível consultar o vídeo. Verifique a conexão e tente novamente ou preencha manualmente.");
        } finally {
            if (timer !== null) clearTimeout(timer);
            busy = false;
            syncButtons();
        }
    });
    apply.addEventListener("click", () => {
        if (!result || source !== url.value.trim()) { clearPreview(); return; }
        const updates = selectedUpdates(result, {title: title.value, artist: artist.value}, {title: useTitle.checked, channel: useChannel.checked && !useChannel.disabled});
        const replacing = Object.entries(updates).some(([key, value]) => {
            const field = key === "title" ? title : artist;
            return field.value.trim() && field.value !== value;
        });
        if (replacing && !window.confirm("Substituir os campos selecionados que já possuem informações?")) return;
        for (const [key, value] of Object.entries(updates)) {
            const field = key === "title" ? title : artist;
            field.value = value;
            field.dispatchEvent(new Event("input", {bubbles: true}));
        }
        showMessage("Dados aplicados ao formulário. Revise e salve a música quando estiver pronto.");
        preview.hidden = true;
        result = null;
        syncButtons();
    });
})();
