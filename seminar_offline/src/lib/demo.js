/* "Robi's night, live": the whole loop at once. Needs house.js. W=1664,H=760. window.REC = {start,count} records frames. */
const V=view(0,0,1180,664),DT=1/30,PX=1204;
const NP=500,RA=[],LR=[];for(let i=0;i<16;i++)RA.push(i*6.283/16);for(let i=0;i<90;i++)LR.push(i*6.283/90);
const CH=['Wake up','Find myself','Deliver tea','The cat!','Lost & found','Tea delivered','A box!','Home'];
const L={laser:true,guesses:true,drift:true,route:true};
let badN=0,goodN=0,lastPop=-9,R,O,PS,MH,MF,goal,path,pi,phase,chap,cap,toast,toastT,pl,replans,lostN,lostT,bestE,spread,est,conf,wasConf,trail,otrail,tm,T,n,kidnapDone,manual,tea,safety,occ,inf,vNow,cupAt,planT,checkT,paused=false;
function reset(){SEED=21;BOXES=[];rebuild();R=[1.5,6.4,-0.4];O=R.slice();PS=[];for(let i=0;i<NP;i++)PS.push(uni());MH=new Uint16Array(GW*GH);MF=new Uint16Array(GW*GH);
goal=null;path=null;pi=0;phase='wake';chap=0;manual=false;tea=true;cupAt=null;replans=0;lostN=0;lostT=0;badN=0;goodN=0;lastPop=-9;bestE=9;spread=9;est=[0,0,0];conf=false;wasConf=false;trail=[];otrail=[];tm=0;T=0;n=0;kidnapDone=false;safety=0;vNow=0;planT=0;checkT=0;
pl={sense:0,est:0,map:0,plan:0,act:0};occ=new Uint8Array(GW*GH);inf=inflate(occ,1,3);say('Robi wakes up in the kitchen. It has no idea where it is: 500 guesses are spread over the whole house. It turns on the spot to look around.');toast='';toastT=0}
function uni(){const p=randFree(0.2);return[p[0],p[1],rnd()*6.283,1]}
function say(s){cap=s}
function pop(s){toast=s;toastT=2.6}
function mapOcc(){for(let i=0;i<GW*GH;i++)occ[i]=MH[i]>=2&&MH[i]*4>=MF[i]?1:0;return occ}
function plan(quiet){if(!goal)return;inf=inflate(mapOcc(),1,3);const s=nearestOpen(inf.block,cellOf(est)),gc=nearestOpen(inf.block,cellOf(goal));const r=astar(inf.block,inf.pen,s,gc);pl.plan=1;if(!quiet)replans++;
if(r.path){path=smooth(r.path.map(cc));pi=0}else path=null}
function pfUpdate(){const Z=RA.map(a=>cast(R[0],R[1],R[2]+a,8)+0.03*gauss());let be=1e9;const Ls=[];
let bp=PS[0];for(const p of PS){let s=0;if(!free(p[0],p[1],0.15))s=99;else for(let i=0;i<RA.length;i++){const e=Math.min(1.5,Math.abs(cast(p[0],p[1],p[2]+RA[i],8)-Z[i]));s+=e*e}Ls.push(s);if(s<be){be=s;bp=p}}bp=bp.slice();
bestE=Math.sqrt(be/RA.length);let sum=0;for(let i=0;i<NP;i++){PS[i][3]=Math.exp(-(Ls[i]-be)/(2*0.35*0.35));sum+=PS[i][3]}
const out=[],st=sum/NP;let r=rnd()*st,cum=0,j=0;for(let i=0;i<NP;i++){const u=r+i*st;while(cum+PS[j][3]<u&&j<NP-1){cum+=PS[j][3];j++}const p=PS[j];out.push([p[0]+0.035*gauss(),p[1]+0.035*gauss(),p[2]+0.03*gauss(),1])}PS=out;
if(bestE>0.5){lostN++;if(lostN>=2){for(let i=0;i<NP;i++)if(rnd()<0.5)PS[i]=uni();lostN=0}}else lostN=0;for(let i=0;i<NP;i++)if(rnd()<0.015)PS[i]=uni();
if(lostT>6){for(let i=0;i<NP;i++)if(rnd()<0.3)PS[i]=[R[0]+0.6*gauss(),R[1]+0.6*gauss(),R[2]+0.4*gauss(),1];lostT=0}
const ps=pfStats(PS,bp),jump=Math.hypot(ps.est[0]-est[0],ps.est[1]-est[1]);est=ps.est;spread=ps.frac>0.5?ps.spread:9;if(bestE>0.5)badN++;else badN=0;
if(ps.frac>0.7&&ps.spread<0.35&&bestE<0.25&&jump<0.3)goodN++;else goodN=0;if(!conf){if(goodN>=8)conf=true}else if(badN>=2||ps.frac<0.4||jump>1.0){conf=false;goodN=0}pl.est=1}
function mapUpdate(){if(!conf)return;pl.map=1;for(const a of LR){const d=cast(R[0],R[1],R[2]+a,5),A=est[2]+a,ca=Math.cos(A),sa=Math.sin(A);let last=-1;
for(let s=0.2;s<d-0.15;s+=0.15){const c2=cellOf([est[0]+ca*s,est[1]+sa*s]),i=c2[1]*GW+c2[0];if(i!==last){MF[i]=Math.min(60000,MF[i]+1);last=i}}
if(d<5){const c2=cellOf([est[0]+ca*(d+0.05),est[1]+sa*(d+0.05)]);MH[c2[1]*GW+c2[0]]+=1}}}
function setGoal(p,m){goal=p;plan(true);if(m)say(m)}
function step(){T+=DT;tm+=DT;n++;for(const k2 in pl)pl[k2]=Math.max(0,pl[k2]-DT*2.5);if(toastT>0)toastT-=DT;pl.sense=1;
let v=0,w=0;safety=Math.max(0,safety-DT);
if(!conf){w=0.9;lostT+=DT}else if(goal&&path){const s=steer(path,pi,est[0],est[1],est[2],0.8);pi=s[2];v=s[0];w=s[1];if(s[3]||Math.hypot(goal[0]-est[0],goal[1]-est[1])<0.3){v=0;w=0;arrived()}}
if(v>0){const nx=R[0]+Math.cos(R[2]+w*DT)*v*DT*6,ny=R[1]+Math.sin(R[2]+w*DT)*v*DT*6;if(!free(nx,ny,0.3)){v=0;if(safety<=0)pop('Safety stop: too close!');safety=1;planT=99}}
vNow=v;if(v>0.05)pl.act=1;
R[2]+=w*DT;R[0]+=Math.cos(R[2])*v*DT;R[1]+=Math.sin(R[2])*v*DT;
const dd=v*DT*1.02,dh=w*DT*1.03+0.006*v*DT;O[2]+=dh;O[0]+=Math.cos(O[2])*dd;O[1]+=Math.sin(O[2])*dd;
for(const p of PS){p[2]+=w*DT+0.02*gauss()*Math.abs(w*DT)+0.002*gauss();const d=v*DT*(1+0.1*gauss());p[0]+=Math.cos(p[2])*d;p[1]+=Math.sin(p[2])*d}
if(n%(phase==='wake'?12:3)===0)pfUpdate();if(n%3===0)mapUpdate();
if(n%6===0){trail.push([R[0],R[1]]);otrail.push([O[0],O[1]]);if(trail.length>400){trail.shift();otrail.shift()}}
if(conf&&!wasConf&&phase!=='wake'){say('Found myself again. Re-plan from here and carry on.');chap=manual?chap:4;plan()}
if(!conf&&wasConf&&phase!=='wake'){say('The laser no longer matches the guesses: Robi is lost. Stop, spread the guesses again, look around.');pop('Lost!');if(!manual)chap=4}
wasConf=conf;
if(goal&&conf){planT+=DT;checkT+=DT;if(checkT>0.4){checkT=0;inf=inflate(mapOcc(),1,3);let bad=false;for(let i=pi;i<(path?path.length:0);i+=2){const c2=cellOf(path[i]);if(inf.block[c2[1]*GW+c2[0]]){bad=true;break}}if(bad||!path){plan();if(T-lastPop>4){pop(phase==='go2'&&BOXES.length?'Laser sees a box: re-plan!':'New wall seen: re-plan');lastPop=T}planT=0}}if(planT>3){plan(true);planT=0}}
story()}
function arrived(){if(phase==='go1'){phase='arrive';chap=5;tm=0;tea=false;cupAt=goal.slice();goal=null;path=null;say('Tea delivered to Grandma! One full trip: wake up, find myself, draw the map, plan, drive.')}
else if(phase==='go2'){phase='home';chap=7;tm=0;goal=null;path=null;say('Home. Every step used one loop: sense, estimate, map, plan, act. Click the map to give Robi your own goal.')}
else if(phase==='manual'){goal=null;path=null;say('Arrived! Click another goal, right-click to drop a box, or press Kidnap Robi.')}}
function story(){if(manual)return;
if(phase==='wake'&&conf&&tm>3.5){phase='found';chap=1;tm=0;say('Found myself! The guesses agree with the laser. From now on Robi draws the map as it goes (white = wall, blue = floor seen).')}
if(phase==='found'&&tm>2.5){phase='go1';chap=2;setGoal(GRANDMA.slice(),'Mission: tea to Grandma. Robi plans a route on the map drawn so far; dark unknown areas are assumed free until the laser says otherwise.')}
if(phase==='go1'&&!kidnapDone&&R[0]>7.3){kidnapDone=true;chap=3;R=[3.0,2.4,0.3];pop('Meow!');say('The cat pushes Robi into the living room! The wheels did not turn, so the wheel count (grey ghost) never noticed.')}
if(phase==='arrive'&&tm>3){phase='go2';chap=6;tm=0;BOXES=[[7.5,5.85,0.9,0.9]];rebuild();setGoal(KITCHEN.slice(),'Back to the kitchen. But someone left a box in the hallway… Robi’s map does not know yet.')}
if(phase==='home'&&tm>7)reset()}
/* drawing */
function txt(s,x,y,size,col,w){g.font=(w||400)+' '+size+'px system-ui, sans-serif';g.fillStyle=col;g.textAlign='left';g.fillText(s,x,y)}
function draw(){const M=V.M,t=T;
g.fillStyle='#0B1222';g.fillRect(V.X(0),V.Y(0),HW*M,HH*M);
for(let i=0;i<GW*GH;i++){const h=MH[i],f=MF[i];if(!h&&!f)continue;const p=cc(i);g.fillStyle=(h>=2&&h*4>=f)?'#DEE5EE':'#1B2A48';g.fillRect(V.X(p[0]-RES/2),V.Y(p[1]-RES/2),RES*M+0.6,RES*M+0.6)}
g.strokeStyle='rgba(222,229,238,.13)';g.lineWidth=2;for(const f of FURN)g.strokeRect(V.X(f[0]),V.Y(f[1]),f[2]*M,f[3]*M);for(const b of BOXES){g.setLineDash([6,5]);g.strokeStyle='rgba(201,160,102,.6)';g.strokeRect(V.X(b[0]),V.Y(b[1]),b[2]*M,b[3]*M);g.setLineDash([])}
g.strokeStyle='rgba(222,229,238,.16)';g.lineWidth=4;g.beginPath();for(const w of WALLS){g.moveTo(V.X(w[0]),V.Y(w[1]));g.lineTo(V.X(w[2]),V.Y(w[3]))}g.stroke();
g.font='600 15px system-ui, sans-serif';g.textAlign='center';g.fillStyle='rgba(141,155,179,.5)';for(const r of ROOMS)g.fillText(r[0],V.X(r[1]),V.Y(r[2]));
g.lineCap='round';g.lineJoin='round';
g.strokeStyle='rgba(242,169,59,.35)';g.lineWidth=3;g.beginPath();trail.forEach((p,i)=>i?g.lineTo(V.X(p[0]),V.Y(p[1])):g.moveTo(V.X(p[0]),V.Y(p[1])));g.stroke();
if(L.drift){g.save();g.beginPath();g.rect(V.X(0),V.Y(0),HW*M,HH*M);g.clip();g.strokeStyle='rgba(141,155,179,.6)';g.setLineDash([6,6]);g.lineWidth=2.5;g.beginPath();otrail.forEach((p,i)=>i?g.lineTo(V.X(p[0]),V.Y(p[1])):g.moveTo(V.X(p[0]),V.Y(p[1])));g.stroke();g.setLineDash([]);drawRobi(V,O[0],O[1],O[2],{ghost:true,col:'#8D9BB3',r:0.32});g.font='13px system-ui, sans-serif';g.fillStyle='#8D9BB3';g.textAlign='center';g.fillText('wheel count only',V.X(O[0]),V.Y(O[1])+M*.6);g.restore()}
if(L.route&&path&&goal){g.strokeStyle='#F2A93B';g.lineWidth=4;g.setLineDash([10,8]);g.beginPath();g.moveTo(V.X(R[0]),V.Y(R[1]));for(let i=pi;i<path.length;i+=2)g.lineTo(V.X(path[i][0]),V.Y(path[i][1]));g.stroke();g.setLineDash([])}
if(goal)drawGoal(V,goal[0],goal[1],t,phase==='go1'?'Grandma':phase==='go2'?'kitchen':'your goal');
if(cupAt)drawCup(V.X(cupAt[0])+26,V.Y(cupAt[1])-18,26,t);
if(L.laser){g.lineWidth=1.2;g.strokeStyle='rgba(242,169,59,.16)';g.beginPath();const hits=[];for(let i=0;i<90;i+=2){const a=R[2]+LR[i],d=cast(R[0],R[1],a,5);const x=R[0]+Math.cos(a)*d,y=R[1]+Math.sin(a)*d;g.moveTo(V.X(R[0]),V.Y(R[1]));g.lineTo(V.X(x),V.Y(y));if(d<5)hits.push([x,y])}g.stroke();g.fillStyle='#F2A93B';for(const h of hits)g.fillRect(V.X(h[0])-2.5,V.Y(h[1])-2.5,5,5)}
if(L.guesses){g.fillStyle='rgba(92,200,245,.8)';for(const p of PS)g.fillRect(V.X(p[0])-2,V.Y(p[1])-2,4,4)}
drawRobi(V,R[0],R[1],R[2],{tea:tea,t:t,r:0.32});if(conf&&L.guesses)drawRobi(V,est[0],est[1],est[2],{ring:true,col:'#5CC8F5',r:0.46});
if(toastT>0){bubble(V.X(R[0]),V.Y(R[1])-30,toast,17,Math.min(1,toastT*2))}
/* side panel */
txt('ROBI’S LOOP · LIVE',PX,26,18,'#F2A93B',600);
const explored=(()=>{let k2=0;for(let i=0;i<GW*GH;i++)if(MH[i]||MF[i])k2++;return Math.round(k2/(GW*GH)*100)})();
const plen=path?(()=>{let s=0;for(let i=pi+1;i<path.length;i++)s+=Math.hypot(path[i][0]-path[i-1][0],path[i][1]-path[i-1][1]);return s})():0;
const rows=[['SENSE','laser: 90 distances, 10× a second','sense','#EEF1F5'],['ESTIMATE',conf?'500 guesses agree (±'+spread.toFixed(2)+' m)':'guesses disagree: searching…','est','#5CC8F5'],
['MAP',conf?'drawing · '+explored+'% of the house seen':'paused: not sure where I am','map','#5CC8F5'],['PLAN',path&&goal?'A* route '+plen.toFixed(1)+' m · re-planned '+replans+'×':'no goal right now','plan','#F2A93B'],
['ACT',safety>0?'SAFETY STOP':vNow>0.05?'driving '+vNow.toFixed(1)+' m/s':(!conf?'turning to look around':'waiting'),'act','#F2A93B']];
rows.forEach((r,i)=>{const y=44+i*60,a=pl[r[2]];g.fillStyle='#15203A';rr(PX,y,460,50,10);g.fillStyle=r[3];g.globalAlpha=0.25+0.75*a;rr(PX,y,8,50,4);g.globalAlpha=1;
txt(r[0],PX+22,y+22,15,r[3],700);txt(r[1],PX+22,y+42,16,r[2]==='act'&&safety>0?'#EE785A':'#B6C2D4');});
g.fillStyle='#15203A';rr(PX,356,460,196,12);g.fillStyle='#F2A93B';rr(PX,356,6,196,3);g.font='500 21px system-ui, sans-serif';g.fillStyle='#EEF1F5';g.textAlign='left';wrap(cap,PX+22,388,420,29);
txt('Click the map: new goal · Right-click: add or remove a box',PX,574,14,'#8D9BB3');
/* chapter strip */
const cw=1664/CH.length;CH.forEach((s,i)=>{const x=i*cw+4,y=684;const cur=!manual&&i===chap,past=!manual&&i<chap;g.fillStyle=cur?'#F2A93B':past?'#1B2846':'#111A2E';rr(x,y,cw-8,52,26);
g.font='600 17px system-ui, sans-serif';g.textAlign='center';g.fillStyle=cur?'#10192B':past?'#EEF1F5':'#66758F';g.fillText((i+1)+' · '+s,x+(cw-8)/2,y+32)});
if(manual){g.fillStyle='rgba(10,17,32,.75)';g.fillRect(0,680,1664,60);g.font='600 19px system-ui, sans-serif';g.textAlign='center';g.fillStyle='#F2A93B';g.fillText('Free play: your goals. Press “Restart story” to watch Robi’s night again.',832,716)}}
reset();
if(window.REC){const out=[];const total=REC.start+REC.count;for(let f=0;f<total;f++){if(f>0)step();if(f>=REC.start){g.setTransform(1,0,0,1,0,0);g.fillStyle='#0D1524';g.fillRect(0,0,c.width,c.height);g.setTransform(k,0,0,k,ox,oy);draw();if(REC.header)REC.header(g,T);out.push(c.toDataURL('image/jpeg',0.88))}}document.getElementById('out').textContent=out.join('\n');}
else{
const bs={};const mk=(id,text,css,fn)=>{bs[id]=btn(text,css,fn)};
const tog=id=>b=>{L[id]=!L[id];b.style.borderColor=L[id]?'#F2A93B':'#33415F';b.style.opacity=L[id]?1:.55};
[['laser','Laser'],['guesses','Guesses'],['drift','Wheel count'],['route','Route']].forEach(([id,tx],i)=>{mk(id,tx,'top:596px;left:'+(PX+i*116)+'px;width:110px;font-size:14px;padding:7px 4px;border-color:#F2A93B',tog(id))});
mk('pause','❚❚ Pause','top:636px;left:'+PX+'px;width:108px',b=>{paused=!paused;b.textContent=paused?'▶ Play':'❚❚ Pause'});
mk('kid','Kidnap Robi','top:636px;left:'+(PX+116)+'px;width:140px',()=>{let p;for(let q=0;q<50;q++){p=randFree(0.4);if(Math.hypot(p[0]-R[0],p[1]-R[1])>4)break}R=[p[0],p[1],rnd()*6.283];pop('Kidnapped!')});
mk('rs','↺ Restart story','top:636px;left:'+(PX+264)+'px;width:196px;background:#F2A93B;color:#10192B;border:0',()=>{reset();paused=false;bs.pause.textContent='❚❚ Pause'});
c.addEventListener('pointerdown',e=>{const[x,y]=ptr(e),mx=V.mx(x),my=V.my(y);if(mx<0||my<0||mx>HW||my>HH)return;
if(e.button===2||e.shiftKey){const i=BOXES.findIndex(b=>mx>b[0]&&mx<b[0]+b[2]&&my>b[1]&&my<b[1]+b[3]);if(i>=0)BOXES.splice(i,1);else{if(Math.hypot(mx-R[0],my-R[1])<1)return;BOXES.push([mx-0.45,my-0.45,0.9,0.9])}rebuild();pop(i>=0?'Box removed':'A box appeared!')}
else{if(!free(mx,my,0.3))return;manual=true;phase='manual';tea=false;setGoal([mx,my],'Your goal! Robi plans a route on its map so far, then drives. Watch all five steps light up.')}});
let acc=0,lastT=null;function loop(ts){if(lastT===null)lastT=ts;const rd=Math.min(0.1,(ts-lastT)/1000);lastT=ts;if(!paused){acc+=rd;let s=0;while(acc>=DT&&s<4){step();acc-=DT;s++}if(s===4)acc=0}
g.setTransform(1,0,0,1,0,0);g.fillStyle='#0D1524';g.fillRect(0,0,c.width,c.height);g.setTransform(k,0,0,k,ox,oy);draw();requestAnimationFrame(loop)}requestAnimationFrame(loop);}
