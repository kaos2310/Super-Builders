export const PATH_SCOPES = Object.freeze(['tmp', 'sdcard', 'app-dirs']);

export function normalizePaths(scope, value) {
  if (!PATH_SCOPES.includes(scope) || typeof value !== 'string' || value.length > 8192) {
    throw new Error('Ungültige Pfadliste');
  }
  const names = value.split('\n')
    .map(line => line.replace(/\r$/, '').replace(/^[ \t]+|[ \t]+$/g, ''))
    .filter(line => line && !line.startsWith('#'));
  const allowed = scope === 'app-dirs'
    ? /^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/
    : /^[-A-Za-z0-9_.*? \[\]]+$/;
  for (const name of names) {
    if (name.length > 255 || name === '.' || name === '..' || !allowed.test(name)) {
      throw new Error('Ungültiges Muster oder ungültiger Paketname');
    }
  }
  const list = [...new Set(names)].join('\n');
  if (list.length > 8191) throw new Error('Die Pfadliste ist zu lang');
  return list;
}

export function readPaths(report) {
  const lists = new Map();
  for (const scope of PATH_SCOPES) {
    const entries = report.path_lists?.[scope];
    if (!Array.isArray(entries) || entries.some(entry => typeof entry !== 'string' || entry.includes('\n'))) {
      throw new Error('Pfadlistenstatus unvollständig');
    }
    const value = entries.join('\n');
    if (normalizePaths(scope, value) !== value) throw new Error('Ungültiger Pfadlistenstatus');
    lists.set(scope, value);
  }
  return lists;
}

export function pathSaveCommand(baseCommand, scope, value) {
  const paths = normalizePaths(scope, value);
  return baseCommand + ' paths-set ' + scope + " '" + paths + "'";
}

export function formatPathControls(report) {
  const controls = report.path_controls;
  const names = ['path_hide', 'maps_hide', 'auto_hide_tmp', 'hide_nonstandard_sdcard'];
  if (!controls || names.some(name => ![true, false, null].includes(controls[name]))) {
    throw new Error('Status der Standardfilter fehlt');
  }
  const state = value => value === null ? 'nicht lesbar' : value ? 'an' : 'aus';
  return [
    'Path Hiding ' + state(controls.path_hide),
    'Maps Hiding ' + state(controls.maps_hide),
    'TMP-Standardfilter ' + state(controls.auto_hide_tmp),
    'SD-Karten-Standardfilter ' + state(controls.hide_nonstandard_sdcard),
  ].join(' · ');
}
