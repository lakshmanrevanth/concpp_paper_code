/* ---- shared by every "Robi" embed. Define W and H (design px) before this include. ---- */
const c=document.querySelector('canvas'),g=c.getContext('2d');let k=1,ox=0,oy=0;
function fit(){const r=devicePixelRatio||1;c.width=innerWidth*r;c.height=innerHeight*r;k=Math.min(c.width/W,c.height/H);ox=(c.width-W*k)/2;oy=(c.height-H*k)/2}
if(!window.NOFIT){addEventListener('resize',fit);fit();}
function run(draw){let t0=null,last=null;function loop(t){if(t0===null){t0=t;last=t}const dt=Math.min(0.05,(t-last)/1000);last=t;g.setTransform(1,0,0,1,0,0);g.fillStyle='#0A1120';g.fillRect(0,0,c.width,c.height);g.setTransform(k,0,0,k,ox,oy);draw((t-t0)/1000,dt);requestAnimationFrame(loop)}requestAnimationFrame(loop)}
function ptr(e){const r=c.getBoundingClientRect();return[((e.clientX-r.left)*c.width/r.width-ox)/k,((e.clientY-r.top)*c.height/r.height-oy)/k]}
let SEED=11;function rnd(){SEED=(SEED*16807)%2147483647;return SEED/2147483647}
function gauss(){let u=0;for(let i=0;i<6;i++)u+=rnd();return (u-3)/Math.SQRT1_2}
function ang(a){return Math.atan2(Math.sin(a),Math.cos(a))}

/* Robi's house, in metres. x right, y down. */
const HW=16,HH=9,RES=0.25,GW=64,GH=36;
const WALLS=[[0,0,16,0],[16,0,16,9],[16,9,0,9],[0,9,0,0],[6,0,6,1.4],[6,3,6,6],[6,7.6,6,9],[0,4.6,2,4.6],[3.6,4.6,6,4.6],[10.5,0,10.5,5],[10.5,6.6,10.5,9]];
const FURN=[[0.3,7.8,3,0.9,'counter'],[3.4,6,1.4,1,'table'],[0.4,0.4,3,0.9,'sofa'],[4.2,2,1,1,'chair'],[13,0.4,2.6,3,'bed'],[15.1,6,0.6,2.6,'wardrobe'],[7.9,7.7,0.7,0.7,'plant']];
const ROOMS=[['LIVING ROOM',3,3.4],['KITCHEN',3,5.3],['HALLWAY',8.25,4.3],['GRANDMA’S ROOM',12.9,8.45]];
const KITCHEN=[1.5,6.4],GRANDMA=[12.2,2.3];
let BOXES=[],S=[],OCC=null;
function segd(px,py,s){const ex=s[2]-s[0],ey=s[3]-s[1],L=ex*ex+ey*ey;let u=L?((px-s[0])*ex+(py-s[1])*ey)/L:0;u=Math.max(0,Math.min(1,u));return Math.hypot(s[0]+u*ex-px,s[1]+u*ey-py)}
function rects(){return FURN.concat(BOXES)}
function free(px,py,r){if(px<r||py<r||px>HW-r||py>HH-r)return false;for(const w of WALLS)if(segd(px,py,w)<r)return false;for(const f of rects())if(px>f[0]-r&&px<f[0]+f[2]+r&&py>f[1]-r&&py<f[1]+f[3]+r)return false;return true}
function rebuild(){S=WALLS.map(w=>w.slice());for(const f of rects()){const[x,y,w,h]=f;S.push([x,y,x+w,y],[x+w,y,x+w,y+h],[x+w,y+h,x,y+h],[x,y+h,x,y])}
OCC=new Uint8Array(GW*GH);for(let j=0;j<GH;j++)for(let i=0;i<GW;i++)OCC[j*GW+i]=free((i+.5)*RES,(j+.5)*RES,0.2)?0:1}
rebuild();
function cast(px,py,a,m){const dx=Math.cos(a),dy=Math.sin(a);let best=m;for(const s of S){const ex=s[2]-s[0],ey=s[3]-s[1];const den=dx*ey-dy*ex;if(Math.abs(den)<1e-9)continue;const t=((s[0]-px)*ey-(s[1]-py)*ex)/den,u=((s[0]-px)*dy-(s[1]-py)*dx)/den;if(t>0&&u>=0&&u<=1&&t<best)best=t}return best}
function randFree(r){for(let n=0;n<500;n++){const x=rnd()*HW,y=rnd()*HH;if(free(x,y,r))return[x,y]}return KITCHEN.slice()}

