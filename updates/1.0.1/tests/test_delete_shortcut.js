const fs=require("node:fs"), assert=require("node:assert/strict"), vm=require("node:vm");
const code=fs.readFileSync(process.argv[2],"utf8");
const first=code.indexOf("    let removingTracks=false;");
const last=code.indexOf("    function clearResults() {",first);
assert(first>=0&&last>first);
assert(code.includes('add("Rimuovi dalla libreria… (Canc)",()=>removeSelectedTracks(ids))'));
let listener, modal=false, accept=true, prompts=0, calls=[], selected=new Set([1,2]), pending=null;
const count={};
const state={
    selection:selected, playbackBusy:false, advancing:false, playbackId:null,
    queue:[{id:1},{id:2},{id:3}], queueContext:null, queueOffset:0, queueTotal:3, queueIndex:0, shuffleReady:false, offset:0,
    document:{addEventListener:(type,fn)=>{assert.equal(type,"keydown");listener=fn;},querySelector:()=>modal?{}:null},
    confirm:()=>{prompts++;return accept;}, api:{library_manage:async(name,args)=>{calls.push([name,args]);if(pending)await pending;}},
    el:()=>count, updateQueueControls:()=>{}, refreshFilterOptions:async()=>{}, refresh:async()=>{selected.clear();}, reloadManualPlaylists:async()=>{}
};
vm.createContext(state);vm.runInContext(code.slice(first,last),state);
const press=(extra={})=>{let e={key:"Delete",target:{closest:()=>false},preventDefault(){this.defaultPrevented=true;},...extra};listener(e);return e;};
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
    for(const extra of [{key:"Backspace"},{repeat:true},{ctrlKey:true},{isComposing:true},{target:{closest:()=>true}},{target:{isContentEditable:true}}])assert(!press(extra).defaultPrevented);
    modal=true;assert(!press().defaultPrevented);modal=false;
    assert.equal(prompts,0);
    accept=false;assert(press().defaultPrevented);await flush();assert.equal(calls.length,0);
    accept=true;let done;pending=new Promise(resolve=>{done=resolve;});
    assert(press().defaultPrevented);assert(!press().defaultPrevented);
    assert.equal(calls.length,1);assert.equal(JSON.stringify(calls[0]),JSON.stringify(["remove_tracks",[[1,2]]]));
    done();await flush();
    assert.equal(state.queue.length,1);assert.equal(state.queue[0].id,3);
    assert(!press().defaultPrevented);assert.equal(prompts,2);
    console.log("Delete shortcut: selection, cancellation, repeat guard, editing guard, shared removal passed");
})().catch(err=>{console.error(err);process.exitCode=1;});
