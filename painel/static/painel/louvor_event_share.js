(() => {
    const button = document.getElementById('louvor-share-copy');
    const message = document.getElementById('louvor-share-message');
    const feedback = document.getElementById('louvor-share-feedback');
    if (!button || !message || !feedback) return;
    button.hidden = false;
    button.addEventListener('click', async () => {
        try {
            if (!navigator.clipboard || !navigator.clipboard.writeText) throw new Error('clipboard unavailable');
            await navigator.clipboard.writeText(message.value);
            feedback.textContent = 'Mensagem copiada!';
        } catch (error) {
            message.focus();
            message.select();
            message.setSelectionRange(0, message.value.length);
            feedback.textContent = 'Texto selecionado. Use a opção de copiar do seu aparelho.';
        }
    });
})();
