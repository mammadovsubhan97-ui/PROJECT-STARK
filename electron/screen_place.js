function channelAt(bitmap, width, x, y) {
    const index = (y * width + x) * 4;
    return bitmap[index] + bitmap[index + 1] + bitmap[index + 2];
}

function strip(bitmap, width, height, x0, x1) {
    const samples = [];
    const step = 3;
    for (let y = 0; y < height; y += step) {
        let sum = 0;
        let count = 0;
        for (let x = x0; x < x1; x += step) {
            sum += channelAt(bitmap, width, x, y);
            count += 3;
        }
        samples.push(count ? sum / count : 0);
    }
    return samples;
}

function alignStrip(source, target) {
    let best = null;
    for (let step = 90; step <= 140; step += 1) {
        const scale = step / 100;
        const mapped = Math.round(source.length * scale);
        if (mapped < 20 || mapped >= target.length) {
            continue;
        }
        const stretched = new Array(mapped);
        for (let index = 0; index < mapped; index += 1) {
            const position = index / scale;
            const lower = Math.floor(position);
            const upper = Math.min(source.length - 1, lower + 1);
            const mix = position - lower;
            stretched[index] = source[lower] * (1 - mix) + source[upper] * mix;
        }
        for (let offset = 0; offset <= target.length - mapped; offset += 1) {
            let diff = 0;
            for (let index = 0; index < mapped; index += 2) {
                diff += Math.abs(target[offset + index] - stretched[index]);
            }
            diff /= mapped / 2;
            if (!best || diff < best.diff) {
                best = { diff, scale, offset };
            }
        }
    }
    return best;
}

function locateBitmap(windowBitmap, windowWidth, windowHeight, screenBitmap, screenWidth, screenHeight, metrics) {
    if (windowWidth < 52 || windowHeight < 40 || screenWidth < 40 || screenHeight < 40) {
        return null;
    }
    const frame = metrics || {
        windowW: windowWidth,
        windowH: windowHeight,
        displayW: screenWidth,
        displayH: screenHeight,
    };
    if (frame.windowW < 1 || frame.displayW < 1) {
        return null;
    }
    const local0 = 40;
    const local1 = Math.min(windowWidth, 160);
    if (local1 - local0 < 12) {
        return null;
    }
    const thumbToScreen = ((frame.windowW / frame.displayW) * screenWidth) / windowWidth;
    const source = strip(windowBitmap, windowWidth, windowHeight, local0, local1);
    const windowSpan = windowWidth * thumbToScreen;
    const maxX = Math.max(0, Math.round(screenWidth - windowSpan));
    const stride = Math.max(2, Math.round(screenWidth / 180));
    const origins = [];
    if (Number.isFinite(frame.originX)) {
        const anchor = Math.round((frame.originX / frame.displayW) * screenWidth);
        if (anchor < -stride || anchor > maxX + stride) {
            return null;
        }
        origins.push(Math.max(0, Math.min(maxX, anchor)));
    } else {
        for (let x = 0; x <= maxX; x += stride) {
            origins.push(x);
        }
    }
    let best = null;
    let rival = null;
    origins.forEach((originX) => {
        const x0 = Math.round(originX + local0 * thumbToScreen);
        const x1 = Math.min(screenWidth, Math.round(originX + local1 * thumbToScreen));
        if (x1 - x0 < 4) {
            return;
        }
        const aligned = alignStrip(source, strip(screenBitmap, screenWidth, screenHeight, x0, x1));
        if (!aligned) {
            return;
        }
        const candidate = {
            diff: aligned.diff,
            x: originX,
            y: aligned.offset * 3,
            scale: aligned.scale,
        };
        if (!best || candidate.diff < best.diff) {
            rival = best;
            best = candidate;
        } else if (!rival || candidate.diff < rival.diff) {
            rival = candidate;
        }
    });
    if (!best || best.diff > 12) {
        return null;
    }
    if (rival && Math.abs(rival.x - best.x) > stride * 2 && rival.diff < best.diff + 1.5) {
        return null;
    }
    return {
        x: best.x,
        y: best.y,
        scaleX: 1,
        scaleY: best.scale,
        score: Math.round(best.diff * 10) / 10,
    };
}

function placeWindow(windowImage, screenImage, metrics) {
    if (!windowImage || !screenImage || windowImage.isEmpty() || screenImage.isEmpty()) {
        return null;
    }
    const windowSize = windowImage.getSize();
    const screenSize = screenImage.getSize();
    return locateBitmap(
        windowImage.toBitmap(),
        windowSize.width,
        windowSize.height,
        screenImage.toBitmap(),
        screenSize.width,
        screenSize.height,
        metrics,
    );
}

function placementRect(placed, windowSize, screenSize, displayBounds, record) {
    if (!placed || !windowSize || !screenSize || !displayBounds || !record) {
        return null;
    }
    if (screenSize.width < 1 || screenSize.height < 1) {
        return null;
    }
    const scaleX = displayBounds.width / screenSize.width;
    const scaleY = displayBounds.height / screenSize.height;
    return {
        dx: displayBounds.x + placed.x * scaleX - record.x,
        dy: displayBounds.y + placed.y * scaleY - record.y,
        w: windowSize.width * placed.scaleX * scaleX,
        h: windowSize.height * placed.scaleY * scaleY,
    };
}

module.exports = { locateBitmap, placeWindow, placementRect };
