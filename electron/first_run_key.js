const form = document.getElementById('setup-form');
const input = document.getElementById('gemini-key');
const error = document.getElementById('error');
const cancel = document.getElementById('cancel');

form.addEventListener('submit', async (event) => {
    event.preventDefault();
    error.textContent = '';
    const key = String(input.value || '').trim();
    if (!key) {
        error.textContent = 'Enter a Gemini API key to continue.';
        return;
    }
    const result = await window.jarvisFirstRun.submit(key);
    if (!result || !result.ok) {
        error.textContent = (result && result.error) || 'The key could not be saved.';
    }
});

cancel.addEventListener('click', () => {
    window.jarvisFirstRun.cancel();
});
