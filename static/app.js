const $ = (id) => document.getElementById(id);
const state = {campaignId:null, poller:null};
function parseRecipients(text) {
  return [...new Set(text.split(/[\s,;]+/).map(x=>x.trim()).filter(x=>/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(x)).map(x=>x.toLowerCase()))];
}
function updateCount(){ $('recipientCount').textContent = parseRecipients($('recipients').value).length + ' valid recipients (max 50)'; }
function updatePreview(){ $('preview').srcdoc = $('htmlContent').value || '<p style="font:14px Arial;color:#999;padding:20px">Your email preview will appear here.</p>'; }
function message(text,type=''){ $('message').textContent=text; $('message').className='message '+type; }
async function loadConfig(){
  try{
    const r=await fetch('/api/config'); const d=await r.json();
    $('smtpStatus').textContent=d.ready?'Gmail SMTP configured':'Gmail SMTP not configured';
    $('statusDot').classList.toggle('ok',d.ready);
    $('senderAddress').textContent=d.sender||'Not configured';
    $('senderName').value=d.sender_name||'';
  }catch(e){$('smtpStatus').textContent='Connection unavailable';}
}
async function saveSenderName(){
  const name=$('senderName').value.trim();
  if(!name||name.length>100){message('Sender Name ১–১০০ অক্ষরের মধ্যে দিতে হবে।','error');return;}
  $('saveSenderName').disabled=true;
  try{
    const r=await fetch('/api/settings/sender',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sender_name:name})});
    const d=await r.json();if(!r.ok)throw new Error(d.error||'Could not save sender name');
    message('Sender Name saved. পরবর্তী campaign-এ এটি default হিসেবে ব্যবহার হবে।','success');
  }catch(e){message(e.message,'error');}
  finally{$('saveSenderName').disabled=false;}
}
async function testSmtp(){
  $('testSmtp').disabled=true; message('Testing Gmail SMTP…');
  try{const r=await fetch('/api/test-smtp',{method:'POST'});const d=await r.json();message(d.message,d.ok?'success':'error');}
  catch(e){message('SMTP test failed: '+e.message,'error');}
  finally{$('testSmtp').disabled=false;}
}
async function refreshHistory(){
  try{
    const r=await fetch('/api/history');const d=await r.json();const body=$('historyBody');
    if(!d.items.length){body.innerHTML='<tr><td colspan="4" class="empty">No email history yet.</td></tr>';return;}
    body.replaceChildren();
    d.items.forEach(item=>{
      const tr=document.createElement('tr');
      [item.recipient,item.subject,item.status,item.created_at.replace('T',' ').slice(0,16)].forEach((value,index)=>{
        const td=document.createElement('td');
        if(index===2){const span=document.createElement('span');span.className='pill '+(value==='failed'?'failed':'');span.textContent=value;td.append(span);}
        else td.textContent=value;
        tr.append(td);
      });
      body.append(tr);
    });
  }catch(e){message('Could not load history.','error');}
}
function renderProgress(d){
  $('progressArea').hidden=false;
  $('progressTitle').textContent=d.state==='completed'?'Campaign finished':d.state==='error'?'Campaign stopped':'Sending emails…';
  $('progressCount').textContent=(d.done||0)+' / '+d.total;
  $('progressBar').style.width=(d.total?Math.round((d.done/d.total)*100):0)+'%';
  $('progressMessage').textContent='Sent: '+d.sent+' · Failed: '+d.failed+(d.current?' · Current: '+d.current:'')+(d.error?' · '+d.error:'');
}
async function pollJob(id){
  try{
    const r=await fetch('/api/jobs/'+id);const d=await r.json();if(!r.ok)throw new Error(d.error||'Status unavailable');
    renderProgress(d);
    if(d.state==='completed'||d.state==='error'){
      clearInterval(state.poller);state.poller=null;$('sendBtn').disabled=false;
      message(d.state==='completed'?'Campaign processing finished. Check the history below.':(d.error||'Campaign stopped.'),d.state==='completed'?'success':'error');
      refreshHistory();
    }
  }catch(e){clearInterval(state.poller);state.poller=null;$('sendBtn').disabled=false;message(e.message,'error');}
}
async function sendCampaign(){
  const recipients=parseRecipients($('recipients').value);
  if(!recipients.length){message('কমপক্ষে একটি সঠিক recipient email দাও।','error');return;}
  if(recipients.length>50){message('একটি campaign-এ সর্বোচ্চ ৫০ জন recipient দেওয়া যাবে।','error');return;}
  if(!$('subject').value.trim()||!$('htmlContent').value.trim()){message('Subject এবং HTML content পূরণ করো।','error');return;}
  if(!$('consent').checked){message('Recipient consent নিশ্চিত করে checkbox-এ tick দাও।','error');return;}
  if(!confirm(recipients.length+' জন recipient-কে আলাদা email পাঠাবে। Continue?'))return;
  $('sendBtn').disabled=true;message('Campaign queue করা হচ্ছে…');
  try{
    const r=await fetch('/api/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
      recipients,subject:$('subject').value,html:$('htmlContent').value,sender_name:$('senderName').value,consent_confirmed:true
    })});
    const d=await r.json();if(!r.ok)throw new Error(d.error||'Could not start campaign');
    state.campaignId=d.campaign_id;message('Campaign started.');
    state.poller=setInterval(()=>pollJob(state.campaignId),1200);await pollJob(state.campaignId);
  }catch(e){$('sendBtn').disabled=false;message(e.message,'error');}
}
$('recipients').addEventListener('input',updateCount);
$('htmlContent').addEventListener('input',updatePreview);
$('testSmtp').addEventListener('click',testSmtp);
$('saveSenderName').addEventListener('click',saveSenderName);
$('sendBtn').addEventListener('click',sendCampaign);
$('refreshHistory').addEventListener('click',refreshHistory);
$('csvFile').addEventListener('change',async e=>{
  const file=e.target.files[0];if(!file)return;
  if(!file.name.toLowerCase().endsWith('.csv')){message('শুধু CSV file ব্যবহার করো।','error');return;}
  const text=await file.text();const rows=text.split(/\r?\n/).flatMap(line=>line.split(','));
  $('recipients').value=[...$('recipients').value.split(/[\s,;]+/),...rows].filter(Boolean).join('\n');
  updateCount();message('CSV imported. Email address-গুলো যাচাই করে নাও.','success');e.target.value='';
});
$('sampleBtn').addEventListener('click',()=>{
  $('htmlContent').value='<!doctype html><html><body style="margin:0;background:#f3f5f8;font-family:Arial,sans-serif;padding:24px"><table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center"><table role="presentation" width="100%" style="max-width:560px;background:#fff;border-radius:12px;padding:32px"><tr><td><h1 style="color:#20364f;font-size:24px">Hello there!</h1><p style="color:#536174;line-height:1.7">Write your message here. Keep your layout simple and use inline CSS for better email compatibility.</p><a href="https://example.com" style="display:inline-block;background:#20364f;color:#fff;text-decoration:none;padding:12px 18px;border-radius:7px">Visit website</a></td></tr></table></td></tr></table></body></html>';
  updatePreview();
});
loadConfig();updateCount();updatePreview();refreshHistory();
