(()=>{
'use strict';
const live=id('live'),tabs=id('liveTabs'),search=id('liveSearch');
if(!live||!tabs)return;
let data=null,mode='全部';
const names={host_file:'管理网页或工作文件',backend_code:'维护后台程序',recall:'查阅历史记录',public_search:'查询公开资料',compute:'运行计算',dispatch:'分派协作',request_host:'申请主机操作',clock:'查看时间',cloud_status:'检查云服务器资源',codex:'连接智能体',memory_summary:'整理记忆',memory_policy:'查看或调整记忆设置',main_memory:'管理对话上下文',dialogue_memory:'管理对话记忆',delegate:'分派子任务'};
const verbs={read:'读取',write:'写入',patch:'修改',list:'查看目录',apply:'提交发布',status:'检查发布状态',delete:'删除',rollback:'回退版本',mkdir:'创建目录'};
function clean(v){let s=String(v??'').trim();if(/^[\[{]/.test(s))try{const o=JSON.parse(s);s=Object.values({a:o.reply||o.answer||o.summary||o.report||o.result||o.message||o.text||o.info,b:o.next||o.brief}).filter(x=>typeof x==='string').join('\n')}catch{if(/^\{\s*"/.test(s))return ''}return s.replace(/```[\s\S]*?(?:```|$)/g,'（代码见原文）').replace(/^#{1,6}\s+/gm,'').replace(/\*\*|`/g,'').trim()}
function short(s,n=48){s=clean(s).replace(/\s+/g,' ');return s.length>n?s.slice(0,n)+'…':s}
function preview(s){const lines=clean(s).split(/\n+|(?<=[。！？])/).map(x=>x.trim()).filter(Boolean);const risk=lines.find(x=>/尚未|未能|还没|未确认|待确认|未执行|未通过|排队|需要你|无法|失败|超时|没法/.test(x));return short(lines.slice(0,2).join(' '),125)+(risk&&!lines.slice(0,2).includes(risk)?'\n注意：'+short(risk,90):'')}
const states={success:'成功',done:'已完成',completed:'已完成',running:'进行中',failed:'失败',error:'出错',pending:'等待中',ok:'正常',blocked:'受阻',waiting:'等待中',paused:'已暂停',cancelled:'已取消'};
function items(d){const out=[];const tickets=new Map();
for(const c of d.history||[]){const q=clean(c.question).replace(/^(?:主智能体|维斯塔)[，,：: ]*/,'');const a=clean(c.reply);if(!q||(!c.ticket&&c.source!=='deployment'&&!/修改|改[一这下好]|修复|修好|检查|查[查一下看询]|研究|分析|计算|测试|验证|执行|部署|发布|任务|调整|设置|优化|替换|更新|增加|添加|取消|删除|尝试|帮我|请你|安排|创建|设计|整理|写一|制作|解决|处理|开发|运行|排查|确认|调查|实现|重启|切换|改成/.test(q)))continue;
const pending=!a||/^主智能体正在处理，编号/.test(a);const parts=q.split(/[，。！？；\n]/).map(x=>x.trim()).filter(x=>x.length>=5);const title=parts.find(x=>/修改|修复|修好|检查|查[查一下看询]|研究|分析|尝试|优化|调整|增加|改[一这下]|设置|执行|测试|排查/.test(x))||parts.sort((x,y)=>y.length-x.length)[0]||q;
const topic=/选项卡/.test(q)&&/动画|呼吸/.test(q)?'优化智能体和项目选项卡，平滑思考动画':/网页|展示页/.test(q)&&/修改|改这|调整|显示更多/.test(q)?(/任务|进展|动态/.test(q)?'调整网页上的任务与工作进展展示':'修改网页展示'): /代理/.test(q)&&/节点|网络代理/.test(q)?(/节点/.test(q)?'检查云端代理服务和节点选择':'尝试修复网络代理'):/gpt/i.test(q)&&/离线/.test(q)?'排查 GPT 离线原因':title;
const it={kind:'任务',uid:'c'+(c.ticket||c.stamp+q.slice(0,15)),stamp:c.stamp,title:short(topic),badge:(c.source==='deployment'?'发布复核':pending?'待回复':'即时委托')+' · 处理：'+handlerName(c),summary:pending?'尚无最终回复':preview(a)||'展开查看回复',body:'需求：'+q+'\n\n'+(pending?'尚无最终回复':'处理回复：\n'+a),raw:c.reply};if(c.ticket){const old=tickets.get(c.ticket);if(old){if(old.pending&&!pending)Object.assign(old,it,{pending});continue}it.pending=pending;tickets.set(c.ticket,it)}out.push(it)}
for(const p of d.projects||[]){const rounds=p.rounds||[],r=rounds[0]||{};const desc=p.report||p.info||r.result||p.brief;out.push({kind:'任务',uid:'p'+p.id,stamp:p.updated||p.stamp||r.stamp||p.created||0,title:'#'+p.id+' '+short(p.title),badge:'后台 · '+(states[p.status]||p.status||'状态待确认')+' · 主责：'+(p.lead||'未指定'),summary:preview(desc)||'暂无进度说明',body:['负责人：'+(p.lead||'未指定'),clean(p.title),p.info&&'进展：'+clean(p.info),p.report&&'报告：'+clean(p.report),p.brief&&'安排：'+clean(p.brief),...rounds.map(x=>'第 '+x.n+' 轮 · '+fmt(x.stamp,true)+'\n'+clean(x.result)+'\n'+clean(x.review))].filter(Boolean).join('\n\n')})}
for(const w of d.work||[])out.push({kind:'研究',uid:'w'+w.stamp+w.name+short(w.topic),stamp:w.stamp,title:short(w.topic)||'研究记录',badge:[w.name,states[w.state]||w.state].filter(Boolean).join(' · '),summary:preview(w.result)||'暂无文字结论',body:[clean(w.topic),clean(w.result)].join('\n\n'),raw:w.result});
const groups=new Map();for(const a of d.activity||[]){const [tool,op]=String(a.tool||'').split('.');const name=(verbs[op]&&(tool==='host_file'||tool==='backend_code'))?verbs[op]+(tool==='host_file'?'文件':'后台程序'):names[tool]||'智能体操作';const key=a.scope||'智能体';const status=states[a.state]||a.state||'';const txt=clean(a.detail);const entry=fmt(a.stamp,true)+'  '+name+'  '+status+(txt?'\n'+short(txt,240):'');let g=groups.get(key);if(!g||Math.abs(g.stamp-a.stamp)>600){g={kind:'操作',uid:'o'+(a.id||key+a.stamp),stamp:a.stamp,title:key.replace(/^上报(\d+)$/,'即时请求 $1').replace(/^任务(\d+)$/,'后台任务 $1'),actions:[],body:'',raw:'',n:0};groups.set(key,g);out.push(g)}g.n++;if(!g.actions.includes(name))g.actions.push(name);g.badge=g.n+' 次操作';g.summary=g.actions.join('、');g.body+=entry+'\n\n';g.raw+=[a.tool,a.state,a.detail].join(' ')+'\n'}
return out.sort((a,b)=>(Number(b.stamp)||0)-(Number(a.stamp)||0))}
function draw(){if(!data)return;const q=search.value.trim().toLowerCase();const rows=data.filter(x=>!q||[x.title,x.badge,x.summary,x.body,x.raw].join(' ').toLowerCase().includes(q));const list=k=>rows.filter(x=>k==='全部'||x.kind===k);for(const b of tabs.querySelectorAll('[data-mode]')){const k=b.dataset.mode;b.textContent=k+' '+list(k).length;b.setAttribute('aria-pressed',String(k===mode))}
const opened=new Set([...live.querySelectorAll('.live-record[open]')].map(x=>x.dataset.uid)),top=live.scrollTop;const frag=document.createDocumentFragment();const visible=list(mode);if(mode==='全部'||mode==='任务'){const n=list('任务').filter(x=>x.uid.startsWith('c')).length;frag.append(tag('p',`即时委托 ${n} · 后台任务 ${list('任务').length-n}　即时委托摘自近期请求和回复，不代表已完成。`,'live-when'))}
function card(x){const det=tag('details',null,'live-record');det.dataset.uid=x.uid;det.dataset.kind=x.kind;det.open=opened.has(x.uid);const sum=tag('summary'),head=tag('div',null,'live-head');head.append(tag('span',x.kind,'live-kind'),tag('b',x.title),tag('span',x.badge,'live-badge'));sum.append(head,tag('div',x.stamp?fmt(Number(x.stamp),true):'时间未记录','live-when'),tag('div',x.summary,'live-preview'));const body=tag('div',null,'live-detail');body.append(tag('p',x.body));if(x.raw&&String(x.raw).trim()!==clean(x.raw)||x.kind==='操作'){const more=tag('details');more.append(tag('summary','查看原始记录'),tag('p',x.raw));body.append(more)}det.append(sum,body);frag.append(det)}
const featured=mode==='全部'?list('任务').slice(0,3):[];if(featured.length){frag.append(tag('h3','最近的委托','live-head'));featured.forEach(card);if(visible.length>featured.length)frag.append(tag('h3','其他动态 · 按时间排列','live-head'))}for(const x of visible)if(!featured.includes(x))card(x);if(!visible.length)frag.append(tag('p',q?'没有匹配的记录。':'近期没有这类记录。','live-empty'));live.replaceChildren(frag);live.scrollTop=top}
tabs.onclick=e=>{const b=e.target.closest('[data-mode]');if(b){mode=b.dataset.mode;live.scrollTop=0;draw()}};search.oninput=()=>{live.scrollTop=0;draw()};const base=window.populate;function boards(d,opened,top){
 const tasks=data.filter(x=>x.kind==='任务'),projects=id('projects'),agents=id('research');
 const jobs=new Map(d.projects.map(p=>['p'+p.id,p]));
 const original=new Map([...projects.querySelectorAll('.record')].map(el=>[el.dataset.uid,el]));
 const immediate=tasks.filter(x=>!jobs.has(x.uid));
 function heading(root,title,hint){const h=root.closest('.window').querySelector('h2');if(h)h.textContent=title;document.querySelector('[data-target="'+root.id+'"]').placeholder=hint}
 heading(projects,'任务进展','搜索委托、负责人、进展或结果');heading(agents,'成员近况','搜索成员、任务或研究结论');
 function note(root,s){root.append(tag('p',s,'board-note'))}
 function summary(body,s){body.previousElementSibling.append(tag('div',s,'board-result'))}
 const when=x=>x.stamp?fmt(Number(x.stamp),true):'时间未记录';
 projects.replaceChildren();note(projects,`按最近更新排列 · ${immediate.length} 项即时委托，${jobs.size} 项后台任务。即时委托从对话中提取，回复不等于完成。`);
 for(const x of tasks){const p=jobs.get(x.uid);const body=row(projects,x.uid,x.title,x.badge,when(x)+(p?' · 第 '+p.step+' 轮':''),opened.has(x.uid));summary(body,x.summary);
 if(p&&original.has(x.uid)){line(body,'任务目标',p.title);body.append(...original.get(x.uid).querySelector('.detail').childNodes)}else line(body,'委托与回复',x.body);
 }
 if(!tasks.length)note(projects,'近期还没有任务记录。');projects.append(tag('p','没有匹配结果。','nomatch'));
 heading(agents,'智能体面板','搜索名称、模型、档位或职责');
 filter('projects');projects.scrollTop=top.projects;
 const people=new Map(d.people.map(p=>[p.name,p]));
 for(const w of d.work)if(!people.has(w.name))people.set(w.name,{name:w.name,kind:'temp',model:w.model,effort:w.effort});
 const q=document.querySelector('[data-target=research]'),level=v=>v==='low'?'light':v||'未提供';
 const kind=p=>({mind:'主控',chat:'对话',temp:'历史成员',work:'工作'}[p.kind]||'工作');
 const status=p=>p.live?'思考中 · '+level(p.live):p.kind==='temp'?'仅历史记录':'未检测到活动';
 const menu=tag('div',null,'crewNav'),panel=tag('div',null,'crewPanel');menu.setAttribute('role','group');menu.setAttribute('aria-label','切换智能体');agents.replaceChildren(menu,panel);
 function show(p){
 panel.replaceChildren();for(const b of menu.children)b.setAttribute('aria-pressed',String(b.dataset.name===p?.name));
 if(!p){panel.append(tag('span',people.size?'没有匹配的智能体。':'暂无成员数据。'));return}
 const records=d.work.filter(w=>w.name===p.name),jobs=d.projects.filter(j=>j.lead===p.name),facts=tag('div',null,'crewFacts');
 panel.append(tag('strong',p.name+' · '+kind(p)),facts);
 function fact(k,v){const box=tag('div');box.append(tag('small',k),tag('b',v));facts.append(box)}
 const hist=p.kind==='temp';fact(hist?'记录中的模型':'配置模型',p.model||'未提供');fact(hist?'记录中的档位':'默认思考档位',level(p.effort));fact('采样状态',status(p));if(p.version)fact('角色版本','v'+p.version);fact('主责任务',jobs.length+' 项');fact('署名工作',records.length+' 条');
 function chart(title,rows,read){const box=tag('div'),counts=new Map();for(const x of rows){const k=read(x);counts.set(k,(counts.get(k)||0)+1)}box.append(tag('small',title));for(const [k,n] of counts){const r=tag('div',null,'crewBar'),bar=tag('progress');bar.max=rows.length;bar.value=n;bar.setAttribute('aria-label',k+' '+n+' / '+rows.length);r.append(tag('span',k),bar,tag('b',n));box.append(r)}panel.append(box)}
 if(jobs.length)chart('主责任务 · 状态分布',jobs,j=>states[j.status]||j.status||'未知');
 if(records.length)chart('署名工作 · 思考档位分布',records,x=>level(x.effort));
 else if(!jobs.length)panel.append(tag('small','暂无署名工作或主责任务可绘图。'));
 panel.append(tag('small','仅统计本次返回的项目和团队最近 '+d.work.length+' 条工作记录。未检测到活动不代表离线。'));
 if(p.role)panel.append(tag('div','职责','badge'),tag('div',p.role,'crewText'));
 }
 agents.pickMember=name=>{selected=name;q.value='';agents.matchMembers();agents.scrollTop=0;[...menu.children].find(b=>b.dataset.name===name)?.focus({preventScroll:true})};
 agents.matchMembers=()=>{const term=q.value.trim().toLowerCase(),list=[...people.values()].filter(p=>[p.name,p.model,level(p.effort),kind(p),status(p),p.role].join(' ').toLowerCase().includes(term));menu.replaceChildren();for(const p of list){const b=tag('button',p.name,p.live?'working':'');b.type='button';b.dataset.name=p.name;b.append(tag('small',p.live?'思考中':kind(p)));b.onclick=()=>{selected=p.name;show(p);agents.scrollTop=0};menu.append(b)}show(list.find(p=>p.name===selected)||list[0]);return list.length};
 agents.matchMembers();agents.scrollTop=top.research;
}
let selected='';const originalFilter=window.filter;window.filter=function(k){const a=id('research');if(k==='research'&&a.querySelector('.crewNav')){a.scrollTop=0;return a.matchMembers()}return originalFilter(k)};
new MutationObserver(()=>{if(id('vesta').dataset.session!=='authenticated'){selected='';const a=id('research');delete a.pickMember;delete a.matchMembers}}).observe(id('vesta'),{attributes:true,attributeFilter:['data-session']});
window.populate=function(d){const opened=new Set(all('#projects .record[open],#research .record[open]').map(x=>x.dataset.uid)),top={research:id('research').scrollTop,projects:id('projects').scrollTop};base(d);data=items(d);draw();boards(d,opened,top)};new MutationObserver(()=>{if(id('vesta').dataset.session!=='authenticated'){data=null;live.replaceChildren();search.value='';mode='全部';for(const b of tabs.querySelectorAll('[data-mode]'))b.textContent=b.dataset.mode}}).observe(id('vesta'),{attributes:true,attributeFilter:['data-session']});
})();
