'use strict';
try{document.documentElement.dataset.theme=localStorage.getItem('bcm-btc-theme')==='light'?'light':'dark';}catch{}
const peerForm=document.getElementById('peer-form'),peerResult=document.getElementById('peer-result');
let loaded=false;
async function refreshPeers(){
 try{const response=await fetch('/node/peers',{cache:'no-store'});if(!response.ok)throw Error('Peer settings unavailable.');const d=await response.json();
  if(!loaded){document.getElementById('peer-enabled').value=String(d.saved.enabled);document.getElementById('peer-automatic').value=String(d.saved.automatic);document.getElementById('peer-list').value=d.saved.peers.join('\n');loaded=true;}
  const a=d.active;document.getElementById('peer-status').textContent=a?`${a.connected} connected · ${a.pending_request_peers??a.downloading} peers with pending requests · ${a.recent_block_sources??'—'} recent block sources · ${a.state}${Number.isFinite(a.blocks_per_second)?' · '+a.blocks_per_second.toFixed(2)+' blocks/s (recent sample)':''}`:'Waiting for the node';
  document.getElementById('peer-source').textContent='Network: '+d.network+(d.history_end?' · Shared-history assistance stops at height '+d.history_end.toLocaleString()+'.':'');
 }catch(error){document.getElementById('peer-status').textContent=error.message;}
}
peerForm.onsubmit=async event=>{event.preventDefault();const button=peerForm.querySelector('button');button.disabled=true;
 try{const response=await fetch('/node/peers',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:document.getElementById('password').value,enabled:document.getElementById('peer-enabled').value==='true',automatic:document.getElementById('peer-automatic').value==='true',peers:document.getElementById('peer-list').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)})});const d=await response.json();if(!response.ok)throw Error(d.error||'Peer settings could not be saved.');peerResult.textContent=d.message;document.getElementById('password').value='';await refreshPeers();
 }catch(error){peerResult.textContent=error.message;}finally{button.disabled=false;}
};
refreshPeers();setInterval(refreshPeers,20000);
