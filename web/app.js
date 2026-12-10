const PIECE_SHAPES={
 p:`<path d="M22.5 9c-2.2 0-4 1.8-4 4 0 .9.3 1.7.8 2.4-2 1.1-3.3 3.2-3.3 5.6 0 2 .9 3.8 2.4 5-3 1.1-5.9 5.5-5.9 10.5h20c0-5-2.9-9.4-5.9-10.5 1.5-1.2 2.4-3 2.4-5 0-2.4-1.3-4.5-3.3-5.6.5-.7.8-1.5.8-2.4 0-2.2-1.8-4-4-4z"/><rect x="10" y="36.5" width="25" height="3.2" rx="1.2"/>`,
 r:`<path d="M9 39h27v-3H9v3zm3-3v-4h21v4H12zm-1-22V9h4v2h5V9h5v2h5V9h4v5l-3 2.5v13l3 2.5H11l3-2.5v-13L11 14z"/><path class="piece-detail" d="M14 16.5h17M14 29.5h17M12 32h21"/>`,
 n:`<path d="M22 10c10.5 1 16.5 8 16 29H15c0-9 10-6.5 8-21"/><path d="M24 18c.4 2.9-5.6 7.4-8 9-3 2-2.8 4.3-5 4-1-.9 1.4-3 0-3-1 0 .2 1.2-1 2-1 0-4 1-4-4 0-2 6-12 6-12s1.9-1.9 2-3.5c-.7-1-.5-2-.5-3 1-1 3 2.5 3 2.5h2s.8-2 2.5-3c1 0 1 3 1 3"/><circle class="piece-eye" cx="15" cy="15.5" r="1.1"/><path class="piece-detail" d="M9.5 25.5c-.3.8-.8 1.3-1.4 1.4M27 12.5c4.5 2.5 7 8 7.2 22.5"/>`,
 b:`<g><path d="M9 36c3.4-1 10.1.4 13.5-2 3.4 2.4 10.1 1 13.5 2 0 0 1.6.5 3 2-.7 1-1.6 1-3 .5-3.4-1-10.1.5-13.5-1-3.4 1.5-10.1 0-13.5 1-1.4.5-2.3.5-3-.5 1.4-1.5 3-2 3-2z"/><path d="M15 32c2.5 2.5 12.5 2.5 15 0 .5-1.5 0-2 0-2 0-2.5-2.5-4-2.5-4 5.5-1.5 6-11.5-5-15.5-11 4-10.5 14-5 15.5 0 0-2.5 1.5-2.5 4 0 0-.5.5 0 2z"/><circle cx="22.5" cy="8" r="2.5"/><path class="piece-detail" d="M17.5 26h10M15 30h15m-7.5-14.5v5M20 18h5"/></g>`,
 q:`<circle cx="6" cy="12" r="2.4"/><circle cx="14" cy="9" r="2.4"/><circle cx="22.5" cy="8" r="2.4"/><circle cx="31" cy="9" r="2.4"/><circle cx="39" cy="12" r="2.4"/><path d="M9 26c8.5-1.5 21-1.5 27 0l2.5-12.5L31 25l-.3-14.1-5.2 13.6-3-14.5-3 14.5-5.2-13.6L14 25 6.5 13.5 9 26z"/><path d="M9 26c0 2 1.5 2 2.5 4 1 1.5 1 1 .5 3.5-1.5 1-1.5 2.5-1.5 2.5-1.5 1.5.5 2.5.5 2.5 6.5 1 16.5 1 23 0 0 0 1.5-1 0-2.5 0 0 .5-1.5-1-2.5-.5-2.5-.5-2 .5-3.5 1-2 2.5-2 2.5-4-8.5-1.5-18.5-1.5-27 0z"/><path class="piece-detail" d="M11.5 30c3.5-1 18.5-1 22 0M12 33.5c6-1 15-1 21 0"/>`,
 k:`<path class="piece-cross" d="M22.5 11.6V6M20 8h5"/><path class="piece-lobe" d="M22.5 25s4.5-7.5 3-10.5c0 0-1-2.5-3-2.5s-3 2.5-3 2.5c-1.5 3 3 10.5 3 10.5"/><path d="M11.5 37c5.5 3.5 15.5 3.5 21 0v-7s9-4.5 6-10.5c-4-6.5-13.5-3.5-16 4V27v-3.5c-3.5-7.5-13-10.5-16-4-3 6 5 10 5 10V37z"/><path class="piece-detail piece-b-only" d="M22.5 27v-3.5c-2.2-5-7.2-8-11.2-6.8M22.5 23.5c2.2-5 7.2-8 11.2-6.8"/><path class="piece-detail" d="M11.5 30c5.5-3 15.5-3 21 0m-21 3.5c5.5-3 15.5-3 21 0m-21 3.5c5.5-3 15.5-3 21 0"/>`
};
function pieceSvg(ch){if(!ch)return '';const shape=PIECE_SHAPES[ch.toLowerCase()];if(!shape)return '';const isWhite=ch===ch.toUpperCase();return `<svg class="chess-piece ${isWhite?'piece-w':'piece-b'}" viewBox="0 0 45 45" aria-hidden="true">${shape}</svg>`}
const files='abcdefgh';let rooms=[],selectedId=null,activeFilter='All live games',socket=null,joinedRoom=null,currentUser=null,googleEnabled=false,retryTimer=null,seqSeen=0,commentarySeqs=new Set(),selectedSq=null,boardFlipped=false,pendingPromo=null,isRoomFullscreen=false,clockTimer=null;
const roomList=document.getElementById('roomList'),featured=document.getElementById('featuredRoom');
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function formatClock(seconds){if(seconds==null)return '—';const n=Math.max(0,Number(seconds));const mins=Math.floor(n/60),secs=Math.floor(n%60);if(n<10&&n>0)return `${mins}:${String(secs).padStart(2,'0')}.${Math.floor((n%1)*10)}`;return `${mins}:${String(secs).padStart(2,'0')}`}
function liveClocks(r){
 if(!r)return {white:null,black:null};
 let w=r.white_clock,b=r.black_clock;
 if(r.source==='play'&&!r.finished&&r.clock_updated_at!=null&&r._clockRecvAt!=null&&r.white_user_id&&r.black_user_id){
  const elapsed=Math.max(0,Date.now()/1000-r._clockRecvAt);
  if((r.turn||'white')==='white'&&w!=null)w=Math.max(0,Number(w)-elapsed);
  if((r.turn||'white')==='black'&&b!=null)b=Math.max(0,Number(b)-elapsed);
 }
 return {white:w,black:b};
}
function syncRoomClocks(r,data){
 if(!r||!data)return;
 if('white_clock'in data)r.white_clock=data.white_clock;
 if('black_clock'in data)r.black_clock=data.black_clock;
 if('clock_updated_at'in data)r.clock_updated_at=data.clock_updated_at;
 if('increment_seconds'in data)r.increment_seconds=data.increment_seconds;
 r._clockRecvAt=Date.now()/1000;
}
function rating(room,color){const value=room[`${color}_rating`];return value?`<small>${Number(value)}</small>`:''}
function selectedRoom(){return rooms.find(r=>r.id===selectedId)||rooms[0]||null}
function boardPieceAt(fen,sq){if(!sq||sq.length<2)return '';const col=files.indexOf(sq[0]),row=8-Number(sq[1]);if(col<0||row<0||row>7)return '';const rows=((fen||'').split(' ')[0]||'8/8/8/8/8/8/8/8').split('/');const rowStr=rows[row]||'';let c=0;for(const ch of rowStr){if(/[1-8]/.test(ch))c+=Number(ch);else{if(c===col)return ch;c++}}return ''}
function boardHtml(fen,uci,opts={}){const {flipped=false,selected=null,interactive=false,legalTargets=[]}=opts;const legalSet=new Set(legalTargets);const placement=(fen||'').split(' ')[0]||'8/8/8/8/8/8/8/8';const rows=placement.split('/');const grid=rows.map(row=>{const squares=[];for(const ch of row){if(/[1-8]/.test(ch)){for(let i=0;i<Number(ch);i++)squares.push('')}else squares.push(ch)}return squares.slice(0,8)});const from=uci?.slice(0,2),to=uci?.slice(2,4);const rIdx=flipped?[7,6,5,4,3,2,1,0]:[0,1,2,3,4,5,6,7];const cIdx=flipped?[7,6,5,4,3,2,1,0]:[0,1,2,3,4,5,6,7];return `<div class="board ${interactive?'interactive':''}" role="img" aria-label="Live chess position">${rIdx.map(r=>cIdx.map(c=>{const piece=grid[r]?.[c]||'';const sq=`${files[c]}${8-r}`,dark=(r+c)%2===1,last=sq===from||sq===to,sel=sq===selected,canDrop=legalSet.has(sq);const hint=canDrop?(piece?'<span class="move-ring"></span>':'<span class="move-dot"></span>'):'';return `<div class="square ${dark?'dark':'light'} ${last?'last':''} ${sel?'selected-sq':''} ${canDrop?'legal-target':''}" data-sq="${sq}" data-piece="${esc(piece)}">${pieceSvg(piece)}${hint}</div>`}).join('')).join('')}</div>`}
function myColorFor(r){if(!r||r.source!=='play'||!currentUser?.id)return null;if(r.white_user_id===currentUser.id)return 'white';if(r.black_user_id===currentUser.id)return 'black';return null}
function canMoveInRoom(r){return Boolean(r&&r.source==='play'&&!r.finished&&r.white_user_id&&r.black_user_id&&myColorFor(r)===(r.turn||'white'))}
function evalLabel(cp){if(cp==null)return '…';const n=Number(cp)/100;return `${n>0?'+':''}${n.toFixed(1)}`}
function renderList(query=''){
 const matches=rooms.filter(r=>`${r.white} ${r.black} ${r.event} ${r.channel}`.toLowerCase().includes(query.toLowerCase())&&(activeFilter==='All live games'||activeFilter==='Most watched'||(activeFilter==='Rapid & classical'&&['rapid','classical'].includes(r.channel))));
 roomList.innerHTML=matches.length?matches.map(r=>`<article class="room-card ${selectedId===r.id?'selected':''}" data-id="${esc(r.id)}"><div><div class="players"><span class="flag">♔</span>${esc(r.white||'White')} ${rating(r,'white')}<span class="vs">VS</span><span class="flag">♚</span>${esc(r.black||'Black')} ${rating(r,'black')}</div><div class="room-sub">${r.source==='play'?'<span class="play-pill">2P PLAY</span>':''}${esc(r.event)}<span class="dot"></span>${esc(r.speed)}</div></div><div class="card-right"><div class="watching">◉ ${r.viewer_count||0} here</div><button class="join-label" type="button">Join ↗</button></div></article>`).join(''):'<div class="empty">No live Lichess games found. The TV feed refreshes automatically.</div>';
 roomList.querySelectorAll('.room-card').forEach(card=>{card.addEventListener('click',()=>{selectedId=card.dataset.id;renderList(document.getElementById('search').value);renderFeatured()});card.querySelector('.join-label').addEventListener('click',e=>{e.stopPropagation();joinRoom(card.dataset.id)})});
 document.querySelector('.count').textContent=String(matches.length).padStart(2,'0');
}
function renderFeatured(){const r=selectedRoom();if(!r){featured.innerHTML='<div class="featured-empty"><span class="live-label">WAITING FOR LICHESS TV</span><p>Current public TV games will appear here as soon as the Lichess feed is reachable.</p></div>';return}const cp=r.eval_cp;const whiteHeight=cp==null?50:Math.max(12,Math.min(88,50+Number(cp)/12));const note=r.latest_commentary;const isPlay=r.source==='play';featured.innerHTML=`<div class="featured-top"><span class="live-label"><i></i> ${isPlay?'2-PLAYER GAME ROOM':(r.status==='live'?'LIVE FROM LICHESS':'LICHESS TV')}</span><span class="spectators">◉ ${r.viewer_count||0} in room</span></div><div class="match-title"><div class="match-player">${esc(r.white||'White')} ${rating(r,'white')} <small>vs</small> ${esc(r.black||'Black')} ${rating(r,'black')}</div><div class="match-clock">${esc(r.speed||'Chess')} · ${isPlay?(r.finished?'finished':(!r.white_user_id||!r.black_user_id?'open seat':`${r.turn||'white'} to move`)):(r.white_clock!=null?formatClock(r.white_clock)+' / '+formatClock(r.black_clock):'awaiting feed')}</div></div><div class="board-row"><div class="eval-bar"><div class="eval-white" style="height:${whiteHeight}%"></div><span class="eval-text">${evalLabel(cp)}</span></div>${boardHtml(r.fen,r.move_uci)}</div><div class="board-files">a&nbsp;&nbsp;&nbsp;&nbsp;b&nbsp;&nbsp;&nbsp;&nbsp;c&nbsp;&nbsp;&nbsp;&nbsp;d&nbsp;&nbsp;&nbsp;&nbsp;e&nbsp;&nbsp;&nbsp;&nbsp;f&nbsp;&nbsp;&nbsp;&nbsp;g&nbsp;&nbsp;&nbsp;&nbsp;h</div><div class="commentary"><div class="commentary-head"><span class="commentary-tag">${note?.source==='groq'?'✳ GROQ · VERIFIED':'♟ STOCKFISH COMMENTARY'}</span><span class="commentary-time">${esc(note?.san||r.last_move||'Waiting for next move')}</span></div><p>${note?esc(note.commentary):(isPlay?'Join the room to play or watch with live Stockfish evaluation and verified commentary.':'Join the room to start the shared Lichess stream, Stockfish analysis, and verified commentary.')}</p></div><div class="featured-bottom"><span class="move-list">${r.best_san?`Best: ${esc(r.best_san)} · Depth ${esc(r.depth??'—')}`:esc(r.pv?.join(' ')||'Stockfish waits for a position')}</span><button class="room-join" id="joinBtn">Join room ↗</button></div>`;document.getElementById('joinBtn').addEventListener('click',()=>joinRoom(r.id))}
async function loadRooms(){try{const [rr,hh]=await Promise.all([fetch('/api/rooms'),fetch('/api/health')]);if(!rr.ok)throw new Error('Could not load Lichess games');rooms=await rr.json();const health=await hh.json();const status=document.querySelector('.status');status.innerHTML=health.lichess_connected?`<i></i> Lichess ${health.engine_ready?'· Stockfish ready':'· Stockfish unavailable'}`:'<i style="background:#d79563"></i> Lichess reconnecting';if(!selectedId||!rooms.some(r=>r.id===selectedId))selectedId=rooms[0]?.id||null;renderList(document.getElementById('search').value);renderFeatured();const requested=new URLSearchParams(location.search).get('room');if(requested&&rooms.some(r=>r.id===requested)&&!joinedRoom)joinRoom(requested);if(health.lichess_error)toast(health.lichess_error);if(!health.engine_ready)toast(health.engine_error||'Stockfish is unavailable.')}catch(err){document.querySelector('.status').innerHTML='<i style="background:#d79563"></i> Backend unavailable';toast(err.message||'Start the backend to load live games.')}}
function addCommentary(item){if(!item||item.seq&&commentarySeqs.has(item.seq))return;if(item.seq)commentarySeqs.add(item.seq);const box=document.getElementById('commentaryFeed');if(!box)return;const row=document.createElement('article');row.className='live-comment';row.innerHTML=`<div class="live-comment-top"><span class="commentary-tag">${item.source==='groq'&&item.verified?'GROQ · VERIFIED':'STOCKFISH NOTE'}</span><span>${esc(item.san||'')}</span></div><p>${esc(item.commentary||'')}</p><div class="claim-count">${item.source==='groq'?`${Number(item.verified_claims||0)} claims checked`:esc(item.verification_note||'Engine facts')}</div>`;box.prepend(row);while(box.children.length>24)box.lastElementChild.remove()}
function updatePlayBar(r){
 const bar=document.getElementById('playBar');
 if(!bar)return;
 if(!r||r.source!=='play'){bar.hidden=true;bar.innerHTML='';return}
 bar.hidden=false;
 const myColor=myColorFor(r);
 const openSeat=!r.white_user_id?'white':(!r.black_user_id?'black':null);
 const turn=r.turn||'white';
 let statusText='';
 if(r.finished)statusText=r.status_message||'Game finished';
 else if(openSeat)statusText=`Waiting for ${openSeat} player…`;
 else if(myColor)statusText=myColor===turn?`Your turn (${turn})`:`Opponent's turn (${turn})`;
 else statusText=`${turn[0].toUpperCase()+turn.slice(1)} to move`;
 bar.innerHTML=`<span class="play-status ${myColor===turn&&!openSeat&&!r.finished?'your-turn':''}">${esc(statusText)}</span><div class="play-bar-actions">${!r.finished&&!myColor&&openSeat?`<button type="button" class="play-action primary" id="joinSeatBtn">Join as ${openSeat}</button>`:''}${!r.finished&&myColor&&!openSeat?`<button type="button" class="play-action danger" id="resignBtn">Resign</button>`:''}<button type="button" class="play-action" id="flipBoardBtn">⇅ Flip</button><button type="button" class="play-action" id="copyInviteBtn">Copy link</button></div>`;
 bar.querySelector('#copyInviteBtn')?.addEventListener('click',()=>copyRoomLink(r.id));
 bar.querySelector('#flipBoardBtn')?.addEventListener('click',()=>{boardFlipped=!boardFlipped;updateRoomView()});
 bar.querySelector('#joinSeatBtn')?.addEventListener('click',()=>joinPlaySeat(r.id));
 bar.querySelector('#resignBtn')?.addEventListener('click',()=>resignPlayGame(r.id));
}
function renderPromoOverlay(){
 const existing=document.getElementById('promoPicker');
 existing?.remove();
 if(!pendingPromo)return;
 const board=document.getElementById('roomBoard');
 if(!board)return;
 const picker=document.createElement('div');
 picker.id='promoPicker';
 picker.className='promo-picker';
 const isWhite=pendingPromo.to[1]==='8';
 const opts=isWhite?['Q','R','B','N']:['q','r','b','n'];
 picker.innerHTML=`<span>Promote pawn</span><div class="promo-choices">${opts.map(p=>`<button type="button" data-p="${p.toLowerCase()}">${pieceSvg(p)}</button>`).join('')}<button type="button" class="promo-cancel" data-p="">×</button></div>`;
 board.append(picker);
 picker.querySelectorAll('button').forEach(btn=>btn.addEventListener('click',e=>{
  e.stopPropagation();
  const p=btn.dataset.p;
  if(p&&socket&&socket.readyState===WebSocket.OPEN){
   socket.send(JSON.stringify({type:'move',uci:`${pendingPromo.from}${pendingPromo.to}${p}`}));
  }
  pendingPromo=null;
  selectedSq=null;
  updateRoomView();
 }));
}
function renderPlayerClocks(r){
 const topEl=document.getElementById('topPlayerBar'),botEl=document.getElementById('bottomPlayerBar');
 if(!topEl||!botEl||!r)return;
 const {white:wc,black:bc}=liveClocks(r);
 const topColor=boardFlipped?'white':'black';
 const botColor=boardFlipped?'black':'white';
 const running=r.source==='play'?!r.finished&&r.clock_updated_at!=null&&r.white_user_id&&r.black_user_id:r.status==='live';
 const turn=r.turn||'white';
 const slot=(el,color,sec)=>{
  const active=running&&turn===color;
  const low=sec!=null&&sec<30;
  const name=color==='white'?(r.white||'White'):(r.black||'Black');
  const tc=r.time_control?`<span class="clock-tc">${esc(r.time_control)}</span>`:'';
  el.innerHTML=`<span class="player-tag"><span class="color-dot ${color}"></span><strong>${esc(name)}</strong>${tc}</span><span class="player-clock ${active?'active':''} ${low?'low':''}">${formatClock(sec)}</span>`;
 };
 slot(topEl,topColor,topColor==='white'?wc:bc);
 slot(botEl,botColor,botColor==='white'?wc:bc);
}
function updateRoomView(){const r=selectedRoom();if(!r)return;const board=document.getElementById('roomBoard');const interactive=canMoveInRoom(r);const legalTargets=(interactive&&selectedSq&&r.legal_moves)?(r.legal_moves[selectedSq]||[]):[];if(board){board.innerHTML=boardHtml(r.fen,r.move_uci,{flipped:boardFlipped,selected:interactive?selectedSq:null,interactive,legalTargets});renderPromoOverlay()}renderPlayerClocks(r);const cp=r.eval_cp;const evTop=document.getElementById('roomEvalTop'),evBot=document.getElementById('roomEvalBot'),evalBar=document.getElementById('roomEvalBar'),bar=document.getElementById('roomEvalFill');if(evalBar)evalBar.classList.toggle('flipped',boardFlipped);if(evTop)evTop.textContent=boardFlipped?evalLabel(cp):evalLabel(cp==null?null:-cp);if(evBot)evBot.textContent=boardFlipped?evalLabel(cp==null?null:-cp):evalLabel(cp);if(bar)bar.style.height=`${cp==null?50:Math.max(8,Math.min(92,50+Number(cp)/12))}%`;const mv=document.getElementById('roomLastMove');if(mv){if(r.source==='play'){mv.textContent=r.finished?(r.status_message||'Game finished.'):(r.last_move?`Last move · ${r.last_move}`:(!r.white_user_id||!r.black_user_id?'Share the room link so a second player can join.':'Click a piece to see legal squares and move.'))}else{mv.textContent=r.last_move?`Last move · ${r.last_move}`:'Waiting for first move…'}}const depth=document.getElementById('roomDepth');if(depth)depth.textContent=r.best_san?`Stockfish depth ${r.depth||'—'} · Best ${r.best_san} · PV ${(r.pv||[]).join(' ')}`:(r.source==='play'?'Stockfish analyzes every move as you play.':'Stockfish is evaluating the live position…');const clocks=document.getElementById('roomClocks');if(clocks){const {white:wc,black:bc}=liveClocks(r);clocks.textContent=r.source==='play'?(r.finished?'Game finished':(!r.white_user_id||!r.black_user_id?`${r.time_control||'Play'} · Waiting for opponent`:`${r.time_control||'Play'} · ${r.turn||'white'} to move`)):(wc!=null?`${formatClock(wc)} · ${formatClock(bc)}`:'Lichess TV')}const m=document.getElementById('roomTitle');if(m)m.textContent=`${r.white||'White'} vs ${r.black||'Black'}`;updatePlayBar(r)}
function showRoom(room){document.getElementById('roomModal')?.remove();document.body.classList.add('modal-open');const wrap=document.createElement('div');wrap.id='roomModal';wrap.className='room-modal'+(isRoomFullscreen?' fullscreen':'');const isPlay=room.source==='play';const chatControls=currentUser?`<form class="chat-form" id="chatForm"><input id="chatInput" maxlength="400" placeholder="Message as ${esc(currentUser.username)}…" autocomplete="off" aria-label="Chat message"/><button id="sendChat" type="submit" disabled>Send ↗</button></form>`:`<div class="chat-auth-prompt"><span>Sign in to chat in this room</span><button type="button" class="chat-signin-btn" id="chatSignInBtn">Sign in</button></div>`;const shareMeta=isPlay?`<button type="button" class="copy-link-inline" id="headerCopyLink">Copy invite link ↗</button><span id="roomClocks">Waiting</span>`:`<a id="lichessLink" target="_blank" rel="noreferrer">Open game on Lichess ↗</a><span id="roomClocks">Lichess TV</span>`;wrap.innerHTML=`<section class="room-dialog" role="dialog" aria-modal="true" aria-labelledby="roomTitle"><header class="room-dialog-head"><div><span class="eyebrow small-eyebrow">${isPlay?'LIVE 2-PLAYER GAME ROOM':'LIVE LICHESS WATCH ROOM'} <span id="roomDelay">${isPlay?'':'· STREAM CONNECTING'}</span></span><h2 id="roomTitle">${esc(room.white)} vs ${esc(room.black)}</h2><span class="room-share">${shareMeta}</span></div><div class="room-head-actions"><button type="button" class="fullscreen-room" id="fullscreenBtn" aria-label="Toggle full screen">${isRoomFullscreen?'Exit full screen':'⛶ Full screen'}</button><button class="close-room" aria-label="Close room">×</button></div></header><div class="room-dialog-body"><div class="room-main"><div class="room-stage"><div class="play-bar" id="playBar" hidden></div><div class="player-clock-bar" id="topPlayerBar"></div><div class="room-board-row"><div class="eval-bar" id="roomEvalBar"><div class="eval-white" id="roomEvalFill" style="height:50%"></div><span class="eval-text eval-top" id="roomEvalTop">…</span><span class="eval-text eval-bot" id="roomEvalBot">…</span></div><div id="roomBoard" class="room-board-wrap">${boardHtml(room.fen,room.move_uci,{flipped:boardFlipped})}</div></div><div class="player-clock-bar" id="bottomPlayerBar"></div><div class="room-demo-note" id="roomLastMove">Waiting for the live position…</div></div><div class="room-analysis-panel"><div class="analysis-panel-head"><span>COMMENTARY &amp; ENGINE</span></div><div class="analysis-line" id="roomDepth">Waiting for Stockfish analysis…</div><div class="commentary-feed" id="commentaryFeed"></div></div></div><aside class="room-chat"><div class="chat-top"><span>LIVE CHAT · SHARED FOR THIS GAME</span><span class="connection-status" id="connectionStatus"><i></i> Connecting…</span></div><div class="chat-viewers" id="chatViewers">Connecting to room…</div><div class="chat-messages" id="chatMessages" aria-live="polite"></div>${chatControls}</aside></div></section>`;document.body.append(wrap);const r=selectedRoom();const lLink=document.getElementById('lichessLink');if(lLink&&r.lichess_url)lLink.href=r.lichess_url;document.getElementById('headerCopyLink')?.addEventListener('click',()=>copyRoomLink(r.id));const fsBtn=document.getElementById('fullscreenBtn');fsBtn?.addEventListener('click',()=>{isRoomFullscreen=!isRoomFullscreen;wrap.classList.toggle('fullscreen',isRoomFullscreen);fsBtn.textContent=isRoomFullscreen?'Exit full screen':'⛶ Full screen'});wrap.querySelector('.close-room').addEventListener('click',closeRoom);let roomBackdropDown=false;wrap.addEventListener('mousedown',e=>{roomBackdropDown=e.target===wrap});wrap.addEventListener('click',e=>{if(roomBackdropDown&&e.target===wrap)closeRoom();roomBackdropDown=false});wrap.querySelector('#roomBoard')?.addEventListener('click',handleBoardClick);const chatForm=wrap.querySelector('#chatForm');if(chatForm){chatForm.addEventListener('submit',sendChat);wrap.querySelector('#chatInput').addEventListener('input',e=>{wrap.querySelector('#sendChat').disabled=!e.target.value.trim()||!socket||socket.readyState!==WebSocket.OPEN});wrap.querySelector('#chatInput').addEventListener('keydown',e=>{if(e.key==='Escape')closeRoom()})}const chatSignInBtn=wrap.querySelector('#chatSignInBtn');if(chatSignInBtn){chatSignInBtn.addEventListener('click',()=>openAuthModal('login'))}clearInterval(clockTimer);clockTimer=setInterval(()=>{const cur=selectedRoom();if(cur)renderPlayerClocks(cur)},250);updateRoomView()}
function handleBoardClick(e){
 const r=selectedRoom();
 if(!canMoveInRoom(r)||!socket||socket.readyState!==WebSocket.OPEN)return;
 const sqEl=e.target.closest('.square');
 if(!sqEl)return;
 const sq=sqEl.dataset.sq,piece=sqEl.dataset.piece||'';
 const myColor=myColorFor(r);
 const isOwn=Boolean(piece&&(myColor==='white'?piece===piece.toUpperCase():piece===piece.toLowerCase()));
 if(!selectedSq){
  if(isOwn){selectedSq=sq;updateRoomView()}
  return;
 }
 if(selectedSq===sq){selectedSq=null;updateRoomView();return}
 if(isOwn){selectedSq=sq;updateRoomView();return}
 if(r.legal_moves&&!(r.legal_moves[selectedSq]||[]).includes(sq)){
  selectedSq=null;
  updateRoomView();
  return;
 }
 const fromPiece=boardPieceAt(r.fen,selectedSq);
 if((fromPiece==='P'&&sq[1]==='8')||(fromPiece==='p'&&sq[1]==='1')){
  pendingPromo={from:selectedSq,to:sq};
  renderPromoOverlay();
  return;
 }
 socket.send(JSON.stringify({type:'move',uci:`${selectedSq}${sq}`}));
 selectedSq=null;
 updateRoomView();
}
function appendMessage(name,text,time,own=false){const box=document.getElementById('chatMessages');if(!box)return;const row=document.createElement('div');row.className='chat-message'+(own?' own':'');const hue=[...String(name)].reduce((n,ch)=>(n*31+ch.charCodeAt(0))%360,0);row.innerHTML=`<div class="chat-message-avatar" style="--avatar-hue:${hue}">${esc(String(name||'G').slice(0,1).toUpperCase())}</div><div class="chat-message-content"><div class="chat-message-meta"><strong>${esc(name)}</strong><time>${time?new Date(time*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):''}</time></div><p>${esc(text)}</p></div>`;box.append(row);box.scrollTop=box.scrollHeight}
function setPresence(count,notice){const el=document.getElementById('chatViewers');if(el)el.textContent=`${count} watching · shared with everyone in this game${notice?` · ${notice}`:''}`;if(joinedRoom){const room=rooms.find(r=>r.id===joinedRoom);if(room){room.viewer_count=count;renderList(document.getElementById('search').value);renderFeatured()}}}
function applyEvent(event){if(event.type==='presence'){setPresence(event.viewer_count,`${event.name} ${event.action}`);return}if(event.type!=='game_event')return;if(event.seq&&event.seq<=seqSeen){if(event.event_type==='commentary')addCommentary(event);return}if(event.seq)seqSeen=event.seq;localStorage.setItem(`openingbell-seq-${joinedRoom}`,String(seqSeen));const r=rooms.find(x=>x.id===joinedRoom);if(!r)return;if(event.event_type==='metadata'){Object.assign(r,{white:event.white,black:event.black,white_rating:event.white_rating,black_rating:event.black_rating});if('white_user_id'in event)r.white_user_id=event.white_user_id;if('black_user_id'in event)r.black_user_id=event.black_user_id;syncRoomClocks(r,event)}else if(event.event_type==='position'){Object.assign(r,{fen:event.fen,last_move:event.last_move,move_uci:event.move_uci,status:'live'});if('legal_moves'in event)r.legal_moves=event.legal_moves;syncRoomClocks(r,event);if(event.turn)r.turn=event.turn;selectedSq=null;pendingPromo=null;document.getElementById('roomDelay').textContent=r.source==='play'?`· ${(r.turn||'white').toUpperCase()} TO MOVE`:'· LICHESS LIVE'}else if(event.event_type==='evaluation')Object.assign(r,{eval_cp:event.eval_cp,best_san:event.best_san,pv:event.pv,depth:event.depth});else if(event.event_type==='commentary'){r.latest_commentary=event;addCommentary(event)}else if(event.event_type==='status'){r.status=event.status;if(event.message)r.status_message=event.message;syncRoomClocks(r,event);if(event.status==='finished'){r.finished=true;selectedSq=null;pendingPromo=null}document.getElementById('roomDelay').textContent=`· ${String(event.message||event.status).toUpperCase()}`}updateRoomView();renderList(document.getElementById('search').value);renderFeatured()}
function connectRoom(roomId){if(!joinedRoom)return;const scheme=location.protocol==='https:'?'wss:':'ws:';const last=Number(localStorage.getItem(`openingbell-seq-${roomId}`)||0);socket=new WebSocket(`${scheme}//${location.host}/ws/rooms/${encodeURIComponent(roomId)}?last_seq=${last}`);const status=document.getElementById('connectionStatus');if(window.heartbeatTimer)clearInterval(window.heartbeatTimer);socket.onopen=()=>{if(window.heartbeatTimer)clearInterval(window.heartbeatTimer);window.heartbeatTimer=setInterval(()=>{if(socket&&socket.readyState===WebSocket.OPEN)socket.send(JSON.stringify({type:'keepalive'}))},5*60*1000);if(status)status.innerHTML='<i class="connected"></i> Connected';const btn=document.getElementById('sendChat');const input=document.getElementById('chatInput');if(btn&&input)btn.disabled=!input.value.trim()};socket.onmessage=e=>{const data=JSON.parse(e.data);if(data.type==='snapshot'){if(typeof data.authenticated==='boolean'){currentUser=data.authenticated?{id:data.user_id,username:data.username}:null;updateAuthUI()}seqSeen=Number(data.last_seq||0);localStorage.setItem(`openingbell-seq-${roomId}`,String(seqSeen));const r=rooms.find(x=>x.id===roomId);if(r){Object.assign(r,data.room||{},{fen:data.fen,eval_cp:data.eval_cp,best_san:data.best_san,pv:data.pv,depth:data.depth,status:data.status})}else if(data.room){rooms.unshift(data.room)}const active=rooms.find(x=>x.id===roomId)||data.room;syncRoomClocks(active,data.room||{});boardFlipped=myColorFor(active)==='black';selectedSq=null;pendingPromo=null;showRoom(active);const delayEl=document.getElementById('roomDelay');if(delayEl){delayEl.textContent=active.source==='play'?(active.finished?'· FINISHED':(!active.white_user_id||!active.black_user_id?'· WAITING FOR OPPONENT':`· ${(active.turn||'white').toUpperCase()} TO MOVE`)):(data.stream_available?'· LICHESS STREAM CONNECTED':'· STREAM LIMIT REACHED')}(data.commentaries||[]).forEach(addCommentary);(data.events||[]).filter(ev=>ev.event_type==='commentary').forEach(addCommentary);(data.chat||[]).forEach(m=>appendMessage(m.name,m.text,m.time,Boolean(currentUser&&m.name===currentUser.username)));setPresence(data.room.viewer_count||1,'');updateRoomView()}else if(data.type==='game_event'||data.type==='presence')applyEvent(data);else if(data.type==='chat')appendMessage(data.name,data.text,data.time,Boolean(currentUser&&data.name===currentUser.username));else if(data.type==='room_error'||data.type==='error')toast(data.message)};socket.onclose=()=>{if(window.heartbeatTimer)clearInterval(window.heartbeatTimer);const s=document.getElementById('connectionStatus');if(s)s.innerHTML='<i class="disconnected"></i> Reconnecting…';const btn=document.getElementById('sendChat');if(btn)btn.disabled=true;if(joinedRoom)retryTimer=setTimeout(()=>connectRoom(roomId),1800)};socket.onerror=()=>socket.close()}
function joinRoom(id){const r=rooms.find(x=>x.id===id);if(!r){toast('This game is no longer listed. Refresh the list.');return}closeRoom(false);joinedRoom=id;selectedId=id;seqSeen=0;commentarySeqs.clear();selectedSq=null;pendingPromo=null;boardFlipped=myColorFor(r)==='black';showRoom(r);connectRoom(id);history.replaceState({},'',`/?room=${encodeURIComponent(id)}`)}
function closeRoom(reset=true){clearTimeout(retryTimer);clearInterval(clockTimer);document.body.classList.remove('modal-open');if(socket){const old=socket;socket=null;old.onclose=null;old.close()}document.getElementById('roomModal')?.remove();if(reset){joinedRoom=null;isRoomFullscreen=false;history.replaceState({},'',location.pathname);loadRooms()}}
function sendChat(e){e.preventDefault();const input=document.getElementById('chatInput'),text=input.value.trim();if(!text||!socket||socket.readyState!==WebSocket.OPEN)return;socket.send(JSON.stringify({type:'chat',text}));input.value='';document.getElementById('sendChat').disabled=true;input.focus()}
async function copyRoomLink(roomId){
 const url=`${location.origin}/?room=${encodeURIComponent(roomId)}`;
 try{await navigator.clipboard.writeText(url);toast('Invite link copied! Share it with a friend.')}catch(_){prompt('Copy this room link:',url)}
}
async function createPlayRoom(color,minutes=10,increment=10){
 try{
  const res=await fetch('/api/play-rooms',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({color,minutes,increment})});
  const data=await res.json();
  if(!res.ok)throw new Error(data.detail||'Could not start game');
  syncRoomClocks(data,data);
  rooms.unshift(data);
  renderList(document.getElementById('search').value);
  joinRoom(data.id);
  copyRoomLink(data.id);
 }catch(err){toast(err.message)}
}
function openNewPlayModal(){
 if(!currentUser){toast('Sign in first to start a 2-player game.');openAuthModal('login');return}
 document.getElementById('playModal')?.remove();
 const wrap=document.createElement('div');
 wrap.id='playModal';
 wrap.className='auth-modal';
 let selectedMin=10;
 wrap.innerHTML=`<section class="auth-dialog" role="dialog" aria-modal="true" aria-labelledby="playModalTitle"><header class="auth-head"><div><span class="eyebrow small-eyebrow">2-PLAYER CHESS ROOM</span><h3 id="playModalTitle">Start a live game</h3></div><button type="button" class="close-room" aria-label="Close">×</button></header><div class="auth-body"><p class="auth-copy">Choose a time control (+10 sec increment per move) and your side, then share the link.</p><div class="tc-label">TIME CONTROL · +10 SEC INCREMENT</div><div class="tc-picks">${[5,10,15,30].map(m=>`<button type="button" class="tc-pick ${m===selectedMin?'active':''}" data-min="${m}"><strong>${m} min</strong><span>${m}+10</span></button>`).join('')}</div><div class="tc-label">CHOOSE SIDE</div><div class="side-picks"><button type="button" class="side-pick" data-color="white"><span>${pieceSvg('K')}</span><strong>Play White</strong></button><button type="button" class="side-pick" data-color="random"><span>${pieceSvg('n')}</span><strong>Random</strong></button><button type="button" class="side-pick" data-color="black"><span>${pieceSvg('k')}</span><strong>Play Black</strong></button></div></div></section>`;
 document.body.append(wrap);
 const close=()=>{document.removeEventListener('keydown',onKey);wrap.remove()};
 const onKey=e=>{if(e.key==='Escape')close()};
 document.addEventListener('keydown',onKey);
 wrap.querySelector('.close-room').addEventListener('click',close);
 let down=false;
 wrap.addEventListener('mousedown',e=>{down=e.target===wrap});
 wrap.addEventListener('click',e=>{if(down&&e.target===wrap)close();down=false});
 wrap.querySelectorAll('.tc-pick').forEach(btn=>btn.addEventListener('click',()=>{
  selectedMin=Number(btn.dataset.min);
  wrap.querySelectorAll('.tc-pick').forEach(b=>b.classList.toggle('active',Number(b.dataset.min)===selectedMin));
 }));
 wrap.querySelectorAll('.side-pick').forEach(btn=>btn.addEventListener('click',async()=>{const color=btn.dataset.color;close();await createPlayRoom(color,selectedMin,10)}));
}
async function joinPlaySeat(roomId){
 if(!currentUser){toast('Sign in to take the open seat.');openAuthModal('login');return}
 try{
  const res=await fetch(`/api/play-rooms/${encodeURIComponent(roomId)}/join`,{method:'POST'});
  const data=await res.json();
  if(!res.ok)throw new Error(data.detail||'Could not join seat');
  const r=rooms.find(x=>x.id===roomId);
  if(r){Object.assign(r,data);syncRoomClocks(r,data)}
  boardFlipped=myColorFor(r||data)==='black';
  updateRoomView();
  renderList(document.getElementById('search').value);
  renderFeatured();
  toast(`You joined as ${myColorFor(r||data)}!`);
 }catch(err){toast(err.message)}
}
async function resignPlayGame(roomId){
 if(!confirm('Resign this game?'))return;
 try{
  const res=await fetch(`/api/play-rooms/${encodeURIComponent(roomId)}/resign`,{method:'POST'});
  const data=await res.json();
  if(!res.ok)throw new Error(data.detail||'Could not resign');
  const r=rooms.find(x=>x.id===roomId);
  if(r)Object.assign(r,data);
  updateRoomView();
 }catch(err){toast(err.message)}
}
async function createRoom(){const r=selectedRoom();if(!r){toast('No Lichess game is selected.');return}try{const response=await fetch('/api/rooms',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({game_id:r.game_id,display_name:currentUser?.username||'Guest'})});const data=await response.json();if(!response.ok)throw new Error(data.detail||'Could not create room');rooms.push(data);joinRoom(data.id)}catch(err){toast(err.message)}}
function updateAuthUI(){const btn=document.getElementById('authBtn');if(!btn)return;if(currentUser){btn.className='auth-btn signed-in';btn.setAttribute('aria-label',`Account (${currentUser.username})`);btn.innerHTML=`<span class="auth-avatar">${esc(currentUser.username.slice(0,1).toUpperCase())}</span><span class="auth-name">${esc(currentUser.username)}</span>`}else{btn.className='auth-btn';btn.setAttribute('aria-label','Sign in');btn.textContent='Sign in'}}
async function loadAuth(){try{const res=await fetch('/api/auth/me');if(!res.ok)return;const data=await res.json();currentUser=data.authenticated?data.user:null;googleEnabled=Boolean(data.google_enabled);updateAuthUI()}catch(_){}}
function closeAuthModal(){document.getElementById('authModal')?.remove()}
function openAuthModal(initialMode='login'){
 closeAuthModal();
 const wrap=document.createElement('div');
 wrap.id='authModal';
 wrap.className='auth-modal';
 if(currentUser){
  wrap.innerHTML=`<section class="auth-dialog" role="dialog" aria-modal="true" aria-labelledby="authTitle"><header class="auth-head"><div><span class="eyebrow small-eyebrow">ACCOUNT</span><h3 id="authTitle">Signed in as ${esc(currentUser.username)}</h3></div><button type="button" class="close-room" aria-label="Close">×</button></header><div class="auth-body"><p class="auth-copy">Your chat messages and rooms appear under <strong>${esc(currentUser.username)}</strong>.</p><div class="auth-actions"><button type="button" class="auth-submit" id="logoutBtn">Sign out</button></div></div></section>`;
  document.body.append(wrap);
  const close=()=>{document.removeEventListener('keydown',onKey);closeAuthModal()};
  const onKey=e=>{if(e.key==='Escape')close()};
  document.addEventListener('keydown',onKey);
  wrap.querySelector('.close-room').addEventListener('click',close);
  let authBackdropDown=false;
  wrap.addEventListener('mousedown',e=>{authBackdropDown=e.target===wrap});
  wrap.addEventListener('click',e=>{if(authBackdropDown&&e.target===wrap)close();authBackdropDown=false});
  wrap.querySelector('#logoutBtn').addEventListener('click',async()=>{
   await fetch('/api/auth/logout',{method:'POST'});
   currentUser=null;
   updateAuthUI();
   close();
   toast('Signed out.');
   if(joinedRoom)joinRoom(joinedRoom);
  });
  return;
 }
 let mode=initialMode==='register'?'register':'login';
 const googleIcon=`<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.4h6.5a5.6 5.6 0 0 1-2.4 3.7v3h3.9c2.3-2.1 3.5-5.2 3.5-8.8Z"/><path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-3l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.2 0-5.9-2.1-6.8-5H1.2v3.1A12 12 0 0 0 12 24Z"/><path fill="#FBBC05" d="M5.2 14.2A7.2 7.2 0 0 1 4.8 12c0-.8.1-1.5.4-2.2V6.7H1.2a12 12 0 0 0 0 10.6l4-3.1Z"/><path fill="#EA4335" d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4C17.9 1.2 15.2 0 12 0A12 12 0 0 0 1.2 6.7l4 3.1c.9-2.9 3.6-5 6.8-5Z"/></svg>`;
 wrap.innerHTML=`<section class="auth-dialog" role="dialog" aria-modal="true" aria-labelledby="authTitle"><header class="auth-head"><div><span class="eyebrow small-eyebrow">OPENING BELL CHAT</span><h3 id="authTitle">${mode==='register'?'Create account':'Sign in'}</h3></div><button type="button" class="close-room" aria-label="Close">×</button></header><div class="auth-body"><button type="button" class="google-btn" id="googleAuthBtn">${googleIcon}<span>Continue with Google</span></button><div class="auth-divider"><span>or with username</span></div><div class="auth-tabs"><button type="button" class="auth-tab ${mode==='login'?'active':''}" data-mode="login">Sign in</button><button type="button" class="auth-tab ${mode==='register'?'active':''}" data-mode="register">Create account</button></div><form class="auth-form" id="authForm"><label class="auth-field"><span>Username</span><input id="authUser" minlength="2" maxlength="24" autocomplete="username" placeholder="2–24 characters" required/></label><label class="auth-field"><span>Password</span><input id="authPass" type="password" minlength="6" maxlength="128" autocomplete="${mode==='register'?'new-password':'current-password'}" placeholder="At least 6 characters" required/></label><div class="auth-error" id="authError" role="alert"></div><button type="submit" class="auth-submit" id="authSubmit">${mode==='register'?'Create account':'Sign in'}</button></form></div></section>`;
 document.body.append(wrap);
 const close=()=>{document.removeEventListener('keydown',onKey);closeAuthModal()};
 const onKey=e=>{if(e.key==='Escape')close()};
 document.addEventListener('keydown',onKey);
 wrap.querySelector('.close-room').addEventListener('click',close);
 let authBackdropDown=false;
 wrap.addEventListener('mousedown',e=>{authBackdropDown=e.target===wrap});
 wrap.addEventListener('click',e=>{if(authBackdropDown&&e.target===wrap)close();authBackdropDown=false});
 const titleEl=wrap.querySelector('#authTitle'),submitEl=wrap.querySelector('#authSubmit'),passEl=wrap.querySelector('#authPass'),errEl=wrap.querySelector('#authError');
 wrap.querySelector('#googleAuthBtn').addEventListener('click',()=>{
  if(!googleEnabled){errEl.textContent='Google sign-in is not configured yet (missing GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET).';return}
  const nextPath=joinedRoom?`/?room=${encodeURIComponent(joinedRoom)}`:'/';
  location.href=`/api/auth/google/login?next=${encodeURIComponent(nextPath)}`;
 });
 wrap.querySelectorAll('.auth-tab').forEach(tab=>tab.addEventListener('click',()=>{
  mode=tab.dataset.mode;
  wrap.querySelectorAll('.auth-tab').forEach(t=>t.classList.toggle('active',t.dataset.mode===mode));
  titleEl.textContent=mode==='register'?'Create account':'Sign in';
  submitEl.textContent=mode==='register'?'Create account':'Sign in';
  passEl.autocomplete=mode==='register'?'new-password':'current-password';
  errEl.textContent='';
 }));
 wrap.querySelector('#authForm').addEventListener('submit',async e=>{
  e.preventDefault();
  errEl.textContent='';
  submitEl.disabled=true;
  try{
   const res=await fetch(mode==='register'?'/api/auth/register':'/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:wrap.querySelector('#authUser').value,password:passEl.value})});
   const data=await res.json();
   if(!res.ok)throw new Error(data.detail||'Authentication failed.');
   currentUser=data.user;
   updateAuthUI();
   close();
   toast(`Signed in as ${currentUser.username}`);
   if(joinedRoom)joinRoom(joinedRoom);
  }catch(err){
   errEl.textContent=err.message||'Could not sign in.';
  }finally{
   submitEl.disabled=false;
  }
 });
 wrap.querySelector('#authUser').focus();
}
function checkAuthRedirectError(){const params=new URLSearchParams(location.search);const err=params.get('auth_error');if(err){toast(err);params.delete('auth_error');const qs=params.toString();history.replaceState({},'',qs?`${location.pathname}?${qs}`:location.pathname)}}
function toast(text){const el=document.getElementById('toast');el.textContent=text;el.classList.add('show');clearTimeout(window.toastTimer);window.toastTimer=setTimeout(()=>el.classList.remove('show'),3500)}
document.getElementById('search').addEventListener('input',e=>renderList(e.target.value));document.getElementById('filterBtn').addEventListener('click',()=>{const opts=['All live games','Most watched','Rapid & classical'];activeFilter=opts[(opts.indexOf(activeFilter)+1)%opts.length];document.getElementById('filterBtn').innerHTML=`${activeFilter} <span>⌄</span>`;renderList(document.getElementById('search').value)});document.getElementById('newPlayBtn').addEventListener('click',openNewPlayModal);document.getElementById('createRoomBtn').addEventListener('click',createRoom);document.getElementById('authBtn').addEventListener('click',()=>openAuthModal('login'));
renderList();renderFeatured();checkAuthRedirectError();loadAuth().finally(loadRooms);setInterval(loadRooms,30000);
