'use strict';
const storageForm=document.getElementById('storage-form');
const storageMode=document.getElementById('prune-mode');
const storageTarget=document.getElementById('prune-mib');
const storageResult=document.getElementById('storage-result');
function storageVisibility(){const pruned=storageMode.value==='pruned';document.getElementById('prune-target').hidden=!pruned;storageTarget.required=pruned;}
storageMode.onchange=storageVisibility;storageVisibility();
async function loadStorage(){
 try{const response=await fetch('/node/settings',{cache:'no-store'});if(!response.ok)throw Error('Storage settings unavailable.');const d=await response.json();
  if(d.saved){storageMode.value=d.saved.prune_mib===0?'unpruned':'pruned';if(d.saved.prune_mib)storageTarget.value=d.saved.prune_mib;storageVisibility();}
  const setup=document.getElementById('setup');if(setup)setup.hidden=!d.configured;
  if(d.configured){const saved=d.saved.prune_mib===0?'Unpruned':d.saved.prune_mib.toLocaleString()+' MiB block-file target';const active=d.active?(d.active.pruned?d.active.prune_mib.toLocaleString()+' MiB':'Unpruned'):'Waiting for node startup';storageResult.textContent='Saved: '+saved+' · Active: '+active;}
 }catch(error){storageResult.textContent=error.message;}
}
storageForm.onsubmit=async event=>{
 event.preventDefault();const button=storageForm.querySelector('button');button.disabled=true;
 try{const response=await fetch('/node/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:document.getElementById('password').value,prune_mib:storageMode.value==='unpruned'?0:Number(storageTarget.value)})});const d=await response.json();if(!response.ok)throw Error(d.error||'Storage choice could not be saved.');storageResult.textContent=d.message;const setup=document.getElementById('setup');if(setup)setup.hidden=false;
 }catch(error){storageResult.textContent=error.message;}finally{button.disabled=false;}
};
loadStorage();

if(!document.getElementById('setup')){try{document.documentElement.dataset.theme=localStorage.getItem('bcm-btc-theme')==='light'?'light':'dark';}catch{}}
