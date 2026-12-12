/* Navigation changes the scope without an extra Consultar step. */
(() => {
    const form = document.getElementById('louvor-month-scope');
    if (!form) return;
    form.addEventListener('change', (event) => {
        if (['church', 'month'].includes(event.target.name) && form.checkValidity()) {
            form.requestSubmit();
        }
    });
})();
