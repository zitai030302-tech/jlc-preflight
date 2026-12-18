// Browser-friendly mirror of web/impedance.js. Included for static report pages.
const JLC_IMPEDANCE_PRESETS={
  "2layer_1.6mm":{name:"2 层 1.6mm FR4（外层参考）",layers:2,h_mm:1.50,er:4.3,t_mm:.035},
  "4layer_1.6mm":{name:"4 层 1.6mm JLC04161H 类（L1-L2）",layers:4,h_mm:.11,er:4.2,t_mm:.035},
  "4layer_1.2mm":{name:"4 层 1.2mm FR4（外层参考）",layers:4,h_mm:.12,er:4.3,t_mm:.035}
};
function microstripImpedance(width,h,er=4.3,t=.035){const we=width+t/Math.PI;return Math.max(1e-3,87/Math.sqrt(er+1.41)*Math.log(5.98*h/(.8*we+1e-12)));}
function differentialImpedance(width,spacing,h,er=4.3,t=.035){return Math.max(1e-3,2*microstripImpedance(width,h,er,t)*(1-.48*Math.exp(-.96*spacing/h)));}
function solveWidth(target,h,er=4.3,t=.035,spacing=0,differential=false){const fn=w=>differential?differentialImpedance(w,spacing,h,er,t):microstripImpedance(w,h,er,t);let lo=Math.max(.001,h*1e-4),hi=Math.max(h*20,1);for(let i=0;i<20&&fn(lo)<target;i++)lo*=.5;for(let i=0;i<20&&fn(hi)>target;i++)hi*=2;for(let i=0;i<100;i++){const m=(lo+hi)/2;if(fn(m)>target)lo=m;else hi=m;}return +( (lo+hi)/2).toFixed(4);}
function calculateImpedance(width,spacing=.2,stackup="4layer_1.6mm",differential=false){const p=typeof stackup==="string"?JLC_IMPEDANCE_PRESETS[stackup]:stackup;if(!p)throw new Error("unknown stackup");const z=differential?differentialImpedance(width,spacing,p.h_mm,p.er,p.t_mm):microstripImpedance(width,p.h_mm,p.er,p.t_mm);return {width_mm:+width,spacing_mm:+spacing,impedance_ohms:+z.toFixed(2),differential,stackup:p,note:"参考值，以嘉立创阻抗计算器/下单页为准"};}
function recommendWidth(target=50,stackup="4layer_1.6mm",differential=false,spacing=.2){const p=typeof stackup==="string"?JLC_IMPEDANCE_PRESETS[stackup]:stackup;const width=solveWidth(target,p.h_mm,p.er,p.t_mm,spacing,differential),z=differential?differentialImpedance(width,spacing,p.h_mm,p.er,p.t_mm):microstripImpedance(width,p.h_mm,p.er,p.t_mm);return {target_ohms:+target,width_mm:width,spacing_mm:+spacing,impedance_ohms:+z.toFixed(2),differential,stackup:p,note:"参考值，以嘉立创阻抗计算器/下单页为准"};}
window.JLCImpedance={PRESETS:JLC_IMPEDANCE_PRESETS,microstripImpedance,differentialImpedance,solveWidth,calculateImpedance,recommendWidth};
