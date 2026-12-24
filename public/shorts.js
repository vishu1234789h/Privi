"use strict";
// Account checks, playback and export all use the same signed-in PRIVI origin.
let personalGpuTimer,personalGpuBusy=false,personalGpuReady=false,gpuSignIn=false,gpuCheckReason="",gpuCheckSequence=0;
let lastJob=null;
const latestKey="privi-personal-gpu", historyKey="privi-renders-v40";
const requestParams=new URLSearchParams(location.search);
const trainScript=[
 ["Rain on platform nine. An old gold clock reads midnight. An approaching train lights the mist.",
  "Arjun: Why is my name on both tickets?",
  "Meera: Because only one of us gets off.",
  "Arjun: Who gave you these?",
  "Meera touches the silver chain around her neck. An old brass key hangs from it.",
  "Meera: You did. Tomorrow morning.",
  "Arjun: I've never seen you before.",
  "Meera: You always say that.",
  "A brass railway bell swings in the empty station. Rain stops falling.",
  "Arjun: What's happening to the rain?",
  "Meera: Look at the station clock.",
  "Arjun watches the long hand of the clock spin backwards through the mist.",
  "Arjun: That's the night my father disappeared."],
 ["Inside a midnight train. Worn green seats, rain on windows and warm amber reading lamps.",
  "Arjun walks through the dim carriage, searching the rows of empty seats.",
  "Arjun: He worked this line for thirty years.",
  "Meera: And tonight he misses one signal.",
  "Arjun: How do you know that?",
  "Meera opens a little leather notebook. A pressed marigold slips between the pages.",
  "Meera: This is his logbook. Read the last entry.",
  "Arjun: Bridge washed away. Stop the train.",
  "Arjun glances at the red emergency handle above the door.",
  "Meera: Don't pull it. We've tried that.",
  "Arjun: How many times?",
  "Meera rolls up her sleeve. Faded ink marks cover her wrist.",
  "Meera: I stopped counting when you forgot my name."],
 ["An empty train corridor at night. Blue light flickers past the windows. Wind pulls at the curtains.",
  "Arjun: Tell me your name again.",
  "Meera: Meera. You called me Mirchi.",
  "Arjun: Only my little sister had that nickname.",
  "Meera presses the brass key into his palm. His fingers tremble.",
  "Meera: Dad kept the signal room locked.",
  "Arjun: You were six when we lost him.",
  "Meera: You went looking for him that night.",
  "Arjun: I never came home, did I?",
  "Meera slowly shakes her head. Tears gather in her eyes.",
  "Meera: I grew up waiting on that platform.",
  "Arjun: We can still warn him.",
  "The carriage slows beside an old signal cabin. One lantern burns inside."],
 ["Old railway signal cabin. Dusty glass, a red lever, amber light and a storm outside.",
  "Arjun turns the brass key. The cabin door swings open.",
  "Meera: Thirty seconds before the bridge.",
  "Arjun runs to the heavy red lever and pulls with both hands.",
  "A red warning lamp blazes to life over the track.",
  "Meera: It's slowing down. You did it.",
  "Arjun: Go home, Mirchi. Dad's waiting.",
  "Meera: I came back for you too.",
  "Arjun studies the two identical paper tickets in the glow of the warning lamp.",
  "Arjun: Two tickets. One for each journey.",
  "Arjun tears one ticket in half. Morning light breaks through the cabin windows.",
  "Meera: Do you remember my name?",
  "Arjun: Come on, Mirchi. We'll miss breakfast."]
];
function openTrain(){
 if($("story").value.trim()&&!confirm("Replace the open project with The Last Train?"))return;
 const script=trainScript.map(([where,...lines],i)=>["Scene "+(i+1)+" - "+where,...lines].join("\n\n")).join("\n\n");
 const actors=["Arjun","Meera"].map((name,i)=>({...makeCast(name),role:i?"Co-lead":"Lead",
  photoPreset:i?"hd2":"hd1",clothes:i?"Dark red raincoat and silver chain":"Charcoal jacket over a grey shirt",
  hair:i?"Black, long":"Black, short",voice:i,voiceSource:"neural",neuralVoice:i?"af_heart":"am_adam"}));
 const parts=analyse(script);
 parts.forEach((item,i)=>{
  const section=Math.floor(i/12);
  item.detail=trainScript[section][0];
  item.background=section===0||section===3?"Old railway station":"Custom location";
 });
 restoreMovie({version:2,title:"The Last Train",genre:"Mystery",length:4,lang:"en-IN",visualStyle:"Realistic cinematic",
               music:"midnight",story:script,characters:actors,scenes:parts});
 $("personalGpuLength").value="15";
 go(5);
}
$("trainSample").onclick=openTrain;
$("shortReview").onclick=()=>{
 const raw=$("story").value.trim();
 if(!raw){$("story").focus();$("estimate").textContent="Write a story or choose the example above.";return}
 $("analyse").click();
 if(step!==1)return;
 $("personalGpuLength").value="15";
 go(5);
};
for(const [id,n] of [["tweakStory",0],["tweakLook",2],["tweakVoice",3],["tweakScene",4]])$(id).onclick=()=>go(n);
function reviewShort(){
 const noScenes=!scenes.length;
 $("shortTimeline").hidden=noScenes;
 $("saveVideoDraft").parentElement.hidden=noScenes;
 for(const id of ["tweakLook","tweakVoice","tweakScene"])$(id).hidden=noScenes;
 document.querySelector('[data-step="5"] .nav [data-back]').hidden=noScenes;
 if(noScenes){$("summary").replaceChildren(el("h3","My renders"));return}
 const cards=$("directCast");cards.replaceChildren();
 for(const c of cast){
  const box=el("div",null,{className:"miniCast"});
  const face=bundledCast.find(item=>item.id===c.photoPreset);
  if(face)box.append(el("img",null,{src:face.thumb||face.url,alt:face.label}));
  const info=el("div",null);info.append(el("strong",c.name));
  const faceSelect=el("select",null);
  faceSelect.setAttribute("aria-label",c.name+" portrait");
  faceSelect.add(new Option(c.photo||c.photoPreset&&!face?"Custom reference":"Text description",""));
  bundledCast.forEach(p=>faceSelect.add(new Option(p.label,p.id)));
  faceSelect.value=face?.id||"";
  faceSelect.onchange=()=>{
   if(c.photo)URL.revokeObjectURL(c.photo);
   c.photo=null;c.photoPreset=faceSelect.value||null;approvedAssets.delete(c);reviewShort();
  };
  info.append(faceSelect);
  const voice=neuralSelect(c.neuralVoice||"am_adam",v=>{c.neuralVoice=v;resetGeneratedVoice(c);updateCut()});
  if(!c.neuralVoice)c.neuralVoice=voice.value;
  voice.setAttribute("aria-label",c.name+" English voice");
  info.append(voice);box.append(info);cards.append(box);
 }
 const lines=$("shortLines");lines.replaceChildren();
 scenes.forEach((s,i)=>{
  let b=el("button",null,{className:"beat"});
  b.append(el("span",String(i+1).padStart(2,"0")),el("span",s.voiceLine?s.speaker+" · "+s.voiceLine:s.text));
  b.onclick=()=>{currentScene=i;go(4)};lines.append(b);
 });
 $("timeSummary").textContent="Edit script · "+scenes.length+" scenes";
 $("useScore").checked=$("music").value==="midnight";
 $("useClips").checked=false;
 $("burnText").checked=$("language").value.startsWith("en");
 $("personalGpuMode").value=scenes.some(s=>s.voiceLine?.trim())?"dialogue":"silent";
 $("personalGpuConsent").checked=false;
 updateCut();
}
function updateCut(){
 const seconds=Number($("personalGpuLength").value),slots=seconds/5;
 const speaking=$("personalGpuMode").value==="dialogue";
 const clips=scenes.filter(s=>s.voiceLine?.trim()&&sceneAudio.has(s));
 $("soundChoices").hidden=!speaking;
 $("useClipsRow").hidden=!clips.length;
 $("scorePreview").hidden=!$("useScore").checked;
 if(!speaking||$("scorePreview").hidden)$("scorePreview").pause();
 const words=scenes.reduce((n,s)=>n+(s.voiceLine?.trim()?(sceneAudio.has(s)&&$("useClips").checked?1:Math.ceil(wc(s.voiceLine)/9)):0),0);
 const count=speaking?words+scenes.filter(s=>!s.voiceLine?.trim()).length:scenes.length;
 const shown=speaking?Math.min(words,slots):0;
 const note=seconds===15?(speaking?"Samples the first "+shown+" spoken shots.":"Samples the action across your script."):
  count>slots?"This script needs "+count+" shots. Shorten it or select a longer cut.":
  (count===slots?"Uses the full script.":"Adds "+(slots-count)+" moving reaction or action shots. A fuller script gives more variety.");
 $("cutNotes").textContent=slots+" shots × 5 sec. "+note+(speaking&&clips.length&&!$("useClips").checked?" Attached clips stay on this device unless selected above.":"");
 $("personalGpuGenerate").textContent=seconds===15?"Generate 15-second preview":"Render "+(seconds/60)+"-minute film";
}
for(const id of ["personalGpuLength","personalGpuMode","useClips","burnText","useScore"])$(id).onchange=()=>{
 if(id==="useScore")$("music").value=$("useScore").checked?"midnight":"none";
 updateCut();
};

