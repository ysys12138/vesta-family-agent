'use strict';
const id=x=>document.getElementById(x), all=x=>[...document.querySelectorAll(x)];
const panes=['research','projects','history'], keys=['agents','running','waiting','complete'];
const label={online:'在线',offline:'离线',busy:'工作中',unknown:'未确认'};
const fmt=(v,day=false)=>v?new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',hourCycle:'h23',...(day?{month:'2-digit',day:'2-digit'}:{}),hour:'2-digit',minute:'2-digit',...(day?{}:{second:'2-digit'})}).format(v*1000):'--:--:--';
const say=s=>id('feedback').textContent=s;
let session='',snapshot='',deadline=0,expiry,seq=0,connected=false;
function chip(name,state,ok){
 const el=id(name);
 el.dataset.state=state in label?state:'unknown';
 el.textContent=state==='online'&&ok?ok:label[el.dataset.state];
}
function render(d){
 const channel=d?.models?.cloud_account;
 const accountLabel=d?.models?.deepseek==='online'?'DeepSeek API':d?.models?.deepseek?'备用线路待确认':channel==='connected'?'云端 Codex 优先':d?.models?.astra==='online'?'OpenAI API · 账号待恢复':'正在确认线路';
 const banner=document.querySelector('#chatDialog .chatBar small');
 if(banner)banner.textContent='VESTA  /  '+accountLabel;
 chip('mind',d?(d.mind?'online':'offline'):'unknown','云端');
 chip('cloud',d?.cloud);
 chip('pc',d?.pc);
 chip('docker',d?(d.docker?'online':'offline'):'unknown','就绪');
 for(const key of ['astra','sol','terra'])chip(key,d?.models?.[key],'可达');
 for(const key of keys)id(key).textContent=d?.mind?d[key]:'—';
 id('stamp').textContent=fmt(d?.at);
 id('signal').textContent=d?'PUBLIC / 只读 · 10s':'连接中断 · 等待重试';
 id('signal').classList.toggle('disconnected',!d);
 const issues=['mind','cloud','pc','docker','astra','sol','terra'].filter(k=>id(k).dataset.state==='offline');
 if(d&&issues.length)id('signal').textContent=issues.length+' 项异常 · 只读';
 if(issues.length)id('signal').classList.add('disconnected');
 const ds=d?.models?.deepseek;
 if(ds){
   const active=ds==='online';
   id('signal').textContent=active?'云端 API · DeepSeek 备用线路':'主线路离线 · 备用线路待核实';
   id('signal').classList.toggle('disconnected',!active);
   id('mind').textContent=active?'云端备用':'备用待核实';
   id('mind').title='DeepSeek V4.1 Flash 1214 · max · 北京';
 }else id('mind').title='';
 connected=!!d;
}
async function request(url,body){
 const c=new AbortController(),t=setTimeout(()=>c.abort(),body?.op==='chat'?140000:7500);
 try{
  const r=await fetch('/vesta/show/'+url,{method:body?'POST':'GET',credentials:url==='admin'?'same-origin':'omit',referrerPolicy:'no-referrer',cache:'no-store',signal:c.signal,
   headers:body?{'Content-Type':'application/json','X-Vesta-View':'1'}:{},body:body?JSON.stringify(body):undefined});
  if(!r.ok){let info={};try{info=await r.json()}catch{}throw Error(info.error||String(r.status))}
  return await r.json();
 }finally{clearTimeout(t)}
}
async function refresh(manual=false){
 if(document.hidden)return;
 if(session && session!==ADMIN && Date.now()>=deadline)logout('会话已到期，窗口已锁定。');
 const n=++seq;
 id('refresh').disabled=true;
 const health=request('status').then(d=>{
  if(n!==seq)return;
  if(!Number.isInteger(d.at)||typeof d.mind!=='boolean'||(d.mind&&!keys.every(k=>Number.isInteger(d[k])&&d[k]>=0)))throw Error();
  render(d);
 }).catch(()=>{if(n===seq)render(null)});
 if(session){
   const key=session;
   try{
     const d=await (key===ADMIN?request('admin',{op:'read'}):request('private',{op:'read',key}));
     if(n!==seq||key!==session)return;
     const next=JSON.stringify(d);
     if(snapshot!==next){
       snapshot=next;
       populate({...d,work:d.work.slice(0,30),events:Array.isArray(d.events)?d.events.slice(0,30):d.events});
       if(key===ADMIN){recent=d.history.filter(x=>x.source==='web');if(!sending)drawChat();}
       id('vesta').dataset.session='authenticated';
       id('auth').textContent='退出 ↗';
       controls(key===ADMIN);
     }
   }catch(e){if(n===seq&&key===session){if(key===ADMIN&&!['401','403'].includes(e.message)){say('同步中断，稍后会自动重试。');}else{lock();say('会话已过期，请重新登录。')}}}
 }
 await health;
 if(n===seq){id('refresh').disabled=false;if(manual)say(connected?'同步成功 · '+fmt(Date.now()/1000)+' 北京时间':'状态接口未响应，正在等待重连。')}
}
function tag(name,text,cl){
 const x=document.createElement(name);if(cl)x.className=cl;if(text!=null)x.textContent=text;return x;
}
function row(root,uid,title,badge,desc,expanded){
 const item=tag('details',null,'record'),sum=tag('summary'),body=tag('div',null,'detail');
 item.dataset.uid=uid;
 const head=tag('div',null,'head');
 head.append(tag('b',title),tag('span',badge,'badge'));
 sum.append(head,tag('div',desc,'preview'));
 item.append(sum,body);item.open=expanded;
 root.append(item);return body;
}
function line(body,title,content){
 if(!content)return;
 const section=tag('section'),p=tag('p');
 for(const [i,part] of content.split(/\*\*([^*\n]{1,96})\*\*/g).entries()){
  p.append(i%2?tag('strong',part):document.createTextNode(part));
 }
 section.append(tag('small',title),p);body.append(section);
}
function labelEngine(p){return [p.model, p.effort==='low'?'light':p.effort].filter(Boolean).join(' / ')}
function handlerName(c){
 const named=[c.agent,c.handler].find(x=>x&&x!=='未记录');
 if(named)return named;
 if(c.ticket)return '主智能体';
 if(['web','phone','mobile'].includes(c.source)&&c.reply?.trim()&&/^\s*主智能体[，,：:\s]/.test(c.question))return '主智能体（推定）';
 if(['web','phone','mobile'].includes(c.source)&&c.reply?.trim()&&!/^\s*(?:主智能体|\/|主模型|主推理)/.test(c.question)&&!/^主智能体正在处理/.test(c.reply))return '对话智能体（推定）';
 return '未记录';
}
function populate(d){
 const prev=Object.fromEntries(panes.map(k=>[k,id(k).scrollTop]));
 const opened=new Set(all('.record[open]').map(el=>el.dataset.uid));
 const existed=new Set(all('.record').map(el=>el.dataset.uid));
 for(const k of panes)id(k).replaceChildren();
 const populated=p=>opened.has(p);
 const people=new Map(d.people.map(p=>[p.name,p]));
 for(const a of d.work)if(!people.has(a.name))people.set(a.name,{name:a.name,model:a.model,effort:a.effort,kind:'temp'});
 for(const p of people.values()){
  const records=d.work.filter(x=>x.name===p.name);
  const assigned=d.projects.filter(j=>j.lead===p.name&&!['已完成','已取消'].includes(j.status));
  const uid='a'+p.name;
   const recent=records[0]?.model?records[0]:p;
   const body=row(id('research'),uid,p.name,records.length?records.length+' 条记录':({mind:'主控',chat:'对话',temp:'临时'}[p.kind]||'工作'),labelEngine(recent)+(records.length?' · '+fmt(records[0].stamp,true):''),populated(uid));
   if(labelEngine(recent)!==labelEngine(p))line(body,'角色默认配置',labelEngine(p));
   body.previousElementSibling.append(tag('div',records[0]?.topic||assigned[0]?.title||p.role,'latest'));
  if(p.role)line(body,'职责'+(p.version?' / v'+p.version:''),p.role);
  for(const j of assigned)line(body,'#'+j.id+' · '+j.status,j.brief||j.title);
  for(const x of records){
    line(body,fmt(x.stamp,true)+' · '+(x.job?'#'+x.job+' · ':'')+x.state+' · '+labelEngine(x),x.topic+'\n'+x.result);
  }
  if(!assigned.length&&!records.length)line(body,'工作记录','暂无已保存的研究结果。');
 }
 for(const p of d.projects){
   const uid='p'+p.id;
   const body=row(id('projects'),uid,'#'+p.id+' '+p.title,p.status,'主责 '+p.lead+' · '+p.step+' 轮'+(p.rounds.length?' · '+fmt(p.rounds[0].stamp,true):''),populated(uid)||(!existed.has(uid)&&p===d.projects[0]));
   if(p.status!=='已完成')body.parentElement.classList.add('caution');
   body.previousElementSibling.append(tag('div',p.info||p.brief,'latest'));
   line(body,'当前进度',p.info||p.brief);
   if(p.status==='等待中')line(body,'下次检查',fmt(p.due,true));
   line(body,'报告',p.report);
   for(const r of p.rounds){
     line(body,'第 '+r.n+' 轮 / '+fmt(r.stamp,true),r.result);
     line(body,'验收',r.review);
   }
 }
 for(const [i,c] of d.history.entries()){
   const uid='c'+c.stamp+'-'+c.question.slice(0,12);
   const source=c.source==='deployment'?'部署复核':c.source==='web'?'网页管理员':'手机入口';
   const body=row(id('history'),uid,source+'  ›  处理：'+handlerName(c),fmt(c.stamp,true),c.question,populated(uid)||(!existed.has(uid)&&i===0));
   line(body,source,c.question);line(body,'Vesta',c.reply);
 }
 for(const k of panes){
   const root=id(k);
   if(!root.childElementCount)root.append(tag('p',k==='projects'?'暂无已保存的项目。':'尚无近期对话。仅记录启用后的文字交流。','empty'));
   root.append(tag('p','没有匹配结果。','nomatch'));
   filter(k);root.scrollTop=prev[k];
 }
}
function filter(k){
 const q=document.querySelector('[data-target="'+k+'"]').value.trim().toLowerCase();
 const items=all('#'+k+' .record');
 let count=0;
 for(const el of items){
   el.hidden=q!==''&&!el.textContent.toLowerCase().includes(q);
   if(!el.hidden)count++;
 }
 const empty=id(k).querySelector('.nomatch');
 if(empty)empty.hidden=count!==0||items.length===0;
 return count;
}
const ADMIN=Symbol('web-admin');
let recent=[],transient=[],sending=false,epoch=0,loginAttempt=0,restoring=false;
const signedIn=()=>session===ADMIN;
function controls(admin){
 id('vesta').dataset.admin=admin?'yes':'no';
 id('role').textContent=admin?'◆ 管理员 · 可对话':'◆ 已认证 · 私有只读';
 id('openChat').hidden=!admin;
 id('mode').textContent=admin?'CHAT':'READ ONLY';
 id('cmd').placeholder=admin?'直接输入消息，或 /help 查看命令':'输入 help 查看命令';
 id('cmd').setAttribute('aria-label',admin?'向 Vesta 发送消息或输入命令':'只读命令');
 id('run').textContent=admin?'发送 ↵':'执行 ↵';
}
function lock(){
 epoch++;loginAttempt++;
 session='';snapshot='';clearTimeout(expiry);deadline=0;seq++;
 recent=[];transient=[];sending=false;
 if(id('chatDialog').open)id('chatDialog').close();
 if(id('dialog').open)id('dialog').close();
 id('messages').replaceChildren();id('message').value='';id('target').value='auto';
 id('send').disabled=false;id('chatStatus').textContent='Enter 发送';
 controls(false);
 id('refresh').disabled=false;id('auth').disabled=false;
 id('vesta').dataset.session='locked';
 id('auth').textContent='登录 ↗';
 id('cmd').value='';id('pin').value='';
 all('.search input').forEach(x=>x.value='');
 for(const k of panes)id(k).replaceChildren();
}
async function logout(text='已退出，工作区已锁定。'){
 const key=session;lock();say(text);
 if(!key)return;
 if(key!==ADMIN){request('private',{op:'logout',key}).catch(()=>{});return}
 id('auth').disabled=true;
 try{
  await request('admin',{op:'logout'});
 }catch(e){
  if(e.message!=='401')say('页面已锁定，服务器尚未确认退出。请清除此站点的 Cookie，或用手机发送「退出所有观测」。');
 }finally{id('auth').disabled=false}
}
function login(){
 if(session)return say('已登录。输入 logout 退出。');
 id('loginHint').textContent='';id('pin').value='';
 id('dialog').showModal();id('pin').focus();
}
async function restore(){
 if(restoring||session||document.hidden||id('dialog').open)return;
 restoring=true;
 const initial=epoch;
 try{
   if(!(await request('admin',{op:'resume'})).ok)return;
   if(epoch!==initial||session||id('dialog').open)return;
   session=ADMIN;deadline=Infinity;controls(true);id('auth').textContent='退出 ↗';
   say('管理员已登录 · 可以直接发送消息，或点击「对话」。');
 }catch(e){if(e.message!=='401')say('暂时无法恢复登录，请点击刷新。')}
 finally{restoring=false;refresh()}
}
async function authenticate(secret){
 if(!crypto.subtle)throw Error('no-crypto');
 if(!/^vesta-admin-v1\.[A-Za-z0-9_-]{120,220}$/.test(secret))throw Error('invalid');
 const encoded=secret.split('.')[1].replace(/-/g,'+').replace(/_/g,'/');
 const der=Uint8Array.from(atob(encoded+'='.repeat((4-encoded.length%4)%4)),ch=>ch.charCodeAt(0));
 let privateKey;
 try{privateKey=await crypto.subtle.importKey('pkcs8',der,{name:'ECDSA',namedCurve:'P-256'},false,['sign'])}
 finally{der.fill(0)}
 const remember=id('remember').checked;
 const {challenge}=await request('admin',{op:'challenge'});
 const payload=['VESTA-ADMIN-V1',location.origin,challenge,remember?'1':'0'].join('\n');
 const proof=await crypto.subtle.sign({name:'ECDSA',hash:'SHA-256'},privateKey,new TextEncoder().encode(payload));
 if(!id('dialog').open)throw Error('closed');
 const signature=btoa(String.fromCharCode(...new Uint8Array(proof)));
 return request('admin',{op:'login',challenge,remember,signature});
}
id('dialog').onclose=()=>{loginAttempt++;id('pin').value='';id('enter').disabled=false;id('cancel').disabled=false};
id('dialog').oncancel=e=>{if(id('enter').disabled)e.preventDefault()};
id('cancel').onclick=()=>id('dialog').close();
id('loginForm').onsubmit=async e=>{
 e.preventDefault();
 if(id('enter').disabled)return;
 const n=++loginAttempt;
 const key=id('pin').value.trim();id('pin').value='';
 const observer=/^\d{8}$/.test(key);
 id('enter').disabled=id('cancel').disabled=true;
 id('loginHint').textContent='正在验证…';
 try{
  const result=await (observer?request('private',{op:'login',key}):authenticate(key));
  if(n!==loginAttempt)return;
  if(observer){
    if(!result.session)throw Error();
    session=result.session;deadline=Date.now()+895000;
    expiry=setTimeout(()=>logout('会话已到期，内容已隐藏。'),895000);
  }else{
    if(!result.ok)throw Error();
    session=ADMIN;deadline=Infinity;
  }
  controls(!observer);
  id('auth').textContent='退出 ↗';
  id('dialog').close();
  say(observer?'只读会话有效 15 分钟。':'管理员已登录 · 可以直接发送消息，或点击「对话」。');
  await refresh();
 }catch(e){
  if(n===loginAttempt){
   id('loginHint').textContent=e.message==='no-crypto'?'请使用支持 Web Crypto 的 HTTPS 浏览器。':e.message==='429'?'操作太快，请稍后再试。':observer?'观测码无效或已过期。':'登录失败，请核实管理员密钥是否完整。';
   id('pin').focus();
  }
 }finally{id('enter').disabled=id('cancel').disabled=false}
};
function drawChat(){
 const root=id('messages');
 const anchor=root.scrollHeight-root.scrollTop-root.clientHeight<64;
 const before=root.scrollTop;
 root.replaceChildren();
 function line(title,text,cls){
   const el=tag('div',null,'chatLine '+cls);
   el.append(tag('small',title),tag('p',text));root.append(el);
 }
 const allLines=recent.slice().reverse();
 for(const t of transient){
   const found=allLines.some(r=>r.ticket&&r.ticket===t.number)||allLines.some(r=>r.question===t.question&&Math.abs(t.stamp-r.stamp)<100&&r.reply===t.reply);
   if(!found)allLines.push(t)
 }
 allLines.sort((a,b)=>a.stamp-b.stamp);
 for(const c of allLines){
   line('我 · '+fmt(c.stamp,true),c.question,'mine');
   line(c.error?'状态':c.question.startsWith('主智能体，')?'主智能体':'Vesta',c.ticket&&c.reply.startsWith('主智能体正在处理，编号')?'正在回复…':c.reply,c.error?'chatError':c.pending?'note':'');
 }
 if(!allLines.length)line('VESTA','可以直接提问，也可以把需要持续跟进的工作交给我。','note');
 root.scrollTop=anchor||sending?root.scrollHeight:before;
}
function openChat(){
 if(!signedIn())return;
 if(!id('chatDialog').open)id('chatDialog').showModal();
 drawChat();id('messages').scrollTop=id('messages').scrollHeight;
 id('message').focus();
}
async function sendMessage(){
 if(!signedIn()||sending)return;
 const box=id('message');let text=box.value.trim();
 if(!text)return;
 if(id('target').value==='mind'&&!/^主智能体[，,：: ]/.test(text))text='主智能体，'+text;
 if([...text].length>32768){id('chatStatus').textContent='最多 32768 字';return}
 if(/vesta-admin-v1\.|-----BEGIN [A-Z ]*PRIVATE KEY|sk-[a-zA-Z0-9_-]{16,}/i.test(text)){
   box.value='';id('chatStatus').textContent='请勿发送密钥';return
 }
 const ticket=epoch;
 const turn={stamp:Date.now()/1000,question:text,reply:'正在回复…',pending:true};
 transient.push(turn);transient=transient.slice(-40);
 box.value='';sending=true;id('send').disabled=true;
 id('chatStatus').textContent='等待回复';drawChat();
 try{
  let ans=await request('admin',{op:'chat',text});
  const end=Date.now()+660000;
  while(ans.ticket){
   const number=ans.ticket;
   turn.number=number;
   if(Date.now()>end)throw Error('timeout');
   await new Promise(resolve=>setTimeout(resolve,2000));
   if(ticket!==epoch||!signedIn())return;
   try{ans=await request('admin',{op:'result',ticket:number});}
   catch(e){if(e.message==='401')throw e;continue}
  }
  if(ticket!==epoch||!signedIn())return;
  turn.reply=ans.answer||'没有收到回复。';
  if(turn.number){
   const row=recent.find(r=>r.ticket===turn.number);
   if(row)row.reply=turn.reply;
  }else turn.stamp=Date.now()/1000;
  id('chatStatus').textContent='已回复';
 }catch(e){
   if(ticket!==epoch)return;
   if(e.message==='401'){lock();say('登录已失效，请重新登录。');return}
   turn.error=true;
   turn.reply=e.message==='429'?'发送太频繁，请稍后重试。':e.message==='phone_only'?'请在手机入口使用这条指令。':'未确认执行结果，请先核实任务状态。';
   id('chatStatus').textContent='发送未确认';
 }finally{
  if(ticket===epoch){
   turn.pending=false;sending=false;id('send').disabled=false;
   drawChat();id('messages').scrollTop=id('messages').scrollHeight;
   if(!turn.error)refresh();
  }
 }
}
id('openChat').onclick=openChat;
id('closeChat').onclick=()=>id('chatDialog').close();
id('chatForm').onsubmit=e=>{e.preventDefault();sendMessage()};
id('message').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();sendMessage()}};


