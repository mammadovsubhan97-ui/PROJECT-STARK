const deny = document.getElementById('deny');
const allow = document.getElementById('allow');
const title = document.getElementById('title');
const canvas = document.getElementById('frame');

function cancel() {
    window.preview.choose(false);
}

deny.addEventListener('click', cancel);
allow.addEventListener('click', () => {
    if (!allow.disabled) {
        window.preview.choose(true);
    }
});
window.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
        cancel();
    }
});

function fail(reason) {
    title.textContent = 'The preview could not be shown. Nothing will be clicked.';
    allow.disabled = true;
    window.preview.failed(reason || 'preview');
}

async function show() {
    let data;
    try {
        data = await window.preview.payload();
    } catch (err) {
        fail('payload');
        return;
    }
    if (!data || typeof data.image !== 'string' || !data.image.startsWith('data:image/jpeg')) {
        fail('image');
        return;
    }
    title.textContent = data.message || 'Check the target';
    const image = new Image();
    image.onload = () => {
        if (!image.width || !image.height) {
            fail('decode');
            return;
        }
        canvas.width = image.width;
        canvas.height = image.height;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(image, 0, 0);
        const x = (Number(data.x) / 1000) * image.width;
        const y = (Number(data.y) / 1000) * image.height;
        const w = (Number(data.w) / 1000) * image.width;
        const h = (Number(data.h) / 1000) * image.height;
        if (!(w > 0) || !(h > 0)) {
            fail('box');
            return;
        }
        ctx.strokeStyle = '#ff4d4d';
        ctx.lineWidth = Math.max(2, Math.round(image.width / 320));
        ctx.strokeRect(x, y, w, h);
        ctx.fillStyle = '#ff4d4d';
        ctx.font = '16px sans-serif';
        ctx.fillText(`x=${data.x} y=${data.y} w=${data.w} h=${data.h}`, 8, 22);
        window.preview.rendered();
        allow.disabled = false;
    };
    image.onerror = () => fail('decode');
    image.src = data.image;
}

show();