/* grid planning */
function cellOf(p){return[Math.max(0,Math.min(GW-1,Math.floor(p[0]/RES))),Math.max(0,Math.min(GH-1,Math.floor(p[1]/RES)))]}
function cc(i){return[(i%GW+.5)*RES,(((i/GW)|0)+.5)*RES]}
function hpush(Q,e){Q.push(e);let i=Q.length-1;while(i>0){const p=(i-1)>>1;if(Q[p][0]<=Q[i][0])break;const t=Q[p];Q[p]=Q[i];Q[i]=t;i=p}}
function hpop(Q){const top=Q[0],last=Q.pop();if(Q.length){Q[0]=last;let i=0;for(;;){const l=2*i+1,r=l+1;let m=i;if(l<Q.length&&Q[l][0]<Q[m][0])m=l;if(r<Q.length&&Q[r][0]<Q[m][0])m=r;if(m===i)break;const t=Q[m];Q[m]=Q[i];Q[i]=t;i=m}}return top}
function inflate(occ,r1,r2){const N=GW*GH,d=new Int16Array(N).fill(99),q=[];for(let i=0;i<N;i++)if(occ[i]){d[i]=0;q.push(i)}
for(let h=0;h<q.length;h++){const i=q[h],x=i%GW,y=(i/GW)|0;for(let dy=-1;dy<=1;dy++)for(let dx=-1;dx<=1;dx++){const nx=x+dx,ny=y+dy;if(nx<0||ny<0||nx>=GW||ny>=GH)continue;const j=ny*GW+nx;if(d[j]>d[i]+1){d[j]=d[i]+1;q.push(j)}}}
const block=new Uint8Array(N),pen=new Float32Array(N);for(let i=0;i<N;i++){if(d[i]<=r1)block[i]=1;else if(d[i]<=r2)pen[i]=(r2-d[i]+1)*0.8}return{block,pen,d}}
function nearestOpen(block,cell){const s=cell[1]*GW+cell[0];if(!block[s])return cell;const seen=new Uint8Array(GW*GH),q=[s];seen[s]=1;for(let h=0;h<q.length;h++){const i=q[h];if(!block[i])return[i%GW,(i/GW)|0];const x=i%GW,y=(i/GW)|0;for(const[dx,dy]of[[1,0],[-1,0],[0,1],[0,-1]]){const nx=x+dx,ny=y+dy;if(nx<0||ny<0||nx>=GW||ny>=GH)continue;const j=ny*GW+nx;if(!seen[j]){seen[j]=1;q.push(j)}}}return cell}
function astar(block,pen,s,gl){const N=GW*GH,gs=new Float32Array(N).fill(1e9),par=new Int32Array(N).fill(-1),cl=new Uint8Array(N),seen=[];
const si=s[1]*GW+s[0],goal=gl[1]*GW+gl[0];const hh=i=>{const dx=Math.abs(i%GW-gl[0]),dy=Math.abs(((i/GW)|0)-gl[1]);return Math.max(dx,dy)+0.414*Math.min(dx,dy)};
gs[si]=0;const Q=[[hh(si),si]];
while(Q.length){const i=hpop(Q)[1];if(cl[i])continue;cl[i]=1;seen.push(i);if(i===goal)break;const x=i%GW,y=(i/GW)|0;
for(let dy=-1;dy<=1;dy++)for(let dx=-1;dx<=1;dx++){if(!dx&&!dy)continue;const nx=x+dx,ny=y+dy;if(nx<0||ny<0||nx>=GW||ny>=GH)continue;const j=ny*GW+nx;if(block[j]||cl[j])continue;if(dx&&dy&&(block[y*GW+nx]||block[ny*GW+x]))continue;
const ng=gs[i]+(dx&&dy?1.414:1)+(pen?pen[j]:0);if(ng<gs[j]){gs[j]=ng;par[j]=i;hpush(Q,[ng+hh(j),j])}}}
if(!cl[goal])return{path:null,seen,cost:0};const p=[];for(let i=goal;i!==-1;i=par[i])p.push(i);p.reverse();return{path:p,seen,cost:gs[goal]*RES}}
function smooth(p){if(p.length<3)return p;for(let it=0;it<2;it++){const q=[p[0]];for(let i=0;i<p.length-1;i++){const a=p[i],b=p[i+1];q.push([a[0]*.75+b[0]*.25,a[1]*.75+b[1]*.25],[a[0]*.25+b[0]*.75,a[1]*.25+b[1]*.75])}q.push(p[p.length-1]);p=q}return p}
function route(pts,occ){const inf=inflate(occ||OCC,1,3);let out=[];for(let q=1;q<pts.length;q++){const a=nearestOpen(inf.block,cellOf(pts[q-1])),b=nearestOpen(inf.block,cellOf(pts[q]));const r=astar(inf.block,inf.pen,a,b);if(!r.path)continue;const seg=r.path.map(cc);out=out.concat(out.length?seg.slice(1):seg)}return smooth(out)}
/* pure pursuit: returns [v,w,index,done] */
function steer(path,idx,x,y,th,v){while(idx<path.length-1&&Math.hypot(path[idx][0]-x,path[idx][1]-y)<0.5)idx++;const tx=path[idx][0],ty=path[idx][1];const a=ang(Math.atan2(ty-y,tx-x)-th);const last=idx===path.length-1,dg=Math.hypot(tx-x,ty-y);
if(last&&dg<0.1)return[0,0,idx,true];let sp=v*Math.max(0,Math.cos(a))**2;if(last)sp=Math.min(sp,dg*1.5+0.05);return[sp,Math.max(-2.2,Math.min(2.2,3*a)),idx,false]}
function drive(path,x,y,th,v,dt){const T=[];let idx=0;for(let n=0;n<40000;n++){const s=steer(path,idx,x,y,th,v);idx=s[2];if(s[3])break;th+=s[1]*dt;x+=Math.cos(th)*s[0]*dt;y+=Math.sin(th)*s[0]*dt;T.push([x,y,th,s[0]*dt,s[1]*dt])}return T}

