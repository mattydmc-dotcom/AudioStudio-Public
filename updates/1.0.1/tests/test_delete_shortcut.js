const fs=require("node:fs"), assert=require("node:assert/strict"), vm=require("node:vm");
const code=fs.readFileSync(process.argv[2],"utf8");
const first=code.indexOf("    let removingTracks=false;");
const last=code.indexOf("    function clearResults() {",first);
assert(first>=0&&last>first);
assert(code.includes('add("Rimuovi dalla libreria… (Canc)",()=>removeSelectedTracks(ids))'));
assert(code.includes("selected = track.id;syncTrackSelection();"));
let listener, modal=false, accept=true, prompts=0, calls=[], selected=new Set([1,2]), pending=null;
let actions=[], focus=null, clicks=[];
const count={}, detail={replaceChildren(){actions.push("clear");}}, search={focus(){focus="search";},select(){actions.push("search-select");}};
const tracks=[1,2,3].map(id=>({id,favorite:id===1,available:true}));
const rows=tracks.map((t,i)=>({classList:{toggle(){}},setAttribute(){},focus(){focus=i;},scrollIntoView(){},dispatchEvent(e){clicks.push([i,e.shiftKey]);state.selected=t.id;if(!e.shiftKey){selected.clear();selected.add(t.id);state.selectionAnchor=i;}else{selected.clear();for(let j=Math.min(state.selectionAnchor,i);j<=Math.max(state.selectionAnchor,i);j++)selected.add(tracks[j].id);}}}));
const controls={search,count,detail,rows:{querySelectorAll:()=>rows},
    play:{click(){actions.push("toggle");}}};
