import {bridge} from './resusfs-runtime.mjs?r=2';
import {PATH_SCOPES,pathSaveCommand,readPaths} from './resusfs-path-lists.mjs';
export const CONTROL='/data/adb/modules/ReSuSFS/bin/resusfs-brene';
export const OPTIONS=Object.freeze([
 ['hide_adb_socket','ADB-Socket verbergen','Verbirgt /dev/socket/adbd vor Apps. ADB selbst bleibt nutzbar.'],
 ['hide_ksu_directories','KernelSU-Verzeichnisse verbergen','Verbirgt die Ordner der bekannten Manager unter Android/data, media und obb. Es wird nichts gelöscht.'],
 ['hide_vector_injection','Vector-Dateien verbergen','SUS_MAP für alle Dateien im Zygisk-Ordner von zygisk_vector.'],
 ['hide_all_apps_with_uid_10000_and_above','Alle App-UIDs ab 10000 filtern','Ersetzt beim Start die Priority-UID-Liste von oben durch alle installierten Apps. Die gespeicherte Liste bleibt erhalten.'],
 ['filter_tmp_with_exceptions','TMP-Filter mit Ausnahmen','Verbirgt Einträge in /data/local/tmp. Ausnahmen stehen unten.'],
 ['filter_sdcard_with_exceptions','SD-Karten-Filter mit Ausnahmen','Verbirgt zusätzliche Einträge im Stammordner. Android-Standardordner bleiben sichtbar.'],
 ['hide_gapps','GApps-Dateien verbergen','Pfad- und Map-Regeln für gefundene GApps-Einträge.'],
 ['spoof_hosts','Stock-Hosts anzeigen','Apps sehen eine unveränderte Hosts-Datei. Eine eigene OPEN_REDIRECT-Regel hat Vorrang.'],
 ['spoof_libstagefright','libstagefright ausblenden','Leere Dateisicht für Apps; kann Multimedia-Apps beeinträchtigen.'],
 ['hide_lineage_strings','LineageOS-Dateien ausblenden','Leere Sicht auf Policy- und Konfigurationsdateien.'],
 ['hide_oem_unlocking_toggle','OEM-Unlock-Eintrag ausblenden','Setzt eine vorhandene Property auf 0. Der Bootloader bleibt unverändert.'],
 ['sanitize_build_fingerprint','Build-Fingerprint bereinigen','Entfernt userdebug, test-keys und ROM-Namen aus der Property.'],
 ['disable_child_process_restrictions','Phantom-Prozessbeschränkung lockern','Android-Property für Kindprozesse von Apps.'],
 ['shrink_buffer_size','Logpuffer auf 64 KiB','Verkleinert den logcat-Puffer.'],
 ['brezygisk_unmount','BreZygisk Unmount','Setzt oder entfernt /data/adb/brezygisk/unmount. Wirkt nur mit dem separaten Modul BreZygisk.'],
]);
const LISTS={tmp:'Ausnahmen für /data/local/tmp',sdcard:'Ausnahmen für /sdcard','app-dirs':'App-Ordner in Android/data, media und obb verbergen'};
const LAST={applied:'Beim letzten Start vollständig angewendet.',failed:'Beim letzten Start sind Regeln fehlgeschlagen; Details in /data/adb/ReSuSFS/brene.log.',none:'Seit dem letzten Start wurde keine BRENE-Auswahl angewendet.'};
export function parseStatus(value) {
 if(value?.schema!==1||value.owner!=='ReSuSFS'||value.version!=='0.0.79'||typeof value.write_allowed!=='boolean'||typeof value.prerequisites_present!=='boolean'||!/^([0-9a-f]{64})?$/.test(value.verified_boot_hash)||!Object.hasOwn(LAST,value.last_boot)||OPTIONS.some(([key])=>typeof value.values?.[key]!=='boolean'))throw new Error('BRENE-Status nicht lesbar');
 readPaths(value);
 return value;
}
// The BreZygisk marker belongs to another module and needs no SUSFS ownership.
export function maySave(state,key) {
 return key==='brezygisk_unmount'||(state?.write_allowed===true&&state.prerequisites_present===true);
}
export function command(state,key,value) {
 parseStatus(state);
 if(typeof value!=='boolean'||!OPTIONS.some(([name])=>name===key)||!maySave(state,key))throw new Error('Änderung ist für diesen Verwalter oder Kernel gesperrt');
 return `${CONTROL} set ${key} ${value}`;
}
export function listCommand(state,scope,text) {
 parseStatus(state);
 if(!maySave(state,''))throw new Error('Änderung ist für diesen Verwalter oder Kernel gesperrt');
 return pathSaveCommand(CONTROL,scope,text);
}
export function hashCommand(state,text) {
 parseStatus(state);
 const hash=typeof text==='string'?text.trim().toLowerCase():null;
 if(hash===null||!/^([0-9a-f]{64})?$/.test(hash))throw new Error('Der Boot-Hash braucht genau 64 Hex-Zeichen');
 if(!maySave(state,''))throw new Error('Änderung ist für diesen Verwalter oder Kernel gesperrt');
 return `${CONTROL} hash-set '${hash}'`;
}
export function mount(container,doc=document,scope=globalThis,run=bridge) {
 const section=doc.createElement('section');section.id='resusfs-brene-panel';
 const lists=PATH_SCOPES.map(name=>`<label for="rs-brene-${name}">${LISTS[name]}</label><textarea id="rs-brene-${name}" rows="2" maxlength="8192" spellcheck="false" autocapitalize="off"></textarea><button type="button" id="rs-brene-${name}-save">Liste speichern</button>`).join('');
 section.innerHTML=`<h3>BRENE-0.0.79-Funktionen</h3><p class="rs-note">Alles startet ausgeschaltet. Speichern ändert nur die Auswahl; sie wirkt ab dem nächsten Neustart. Die ursprünglichen ReSuSFS-Regeln und Skripte laufen unverändert weiter.</p><p id="rs-brene-state"></p><div id="rs-brene-options"></div><div class="rs-priority"><p class="rs-note">Pro Zeile ein Name oder Muster wie projekt-*. Bei App-Ordnern pro Zeile ein Paketname.</p>${lists}<label for="rs-brene-hash">Verified-Boot-Hash, 64 Hex-Zeichen der originalen gesperrten Firmware. Leer lässt die Property unverändert; die Hardware-Attestierung meldet weiter den echten Wert.</label><textarea id="rs-brene-hash" rows="2" maxlength="64" spellcheck="false" autocapitalize="off"></textarea><button type="button" id="rs-brene-hash-save">Boot-Hash speichern</button><button type="button" id="rs-brene-refresh">Status lesen</button><p id="rs-brene-message" role="status" aria-live="polite"></p></div>`;
 container.append(section);const $=id=>section.querySelector(`#rs-brene-${id}`),inputs=new Map();let state=null,busy=false;
 const message=text=>{$('message').textContent=text;};
 const render=()=>{
  $('refresh').disabled=busy;
  for(const [key,input] of inputs){input.checked=state?.values[key]===true;input.disabled=busy||!state||!maySave(state,key);}
  for(const name of [...PATH_SCOPES,'hash'])$(name).disabled=$(`${name}-save`).disabled=busy||!state||!maySave(state,'');
  $('state').textContent=!state?'':!state.prerequisites_present?'Benötigt SUSFS 2.4.0 mit SUS_PATH.':!state.write_allowed?'Gesperrt: ReSuSFS muss der einzige aktive SUSFS-Verwalter sein. Bei aktivem ZeroMount-SUSFS stehen dieselben Funktionen dort unter BRENE.':LAST[state.last_boot];
 };
 const load=async()=>{state=parseStatus(JSON.parse(await run(`${CONTROL} status`,scope)));const saved=readPaths(state);for(const name of PATH_SCOPES)$(name).value=saved.get(name);$('hash').value=state.verified_boot_hash;};
 const work=async(task,done)=>{if(busy)return;busy=true;render();try{await task();message(done);}catch(error){state=null;message(error.message);}finally{busy=false;render();}};
 const refresh=()=>work(load,'Status gelesen.');
 for(const [key,title,detail] of OPTIONS){
  const row=doc.createElement('label'),text=doc.createElement('span'),name=doc.createElement('strong'),note=doc.createElement('small'),input=doc.createElement('input');
  row.className='rs-runtime-row';name.textContent=title;note.textContent=detail;text.append(name,note);input.type='checkbox';input.disabled=true;input.setAttribute('aria-label',title);row.append(text,input);$('options').append(row);inputs.set(key,input);
  input.addEventListener('change',async()=>{
   const desired=input.checked;let cmd;
   try{cmd=command(state,key,desired);}catch(error){message(error.message);render();return;}
   if(!scope.confirm(`${title} ab dem nächsten Neustart ${desired?'einschalten':'ausschalten'}?`)){render();return;}
   await work(async()=>{await run(cmd,scope);await load();if(state.values[key]!==desired)throw new Error('Auswahl wurde nicht gespeichert; Status neu lesen');},'Gespeichert. Wirkt ab dem nächsten Neustart.');
  });
 }
 for(const list of PATH_SCOPES)$(`${list}-save`).addEventListener('click',async()=>{
  let cmd;try{cmd=listCommand(state,list,$(list).value);}catch(error){message(error.message);return;}
  if(!scope.confirm('Liste speichern? Sie wirkt ab dem nächsten Neustart.'))return;
  await work(async()=>{await run(cmd,scope);await load();if(listCommand(state,list,$(list).value)!==cmd)throw new Error('Liste wurde nicht gespeichert; Status neu lesen');},'Liste gespeichert. Wirkt ab dem nächsten Neustart.');
 });
 $('hash-save').addEventListener('click',async()=>{
  let cmd;try{cmd=hashCommand(state,$('hash').value);}catch(error){message(error.message);return;}
  if(!scope.confirm('Boot-Hash speichern? Er wirkt ab dem nächsten Neustart; ein leeres Feld schaltet ihn aus.'))return;
  await work(async()=>{await run(cmd,scope);await load();if(hashCommand(state,state.verified_boot_hash)!==cmd)throw new Error('Boot-Hash wurde nicht gespeichert; Status neu lesen');},'Boot-Hash gespeichert. Wirkt ab dem nächsten Neustart.');
 });
 render();refresh();return{section,refresh};
}
export function integrate(doc=document,scope=globalThis,run=bridge) {
 const ensure=()=>{const host=doc.getElementById('resusfs-runtime-panel');if(host&&doc.getElementById('resusfs-path-filter-panel')&&!doc.getElementById('resusfs-brene-panel'))mount(host,doc,scope,run);};
 new MutationObserver(ensure).observe(doc.body,{childList:true,subtree:true});ensure();
}
if(typeof document!=='undefined')integrate();