function readStorage(key,value){try{return JSON.parse(localStorage.getItem(key)||"null")??value}catch{return value}}
function personalGpuSaved(){return readStorage(latestKey,lastJob)}
function personalGpuSave(value){
 lastJob=value;
 try{if(value)localStorage.setItem(latestKey,JSON.stringify(value));else localStorage.removeItem(latestKey)}
 catch{personalGpuMessage("Device storage unavailable. Keep this tab open.")}
}
function personalGpuMessage(message){$("personalGpuMessage").textContent=message}
function rememberRender(info){
 if(!info?.receipt)return;
 const records=readStorage(historyKey,[]);
 const list=[info,...(Array.isArray(records)?records:[]).filter(item=>item?.receipt&&item.receipt!==info.receipt)].slice(0,10);
 try{localStorage.setItem(historyKey,JSON.stringify(list))}catch{}
}
function historyButtons(){
 const elList=$("gpuHistory");elList.replaceChildren();
 const items=readStorage(historyKey,[]);
 if(!Array.isArray(items))return;
 for(const item of items){
  if(!item?.receipt||item.receipt===personalGpuSaved()?.receipt)continue;
  if(!elList.childElementCount)elList.append(el("h4","Other renders on this device"));
  const when=item.created?new Date(item.created).toLocaleString():"Previous render";
  btn(elList,when+" · "+item.seconds+" sec",()=>{
   if(personalGpuBusy)return;
   rememberRender(personalGpuSaved());personalGpuSave(item);hideMovie();refreshPersonalGpu(true);
  });
 }
}
function hideMovie(){
 clearTimeout(personalGpuTimer);
 const video=$("personalGpuVideo");video.pause();video.removeAttribute("src");video.load();video.hidden=true;
 $("personalGpuDownload").hidden=true;
 $("personalGpuNew").hidden=true;
}
function renderButtons(){
 const saved=personalGpuSaved(),pending=!!saved?.receipt;
 $("personalGpuGenerate").disabled=!personalGpuReady||personalGpuBusy||pending||!scenes.length;
 $("renderControls").hidden=pending||!scenes.length;
 $("personalGpuRefresh").disabled=personalGpuBusy;
 $("personalGpuNew").disabled=personalGpuBusy;
 $("resumeGpu").hidden=!(saved||readStorage(historyKey,[]).length);
 historyButtons();
}
async function checkPersonalGpu(){
 const seq=++gpuCheckSequence;
 personalGpuReady=false;gpuSignIn=false;gpuCheckReason="";
 $("personalGpuPanel").hidden=true;
 try{
  const r=await cloud("personal-gpu-status");
  if(seq!==gpuCheckSequence||step!==5||!r.owner)return;
  $("personalGpuPanel").hidden=false;
  personalGpuReady=r.available===true;
  const labels={enabled:"Enable personal GPU testing in Render",username_valid:"Check KAGGLE_USERNAME",token_present:"Set KAGGLE_API_TOKEN",owner_signing_ready:"Check owner signing",cli_installed:"Install Kaggle CLI",ffprobe_installed:"Install FFprobe",ffmpeg_installed:"Install FFmpeg"};
  if(r.account_state==="token_rejected")labels.username_valid="Kaggle could not verify the saved API token. Check KAGGLE_API_TOKEN in Render";
  if(r.account_state==="token_format")labels.username_valid="Use the raw Kaggle API token in KAGGLE_API_TOKEN";
  if(r.account_state==="pending")labels.username_valid="Kaggle account check in progress. Refresh shortly";
  const missing=Object.keys(labels).filter(k=>r.checks?.[k]===false).map(k=>labels[k]);
  $("personalGpuReadiness").textContent=personalGpuReady?"GPU prerequisites ready. Kaggle checks free capacity when you submit.":missing.join(". ")||"Setup could not be verified.";
  if(r.active?.receipt&&!personalGpuSaved()?.receipt)personalGpuSave(r.active);
  renderButtons();
  if(personalGpuReady&&personalGpuSaved()?.receipt)await refreshPersonalGpu();
  else if(!scenes.length)personalGpuMessage("No active render on this device. Open a previous one below or start a new script.");
 }catch(e){
  if(seq!==gpuCheckSequence)return;
  gpuSignIn=e.status===401;gpuCheckReason=e.message;
 }
}
const labels={submitting:"Sending private job",queued:"Queued on Kaggle",running:"GPU job running",fetching:"Retrieving and checking MP4",
 completed:"Movie ready",cancelled:"Render cancelled",rejected:"Submission declined",not_found:"Job unavailable",
 failed:"Render failed",retrieve_failed:"Download check failed",unknown:"Waiting for confirmation"};