const volume={value:75,dispatchEvent(){actions.push(["volume",Number(this.value)]);}};
const state={
    selection:selected, selected:2, selectionAnchor:0, visibleTracks:tracks, generation:1,
    playbackBusy:false, advancing:false, playbackId:null, playbackSerial:0, seekable:true, volume,
    queue:tracks.slice(), queueContext:null, queueOffset:0, queueTotal:3, queueIndex:0, shuffleReady:false, offset:0,
    document:{addEventListener:(type,fn)=>{assert.equal(type,"keydown");listener=fn;},querySelector:(s)=>s==="dialog[open],.track-menu"?(modal?{}:null):{click(){actions.push(s);}}},
    MouseEvent:class {constructor(type,options){Object.assign(this,options);}}, Event:class {},
    confirm:()=>{prompts++;return accept;}, api:{
        library_manage:async(name,args)=>{calls.push([name,args]);if(pending)await pending;},
        library_update_metadata:async(ids,changes)=>{actions.push(["metadata",ids,changes]);},
        library_playback_status:async()=>({track_id:3,seekable:true,duration:50000,position:12000}),
        library_playback_seek:async(pos)=>{actions.push(["seek",pos]);return {};}
    },
    el:id=>controls[id], updateQueueControls:()=>{}, refreshFilterOptions:async()=>{},
    refresh:async(id)=>{actions.push(["refresh",id]);selected.clear();}, reloadManualPlaylists:async()=>{},
    playTrack:t=>actions.push(["play",t.id]), advance:v=>actions.push(["advance",v]),
    editTrackMetadata:(ids,t)=>actions.push(["edit",ids,t.id]),
    libraryScanDialog:ids=>actions.push(["scan",ids]), audioAnalysisDialog:ids=>actions.push(["bpm",ids]),
    importButton:{click(){actions.push("import");}}, createPlaylist:{click(){actions.push("playlist");}},
    previous:{click(){actions.push("previous-page");}},next:{click(){actions.push("next-page");}},
    shuffleToggle:()=>actions.push("shuffle"),repeatControl:{click(){actions.push("repeat");}},
    renderPlayback:()=>{}, openHeaderFilters:()=>actions.push("filters"), 
};
vm.createContext(state);vm.runInContext(code.slice(first,last),state);
vm.runInContext("keyboardVisibleGeneration=1",state);
const press=(extra={})=>{let e={key:"Delete",target:{closest:()=>false},preventDefault(){this.defaultPrevented=true;},...extra};listener(e);return e;};
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const eq=(a,b)=>assert.equal(JSON.stringify(a),JSON.stringify(b));
(async()=>{
    for(const extra of [{key:"Backspace"},{repeat:true},{ctrlKey:true},{isComposing:true},{target:{closest:()=>true}},{target:{isContentEditable:true}}])assert(!press(extra).defaultPrevented);
    modal=true;assert(!press().defaultPrevented);modal=false;
    assert.equal(prompts,0);
    accept=false;assert(press().defaultPrevented);await flush();assert.equal(calls.length,0);
    // Stale selection from a pending search must never be removed.
    state.generation=2;assert(!press().defaultPrevented);state.generation=1;
    accept=true;let done;pending=new Promise(resolve=>{done=resolve;});
    assert(press().defaultPrevented);assert(!press().defaultPrevented);
    assert.equal(calls.length,1);eq(calls[0],["remove_tracks",[[1,2]]]);
    done();await flush();
    assert.equal(state.queue.length,1);assert.equal(state.queue[0].id,3);
    assert(!press().defaultPrevented);assert.equal(prompts,2);
    // Selection, navigation and editing are isolated from native input handling.
    state.selected=null;assert(press({key:"a",ctrlKey:true}).defaultPrevented);eq([...selected],[1,2,3]);
    assert(press({key:"Escape"}).defaultPrevented);eq([...selected],[]);
    press({key:"Home"});eq([...selected],[1]);press({key:"End",shiftKey:true});eq([...selected],[1,2,3]);
    press({key:"ArrowUp",shiftKey:true});eq([...selected],[1,2]);
    eq(clicks.slice(-3),[[0,false],[2,true],[1,true]]);
    press({key:"F2"});eq(actions.at(-1),["edit",[1,2],2]);
    press({key:"a",ctrlKey:true,shiftKey:true});eq(actions.at(-1),["scan",[1,2]]);
    press({key:"b",ctrlKey:true,shiftKey:true});eq(actions.at(-1),["bpm",[1,2]]);
    assert(!press({key:"3",target:{closest:()=>true}}).defaultPrevented);
    press({key:"3"});await flush();assert(actions.some(x=>JSON.stringify(x)===JSON.stringify(["metadata",[1,2],{rating:3}])));
    selected.add(1);state.selected=1;
    press({key:"d",ctrlKey:true});await flush();assert(actions.some(x=>JSON.stringify(x)===JSON.stringify(["metadata",[1],{favorite:false}])));
    selected.add(3);state.selected=3;
    press({key:"Enter"});eq(actions.at(-1),["play",3]);state.playbackId=3;
    press({key:" "});eq(actions.at(-1),"toggle");press({key:"ArrowRight",ctrlKey:true});eq(actions.at(-1),["advance",1]);
    press({key:"ArrowLeft",ctrlKey:true,shiftKey:true});await flush();eq(actions.at(-1),["seek",2000]);
    press({key:"ArrowUp",ctrlKey:true});eq(actions.at(-1),["volume",80]);press({key:"m",ctrlKey:true});eq(actions.at(-1),["volume",0]);press({key:"m",ctrlKey:true});eq(actions.at(-1),["volume",80]);
    press({key:"s",ctrlKey:true,shiftKey:true});eq(actions.at(-1),"shuffle");press({key:"r",ctrlKey:true,shiftKey:true});eq(actions.at(-1),"repeat");
    press({key:"f",ctrlKey:true,target:{closest:()=>true}});assert.equal(focus,"search");
    press({key:"o",ctrlKey:true});eq(actions.at(-1),"import");press({key:"n",ctrlKey:true});eq(actions.at(-1),"playlist");
    press({key:"l",ctrlKey:true});eq([...selected],[3]);
    press({key:"f",ctrlKey:true,shiftKey:true});eq(actions.at(-1),"filters");
    press({key:"PageDown",ctrlKey:true});eq(actions.at(-1),"next-page");
    press({key:"2",ctrlKey:true});eq(actions.at(-1),'[data-mode="immersive"]');
    modal=true;assert(!press({key:" ",target:{closest:()=>false}}).defaultPrevented);
    console.log("Keyboard shortcuts: guarded selection/removal, editing, search, analysis, playback, seek, volume, shuffle, repeat, import and navigation passed");
})().catch(err=>{console.error(err);process.exitCode=1;});
