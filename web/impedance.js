/* jlc-preflight impedance mirror. Reference values only. */
export const PRESETS = {
  '2layer_1.6mm': {name:'2 层 1.6mm FR4（外层参考）',layers:2,h_mm:1.50,er:4.3,t_mm:.035},
  '4layer_1.6mm': {name:'4 层 1.6mm JLC04161H 类（L1-L2）',layers:4,h_mm:.11,er:4.2,t_mm:.035},
  '4layer_1.2mm': {name:'4 层 1.2mm FR4（外层参考）',layers:4,h_mm:.12,er:4.3,t_mm:.035}
};
export function microstripImpedance(width,h,er=4.3,t=.035){
  if(!(width>0&&h>0&&er>0)) throw new Error('width, dielectric height and er must be positive');
  const we=width+t/Math.PI;
  return Math.max(1e-3,87/Math.sqrt(er+1.41)*Math.log(5.98*h/(.8*we+1e-12)));
}
export const calculateImpedance=microstripImpedance;
export function differentialImpedance(width,spacing,h,er=4.3,t=.035){
  if(spacing<0) throw new Error('spacing must be non-negative');
  const z0=microstripImpedance(width,h,er,t);
  return Math.max(1e-3,2*z0*(1-.48*Math.exp(-.96*spacing/h)));
}
export function solveWidth(target,h,er=4.3,t=.035,spacing=0,differential=false){
  if(!(target>0)) throw new Error('target impedance must be positive');
  const fn=w=>differential?differentialImpedance(w,spacing,h,er,t):microstripImpedance(w,h,er,t);
  let lo=Math.max(.001,h*1e-4), hi=Math.max(h*20,1);
  for(let i=0;i<20&&fn(lo)<target;i++) lo*=.5;
  for(let i=0;i<20&&fn(hi)>target;i++) hi*=2;
  for(let i=0;i<100;i++){const mid=(lo+hi)/2;if(fn(mid)>target)lo=mid;else hi=mid;}
  return +((lo+hi)/2).toFixed(4);
}
export function recommendWidth(target=50,stackup='4layer_1.6mm',differential=false,spacing=.2){
  const p=typeof stackup==='string'?PRESETS[stackup]:stackup;
  if(!p) throw new Error('unknown stackup');
  const width=solveWidth(target,p.h_mm,p.er,p.t_mm,spacing,differential);
  const z=differential?differentialImpedance(width,spacing,p.h_mm,p.er,p.t_mm):microstripImpedance(width,p.h_mm,p.er,p.t_mm);
  return {target_ohms:+target,width_mm:width,spacing_mm:+spacing,impedance_ohms:+z.toFixed(2),differential,stackup:p,note:'参考值，以嘉立创阻抗计算器/下单页为准'};
}
export function calculate(width,spacing=.2,stackup='4layer_1.6mm',differential=false){
  const p=typeof stackup==='string'?PRESETS[stackup]:stackup;
  const z=differential?differentialImpedance(width,spacing,p.h_mm,p.er,p.t_mm):microstripImpedance(width,p.h_mm,p.er,p.t_mm);
  return {width_mm:+width,spacing_mm:+spacing,impedance_ohms:+z.toFixed(2),differential,stackup:p,note:'参考值，以嘉立创阻抗计算器/下单页为准'};
}
