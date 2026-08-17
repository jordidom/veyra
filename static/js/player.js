(() => {
  const video = document.getElementById('player');
  const autoplayNext = video?.dataset.autoplayNext !== '0';
  const showCountdown = video?.dataset.autoplayCountdown !== '0';
  const defaultSpeed = parseFloat(video?.dataset.defaultSpeed || '1');
  const subtitlesEnabled = video?.dataset.subtitlesEnabled === '1';
  const subtitleLanguage = video?.dataset.subtitleLanguage || 'es';
  const subtitleSize = video?.dataset.subtitleSize || 'medium';
  const wrap = document.getElementById('veyraPlayerWrap');
  if (!video || !wrap) return;
  const $ = id => document.getElementById(id);
  const playPause=$('playPause'), bigPlay=$('bigPlay'), seek=$('seek'), current=$('currentTime'), duration=$('durationTime');
  const volume=$('volume'), mute=$('mute'), speed=$('speed'), subtitleSelect=$('subtitleSelect'), fullscreen=$('fullscreen'), status=$('playerStatus');
  const nextOverlay=$('nextOverlay'), nextCountdown=$('nextCountdown');
  const start=Number(video.dataset.startPosition||0), nextUrl=video.dataset.nextUrl||'';
  let lastSent=0, started=false, hideTimer, countdownTimer, remaining=10, nextCancelled=false;

  const fmt = s => { s=Math.max(0,Math.floor(Number(s)||0)); const h=Math.floor(s/3600),m=Math.floor((s%3600)/60),sec=String(s%60).padStart(2,'0'); return h?`${h}:${String(m).padStart(2,'0')}:${sec}`:`${m}:${sec}`; };
  const syncPlay = () => { const paused=video.paused; playPause.textContent=paused?'▶':'❚❚'; bigPlay.textContent=paused?'▶':'❚❚'; bigPlay.classList.toggle('is-playing',!paused); };
  const showControls=()=>{wrap.classList.remove('controls-hidden');clearTimeout(hideTimer);if(!video.paused)hideTimer=setTimeout(()=>wrap.classList.add('controls-hidden'),2800)};
  const toggle=()=>video.paused?video.play():video.pause();

  video.addEventListener('loadedmetadata',()=>{ duration.textContent=fmt(video.duration); if(start>5 && start<video.duration-10){video.currentTime=start;status.textContent=`Continuando desde ${fmt(start)}.`;} started=true; });
  video.addEventListener('timeupdate',()=>{ current.textContent=fmt(video.currentTime); if(video.duration) seek.value=(video.currentTime/video.duration)*100; if(video.currentTime-lastSent>=10){lastSent=video.currentTime;save();} });
  video.addEventListener('play',()=>{syncPlay();showControls()}); video.addEventListener('pause',()=>{syncPlay();showControls();save()});
  video.addEventListener('click',toggle); playPause.addEventListener('click',toggle); bigPlay.addEventListener('click',toggle);
  $('back10').addEventListener('click',()=>video.currentTime=Math.max(0,video.currentTime-10)); $('forward10').addEventListener('click',()=>video.currentTime=Math.min(video.duration||Infinity,video.currentTime+10));
  seek.addEventListener('input',()=>{if(video.duration)video.currentTime=(Number(seek.value)/100)*video.duration});
  volume.addEventListener('input',()=>{video.volume=Number(volume.value);video.muted=video.volume===0;mute.textContent=video.muted?'🔇':'🔊'});
  mute.addEventListener('click',()=>{video.muted=!video.muted;mute.textContent=video.muted?'🔇':'🔊'}); speed.addEventListener('change',()=>video.playbackRate=Number(speed.value));

  function setSubtitle(lang){
    const tracks=Array.from(video.textTracks||[]);
    tracks.forEach(t=>t.mode='disabled');
    if(lang==='off') return;
    const chosen=tracks.find(t=>(t.language||'').toLowerCase()===lang.toLowerCase()) || tracks[0];
    if(chosen) chosen.mode='showing';
  }
  video.classList.add(`subtitle-size-${subtitleSize}`);
  if(subtitleSelect){
    const wanted=subtitlesEnabled && Array.from(subtitleSelect.options).some(o=>o.value===subtitleLanguage) ? subtitleLanguage : 'off';
    subtitleSelect.value=wanted; setSubtitle(wanted);
    subtitleSelect.addEventListener('change',()=>setSubtitle(subtitleSelect.value));
  }

  fullscreen.addEventListener('click',()=>document.fullscreenElement?document.exitFullscreen():wrap.requestFullscreen());
  wrap.addEventListener('mousemove',showControls); wrap.addEventListener('touchstart',showControls,{passive:true});
  document.addEventListener('keydown',e=>{if(['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName))return;if(e.code==='Space'){e.preventDefault();toggle()}else if(e.key==='ArrowLeft')video.currentTime=Math.max(0,video.currentTime-10);else if(e.key==='ArrowRight')video.currentTime=Math.min(video.duration||Infinity,video.currentTime+10);else if(e.key.toLowerCase()==='f')fullscreen.click();});

  function payload(){return{content_id:Number(video.dataset.contentId),episode_id:video.dataset.episodeId?Number(video.dataset.episodeId):null,position_seconds:video.currentTime||0,duration_seconds:Number.isFinite(video.duration)?video.duration:0}}
  function save(beacon=false){if(!started||!video.duration)return;const body=JSON.stringify(payload());if(beacon&&navigator.sendBeacon){navigator.sendBeacon('/api/progreso',new Blob([body],{type:'application/json'}));return}fetch('/api/progreso',{method:'POST',headers:{'Content-Type':'application/json'},body,keepalive:true}).catch(()=>{});}

  function launchNext(){if(!nextUrl||nextCancelled)return;remaining=10;nextCountdown.textContent=remaining;nextOverlay.hidden=false;countdownTimer=setInterval(()=>{remaining--;nextCountdown.textContent=remaining;if(remaining<=0){clearInterval(countdownTimer);location.href=nextUrl}},1000)}
  video.addEventListener('ended',()=>{save(); launchNext()});
  if($('playNextNow')) $('playNextNow').addEventListener('click',()=>location.href=nextUrl);
  if($('cancelNext')) $('cancelNext').addEventListener('click',()=>{nextCancelled=true;clearInterval(countdownTimer);nextOverlay.hidden=true;showControls()});
  window.addEventListener('pagehide',()=>save(true)); syncPlay(); showControls();
})();
