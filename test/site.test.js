'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const read = (f) => fs.readFileSync(path.join(root, f), 'utf8');
const sir = JSON.parse(read('site/sir.json'));
const lakh = (sir.total.miss / 1e5).toFixed(1) + ' lakh';

test('the headline figure typed into the pages matches the data', () => {
  assert.equal(sir.seats.length, 175);
  assert.equal(sir.seats.reduce((a, s) => a + s[4], 0), sir.total.miss);
  for (const f of ['index.html', 'sir/index.html']) {
    const found = read(f).match(/[\d.]+ lakh(?=<\/b> Andhra| Andhra voters| voters)/g);
    assert.ok(found && found.length, f + ': has a headline figure');
    for (const x of found) assert.equal(x, lakh, f);
  }
});

test('the downloadable tables add up to the same total', () => {
  const col = (f, name) => {
    const [head, ...rows] = read(f).trim().split(/\r?\n/);
    const fromEnd = head.split(',').length - head.split(',').indexOf(name); // text columns may contain commas
    return rows.reduce((a, r) => a + Number(r.split(',').at(-fromEnd)), 0);
  };
  assert.equal(col('sir/constituencies.csv', 'missing_from_sir_final'), sir.total.miss);
  assert.equal(col('sir/booths.csv', 'missing_from_sir_final'), sir.total.miss);
});

test('every local link and asset on the site exists and is deployed', () => {
  const allowed = read('.vercelignore').split('\n').filter((l) => l.startsWith('!')).map((l) => l.slice(1));
  for (const f of ['index.html', 'sir/index.html', 'gamification/index.html']) {
    const urls = [...read(f).matchAll(/(?:href|src)="(\/[^"#?]*)|url\((\/[^)]+)\)/g)].map((m) => m[1] || m[2]);
    for (const u of new Set(urls)) {
      const rel = u.slice(1) || 'index.html';
      assert.ok(fs.existsSync(path.join(root, rel)), `${f}: ${u} exists`);
      assert.ok(allowed.includes(rel.split('/')[0]), `${f}: ${u} is not excluded from the deploy`);
    }
  }
});

test('the SIR page says what it cannot show and that the site is unofficial', () => {
  const html = read('sir/index.html');
  assert.ok(html.includes('Missing does not mean wrongly deleted'));
  assert.ok(html.includes('Not an official YSRCP website'));
});
