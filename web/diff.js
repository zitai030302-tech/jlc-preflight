/* Metadata-only local revision diff mirror. Gerber bytes are parsed by the host UI. */
export function mapDiff(oldRows={},newRows={}){
  const a=new Set(Object.keys(oldRows)), b=new Set(Object.keys(newRows));
  const added=[...b].filter(k=>!a.has(k)).sort(), removed=[...a].filter(k=>!b.has(k)).sort();
  const changed=[...a].filter(k=>b.has(k)&&JSON.stringify(oldRows[k])!==JSON.stringify(newRows[k])).sort().map(designator=>({designator,old:oldRows[designator],new:newRows[designator]}));
  return {added,removed,changed,value_changes:changed.filter(x=>x.old&&x.new&&x.old.value!==x.new.value).map(x=>({...x,old_value:x.old.value||'',new_value:x.new.value||''})),changed_any:!!(added.length||removed.length||changed.length)};
}
export function diffMetadata(oldData,newData){
 const boardChanged=JSON.stringify(oldData.board_size_mm)!==JSON.stringify(newData.board_size_mm), layerChanged=oldData.layers!==newData.layers;
 const od=oldData.drill||{},nd=newData.drill||{};
 const holeCountChanged=od.holes!==nd.holes;
 const diametersChanged=JSON.stringify(od.diameters||{})!==JSON.stringify(nd.diameters||{});
 const drillChanged=holeCountChanged||diametersChanged;
 const bom=mapDiff(oldData.bom||{},newData.bom||{}), cpl=mapDiff(oldData.cpl||{},newData.cpl||{});
 return {old:oldData,new:newData,layers:{old:oldData.layers,new:newData.layers,changed:layerChanged},board_size:{old:oldData.board_size_mm||null,new:newData.board_size_mm||null,changed:boardChanged},drill:{old_holes:od.holes||0,new_holes:nd.holes||0,old_diameters:od.diameters||{},new_diameters:nd.diameters||{},count_changed:holeCountChanged,diameters_changed:diametersChanged,changed:drillChanged},bom,cpl,changed:boardChanged||layerChanged||drillChanged||bom.changed_any||cpl.changed_any};
}
