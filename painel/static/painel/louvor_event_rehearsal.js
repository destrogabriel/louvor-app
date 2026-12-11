/* Suggest a one-hour rehearsal without making it mandatory. */
(() => {
    const start = document.getElementById('id_start_at');
    const type = document.getElementById('id_event_type');
    const rehearsal = document.getElementById('id_rehearsal_start_at');
    const button = document.getElementById('suggest-rehearsal');
    if (!start || !type || !rehearsal || !button || rehearsal.disabled) return;
    let edited = Boolean(rehearsal.value);
    const calculate = () => {
        if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(start.value)) return '';
        const d = new Date(start.value.slice(0,16) + ':00Z');
        if (!Number.isFinite(d.getTime()) || d.getUTCHours() < 1) return '';
        d.setUTCHours(d.getUTCHours() - 1);
        return d.toISOString().slice(0,16);
    };
    const update = () => {
        button.disabled = !calculate();
        if (button.dataset.newEvent !== 'yes' || edited) return;
        const d = new Date(start.value.slice(0,16) + ':00Z');
        if (type.value === 'SPECIAL' || (type.value === 'SERVICE' && d.getUTCDay() === 0)) rehearsal.value = calculate();
        else rehearsal.value = '';
    };
    rehearsal.addEventListener('input', () => { edited = true; });
    start.addEventListener('input', update);
    type.addEventListener('change', update);
    button.addEventListener('click', () => { rehearsal.value = calculate(); edited = true; });
    update();
})();
