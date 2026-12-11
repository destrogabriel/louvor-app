/* ChordPro-style brackets, local transposition, and opt-in musical tools. */
(function () {
    "use strict";
    const SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
    const FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
    const NOTES = {C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11};
    const mod = n => ((n % 12) + 12) % 12;
    function pitch(note) {
        const match = /^([A-G])([#b♯♭]?)$/.exec(note);
        if (!match) return null;
        return mod(NOTES[match[1]] + (/[#♯]/.test(match[2]) ? 1 : /[b♭]/.test(match[2]) ? -1 : 0));
    }
    function key(value) {
        const match = /^([A-G][#b♯♭]?)(m?)$/.exec(String(value || "").trim());
        return match ? {text: match[0], pitch: pitch(match[1]), minor: match[2], flat: /[b♭]/.test(match[1]) || /^[F]$/.test(match[1])} : null;
    }
    // Explicitly recognize common chord qualities only. Section labels and
    // unknown notation are kept literally, never guessed or interpreted as HTML.
    function chord(value) {
        const match = /^([A-G][#b♯♭]?)((?:maj|min|dim|aug|sus|add|omit|alt|dom|no|m|M|[0-9#b♯♭+°øΔ()\-, ])*)(?:\/([A-G][#b♯♭]?))?$/.exec(value);
        return match ? {root: match[1], suffix: match[2], bass: match[3] || ""} : null;
    }
    function transpose(value, semitones, flats = false) {
        const parsed = chord(value);
        if (!parsed || !semitones) return value;
        const names = flats ? FLAT : SHARP;
        const move = note => names[mod(pitch(note) + semitones)];
        return move(parsed.root) + parsed.suffix + (parsed.bass ? "/" + move(parsed.bass) : "");
    }
    function plan(base, target) {
        const source = key(base), destination = key(target);
        const usable = Boolean(source && destination && source.minor === destination.minor);
        return {source, destination: usable ? destination : source, offset: usable ? mod(destination.pitch - source.pitch) : 0,
            warning: !source ? "Tom da cifra inválido. Transposição indisponível." : target && !usable ? "Tom de execução incompatível ou não reconhecido; exibindo o tom da cifra." : ""};
    }
    function renderParts(text, semitones, flats) {
        return text.split(/(\[[^\[\]\r\n]+\])/g).filter(Boolean).map(part => {
            const value = part.startsWith("[") && part.endsWith("]") ? part.slice(1, -1) : null;
            return value !== null && chord(value) ? {text: transpose(value, semitones, flats), chord: true} : {text: part, chord: false};
        });
    }
    if (typeof module !== "undefined" && module.exports) module.exports = {pitch, key, chord, transpose, plan, renderParts};
    if (typeof document === "undefined") return;
    const stage = document.querySelector("#musician-stage");
    if (!stage) return;
    const activeSong = () => stage.querySelector("[data-stage-song]:not([hidden])");
    const scrollStops = [];
    stage.querySelectorAll("[data-chords]").forEach(section => {
        const output = section.querySelector("[data-chord-text]");
        const original = output.textContent;
        const viewport = section.querySelector("[data-chord-scroll]");
        const controls = section.querySelector("[data-chord-tools]");
        const info = section.querySelector("[data-chord-info]");
        const label = section.querySelector("[data-chord-key-label]");
        const setup = plan(section.dataset.chordKey, section.dataset.performanceKey);
        const buttons = [...section.querySelectorAll("[data-transpose]")];
        const reset = section.querySelector("[data-transpose-reset]");
        const scrolling = section.querySelector("[data-scroll-toggle]");
        const speed = section.querySelector("[data-scroll-speed]");
        let shift = 0, frame = null, last = null, remainder = 0;
        function render() {
            const target = setup.destination;
            const preferFlats = Boolean(target && target.flat);
            const names = preferFlats ? FLAT : SHARP;
            const steps = setup.offset + shift;
            label.textContent = target ? (shift ? names[mod(target.pitch + shift)] + target.minor : target.text) : "Não informado";
            const fragment = document.createDocumentFragment();
            for (const part of renderParts(original, mod(steps), preferFlats)) {
                if (part.chord) {
                    const span = document.createElement("span");
                    span.className = "stage-chord-symbol";
                    span.textContent = part.text;
                    fragment.append(span);
                } else fragment.append(document.createTextNode(part.text));
            }
            output.replaceChildren(fragment);
            info.textContent = [setup.warning, "Ajustes locais; o repertório salvo não é alterado. Somente acordes entre colchetes são transpostos."].filter(Boolean).join(" ");
            buttons.forEach(button => { button.disabled = !setup.source || (Number(button.dataset.transpose) < 0 ? shift <= -12 : shift >= 12); });
            reset.disabled = !setup.source || shift === 0;
        }
        buttons.forEach(button => button.addEventListener("click", () => {
            shift = Math.max(-12, Math.min(12, shift + Number(button.dataset.transpose))); render();
        }));
        reset.addEventListener("click", () => { shift = 0; render(); });
        function stop() {
            if (frame !== null) cancelAnimationFrame(frame);
            frame = null; last = null; remainder = 0;
            scrolling.textContent = "Iniciar rolagem";
            scrolling.setAttribute("aria-pressed", "false");
        }
        function tick(time) {
            if (frame === null) return;
            if (last !== null) {
                remainder += Math.min(100, time - last) * Number(speed.value) / 1000;
                const whole = Math.floor(remainder);
                if (whole) { viewport.scrollTop += whole; remainder -= whole; }
            }
            last = time;
            if (viewport.scrollTop >= viewport.scrollHeight - viewport.clientHeight - 1) { stop(); return; }
            frame = requestAnimationFrame(tick);
        }
        scrolling.addEventListener("click", () => {
            if (frame !== null) { stop(); return; }
            if (viewport.scrollHeight <= viewport.clientHeight + 1) { info.textContent = "A cifra inteira já está visível."; return; }
            if (viewport.scrollTop >= viewport.scrollHeight - viewport.clientHeight - 1) viewport.scrollTop = 0;
            scrolling.textContent = "Pausar rolagem";
            scrolling.setAttribute("aria-pressed", "true");
            frame = requestAnimationFrame(tick);
        });
        scrollStops.push(stop);
        render(); controls.hidden = false;
    });
    const metro = stage.querySelector("[data-metronome]");
    if (!metro) return;
    metro.hidden = false;
    const bpm = metro.querySelector("[data-metro-bpm]");
    const toggle = metro.querySelector("[data-metro-toggle]");
    const beat = metro.querySelector("[data-metro-beat]");
    const info = metro.querySelector("[data-metro-info]");
    const Audio = window.AudioContext || window.webkitAudioContext;
    let context = null, timer = null, output = null, nextBeat = 0, generation = 0, starting = false;
    let flashTimers = new Set();
    const tempo = () => Math.max(1, Math.min(400, Math.round(Number(bpm.value) || 80)));
    const reflect = playing => {
        toggle.textContent = playing ? "Parar" : "Iniciar";
        toggle.setAttribute("aria-pressed", String(playing));
        if (!playing) beat.removeAttribute("data-beat");
    };
    function stopMetro() {
        generation++; starting = false;
        if (timer !== null) clearInterval(timer);
        timer = null;
        for (const id of flashTimers) clearTimeout(id);
        flashTimers.clear();
        if (output) { try { output.disconnect(); } catch (_) {} output = null; }
        reflect(false);
    }
    function flash(delay) {
        const id = setTimeout(() => {
            flashTimers.delete(id);
            if (timer === null) return;
            beat.dataset.beat = "on";
            const end = setTimeout(() => { flashTimers.delete(end); beat.removeAttribute("data-beat"); }, 65);
            flashTimers.add(end);
        }, delay);
        flashTimers.add(id);
    }
    function schedule() {
        if (!context || context.state !== "running" || !output) { stopMetro(); return; }
        const now = context.currentTime;
        if (nextBeat < now - .12) nextBeat = now + .02;
        while (nextBeat < now + .10) {
            const when = Math.max(now, nextBeat);
            const oscillator = context.createOscillator();
            const envelope = context.createGain();
            oscillator.frequency.value = 880;
            envelope.gain.setValueAtTime(.0001, when);
            envelope.gain.exponentialRampToValueAtTime(.18, when + .003);
            envelope.gain.exponentialRampToValueAtTime(.0001, when + .045);
            oscillator.connect(envelope); envelope.connect(output);
            oscillator.onended = () => { oscillator.disconnect(); envelope.disconnect(); };
            oscillator.start(when); oscillator.stop(when + .05);
            flash(Math.max(0, (when - now) * 1000));
            nextBeat += 60 / tempo();
        }
    }
    toggle.addEventListener("click", async () => {
        if (timer !== null || starting) { stopMetro(); return; }
        if (!Audio) { info.textContent = "Metrônomo sonoro indisponível neste navegador."; return; }
        const token = ++generation; starting = true; reflect(true);
        bpm.value = String(tempo());
        try {
            if (!context || context.state === "closed") context = new Audio();
            await context.resume();
            if (token !== generation) return;
            if (context.state !== "running") throw new Error("Audio context unavailable");
            output = context.createGain(); output.connect(context.destination);
            nextBeat = context.currentTime + .03;
            timer = setInterval(schedule, 25);
            starting = false; schedule();
            info.textContent = "Metrônomo local. Ajuste o BPM conforme necessário.";
        } catch (_) {
            if (token === generation) { stopMetro(); info.textContent = "Não foi possível iniciar o áudio neste dispositivo."; }
        }
    });
    bpm.addEventListener("change", () => { bpm.value = String(tempo()); });
    metro.addEventListener("toggle", () => { if (!metro.open) stopMetro(); });
    function loadTempo(song) {
        stopMetro();
        scrollStops.forEach(stop => stop());
        const saved = Number(song?.dataset.songBpm);
        const hasBpm = Number.isInteger(saved) && saved >= 1 && saved <= 400;
        bpm.value = String(hasBpm ? saved : 80);
        info.textContent = hasBpm ? "BPM do cadastro; ajustes são locais." : "Sem BPM cadastrado. Valor inicial de 80 BPM; ajuste antes de tocar.";
    }
    stage.addEventListener("stage-song-change", event => loadTempo(event.detail.song));
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) { stopMetro(); scrollStops.forEach(stop => stop()); }
    });
    window.addEventListener("pagehide", () => { stopMetro(); scrollStops.forEach(stop => stop()); });
    loadTempo(activeSong());
})();
