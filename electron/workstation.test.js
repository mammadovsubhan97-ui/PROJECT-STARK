const test = require('node:test');
const assert = require('node:assert/strict');
const {
    listDisplays,
    findDisplay,
    recoverWindowPlacement,
    normalizeWorkstationSettings,
    mayOpenLab,
    hardwareMayActivate,
    hardwareControlEvent,
} = require('./workstation');

const builtIn = {
    id: 1,
    label: 'Built-in',
    internal: true,
    bounds: { x: 0, y: 0, width: 1470, height: 956 },
    workArea: { x: 0, y: 25, width: 1470, height: 931 },
};
const external = {
    id: 2,
    label: 'Studio Display',
    internal: false,
    bounds: { x: 1470, y: 0, width: 1920, height: 1080 },
    workArea: { x: 1470, y: 25, width: 1920, height: 1055 },
};

test('desktop mode keeps workstation settings optional and off by default', () => {
    assert.deepEqual(normalizeWorkstationSettings({}), {
        enabled: false,
        dashboardDisplayId: '',
        labDisplayId: '',
        presentation: false,
        labFullscreen: false,
        hardwareMode: 'off',
    });
});

test('the owner can select a dedicated external display', () => {
    const listed = listDisplays([builtIn, external]);
    assert.equal(listed.length, 2);
    assert.equal(findDisplay([builtIn, external], '2').id, '2');
    assert.equal(findDisplay([builtIn, external]).id, '2');
});

test('a disconnected dedicated display recovers onto the remaining display', () => {
    const recovered = recoverWindowPlacement({
        displays: [builtIn],
        preferredDisplayId: '2',
        windowBounds: { x: 1600, y: 40, width: 1200, height: 800 },
        fullscreen: true,
    });
    assert.equal(recovered.ok, true);
    assert.equal(recovered.displayId, '1');
    assert.equal(recovered.recovered, true);
    assert.equal(recovered.fullscreen, false);
    assert.equal(recovered.reason, 'display-disconnected');
});

test('a reconnected dedicated display can be selected again', () => {
    const restored = recoverWindowPlacement({
        displays: [builtIn, external],
        preferredDisplayId: '2',
        windowBounds: { x: 20, y: 40, width: 1200, height: 800 },
        fullscreen: true,
    });
    assert.equal(restored.displayId, '2');
    assert.equal(restored.recovered, false);
});

test('hardware and simulated controls cannot bypass sensitive approvals', () => {
    assert.equal(hardwareMayActivate('rotate_left'), true);
    assert.equal(hardwareMayActivate('inspect'), true);
    assert.equal(hardwareMayActivate('approve'), false);
    assert.equal(hardwareMayActivate('start_print'), false);
    assert.equal(hardwareMayActivate('login_done'), false);
    assert.equal(hardwareMayActivate('grant_print'), false);
    assert.equal(hardwareControlEvent('start_print', 'simulated').ok, false);
    assert.equal(hardwareControlEvent('zoom_in', 'usb').ok, true);
});

test('saved workstation mode does not open the lab at launch', () => {
    // This is what the dashboard sends when it loads the saved settings.
    const saved = { enabled: true, dashboardDisplayId: '1', labDisplayId: '2', presentation: true, hardwareMode: 'off' };
    const state = normalizeWorkstationSettings(saved);
    assert.equal(state.enabled, true);
    assert.equal(state.labDisplayId, '2');
    assert.equal(mayOpenLab(state, saved), false);
});

test('an owner request opens the lab only while workstation mode is on', () => {
    assert.equal(mayOpenLab(normalizeWorkstationSettings({ enabled: true }), { openLab: true }), true);
    assert.equal(mayOpenLab(normalizeWorkstationSettings({ enabled: false }), { openLab: true }), false);
    assert.equal(mayOpenLab(normalizeWorkstationSettings({ enabled: true }), { openLab: 'true' }), false);
});
