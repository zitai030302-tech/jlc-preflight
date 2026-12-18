/* jlc-preflight v1.1 geometry DRC mirror. */
(function (root, factory) {
  if (typeof module !== "undefined" && module.exports) module.exports = factory();
  else root.JlcDrc = factory();
})(typeof self !== "undefined" ? self : this, function () {
  const RADIUS = .5, CELL = 1, MAX_PAIRS = 2000000, GEOMETRY_CAP = 60000, TOUCH = .001;
  const shape = item => {
    if (!item) return null;
    if (item.t === "seg") return {k:"seg",v:[+item.x1,+item.y1,+item.x2,+item.y2,+(item.w ?? item.width ?? .1)]};
    if (item.t === "flash") return {k:"flash",v:[+item.x,+item.y,+(item.w ?? 0),+(item.h ?? item.w ?? 0)]};
    if (item[0] === "seg") return {k:"seg",v:item.slice(1,6).map(Number)};
    if (item[0] === "flash") return {k:"flash",v:item.slice(1,5).map(Number)};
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
  const bbox=(s,m)=>s.k==="seg"?[Math.min(s.v[0],s.v[2])-s.v[4]/2-m,Math.min(s.v[1],s.v[3])-s.v[4]/2-m,Math.max(s.v[0],s.v[2])+s.v[4]/2+m,Math.max(s.v[1],s.v[3])+s.v[4]/2+m]:[s.v[0]-s.v[2]/2-m,s.v[1]-s.v[3]/2-m,s.v[0]+s.v[2]/2+m,s.v[1]+s.v[3]/2+m];
  function gridPairs(shapes){
    const bins=new Map(), pairs=[];
    for(let i=0;i<shapes.length;i++){
      const b=bbox(shapes[i],RADIUS),x0=Math.floor(b[0]/CELL),x1=Math.floor(b[2]/CELL),y0=Math.floor(b[1]/CELL),y1=Math.floor(b[3]/CELL);
      if((x1-x0+1)*(y1-y0+1)>MAX_PAIRS)return [[],true];
      for(let x=x0;x<=x1;x++)for(let y=y0;y<=y1;y++){const k=x+","+y;if(!bins.has(k))bins.set(k,[]);bins.get(k).push(i);}
    }
    for(const ids of bins.values()) if(ids.length*(ids.length-1)/2>=MAX_PAIRS) return [[],true];
    const seen=new Set();
    for(const ids of bins.values())for(let a=0;a<ids.length;a++)for(let b=a+1;b<ids.length;b++){
      const i=ids[a],j=ids[b],k=i<j?i+","+j:j+","+i;if(seen.has(k))continue;seen.add(k);pairs.push(i<j?[i,j]:[j,i]);if(pairs.length>=MAX_PAIRS)return [pairs,true];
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
  function runDrc(gerbers,holes,layerCount){
    const layers=layerCount|| (gerbers.some(g=>g.layer==="bottom_copper")?2:1),limit=layers<=2?.1:.09;
    const geometryTruncated=gerbers.some(g=>g.truncated||g.geometry_truncated),out={spacing_limit_mm:limit,spacing_min_mm:null,spacing_location:null,spacing_layers:[],spacing_violations:[],annular_ring_min_mm:null,annular_ring:[],drill_to_copper_min_mm:null,drill_to_copper_location:null,sampled:geometryTruncated,geometry_truncated:geometryTruncated,candidate_sampled:false,sample_cap:GEOMETRY_CAP,candidate_pair_cap:MAX_PAIRS,spacing_status:"advisory",notes:["近似几何，区域填充未纳入间距统计；请以 EDA DRC 和嘉立创工程审核为准。"]};
    for(const layer of ["top_copper","bottom_copper","inner_copper"]){const ss=[];for(const g of gerbers)if(g.layer===layer)for(const it of(g.geometry||[])){const s=shape(it);if(s)ss.push(s);}if(!ss.length)continue;const [best,bad,sampled]=spacing(ss,limit);if(sampled){out.sampled=true;out.candidate_sampled=true;}if(best){if(out.spacing_min_mm===null||best[0]<out.spacing_min_mm){out.spacing_min_mm=+best[0].toFixed(4);out.spacing_location={x:+best[1].toFixed(4),y:+best[2].toFixed(4)};}out.spacing_layers.push({layer,min_mm:+best[0].toFixed(4)});}else out.spacing_layers.push({layer,min_mm:null});for(const v of bad){v.layer=layer;out.spacing_violations.push(v);}}
    const hs=[];for(const h of(holes||[]))hs.push(Array.isArray(h)?[+h[0],+h[1],+h[2]||0]:[+h.x,+h.y,+(h.diameter??h.drill_mm??h.d??0)]);
    const pads=[],all=[];for(const g of gerbers)if(["top_copper","bottom_copper","inner_copper"].includes(g.layer))for(const it of(g.geometry||[])){const s=shape(it);if(s){all.push(s);if(s.k==="flash")pads.push(s.v);}}
    for(const h of hs){if(!h[2])continue;let own=null;for(const p of pads)if(Math.hypot(h[0]-p[0],h[1]-p[1])<=Math.max(p[2],p[3])/2+.06){const ring=(Math.min(p[2],p[3])-h[2])/2;out.annular_ring.push({ring_mm:+ring.toFixed(4),drill_mm:+h[2].toFixed(4),x:p[0],y:p[1]});if(out.annular_ring_min_mm===null||ring<out.annular_ring_min_mm)out.annular_ring_min_mm=+ring.toFixed(4);own=p;break;}if(all.length>100)continue;for(const s of all){if(own&&s.k==="flash"&&s.v===own)continue;const raw=s.k==="seg"?pointSeg(s.v,[h[0],h[1]]):Math.hypot(h[0]-s.v[0],h[1]-s.v[1])-Math.max(s.v[2],s.v[3])/2;const edge=raw-(s.k==="seg"?s.v[4]/2:0)-h[2]/2;if(edge<TOUCH)continue;if(out.drill_to_copper_min_mm===null||edge<out.drill_to_copper_min_mm){out.drill_to_copper_min_mm=+edge.toFixed(4);out.drill_to_copper_location={x:+h[0].toFixed(4),y:+h[1].toFixed(4)};}}}
    out.annular_ring_violations=out.annular_ring.filter(x=>x.ring_mm<.05);out.spacing_status=out.spacing_violations.length?"warn":(out.spacing_min_mm===null?"advisory":"pass");out.markers=out.spacing_violations.map(x=>({kind:"spacing",...x}));out.sampling_disclosure=out.candidate_sampled&&out.geometry_truncated?"解析几何已截断，且候选几何对达到 200 万上限，间距结果为已采样的近似值。":out.candidate_sampled?"候选几何对达到 200 万上限，间距结果为已采样的近似值。":out.geometry_truncated?"解析几何已截断，间距结果为已采样的近似值。":"采用 0.5mm 空间网格搜索并排除连通分量；区域填充未纳入间距统计。";out.metrics={"同层铜间距":{measured_mm:out.spacing_min_mm,limit_mm:limit,status:out.spacing_violations.length?"warn":(out.spacing_min_mm===null?"advisory":"pass"),position:out.spacing_location},"环宽":{measured_mm:out.annular_ring_min_mm,limit_mm:.05,status:out.annular_ring_violations.length?"warn":(out.annular_ring_min_mm===null?"advisory":"pass")},"孔边到铜":{measured_mm:out.drill_to_copper_min_mm,limit_mm:.1,status:out.drill_to_copper_min_mm===null?"advisory":(out.drill_to_copper_min_mm<.1?"warn":"pass"),position:out.drill_to_copper_location}};return out;
  }
  function findingsForDrc(m){const a=[];if(m.spacing_min_mm!==null)a.push({level:m.spacing_violations.length?"warn":"pass",title:`同层铜最小间距约 ${m.spacing_min_mm}mm（限值 ${m.spacing_limit_mm}mm）`,detail:m.spacing_violations.length?`发现 ${m.spacing_violations.length} 处低于限值。相接几何按连通处理，区域填充未统计。`:"未发现低于限值的独立几何对。"});else a.push({level:"advisory",title:"同层铜间距未在 0.5mm 搜索半径内测得",detail:"未找到可测的独立铜几何对，最小间距记为 null，可理解为 ≥0.5mm。区域填充未统计。"});if(m.annular_ring_min_mm!==null)a.push({level:m.annular_ring_violations.length?"warn":"pass",title:`最小焊盘环宽约 ${m.annular_ring_min_mm}mm（建议 ≥0.05mm）`,detail:"过孔/焊盘与钻孔同心匹配的近似结果。"});return a;}
  return {runDrc,findingsForDrc};
});
