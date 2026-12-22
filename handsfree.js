;(() => {
 const native = window.dispatch, hud=document.createElement("div");
 hud.style.cssText="position:fixed;top:6px;left:50%;transform:translateX(-50%);z-index:99999;pointer-events:none;background:#133e34;color:white;padding:7px 14px;border-radius:18px;font:600 15px system-ui;white-space:nowrap";
 document.body.append(hud);
 const style=document.createElement('style');
 style.textContent='button.hv{outline:5px solid #ff851b!important;outline-offset:2px}#ghelp{display:none!important}';
 document.head.append(style);
 let target=null,start=0,last=0,lock=null,dir=0,scrollSince=0,clicked=0,anchor=null;
 hud.id='gesture-feedback';
 hud.setAttribute('role','status');
 hud.style.maxWidth='min(94vw,620px)';
 hud.style.whiteSpace='normal';
 hud.style.textAlign='center';
 let noticeUntil=0, shownView='', lastReject=-5000;
 function help(){
   if(S.paused)return 'Paused · Open palm for 1 second to resume';
   if(S.prompt&&!S.prompt.practice)return S.view==='finish'?'👍 Like · 👎 Dislike':'👍 Yes · 👎 No';
   if(document.querySelector('#md.show'))return 'Point at a button and pinch to select';
   switch(S.view){
     case 'tutorial':return 'Practice · Point with one finger, draw one loop, then stop';
     case 'ingredients':return 'Circle to rescan · Point and hold to check or undo';
     case 'browse':return 'Swipe left or right to change category';
     case 'details':return 'Swipe left or right to change recipe';
     case 'cook':return 'Swipe ← previous · → next · Circle to repeat'+(musicThumbsAvailable()?' · 👍 Play · 👎 Pause':'');
     default:return '☝ Point and hold still · or pinch to select';
   }
 }
 function hint(){
   if(S.paused||shownView!==S.view)noticeUntil=0;
   shownView=S.view;
   if(performance.now()>=noticeUntil && hud.textContent!==help())hud.textContent=help();
 }
 function notice(message){
   shownView=S.view;
   noticeUntil=performance.now()+1850;
   hud.textContent=message;
 }
 function rejection(reason){
   const hints=[
    ['left the pointer','Keep only your index finger extended until you stop'],
    ['too slow','Draw one loop a little faster, then stop'],
    ['too fast','Slow down and pause after one loop'],
    ['too big','Make a smaller loop inside the camera view'],
    ['too small','Try a wider loop'],
    ['more than one','Draw just one loop, then stop'],
    ['not round','Try a rounder loop'],
    ['wobbly','Trace one smooth loop without reversing direction']
   ];
   return hints.find(([part])=>reason.includes(part))?.[1]||'Return to the starting point and pause briefly';
 }
 hint();
 setInterval(()=>{if(!last||S.paused)hint()},350);
 const clear=()=>{target=null;dir=0;anchor=null;S.hover?.classList.remove('hv');S.hover=null;ring(0);hint()};
 const active=b=>b?.isConnected&&!b.disabled&&b.getClientRects().length;
 function safe(b){
   return !S.prompt&&!b.matches('[data-risky]')&&!b.closest('#md')&&(
    b.matches('#btGuest,.check-actions button,.why-btn,.scroll-controls button')||
    /^(go\('(dashboard|checkRecipes|details|browse|ingredients|cook|tutorial|mine|history)'|stp\(|repeat\()/.test(b.getAttribute('onclick')||'')||
    /^(skip tutorial|continue|back|check ingredients|start ingredient check|start cooking|next →|explain|zoom center|use auto hand zoom)$/i.test(b.innerText.trim()));
 }
 function choose(b,now){
   if(!active(b)||S.paused||document.hidden||lock||now-clicked<650)return;
   lock=anchor||[0,0];clicked=now;S.hover=b;
   try{native({gesture:"select"})}finally{clear();hud.textContent="✓ Selected · move to your next choice"}
 }
 window.dispatch=function(m){
   const now=performance.now(),p=m.pointer;
   if(m.circleHint){
     if(!document.hidden&&!S.paused&&S.view===m.hintView&&allowed('circle')&&
        !document.querySelector('#md.show')&&now-lastReject>2300&&!target){
       lastReject=now;
       notice('Circle · '+rejection(String(m.circleHint)));
     }
     return;
   }
   if(m.gesture==="select"){
     if(!lock && now-last<450 && active(target))choose(target,now);
     return;
   }
   if(!p){
     const accepted=m.gesture&&allowed(m.gesture)&&!S.paused;
     const previous=S.view;
     const result=native(m);
     if(m.status?.startsWith("hand_lost")||S.paused||m.status==="gestures_resumed"||m.gesture)clear();
     if(accepted&&m.gesture==='circle'){
       notice(previous==='cook'?'Circle ✓ Repeating step':previous==='ingredients'?'Circle ✓ Scanning again':'Circle ✓ Recognized');
     }else if(accepted&&/^(swipe_|thumbs_)/.test(m.gesture)){
       notice('✓ '+m.gesture.replace('_',' ')+' · '+help());
     }
     return result;
   }
   if(p.ended||S.paused||document.hidden){clear();last=0;return}
   const x=Math.max(2,Math.min(innerWidth-2,p.x*innerWidth)),y=Math.max(2,Math.min(innerHeight-2,p.y*innerHeight));
   if(now-last>450){clear();lock=null}
   last=now;
   native({pointer:{...p,x:x/innerWidth,y:y/innerHeight}});
   if(lock){
     if(!p.hold&&now-clicked>650&&Math.hypot(x-lock[0],y-lock[1])>45)lock=null;
     else {clear();hud.textContent="✓ Move your finger to re-arm";return}
   }
   let b=S.hover;
   if(p.hold&&active(target))b=target;
   if(!b&&!S.prompt)for(const [dx,dy] of [[0,12],[0,-12],[12,0],[-12,0]]){
     const near=document.elementFromPoint(x+dx,y+dy)?.closest("button");
     if(near&&safe(near)){b=near;break}
   }
   if(!active(b))b=null;
   if(b!==S.hover){S.hover?.classList.remove('hv');S.hover=b;b?.classList.add('hv')}
   if(b!==target||!anchor||(!p.hold&&Math.hypot(x-anchor[0],y-anchor[1])>55)){
     start=now;target=b;anchor=[x,y];
   }
   if(b){
     dir=0;
     if(now<noticeUntil&&!p.hold){start=now;return}
     if(p.hold||!safe(b)){
       start=now;hud.textContent="Pinch and hold · "+(b.hasAttribute('data-risky')?"1.2":"0.6")+" s";return;
     }
     const progress=Math.min(1,(now-start)/1150);
     ring(progress);hud.textContent="Hold still · "+Math.round(progress*100)+"%";
     if(progress>=1)choose(b,now);
     return;
   }
   const d=p.hold||S.prompt||document.querySelector('#md.show')?0:p.y<.18?-1:p.y>.82?1:0;
   if(d!==dir){dir=d;scrollSince=now}
   if(!d)return hint();
   hud.textContent=d>0?"↓ Hold to scroll down":"↑ Hold to scroll up";
   if(now-scrollSince>550)window.scrollBy({top:d*25,behavior:'instant'});
 };
 setInterval(()=>{if(last&&performance.now()-last>450){last=0;clear()}},150);
 document.addEventListener("visibilitychange",clear);
})();