const which={agents:'research',projects:'projects',chat:'history'};
function execute(raw){
 if(session===ADMIN && raw.trim() && !raw.trim().startsWith('/') && !/^(help|login|logout|clear|projects|agents|chat|refresh|find(?:\s.*)?)$/i.test(raw.trim())){
   if(sending)return say('Vesta 正在回复。');
   id('cmd').value='';openChat();id('message').value=raw.trim();sendMessage();return;
 }
 const [name,...rest]=raw.trim().replace(/^\//,'').split(/\s+/);
 const cmd=name.toLowerCase(),q=rest.join(' ');
 id('cmd').value='';
 if(cmd==='help'||!cmd)return say('agents 研究  ·  projects 项目  ·  chat 对话  ·  find 关键词 全局搜索  ·  clear 清除搜索  ·  refresh 刷新  ·  login 登录  ·  logout 退出');
 if(cmd==='refresh')return refresh(true);
 if(cmd==='login')return login();
 if(cmd==='logout')return logout();
 if(!(Object.hasOwn(which,cmd)||['find','clear'].includes(cmd)))return say('未识别的只读命令。输入 help 查看可用命令。');
 if(!session)return login();
 if(cmd==='clear'||cmd==='find'){
   if(cmd==='find'&&!q){id('cmd').value='find ';id('cmd').focus();return say('输入关键词，按回车搜索三个窗口。')}
   let total=0;
   for(const el of all('.search input')){el.value=cmd==='clear'?'':q;total+=filter(el.dataset.target)}
   say(cmd==='clear'?'已清除全部搜索条件。':'共匹配 '+total+' 条记录，输入 clear 清除搜索。');
 }else{
   const el=id(which[cmd]).closest('.window');
   el.focus({preventScroll:true});el.scrollIntoView({block:'nearest'});
   say('已定位到 '+el.querySelector('h2').textContent+'。按 / 返回命令行。');
 }
}
id('run').onclick=()=>execute(id('cmd').value);
id('fold').onclick=()=>{
 const open=id('fold').closest('.telemetry').classList.toggle('expanded');
 id('fold').setAttribute('aria-expanded',String(open));id('fold').textContent=open?'收起 －':'节点详情 ＋';
};
id('cmd').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)execute(e.currentTarget.value)};
id('auth').onclick=()=>session?logout():login();
id('refresh').onclick=()=>refresh(true);
all('.search input').forEach(el=>el.oninput=()=>filter(el.dataset.target));
all('.hints code,.gate code').forEach(el=>{
 const b=tag('button',el.textContent,'shortcut');
 b.type='button';
 b.onclick=()=>execute(el.textContent.replace('› ','').split(' ')[0]);el.replaceWith(b);
});
document.addEventListener('keydown',e=>{if(e.key==='/'&&!id('chatDialog').open&&e.target.tagName!=='INPUT'&&!id('dialog').open){e.preventDefault();id('cmd').focus()}});
document.addEventListener('visibilitychange',()=>{if(!document.hidden){if(session)refresh();else restore()}});
window.addEventListener('pagehide',()=>{lock();say('工作区已锁定。')});
window.addEventListener('pageshow',e=>{if(e.persisted)restore()});
restore();setInterval(()=>{if(sending||!session||!snapshot||++idleTicks>=3){idleTicks=0;refresh()}},10000);
let idleTicks=0;
