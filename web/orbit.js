(()=>{
const $=s=>document.querySelector(s),root=id('vesta'),stage=tag('section',null,'cosmos'),sky=tag('canvas'),ring=tag('div',null,'orbits'),caption=tag('div',null,'caption'),state=tag('strong'),mode=tag('small'),pause=tag('button'),mini=tag('canvas'),nav=tag('nav',null,'views open-only');
$('.wordmark').textContent='V E S T A';$('.identity-note b').textContent='星轨观测站';$('.identity-note span').textContent='ORBIT  /  01';
stage.setAttribute('aria-label','主智能体与成员星轨');sky.setAttribute('aria-hidden','true');caption.append(state,mode);stage.append(sky,ring,caption,pause);$('main').prepend(stage);mini.width=mini.height=112;mini.className='mini';$('.chatBar').prepend(mini);
const panels=all('.window'),grid=$('.windows');grid.classList.add('single');$('.workspace-label').prepend(nav);
function select(i){panels.forEach((p,j)=>p.classList.toggle('chosen',i===j));[...nav.children].forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)))}
['最新动态','智能体','项目','对话记录'].forEach((s,i)=>{const b=tag('button',s);b.onclick=()=>select(i);nav.append(b)});select(0);
panels.forEach((p,i)=>p.addEventListener('focus',()=>select(i)));
function command(s){const k=s.trim().replace(/^\//,'').split(/\s/)[0].toLowerCase();if(Object.hasOwn(which,k))select(panes.indexOf(which[k]))}
root.addEventListener('click',e=>{const b=e.target.closest('.shortcut,#run');if(b)command(b.id==='run'?id('cmd').value:b.textContent.trim().replace('› ',''))},true);id('cmd').addEventListener('keydown',e=>{if(e.key==='Enter')command(e.target.value)},true);
const reduce=matchMedia('(prefers-reduced-motion: reduce)');let still=reduce.matches,t=0,last=0,w=0,h=0,scale=1,angle=0,seen=null,count=-1,nodes=[],main,active=false,hue=184,visible=true;
function motion(){pause.textContent=still?'▷ 开启动画':'Ⅱ  暂停动画';pause.setAttribute('aria-pressed',String(still))}motion();pause.onclick=()=>{still=!still;motion()};
const hues={low:166,light:166,medium:201,high:259,xhigh:312,max:35};
let targetHue=184,energy=0;
function power(level){return level?({low:.32,light:.32,medium:.5,high:.68,xhigh:.85,max:1}[level]??.5):0}
function sync(){const priv=root.dataset.session==='authenticated'?snapshot:'',n=parseInt(id('agents').textContent,10)||0;
 if(priv!==seen||count!==n){seen=priv;count=n;let people=priv?JSON.parse(priv).people:[];main=people.find(p=>p.kind==='mind');const list=priv?people.filter(p=>p.kind!=='mind'):Array.from({length:Math.min(n,12)},(_,i)=>({name:'N° '+String(i+1).padStart(2,'0')}));
 const old=new Map(nodes.map(b=>[b.textContent,b.anim]));ring.replaceChildren();nodes=list.slice(0,12).map((p,i)=>{const b=tag(priv?'button':'span',p.name,'sat');b.anim=old.get(p.name)||{phase:i,h:182,e:0};b.anim.level=p.live;b.style.setProperty('--sat',String(b.anim.h));ring.append(b);if(priv){b.title=[p.model,p.effort,'查看智能体面板'].filter(Boolean).join(' · ');b.onclick=()=>{select(1);const a=id('research');a.pickMember?.(p.name);a.closest('.window').scrollIntoView({block:'nearest',behavior:still?'auto':'smooth'})}}return b});if(!priv)select(0)}
 const online=id('mind').dataset.state==='online',jobs=Number(id('running').textContent)>0,eff=main?.effort;
 active=power(main?.live);targetHue=active?(hues[main.live]??220):!online?12:181;
 const title=active?'处理中':!online?id('mind').textContent:'在线';state.textContent='主智能体  ·  '+title;mode.textContent=eff?'主控配置  /  '+(eff==='low'?'LIGHT':eff.toUpperCase()):'VESTA   /   '+(sending?'RESPONSE':jobs?'ACTIVE':'CORE');document.body.style.setProperty('--tone',hue);
}
new MutationObserver(sync).observe(root,{attributes:true,attributeFilter:['data-session']});for(const k of ['running','agents','mind','chatStatus'])new MutationObserver(sync).observe(id(k),{childList:true});new MutationObserver(sync).observe(id('research'),{childList:true});sync();
const c=sky.getContext('2d'),m=mini.getContext('2d'),tau=Math.PI*2,stars=Array.from({length:340},()=>[Math.random(),Math.random(),Math.random()]);
const swarm=Array.from({length:44},(_,i)=>{const ring=i%3;return{a:Math.random()*tau,r:1+ring*.1+(Math.random()-.5)*.06,b:1-ring*.11+(Math.random()-.5)*.05,v:(i%3===0?-1:1)*(.035+Math.random()*.09)*(1+ring*.32),s:.55+Math.random()*1.55,p:Math.random()*tau,d:(i%3-1)*16}});
function size(){w=stage.clientWidth;h=stage.clientHeight;scale=Math.min(devicePixelRatio||1,2);sky.width=w*scale;sky.height=h*scale;c.setTransform(scale,0,0,scale,0,0)}new ResizeObserver(size).observe(stage);size();
new IntersectionObserver(a=>visible=a[0].isIntersecting).observe(stage);
function col(a,l=70,d=0){return `hsla(${hue+d},100%,${l}%,${a})`}
function core(g,r,small){g.save();g.scale(r,r);g.globalCompositeOperation='lighter';const glow=g.createRadialGradient(0,0,0,0,0,1.85);glow.addColorStop(0,col(.32));glow.addColorStop(.44,col(.19,50,30));glow.addColorStop(.55,col(.12));glow.addColorStop(1,col(0));g.fillStyle=glow;g.fillRect(-2,-2,4,4);
 const N=small?15:44;for(let j=0;j<N;j++){const a=j/N*tau,rot=a+t*.15;g.beginPath();for(let i=0;i<=112;i++){const b=tau*i/112,u=b+.32*Math.sin(3*b+t+a),v=.77+.12*Math.cos(3*b+2*a+t)+.08*Math.sin(5*b-a-t*.8),x=v*Math.cos(u),y=v*Math.sin(u)*(.64+.33*Math.sin(a*2+t*.36));const X=x*Math.cos(rot)-y*Math.sin(rot),Y=y*Math.cos(rot)+x*Math.sin(rot);g.lineTo(X,Y)}g.strokeStyle=col(.18+.16*Math.cos(a)**2,65,42*Math.sin(a));g.lineWidth=(small?1.5:.82)/r;g.stroke()}
 for(let j=0;j<(small?80:650);j++){let z=1-2*j/(small?80:650),u=j*2.39996+t*.24,x=Math.sqrt(1-z*z)*Math.sin(u),v=1+.042*Math.sin(6*x+t*2+3*z);g.fillStyle=col(.52+.38*Math.sin(u),78);g.fillRect(x*v,z*v,1.35/r,1.35/r)}
 g.rotate(.13*Math.sin(t));g.beginPath();g.moveTo(-.21,-.16);g.lineTo(0,.2);g.lineTo(.21,-.16);g.strokeStyle='#e6ffff';g.lineWidth=.045;g.shadowColor=col(1);g.shadowBlur=14;g.stroke();g.restore()}
function frame(now){requestAnimationFrame(frame);if(document.hidden||now-last< (still?250:active?25:40))return;const dt=still?0:Math.min(.08,(now-last)/1000);last=now;const k=still?1:1-Math.exp(-dt/(active?.65:1.05));energy+=(Number(active)-energy)*k;const delta=(targetHue-hue+540)%360-180;hue=Math.abs(delta)<.05?targetHue:(hue+delta*k+360)%360;document.body.style.setProperty('--tone',hue);t+=dt*(.58+1.57*energy);if(!ring.matches(':focus-within'))angle+=dt*(.055+.1*energy);
 if(id('chatDialog').open){m.clearRect(0,0,112,112);m.save();m.translate(56,56);core(m,45+1.6*Math.sin(t*1.15),true);m.restore()}
 if(!visible||!w)return;c.clearRect(0,0,w,h);for(const [x,y,q] of stars){c.fillStyle=col(.15+q*.43+.1*Math.sin(t+x*40),87);c.fillRect(x*w,y*h,1.5*q,1.5*q)}
 const X=w/2,Y=h*.46,R=Math.min(w*.19,h*.235),A=Math.min(w*.5-46,h*.66),B=h*.32;c.save();c.translate(X,Y);
 for(let j=0;j<3;j++){c.beginPath();c.ellipse(0,0,A*(1+j*.1),B*(1-j*.11),j===0?0:j===1?.22:-.22,0,tau);c.strokeStyle=col(j===0?.34:.16);c.lineWidth=1;c.stroke()}
 nodes.forEach((b,i)=>{const s=b.anim,z=power(s.level),f=still?1:1-Math.exp(-dt/(z?.65:1.05));s.e+=(z-s.e)*f;s.h+=(((z?(hues[s.level]??220):182)-s.h+540)%360-180)*f;s.phase+=dt*(.72+6*s.e);const energy=s.e,t=s.phase;b.style.setProperty('--sat',String(s.h));const a=angle+tau*i/nodes.length+.52,x=A*Math.cos(a),y=B*Math.sin(a);b.style.transform=`translate(-50%,-50%) translate(${x}px,${y}px) scale(${1+.08*energy+(.014+.09*energy)*Math.sin(t)})`;const type=({对话:0,研究:1,执行:2,复核:3}[b.textContent]??i%4),pulse=Math.sin(t),ink=`hsl(${s.h},100%,70%)`;c.save();c.translate(x,y-31);const zoom=(w<500?.78:1)*(1+.3*energy+(.035+.2*energy)*pulse);c.scale(zoom,zoom);c.strokeStyle=ink;c.fillStyle='#051329';c.shadowColor=ink;c.shadowBlur=5+18*energy;c.lineWidth=1.7;c.lineJoin='round';
 c.save();c.shadowBlur=0;const H=s.h+[97,18,-144,40][type]*(1-Math.min(1,energy*3)),tint=(d=0,l=70,a=1)=>`hsla(${H+d},100%,${l}%,${a})`;
 function dot(u,v,r,color){c.beginPath();c.arc(u,v,r,0,tau);c.fillStyle=color;c.fill()}
 function halo(u,v,r,d,intensity){const g=c.createRadialGradient(u,v,0,u,v,r);g.addColorStop(0,tint(d,68,intensity));g.addColorStop(1,tint(d,48,0));dot(u,v,r,g)}
 function oval(rx,ry,rot,start,end,color,width){c.beginPath();c.ellipse(0,0,rx,ry,rot,start,end);c.strokeStyle=color;c.lineWidth=width;c.stroke()}
 halo(0,0,33,0,.32+energy*.5);
 if(type===0){
 c.scale(1,.78);c.rotate(t*.27);c.globalCompositeOperation='lighter';
 for(let j=0;j<3;j++)for(let k=0;k<23;k++){const a=j*tau/3+k*.127,r=3+k*.93,u=r*Math.cos(a),v=r*Math.sin(a);halo(u,v,10-k*.23,j*36-58,.23);dot(u+2*Math.sin(k*24),v+3*Math.cos(k*17),.45+.46*Math.cos(t+k)**2,tint(j*35-55,83,.85))}
 halo(0,0,10,0,1);dot(0,0,3,'white')
 }else if(type===1){
 c.rotate(-.39+.09*pulse);const belt=(a,b)=>{for(const r of [21,24,28])oval(r,r*.26,0,a,b,tint(r-44,80,r===24?.95:.67),r===24?2.7:.9)};belt(Math.PI,tau);
 const g=c.createRadialGradient(-7,-9,1,-4,-5,22);g.addColorStop(0,'#efffff');g.addColorStop(.38,tint(-13,62));g.addColorStop(.85,tint(29,19));g.addColorStop(1,'#030a21');dot(0,0,16,g);c.save();c.clip();for(let j=-3;j<=3;j++){c.beginPath();c.moveTo(-17,j*4);c.quadraticCurveTo(4,6+j*4+Math.sin(t+j),17,j*4);c.strokeStyle=tint(-20,90,.32);c.lineWidth=j===1?3:1;c.stroke()}c.restore();oval(16,16,0,0,tau,tint(0,80,.8),.9);belt(0,Math.PI);dot(26*Math.cos(t),7*Math.sin(t),1.7,'white')
 }else if(type===2){
 c.rotate(t*.16);halo(0,0,29+2*pulse,-17,.83);
 for(let j=0;j<13;j++){c.rotate(tau/13);const v=.5+.5*Math.sin(t*1.6+j*8),r=17+v*6+(j%4===0?5:0);c.beginPath();c.moveTo(-5,-12);c.bezierCurveTo(-9,-r,7+3*v,-r-2,4,-12);c.strokeStyle=tint(-17,59,.45+.45*v);c.lineWidth=1.15;c.stroke();if(j%3===0)dot(1,-r,.9,tint(9,85,.8))}
 const sun=c.createRadialGradient(-4,-5,0,0,0,15);sun.addColorStop(0,tint(15,97));sun.addColorStop(.52,tint(9,73));sun.addColorStop(.91,tint(-14,54));sun.addColorStop(1,tint(-26,43));dot(0,0,15,sun);
 for(let j=0;j<56;j++){const a=j*2.4+t*.12,r=13.5*Math.sqrt(j/56);dot(r*Math.cos(a),r*Math.sin(a),.55+.6*Math.sin(j+t)**2,tint(12,95,.22+.16*Math.cos(t*2+j)))}
 oval(15,15,0,0,tau,tint(10,85),1.1);oval(15.8,15.8,0,t,t+1.1,'#fffbea',1.4)
 }else{
 c.rotate(.52+.27*pulse);c.globalCompositeOperation='lighter';for(const sign of [-1,1]){c.scale(1,sign);const g=c.createLinearGradient(0,0,0,29);g.addColorStop(0,'white');g.addColorStop(1,tint(-32,60,0));c.fillStyle=g;c.beginPath();c.moveTo(-4,0);c.lineTo(-1,28);c.lineTo(1,28);c.lineTo(4,0);c.fill()}
 for(let j=0;j<5;j++){const a=t*1.6+j*1.26;oval(21,6,0,a,a+.95,tint(-43,74),2);oval(7,18,j*.14-.29,0,tau,tint(j*12,72,.47),.9)}halo(0,0,14,-20,1);dot(0,0,6+pulse,'white')}
 c.restore();c.strokeStyle=ink;if(energy>.01){c.globalAlpha=Math.min(1,energy*2);c.lineWidth=2.5;for(let j=0;j<3;j++){c.beginPath();c.arc(0,0,27+2*pulse,t+j*tau/3,t+j*tau/3+1.28);c.stroke()}}c.restore();if(energy>.01){c.beginPath();c.arc(x,y,28+6*Math.sin(t),0,tau);c.fillStyle=`hsla(${s.h},100%,65%,${.24*energy})`;c.fill()}c.beginPath();c.moveTo(x,y);c.quadraticCurveTo(x*.52-y*.28,y*.52+x*.13,0,0);c.strokeStyle=col(.12+.2*energy);c.stroke();if(energy>.001){c.save();c.globalAlpha=energy;let v=(t*.42+i*.23)%1;c.beginPath();c.arc(v*v*x+2*v*(1-v)*(x*.52-y*.28),v*v*y+2*v*(1-v)*(y*.52+x*.13),2,0,tau);c.fillStyle=col(.95);c.fill();c.restore()}});
 for(const s of swarm){const a=s.a+t*s.v,x=A*s.r*Math.cos(a),y=B*s.b*Math.sin(a),tw=.3+.7*Math.pow(.5+.5*Math.sin(t*2.5+s.p),1.6);
  c.beginPath();c.arc(x,y,s.s*3,0,tau);c.fillStyle=col(tw*.15,72,s.d);c.fill();
  c.beginPath();c.arc(x,y,s.s*.9,0,tau);c.fillStyle=col(.32+tw*.62,88,s.d);c.fill();
  if(s.s>1.5){const q=s.s*(1.6+1.5*tw),sp=a*.7;c.beginPath();c.moveTo(x-Math.cos(sp)*q,y-Math.sin(sp)*q);c.lineTo(x+Math.cos(sp)*q,y+Math.sin(sp)*q);c.moveTo(x+Math.sin(sp)*q*.7,y-Math.cos(sp)*q*.7);c.lineTo(x-Math.sin(sp)*q*.7,y+Math.cos(sp)*q*.7);c.strokeStyle=col(tw*.5,82,s.d);c.lineWidth=.7;c.stroke()}}
 const breath=Math.sin(t*1.15);if(!still)c.translate(Math.sin(t*.62)*3.2+breath*2.2,Math.cos(t*.83)*2.6);core(c,R*(1+.055*breath),false);c.restore()}
 requestAnimationFrame(frame);
})();
