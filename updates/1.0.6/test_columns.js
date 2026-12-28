const fs=require("fs"),os=require("os"),path=require("path"),assert=require("assert/strict");
const {pathToFileURL}=require("url");
const {chromium}=require("playwright-core");
(async()=>{
 const source=fs.readFileSync(process.argv[2],"utf8");
 const start=source.indexOf("    function installResizableColumns(){"),end=source.indexOf('"""+s[end:]',start);
 assert(start>=0);
 const next=source.indexOf("    function libraryMaintenance(){",start);
 assert(next>start);
 const fn=source.slice(start,next);
 const css=JSON.parse(source.match(/const style=document.createElement\('style'\);style.textContent=("(?:[^"\\]|\\.)*");document.head.append\(style\)/)[1]);
 const temp=fs.mkdtempSync(path.join(os.tmpdir(),"as-columns-"));
 const fixture=path.join(temp,"columns.html");
 const long="A very long release name with additional information about the artist and the mix that must be entirely visible";
 const names=["#","Titolo","Artista","Release","Etichetta","Genere","BPM","Key","♡","Rating","Anno"];
 const header=names.map(v=>"<th>"+v+"</th>").join("");
 const row='<tr><td>1</td><td><div class="trackcell"><img style="width:28px;height:28px"><span>'+long+'</span></div></td><td>Artist</td><td>Short track</td><td>Label</td><td>Trance</td><td>138</td><td>8A</td><td>♡</td><td>★★★</td><td>2026</td></tr>';
 fs.writeFileSync(fixture,'<!doctype html><meta charset="utf-8"><style>*{box-sizing:border-box}body{font:14px Arial}main{overflow:auto}table{table-layout:fixed;width:100%;border-collapse:collapse}td,th{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}th{padding:5px 7px} .trackcell{display:flex;align-items:center;gap:7px}.trackcell img{flex:none}.trackcell span{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}'+css+'</style><body class="precision"><div id="shell"><aside></aside><main><div id="filters"></div><table><thead id="head"><tr>'+header+'</tr></thead><tbody id="rows">'+row+'</tbody></table></main></div><script>const el=id=>document.getElementById(id);let sidebarSection=null;window.sorted=-1;el("head").querySelectorAll("th").forEach((th,i)=>th.onclick=()=>window.sorted=i);'+fn+'\ninstallResizableColumns();window.group=()=>{sidebarSection="genre";el("rows").innerHTML="<tr><td>Trance</td><td>1</td></tr>"};window.tracks=()=>{sidebarSection=null;el("rows").innerHTML='+JSON.stringify(row)+'};</script>');
 const candidates=[process.env.CHROME_PATH,
 process.env.ProgramFiles&&path.join(process.env.ProgramFiles,"Google/Chrome/Application/chrome.exe"),
 process.env["ProgramFiles(x86)"]&&path.join(process.env["ProgramFiles(x86)"],"Microsoft/Edge/Application/msedge.exe"),
 "/usr/lib/chromium/chromium"].filter(Boolean);
 const executablePath=candidates.find(x=>fs.existsSync(x));
 assert(executablePath,"No installed Chromium/Edge for real UI test");
 const browser=await chromium.launch({executablePath,headless:true,args:["--no-sandbox"]});
 try{
 const p=await browser.newPage({viewport:{width:1500,height:950}});
 p.on("pageerror",err=>console.error("Page error:",err));
 await p.goto(pathToFileURL(fixture).href);
 const ids=()=>p.locator("th").evaluateAll(els=>els.map(e=>Number(e.dataset.columnId)));
 const widths=()=>p.locator("th").evaluateAll(els=>Object.fromEntries(els.map(e=>[e.dataset.columnId,e.getBoundingClientRect().width])));
 const release=p.locator('th[data-column-id="1"]');
 assert.equal(await release.innerText(),"Release");
 assert.equal(await p.locator('th[data-column-id="3"]').innerText(),"Titolo");
 await p.getByRole("separator",{name:"Larghezza colonna Release"}).dblclick();
 let sizes=await widths();
 assert(sizes[1]>500,"Autofit must expand the long text");
 const span=p.locator('.trackcell span');
 assert(await span.evaluate(e=>e.scrollWidth<=e.clientWidth+2),"Full release text must fit");
 const otherWidth=sizes[3];
 await p.getByRole("separator",{name:"Larghezza colonna Titolo"}).dblclick();
 sizes=await widths();assert(sizes[3]<otherWidth+40);
 assert(await span.evaluate(e=>e.scrollWidth<=e.clientWidth+2),"Fitting another column must retain prior width");
 await p.getByRole("button",{name:"Mostra, nascondi e ordina le colonne"}).click();
 await p.getByRole("checkbox",{name:"Genere",exact:true}).uncheck();
 await p.getByRole("button",{name:"Sposta prima Artista",exact:true}).click();
 await p.getByRole("button",{name:"Chiudi",exact:true}).click();
 assert.deepEqual((await ids()).slice(0,4),[0,2,1,3]);
 assert.equal(await p.locator('td[data-column-id="5"]').isVisible(),false);
 assert.deepEqual(await p.locator("#rows tr").first().locator("td").evaluateAll(els=>els.map(e=>Number(e.dataset.columnId))),await ids());
 await p.locator('th[data-column-id="2"]').click();assert.equal(await p.evaluate(()=>window.sorted),2,"Sorting remains bound to original data column");
 // Exercise native header drag/drop after moving columns through the menu.
 const sourceHeader=p.locator('th[data-column-id="3"]'),targetHeader=p.locator('th[data-column-id="2"]');
 await sourceHeader.dragTo(targetHeader,{targetPosition:{x:3,y:9}});
 assert.deepEqual((await ids()).slice(0,4),[0,3,2,1]);
 const saved=await ids();
 await p.reload();assert.deepEqual(await ids(),saved);assert.equal(await p.locator('td[data-column-id="5"]').isVisible(),false);
 await p.evaluate(()=>window.group());await p.waitForFunction(()=>document.querySelector("th[data-column-id='5']").style.display==="");
 assert.deepEqual(await ids(),Array.from({length:11},(_,i)=>i));
 await p.evaluate(()=>window.tracks());await p.waitForFunction(()=>document.querySelector("th[data-column-id='5']").style.display==="none");
 assert.deepEqual(await ids(),saved);
 await p.getByRole("button",{name:"Mostra, nascondi e ordina le colonne"}).click();
 await p.getByRole("button",{name:"Ripristina vista"}).click();
 await p.getByRole("button",{name:"Chiudi",exact:true}).click();
 assert.deepEqual(await ids(),Array.from({length:11},(_,i)=>i));assert.equal(await p.locator('td[data-column-id="5"]').isVisible(),true);
 console.log("Real browser: autofit, hidden columns, ordering, retained sort, drag/drop, persistence, group isolation and reset passed.");
 }finally{await browser.close();fs.rmSync(temp,{recursive:true,force:true});}
})().catch(e=>{console.error(e);process.exit(1)});
