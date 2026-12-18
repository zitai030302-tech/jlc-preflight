/* jlc-preflight v1.4 geometry DRC mirror. */
(function (root, factory) {
  if (typeof module !== "undefined" && module.exports) module.exports = factory();
  else root.JlcDrc = factory();
})(typeof self !== "undefined" ? self : this, function () {
  const RADIUS = .5, CELL = 1, MAX_PAIRS = 2000000, DFM_MAX_PAIRS = 200000, GEOMETRY_CAP = 60000, TOUCH = .001;
  const shape = item => {
    if (!item) return null;
    if (item.t === "seg") return {k:"seg",v:[+item.x1,+item.y1,+item.x2,+item.y2,+(item.w ?? item.width ?? .1)]};
    if (item.t === "flash") return {k:"flash",v:[+item.x,+item.y,+(item.w ?? 0),+(item.h ?? item.w ?? 0)]};
    if (item[0] === "seg") return {k:"seg",v:item.slice(1,6).map(Number)};
    if (item[0] === "flash") return {k:"flash",v:item.slice(1,5).map(Number)};
    return null;
  };
  const openingShape = item => {
    const s=shape(item); if(s) return s;
    if(item && item.t==="region" && Array.isArray(item.pts) && item.pts.length>=3){
      const xs=item.pts.map(p=>+p[0]), ys=item.pts.map(p=>+p[1]);
      const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
      if(x1>x0&&y1>y0)return {k:"flash",v:[(x0+x1)/2,(y0+y1)/2,x1-x0,y1-y0]};
    }
    if(Array.isArray(item)&&item[0]==="region"&&Array.isArray(item[1])&&item[1].length>=3){
      const xs=item[1].map(p=>+p[0]),ys=item[1].map(p=>+p[1]);
      const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
      if(x1>x0&&y1>y0)return {k:"flash",v:[(x0+x1)/2,(y0+y1)/2,x1-x0,y1-y0]};
    }
    return null;
  };
  const pointSeg = (a,p) => { const dx=a[2]-a[0],dy=a[3]-a[1],dd=dx*dx+dy*dy; if(dd<1e-18)return Math.hypot(p[0]-a[0],p[1]-a[1]); const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/dd)); return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy); };
  const orient=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
  const on=(a,b,p)=>Math.min(a[0],b[0])-1e-9<=p[0]&&p[0]<=Math.max(a[0],b[0])+1e-9&&Math.min(a[1],b[1])-1e-9<=p[1]&&p[1]<=Math.max(a[1],b[1])+1e-9;
  const hit=(a,b)=>{const a1=a.slice(0,2),a2=a.slice(2,4),b1=b.slice(0,2),b2=b.slice(2,4),o=[orient(a1,a2,b1),orient(a1,a2,b2),orient(b1,b2,a1),orient(b1,b2,a2)];return o[0]*o[1]<0&&o[2]*o[3]<0||Math.abs(o[0])<1e-9&&on(a1,a2,b1)||Math.abs(o[1])<1e-9&&on(a1,a2,b2)||Math.abs(o[2])<1e-9&&on(b1,b2,a1)||Math.abs(o[3])<1e-9&&on(b1,b2,a2);};
  const segSeg=(a,b)=>hit(a,b)?0:Math.min(pointSeg(b,[a[0],a[1]]),pointSeg(b,[a[2],a[3]]),pointSeg(a,[b[0],b[1]]),pointSeg(a,[b[2],b[3]]));
  const pointRect=(x,y,r)=>Math.hypot(Math.max(r[0]-x,0,x-r[2]),Math.max(r[1]-y,0,y-r[3]));
  const segRect=(a,r)=>{
    const e=[[r[0],r[1],r[2],r[1]],[r[2],r[1],r[2],r[3]],[r[2],r[3],r[0],r[3]],[r[0],r[3],r[0],r[1]]];
    if(e.some(x=>hit(a,x)))return 0;
    return Math.min(pointRect(a[0],a[1],r),pointRect(a[2],a[3],r),...[[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]].map(p=>pointSeg(a,p)));
  };
  const pair=(a,b)=>{
    if(a.k==="seg"&&b.k==="seg")return [Math.max(0,segSeg(a.v,b.v)-a.v[4]/2-b.v[4]/2),(a.v[0]+a.v[2])/2,(a.v[1]+a.v[3])/2];
    if(a.k==="flash"&&b.k==="seg")return pair(b,a);
    if(a.k==="seg"){const raw=segRect(a.v,[b.v[0]-b.v[2]/2,b.v[1]-b.v[3]/2,b.v[0]+b.v[2]/2,b.v[1]+b.v[3]/2]);return [Math.max(0,raw-a.v[4]/2),b.v[0],b.v[1]];}
    const A=[a.v[0]-a.v[2]/2,a.v[1]-a.v[3]/2,a.v[0]+a.v[2]/2,a.v[1]+a.v[3]/2],B=[b.v[0]-b.v[2]/2,b.v[1]-b.v[3]/2,b.v[0]+b.v[2]/2,b.v[1]+b.v[3]/2];
    return [Math.hypot(Math.max(A[0]-B[2],B[0]-A[2],0),Math.max(A[1]-B[3],B[1]-A[3],0)),(a.v[0]+b.v[0])/2,(a.v[1]+b.v[1])/2];
  };
  const allShapes=(gerbers,layers,openings=false,cap=0)=>{const out=[];let truncated=false;for(const g of gerbers)if(layers.includes(g.layer))for(const it of(g.geometry||[])){const s=openings?openingShape(it):shape(it);if(s){if(cap&&out.length>=cap){truncated=true;continue;}out.push(s);}}out.truncated=truncated;return out;};
  const pointIn=(x,y,s,m=0)=>s.k==="flash"?(Math.abs(x-s.v[0])<=s.v[2]/2+m&&Math.abs(y-s.v[1])<=s.v[3]/2+m):pointSeg(s.v,[x,y])<=s.v[4]/2+m;
  const segmentCoords=it=>it&&it.t==="seg"?[+it.x1,+it.y1,+it.x2,+it.y2]:Array.isArray(it)&&it[0]==="seg"?it.slice(1,5).map(Number):null;
  const regionPoints=it=>it&&it.t==="region"?it.pts:Array.isArray(it)&&it[0]==="region"?it[1]:null;
  const geometryBox=it=>{const pts=regionPoints(it);if(pts&&pts.length)return [Math.min(...pts.map(p=>p[0])),Math.min(...pts.map(p=>p[1])),Math.max(...pts.map(p=>p[0])),Math.max(...pts.map(p=>p[1]))];const s=segmentCoords(it);if(s)return [Math.min(s[0],s[2]),Math.min(s[1],s[3]),Math.max(s[0],s[2]),Math.max(s[1],s[3])];if(it&&it.t==="flash")return [it.x-it.w/2,it.y-it.h/2,it.x+it.w/2,it.y+it.h/2];if(Array.isArray(it)&&it[0]==="flash")return [it[1]-it[3]/2,it[2]-it[4]/2,it[1]+it[3]/2,it[2]+it[4]/2];return null;};
  const endpointPairs=(segs,cell=.01,cap=DFM_MAX_PAIRS)=>{
    const bins=new Map(), pairs=[], seen=new Set();
    const add=(x,y,i)=>{const k=Math.floor(x/cell)+","+Math.floor(y/cell);if(!bins.has(k))bins.set(k,[]);bins.get(k).push(i);};
    for(let i=0;i<segs.length;i++){add(segs[i][0],segs[i][1],i);add(segs[i][2],segs[i][3],i);}
    for(let i=0;i<segs.length;i++)for(const e of [[segs[i][0],segs[i][1]],[segs[i][2],segs[i][3]]]){
      const cx=Math.floor(e[0]/cell),cy=Math.floor(e[1]/cell);
      for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++){const ids=bins.get((cx+dx)+","+(cy+dy))||[];for(const j of ids)if(j>i){const k=i+","+j;if(seen.has(k))continue;seen.add(k);pairs.push([i,j]);if(pairs.length>=cap)return [pairs,true];}}
    }
    return [pairs,false];
  };
  const appendClosedCutouts=(outlineGs,ob,cutouts)=>{
    if(!ob)return false;
    const segs=[];
    for(const g of outlineGs)for(const it of(g.geometry||[])){const s=segmentCoords(it);if(s)segs.push(s);}
    let sampled=false;if(segs.length>GEOMETRY_CAP){segs.length=GEOMETRY_CAP;sampled=true;}
    const parent=segs.map((_,i)=>i), find=i=>{while(parent[i]!==i){parent[i]=parent[parent[i]];i=parent[i];}return i;}, union=(a,b)=>{a=find(a);b=find(b);if(a!==b)parent[b]=a;};
    const near=(a,b)=>Math.min(Math.hypot(a[0]-b[0],a[1]-b[1]),Math.hypot(a[0]-b[2],a[1]-b[3]),Math.hypot(a[2]-b[0],a[3]-b[1]),Math.hypot(a[2]-b[2],a[3]-b[3]))<=.001;
    const ep=endpointPairs(segs,.01,DFM_MAX_PAIRS);sampled=sampled||ep[1];for(const [i,j] of ep[0])if(near(segs[i],segs[j]))union(i,j);
    const groups=new Map();for(let i=0;i<segs.length;i++){const k=find(i);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(segs[i]);}
    for(const group of groups.values()){
      if(group.length<3)continue;
      const xs=group.flatMap(s=>[s[0],s[2]]),ys=group.flatMap(s=>[s[1],s[3]]),q=[Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];
      if(q[0]<=ob[0]+.01||q[1]<=ob[1]+.01||q[2]>=ob[2]-.01||q[3]>=ob[3]-.01)continue;
      const x=(q[0]+q[2])/2,y=(q[1]+q[3])/2;
      if(cutouts.length<GEOMETRY_CAP&&!cutouts.some(c=>Math.abs(c.x-x)<.001&&Math.abs(c.y-y)<.001))cutouts.push({width_mm:+(q[2]-q[0]).toFixed(4),height_mm:+(q[3]-q[1]).toFixed(4),x:+x.toFixed(4),y:+y.toFixed(4)});
    }
    return sampled;
  };
  const acute=(ss)=>{const all=ss.filter(s=>s.k==="seg"),truncated=all.length>GEOMETRY_CAP,segs=truncated?all.slice(0,GEOMETRY_CAP):all,out=[];
    const raw=segs.map(s=>s.v),ep=endpointPairs(raw,.01,DFM_MAX_PAIRS),seen=new Set();
    for(const [i,j] of ep[0]){const a=raw[i],b=raw[j],ae=[[a[0],a[1],a[2],a[3]],[a[2],a[3],a[0],a[1]]],be=[[b[0],b[1],b[2],b[3]],[b[2],b[3],b[0],b[1]]];let f=null;for(const u of ae)for(const v of be)if(Math.hypot(u[0]-v[0],u[1]-v[1])<=.001){f=[u[0],u[1],u[2]-u[0],u[3]-u[1],v[2]-v[0],v[3]-v[1]];break;}if(!f)continue;const nu=Math.hypot(f[2],f[3]),nv=Math.hypot(f[4],f[5]);if(!nu||!nv)continue;const c=Math.max(-1,Math.min(1,(f[2]*f[4]+f[3]*f[5])/(nu*nv))),ang=Math.acos(c)*180/Math.PI;if(ang<30)out.push({angle_deg:+ang.toFixed(2),x:+f[0].toFixed(4),y:+f[1].toFixed(4)});}
    out.sampled=truncated||ep[1];return out;};
  const bbox=(s,m)=>s.k==="seg"?[Math.min(s.v[0],s.v[2])-s.v[4]/2-m,Math.min(s.v[1],s.v[3])-s.v[4]/2-m,Math.max(s.v[0],s.v[2])+s.v[4]/2+m,Math.max(s.v[1],s.v[3])+s.v[4]/2+m]:[s.v[0]-s.v[2]/2-m,s.v[1]-s.v[3]/2-m,s.v[0]+s.v[2]/2+m,s.v[1]+s.v[3]/2+m];
  const pointGrid=(shapes,cell=CELL,cap=DFM_MAX_PAIRS)=>{const bins=new Map(),large=[],index={shapes,bins,large,sampled:false,cap,queryCap:512};for(let i=0;i<shapes.length;i++){const b=bbox(shapes[i],0),x0=Math.floor(b[0]/cell),x1=Math.floor(b[2]/cell),y0=Math.floor(b[1]/cell),y1=Math.floor(b[3]/cell),n=(x1-x0+1)*(y1-y0+1);if(n>128){if(large.length<cap)large.push(i);else index.sampled=true;continue;}for(let x=x0;x<=x1;x++)for(let y=y0;y<=y1;y++){const k=x+","+y;if(!bins.has(k))bins.set(k,[]);bins.get(k).push(i);}}return index;};
  const pointGridHas=(index,x,y)=>{const ids=(index.bins.get(Math.floor(x/CELL)+","+Math.floor(y/CELL))||[]),seen=new Set(),all=ids.concat(index.large);let n=0;for(const i of all){if(seen.has(i))continue;seen.add(i);if(++n>index.queryCap){index.sampled=true;break;}if(pointIn(x,y,index.shapes[i]))return true;}return false;};
  const pointGridIds=(index,x,y)=>{const ids=(index.bins.get(Math.floor(x/CELL)+","+Math.floor(y/CELL))||[]),seen=new Set(),out=[];for(const i of ids.concat(index.large)){if(seen.has(i))continue;seen.add(i);if(out.length>=index.queryCap){index.sampled=true;break;}out.push(i);}return out;};
  function gridPairs(shapes,radius=RADIUS,cap=MAX_PAIRS){
    const bins=new Map(), pairs=[];
    for(let i=0;i<shapes.length;i++){
      const b=bbox(shapes[i],radius),x0=Math.floor(b[0]/CELL),x1=Math.floor(b[2]/CELL),y0=Math.floor(b[1]/CELL),y1=Math.floor(b[3]/CELL);
      if((x1-x0+1)*(y1-y0+1)>cap)return [[],true];
      for(let x=x0;x<=x1;x++)for(let y=y0;y<=y1;y++){const k=x+","+y;if(!bins.has(k))bins.set(k,[]);bins.get(k).push(i);}
    }
    for(const ids of bins.values()) if(ids.length*(ids.length-1)/2>=cap) return [[],true];
    const seen=new Set();
    for(const ids of bins.values())for(let a=0;a<ids.length;a++)for(let b=a+1;b<ids.length;b++){
      const i=ids[a],j=ids[b],k=i<j?i+","+j:j+","+i;if(seen.has(k))continue;seen.add(k);pairs.push(i<j?[i,j]:[j,i]);if(pairs.length>=cap)return [pairs,true];
    }
    return [pairs,false];
  }
  function spacing(shapes,limit){
    const [pairs,sampled]=gridPairs(shapes), parent=shapes.map((_,i)=>i), rank=shapes.map(()=>0);
    const find=i=>{while(parent[i]!==i){parent[i]=parent[parent[i]];i=parent[i];}return i;};
    const union=(a,b)=>{a=find(a);b=find(b);if(a===b)return;if(rank[a]<rank[b]){const t=a;a=b;b=t;}parent[b]=a;if(rank[a]===rank[b])rank[a]++;};
    const measured=[];
    for(const [i,j] of pairs){const z=pair(shapes[i],shapes[j]);if(z[0]<=TOUCH)union(i,j);else if(z[0]<RADIUS)measured.push([i,j,z]);}
    let best=null;const bad=[];
    for(const [i,j,z] of measured){if(find(i)===find(j))continue;if(!best||z[0]<best[0])best=z;if(z[0]+1e-7<limit)bad.push({distance_mm:+z[0].toFixed(4),limit_mm:limit,x:+z[1].toFixed(4),y:+z[2].toFixed(4)});}
    return [best,bad,sampled];
  }
  function runDrc(gerbers,holes,layerCount,profile={}){
    const layers=layerCount|| (gerbers.some(g=>g.layer==="bottom_copper")?2:1),limit=(profile.name||"嘉立创")==="嘉立创"?(layers<=2?.1:.09):Number(profile.spacing_mm||.1),ringLimit=Number(profile.annular_mm||.05);
    const geometryTruncated=gerbers.some(g=>g.truncated||g.geometry_truncated),out={spacing_limit_mm:limit,spacing_min_mm:null,spacing_location:null,spacing_layers:[],spacing_violations:[],annular_ring_min_mm:null,annular_ring:[],drill_to_copper_min_mm:null,drill_to_copper_location:null,sampled:geometryTruncated,geometry_truncated:geometryTruncated,candidate_sampled:false,sample_cap:GEOMETRY_CAP,candidate_pair_cap:MAX_PAIRS,spacing_status:"advisory",notes:["近似几何，区域填充未纳入间距统计；请以 EDA DRC 和嘉立创工程审核为准。"]};
    for(const layer of ["top_copper","bottom_copper","inner_copper"]){const ss=[];for(const g of gerbers)if(g.layer===layer)for(const it of(g.geometry||[])){const s=shape(it);if(!s)continue;if(ss.length>=GEOMETRY_CAP){out.dfm_sampled=true;continue;}ss.push(s);}if(!ss.length)continue;const [best,bad,sampled]=spacing(ss,limit);if(sampled){out.sampled=true;out.candidate_sampled=true;}if(best){if(out.spacing_min_mm===null||best[0]<out.spacing_min_mm){out.spacing_min_mm=+best[0].toFixed(4);out.spacing_location={x:+best[1].toFixed(4),y:+best[2].toFixed(4)};}out.spacing_layers.push({layer,min_mm:+best[0].toFixed(4)});}else out.spacing_layers.push({layer,min_mm:null});for(const v of bad){v.layer=layer;out.spacing_violations.push(v);}}
    const hs=[];for(const d of(holes||[])){if(Array.isArray(d)){if(d.length>=3)hs.push([+d[0],+d[1],+d[2]||0]);continue;}if(d&&Array.isArray(d.holeList)){for(const h of d.holeList)hs.push([+h.x,+h.y,+(h.diameter??h.drill_mm??h.d??0)]);continue;}if(d&&Array.isArray(d.holes)){for(const h of d.holes)hs.push(Array.isArray(h)?[+h[0],+h[1],+h[2]||0]:[+h.x,+h.y,+(h.diameter??h.drill_mm??h.d??0)]);continue;}if(d&&d.x!==undefined&&d.y!==undefined)hs.push([+d.x,+d.y,+(d.diameter??d.drill_mm??d.d??0)]);}
    const pads=[],all=[];for(const g of gerbers)if(["top_copper","bottom_copper","inner_copper"].includes(g.layer))for(const it of(g.geometry||[])){const s=shape(it);if(s){all.push(s);if(s.k==="flash")pads.push(s);}}
    const padGrid=pointGrid(pads);for(const h of hs){if(!h[2])continue;let own=null;for(const pi of pointGridIds(padGrid,h[0],h[1])){const p=pads[pi].v;if(Math.hypot(h[0]-p[0],h[1]-p[1])<=Math.max(p[2],p[3])/2+.06){const ring=(Math.min(p[2],p[3])-h[2])/2;out.annular_ring.push({ring_mm:+ring.toFixed(4),drill_mm:+h[2].toFixed(4),x:p[0],y:p[1]});if(out.annular_ring_min_mm===null||ring<out.annular_ring_min_mm)out.annular_ring_min_mm=+ring.toFixed(4);own=p;break;}}if(padGrid.sampled)out.dfm_sampled=true;if(all.length>100)continue;for(const s of all){if(own&&s.k==="flash"&&s.v===own)continue;const raw=s.k==="seg"?pointSeg(s.v,[h[0],h[1]]):Math.hypot(h[0]-s.v[0],h[1]-s.v[1])-Math.max(s.v[2],s.v[3])/2;const edge=raw-(s.k==="seg"?s.v[4]/2:0)-h[2]/2;if(edge<TOUCH)continue;if(out.drill_to_copper_min_mm===null||edge<out.drill_to_copper_min_mm){out.drill_to_copper_min_mm=+edge.toFixed(4);out.drill_to_copper_location={x:+h[0].toFixed(4),y:+h[1].toFixed(4)};}}}
    out.annular_ring_violations=out.annular_ring.filter(x=>x.ring_mm<ringLimit);out.annular_ring_limit_mm=ringLimit;
    // DFM geometry extensions.  These mirror the Python advisory fields.
    out.mask_sliver={};out.mask_sliver_violations=[];
    for(const [side,ml] of [["top","top_mask"],["bottom","bottom_mask"]]){const ss=allShapes(gerbers,[ml],true,GEOMETRY_CAP),bad=[];let best=null,sampled=!!ss.truncated;if(ss.length>1){const gp=gridPairs(ss,.5,DFM_MAX_PAIRS);sampled=sampled||gp[1];for(const [i,j] of gp[0]){const z=pair(ss[i],ss[j]);if(z[0]<.5){if(!best||z[0]<best[0])best=z;if(z[0]>1e-7&&z[0]+1e-7<.1)bad.push({side,distance_mm:+z[0].toFixed(4),limit_mm:.1,x:+z[1].toFixed(4),y:+z[2].toFixed(4)});}}}out.mask_sliver[side]={min_mm:best?+best[0].toFixed(4):null,violations:bad,sampled};out.mask_sliver_violations.push(...bad);if(sampled)out.dfm_sampled=true;}
    out.mask_sliver_min_mm=out.mask_sliver_violations.length?Math.min(...out.mask_sliver_violations.map(v=>v.distance_mm)):null;
    out.copper_acute_junctions=[];for(const layer of ["top_copper","bottom_copper","inner_copper"]){const av=acute(allShapes(gerbers,[layer],false,GEOMETRY_CAP));if(av.sampled)out.dfm_sampled=true;out.copper_acute_junctions.push(...av.map(v=>({...v,layer})));}
    out.copper_sliver={acute_junctions:out.copper_acute_junctions,spacing_subset:out.spacing_violations,approximate:true};
    out.via_in_pad=[];const sides=[["top_paste","top_mask"],["bottom_paste","bottom_mask"]],openingCache=new Map(),openingIndex=new Map();for(const [pl,ml] of sides){openingCache.set(pl,allShapes(gerbers,[pl],true,GEOMETRY_CAP));openingCache.set(ml,allShapes(gerbers,[ml],true,GEOMETRY_CAP));openingIndex.set(pl,pointGrid(openingCache.get(pl)));openingIndex.set(ml,pointGrid(openingCache.get(ml)));if(openingCache.get(pl).truncated||openingCache.get(ml).truncated||openingIndex.get(pl).sampled||openingIndex.get(ml).sampled)out.dfm_sampled=true;}for(const h of hs){if(!h[2])continue;let ok=false;for(const [pl,ml] of sides)if(pointGridHas(openingIndex.get(pl),h[0],h[1])&&pointGridHas(openingIndex.get(ml),h[0],h[1])){ok=true;break;}if(ok)out.via_in_pad.push({x:+h[0].toFixed(4),y:+h[1].toFixed(4),drill_mm:+h[2].toFixed(4)});}if([...openingIndex.values()].some(x=>x.sampled))out.dfm_sampled=true;out.via_in_pad_count=out.via_in_pad.length;
    /* Slots may arrive as structured hole records.  Outline regions are a
       conservative source for internal cutout dimensions, matching Python. */
    out.slots_routs={count:0,slots:[],internal_cutouts:[],cutout_count:0,approximate:true};
    for(const d of (holes||[])){const source=d&&Array.isArray(d.slotList)?d.slotList:(d&&Array.isArray(d.slots)?d.slots:([d]));for(const h of source)if(h&&(h.slot||h.type==="slot"||h.x1!==undefined||h.length_mm!==undefined||Array.isArray(h))){const x1=+(h.x1??h.start_x??h.x??h[0]??0),y1=+(h.y1??h.start_y??h.y??h[1]??0),x2=+(h.x2??h.end_x??x1),y2=+(h.y2??h.end_y??y1),dia=+(h[4]||h[2]||h.diameter||h.diameter_mm||h.d||0);if(h.length_mm===undefined&&x1===x2&&y1===y2&&Array.isArray(h)&&h.length<5)continue;out.slots_routs.slots.push({length_mm:h.length_mm??+Math.hypot(x2-x1,y2-y1).toFixed(4),diameter_mm:dia,x:+((x1+x2)/2).toFixed(4),y:+((y1+y2)/2).toFixed(4)});out.slots_routs.count++;}}
    const ogs=gerbers.filter(g=>g.layer==="outline"), boxes=[];for(const g of ogs)for(const it of g.geometry||[]){const q=geometryBox(it);if(q)boxes.push(q);}const ob=ogs.find(g=>g.bbox)?.bbox||(boxes.length?[Math.min(...boxes.map(q=>q[0])),Math.min(...boxes.map(q=>q[1])),Math.max(...boxes.map(q=>q[2])),Math.max(...boxes.map(q=>q[3]))]:null);
    if(ob)for(const g of ogs)for(const it of g.geometry||[]){const pts=regionPoints(it);if(!pts||pts.length<3)continue;const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]),q=[Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];if(q[0]>ob[0]+.01&&q[1]>ob[1]+.01&&q[2]<ob[2]-.01&&q[3]<ob[3]-.01&&out.slots_routs.internal_cutouts.length<GEOMETRY_CAP)out.slots_routs.internal_cutouts.push({width_mm:+(q[2]-q[0]).toFixed(4),height_mm:+(q[3]-q[1]).toFixed(4),x:+((q[0]+q[2])/2).toFixed(4),y:+((q[1]+q[3])/2).toFixed(4)});}
    if(appendClosedCutouts(ogs,ob,out.slots_routs.internal_cutouts))out.dfm_sampled=true;
    out.slots_routs.cutout_count=out.slots_routs.internal_cutouts.length;out.slot_count=out.slots_routs.count;out.internal_cutout_count=out.slots_routs.cutout_count;
    const cast=[];if(ob)for(const h of hs){const e=Math.min(Math.abs(h[0]-ob[0]),Math.abs(h[0]-ob[2]),Math.abs(h[1]-ob[1]),Math.abs(h[1]-ob[3]));if(e<=h[2]/2+.03)cast.push({x:+h[0].toFixed(4),y:+h[1].toFixed(4),drill_mm:+h[2].toFixed(4)});}out.castellated={flagged:cast.length>0,holes:cast,count:cast.length,approximate:true};out.castellated_count=cast.length;
    out.spacing_status=out.spacing_violations.length?"warn":(out.spacing_min_mm===null?"advisory":"pass");out.markers=out.spacing_violations.map(x=>({kind:"spacing",...x}));out.dfm_sampled=!!out.dfm_sampled;out.sampling_disclosure=out.candidate_sampled&&out.geometry_truncated?"解析几何已截断，且候选几何对达到 200 万上限，间距结果为已采样的近似值。":out.candidate_sampled?"候选几何对达到 200 万上限，间距结果为已采样的近似值。":out.geometry_truncated?"解析几何已截断，间距结果为已采样的近似值。":"采用 0.5mm 空间网格搜索并排除连通分量；区域填充未纳入间距统计。";if(out.dfm_sampled){out.sampled=true;out.sampling_disclosure += ` 几何采样上限 ${GEOMETRY_CAP} 个图元或 ${DFM_MAX_PAIRS} 对，已抽样。`;out.info_items=[...(out.info_items||[]),`几何采样上限 ${GEOMETRY_CAP} 个图元或 ${DFM_MAX_PAIRS} 对，已抽样。`];}out.metrics={"同层铜间距":{measured_mm:out.spacing_min_mm,limit_mm:limit,status:out.spacing_violations.length?"warn":(out.spacing_min_mm===null?"advisory":"pass"),position:out.spacing_location},"环宽":{measured_mm:out.annular_ring_min_mm,limit_mm:ringLimit,status:out.annular_ring_violations.length?"warn":(out.annular_ring_min_mm===null?"advisory":"pass")},"孔边到铜":{measured_mm:out.drill_to_copper_min_mm,limit_mm:.1,status:out.drill_to_copper_min_mm===null?"advisory":(out.drill_to_copper_min_mm<.1?"warn":"pass"),position:out.drill_to_copper_location},"阻焊桥":{measured_mm:out.mask_sliver_violations.length?Math.min(...out.mask_sliver_violations.map(v=>v.distance_mm)):null,limit_mm:.1,status:out.mask_sliver_violations.length?"warn":"advisory"}};return out;
  }
  function findingsForDrc(m){const a=[];if(m.spacing_min_mm!==null)a.push({level:m.spacing_violations.length?"warn":"pass",title:`同层铜最小间距约 ${m.spacing_min_mm}mm（限值 ${m.spacing_limit_mm}mm）`,detail:m.spacing_violations.length?`发现 ${m.spacing_violations.length} 处低于限值。相接几何按连通处理，区域填充未统计。`:"未发现低于限值的独立几何对。"});else a.push({level:"advisory",title:"同层铜间距未在 0.5mm 搜索半径内测得",detail:"未找到可测的独立铜几何对，最小间距记为 null，可理解为 ≥0.5mm。区域填充未统计。"});if(m.annular_ring_min_mm!==null)a.push({level:m.annular_ring_violations.length?"warn":"pass",title:`最小焊盘环宽约 ${m.annular_ring_min_mm}mm（建议 ≥${m.annular_ring_limit_mm??.05}mm）`,detail:"过孔/焊盘与钻孔同心匹配的近似结果。"});if((m.mask_sliver_violations||[]).length)a.push({level:"warn",title:`阻焊桥近似小于 0.1mm（${m.mask_sliver_violations.length} 处）`,detail:"同面阻焊开窗按包络估算，请以 EDA DRC 复核。"});else if(m.mask_sliver)a.push({level:"advisory",title:"阻焊桥检查为近似值",detail:"仅统计可解析的阻焊开窗几何。"});if((m.via_in_pad||[]).length)a.push({level:"warn",title:`疑似 Via-in-pad（${m.via_in_pad.length} 处）`,detail:"钻孔中心落在同面钢网与阻焊开窗内，请确认是否有意设计。"});if((m.copper_acute_junctions||[]).length)a.push({level:"advisory",title:`疑似铜箔锐角/酸陷阱（${m.copper_acute_junctions.length} 处）`,detail:"按线段端点小于 30° 的近似筛选；铜箔窄颈只复用间距子集。"});if(m.slots_routs&&(m.slots_routs.count||m.slots_routs.cutout_count))a.push({level:"advisory",title:`槽孔/内部切口 ${m.slots_routs.count+m.slots_routs.cutout_count} 处`,detail:"尺寸来自 Excellon G85 或板框包络解析。"});if(m.castellated&&m.castellated.flagged)a.push({level:"warn",title:`检测到板边相交金属化孔（${m.castellated.count} 处）`,detail:"依据板框包围盒近似判断。"});if(m.dfm_sampled)a.push({level:"advisory",title:"几何采样上限已启用",detail:m.sampling_disclosure||"部分几何已抽样，请以 EDA DRC 复核。"});return a;}
  return {runDrc,findingsForDrc};
});
