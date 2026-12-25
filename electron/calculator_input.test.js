const test = require('node:test');
const assert = require('node:assert/strict');
const {
    calculatorDisplay,
    calculatorKeys,
    displayMatches,
    expectedResult,
} = require('./calculator_input');

test('125 multiplied by 48 is 6000 and a dropped first digit is not', () => {
    assert.equal(expectedResult('What is 125 multiplied by 48?'), 6000);
    assert.deepEqual(calculatorKeys('125*48='), ['1', '2', '5', 'Multiply', '4', '8', 'Equals']);
    assert.equal(displayMatches('6000', 6000), true);
    assert.equal(displayMatches('1200', 6000), false);
    assert.equal(calculatorDisplay([{ text: '25x48', y: 40 }, { text: '1200', y: 90 }]), '1200');
    assert.deepEqual(calculatorKeys('12a'), []);
    assert.equal(expectedResult('Now calculate 247 multiplied by 36'), 8892);
    assert.equal(expectedResult('Calculate 144 divided by 12'), 12);
});
