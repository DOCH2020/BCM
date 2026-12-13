'use strict';
let theme='dark';try{theme=localStorage.getItem('bcm-btc-theme')==='light'?'light':'dark'}catch{}
function applyTheme(){document.documentElement.dataset.theme=theme;document.getElementById('theme').textContent=theme==='dark'?'Light mode':'Dark mode'}
applyTheme();document.getElementById('theme').onclick=()=>{theme=theme==='dark'?'light':'dark';applyTheme();try{localStorage.setItem('bcm-btc-theme',theme)}catch{}};

document.getElementById('setup').addEventListener('submit',async event=>{
 event.preventDefault();const button=event.target.querySelector('button'),result=document.getElementById('result');button.disabled=true;result.textContent='Checking your BTC address…';
 try{const response=await fetch('/setup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({address:document.getElementById('address').value.trim(),password:document.getElementById('password').value})});const data=await response.json();if(!response.ok)throw Error(data.error||'Setup could not be saved.');document.getElementById('password').value='';location.assign('/');}catch(error){result.textContent=error.message;button.disabled=false;}
});
