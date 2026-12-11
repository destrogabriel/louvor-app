(() => {
    "use strict";
    const stage = document.querySelector("#musician-stage");
    if (!stage) return;
    const songs = Array.from(stage.querySelectorAll("[data-stage-song]"));
    if (!songs.length) return;
    const links = Array.from(stage.querySelectorAll("[data-stage-select]"));
    const prev = stage.querySelector("[data-stage-prev]");
    const next = stage.querySelector("[data-stage-next]");
    const counter = stage.querySelector("[data-stage-counter]");
    const feedback = stage.querySelector("[data-stage-feedback]");
    let index = 0;
    let fontSize = 18;
    const show = (requested, focus = false) => {
        index = Math.max(0, Math.min(songs.length - 1, requested));
        songs.forEach((song, i) => { song.hidden = i !== index; });
        links.forEach((link, i) => {
            if (i === index) link.setAttribute("aria-current", "true");
            else link.removeAttribute("aria-current");
        });
        prev.disabled = index === 0;
        next.disabled = index === songs.length - 1;
        counter.textContent = `Música ${index + 1} de ${songs.length}`;
        if (focus) songs[index].querySelector("h2").focus();
        stage.dispatchEvent(new CustomEvent("stage-song-change", {detail: {song: songs[index]}}));
    };
    const announce = text => { feedback.hidden = false; feedback.textContent = text; };
    stage.querySelector("[data-stage-tools]").hidden = false;
    stage.querySelector("[data-stage-controls]").hidden = false;
    counter.hidden = false;
    links.forEach((link, i) => link.addEventListener("click", event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault(); show(i, true);
    }));
    prev.addEventListener("click", () => show(index - 1, true));
    next.addEventListener("click", () => show(index + 1, true));
    document.addEventListener("keydown", event => {
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.defaultPrevented || event.target.closest?.("input,textarea,select,[contenteditable=true]")) return;
        if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
            event.preventDefault(); show(index + (event.key === "ArrowRight" ? 1 : -1), true);
        }
    });
    const fontButtons = [...stage.querySelectorAll("[data-font]")];
    fontButtons.forEach(button => button.addEventListener("click", () => {
        fontSize = Math.max(14, Math.min(32, fontSize + Number(button.dataset.font) * 2));
        stage.style.setProperty("--stage-font-size", `${fontSize}px`);
        fontButtons.forEach(control => { control.disabled = control.dataset.font === "-1" ? fontSize === 14 : fontSize === 32; });
        announce(`Tamanho do texto: ${fontSize}px.`);
    }));
    const fullscreen = stage.querySelector("[data-fullscreen]");
    if (document.fullscreenEnabled && document.documentElement.requestFullscreen && document.exitFullscreen) {
        fullscreen.hidden = false;
        fullscreen.addEventListener("click", async () => {
            try {
                if (document.fullscreenElement) await document.exitFullscreen();
                else await document.documentElement.requestFullscreen();
            } catch (_) { announce("Tela cheia indisponível neste navegador."); }
        });
        document.addEventListener("fullscreenchange", () => {
            const active = Boolean(document.fullscreenElement);
            fullscreen.setAttribute("aria-pressed", String(active));
            fullscreen.textContent = active ? "Sair da tela cheia" : "Tela cheia";
        });
    }
    const awake = stage.querySelector("[data-awake]");
    if (navigator.wakeLock && typeof navigator.wakeLock.request === "function") {
        awake.hidden = false;
        let wanted = false;
        let acquiring = false;
        let lock = null;
        const reflect = () => {
            const active = Boolean(lock && !lock.released);
            awake.setAttribute("aria-pressed", String(active));
            awake.textContent = wanted ? "Liberar tela" : "Manter tela ligada";
        };
        const release = async () => {
            const previous = lock;
            lock = null;
            if (previous && !previous.released) { try { await previous.release(); } catch (_) {} }
            reflect();
        };
        const acquire = async () => {
            if (!wanted || document.visibilityState !== "visible" || acquiring || (lock && !lock.released)) return;
            acquiring = true;
            try {
                const obtained = await navigator.wakeLock.request("screen");
                if (!wanted || document.visibilityState !== "visible") { await obtained.release(); return; }
                lock = obtained;
                obtained.addEventListener("release", () => {
                    if (lock === obtained) { lock = null; reflect(); }
                });
                announce("Tela ligada enquanto este modo estiver visível e o navegador permitir.");
            } catch (_) { wanted = false; announce("Não foi possível manter a tela ligada neste dispositivo."); }
            finally { acquiring = false; reflect(); }
        };
        awake.addEventListener("click", () => {
            wanted = !wanted;
            if (wanted) acquire();
            else { release(); announce("Bloqueio de tela liberado."); }
            reflect();
        });
        document.addEventListener("visibilitychange", () => {
            if (document.visibilityState === "visible") acquire();
            else release();
        });
        window.addEventListener("pagehide", () => { wanted = false; release(); });
    }
    const initial = songs.findIndex(song => `#${song.id}` === location.hash);
    show(initial < 0 ? 0 : initial);
})();
