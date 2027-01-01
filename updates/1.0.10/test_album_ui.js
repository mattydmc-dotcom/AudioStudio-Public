const fs=require("fs"),os=require("os"),path=require("path"),assert=require("assert/strict");
const {pathToFileURL}=require("url");
const {chromium}=require("playwright-core");
(async()=>{
 const source=fs.readFileSync(process.argv[2],"utf8");
 const start=source.indexOf("    function installAlbumArchive(){"),end=source.indexOf("    albumArchive=installAlbumArchive();",start);
 assert(start>=0&&end>start);
 const css=JSON.parse(source.match(/const style=document.createElement\('style'\);style.textContent=("(?:[^"\\]|\\.)*");document.head.append\(style\)/)[1]);
 const temp=fs.mkdtempSync(path.join(os.tmpdir(),"as-albums-"));
 const fixture=path.join(temp,"archive.html");
 const stub=`
 const el=id=>document.getElementById(id);
 let generation=0,sidebarSection=null,sectionFilters={},offset=0,shuffle=true,playbackId=null,playbackBusy=false,advancing=false,playbackSerial=0,playbackDuration=0,seekable=false,endedHandled=false,queue=[],queueContext=null,queueOffset=0,queueTotal=0,queueIndex=-1,shuffleReady=false;const timeLabel=null;const drawWave=()=>{},updateQueueControls=()=>{};
 const shuffleToggle=async()=>{shuffle=!shuffle};
 const clearResults=()=>{},refresh=async()=>{};
 const formatTime=ms=>Math.floor(ms/60000)+":"+String(Math.floor(ms/1000)%60).padStart(2,"0");
 function carbonGlyph(){return '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8" fill="none" stroke="currentColor"/></svg>';}
 window.records=[{id:"comp",kind:"compilation",title:"Compilation Test",artist:"Various",year:2026,label:"",genre:"",cover:null,discs:[{id:"c1",path:"/drive/Various.mp3",name:"Various.mp3",duration:120,available:true}]}];
 window.played=[];
 const playManualQueue=async(tracks,start)=>{window.played=tracks.map(t=>t.id);playbackId=tracks[start].id;queue=tracks};
 let nextId=0;
 const api={
  library_playback_stop:async()=>true,
  library_episode_pick:async(action)=>action==="album-discs"?["/drive/CD 1.mp3","/drive/Track 2.mp3"]:"/drive/cover.png",
  library_episode:async(action,args)=>{
   if(action==="album-list")return window.records.filter(a=>a.kind===args[0]).map(a=>({...a,discs:a.discs.length,has_cover:!!a.cover}));
   if(action==="album-details")return window.records.find(a=>a.id===args[0]);
   if(action==="album-cover")return null;
   if(action==="album-save"){const [kind,id,fields,paths,cover]=args;const identifier=id||"album"+(++nextId);const discs=paths.map((p,i)=>({id:"d"+i,path:p,name:p.split("/").pop(),duration:60,available:true}));window.records=window.records.filter(a=>a.id!==identifier);window.records.push({id:identifier,kind,...fields,discs,cover});return identifier;}
   if(action==="album-remove"){window.records=window.records.filter(a=>a.id!==args[0]);return true;}
   throw Error(action);
  }
 };
 `;
 fs.writeFileSync(fixture,'<!doctype html><meta charset="utf-8"><style>*{box-sizing:border-box}body{font:14px Arial}#shell{display:grid;height:calc(100vh - 100px)}#shell>main{overflow:auto}nav{display:flex;flex-direction:column}nav button{text-align:left}'+css+'</style><body class="hybrid"><header><input id="search" placeholder="Cerca nella libreria…"></header><div id="shell"><aside><nav id="nav"><button>Libreria</button></nav><nav id="lists"><button>Fragmentation</button><button>DJ Set</button><button>Radio Shows</button><button>Timeless</button><button>Revelation</button></nav></aside><main><div class="library-heading">Normal library</div></main><article>Normal inspector</article></div><footer><span id="title"></span><span id="artist"></span><img id="thumb"><button id="play"></button></footer><script>'+stub+source.slice(start,end)+'\nwindow.archive=installAlbumArchive();el("search").oninput=()=>window.archive.reload();</script>');
 const candidates=[process.env.CHROME_PATH,process.env.ProgramFiles&&path.join(process.env.ProgramFiles,"Google/Chrome/Application/chrome.exe"),process.env["ProgramFiles(x86)"]&&path.join(process.env["ProgramFiles(x86)"],"Microsoft/Edge/Application/msedge.exe"),"/usr/lib/chromium/chromium"].filter(Boolean);
 const executablePath=candidates.find(x=>fs.existsSync(x));assert(executablePath,"No installed Chromium/Edge");
 const browser=await chromium.launch({executablePath,headless:true,args:["--no-sandbox"]});
 try{
 const p=await browser.newPage({viewport:{width:1400,height:950}});
 const errors=[];p.on("pageerror",e=>errors.push(e.message));p.on("dialog",d=>d.accept());
 await p.goto(pathToFileURL(fixture).href);
 const button=name=>p.getByRole("button",{name,exact:true});
 await button("Album").click();
 await p.getByText("Nessun elemento nell’archivio.",{exact:true}).waitFor();
 assert.equal(await p.getByText("Normal library",{exact:true}).isVisible(),false);
 await button("+ Nuovo").click();await p.getByLabel("Nome",{exact:true}).fill("Double CD");
 await p.getByLabel("Artista",{exact:true}).fill("Artist");
 await button("+ Aggiungi CD o tracce…").click();
 await p.getByRole("button",{name:"Sposta prima Track 2.mp3",exact:true}).click();
 await button("Scegli copertina…").click();
 await button("Salva").click();
 await button("Riproduci tutto").waitFor();
 assert.deepEqual(await p.evaluate(()=>window.records.find(a=>a.kind==="album").discs.map(d=>d.name)),["Track 2.mp3","CD 1.mp3"]);
 assert.equal(await p.evaluate(()=>window.records.find(a=>a.kind==="album").cover),"/drive/cover.png");
 await button("Riproduci tutto").click();
 assert.deepEqual(await p.evaluate(()=>window.played),["album-disc:d0","album-disc:d1"]);
 await p.getByRole("button",{name:"Riproduci",exact:true}).nth(1).click();
 assert.deepEqual(await p.evaluate(()=>window.played),["album-disc:d1"]);
 await button("Elenco").click();assert.equal(await p.locator(".archive-list").count(),1);
 await button("Compilation").click();await button("Compilation Test").waitFor();assert.equal(await button("Double CD").count(),0);
 await button("Radio Shows").click();assert(await p.getByText("Normal library",{exact:true}).isVisible());
 await button("Album").click();await button("Double CD").click();await button("Modifica").click();
 await p.getByLabel("Nome",{exact:true}).fill("Updated Album");await button("Salva").click();await button("Updated Album").waitFor();
 await p.locator("#search").fill("No such album");await p.getByText("Nessun risultato.",{exact:true}).waitFor();
 await p.locator("#search").fill("");await button("Updated Album").waitFor();
 await p.evaluate(()=>document.documentElement.dataset.carbonTheme="light");
 assert(await p.locator(".archive-workspace").isVisible());
 await button("Rimuovi").click();await p.getByText("Nessun elemento nell’archivio.",{exact:true}).waitFor();
 assert.equal(await p.evaluate(()=>window.records.length),1);assert.deepEqual(errors,[]);
 console.log("Archive UI: distinct sections, multi-file creation, order, single/sequence playback, edit, search, removal and normal navigation passed.");
 }finally{await browser.close();fs.rmSync(temp,{recursive:true,force:true});}
})().catch(e=>{console.error(e);process.exit(1)});
