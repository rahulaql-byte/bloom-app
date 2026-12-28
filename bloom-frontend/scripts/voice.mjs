// Voice test: turning speech-recognition results into the words we plant.
//   node scripts/voice.mjs
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadPage } from './load-page.mjs';
const { joinHeard, fitWords } = loadPage(join(dirname(fileURLToPath(import.meta.url)), '..', 'flower-prototype.html'));
let bad = 0;
const is = (got, want, msg) => { if (got !== want) { bad++; console.error(`FAIL ${msg}: "${got}"`); } };
is(joinHeard(['I miss', ' my grandmother', ' today']), 'I miss my grandmother today', 'desktop pieces');
is(joinHeard(['I miss', 'I miss my', 'I miss my grandmother']), 'I miss my grandmother', 'Android repeats');
is(joinHeard(['I miss', 'i miss my grandmother', ' and the rain']), 'I miss my grandmother and the rain'.replace('I miss', 'i miss'), 'repeat then new words');
is(joinHeard(['', '  ']), '', 'silence');
is(fitWords('short'), 'short', 'short text untouched');
const long = fitWords('word '.repeat(150)); is(long.length <= 500 && long.endsWith('word'), true, 'long text ends on a word');
console.log(bad ? `VOICE FAIL: ${bad}` : 'VOICE PASS');
process.exit(bad ? 1 : 0);
