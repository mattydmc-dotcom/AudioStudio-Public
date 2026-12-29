"""Presentation-only overlay for the approved episode-archives baseline."""
import hashlib
from pathlib import Path
import json

BASELINE = "cc73746d56cf09666eaf41613e6104019d3c9602"
LIVE_SHA = "f92d7a6cf1e5cc4b38bcb69bf42535dcfb54bae2"

def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()

def verified_live(source):
    raw=(Path(source)/"web_desktop/music_library_live.js").read_bytes()
    # Git source ZIP uses LF; accept Windows text conversion too.
    raw=raw.replace(b"\r\n",b"\n")
    if git_blob(raw)!=LIVE_SHA:
        raise ValueError("Versione Music Library non compatibile. Seleziona il sorgente stable/episode-archives-2026-12-22.")
    return raw.decode("utf-8")

def replace_once(s,old,new):
    if s.count(old)!=1:
        raise ValueError("Punto di integrazione Music Library non riconosciuto.")
    return s.replace(old,new,1)

def allowed_methods(methods):
    return frozenset(m for m in methods if (m=="library_web_cover" or not m.startswith(("discogs_","library_web_","library_ai_"))) and m not in {"library_import_ai_configure","library_enrichment_verify"})

def carbon_live(s,css,light,font_data=""):
    start=s.index('                tr.oncontextmenu = event => {')
    end=s.index('                tr.onclick = async',start)
    s=s[:start]+'''
                tr.oncontextmenu = event => {
                    event.preventDefault();
                    if(!selection.has(track.id)){selection.clear();selection.add(track.id);selectionAnchor=i;}
                    el("rows").querySelectorAll("tr").forEach((r,j)=>{r.classList.toggle("selected",selection.has(result.items[j].id));r.setAttribute("aria-selected",String(selection.has(result.items[j].id)));});
                    const ids=[...selection];
                    document.querySelector(".track-menu")?.dispatchEvent(new Event("dismiss"));
                    const menu=document.createElement("div");menu.className="track-menu";menu.setAttribute("role","menu");
                    const close=()=>{menu.remove();document.removeEventListener("pointerdown",outside,true);document.removeEventListener("keydown",key,true);window.removeEventListener("resize",close);};
                    menu.addEventListener("dismiss",close,{once:true});
                    const outside=e=>{if(!menu.contains(e.target))close();};
                    const key=e=>{if(e.key==="Escape"){e.preventDefault();close();}};
                    const add=(name,fn,disabled=false)=>{
                        const b=document.createElement("button");b.type="button";b.setAttribute("role","menuitem");b.textContent=name;b.disabled=disabled;
                        b.onclick=async()=>{close();try{await fn();}catch(e){el("count").textContent=e.message;}};
                        menu.append(b);
                    };
                    const changes=async v=>{await api.library_update_metadata(ids,v);await refresh(track.id);};
                    const tags=async (tag,enabled)=>{await api.library_set_tag(ids,tag,enabled);await refresh(track.id);};
                    add("Riproduci",()=>playTrack(track),!track.available);
                    add("Analizza selezione",()=>libraryScanDialog(ids));
                    add("Ricalcola BPM e tonalità",()=>audioAnalysisDialog(ids),!track.available);
                    add("Modifica metadati…",()=>editTrackMetadata(ids,track));
                    add("Modifica copertina…",()=>changeCover(track.id),ids.length!==1);
                    add("Scrivi metadati nei file…",()=>syncFileTags(ids));
                    menu.append(document.createElement("hr"));
                    add("Rimuovi dalla libreria… (Canc)",()=>removeSelectedTracks(ids));
                    menu.append(document.createElement("hr"));
                    add("Aggiungi ai preferiti",()=>changes({favorite:true}));
                    add("Rimuovi dai preferiti",()=>changes({favorite:false}));
                    for(const tag of ["revelation","timeless"])for(const enabled of [true,false])
                        add((enabled?"Assegna ":"Rimuovi ")+(tag==="revelation"?"Revelation":"Timeless"),()=>tags(tag,enabled));
                    const rating=document.createElement("div");rating.className="menu-rating";rating.textContent="Valutazione";
                    for(let n=0;n<=5;n++){const b=document.createElement("button");b.textContent=n===0?"×":"★".repeat(n);b.title=n===0?"Azzera":n+" stelle";b.onclick=async()=>{close();try{await changes({rating:n});}catch(e){el("count").textContent=e.message;}};rating.append(b);}menu.append(rating);
                    document.body.append(menu);menu.style.left=Math.max(4,Math.min(event.clientX,innerWidth-menu.offsetWidth-4))+"px";menu.style.top=Math.max(4,Math.min(event.clientY,innerHeight-menu.offsetHeight-4))+"px";
                    document.addEventListener("pointerdown",outside,true);document.addEventListener("keydown",key,true);window.addEventListener("resize",close);menu.querySelector("button:not(:disabled)")?.focus();
                };
'''+s[end:]
    s=replace_once(s,"    function clearResults() {",'''
    async function changeCover(id){
        const result=await api.library_web_cover(id);
        if(result.updated){await refresh(id);el("count").textContent="Copertina aggiornata nel file audio";}
    }
    async function syncFileTags(ids){
        if(!confirm("Scrivere i metadati attuali e la copertina nei file audio di "+ids.length+" brani? Release rinominerà i file (estensione invariata); Titolo e Artista aggiorneranno i tag. I dati presenti verranno sovrascritti."))return;
        const result=await api.library_manage("sync_file_tags",[ids]);await refresh();
        el("count").textContent="Metadati scritti nei file: "+result.updated+" brani";
    }
    let removingTracks=false;
    async function removeSelectedTracks(ids){
        if(removingTracks||!ids.length)return;
        removingTracks=true;
        try{
            if(!confirm("Rimuovere "+ids.length+" brani dalla libreria e dalle playlist? I file audio originali non verranno cancellati. I metadati personali del catalogo saranno rimossi. Una nuova importazione manuale potrà aggiungerli di nuovo."))return;
            if(playbackBusy||advancing)throw Error("Attendi il completamento del cambio brano e riprova.");
            if(ids.includes(playbackId)){
                ++playbackSerial;
                await api.library_playback_stop();
                playbackId=null;playbackDuration=0;seekable=false;endedHandled=true;
                el("title").textContent="";el("artist").textContent="";el("thumb").removeAttribute("src");drawWave([]);
                el("play").disabled=true;
                if(timeLabel)timeLabel.textContent="–:– / –:–";
            }
            await api.library_manage("remove_tracks",[ids]);
            queue=queue.filter(t=>!ids.includes(t.id));queueContext=null;queueOffset=0;queueTotal=queue.length;
            queueIndex=queue.findIndex(t=>t.id===playbackId);shuffleReady=false;updateQueueControls();
            offset=0;await refreshFilterOptions();await refresh();await reloadManualPlaylists();
            el("count").textContent=ids.length+" brani rimossi · File originali conservati";
        }finally{removingTracks=false;}
    }
    let keyboardVisibleGeneration=-1, shortcutBusy=false, previousVolume=75;
    function syncTrackSelection(){
        el("rows").querySelectorAll("tr").forEach((row,i)=>{
            const track=visibleTracks[i];
            if(!track)return;
            const active=selection.has(track.id);
            row.classList.toggle("selected",active);
            row.setAttribute("aria-selected",String(active));
            row.tabIndex=selected===track.id||(!selected&&i===0)?0:-1;
        });
    }
    function shortcutTrack(){
        return visibleTracks.find(t=>t.id===selected&&selection.has(t.id))||visibleTracks.find(t=>selection.has(t.id));
    }
    function selectShortcutRow(index,extend=false){
        const row=el("rows").querySelectorAll("tr")[index];
        if(!row)return;
        row.focus({preventScroll:true});
        row.dispatchEvent(new MouseEvent("click",{bubbles:true,shiftKey:extend}));
        row.scrollIntoView({block:"nearest",inline:"nearest"});
    }
    async function shortcutChange(changes){
        const track=shortcutTrack(), ids=[...selection];
        if(!track||!ids.length||shortcutBusy)return;
        shortcutBusy=true;
        const request=generation;
        try{
            await api.library_update_metadata(ids,changes);
            if(request===generation)await refresh(track.id);
        }finally{shortcutBusy=false;}
    }
    async function shortcutSeek(delta){
        if(!playbackId||!seekable||playbackBusy||advancing||shortcutBusy)return;
        shortcutBusy=true;
        const serial=playbackSerial;
        try{
            const state=await api.library_playback_status();
            if(serial!==playbackSerial||state.track_id!==playbackId||!state.seekable)return;
            const next=Math.max(0,Math.min(state.duration-1,state.position+delta));
            const result=await api.library_playback_seek(next);
            if(serial===playbackSerial)renderPlayback(result);
        }finally{shortcutBusy=false;}
    }
    function shortcutVolume(delta){
        if(!volume)return;
        const current=Number(volume.value);
        if(delta===null){
            if(current>0){previousVolume=current;volume.value=0;}
            else volume.value=previousVolume||75;
        }else volume.value=Math.max(0,Math.min(100,current+delta));
        volume.dispatchEvent(new Event("input",{bubbles:true}));
    }
    const shortcutGroups=[
        ["Libreria",[
            ["Ctrl+F","Cerca nella libreria"],["Ctrl+Maiusc+F","Filtri avanzati"],["Ctrl+O / Ctrl+I","Importa cartella"],["Ctrl+N","Nuova playlist"],
            ["F5","Aggiorna vista"],["Ctrl+1 / 2 / 3","Precision / Immersive / Hybrid"],
            ["Ctrl+Maiusc+D","Mostra o nascondi dettagli"],["Ctrl+PagSu / PagGiù","Pagina precedente / successiva"]]],
        ["Selezione e metadati",[
            ["↑ / ↓","Seleziona brano precedente / successivo"],["Maiusc+↑ / ↓","Estendi o riduci selezione"],
            ["Home / Fine","Primo / ultimo brano della pagina"],["Maiusc+Home / Fine","Seleziona intervallo"],
            ["PagSu / PagGiù","Scorri la selezione di 10 brani"],["Ctrl+A","Seleziona tutti i brani della pagina (non l’intera libreria)"],
            ["Ctrl+clic / Maiusc+clic","Selezione multipla / intervallo"],["Esc","Deseleziona"],
            ["Canc","Rimuovi dalla libreria (con conferma)"],["F2 / Ctrl+E","Modifica metadati"],
            ["Ctrl+D","Assegna / rimuovi preferiti"],["0–5","Valutazione dei brani selezionati"],
            ["Ctrl+Maiusc+A","Analizza selezione"],["Ctrl+Maiusc+B","Ricalcola BPM e tonalità"]]],
        ["Riproduzione",[
            ["Invio","Riproduci brano selezionato"],["Spazio","Play / Pausa"],["Ctrl+L","Seleziona il brano in riproduzione se è visibile"],
            ["Ctrl+← / →","Brano precedente / successivo"],["Ctrl+Maiusc+← / →","Indietro / avanti 10 secondi"],
            ["Ctrl+↑ / ↓","Volume + / − 5%"],["Ctrl+M","Disattiva / ripristina audio"],
            ["Ctrl+Maiusc+S","Shuffle"],["Ctrl+Maiusc+R","Ripeti coda"]]],
        ["Aiuto",[["F1","Scorciatoie da tastiera"]]]
    ];
    function shortcutHelp(){
        if(document.querySelector("dialog[open]"))return;
        const d=document.createElement("dialog");d.dataset.libraryDialog="shortcuts";
        d.style.cssText="width:min(700px,90vw);max-height:85vh;overflow:auto;padding:22px;border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--text-color)";
        const title=document.createElement("h3");title.textContent="Scorciatoie da tastiera";d.append(title);
        for(const [section,entries] of shortcutGroups){
            const h=document.createElement("h4");h.textContent=section;d.append(h);
            for(const [keys,description] of entries){
                const row=document.createElement("div");row.className="detailrow";
                const k=document.createElement("kbd");k.textContent=keys;
                const text=document.createElement("span");text.textContent=description;
                row.append(k,text);d.append(row);
            }
        }
        const note=document.createElement("p");note.textContent="Le scorciatoie di selezione operano sulle tracce della pagina corrente, in Precision e Hybrid. Durante la digitazione e nei dialoghi restano attivi i comandi standard di Windows.";
        const close=document.createElement("button");close.textContent="Chiudi";close.onclick=()=>d.close();
        d.append(note,close);document.body.append(d);d.addEventListener("close",()=>d.remove(),{once:true});d.showModal();
    }
    document.addEventListener("keydown",event=>{
        if(event.defaultPrevented||event.isComposing||event.altKey||event.metaKey||event.getModifierState?.("AltGraph"))return;
        if(document.querySelector("dialog[open],.track-menu"))return;
        const target=event.target;
        const editing=target?.isContentEditable||target?.closest?.("input,textarea,select,[contenteditable=true],[role=textbox]");
        const button=target?.closest?.("button,[role=button],a");
        const ctrl=event.ctrlKey,shift=event.shiftKey,key=event.key,letter=key.toLowerCase();
        const run=fn=>{
            event.preventDefault();
            try{Promise.resolve(fn()).catch(e=>{el("count").textContent=e.message;});}
            catch(e){el("count").textContent=e.message;}
        };
        if(key==="F1"&&!ctrl&&!shift&&!event.repeat){run(shortcutHelp);return;}
        if(ctrl&&!shift&&letter==="f"&&!event.repeat){run(()=>{el("search").focus();el("search").select();});return;}
        if(editing||removingTracks)return;
        const listReady=keyboardVisibleGeneration===generation&&visibleTracks.length>0;
        const track=listReady?shortcutTrack():null;
        const ids=track?[...selection]:[];
        const navigation=["ArrowUp","ArrowDown","Home","End","PageUp","PageDown"];
        if(!ctrl&&navigation.includes(key)&&listReady&&!button){
            run(()=>{
                const current=visibleTracks.findIndex(t=>t.id===selected);
                let next=key==="Home"?0:key==="End"?visibleTracks.length-1:
                    current<0?(key==="ArrowUp"||key==="PageUp"?visibleTracks.length-1:0):
                    current+({ArrowUp:-1,ArrowDown:1,PageUp:-10,PageDown:10}[key]);
                next=Math.max(0,Math.min(visibleTracks.length-1,next));
                selectShortcutRow(next,shift&&current>=0);
            });return;
        }
        if(event.repeat)return;
        if(ctrl&&!shift){
            if(letter==="a"&&listReady&&!button){run(()=>{
                if(!track)selectShortcutRow(0);
                visibleTracks.forEach(t=>selection.add(t.id));syncTrackSelection();
            });return;}
            if(letter==="o"||letter==="i"){run(()=>importButton.click());return;}
            if(letter==="n"){run(()=>createPlaylist.click());return;}
            if(["1","2","3"].includes(key)){run(()=>document.querySelector('[data-mode="'+({1:"precision",2:"immersive",3:"hybrid"}[key])+'"]')?.click());return;}
            if(key==="PageUp"||key==="PageDown"){run(()=> (key==="PageUp"?previous:next).click());return;}
            if(key==="ArrowLeft"||key==="ArrowRight"){run(()=>advance(key==="ArrowLeft"?-1:1));return;}
            if(key==="ArrowUp"||key==="ArrowDown"){run(()=>shortcutVolume(key==="ArrowUp"?5:-5));return;}
            if(letter==="m"){run(()=>shortcutVolume(null));return;}
            if(letter==="l"&&listReady){run(()=>{const index=visibleTracks.findIndex(t=>t.id===playbackId);if(index>=0)selectShortcutRow(index);else el("count").textContent="Il brano in riproduzione non è nella pagina corrente.";});return;}
            if(letter==="e"&&track){run(()=>editTrackMetadata(ids,track));return;}
            if(letter==="d"&&track){run(()=>shortcutChange({favorite:!visibleTracks.filter(t=>selection.has(t.id)).every(t=>t.favorite)}));return;}
        }
        if(ctrl&&shift){
            if(key==="ArrowLeft"||key==="ArrowRight"){run(()=>shortcutSeek(key==="ArrowLeft"?-10000:10000));return;}
            if(letter==="s"){run(shuffleToggle);return;}
            if(letter==="r"){run(()=>repeatControl?.click());return;}
            if(letter==="d"){run(()=>document.querySelector(".library-details-toggle")?.click());return;}
            if(letter==="f"){run(openHeaderFilters);return;}
            if(letter==="a"&&track){run(()=>libraryScanDialog(ids));return;}
            if(letter==="b"&&track){run(()=>audioAnalysisDialog(ids));return;}
        }
        if(ctrl||shift)return;
        if(key==="F5"){run(()=>refresh(selected));return;}
        if(key==="F2"&&track){run(()=>editTrackMetadata(ids,track));return;}
        if(button)return;
        if(key==="Delete"&&track){run(()=>removeSelectedTracks(ids));return;}
        if(key==="Escape"&&selection.size){run(()=>{selection.clear();selectionAnchor=null;selected=null;syncTrackSelection();el("detail").replaceChildren();});return;}
        if(key==="Enter"&&track){run(()=>playTrack(track));return;}
        if(key===" "||key==="MediaPlayPause"){run(()=>playbackId?el("play").click():track?playTrack(track):null);return;}
        if(key==="MediaTrackPrevious"||key==="MediaTrackNext"){run(()=>advance(key==="MediaTrackPrevious"?-1:1));return;}
        if(/^[0-5]$/.test(key)&&track){run(()=>shortcutChange({rating:Number(key)}));return;}
    });
    function clearResults() {''')
    # Keyboard selection shares the same row selection and catalog actions.
    s=replace_once(s,"            visibleTracks=result.items.slice();","            visibleTracks=result.items.slice();keyboardVisibleGeneration=request;")
    s=replace_once(s,"                tr.onclick = async (event) => {","                tr.tabIndex=i===0?0:-1;\n                tr.onclick = async (event) => {\n                    if(event?.isTrusted)tr.focus({preventScroll:true});")
    s=replace_once(s,"                    selected = track.id;","                    selected = track.id;syncTrackSelection();")
    s=replace_once(s,'                        const lo=Math.min(selectionAnchor,i),hi=Math.max(selectionAnchor,i);','                        if(event?.shiftKey&&!event.ctrlKey&&!event.metaKey)selection.clear();\n                        const lo=Math.min(selectionAnchor,i),hi=Math.max(selectionAnchor,i);')
    for line in ['command("Cerca metadati su Discogs",()=>discogsLookup(track.id));','command("Ricerca metadati sul web",()=>webLookup(track.id));','command("Cerca su Beatport",()=>api.library_web_search(track.id,"beatport"));','command("Cerca su Traxsource",()=>api.library_web_search(track.id,"traxsource"));','command("Ripristina metadati online",()=>discogsReset(track.id));']:
        s=replace_once(s,line,"")
    s=replace_once(s,'if(!visualRunning){dialog.close();webLookup(item.id);}','if(!visualRunning){visualBatch([item]);}')
    s=replace_once(s,'summary.append(image,info);el("detail").append(summary);','''image.title="Modifica copertina";image.setAttribute("role","button");image.tabIndex=0;image.setAttribute("aria-label","Modifica copertina");image.style.cursor="pointer";
                    const editCover=()=>changeCover(track.id).catch(e=>{el("count").textContent=e.message;});
                    image.onclick=editCover;image.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();e.stopPropagation();editCover();}};
                    summary.append(image,info);el("detail").append(summary);''')
    s=replace_once(s,'command("Modifica metadati…",()=>editTrackMetadata(selection.has(track.id)?[...selection]:[track.id],track));','command("Modifica metadati…",()=>editTrackMetadata(selection.has(track.id)?[...selection]:[track.id],track));\n                        command("Modifica copertina…",()=>changeCover(track.id));\n                        command("Scrivi metadati nei file…",()=>syncFileTags(selection.has(track.id)?[...selection]:[track.id]));')
    # Display aliases only: never change field keys, stored values or sorting.
    s=s.replace('title:"Titolo"','title:"Release"').replace('album:"Release"','album:"Titolo"')
    s=s.replace('"Release: "+(detail.album','"Titolo: "+(detail.album')
    s=s.replace('"Senza release"','"Senza titolo"').replace('" release · "','" titoli · "').replace('"Release, etichetta, genere e anno','"Titolo, etichetta, genere e anno')
    s=replace_once(s,'    const navButtons=el("nav").querySelectorAll("button");','    const navButtons=el("nav").querySelectorAll("button");\n    if(navButtons[2]){for(const node of navButtons[2].childNodes){if(node.nodeType===3&&node.textContent.includes("Release"))node.textContent=node.textContent.replace("Release","Titoli");else if(node.nodeType===1&&node.tagName==="SPAN"&&node.textContent.trim()==="Release")node.textContent="Titoli";}}')
    start=s.index('    function editTrackMetadata(ids, track){')
    end=s.index('    function libraryMaintenance(){',start)
    s=s[:start]+r"""    async function editTrackMetadata(ids, track){
        if(document.querySelector("dialog[open][data-library-dialog='metadata-editor']"))return;
        const dialog=document.createElement("dialog");dialog.dataset.libraryDialog="metadata-editor";
        dialog.style.cssText="width:min(630px,88vw);max-height:85vh;overflow:auto";
        const heading=document.createElement("h3");heading.textContent="Modifica metadati · "+ids.length+" brani";
        const explanation=document.createElement("p");explanation.textContent="Caricamento campi…";
        const label=document.createElement("label"),missing=document.createElement("input");missing.type="checkbox";missing.checked=false;missing.setAttribute("aria-label","Compila solo campi mancanti");label.append(missing,document.createTextNode(" Compila solo campi mancanti"));
        const body=document.createElement("div");
        const status=document.createElement("p");status.setAttribute("role","status");
        const controls=document.createElement("div");controls.className="actions";
        const save=document.createElement("button"),close=document.createElement("button");save.textContent="Salva";save.disabled=true;close.textContent="Chiudi";close.onclick=()=>dialog.close();controls.append(save,close);
        dialog.append(heading,label,explanation,body,status,controls);
        let busy=false, openMenu=null;
        dialog.addEventListener("cancel",e=>{if(busy||openMenu){e.preventDefault();if(openMenu)openMenu();}});
        dialog.addEventListener("close",()=>{if(openMenu)openMenu();dialog.remove();},{once:true});document.body.append(dialog);dialog.showModal();
        let stats;
        try{stats=await api.library_manage("metadata_editor_fields",[ids]);}catch(e){status.textContent=e.message;return;}
        if(!dialog.open)return;
        const fields=[];
        for(const [key,name] of [["title","Release"],["artist","Artista"],["album","Titolo"],["label","Etichetta"],["genre","Genere"],["year","Anno"]]){
            const row=document.createElement("div");row.className="metadata-edit-row";
            const caption=document.createElement("label"),check=document.createElement("input");check.type="checkbox";
            check.title="Blocca "+name;check.setAttribute("aria-label",check.title);
            caption.append(check,document.createTextNode(" "+name));
            const count=document.createElement("small");caption.append(count);
            const area=document.createElement("div");area.className="metadata-edit-area";
            const line=document.createElement("div");line.className="metadata-edit-line";
            const input=document.createElement("input");input.type="text";input.maxLength=key==="year"?4:4096;input.value=stats[key].value??"";input.setAttribute("aria-label",name);
            const toggle=document.createElement("button");toggle.type="button";toggle.textContent="⌄";toggle.title="Valori già presenti: "+name;toggle.setAttribute("aria-label",toggle.title);toggle.setAttribute("aria-expanded","false");
            line.append(input,toggle);area.append(line);row.append(caption,area);body.append(row);
            const field={key,check,input,toggle,count,missingCount:stats[key].missing,initial:input.value,dirty:false};fields.push(field);
            input.oninput=()=>{field.dirty=true;};
            check.onchange=()=>{if(check.checked){input.value=field.initial;field.dirty=false;}sync();if(!input.disabled)input.focus();};
            let menuClose=null;
            toggle.onclick=()=>{
                if(menuClose){menuClose();return;}
                if(openMenu)openMenu();
                const menu=document.createElement("div");menu.className="metadata-suggestions";
                const search=document.createElement("input");search.type="search";search.placeholder="Cerca "+name.toLowerCase()+"…";search.setAttribute("aria-label",search.placeholder);
                const list=document.createElement("div");list.className="metadata-suggestion-list";
                menu.append(search,list);area.append(menu);toggle.setAttribute("aria-expanded","true");
                let request=0,timer;
                const outside=e=>{if(!area.contains(e.target))dismiss();};
                const keyboard=e=>{if(e.key==="Escape"){e.preventDefault();e.stopPropagation();dismiss();toggle.focus();}};
                function dismiss(){++request;clearTimeout(timer);menu.remove();toggle.setAttribute("aria-expanded","false");document.removeEventListener("pointerdown",outside,true);menu.removeEventListener("keydown",keyboard);if(openMenu===dismiss)openMenu=null;menuClose=null;}
                openMenu=menuClose=dismiss;
                async function load(){
                    const seq=++request;list.textContent="Ricerca…";
                    try{
                        const result=await api.library_manage("metadata_suggestions",[key,search.value]);
                        if(seq!==request||!menu.isConnected)return;
                        list.replaceChildren();
                        for(const value of result.items){
                            const b=document.createElement("button");b.type="button";b.textContent=value;b.title=value;
                            b.onclick=()=>{input.value=value;field.dirty=true;dismiss();input.focus();};list.append(b);
                        }
                        if(!result.items.length)list.textContent="Nessun valore. Puoi scriverne uno nuovo.";
                        if(result.more){const hint=document.createElement("small");hint.textContent="Affina la ricerca per altri risultati.";list.append(hint);}
                    }catch(e){if(seq===request)list.textContent=e.message;}
                }
                search.oninput=()=>{++request;clearTimeout(timer);timer=setTimeout(load,160);};
                search.onkeydown=e=>{if(e.key==="ArrowDown"){e.preventDefault();list.querySelector("button")?.focus();}else if(e.key==="Enter"){e.preventDefault();list.querySelector("button")?.click();}};
                document.addEventListener("pointerdown",outside,true);menu.addEventListener("keydown",keyboard);search.focus();load();
            };
        }
        function sync(){
            if(openMenu)openMenu();
            explanation.textContent=missing.checked?"Compila solo i valori mancanti. Spunta un campo per bloccarlo.":"I campi sono modificabili. Spunta un campo per bloccarlo. Release modifica il nome del file; Titolo e Artista aggiornano i tag audio.";
            for(const f of fields){
                f.check.disabled=busy;
                f.input.disabled=f.toggle.disabled=busy||f.check.checked||(missing.checked&&!f.missingCount);
                f.count.textContent=f.check.checked?" · bloccato":missing.checked?(f.missingCount?" · "+f.missingCount+" mancanti":" · già compilato"):"";
            }
            missing.disabled=busy;save.disabled=close.disabled=busy;
        }
        missing.onchange=sync;sync();
        save.onclick=async()=>{
            const changes={};
            for(const f of fields){
                if(f.check.checked||!f.dirty||(missing.checked&&!f.missingCount))continue;
                const v=f.input.value.trim();
                if(v===f.initial.trim()&&ids.length===1)continue;
                if(!v&&!f.initial.trim())continue;
                if(!v||(f.key==="year"&&!/^[1-9]\d{3}$/.test(v))){status.textContent="Inserisci un valore valido nei campi selezionati.";return;}
                changes[f.key]=f.key==="year"?Number(v):v;
            }
            if(!Object.keys(changes).length){status.textContent="Inserisci almeno un valore da salvare.";return;}
            if(Object.hasOwn(changes,"title")&&!confirm("Release modificherà il nome dei file interessati, mantenendo cartella ed estensione. Continuare?"))return;
            if(!missing.checked&&ids.length>1&&!confirm("Sostituire i campi selezionati su "+ids.length+" brani?"))return;
            busy=true;sync();status.textContent="Salvataggio…";
            try{const result=await api.library_manage("edit",[ids,changes,missing.checked]);dialog.close();await refreshFilterOptions();await refresh(track.id);el("count").textContent+=" · Metadati aggiornati: "+result.updated+" brani, "+result.fields+" campi";}
            catch(e){status.textContent=e.message;}finally{busy=false;if(dialog.open)sync();}
        };
    }
    function installResizableColumns(){
        const headers=[...el("head").querySelectorAll("th")],table=el("head").closest("table");
        if(headers.length!==11||!table)return;
        headers[1].textContent="Release";headers[3].textContent="Titolo";
        const names=["#","Release","Artista","Titolo","Etichetta","Genere","BPM","Key","Preferiti","Rating","Anno"];
        const original=headers.map((_,i)=>i),headerRow=headers[0].parentElement;
        const storageKey="audiostudio.library.columns.v106";
        const maxWidth=100000;
        const nativePreferences=window.audioSuiteColumns;
        let order=original.slice(),hidden=new Set(),widths=null,dragged=null,loading=!!nativePreferences;
        let localSaved=false;
        const validWidths=a=>Array.isArray(a)&&a.length===11&&a.every(n=>Number.isFinite(n)&&n>=28&&n<=maxWidth);
        const validOrder=a=>Array.isArray(a)&&a.length===11&&new Set(a).size===11&&a.every(n=>original.includes(n));
        function restore(saved){
            if(!saved||!validOrder(saved.order)||!Array.isArray(saved.hidden)||!saved.hidden.every(n=>original.includes(n))||new Set(saved.hidden).size>=11||!(saved.widths===null||validWidths(saved.widths)))return false;
            order=saved.order.slice();hidden=new Set(saved.hidden);widths=saved.widths===null?null:saved.widths.slice();return true;
        }
        try{
            localSaved=restore(JSON.parse(localStorage.getItem(storageKey)));
            if(!localSaved){
                const previous=JSON.parse(localStorage.getItem("audiostudio.library.columns.v104"));
                if(validWidths(previous)){widths=previous.slice();localSaved=true;}
            }
        }catch(_){}
        const button=document.createElement("button");
        button.type="button";button.className="column-settings-button";button.textContent="Colonne";button.title="Mostra, nascondi e ordina le colonne";
        button.setAttribute("aria-label",button.title);el("filters").append(button);
        function active(){
            const first=el("rows").firstElementChild;
            return !loading&&!sidebarSection&&!document.body.classList.contains("immersive")&&(!first||first.children.length===11);
        }
        function setCells(container,cells,sequence,hide){
            if(sequence.some((id,pos)=>container.children[pos]!==cells[id])){
                sequence.forEach(id=>container.append(cells[id]));
            }
            cells.forEach((c,i)=>{c.style.display=hide.has(i)?"none":"";});
        }
        function cellsOf(row){
            if(row.children.length!==11)return null;
            if(!row._audioColumnCells){
                row._audioColumnCells=[...row.children];
                row._audioColumnCells.forEach((c,i)=>c.dataset.columnId=String(i));
            }
            return row._audioColumnCells;
        }
        function apply(){
            const enabled=active(),sequence=enabled?order:original,hide=enabled?hidden:new Set();
            button.disabled=!enabled;
            table.classList.toggle("resize-columns",enabled);
            setCells(headerRow,headers,sequence,hide);
            if(enabled){
                for(const row of el("rows").children){
                    const cells=cellsOf(row);
                    if(cells)setCells(row,cells,sequence,hide);
                }
            }
            if(enabled&&widths){
                table.style.width=order.filter(id=>!hidden.has(id)).reduce((sum,id)=>sum+widths[id],0)+"px";
                table.style.minWidth="0";table.style.tableLayout="fixed";
                headers.forEach((th,i)=>th.style.width=widths[i]+"px");
            }else{
                for(const key of ["width","minWidth","tableLayout"])table.style[key]="";
                headers.forEach(th=>th.style.width="");
            }
            headers.forEach(th=>th.draggable=enabled);
        }
        function capture(){
            if(!widths)widths=headers.map(th=>Math.max(28,Math.round(th.getBoundingClientRect().width)));
        }
        function persist(){
            const prefs={order:order.slice(),hidden:[...hidden],widths:widths&&widths.slice()};
            try{localStorage.setItem(storageKey,JSON.stringify(prefs));}catch(_){}
            if(nativePreferences)nativePreferences.save(prefs).catch(e=>{el("count").textContent="Salvataggio colonne non riuscito: "+e.message;});
        }
        function changeOrder(from,to,after=false){
            if(from===to)return;
            capture();
            order=order.filter(id=>id!==from);
            order.splice(order.indexOf(to)+(after?1:0),0,from);
            apply();persist();
        }
        function reset(){
            order=original.slice();hidden.clear();widths=null;apply();
            try{localStorage.removeItem(storageKey);localStorage.removeItem("audiostudio.library.columns.v104");}catch(_){}
            persist();
        }
        const context=document.createElement("canvas").getContext("2d");
        const px=v=>parseFloat(v)||0;
        function measuredText(node){
            const style=getComputedStyle(node),text=node.textContent||"";
            context.font=[style.fontStyle,style.fontWeight,style.fontSize,style.fontFamily].join(" ");
            return context.measureText(text).width+Math.max(0,text.length-1)*px(style.letterSpacing);
        }
        function cellWidth(cell,isHeader){
            const style=getComputedStyle(cell);
            let w=px(style.paddingLeft)+px(style.paddingRight)+px(style.borderLeftWidth)+px(style.borderRightWidth);
            const wrap=cell.querySelector(".trackcell");
            if(wrap){
                const span=wrap.querySelector("span"),img=wrap.querySelector("img");
                w+=span?measuredText(span):measuredText(wrap);
                if(img)w+=img.getBoundingClientRect().width||px(getComputedStyle(img).width)||28;
                w+=px(getComputedStyle(wrap).gap);
            }else w+=measuredText(cell);
            return w+(isHeader?12:6);
        }
        function fit(id){
            if(!active()||hidden.has(id))return;
            capture();
            let width=cellWidth(headers[id],true);
            for(const row of el("rows").children){
                const cells=cellsOf(row);
                if(cells)width=Math.max(width,cellWidth(cells[id],false));
            }
            widths[id]=Math.max(id===0?28:45,Math.min(maxWidth,Math.ceil(width)));
            apply();persist();
        }
        function settings(){
            if(!active()||document.querySelector("dialog[data-library-dialog='columns']"))return;
            const dialog=document.createElement("dialog");dialog.dataset.libraryDialog="columns";dialog.className="column-settings";
            const heading=document.createElement("h3");heading.textContent="Colonne";
            const list=document.createElement("div");list.className="column-settings-list";
            const footer=document.createElement("div");footer.className="actions";
            const resetButton=document.createElement("button");resetButton.textContent="Ripristina vista";resetButton.onclick=()=>{reset();render();};
            const close=document.createElement("button");close.textContent="Chiudi";close.onclick=()=>dialog.close();
            footer.append(resetButton,close);dialog.append(heading,list,footer);
            function render(focusId){
                list.replaceChildren();
                for(const [position,id] of order.entries()){
                    const row=document.createElement("div");row.className="column-settings-row";row.dataset.columnId=String(id);
                    const label=document.createElement("label"),check=document.createElement("input");
                    check.type="checkbox";check.checked=!hidden.has(id);check.disabled=check.checked&&hidden.size===10;
                    check.onchange=()=>{
                        capture();
                        if(check.checked)hidden.delete(id);else if(hidden.size<10)hidden.add(id);
                        apply();persist();render(id);
                    };
                    label.append(check,document.createTextNode(" "+names[id]));
                    const move=(delta,symbol,description)=>{
                        const b=document.createElement("button");b.type="button";b.textContent=symbol;b.title=description+" "+names[id];b.setAttribute("aria-label",b.title);
                        b.disabled=position+delta<0||position+delta>=order.length;
                        b.onclick=()=>{changeOrder(id,order[position+delta],delta>0);render(id);};
                        return b;
                    };
                    row.append(label,move(-1,"↑","Sposta prima"),move(1,"↓","Sposta dopo"));list.append(row);
                }
                if(focusId!==undefined)list.querySelector('[data-column-id="'+focusId+'"] input')?.focus();
            }
            render();document.body.append(dialog);dialog.addEventListener("close",()=>{dialog.remove();button.focus();},{once:true});dialog.showModal();
        }
        button.onclick=settings;
        headers.forEach((th,id)=>{
            th.dataset.columnId=String(id);th.style.position="relative";
            th.title="Trascina per spostare la colonna · clic destro per le impostazioni";
            th.oncontextmenu=e=>{if(active()){e.preventDefault();settings();}};
            th.ondragstart=e=>{
                if(!active()||e.target.closest(".column-grip")){e.preventDefault();return;}
                capture();dragged=id;e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain",String(id));
            };
            th.ondragover=e=>{
                if(dragged===null||dragged===id)return;
                e.preventDefault();e.dataTransfer.dropEffect="move";
                th.classList.add("column-drop-target");
            };
            th.ondragleave=()=>th.classList.remove("column-drop-target");
            th.ondrop=e=>{
                th.classList.remove("column-drop-target");
                if(dragged===null)return;
                e.preventDefault();e.stopPropagation();
                const rect=th.getBoundingClientRect();changeOrder(dragged,id,e.clientX>rect.left+rect.width/2);
                dragged=null;
            };
            th.ondragend=()=>{dragged=null;headers.forEach(h=>h.classList.remove("column-drop-target"));};
            const grip=document.createElement("span");grip.className="column-grip";grip.tabIndex=0;grip.draggable=false;
            grip.setAttribute("role","separator");grip.setAttribute("aria-orientation","vertical");grip.setAttribute("aria-label","Larghezza colonna "+names[id]);
            grip.title="Trascina per ridimensionare · doppio clic per adattare al contenuto";
            grip.onclick=e=>e.stopPropagation();
            grip.ondblclick=e=>{e.preventDefault();e.stopPropagation();fit(id);};
            grip.onpointerdown=e=>{
                if(!active()||e.button!==0)return;
                e.preventDefault();e.stopPropagation();capture();
                const x=e.clientX,start=widths[id];grip.setPointerCapture(e.pointerId);
                grip.onpointermove=ev=>{widths[id]=Math.max(id===0?28:45,Math.min(maxWidth,start+ev.clientX-x));apply();};
                const end=()=>{grip.onpointermove=null;persist();};
                grip.onpointerup=end;grip.onlostpointercapture=end;grip.onpointercancel=end;
            };
            grip.onkeydown=e=>{
                if(!active())return;
                if(e.key==="Enter"){e.preventDefault();e.stopPropagation();fit(id);}
                else if(e.key==="ArrowLeft"||e.key==="ArrowRight"){e.preventDefault();e.stopPropagation();capture();widths[id]=Math.max(id===0?28:45,Math.min(maxWidth,widths[id]+(e.key==="ArrowLeft"?-12:12)));apply();persist();}
            };
            th.append(grip);
        });
        new MutationObserver(apply).observe(el("rows"),{childList:true});
        new MutationObserver(apply).observe(document.body,{attributes:true,attributeFilter:["class"]});
        apply();
        if(nativePreferences)nativePreferences.load().then(saved=>{
            if(saved!==null&&!restore(saved))throw Error("Preferenze colonne non valide");
            if(saved===null&&localSaved)persist();
        }).catch(e=>{el("count").textContent="Lettura preferenze colonne non riuscita: "+e.message;}).finally(()=>{loading=false;apply();});
    }
"""+s[end:]
    s=replace_once(s,'    el("head").querySelectorAll("th").forEach((th,i)=>{if(keys[i])th.onclick=()=>{descending=sort===keys[i]?!descending:false;sort=keys[i];offset=0;refresh();};});','    el("head").querySelectorAll("th").forEach((th,i)=>{if(keys[i])th.onclick=()=>{descending=sort===keys[i]?!descending:false;sort=keys[i];offset=0;refresh();};});\n    installResizableColumns();')
    s=s.replace("Controlla solo i dati mancanti, senza modificare i file audio.","Completa i dati mancanti e li salva nei tag dei file audio.")

    start=s.index('    function renderEnrichment(state){')
    end=s.index('    async function pollEnrichment()',start)
    s=s[:start]+'''
    function renderEnrichment(state){
        enrichmentState=state;
        const label=state.paused?"In pausa":state.current?"Analisi locale in corso · "+state.current.title:"In attesa di nuovi brani";
        enrichmentButton.textContent=label;
        const d=document.querySelector('[data-library-dialog="discogs"]');
        if(d){
            d.querySelector("[data-enrichment-status]").textContent=label;
            d.querySelector("[data-pause-toggle]").textContent=state.paused?"Riprendi":"Metti in pausa";
        }
    }
'''+s[end:]
    start=s.index('    function discogsSettings(){')
    end=s.index('    // The static design groups',start)
    s=s[:start]+'''
    function discogsSettings(){
        const d=document.createElement("dialog");d.dataset.libraryDialog="discogs";
        const title=document.createElement("h3");title.textContent="Analisi e metadati";
        const help=document.createElement("p");help.textContent="Copertine locali, BPM e tonalità locali. Per i dati mancanti Analizza consulta Beatport e richiede conferma.";
        const status=document.createElement("p");status.dataset.enrichmentStatus="";
        const pause=document.createElement("button");pause.dataset.pauseToggle="";pause.textContent="Metti in pausa";
        pause.onclick=async()=>{try{renderEnrichment(await api.library_enrichment_configure(!enrichmentState?.paused,null,false,null,null));}catch(e){status.textContent=e.message;}};
        const retry=document.createElement("button");retry.textContent="Riprova dati mancanti";retry.onclick=()=>{d.close();libraryScanDialog();};
        const close=document.createElement("button");close.textContent="Chiudi";close.onclick=()=>d.close();
        const keyboard=document.createElement("button");keyboard.textContent="Scorciatoie da tastiera · F1";keyboard.onclick=()=>{d.close();shortcutHelp();};
        d.append(title,help,status,pause,retry,keyboard,close);document.body.append(d);d.addEventListener("close",()=>d.remove(),{once:true});d.showModal();if(enrichmentState)renderEnrichment(enrichmentState);else pollEnrichment();
    }
'''+s[end:]
    s=replace_once(s,"releases.size < 7","releases.size < 5")
    # The static preview contains a decorative heart and legacy span handlers.
    # Retain the five actual controls and wire them to the existing native player.
    icons = {
        "play": '<path d="M8 5l12 7-12 7z" fill="currentColor" stroke="none"/>',
        "pause": '<path d="M9 5v14M15 5v14" stroke-width="2.6"/>',
        "prev": '<path d="M5 5v14"/><path d="M18 5L7 12l11 7z" fill="currentColor" stroke="none"/>',
        "next": '<path d="M19 5v14"/><path d="M6 5l11 7-11 7z" fill="currentColor" stroke="none"/>',
        "shuffle": '<path d="M3 6h2c3.5 0 5 5 8 9 2 3 3.5 3 6 3h2m-4-4 4 4-4 4M3 18h2c2.4 0 4-2.5 5.2-4.1M13 8c2-2 3.6-2 6-2h2m-4-4 4 4-4 4"/>',
        "repeat": '<path d="M20 7H7a4 4 0 0 0-4 4m13-8 4 4-4 4M4 17h13a4 4 0 0 0 4-4m-13 8-4-4 4-4"/>',
        "volume": '<path d="M3 9h4l5-4v14l-5-4H3zM15 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/>',
        "home": '<path d="M3 10.5 12 3l9 7.5M5 9v12h14V9M9 21v-7h6v7"/>',
        "details": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
        "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4m0-14.2-1.4 1.4M6.3 17.7l-1.4 1.4"/>',
        "moon": '<path d="M20.9 14.2A9 9 0 0 1 9.8 3.1a9 9 0 1 0 11.1 11.1z"/>',
        # Original Fragmentation mark, adapted only in scale and stroke for the sidebar.
        "fragmentation": '<g transform="translate(12 12) scale(.205)" stroke-width="6.3" stroke-linecap="butt"><circle r="45" stroke-dasharray="73 15 92 20 64 19"/><path d="M-34 -28 L28 34 M-44 -5 L8 47 M-8 -44 L43 7" stroke-dasharray="32 9 23 10"/></g>',
        "dj-set": '<path d="M4.5 3v5.5m0 4v8.5M12 3v11.5m0 4v2.5M19.5 3v7.5m0 4v6.5"/><circle cx="4.5" cy="10.5" r="2"/><circle cx="12" cy="16.5" r="2"/><circle cx="19.5" cy="12.5" r="2"/>',
        "revelation": '<path d="M12 3 22 20H2Z"/>',
        "timeless": '<path d="M12 12c-2.7-3.1-4-5-6.1-5a5 5 0 1 0 0 10c2.1 0 3.4-1.9 6.1-5s4-5 6.1-5a5 5 0 1 1 0 10c-2.1 0-3.4-1.9-6.1-5Z"/>',
        "radio": '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M6 11v1a6 6 0 0 0 12 0v-1M12 18v3m-3 0h6M5 4a8 8 0 0 0-2 5m16-5a8 8 0 0 1 2 5"/>',
    }
    icon_source = """
const carbonGlyphs=GLYPHS;
function carbonGlyph(name){return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+carbonGlyphs[name]+'</svg>';}
function setCarbonGlyph(button,name){if(button&&button.dataset.glyph!==name){button.innerHTML=carbonGlyph(name);button.dataset.glyph=name;}}
function installSidebarGlyphs(list){
    const marks={"fragmentation":"fragmentation","dj set":"dj-set","radio shows":"radio","revelation":"revelation","timeless":"timeless"};
    for(const button of list.querySelectorAll("button")){
        const label=(button.querySelector(":scope > span")||button).textContent.trim().toLowerCase();
        if(!Object.prototype.hasOwnProperty.call(marks,label))continue;
        const mark=marks[label];
        const old=button.querySelector("svg");
        if(old)old.outerHTML=carbonGlyph(mark);
        else{
            const span=document.createElement("span");
            span.innerHTML=carbonGlyph(mark);
            // Preserve text, counters, state and all event handlers of the original button.
            for(const node of [...button.childNodes])if(node.nodeType===3)span.append(node);
            button.prepend(span);
        }
        button.dataset.brandIcon=mark;
    }
}
function installThemeToggle(header){
    const button=document.createElement("button");
    button.type="button";button.className="library-theme-toggle";
    const sync=()=>{
        const isLight=document.documentElement.dataset.carbonTheme==="light";
        setCarbonGlyph(button,isLight?"moon":"sun");
        button.title=isLight?"Tema scuro":"Tema chiaro";
        button.setAttribute("aria-label",button.title);
    };
    button.onclick=()=>window.audioSuiteToggleTheme?.();
    header.append(button);sync();
    new MutationObserver(sync).observe(document.documentElement,{attributes:true,attributeFilter:["data-carbon-theme"]});
}
function installDetailsToggle(container){
    const panel=document.querySelector("#shell > article");
    if(!panel)return;
    panel.id="library-details-panel";
    const toggle=document.createElement("button");
    toggle.type="button";toggle.className="library-details-toggle";
    toggle.innerHTML=carbonGlyph("details");
    toggle.setAttribute("aria-controls",panel.id);
    // Precision starts with the inspector closed, as in the original UI.
    // Hybrid and Immersive preserve their existing defaults and user choice.
    const states={precision:false,immersive:true,hybrid:true};
    const mode=()=>["precision","immersive","hybrid"].find(m=>document.body.classList.contains(m))||"hybrid";
    const sync=()=>{
        const visible=states[mode()];
        document.documentElement.dataset.detailsPanel=visible?"open":"closed";
        toggle.setAttribute("aria-expanded",String(visible));
        toggle.classList.toggle("on",visible);
        toggle.title=visible?"Nascondi pannello dettagli":"Mostra pannello dettagli";
        toggle.setAttribute("aria-label",toggle.title);
    };
    toggle.onclick=()=>{const m=mode();states[m]=!states[m];sync();};
    container.append(toggle);
    sync();
    new MutationObserver(sync).observe(document.body,{attributes:true,attributeFilter:["class"]});
}
function prepareCarbonPlayer(){
    const foot=document.querySelector("footer");
    foot.querySelector(':scope > button[title="Preferiti"]')?.remove();
    const labels={shuffle:"Riproduzione casuale",prev:"Brano precedente",play:"Riproduci / Pausa",next:"Brano successivo",repeat:"Ripeti coda"};
    for(const [id,label] of Object.entries(labels)){
        const button=document.getElementById(id);
        if(button){setCarbonGlyph(button,id);button.title=label;button.setAttribute("aria-label",label);}
    }
    const volume=foot.querySelector(".volume");
    const symbol=volume?.querySelector("svg");
    if(symbol)symbol.outerHTML=carbonGlyph("volume");
    volume?.querySelector("input")?.setAttribute("aria-label","Volume");
}
""".replace("GLYPHS",json.dumps(icons))
    s=icon_source+s
    s=replace_once(s,'    function episodeArchive(kind){','    installSidebarGlyphs(el("lists"));\n    function episodeArchive(kind){')
    s=replace_once(s,'    // Drop the standalone mock data before the asynchronous native bridge starts.','    prepareCarbonPlayer();\n    // Drop the standalone mock data before the asynchronous native bridge starts.')
    s=replace_once(s,'el("play").textContent=state.playing||state.pending?"Ⅱ":"▶";','setCarbonGlyph(el("play"),state.playing||state.pending?"pause":"play");')
    s=replace_once(s,'const repeatControl=[...document.querySelectorAll("footer > span")].find(x=>x.textContent.trim()==="↻");','const repeatControl=el("repeat");\n    const shuffleControl=el("shuffle");')
    s=replace_once(s,'if(repeatControl)repeatControl.title="Ripeti coda · Shuffle "+(shuffle?"attivo":"disattivo")+" (clic destro)";','if(shuffleControl){shuffleControl.setAttribute("aria-pressed",String(shuffle));shuffleControl.classList.toggle("on",shuffle);}')
    s=replace_once(s,'repeatControl.onclick=()=>{repeat=!repeat;repeatControl.setAttribute("aria-pressed",String(repeat));repeatControl.style.color=repeat?"#D4AA70":"";updateQueueControls();};','repeatControl.disabled=false;repeatControl.onclick=()=>{repeat=!repeat;repeatControl.setAttribute("aria-pressed",String(repeat));repeatControl.classList.toggle("on",repeat);updateQueueControls();};')
    s=replace_once(s,'        repeatControl.oncontextmenu=e=>{e.preventDefault();shuffleToggle();};\n        repeatControl.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();repeatControl.click();}};','')
    s=replace_once(s,'    el("play").onclick=async()=>{try{renderPlayback(await api.library_playback_toggle());}catch(e){el("count").textContent=e.message;}};','    if(shuffleControl){shuffleControl.disabled=false;shuffleControl.setAttribute("aria-pressed","false");shuffleControl.onclick=shuffleToggle;}\n    updateQueueControls();\n    el("play").onclick=async()=>{try{renderPlayback(await api.library_playback_toggle());}catch(e){el("count").textContent=e.message;}};')
    # Report import results without interrupting the workflow.
    s=replace_once(s,'''            alert("Importazione completata: " + totals.added + " aggiunti, " +
                totals.updated + " aggiornati, " + totals.unchanged + " invariati, " +
                totals.errors + " errori, " + totals.duplicates + " possibili duplicati.");''','''            document.getElementById("library-import-toast")?.remove();
            const toast=document.createElement("div");toast.id="library-import-toast";
            toast.setAttribute("role","status");toast.setAttribute("aria-live","polite");
            toast.style.cssText="position:fixed;bottom:104px;right:24px;z-index:3000;max-width:min(420px,calc(100vw - 48px));padding:10px 16px;border:1px solid var(--line);border-left:3px solid var(--champagne);background:var(--surface);color:var(--text-color);border-radius:6px;box-shadow:0 6px 18px #0003;pointer-events:none";
            toast.textContent="Importazione completata · "+totals.added+" aggiunti · "+totals.updated+" aggiornati · "+totals.unchanged+" invariati"+(totals.errors?" · "+totals.errors+" errori":"")+(totals.duplicates?" · "+totals.duplicates+" possibili duplicati":"");
            el("count").title=toast.textContent;document.body.append(toast);
            setTimeout(()=>toast.remove(),totals.errors?9000:4500);''')
    # A document-level palette flag survives mode switches and Home navigation.
    css += '\n.resize-columns .column-grip{display:block}\n.column-grip{display:none;position:absolute;right:0;top:0;bottom:0;width:9px;cursor:col-resize;touch-action:none;z-index:2}\n.column-grip:hover,.column-grip:focus{background:var(--champagne);opacity:.65}\n.resize-columns th{box-sizing:border-box;padding-right:12px!important}\n.metadata-edit-row{display:grid;grid-template-columns:minmax(135px,1fr) minmax(0,2fr);gap:12px;align-items:start;padding:7px 0;border-bottom:1px solid var(--line)}\n.metadata-edit-row>label{padding-top:9px}\n.metadata-edit-row small{font-size:11px;color:var(--muted)}\n.metadata-edit-line{display:flex;align-items:center;gap:5px}\n.metadata-edit-line input,.metadata-edit-area input[type=search]{flex:1;min-width:0;width:100%;box-sizing:border-box}\n.metadata-edit-line button{width:35px;flex:none;margin:0!important}\n.metadata-edit-line input:disabled{opacity:.65}\n.metadata-suggestions{margin-top:4px;padding:6px;border:1px solid var(--line);border-radius:6px;background:var(--surface)}\n.metadata-suggestion-list{max-height:180px;overflow:auto;display:flex;flex-direction:column;gap:2px}\n.metadata-suggestion-list button{text-align:left;justify-content:flex-start;white-space:normal;overflow-wrap:anywhere;margin:0!important}\n'
    css=css.replace('td:nth-last-child(2),tbody tr.selected td:nth-last-child(2)','td[data-column-id="9"],tbody tr.selected td[data-column-id="9"]')
    css += '\n.column-settings-button{font-size:13px!important;white-space:nowrap}\n.column-settings{width:min(440px,85vw)}\n.column-settings-list{display:flex;flex-direction:column;gap:3px;margin:12px 0}\n.column-settings-row{display:flex;align-items:center;gap:4px;border-bottom:1px solid var(--line);padding:2px 0}\n.column-settings-row label{flex:1;display:flex;align-items:center;gap:5px}\n.column-settings-row button{min-width:34px;padding:4px 8px!important;margin:2px!important}\n.resize-columns th[draggable=true]{cursor:grab;user-select:none}\n.resize-columns th.column-drop-target{box-shadow:inset 2px 0 var(--champagne);background:var(--surface)}\n.resize-columns th .column-grip{cursor:col-resize}\n'
    styling = ("@font-face{font-family:Jost;src:url(data:font/ttf;base64,"+font_data+") format('truetype');}" if font_data else "")+css
    s+= "\n;(()=>{const style=document.createElement('style');style.textContent="+json.dumps(styling)+";document.head.append(style);document.documentElement.dataset.carbonTheme="+json.dumps("light" if light else "dark")+";const h=document.querySelector('header');const home=document.createElement('button');home.className='suite-home';home.innerHTML=carbonGlyph('home');home.title='Torna alla Home';home.setAttribute('aria-label','Torna alla Home');home.onclick=()=>window.audioSuiteHome?.();h.querySelector('.brand').after(home);installThemeToggle(h);const modes=h.querySelector('.modes');const main=document.querySelector('#shell main');if(modes&&main){const r=document.createElement('div');r.className='library-heading';const t=document.createElement('span');t.textContent='Libreria';const controls=document.createElement('div');controls.className='library-view-controls';controls.append(modes);r.append(t,controls);main.prepend(r);installDetailsToggle(controls);}})();"
    return s
