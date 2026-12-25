const test = require('node:test');
const assert = require('node:assert/strict');
const { locateBitmap, placementRect } = require('./screen_place');

function fill(width, height, value) {
    const bitmap = Buffer.alloc(width * height * 4, value);
    return bitmap;
}

function paint(bitmap, width, x, y, w, h, value) {
    for (let row = y; row < y + h; row += 1) {
        for (let col = x; col < x + w; col += 1) {
            const index = (row * width + col) * 4;
            bitmap[index] = value;
            bitmap[index + 1] = value;
            bitmap[index + 2] = value;
        }
    }
}

test('a moved window is placed on its own display, not at the left edge', () => {
    const screenWidth = 240;
    const screenHeight = 160;
    const screen = fill(screenWidth, screenHeight, 20);
    const window = fill(100, 80, 20);
    for (let row = 0; row < 80; row += 1) {
        const value = Math.floor(row / 2) % 2 === 0 ? 40 : 210;
        for (let col = 40; col < 100; col += 1) {
            const index = (row * 100 + col) * 4;
            window[index] = value;
            window[index + 1] = value;
            window[index + 2] = value;
            const screenIndex = ((row + 30) * screenWidth + (col + 90)) * 4;
            screen[screenIndex] = value;
            screen[screenIndex + 1] = value;
            screen[screenIndex + 2] = value;
        }
    }
    const placed = locateBitmap(window, 100, 80, screen, screenWidth, screenHeight);
    assert.ok(placed);
    assert.ok(Math.abs(placed.x - 90) <= 8);
    assert.notEqual(placed.x, 0);
    assert.ok(Math.abs(placed.y - 30) <= 8);
    assert.ok(placed.scaleY >= 0.9 && placed.scaleY <= 1.4);
    const rect = placementRect(
        placed,
        { width: 100, height: 80 },
        { width: screenWidth, height: screenHeight },
        { x: 1920, y: 0, width: screenWidth, height: screenHeight },
        { x: 1920 + 90, y: 30 },
    );
    assert.ok(Math.abs(rect.dx) < 15);
    const retina = placementRect(
        { x: 54, y: 54, scaleX: 1, scaleY: 1.15, score: 1 },
        { width: 2048, height: 1110 },
        { width: 2048, height: 1332 },
        { x: 0, y: 0, width: 1470, height: 956 },
        { x: 0, y: 159 },
    );
    assert.ok(retina.w > 1400 && retina.h > 800);
    assert.notEqual(retina.dy, 0);
    const anchored = locateBitmap(window, 100, 80, screen, screenWidth, screenHeight, {
        windowW: 100,
        windowH: 80,
        displayW: screenWidth,
        displayH: screenHeight,
        originX: 90,
    });
    assert.ok(anchored);
    assert.ok(Math.abs(anchored.x - 90) <= 8);
    const missed = locateBitmap(window, 100, 80, screen, screenWidth, screenHeight, {
        windowW: 100,
        windowH: 80,
        displayW: screenWidth,
        displayH: screenHeight,
        originX: 0,
    });
    assert.equal(missed, null);
});
