'use strict';
const PEAK_MIN_DIFFICULTY=1000000;
const visiblePeak=value=>Number.isFinite(value)&&value>=PEAK_MIN_DIFFICULTY;
let peakWindows={},peakRange='1H',peakScale='log';
try{if(localStorage.getItem('bcm-btc-peak-scale')==='linear')peakScale='linear'}catch{}
const peakCanvas=document.getElementById('peak-chart');
const peakTooltip=document.createElement('div');peakTooltip.className='peak-tooltip';peakTooltip.id='peak-tooltip';peakTooltip.hidden=true;peakTooltip.setAttribute('role','tooltip');peakCanvas.parentElement.append(peakTooltip);peakCanvas.setAttribute('aria-describedby','peak-tooltip');
let peakGeometry=null,activePeakIndex=null,lastPeakPoint=null;
function hidePeakTooltip(){peakTooltip.hidden=true;activePeakIndex=null;lastPeakPoint=null;peakCanvas.style.cursor='default'}
function showPeakTooltip(index,point){const d=peakWindows[peakRange];if(!d||!visiblePeak(d.buckets[index])){hidePeakTooltip();return}activePeakIndex=index;lastPeakPoint=point;peakTooltip.replaceChildren();const title=document.createElement('strong');title.textContent='Peak difficulty '+compactDiff(d.buckets[index]);peakTooltip.append(title);const start=d.start+(d.end-d.start)*index/d.buckets.length,end=d.start+(d.end-d.start)*(index+1)/d.buckets.length,peak=d.bucket_peaks?.[index];const date=n=>new Date(n*1000).toLocaleString('en-US',{month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',second:'2-digit'});const rows=[['From',date(start)],['To',date(end)],['Difficulty',compactDiff(d.buckets[index])],['Measured shares',d.bucket_counts?.[index]??'—']];if(peak){rows.push(['Peak found',date(peak.at)],['Worker',workerName(peak.worker)])}if(d.limited)rows.push(['Coverage','Latest 50,000 accepted shares']);for(const [label,value] of rows){const line=document.createElement('div');line.textContent=label+': '+value;peakTooltip.append(line)}peakTooltip.hidden=false;const parent=peakCanvas.parentElement.getBoundingClientRect(),canvas=peakCanvas.getBoundingClientRect();const x=point?.x??canvas.left+peakGeometry.left+peakGeometry.step*(index+.5),y=point?.y??canvas.top+30;let left=Math.min(Math.max(8,x-parent.left+12),parent.width-peakTooltip.offsetWidth-8),top=y-parent.top-peakTooltip.offsetHeight-10;if(top<8)top=y-parent.top+14;top=Math.max(8,Math.min(top,parent.height-peakTooltip.offsetHeight-8));peakTooltip.style.left=left+'px';peakTooltip.style.top=top+'px';peakCanvas.style.cursor='pointer'}
function peakPointer(event){if(!peakGeometry)return;const rect=peakCanvas.getBoundingClientRect(),x=(event.clientX-rect.left)*peakGeometry.width/rect.width,y=(event.clientY-rect.top)*peakGeometry.height/rect.height,index=Math.floor((x-peakGeometry.left)/peakGeometry.step);if(y<peakGeometry.top||y>peakGeometry.bottom||index<0||index>=peakGeometry.count){hidePeakTooltip();return}showPeakTooltip(index,{x:event.clientX,y:event.clientY})}
peakCanvas.addEventListener('pointermove',peakPointer);peakCanvas.addEventListener('pointerdown',peakPointer);peakCanvas.addEventListener('pointerleave',event=>{if(event.pointerType!=='touch')hidePeakTooltip()});peakCanvas.addEventListener('blur',hidePeakTooltip);document.addEventListener('pointerdown',event=>{if(event.target!==peakCanvas)hidePeakTooltip()});peakCanvas.addEventListener('keydown',event=>{if(event.key==='Escape'){hidePeakTooltip();return}if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const d=peakWindows[peakRange],indexes=(d?.buckets||[]).map((v,i)=>visiblePeak(v)?i:null).filter(i=>i!=null);if(!indexes.length)return;let position=indexes.indexOf(activePeakIndex);if(event.key==='Home')position=0;else if(event.key==='End')position=indexes.length-1;else if(position<0)position=event.key==='ArrowLeft'?indexes.length-1:0;else position=Math.max(0,Math.min(indexes.length-1,position+(event.key==='ArrowLeft'?-1:1)));showPeakTooltip(indexes[position],null)});

function compactDiff(n){if(n==null||!Number.isFinite(Number(n)))return '—';n=Number(n);const scales=[[1e18,'E'],[1e15,'P'],[1e12,'T'],[1e9,'G'],[1e6,'M'],[1e3,'k'],[1,'']];let i=scales.findIndex(([scale])=>Math.abs(n)>=scale);if(i<0)i=scales.length-1;if(i>0&&Number((Math.abs(n)/scales[i][0]).toFixed(2))>=1000)i--;return (n/scales[i][0]).toLocaleString('en-US',{maximumFractionDigits:2})+scales[i][1]}
function drawPeak(){
 const d=peakWindows[peakRange],css=getComputedStyle(document.documentElement);
 const gold=css.getPropertyValue('--gold').trim(),muted=css.getPropertyValue('--muted').trim();
 const grid=css.getPropertyValue('--chart-grid').trim(),plot=css.getPropertyValue('--chart-plot').trim(),base=css.getPropertyValue('--chart-bar-base').trim();
 document.getElementById('history-accepted').textContent=d?Number(d.accepted||0).toLocaleString('en-US'):'—';
 document.getElementById('history-rejected').textContent=d?Number(d.rejected||0).toLocaleString('en-US'):'—';
 document.getElementById('history-best').textContent=compactDiff(d?.best);
 document.getElementById('history-workers').textContent=d?Number(d.workers||0).toLocaleString('en-US'):'—';
 document.querySelectorAll('.history-period').forEach(n=>n.textContent='all recorded shares · '+peakRange);
 document.getElementById('peak-best').textContent=compactDiff(d?.best);
 document.getElementById('peak-window').textContent='best · '+peakRange.toLowerCase();
 document.getElementById('peak-note').textContent=(peakScale==='log'?'Log scale':'Linear scale')+' · Accepted share peaks >= 1M; lower values stay hidden.'+(d?.limited?' Latest 50,000 shares only.':'');
 document.querySelectorAll('[data-peak-scale]').forEach(button=>{const selected=button.dataset.peakScale===peakScale;button.classList.toggle('selected',selected);button.setAttribute('aria-pressed',String(selected))});
 const width=peakCanvas.clientWidth,height=245,ratio=devicePixelRatio||1;
 if(width<=0)return;
 peakCanvas.width=Math.round(width*ratio);peakCanvas.height=Math.round(height*ratio);
 const ctx=peakCanvas.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);ctx.font='11px Segoe UI';
 const left=58,right=12,top=18,bottom=204,w=width-left-right,h=bottom-top;
 ctx.fillStyle=plot;ctx.fillRect(left,top,w,h);
 const values=(d?.buckets||[]).filter(visiblePeak);
 if(!d||!values.length){peakGeometry=null;hidePeakTooltip();ctx.fillStyle=muted;ctx.textAlign='center';ctx.fillText('No accepted share proofs >= 1M in this period.',width/2,115);return}
 const max=Math.max(...values),floor=PEAK_MIN_DIFFICULTY,ceiling=max===floor?floor*1.1:max;
 const fraction=value=>peakScale==='log'?Math.log10(value/floor)/Math.log10(ceiling/floor):(value-floor)/(ceiling-floor);
 let ticks;
 if(peakScale==='log'){
  ticks=[floor];for(let power=Math.log10(floor)+1;power<=Math.log10(max);power++)ticks.push(10**power);
  ticks.push(max);ticks=ticks.filter((value,i)=>i===0||Math.abs(value-ticks[i-1])>Math.abs(value)*1e-10);
 }else ticks=[floor,floor+(ceiling-floor)/4,floor+(ceiling-floor)/2,floor+3*(ceiling-floor)/4,ceiling];
 const chosen=[];
 for(const value of [...ticks].reverse()){
  const y=bottom-Math.max(0,Math.min(1,fraction(value)))*h;
  if(chosen.some(tick=>Math.abs(tick.y-y)<17))continue;
  chosen.push({value,y});
 }
 ctx.textAlign='right';ctx.lineWidth=1;
 for(const tick of chosen){ctx.strokeStyle=grid;ctx.beginPath();ctx.moveTo(left,tick.y+.5);ctx.lineTo(width-right,tick.y+.5);ctx.stroke();ctx.fillStyle=muted;ctx.fillText(compactDiff(tick.value),left-8,tick.y+4)}
 const step=w/d.buckets.length;
 peakGeometry={width,height,left,top,bottom,step,count:d.buckets.length,scale:peakScale,floor,max};
 const gradient=ctx.createLinearGradient(0,top,0,bottom);gradient.addColorStop(0,gold);gradient.addColorStop(1,base);ctx.fillStyle=gradient;
 d.buckets.forEach((value,i)=>{if(!visiblePeak(value))return;const bh=Math.max(1,Math.min(1,Math.max(0,fraction(value)))*h);ctx.fillRect(left+i*step+1,bottom-bh,Math.max(1,step-2),bh)});
 ctx.fillStyle=muted;
 for(const [value,x,align] of [[d.start,left,'left'],[(d.start+d.end)/2,left+w/2,'center'],[d.end,width-right,'right']]){ctx.textAlign=align;ctx.fillText(new Date(value*1000).toLocaleString('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}),x,232)}
 if(activePeakIndex!=null)showPeakTooltip(activePeakIndex,lastPeakPoint);
}
window.addEventListener('btc-telemetry',event=>{peakWindows=event.detail.peak_windows||{};drawPeak()});
document.querySelectorAll('[data-peak-range]').forEach(button=>button.onclick=()=>{hidePeakTooltip();peakRange=button.dataset.peakRange;document.querySelectorAll('[data-peak-range]').forEach(b=>{b.classList.toggle('selected',b===button);b.setAttribute('aria-pressed',String(b===button))});drawPeak()});
document.getElementById('theme').addEventListener('click',()=>requestAnimationFrame(drawPeak));
new ResizeObserver(drawPeak).observe(peakCanvas);

document.querySelectorAll('[data-peak-scale]').forEach(button=>button.onclick=()=>{peakScale=button.dataset.peakScale;try{localStorage.setItem('bcm-btc-peak-scale',peakScale)}catch{}hidePeakTooltip();drawPeak()});

