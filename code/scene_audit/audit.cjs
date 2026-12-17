// Static screening only, based on the SPARS artifact cited in README.md.
const fs = require('node:fs')
const directory = process.argv[2]
const audit = (s,scale=1.6)=>{
const nodes=s.split('\n').map(l=>l.split('//')[0]).filter(l=>l.includes('|'));const frames={},tasks=[],cmds=[];
let hit=(a,b)=>a[0]<b[2]&&b[0]<a[2]&&a[1]<b[3]&&b[1]<a[3]
for(let l of nodes){let d=l.indexOf('|');let v=l.match(/Bounds\[([^\]]+)\]/);if(!v)throw new Error(l)
let [x,y,w,h]=v[1].trim().split(/\s+/).map(k=>Math.trunc((parseInt(k)||0)/scale))
if(d&&!frames[d-2])throw new Error(l)
let [px,py,vis]=frames[d-2]||[0,0,true]; x+=px;y+=py;if(w<0){x+=w;w*=-1}if(h<0){y+=h;h*=-1}if(l.includes('SURFACE_NODE'))vis=!l.includes('Region [Empty]');frames[d]=[x,y,vis];if(!vis||!w||!h)continue
let type=['Image:','Text:','CornerRadius','Rect','Circle'].find(k=>l.includes(k));if(!type)continue;
if(type=='Text:'){let m=l.match(/Text:\s*\["([^"]*)"[^"]*"([^"]+)"\s*(\d+)/);if(!m)throw new Error(l);let f=Math.trunc(+m[3]/scale);type='Text:'+m[2]+'_'+f;let bytes=Buffer.byteLength(m[1]);w=Math.fround(bytes*f*.55);h=f*1.25}
if(type=='Circle'){let r=Math.min(w,h)/2;x+=w/2-r;y+=h/2-r;w=2*r;h=2*r}
let box=[x,y,x+w,y+h],found=false;
cmds.push({type,box})
for(let t of tasks.slice(-5).reverse()){if(type==t.type&&type!='Image:'){t.prim.push(box);t.box=t.box.map((v,i)=>i<2?Math.min(v,box[i]):Math.max(v,box[i]));found=true;break}if(hit(t.box,box))break}
if(!found)tasks.push({box,type,prim:[box]})
}
let batch=0,near=0,boxes=0,conservative=0,circ=0,cPairs=0
for(let i=0;i<tasks.length;i++){let a=tasks[i];if(a.type==='Circle')circ++;for(let b of tasks.slice(i+1,i+3)){if(!hit(a.box,b.box))continue;boxes++;if(a.type==='Circle'&&b.type==='Circle')cPairs++;
if(a.prim.some(p=>b.prim.some(q=>hit(p,q))))continue;
batch++; if(a.type.startsWith('Text')||b.type.startsWith('Text'))continue;
conservative++;if(!a.prim.some(p=>b.prim.some(q=>hit([p[0]-2,p[1]-2,p[2]+2,p[3]+2],q))))near++
}}
let cc=cmds.filter(t=>t.type=='Circle');let pairs=0;cc.forEach((a,i)=>cc.slice(i+1).forEach(b=>{if(hit(a.box,b.box))pairs++}))
return [cc.length,pairs,circ,cPairs,tasks.length,boxes,batch,conservative,near]
}
console.log("scene,circle_commands,circle_box_intersections,estimated_circle_batches,nearby_intersecting_circle_batches,estimated_tasks,nearby_task_AABB_hits,disjoint_member_boxes,disjoint_nontext,disjoint_nontext_2px_margin")
for (const file of fs.readdirSync(directory).filter(f=>/-X(5|T)\.txt$/.test(f)).sort()) {
    console.log([file, ...audit(fs.readFileSync(directory + '/' + file, 'utf8'))].join(','))
}
