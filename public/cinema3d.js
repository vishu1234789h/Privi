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
let T=null,renderer=null,world=null,camera=null,actors=[],setKey="",stage=null;
function material(c){return new T.MeshStandardMaterial({color:c,roughness:.76})}
function mesh(parent,geo,c,x,y,z,sx=1,sy=1,sz=1){let m=new T.Mesh(geo,material(c));m.position.set(x,y,z);m.scale.set(sx,sy,sz);parent.add(m);return m}
function ball(p,c,x,y,z,a,b,d){return mesh(p,new T.SphereGeometry(1,20,14),c,x,y,z,a,b,d)}
function block(p,c,x,y,z,a,b,d){return mesh(p,new T.BoxGeometry(1,1,1),c,x,y,z,a,b,d)}
function limb(p,c,x,y,z,len,r){let group=new T.Group();group.position.set(x,y,z);p.add(group);ball(group,c,0,-len/2,0,r,len/2+r,r);return group}
function actor(c,i){
 let root=new T.Group(),skin={"Light":0xf4d0ad,"Light brown":0xd8a37b,"Medium brown":0xae754b,"Deep brown":0x86502f,"Dark":0x583421}[c.skin]||0xbc875e;
 const clothes=[0x375da0,0xb14270,0x437a63,0xb68535,0x634e83],shirt=clothes[i%clothes.length],hair=String(c.hair).includes("Grey")?0xaaaaaa:String(c.hair).includes("Brown")?0x68412b:0x241a20;
 let body=new T.Group();root.add(body);let scale=c.height==="Tall"?1.08:c.height==="Short"?.9:1;root.scale.setScalar(scale);
 let w=c.build==="Broad"||c.build==="Plus size"?.53:c.build==="Slim"?.35:.44;
 ball(body,shirt,0,1.23,0,w,.57,.29);ball(body,0x242d41,0,.78,0,w*.9,.25,.26);
 let head=new T.Group();head.position.set(0,2.02,0);body.add(head);
 ball(head,skin,0,0,0,.39,.47,.35);ball(head,skin,-.38,-.01,0,.09,.13,.09);ball(head,skin,.38,-.01,0,.09,.13,.09);
 if(c.hair!=="Bald"){ball(head,hair,0,.26,-.025,.4,.26,.35);if(String(c.hair).includes("long"))ball(head,hair,0,-.03,-.18,.42,.55,.22)}
 const eyes=[];for(let side of [-1,1]){let x=side*.15;let eye=new T.Group();eye.position.set(x,.075,.312);head.add(eye);ball(eye,0xfff5e9,0,0,0,.105,.079,.046);ball(eye,0x392923,0,0,.037,.045,.056,.021);ball(eye,0x191820,0,0,.052,.023,.034,.01);eyes.push(eye);let brow=ball(head,hair,x,.196,.30,.11,.024,.023);brow.rotation.z=side*.12}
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
function location(label){
 removeStage();stage=new T.Group();world.add(stage);
 const forest=/Forest|Mountain|village/i.test(label),beach=/Beach/i.test(label),station=/railway|station/i.test(label),night=/Night|Haunted/i.test(label)||station;
 world.background=new T.Color(night?0x18243e:beach?0x91c6dd:0x91b5c2);world.fog=new T.FogExp2(night?0x18243e:0x91b5c2,.027);
 block(stage,forest?0x507346:beach?0xd0bd8c:0x737c85,0,-.16,-6,60,.3,60);
 if(forest){for(let i=0;i<18;i++){let x=((i*19)%23)-11,z=-3-(i*13%16);if(Math.abs(x)<2)x+=3;mesh(stage,new T.CylinderGeometry(.15,.25,3.4,8),0x795739,x,1.65,z);ball(stage,0x376b40,x,3.4,z,.98,1.6,.98);ball(stage,0x54854d,x+.2,4.3,z,.8,1,.8)}}
 else if(beach){block(stage,0x4398b7,0,-.08,-12,60,.1,16);for(let i=0;i<8;i++)block(stage,0x6fb9cd,i*4-14,-.02,-6-i*.8,3,.04,.15)}
 else if(station){block(stage,0x8f8171,0,.12,-5,24,.28,4);block(stage,0x373944,0,.05,-8,40,.08,2);for(let i=0;i<15;i++)block(stage,0x65503d,i*1.2-8,.13,-8,.16,.1,2);for(let z of [-7.4,-8.6])block(stage,0xa6a4a5,0,.24,z,40,.06,.07);block(stage,0x86776e,0,3.3,-4,24,.2,4);for(let x of [-8,-4,4,8]){block(stage,0x545f6b,x,1.7,-4,.19,3.3,.19);ball(stage,0xffdf8f,x,3,-4,.23,.17,.23)}}
 else {for(let i=0;i<10;i++){let x=i*2.7-12,z=-7-(i%3);block(stage,[0x7d8795,0x9b8076,0x6c7988][i%3],x,2,z,2.2,4+(i%3),2);for(let j=0;j<3;j++)block(stage,0xf2ce8b,x,.9+j*.9,z+1.05,1.2,.42,.04)}}
 setKey=label;
}
window.PriviCinema3D={
 async init(cast,width,height){
  if(!T)T=await import("https://cdn.jsdelivr.net/npm/three@0.180.0/build/three.module.js");
  this.dispose();world=new T.Scene();camera=new T.PerspectiveCamera(39,width/height,.1,80);
  renderer=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true,alpha:false});renderer.setPixelRatio(1);renderer.setSize(width,height,false);renderer.outputColorSpace=T.SRGBColorSpace;
  world.add(new T.HemisphereLight(0xffebd7,0x556687,2.3));let sun=new T.DirectionalLight(0xffdfbf,2.2);sun.position.set(-5,9,6);world.add(sun);let rim=new T.DirectionalLight(0x9bbfff,1.6);rim.position.set(4,5,-4);world.add(rim);
  stage=null;setKey="";actors=cast.slice(0,20).map(actor);
 },
 draw(g,scene,time,index,local,level){
  if(!renderer)return false;
  let label=scene.background||"City street";if(setKey!==label)location(label);
  let visible=actors.filter(a=>a.name===scene.speaker||String(scene.text||"").toLowerCase().includes(a.name.toLowerCase()));if(!visible.length)visible=actors.slice(0,2);visible=visible.slice(0,4);
  actors.forEach((a,i)=>{
   let v=visible.indexOf(a);a.root.visible=v>=0;if(v<0)return;
   let speaking=a.name===scene.speaker,move=/walk|run|arrive|follow|leave|move|chase/i.test(scene.text||"");
   let phase=time* (move?4:1.6)+i*.8;let spread=visible.length===1?0:1.25;let x=(v-(visible.length-1)/2)*spread;
   a.root.position.set(x+(move?Math.sin(local*.7)*.25:0),0,0);
   a.root.rotation.y=(v===0?.1:-.1)+Math.sin(phase*.5)*.045;
   a.body.position.y=(move?.04:.012)*Math.sin(phase*2);
   a.head.rotation.y=Math.sin(phase*.6)*.09;a.head.rotation.z=Math.sin(phase*.4)*.035;
   const talk=speaking?level:0;a.mouth.scale.y=.009+talk*.095;a.lips.scale.y=.035+talk*.055;a.teeth.visible=talk>.25;
   a.eyes.forEach(e=>e.scale.y=(Math.sin(time*1.65+i*2)> .995)?.12:1);
   a.arms.forEach((arm,j)=>{arm.rotation.x=(move?.42:.1)*Math.sin(phase+j*Math.PI)-talk*.25;arm.rotation.z=(j?1:-1)*(.17+talk*.12)});
   a.legs.forEach((leg,j)=>leg.rotation.x=move?.32*Math.sin(phase+j*Math.PI):0);
  });
  let close=/Close|Medium/i.test(scene.shot||""),speaker=visible.find(a=>a.name===scene.speaker),focus=close&&speaker?speaker.root.position.x:0;
  camera.position.set(focus+Math.sin(local*.16+index)*.46,close?2.06:2.55,close?4.5:7.9+visible.length*.25);
  camera.lookAt(focus,close?1.85:1.35,0);renderer.render(world,camera);
  g.drawImage(renderer.domElement,0,0,960,540);return true;
 },
 dispose(){if(world){world.traverse(o=>{o.geometry?.dispose();o.material?.dispose()})}renderer?.dispose();renderer?.forceContextLoss();renderer=null;world=null;camera=null;actors=[];stage=null}
};
})();