// Real Chromium integration smoke test, no customer records or AI service calls.
import {chromium} from "playwright";
import assert from "node:assert/strict";
import {readFile,stat} from "node:fs/promises";
import {createServer} from "node:http";
import {resolve,extname,basename} from "node:path";
const root=resolve("public"),mime={".html":"text/html",".js":"application/javascript",".jpg":"image/jpeg",".webp":"image/webp",".png":"image/png",".json":"application/json",".svg":"image/svg+xml",".css":"text/css",".mp3":"audio/mpeg"};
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
 const errors=[];page.on("pageerror",e=>{console.error(e.message);errors.push(String(e))});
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
 assert.equal(await page.locator("#looks > .panel").count(),2);
 // All eight portraits are checked-in JPEGs, not runtime third-party requests.
 assert.equal(await page.getByRole("button",{name:/^Choose AI character /}).count(),16);
 assert.equal(await page.getByRole("button",{name:/^Choose HD character /}).count(),16);
 await page.getByRole("button",{name:"Choose HD character 1",exact:true}).first().click();
 await page.getByRole("button",{name:"Choose HD character 2",exact:true}).last().click();
 await page.waitForFunction(()=>[...document.querySelectorAll('#looks img[src^="/cast-"]')].filter(i=>!i.hidden).every(i=>i.complete&&i.naturalWidth>0),{},{timeout:20000});
 assert.deepEqual(await page.evaluate(()=>cast.map(c=>c.photoPreset)),["hd1","hd2"]);
 assert.equal(await page.getByRole("button",{name:"Preview stylized 3D actor",exact:true}).count(),0);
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
 assert.equal(await page.locator("#legacyFilmOutput").isVisible(),false);
 assert.equal(await page.locator("#render").isEnabled(),false);
 assert.equal(await page.locator("#previewCinema").isEnabled(),false);
 assert.equal(await page.locator("#kaggleFilmPanel").count(),0);
 assert.equal(await page.locator("#personalGpuPanel").isVisible(),false);
 await page.waitForFunction(()=>document.querySelector("#videoServiceMessage").textContent.includes("No authorized video engine"));
 assert.equal(await page.locator("#saveVideoDraft").isVisible(),true);
 // Mock ONLY the authenticated API boundary; no GPU output is fabricated.
 const checks={enabled:true,username_valid:true,token_present:true,owner_signing_ready:true,cli_installed:true,ffprobe_installed:true};
 let gpuState={available:false,owner:false};
 await page.route("**/api/customer/personal-gpu-status",r=>r.fulfill({json:gpuState}));
 await page.locator("#videoServiceRetry").click();
 await page.waitForFunction(()=>document.querySelector("#videoServiceMessage").textContent.includes("No authorized video engine"));
 assert.equal(await page.locator("#personalGpuPanel").isVisible(),false);
 gpuState={available:false,owner:true,checks:{...checks,username_valid:false}};
 await page.locator("#videoServiceRetry").click();
 await page.locator("#personalGpuPanel").waitFor();
 await page.waitForFunction(()=>document.querySelector("#personalGpuReadiness").textContent.includes("KAGGLE_USERNAME"));
 assert.equal(await page.locator("#personalGpuGenerate").isEnabled(),false);
 gpuState={available:true,owner:true,checks};
 await page.route("**/api/customer/personal-gpu-submit",async r=>{
   const p=r.request().postDataJSON();assert.equal(p.personal_consent,true);assert.equal(p.seconds,15);
   await r.fulfill({status:202,json:{receipt:"test-receipt",status:"submitting"}});
 });
 await page.route("**/api/customer/personal-gpu-job",r=>r.fulfill({json:{status:"running",shots_total:3,shots_done:null}}));
 await page.locator("#videoServiceRetry").click();
 await page.locator("#personalGpuPanel").waitFor();
 await page.waitForFunction(()=>document.querySelector("#personalGpuReadiness").textContent.includes("GPU prerequisites ready"));
 assert.equal(await page.locator("#personalGpuGenerate").isEnabled(),true);
 await page.locator("#personalGpuConsent").check();
 await page.locator("#personalGpuGenerate").click();
 await page.waitForFunction(()=>document.querySelector("#personalGpuMessage").textContent.includes("running"));
 assert.equal(await page.locator("#personalGpuVideo").isVisible(),false);
 assert.match(await page.locator("#personalGpuMessage").textContent(),/live shot count unavailable/);
 await page.evaluate(()=>{localStorage.removeItem("privi-personal-gpu");localStorage.removeItem("privi-renders-v40")});
 console.log("PASS: in-app owner GPU submission and provider status at mocked API boundary; no real inference.");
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
   return {count:parsed.length,dialogue:dialogue.length};
 },{script:longScript,bytes:Array.from(buf)});
 assert.equal(planCheck.count,20);assert.equal(planCheck.dialogue,15);
 console.log("PASS: 20 screenplay beats, named speakers and locations.");
 // Private owner review uses a 48-shot original script with a shorter preview.
 await page.goto("http://127.0.0.1:"+server.address().port+"/film-studio.html?example=train");
 await page.locator("#personalGpuPanel").waitFor();
 assert.equal(await page.locator("#shortLines button").count(),48);
 assert.equal(await page.locator("#directCast img").count(),2);
 assert.equal(await page.locator("#personalGpuLength").inputValue(),"15");
 await page.locator("#personalGpuLength").selectOption("240");
 assert.match(await page.locator("#cutNotes").innerText(),/48 shots.*full script/);
 await page.getByLabel("Arjun English voice").selectOption("am_onyx");
 assert.equal(await page.evaluate(()=>getPlan().characters[0].neuralVoice),"am_onyx");
 await page.locator("#personalGpuGenerate").click();
 assert.match(await page.locator("#personalGpuMessage").innerText(),/Confirm personal/);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),"Review overflow");
 await page.screenshot({path:"privi-review.png",fullPage:true});
 await page.locator("#tweakStory").click();
 await page.locator("#story").fill("Meera: Don't open it.");
 await page.locator("#shortReview").click();
 assert.equal(await page.locator("#shortLines button").count(),1);
 assert.equal(await page.locator("#directCast img").count(),1);
 console.log("PASS: 48-shot template, consent, mobile review and voice settings.");
 // Public beta entry point must not require account registration.
 await page.route("**/api/customer/status",r=>r.fulfill({status:401,json:{error:"Sign in first."}}));
 await page.goto("http://127.0.0.1:"+server.address().port+"/account.html");
 assert.equal(await page.getByRole("link",{name:"Try free movie studio"}).getAttribute("href"),"/film-studio.html");
 await page.locator('header img[src="/brand.svg"]').waitFor();
 await page.waitForFunction(()=>document.querySelector('header img').naturalWidth>0);
 assert.equal(await page.locator(".privi-hero h1").innerText(),"Your story.\nYour cinema.");
 assert.equal(await page.locator(".hero-tags li").count(),4);
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),"Mobile horizontal overflow");
 await page.screenshot({path:"privi-cinematic-home.png",fullPage:true});

 assert.deepEqual(errors,[],"Unexpected page JavaScript errors");
 console.log("PASS: screenplay, cast, language, legacy output disabled and mocked personal GPU job status.");
}finally{await browser.close();await new Promise(r=>server.close(r))}
