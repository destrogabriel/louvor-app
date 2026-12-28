/* Use the local date entered in the form, independent of the browser timezone. */
(() => {
    const start = document.getElementById('id_start_at');
    const type = document.getElementById('id_event_type');
    const title = document.getElementById('id_title');
    const communion = document.getElementById('id_is_communion');
    const rehearsal = document.getElementById('id_rehearsal_start_at');
    const button = document.getElementById('suggest-rehearsal');
    if (!start || !type || !title || !rehearsal || !button || rehearsal.disabled) return;
    const slot = rehearsal.dataset.slot;
    const ebdTitle = new RegExp(rehearsal.dataset.ebd, 'i');
    const youthTitle = new RegExp(rehearsal.dataset.youth, 'i');
    const row = rehearsal.closest('p');
    let edited = Boolean(rehearsal.value);
    const date = () => new Date(start.value.slice(0, 16) + ':00Z');
    const calculate = () => {
        const d = date();
        if (!Number.isFinite(d.getTime()) || d.getUTCHours() < 1) return '';
        d.setUTCHours(d.getUTCHours() - 1);
        return d.toISOString().slice(0, 16);
    };
    const update = () => {
        const d = date(), weekday = d.getUTCDay(), hour = d.getUTCHours();
        const sundayEbd = communion?.checked && weekday === 0 && d.getUTCDate() <= 7 && hour < 12;
        const ebd = slot ? slot === 'ebd' : ebdTitle.test(title.value) || sundayEbd;
        const youth = slot ? slot === 'youth' : youthTitle.test(title.value);
        const skip = type.value === 'SERVICE' && (weekday === 5 || slot === 'friday' || ebd);
        row.hidden = skip;
        rehearsal.disabled = skip;
        button.hidden = skip;
        button.disabled = skip || !calculate();
        if (skip || button.dataset.newEvent !== 'yes' || edited) return;
        const automatic = (weekday === 6 && youth) || (weekday === 0 && hour >= 17);
        rehearsal.value = type.value === 'SERVICE' && automatic ? calculate() : '';
    };
    rehearsal.addEventListener('input', () => { edited = true; });
    start.addEventListener('input', update);
    title.addEventListener('input', update);
    type.addEventListener('change', update);
    communion?.addEventListener('change', update);
    button.addEventListener('click', () => { rehearsal.value = calculate(); edited = true; });
    update();
})();