/* drawing */
function view(x,y,w,h){const M=Math.min(w/HW,h/HH),X0=x+(w-HW*M)/2,Y0=y+(h-HH*M)/2;return{M,X:m=>X0+m*M,Y:m=>Y0+m*M,mx:p=>(p-X0)/M,my:p=>(p-Y0)/M}}
function rr(x,y,w,h,r){g.beginPath();if(g.roundRect)g.roundRect(x,y,w,h,r);else g.rect(x,y,w,h);g.fill()}
function drawHouse(V,o){o=o||{};const M=V.M;
if(o.floor!==false){g.fillStyle='#111A2E';g.fillRect(V.X(0),V.Y(0),HW*M,HH*M)}
if(o.labels!==false){g.font='600 '+Math.max(12,Math.round(M*.2))+'px system-ui, sans-serif';g.textAlign='center';g.fillStyle='rgba(141,155,179,.6)';for(const r of ROOMS)g.fillText(r[0],V.X(r[1]),V.Y(r[2]))}
if(o.furn!==false){g.fillStyle='#25324F';for(const f of FURN)rr(V.X(f[0]),V.Y(f[1]),f[2]*M,f[3]*M,M*.08)}
if(o.flabels){g.font=Math.max(11,Math.round(M*.17))+'px system-ui, sans-serif';g.textAlign='center';g.fillStyle='rgba(182,194,212,.6)';for(const f of FURN)if(f[2]>0.9)g.fillText(f[4],V.X(f[0]+f[2]/2),V.Y(f[1]+f[3]/2)+M*.06)}
g.strokeStyle=o.wall||'#DEE5EE';g.lineWidth=M*.12;g.lineCap='square';g.beginPath();for(const w of WALLS){g.moveTo(V.X(w[0]),V.Y(w[1]));g.lineTo(V.X(w[2]),V.Y(w[3]))}g.stroke();g.lineCap='butt'}
function drawBoxes(V,alpha){const M=V.M;for(const b of BOXES){g.globalAlpha=alpha==null?1:alpha;g.fillStyle='#8A6A3A';g.fillRect(V.X(b[0]),V.Y(b[1]),b[2]*M,b[3]*M);g.strokeStyle='#C9A066';g.lineWidth=2;g.strokeRect(V.X(b[0]),V.Y(b[1]),b[2]*M,b[3]*M);g.beginPath();g.moveTo(V.X(b[0]),V.Y(b[1]));g.lineTo(V.X(b[0]+b[2]),V.Y(b[1]+b[3]));g.moveTo(V.X(b[0]+b[2]),V.Y(b[1]));g.lineTo(V.X(b[0]),V.Y(b[1]+b[3]));g.stroke();g.globalAlpha=1}}
function drawRobi(V,x,y,th,o){o=o||{};const M=V.M,R=(o.r||0.3)*M,X=V.X(x),Y=V.Y(y),col=o.col||'#F2A93B';g.save();g.translate(X,Y);g.rotate(th);g.globalAlpha=o.alpha==null?1:o.alpha;
if(o.ghost){g.setLineDash([5,4]);g.strokeStyle=col;g.lineWidth=2.5;g.beginPath();g.arc(0,0,R,0,6.283);g.stroke();g.setLineDash([]);g.beginPath();g.moveTo(R*.3,0);g.lineTo(R*1.25,0);g.stroke();g.restore();return}
if(o.ring){g.strokeStyle=col;g.lineWidth=3;g.beginPath();g.arc(0,0,R,0,6.283);g.stroke();g.beginPath();g.moveTo(0,0);g.lineTo(R*1.3,0);g.stroke();g.restore();return}
g.fillStyle=col;g.beginPath();g.arc(0,0,R,0,6.283);g.fill();g.fillStyle='#10192B';g.beginPath();g.arc(0,0,R*.4,0,6.283);g.fill();g.fillStyle=col;g.beginPath();g.arc(0,0,R*.16,0,6.283);g.fill();
g.fillStyle='#10192B';g.beginPath();g.moveTo(R*.95,0);g.lineTo(R*.58,-R*.3);g.lineTo(R*.58,R*.3);g.closePath();g.fill();g.restore();
if(o.tea)drawCup(X+R*.55,Y-R*1.75,R*.85,o.t||0)}
function drawCup(x,y,s,t){g.fillStyle='#EEF1F5';g.beginPath();g.moveTo(x-s*.5,y-s*.3);g.lineTo(x+s*.5,y-s*.3);g.lineTo(x+s*.38,y+s*.4);g.lineTo(x-s*.38,y+s*.4);g.closePath();g.fill();
g.strokeStyle='#EEF1F5';g.lineWidth=Math.max(2,s*.12);g.beginPath();g.arc(x+s*.55,y,s*.2,-1.4,1.4);g.stroke();
g.strokeStyle='rgba(238,241,245,.55)';g.lineWidth=Math.max(1.5,s*.08);for(let i=-1;i<=1;i+=2){g.beginPath();for(let q=0;q<=6;q++){const yy=y-s*.45-q*s*.12,xx=x+i*s*.18+Math.sin(q*1.1+t*4+i)*s*.08;q?g.lineTo(xx,yy):g.moveTo(xx,yy)}g.stroke()}}
function drawGoal(V,x,y,t,label){const X=V.X(x),Y=V.Y(y),M=V.M,p=(t*0.9)%1;g.strokeStyle='#EEF1F5';g.lineWidth=3;g.globalAlpha=1-p;g.beginPath();g.arc(X,Y,M*(.18+.55*p),0,6.283);g.stroke();g.globalAlpha=1;g.beginPath();g.arc(X,Y,M*.18,0,6.283);g.stroke();g.fillStyle='#EEF1F5';g.beginPath();g.arc(X,Y,M*.06,0,6.283);g.fill();
if(label){g.font='600 '+Math.max(14,Math.round(M*.24))+'px system-ui, sans-serif';g.textAlign='center';g.fillText(label,X,Y-M*.45)}}
function bubble(x,y,text,size,alpha){g.globalAlpha=alpha==null?1:alpha;g.font='600 '+size+'px system-ui, sans-serif';const w=g.measureText(text).width+size*1.1,h=size*1.8;g.fillStyle='#EEF1F5';rr(x-w/2,y-h,w,h,h/2);g.beginPath();g.moveTo(x-8,y-2);g.lineTo(x+8,y-2);g.lineTo(x-4,y+10);g.closePath();g.fill();g.fillStyle='#10192B';g.textAlign='center';g.fillText(text,x,y-h*.32);g.globalAlpha=1}
function label(text,x,y,size,col,align){g.font='600 '+size+'px system-ui, sans-serif';g.fillStyle=col||'#EEF1F5';g.textAlign=align||'left';g.fillText(text,x,y)}
function wrap(text,x,y,maxw,lh){const words=text.split(' ');let line='',yy=y;for(const w of words){const t=line?line+' '+w:w;if(g.measureText(t).width>maxw&&line){g.fillText(line,x,yy);line=w;yy+=lh}else line=t}if(line)g.fillText(line,x,yy);return yy}
/* small HTML buttons over the canvas */
function btn(text,css,fn){const b=document.createElement('button');b.textContent=text;b.style.cssText='position:absolute;font:600 15px system-ui,sans-serif;color:#EEF1F5;background:rgba(21,32,58,.92);border:1px solid #33415F;border-radius:8px;padding:7px 14px;cursor:pointer;'+css;b.onpointerdown=e=>e.stopPropagation();b.onclick=e=>{e.stopPropagation();fn(b)};document.body.appendChild(b);return b}
document.addEventListener('contextmenu',e=>e.preventDefault());
/* particle cloud stats around the best guess (ignores the few random re-seeded guesses) */
function pfStats(PS,c0){let sx=0,sy=0,cs=0,sn=0,m=0;const near=p=>Math.hypot(p[0]-c0[0],p[1]-c0[1])<1;for(const p of PS)if(near(p)){sx+=p[0];sy+=p[1];cs+=Math.cos(p[2]);sn+=Math.sin(p[2]);m++}
if(!m)return{est:[c0[0],c0[1],0],spread:9,frac:0};sx/=m;sy/=m;let v=0;for(const p of PS)if(near(p))v+=(p[0]-sx)**2+(p[1]-sy)**2;return{est:[sx,sy,Math.atan2(sn,cs)],spread:Math.sqrt(v/m),frac:m/PS.length}}
