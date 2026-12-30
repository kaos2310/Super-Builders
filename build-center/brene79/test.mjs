// Drive the packaged BRENE page module with a fake document and root bridge.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const file = process.argv[2];
if (!file) throw new Error('Pass webroot/assets/brene79.mjs of the unpacked module');
const { KEYS, STATUS_COMMAND, hashSaveCommand, saveCommand, start } = await import(pathToFileURL(path.resolve(file)).href);
const BIN = '/data/adb/modules/meta-zeromount/bin/zm';
assert.equal(STATUS_COMMAND, BIN + ' brene79 status');
assert.equal(KEYS.length, 17);
for (const key of ['hide_adb_socket', 'brezygisk_unmount', 'hide_third_party_apps', 'hide_gapps']) {
  assert.equal(saveCommand(key, true), `${BIN} brene79 set ${key} true`);
}
assert.throws(() => saveCommand('$(reboot)', true));

class Element {
  children = []; handlers = {}; disabled = false; checked = false; value = ''; textContent = '';
  append(...nodes) { this.children.push(...nodes); }
  addEventListener(name, handler) { this.handlers[name] = handler; }
}
// Only ids that exist in the packaged page are available.
const html = await readFile(path.join(path.dirname(file), '../brene79.html'), 'utf8');
const names = [...html.matchAll(/ id="([^"]+)"/g)].map(match => match[1]);
assert.equal(new Set(names).size, names.length);
function page() {
  const ids = new Map(names.map(name => [name, new Element()]));
  return { getElementById: id => ids.get(id) ?? null, createElement: () => new Element() };
}
const report = () => ({
  version: '0.0.79', verified_boot_hash: '', sus_path_uid_filter_packages: ',',
  settings: { values: Object.fromEntries(KEYS.map(key => [key, 'false'])) },
  path_lists: { tmp: [], sdcard: [], 'app-dirs': [] },
  path_controls: { path_hide: true, maps_hide: true, auto_hide_tmp: false, hide_nonstandard_sdcard: false },
});
const row = (doc, key) => doc.getElementById('settings').children[KEYS.indexOf(key)];
const input = (doc, key) => row(doc, key).children[0];

for (const key of ['hide_adb_socket', 'brezygisk_unmount']) {
  for (const accept of [true, false]) {
    const doc = page(), commands = [], value = report();
    await start(doc, { confirm: () => accept }, async command => {
      commands.push(command);
      if (command === saveCommand(key, true)) value.settings.values[key] = 'true';
      return JSON.stringify(value);
    });
    assert.deepEqual(commands, [STATUS_COMMAND]);
    assert.equal(input(doc, key).disabled, false);
    input(doc, key).checked = true;
    await input(doc, key).handlers.change();
    assert.deepEqual(commands.slice(1), accept ? [saveCommand(key, true), STATUS_COMMAND] : []);
    assert.equal(input(doc, key).checked, accept);
  }
}
{
  const doc = page(), commands = [], value = report(), hash = 'AB'.repeat(32);
  assert.throws(() => hashSaveCommand('ab'));
  assert.throws(() => hashSaveCommand("';id;'"));
  await start(doc, { confirm: () => true }, async command => {
    commands.push(command);
    if (command.includes(' hash-set ')) value.verified_boot_hash = 'ab'.repeat(32);
    return JSON.stringify(value);
  });
  doc.getElementById('boot-hash').value = hash;
  await doc.getElementById('boot-hash-save').handlers.click();
  assert.deepEqual(commands, [STATUS_COMMAND, `${BIN} brene79 hash-set '${'ab'.repeat(32)}'`, STATUS_COMMAND]);
  assert.match(doc.getElementById('message').textContent, /zurückgelesen/);
}
const labels = page();
await start(labels, {}, async () => JSON.stringify(report()));
assert.match(row(labels, 'hide_adb_socket').children[1].textContent, /ADB-Socket/);
assert.match(row(labels, 'brezygisk_unmount').children[1].textContent, /BreZygisk/);
assert.match(row(labels, 'hide_gapps').children[1].textContent, /GApps/);

for (const spoil of [v => { v.version = '0.0.77'; }, v => { delete v.settings.values.hide_adb_socket; }]) {
  const doc = page(), value = report();
  spoil(value);
  await start(doc, {}, async () => JSON.stringify(value));
  for (const key of KEYS) assert.equal(input(doc, key).disabled, true);
}
console.log('BRENE 0.0.79 page: switches, labels, confirmation, read-back and rejection passed');
