'use strict';

const OPS = {
    plus: '+',
    add: '+',
    added: '+',
    minus: '-',
    subtract: '-',
    times: '*',
    multiplied: '*',
    'multiplied by': '*',
    multiply: '*',
    x: '*',
    divided: '/',
    'divided by': '/',
    divide: '/',
    over: '/',
};

const BUTTONS = {
    0: '0',
    1: '1',
    2: '2',
    3: '3',
    4: '4',
    5: '5',
    6: '6',
    7: '7',
    8: '8',
    9: '9',
    '.': 'Point',
    '+': 'Add',
    '-': 'Subtract',
    '*': 'Multiply',
    x: 'Multiply',
    '×': 'Multiply',
    '/': 'Divide',
    '÷': 'Divide',
    '=': 'Equals',
};

function plain(text) {
    return String(text || '').toLowerCase().replace(/,/g, ' ').split(/\s+/).filter(Boolean).join(' ');
}

function calculatorKeys(text) {
    const keys = [];
    for (const char of String(text || '').replace(/\s+/g, '')) {
        const title = BUTTONS[char] || BUTTONS[char.toLowerCase()];
        if (!title) {
            return [];
        }
        keys.push(title);
    }
    return keys;
}

function displayNumber(text) {
    const cleaned = String(text || '').replace(/[\u200e\u200f,\s]/g, '');
    const match = cleaned.match(/-?\d+(?:\.\d+)?/);
    if (!match) {
        return null;
    }
    return match[0].includes('.') ? Number(match[0]) : Number.parseInt(match[0], 10);
}

function calculatorDisplay(observations) {
    const rows = [];
    for (const item of observations || []) {
        if (!item || typeof item !== 'object') {
            continue;
        }
        const number = displayNumber(item.text);
        if (number === null) {
            continue;
        }
        rows.push([Number(item.y) || 0, String(number)]);
    }
    if (!rows.length) {
        return '';
    }
    rows.sort((left, right) => left[0] - right[0]);
    return rows[rows.length - 1][1];
}

function expectedResult(text) {
    const cleaned = plain(text).replace(/×/g, '*').replace(/÷/g, '/');
    let match = cleaned.match(/(-?\d+(?:\.\d+)?)\s*(multiplied by|times|plus|minus|divided by|[*x/+-])\s*(-?\d+(?:\.\d+)?)/);
    if (!match) {
        match = cleaned.replace(/\s+/g, '').match(/(-?\d+(?:\.\d+)?)([*x/+-])(-?\d+(?:\.\d+)?)/);
        if (!match) {
            return null;
        }
    }
    const first = Number(match[1]);
    const op = OPS[match[2]] || match[2];
    const second = Number(match[3]);
    let value = null;
    if (op === '+' ) value = first + second;
    if (op === '-') value = first - second;
    if (op === '*' || op === 'x') value = first * second;
    if (op === '/') value = second === 0 ? null : first / second;
    if (value === null || Number.isNaN(value)) {
        return null;
    }
    return Number.isInteger(value) ? value : value;
}

function displayMatches(display, expected) {
    if (expected === null || expected === undefined) {
        return false;
    }
    const shown = displayNumber(display);
    return shown !== null && Math.abs(Number(shown) - Number(expected)) < 1e-9;
}

module.exports = {
    calculatorDisplay,
    calculatorKeys,
    displayMatches,
    displayNumber,
    expectedResult,
};
