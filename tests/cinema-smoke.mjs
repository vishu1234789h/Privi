// Real Chromium integration smoke test, no customer records or AI service calls.
import {chromium} from "playwright";
import assert from "node:assert/strict";
import {readFile,stat} from "node:fs/promises";
import {createServer} from "node:http";
import {resolve,extname,basename} from "node:path";
const root=resolve("public"),mime={".html":"text/html",".js":"application/javascript",".jpg":"image/jpeg",".webp":"image/webp",".png":"image/png",".json":"application/json",".svg":"image/svg+xml",".css":"text/css"};
const server=createServer(async(req,res)=>{
 try{
  const path=resolve(root,"."+new URL(req.url,"http://localhost").pathname);
  if(!path.startsWith(root+"/"))throw Error("Invalid path");
  const bytes=await readFile(path);res.writeHead(200,{"Content-Type":mime[extname(path)]||"application/octet-stream"});res.end(bytes);
 }catch{res.writeHead(404);res.end("Not found")}
});
await new Promise(r=>server.listen(0,"127.0.0.1",r));
const browser=await chromium.launch({headless:true,args:["--use-angle=swiftshader","--enable-unsafe-swiftshader","--autoplay-policy=no-user-gesture-required"]});
try{
 const page=await browser.newPage({viewport:{width:390,height:844}});
 const errors=[];page.on("pageerror",e=>errors.push(String(e)));
 page.on("dialog",d=>d.accept());
 await page.route("https://cdn.jsdelivr.net/npm/three@0.180.0/build/**",async route=>{
  const name=basename(new URL(route.request().url()).pathname);
  if(!/^three(?:\.module|\.core)?\.js$/.test(name))return route.abort();
  await route.fulfill({status:200,contentType:"application/javascript",headers:{"Access-Control-Allow-Origin":"*"},body:await readFile(resolve("node_modules/three/build",name),"utf8")});
 });
 await page.goto("http://127.0.0.1:"+server.address().port+"/film-studio.html");
 await page.locator("#title").fill("Integration test");
 await page.locator("#story").fill("Scene 1: Forest\nArjun: Hello, Meera.\nMeera: Hello, Arjun.");
 await page.locator("#analyse").click();
 assert.equal(await page.locator("#names input").count(),2);
 await page.locator("#castNext").click();
 assert.equal(await page.locator("#looks > .panel").count(),3);
 // All eight portraits are checked-in JPEGs, not runtime third-party requests.
 assert.equal(await page.getByRole("button",{name:/^Choose AI character /}).count(),16);
 assert.equal(await page.getByRole("button",{name:/^Choose HD character /}).count(),16);
 await page.getByRole("button",{name:"Choose HD character 1",exact:true}).first().click();
 await page.getByRole("button",{name:"Choose HD character 2",exact:true}).last().click();
 await page.waitForFunction(()=>[...document.querySelectorAll('#looks img[src^="/cast-"]')].filter(i=>!i.hidden).every(i=>i.complete&&i.naturalWidth>0),{},{timeout:20000});
 assert.deepEqual(await page.evaluate(()=>cast.map(c=>c.photoPreset)),["hd1","hd2"]);
 await page.locator("#looks details summary").first().click();
 await page.getByRole("button",{name:"Preview stylized 3D actor",exact:true}).first().click();
 await page.waitForFunction(()=>[...document.querySelectorAll("#looks canvas")].some(c=>!c.hidden),{},{timeout:30000});
 await page.locator('[data-step="2"] [data-next]').click();
 await page.locator("#language").selectOption("kn-IN");
 assert.equal(await page.locator("#narrator").inputValue(),"8");
 await page.locator("#language").selectOption("en-IN");
 await page.locator('[data-step="3"] [data-next]').click();
 assert.match(await page.locator("#sceneCount").textContent(),/2 scenes/);
 // Attach a test tone, not synthesized speech, to exercise actual audio decoding.
 const rate=16000,n=rate,buf=Buffer.alloc(44+n*2);buf.write("RIFF",0);buf.writeUInt32LE(buf.length-8,4);buf.write("WAVEfmt ",8);buf.writeUInt32LE(16,16);buf.writeUInt16LE(1,20);buf.writeUInt16LE(1,22);buf.writeUInt32LE(rate,24);buf.writeUInt32LE(rate*2,28);buf.writeUInt16LE(2,32);buf.writeUInt16LE(16,34);buf.write("data",36);buf.writeUInt32LE(n*2,40);for(let i=0;i<n;i++)buf.writeInt16LE(Math.round(4000*Math.sin(i*2*Math.PI*220/rate)),44+i*2);
 for(let i=0;i<2;i++){await page.locator("#sceneSelect").selectOption(String(i));await page.locator('#sceneEditor input[type="file"][accept="audio/*"]').setInputFiles({name:"test-tone.wav",mimeType:"audio/wav",buffer:buf});}
 await page.locator("#music").selectOption("none");
 await page.locator('[data-step="4"] [data-next]').click();
 assert.match(await page.locator("#movieReadiness").textContent(),/2 \/ 2 scenes have attached audio/);
 await page.waitForFunction(()=>[...document.querySelectorAll("#reviewCast img")].length===2&&[...document.querySelectorAll("#reviewCast img")].every(i=>i.complete&&i.naturalWidth===1024));
 assert.equal(await page.getByRole("button",{name:"▶ Hear selected voice",exact:true}).count(),2);
 // Inject the same known WAV fixture at the voice adapter boundary; actual model inference is not tested.
 await page.evaluate(bytes=>{window.originalDialogueFor=dialogueFor;dialogueFor=async()=>new Blob([new Uint8Array(bytes)],{type:"audio/wav"});sceneAudio.delete(scenes[0])},Array.from(buf));
 await page.locator("#prepareSpeech").click();
 await page.waitForFunction(()=>document.querySelector("#reviewVoiceStatus").textContent.includes("Dialogue ready for all 2"));
 await page.evaluate(()=>{dialogueFor=window.originalDialogueFor;delete window.originalDialogueFor});
 const bundledDownload=page.waitForEvent("download");await page.locator("#realisticPackage").click();const bundled=await bundledDownload;await bundled.saveAs("privi-bundled-test-package.json");
 const bundledPackage=JSON.parse(await readFile("privi-bundled-test-package.json","utf8"));
 assert.equal(bundledPackage.references.length,2);
 assert.ok(bundledPackage.references.every(r=>r.image.startsWith("data:image/png;base64,")));
 console.log("PASS: bundled cast portraits, review voice controls and prepared dialogue export (test-tone voice adapter).");
 await page.locator("#previewMode").selectOption("short");
 await page.locator("#quality").selectOption("480");
 assert.equal(await page.locator("#animationOptions").getAttribute("open"),null);
 await page.locator("#animationOptions summary").click();
 await page.locator("#previewCinema").click();
 await page.waitForFunction(()=>document.querySelector("#cinemaStatus").textContent.includes("preview completed"),{},{timeout:45000});
 // Use a short test-only duration to exercise the real encoder, not an entire minute.
 await page.evaluate(()=>{let s=document.querySelector("#length");s.add(new Option("Test only","0.1"));s.value="0.1"});
 await page.locator("#exportCinema").click();
 await page.waitForFunction(()=>!document.querySelector("#download").hidden,{},{timeout:45000});
 assert.equal(await page.locator("#finishedMovie").isVisible(),true);
 const size=await page.evaluate(async()=>{let r=await fetch(document.querySelector("#download").href);return (await r.blob()).size});
 assert.ok(size>1000,"Expected a nonempty encoded video");
 await page.waitForFunction(()=>document.querySelector("#finishedMovie").readyState>=1,{},{timeout:15000});
 const download=page.waitForEvent("download");await page.locator("#download").click();const video=await download;await video.saveAs("privi-smoke-test."+ (video.suggestedFilename().endsWith(".mp4")?"mp4":"webm"));
 // Record the actual photo mode as a second artifact; no model inference is claimed.
 await page.locator("#render").click();
 await page.waitForFunction(()=>document.querySelector("#status").textContent.includes("Storyboard exported"),{},{timeout:45000});
 const photoDownload=page.waitForEvent("download");await page.locator("#download").click();const photo=await photoDownload;await photo.saveAs("privi-smoke-test-photo."+(photo.suggestedFilename().endsWith(".mp4")?"mp4":"webm"));
 console.log("PASS: large photo storyboard exported with approved reference portraits.");
 // The previous recording must survive a later preview.
 const recorded=await page.locator("#download").getAttribute("href");
 await page.locator("#previewCinema").click();
 await page.waitForFunction(()=>document.querySelector("#cinemaStatus").textContent.includes("preview completed"),{},{timeout:45000});
 assert.equal(await page.locator("#download").getAttribute("href"),recorded);
 // Invalid saved data must not overwrite the currently open project.
 await page.evaluate(()=>{const p=getPlan();p.characters[0]=null;try{restoreMovie(p);throw Error("unexpected success")}catch(e){if(!e.message.includes("invalid characters"))throw e}if(document.querySelector("#title").value!=="Integration test")throw Error("project overwritten")});
 // Restore valid plan and reconcile invalid speaker names.
 await page.evaluate(()=>{const p=getPlan();p.scenes[0].speaker="Missing cast";restoreMovie(p);if(scenes[0].speaker!=="Narrator")throw Error("speaker not reconciled")});
 assert.equal(await page.locator("#names input").count(),2);
 // Regression: five explicit screenplay scenes can contain twenty speaking/action beats.
 const longScript=Array.from({length:5},(_,i)=>`**Scene ${i+1}: Railway station**\nThe train stops in darkness.\nArjun: Where are we?\n**Meera:** Stay here.\nArjun: The doors are locked.`).join("\n\n");
 const planCheck=await page.evaluate(({script,bytes})=>{
   const parsed=analyse(script);
   const dialogue=parsed.filter(s=>s.voiceLine);
   if(parsed.length!==20||dialogue.length!==15)throw Error("Screenplay beats lost: "+parsed.length);
   if(dialogue.some(s=>!["Arjun","Meera"].includes(s.speaker)))throw Error("Incorrect speaker extraction");
   if(parsed.some(s=>s.background!=="Old railway station"))throw Error("Incorrect scene headings");
   if(cinemaLimitError(parsed.length,60)||cinemaLimitError(48,300)||!cinemaLimitError(49,60)||!cinemaLimitError(20,600))throw Error("Incorrect cinema limits");
   scenes=parsed;cast=[makeCast("Arjun"),makeCast("Meera")];$("story").value=script;$("length").value="1";
   for(const s of scenes)sceneAudio.set(s,new File([new Uint8Array(bytes)],"test-tone.wav",{type:"audio/wav"}));
   $("music").value="none";$("quality").value="480";$("previewMode").value="short";go(5);
   return {count:scenes.length,dialogue:dialogue.length,info:$("cinemaPlanInfo").textContent};
 },{script:longScript,bytes:Array.from(buf)});
 assert.equal(planCheck.count,20);assert.equal(planCheck.dialogue,15);
 assert.match(planCheck.info,/20 story beats/);
 await page.locator("#animationOptions summary").click();
 await page.locator("#previewCinema").click();
 await page.waitForFunction(()=>document.querySelector("#cinemaStatus").textContent.includes("preview completed"),{},{timeout:110000});
 assert.match(await page.locator("#cinemaPlanInfo").textContent(),/20 story beats.*All dialogue retained/);
 console.log("PASS: full 20-beat 3D playback with synthetic speech audio, markdown headings and dialogue.");
 // Realistic references: actual locally decoded candidate files, not AI inference.
 await page.evaluate(()=>go(2));
 const png=await page.evaluate(()=>{const canvas=document.createElement("canvas");canvas.width=32;canvas.height=32;const ctx=canvas.getContext("2d");ctx.fillStyle="#b87346";ctx.fillRect(0,0,32,32);return canvas.toDataURL("image/png").split(",")[1]});
 const pickers=page.locator('#looks input[type=file][multiple]');
 assert.equal(await pickers.count(),2);
 for(let i=0;i<2;i++){await pickers.nth(i).setInputFiles({name:"test-reference.png",mimeType:"image/png",buffer:Buffer.from(png,"base64")});await page.getByRole("button",{name:"Approve candidate 1",exact:true}).nth(i).click()}
 await page.evaluate(()=>go(5));
 const pkgDownload=page.waitForEvent("download");await page.locator("#realisticPackage").click();const pkg=await pkgDownload;await pkg.saveAs("privi-realistic-test-package.json");
 const packageData=JSON.parse(await readFile("privi-realistic-test-package.json","utf8"));
 assert.equal(packageData.format,"privi-realistic-package-v1");assert.equal(packageData.references.length,2);
 assert.ok(packageData.references.every(x=>x.image.startsWith("data:image/png;base64,")));
 assert.equal(packageData.plan.scenes.length,20);
 assert.ok(!JSON.stringify(packageData.plan).includes("blob:"));
 console.log("PASS: realistic reference approval and downloadable local package (synthetic fixture images).");
 // Public beta entry point must not require account registration.
 await page.goto("http://127.0.0.1:"+server.address().port+"/account.html");
 assert.equal(await page.getByRole("link",{name:"Try free movie studio"}).getAttribute("href"),"/film-studio.html");
 await page.locator('header img[src="/brand.svg"]').waitFor();
 await page.waitForFunction(()=>document.querySelector('header img').naturalWidth>0);
 assert.equal(await page.locator(".privi-hero h1").innerText(),"Your story.\nYour cinema.");
 assert.equal(await page.locator(".hero-tags li").count(),4);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),"Mobile horizontal overflow");
 await page.screenshot({path:"privi-cinematic-home.png",fullPage:true});

 assert.deepEqual(errors,[],"Unexpected page JavaScript errors");
 console.log("PASS: screenplay, cast, WebGL actor, language, scene upload, real-time 3D preview, video recording, metadata playback and download. Test-tone audio only.");
}finally{await browser.close();await new Promise(r=>server.close(r))}