async function refreshPersonalGpu(retry=false){
 const saved=personalGpuSaved();if(!saved?.receipt||personalGpuBusy)return;
 clearTimeout(personalGpuTimer);personalGpuBusy=true;renderButtons();
 let poll=false;
 try{
  const r=await cloud("personal-gpu-job",{receipt:saved.receipt,retry});
  if(personalGpuSaved()?.receipt!==saved.receipt)return;
  const count=r.shots_done==null?r.shots_total+" shots planned · live shot count unavailable":r.shots_done+"/"+r.shots_total+" shots complete";
  personalGpuMessage((labels[r.status]||r.status)+" · "+saved.seconds+" sec · "+count+(r.message?"\n"+r.message:""));
  const finished=["completed","failed","cancelled","rejected","not_found","retrieve_failed"].includes(r.status);
  $("personalGpuNew").hidden=!finished;
  if(r.status==="completed"){
   const video=$("personalGpuVideo"),url="/api/customer/personal-gpu-media?receipt="+encodeURIComponent(saved.receipt);
   if(video.getAttribute("src")!==url||video.error)video.src=url;
   video.hidden=false;$("personalGpuDownload").hidden=false;
   rememberRender(saved);
  }else{
   if(!$("personalGpuVideo").hidden)hideMovie();
   $("personalGpuNew").hidden=!finished;
   poll=!finished;
  }
 }catch(e){
  personalGpuMessage(e.message+" Your job receipt is saved. Refresh to check the same job.");
  if(e.status===401){$("studioSignIn").hidden=false;gpuSignIn=true;$("videoServiceMessage").textContent="Sign in again to continue your saved render."}
  if([400,403].includes(e.status))$("personalGpuNew").hidden=false;
  poll=!e.status||e.status>=500;
 }finally{
  personalGpuBusy=false;renderButtons();
  if(poll&&step===5&&!document.hidden)personalGpuTimer=setTimeout(refreshPersonalGpu,18000);
 }
}
function toBase64(bytes){
 let str="";
 for(let j=0;j<bytes.length;j+=8192)str+=String.fromCharCode(...bytes.subarray(j,j+8192));
 return btoa(str);
}
async function speechFiles(){
 const speech={};
 if(!$("useClips").checked||$("personalGpuMode").value!=="dialogue")return speech;
 const context=new AudioContext({sampleRate:16000});
 try{
  for(let i=0;i<scenes.length;i++){
   const file=sceneAudio.get(scenes[i]);if(!file||!scenes[i].voiceLine?.trim())continue;
   const audio=await context.decodeAudioData(await file.arrayBuffer());
   if(audio.duration<.1||audio.duration>5.001)throw Error("Use 0.1–5 seconds of speech in scene "+(i+1)+".");
   const renderer=new OfflineAudioContext(1,Math.min(80000,Math.round(audio.duration*16000)),16000);
   const source=renderer.createBufferSource();source.buffer=audio;source.connect(renderer.destination);source.start();
   const pcm=(await renderer.startRendering()).getChannelData(0);
   if(!pcm.some(x=>Math.abs(x)>.01))throw Error("The attached speech in scene "+(i+1)+" is silent.");
   speech[i]=toBase64(new Uint8Array(wavBytes(pcm,16000)).subarray(44));
  }
 }finally{await context.close()}
 return speech;
}
$("personalGpuGenerate").onclick=async()=>{
 if(!personalGpuReady||personalGpuBusy||personalGpuSaved()?.receipt||!scenes.length)return;
 if(!$("personalGpuConsent").checked){personalGpuMessage("Confirm personal use and transfer before rendering.");return}
 const seconds=Number($("personalGpuLength").value),mode=$("personalGpuMode").value,prior=personalGpuSaved();
 if(prior&&(prior.seconds!==seconds||prior.mode!==mode)){
  personalGpuMessage("The last submission could not be confirmed. Retry that cut or start a new render.");$("personalGpuNew").hidden=false;return;
 }
 const ticket={request_id:prior?.request_id||crypto.randomUUID(),seconds,mode,created:Date.now()};
 const plan=getPlan(),score=$("useScore").checked,captions=$("burnText").checked;
 personalGpuBusy=true;renderButtons();$("scorePreview").pause();
 $("renderControls").inert=true;
 try{
  personalGpuMessage("Checking script and sound…");
  const speech=await speechFiles();
  personalGpuSave(ticket);
  const r=await cloud("personal-gpu-submit",{...ticket,plan,speech,score,captions,personal_consent:true,audio_consent:Object.keys(speech).length>0});
  if(!r.receipt)throw Error("No render receipt returned.");
  ticket.receipt=r.receipt;personalGpuSave(ticket);rememberRender(ticket);
  personalGpuMessage("Job received. Checking progress…");
 }catch(e){
  if(e.status>=400&&e.status<500)personalGpuSave(null);
  if(e.status===409)setTimeout(checkVideoServices,1000);
  if(e.status===401)$("studioSignIn").hidden=false;
  personalGpuMessage(e.message+(personalGpuSaved()?" Retry to check the same request.":""));
  $("personalGpuNew").hidden=!personalGpuSaved();
 }finally{personalGpuBusy=false;$("renderControls").inert=false;renderButtons()}
 if(personalGpuSaved()?.receipt)await refreshPersonalGpu();
};
$("personalGpuRefresh").onclick=()=>personalGpuSaved()?.receipt&&personalGpuReady?refreshPersonalGpu(true):checkVideoServices();
$("personalGpuNew").onclick=()=>{
 if(personalGpuBusy)return;
 rememberRender(personalGpuSaved());personalGpuSave(null);hideMovie();personalGpuMessage("");renderButtons();
 $("personalGpuConsent").checked=false;
 if(!scenes.length)go(0);
};
$("personalGpuVideo").onerror=()=>{if($("personalGpuVideo").hasAttribute("src"))personalGpuMessage("Playback interrupted. Refresh to retrieve the MP4 or sign in again.")};
$("personalGpuDownload").onclick=async()=>{
 const saved=personalGpuSaved();if(!saved?.receipt)return;
 const url="/api/customer/personal-gpu-media?receipt="+encodeURIComponent(saved.receipt)+"&download=1";
 const button=$("personalGpuDownload");button.disabled=true;
 try{
  if(nativeReady){
   const r=await fetch(url);if(!r.ok)throw Error("Refresh your render or sign in again.");
   await nativeSave(await r.blob(),"PRIVI-"+saved.seconds+"s-"+saved.request_id.slice(0,8)+".mp4");
   personalGpuMessage("MP4 saved to your chosen location.");
  }else el("a",null,{href:url,download:"PRIVI.mp4"}).click();
 }catch(e){personalGpuMessage(e.message)}finally{button.disabled=false}
};
document.addEventListener("visibilitychange",()=>{
 clearTimeout(personalGpuTimer);
 if(step===5&&!document.hidden&&personalGpuReady&&personalGpuSaved()?.receipt)refreshPersonalGpu();
});
$("studioSignIn").onclick=()=>{
 try{if(scenes.length)sessionStorage.setItem("privi-return",JSON.stringify(getPlan()))}catch{}
};
function resumeStudio(){go(5)}
$("resumeGpu").onclick=resumeStudio;
$("resumeGpu").hidden=!(personalGpuSaved()||readStorage(historyKey,[]).length);
if(requestParams.has("draft"))openCloudDraft();
else if(requestParams.has("return")){
 let plan=null;try{plan=JSON.parse(sessionStorage.getItem("privi-return"));sessionStorage.removeItem("privi-return")}catch{}
 if(plan){restoreMovie(plan);go(5);$("saveVideoDraftStatus").textContent="Your script is back. Reattach any personal media before submitting."}
 else resumeStudio();
}else if(requestParams.get("example")==="train")openTrain();
else if(requestParams.get("resume")==="1")resumeStudio();
