// Optional local neural speech. No story text is sent to an inference API.
const VOICES=new Set(["af_heart","af_bella","af_nicole","af_sarah","af_sky","af_nova","am_adam","am_echo","am_eric","am_fenrir","am_liam","am_michael","am_onyx","am_puck","bf_emma","bf_lily","bm_daniel","bm_george"]);
let engine=null,busy=false;
self.onmessage=async ({data})=>{
 if(busy)return;
 busy=true;
 try{
  if(!VOICES.has(data.voice)||typeof data.text!=="string"||!data.text.trim()||data.text.length>700)throw Error("Choose a supported English AI voice and dialogue under 700 characters.");
  if(!engine){
   self.postMessage({type:"status",message:"Downloading local English AI model (around 100 MB plus dependencies)…"});
   const {KokoroTTS}=await import("https://cdn.jsdelivr.net/npm/kokoro-js@1.2.1/dist/kokoro.web.js");
   engine=await KokoroTTS.from_pretrained("onnx-community/Kokoro-82M-v1.0-ONNX",{dtype:"q8",device:"wasm",progress_callback:p=>{if(p.status==="progress"&&Number.isFinite(p.progress))self.postMessage({type:"status",message:"Loading model: "+Math.round(p.progress)+"% "+(p.file||"")})}});
  }
  self.postMessage({type:"status",message:"Generating speech on this device…"});
  const result=await engine.generate(data.text,{voice:data.voice,speed:1});
  if(!result.audio||!result.audio.length||!Number.isFinite(result.sampling_rate))throw Error("Speech engine returned no audio.");
  const pcm=new Float32Array(result.audio);
  if(pcm.length>result.sampling_rate*120)throw Error("Speech exceeds two minutes. Shorten the dialogue.");
  self.postMessage({type:"audio",pcm,rate:result.sampling_rate},[pcm.buffer]);
 }catch(e){self.postMessage({type:"error",message:"Local AI speech unavailable: "+String(e.message||e).slice(0,200)})}
 finally{busy=false}
};