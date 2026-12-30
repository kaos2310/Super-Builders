// Drive the BRENE panel with a fake document and root bridge.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url)),legacy=process.argv[2];
if(!legacy)throw new Error('Pass legacy ReSuSFS helper path');
let source=await readFile(path.join(here,'resusfs-brene.mjs'),'utf8');
for(const [name,file] of [['./resusfs-runtime.mjs?r=2',path.resolve(legacy,'resusfs-runtime.mjs')],['./resusfs-path-lists.mjs',path.join(here,'../brene77/path-lists.mjs')]]){
 assert(source.includes(`'${name}'`));source=source.replace(`'${name}'`,JSON.stringify(pathToFileURL(file).href));
}
const {OPTIONS,parseStatus,command,hashCommand,listCommand,mount}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const BIN='/data/adb/modules/ReSuSFS/bin/resusfs-brene';
const shell=await readFile(path.join(here,'resusfs-brene'),'utf8');
assert.deepEqual(OPTIONS.map(([key])=>key).sort(),[...shell.match(/^KEYS="([^"]+)"/m)[1].split(' '),'brezygisk_unmount'].sort());
const fresh=()=>({schema:1,owner:'ReSuSFS',version:'0.0.79',write_allowed:true,prerequisites_present:true,values:Object.fromEntries(OPTIONS.map(([key])=>[key,false])),path_lists:{tmp:[],sdcard:[],'app-dirs':[]},verified_boot_hash:'',last_boot:'none',application:'next_boot'});
assert.equal(command(fresh(),'hide_adb_socket',true),`${BIN} set hide_adb_socket true`);
assert.equal(listCommand(fresh(),'tmp','keep-*\n'),`${BIN} paths-set tmp 'keep-*'`);
assert.equal(hashCommand(fresh(),'AB'.repeat(32)),`${BIN} hash-set '${'ab'.repeat(32)}'`);
const locked={...fresh(),write_allowed:false};
for(const bad of [()=>command(fresh(),'x;id',true),()=>command(fresh(),'hide_gapps','true'),()=>command(locked,'hide_gapps',true),()=>listCommand(fresh(),'tmp',"a';id;'"),()=>listCommand(locked,'tmp','a'),()=>hashCommand(fresh(),"';id;'"),()=>hashCommand(locked,'')])assert.throws(bad);
assert.equal(command(locked,'brezygisk_unmount',true),`${BIN} set brezygisk_unmount true`);
for(const spoil of [s=>{s.version='0.0.77';},s=>{delete s.values.hide_gapps;},s=>{s.last_boot='x';},s=>{s.verified_boot_hash='x';},s=>{s.path_lists.tmp=['a/b'];}]){const s=fresh();spoil(s);assert.throws(()=>parseStatus(s));}

class Element {
 children=[];handlers={};nodes=new Map();disabled=false;checked=false;value='';textContent='';
 set innerHTML(text){this.html=text;for(const match of text.matchAll(/id="([^"]+)"/g))this.nodes.set(match[1],new Element());}
 querySelector(selector){return this.nodes.get(selector.slice(1));}
 append(...nodes){this.children.push(...nodes);}
 setAttribute(){}
 addEventListener(name,handler){this.handlers[name]=handler;}
}
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
async function panel(state,{accept=true,save=()=>{}}={}) {
 const host=new Element(),commands=[];
 const {section}=mount(host,{createElement:()=>new Element()},{confirm:()=>accept},async cmd=>{commands.push(cmd);if(!cmd.endsWith(' status'))save(state,cmd);return JSON.stringify(state);});
 await tick();
 const $=id=>section.querySelector('#rs-brene-'+id);
 return {commands,$,input:key=>$('options').children[OPTIONS.findIndex(([name])=>name===key)].children[1]};
}
{
 const p=await panel(fresh(),{save:s=>{s.values.hide_adb_socket=true;}}),box=p.input('hide_adb_socket');
 assert.deepEqual(p.commands,[BIN+' status']);assert.equal(box.disabled,false);
 box.checked=true;await box.handlers.change();
 assert.deepEqual(p.commands,[BIN+' status',BIN+' set hide_adb_socket true',BIN+' status']);
 assert.equal(box.checked,true);assert.match(p.$('message').textContent,/nächsten Neustart/);
}
{
 const p=await panel(fresh(),{accept:false}),box=p.input('hide_gapps');
 box.checked=true;await box.handlers.change();assert.equal(p.commands.length,1);assert.equal(box.checked,false);
}
{
 // A value that was not stored must not look saved.
 const p=await panel(fresh()),box=p.input('hide_gapps');
 box.checked=true;await box.handlers.change();assert.match(p.$('message').textContent,/nicht gespeichert/);assert.equal(box.disabled,true);
}
{
 const p=await panel({...fresh(),write_allowed:false});
 assert.equal(p.input('hide_adb_socket').disabled,true);assert.equal(p.$('tmp').disabled,true);assert.equal(p.$('hash-save').disabled,true);
 assert.equal(p.input('brezygisk_unmount').disabled,false);assert.match(p.$('state').textContent,/ZeroMount/);
}
{
 const p=await panel(fresh(),{save:s=>{s.path_lists.sdcard=['my-*'];}});
 p.$('sdcard').value='my-*';await p.$('sdcard-save').handlers.click();
 assert.equal(p.commands[1],`${BIN} paths-set sdcard 'my-*'`);assert.match(p.$('message').textContent,/Liste gespeichert/);
}
{
 const p=await panel(fresh(),{save:s=>{s.verified_boot_hash='ab'.repeat(32);}});
 p.$('hash').value='AB'.repeat(32);await p.$('hash-save').handlers.click();
 assert.equal(p.commands[1],`${BIN} hash-set '${'ab'.repeat(32)}'`);assert.match(p.$('message').textContent,/Boot-Hash gespeichert/);
}
console.log('ReSuSFS BRENE panel: keys, commands, injection rejection, ownership lock, confirmation and read-back passed');
