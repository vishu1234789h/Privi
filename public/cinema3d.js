/* PRIVI procedural 3D cinema prototype. Original stylized mesh actors, not generated photorealistic actors. */
(function(){
"use strict";
const clamp=(n,a,b)=>Math.min(b,Math.max(a,n));
function mouthAt(buf,t){
 if(!buf||t<0||t>=buf.duration)return 0;
 const d=buf.getChannelData(0),i=Math.floor(t*buf.sampleRate),n=Math.floor(buf.sampleRate*.026);
 let s=0,k=0;for(let j=Math.max(0,i-n);j<Math.min(d.length,i+n);j+=2){s+=d[j]*d[j];k++}
 return clamp(Math.sqrt(s/Math.max(1,k))*7,0,1);
}
window.PriviMouthAt=mouthAt;
// Acoustic animation only: the audio envelope and spectral balance are not phoneme recognition.
function mouthShape(buf,t){
 if(!buf||!Number.isFinite(t)||t<0||t>=buf.duration)return {open:0,wide:0,round:0};
 const d=buf.getChannelData(0),center=Math.floor(t*buf.sampleRate),radius=Math.max(1,Math.floor(buf.sampleRate*.018));
 let power=0,delta=0,count=0;
 for(let i=Math.max(1,center-radius);i<Math.min(d.length,center+radius);i++){let x=d[i],q=x-d[i-1];power+=x*x;delta+=q*q;count++}
 const rms=Math.sqrt(power/Math.max(1,count));if(rms<.005)return {open:0,wide:0,round:0};
 const brightness=clamp(Math.sqrt(delta/Math.max(1,count))/Math.max(rms,.001)*1.6,0,1),open=clamp(rms*7,0,1);
 return {open,wide:open*brightness,round:open*(1-brightness)};
}
function motionFor(scene){let t=((scene.text||"")+" "+(scene.detail||"")).toLowerCase();if(/\brun(?:s|ning)?\b|\bchase\b|\brush\b/.test(t))return "run";if(/\bwalk\w*\b|\barriv\w*\b|\bfollow\w*\b|\bleav\w*\b/.test(t))return "walk";if(/\bwave\w*\b|\bgreet\w*\b/.test(t))return "wave";if(/\bpoint\w*\b/.test(t))return "point";return "idle"}
window.PriviMouthShape=mouthShape;window.PriviMotionFor=motionFor;
function profile(c,i){
 const palette=[0x375da0,0xb14270,0x437a63,0xb68535,0x634e83];
 const clothes={"Contemporary Indian":palette[i%palette.length],"Traditional Indian":0xa64d3c,"Formal":0x283b52,"Casual":0x4d827b,"Uniform":0x4a5153,"Period costume":0xb79451};
 const faces={"Oval":[.39,.47,.35],"Round":[.43,.43,.37],"Square":[.43,.44,.35],"Heart-shaped":[.39,.45,.36],"Long":[.34,.51,.33]};
 const ages={"Child":.72,"Teen":.88,"Young adult":1,"Adult":1,"Middle-aged":1,"Older adult":.94};
 return {face:faces[c.face]||faces.Oval,eye:{"Dark brown":0x36251e,"Brown":0x79502e,"Hazel":0x998446,"Green":0x517e55,"Blue":0x4e83ae}[c.eyes]||0x392923,shirt:clothes[c.clothes]??palette[i%palette.length],scale:(ages[c.age]||1)*(c.height==="Tall"?1.08:c.height==="Short"?.9:1),hair:c.age==="Older adult"||String(c.hair).includes("Grey")?0xa5a3a2:String(c.hair).includes("Brown")?0x68412b:0x241a20};
}
function moodFromScene(scene){const t=((scene.background||"")+" "+(scene.detail||"")).toLowerCase();return {night:/night|midnight|dark|haunted/.test(t),rain:/rain|storm|drizzle/.test(t),fog:/fog|mist/.test(t),sunset:/sunset|golden hour|dusk/.test(t)}}
window.PriviActorProfile=profile;window.PriviSceneMood=moodFromScene;
let T=null,renderer=null,world=null,camera=null,actors=[],setKey="",stage=null,rain=null,lights=[],referenceTexture=null;
function material(c){return new T.MeshStandardMaterial({color:c,roughness:.76})}
function mesh(parent,geo,c,x,y,z,sx=1,sy=1,sz=1){let m=new T.Mesh(geo,material(c));m.position.set(x,y,z);m.scale.set(sx,sy,sz);parent.add(m);return m}
function ball(p,c,x,y,z,a,b,d){return mesh(p,new T.SphereGeometry(1,20,14),c,x,y,z,a,b,d)}
function block(p,c,x,y,z,a,b,d){return mesh(p,new T.BoxGeometry(1,1,1),c,x,y,z,a,b,d)}
function limb(p,c,x,y,z,len,r){let group=new T.Group();group.position.set(x,y,z);p.add(group);ball(group,c,0,-len/2,0,r,len/2+r,r);return group}
function actor(c,i){
 let root=new T.Group(),skin={"Light":0xf4d0ad,"Light brown":0xd8a37b,"Medium brown":0xae754b,"Deep brown":0x86502f,"Dark":0x583421}[c.skin]||0xbc875e;
 const appearance=profile(c,i),shirt=appearance.shirt,hair=appearance.hair;
 let body=new T.Group();root.add(body);root.scale.setScalar(appearance.scale);
 let w=c.build==="Broad"||c.build==="Plus size"?.53:c.build==="Slim"?.35:.44;
 ball(body,shirt,0,1.23,0,w,.57,.29);ball(body,0x242d41,0,.78,0,w*.9,.25,.26);
 let head=new T.Group();head.position.set(0,2.02,0);body.add(head);
 ball(head,skin,0,0,0,...appearance.face);ball(head,skin,-.38,-.01,0,.09,.13,.09);ball(head,skin,.38,-.01,0,.09,.13,.09);
 if(c.hair!=="Bald"){ball(head,hair,0,.26,-.025,.4,.26,.35);if(String(c.hair).includes("long"))ball(head,hair,0,-.03,-.18,.42,.55,.22)}
 const eyes=[];for(let side of [-1,1]){let x=side*.15;let eye=new T.Group();eye.position.set(x,.075,.312);head.add(eye);ball(eye,0xfff5e9,0,0,0,.105,.079,.046);ball(eye,appearance.eye,0,0,.037,.045,.056,.021);ball(eye,0x191820,0,0,.052,.023,.034,.01);eyes.push(eye);let brow=ball(head,hair,x,.196,.30,.11,.024,.023);brow.rotation.z=side*.12}
 ball(head,skin,0,-.035,.35,.079,.107,.086);
 let lips=ball(head,0x9c4243,0,-.193,.313,.123,.047,.036);
 let mouth=ball(head,0x30151d,0,-.195,.343,.092,.012,.019);
 let teeth=ball(head,0xffe9d2,0,-.175,.357,.076,.012,.01);teeth.visible=false;
 let arms=[limb(body,shirt,-w,.155+1.37,0,.58,.116),limb(body,shirt,w,1.525,0,.58,.116)];
 for(const a of arms)ball(a,skin,0,-.68,0,.105,.125,.11);
 let legs=[limb(body,0x26344c,-.18,.76,0,.58,.135),limb(body,0x26344c,.18,.76,0,.58,.135)];for(const l of legs)ball(l,0x20212a,0,-.57,.10,.15,.10,.24);
 world.add(root);return {root,body,head,mouth,lips,teeth,eyes,arms,legs,name:c.name};
}
function removeStage(){if(!stage)return;world.remove(stage);stage.traverse(o=>{o.geometry?.dispose();if(o.material)o.material.dispose()})}
function location(label,detail,reference){
 if(referenceTexture){referenceTexture.dispose();referenceTexture=null}
 removeStage();stage=new T.Group();world.add(stage);
 const mood=moodFromScene({background:label,detail}),forest=/Forest|Mountain|village/i.test(label),beach=/Beach/i.test(label),station=/railway|station/i.test(label),night=mood.night||station;rain=null;
 const sky=night?0x18243e:mood.sunset?0xd58c68:beach?0x91c6dd:0x91b5c2;world.background=new T.Color(sky);world.fog=new T.FogExp2(sky,mood.fog?.095:.027);if(lights.length){lights[0].intensity=night?1.1:2.3;lights[1].intensity=night?1.05:2.2;lights[1].color.set(mood.sunset?0xffab65:night?0x96bbff:0xffdfbf)}
 block(stage,forest?0x507346:beach?0xd0bd8c:0x737c85,0,-.16,-6,60,.3,60);
 if(forest){for(let i=0;i<18;i++){let x=((i*19)%23)-11,z=-3-(i*13%16);if(Math.abs(x)<2)x+=3;mesh(stage,new T.CylinderGeometry(.15,.25,3.4,8),0x795739,x,1.65,z);ball(stage,0x376b40,x,3.4,z,.98,1.6,.98);ball(stage,0x54854d,x+.2,4.3,z,.8,1,.8)}}
 else if(beach){block(stage,0x4398b7,0,-.08,-12,60,.1,16);for(let i=0;i<8;i++)block(stage,0x6fb9cd,i*4-14,-.02,-6-i*.8,3,.04,.15)}
 else if(station){block(stage,0x8f8171,0,.12,-5,24,.28,4);block(stage,0x373944,0,.05,-8,40,.08,2);for(let i=0;i<15;i++)block(stage,0x65503d,i*1.2-8,.13,-8,.16,.1,2);for(let z of [-7.4,-8.6])block(stage,0xa6a4a5,0,.24,z,40,.06,.07);block(stage,0x86776e,0,3.3,-4,24,.2,4);for(let x of [-8,-4,4,8]){block(stage,0x545f6b,x,1.7,-4,.19,3.3,.19);ball(stage,0xffdf8f,x,3,-4,.23,.17,.23)}}
 else {for(let i=0;i<10;i++){let x=i*2.7-12,z=-7-(i%3);block(stage,[0x7d8795,0x9b8076,0x6c7988][i%3],x,2,z,2.2,4+(i%3),2);for(let j=0;j<3;j++)block(stage,0xf2ce8b,x,.9+j*.9,z+1.05,1.2,.42,.04)}}
 if(mood.rain){const positions=new Float32Array(120*6);for(let i=0;i<120;i++){let x=(i*7.31%14)-7,y=i*2.37%6,z=(i*3.13%12)-8;positions.set([x,y,z,x+.07,y+.32,z],i*6)}let geo=new T.BufferGeometry();geo.setAttribute("position",new T.BufferAttribute(positions,3));rain=new T.LineSegments(geo,new T.LineBasicMaterial({color:0xbad8ed,transparent:true,opacity:.45}));stage.add(rain)}
 if(reference?.naturalWidth){referenceTexture=new T.Texture(reference);referenceTexture.colorSpace=T.SRGBColorSpace;referenceTexture.needsUpdate=true;world.background=referenceTexture;stage.visible=false}
 setKey=label+"|"+detail+"|"+(reference?.src||"");
}
window.PriviCinema3D={
 async init(cast,width,height){
  if(!T)T=await import("https://cdn.jsdelivr.net/npm/three@0.180.0/build/three.module.js");
  this.dispose();world=new T.Scene();camera=new T.PerspectiveCamera(39,width/height,.1,80);
  renderer=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true,alpha:false});renderer.setPixelRatio(1);renderer.setSize(width,height,false);renderer.outputColorSpace=T.SRGBColorSpace;
  let ambient=new T.HemisphereLight(0xffebd7,0x556687,2.3);world.add(ambient);let sun=new T.DirectionalLight(0xffdfbf,2.2);sun.position.set(-5,9,6);world.add(sun);let rim=new T.DirectionalLight(0x9bbfff,1.6);rim.position.set(4,5,-4);world.add(rim);lights=[ambient,sun,rim];
  stage=null;setKey="";actors=cast.slice(0,20).map(actor);
 },
 draw(g,scene,time,index,local,level,reference=null){
  if(!renderer)return false;
  let label=scene.background||"City street",detail=scene.detail||"";if(setKey!==label+"|"+detail+"|"+(reference?.src||""))location(label,detail,reference);if(rain)rain.position.y=-(local*3)%3;
  let speakerActor=actors.find(a=>a.name===scene.speaker),visible=actors.filter(a=>a!==speakerActor&&String(scene.text||"").toLowerCase().includes(a.name.toLowerCase()));if(speakerActor)visible.unshift(speakerActor);if(!visible.length)visible=actors.slice(0,2);visible=visible.slice(0,4);
  actors.forEach((a,i)=>{
   let v=visible.indexOf(a);a.root.visible=v>=0;if(v<0)return;
   let speaking=a.name===scene.speaker,motion=motionFor(scene),move=motion==="walk"||motion==="run",running=motion==="run";
   let phase=time*(running?7:move?4:1.6)+i*.8;let spread=visible.length===1?0:1.25;let x=(v-(visible.length-1)/2)*spread;
   a.root.position.set(x+(move?Math.sin(local*.7)*(running?.8:.45):0),0,move?Math.min(1.1,local*(running?.3:.12)):0);
   a.root.rotation.y=(v===0?.1:-.1)+Math.sin(phase*.5)*.045;
   a.body.position.y=(running?.09:move?.04:.012)*Math.sin(phase*2);
   a.head.rotation.y=Math.sin(phase*.6)*.09;a.head.rotation.z=Math.sin(phase*.4)*.035;
   const shape=typeof level==="number"?{open:level,wide:0,round:0}:level||{open:0,wide:0,round:0},talk=speaking?shape.open:0,wide=speaking?shape.wide:0,round=speaking?shape.round:0;a.mouth.scale.y=.009+talk*.095;a.mouth.scale.x=.092+wide*.04-round*.035;a.lips.scale.y=.035+talk*.055;a.lips.scale.x=.123+wide*.025-round*.025;a.teeth.visible=talk>.25&&round<.45;
   a.eyes.forEach(e=>e.scale.y=(Math.sin(time*1.65+i*2)> .995)?.12:1);
   a.arms.forEach((arm,j)=>{arm.rotation.x=(running?.8:move?.42:.1)*Math.sin(phase+j*Math.PI)-talk*.25;arm.rotation.z=(j?1:-1)*(.17+talk*.12);if(speaking&&j===1&&motion==="wave"){arm.rotation.z=1.85+.22*Math.sin(local*7);arm.rotation.x=-.5}if(speaking&&j===1&&motion==="point"){arm.rotation.x=-1.35;arm.rotation.z=.35}});
   a.legs.forEach((leg,j)=>leg.rotation.x=move?(running?.62:.32)*Math.sin(phase+j*Math.PI):0);
  });
  let shot=scene.shot||"",close=/Close|Medium|shoulder/i.test(shot),speaker=visible.find(a=>a.name===scene.speaker),focus=close&&speaker?speaker.root.position.x:0;let distance=/Close/i.test(shot)?3.5:/Medium/i.test(shot)?5.0:8.0+visible.length*.25,high=/Aerial/i.test(shot)?7:close?2.06:2.55;if(/push-in/i.test(shot))distance=Math.max(4.7,distance-local*.22);let pan=/Tracking/i.test(shot)?Math.sin(local*.35)*1.3:/shoulder/i.test(shot)?1.3:Math.sin(local*.16+index)*.46;camera.position.set(focus+pan,high,distance);camera.lookAt(focus,close?1.85:1.35,0);renderer.render(world,camera);
  g.drawImage(renderer.domElement,0,0,960,540);return true;
 },
 dispose(){if(referenceTexture){referenceTexture.dispose();referenceTexture=null}if(world){world.traverse(o=>{o.geometry?.dispose();o.material?.dispose()})}renderer?.dispose();renderer?.forceContextLoss();renderer=null;world=null;camera=null;actors=[];stage=null;rain=null;lights=[]}
};
})();