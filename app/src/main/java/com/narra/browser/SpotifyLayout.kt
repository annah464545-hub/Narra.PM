package com.narra.browser

/**
 * Spotify の PC 表示のページを、スマホ向けのレイアウトに作り替えるスクリプト(実験的)。
 *  - 画面の幅(CSS ピクセル)を、PC 表示の 1280 ではなく、設定した値にする(小さいほど文字が大きくなる)
 *  - 左のサイドバーと右のパネルを隠し、画面下にタブ(ホーム・検索・ライブラリ・その他)を置く
 *  - 「その他」に、スリープタイマーを置く
 * 再生・歌詞・キュー・広告スキップなどは、PC 表示のページ本体がそのまま担当するので、PC 表示でしか使えない機能も使える。
 * Spotify 側の画面の部品名が変わると崩れることがあります。その場合は、メニューの
 * 「Spotify 画面の構造をコピー」で現在の構造を取り出し、CSS を合わせ直します。
 * 注意: JavaScript 部分は Kotlin の raw 文字列なので、ドル記号を使わないこと。
 */
object SpotifyLayout {
    val ORIGINS = setOf("https://open.spotify.com")
    val WIDTHS = intArrayOf(480, 600, 800, 1024)

    fun js(width: Int): String = JS.replace("@@WIDTH@@", width.coerceIn(360, 1280).toString())

    // JavaScript は 64KB を超えると Kotlin がコンパイルできないため、いくつかに分けて、実行時につなげる
    private val JS: String = arrayOf(
"""
(function(){
try{
  if(window.__narraSpLayout) return;
  window.__narraSpLayout=true;
  window.__narraViewportWidth=@@WIDTH@@;
  // 横向きでは、縦向きと同じ拡大率になるように CSS 幅を広げる(高さが足りなくなるのを防ぐ)
  window.__narraVpW=function(){
    try{
      var a=screen.width, b=screen.height, mx=Math.max(a,b), mn=Math.min(a,b), land=false;
      // 向きは画面そのものの向きで決める(キーボードで表示領域が縮んだだけでは、横向き扱いにしない)
      try{
        var ot=(screen.orientation && screen.orientation.type) ? String(screen.orientation.type) : '';
        land = ot ? (ot.indexOf('landscape')===0) : (a>b);
      }catch(e){ land=a>b; }
      var w=@@WIDTH@@;
      if(land && mn>0) w=Math.round(w*mx/mn);
      return Math.min(1600,Math.max(360,w));
    }catch(e){ return @@WIDTH@@; }
  };
  window.__narraViewportLock=true;   // 拡大縮小を禁止(固定した下部の表示が、拡大でずれないように)
  var logs=window.__narraLayoutLog=window.__narraLayoutLog||[];
  function log(m){ try{ logs.push(m); if(logs.length>60) logs.shift(); }catch(e){} }
  var BAR_H=56;
  var CSS=[
    ':root{--narra-tab-h:'+BAR_H+'px;--narra-top-h:0px;}',
    '#narra-search{position:fixed;left:0;right:0;top:0;height:56px;display:none;align-items:center;padding:0 12px;background:#121212;z-index:2147480000;box-sizing:border-box;}',
    '#narra-search .pill{flex:1;min-width:0;display:flex;align-items:center;gap:8px;height:40px;padding:0 14px;border-radius:20px;background:#2a2a2a;color:#b3b3b3;}',
    '#narra-search svg{width:20px;height:20px;fill:currentColor;flex:none;}',
    '#narra-search input{flex:1;min-width:0;height:100%;border:0;outline:none;background:transparent;color:#fff;font-size:16px;}',
    'html,body{height:100% !important;overflow:hidden !important;overscroll-behavior:none !important;}',
    '[data-testid="root"],#main{min-width:0 !important;}',
    '#global-nav-bar,[data-testid="global-nav-bar"]{display:none !important;}',
    '[data-testid="overscroll-background"],main{max-height:100% !important;}',
    '#Desktop_LeftSidebar_Id,[data-testid="left-sidebar"],[data-testid="right-sidebar"],.Root__right-sidebar,.Root__nav-bar,.narra-hide{display:none !important;}',
    // 右パネル(歌詞・次に再生の元データ)は、見えないけれど描画はされている状態にする(隠すと歌詞が数行しか作られない)
    '#Desktop_PanelContainer_Id{display:block !important;position:fixed !important;left:0 !important;top:0 !important;width:360px !important;height:100vh !important;opacity:0 !important;pointer-events:none !important;z-index:-1 !important;}',
    // 画面全体を、見えている範囲(下のタブの上まで)に固定する。再生バーが必ず画面の下に出る
    '.Root__top-container{position:fixed !important;left:0 !important;top:0 !important;right:0 !important;bottom:calc(var(--narra-tab-h) + env(safe-area-inset-bottom,0px)) !important;height:auto !important;min-width:0 !important;grid-template-columns:0px minmax(0,1fr) 0px !important;}',
    // ミニプレーヤー(再生バー): 角を丸くして、曲情報と操作ボタンだけを一行に並べる
    '[data-testid="now-playing-bar"]{position:fixed !important;left:6px !important;right:6px !important;top:auto !important;bottom:calc(var(--narra-tab-h) + env(safe-area-inset-bottom,0px) + 6px) !important;width:auto !important;min-width:0 !important;max-width:none !important;height:64px !important;min-height:0 !important;margin:0 !important;box-sizing:border-box !important;border-radius:10px !important;background:#282828 !important;overflow:hidden !important;z-index:2147482000 !important;}',
    '.narra-row{display:flex !important;align-items:center !important;gap:6px !important;width:100% !important;max-width:none !important;height:100% !important;padding:0 8px !important;box-sizing:border-box !important;}',
    '.narra-left{flex:1 1 0 !important;min-width:0 !important;width:auto !important;max-width:none !important;overflow:hidden !important;}',
    '.narra-left [data-testid^="now-playing-widget"]{width:100% !important;max-width:none !important;min-width:0 !important;}',
    '.narra-mid{flex:0 0 auto !important;width:176px !important;min-width:176px !important;max-width:none !important;}',
    '.narra-mid [data-testid="player-controls"],.narra-mid [data-testid="general-controls"]{width:100% !important;max-width:none !important;min-width:0 !important;display:flex !important;justify-content:center !important;align-items:center !important;gap:4px !important;}',
    '.narra-mid [data-testid="playback-position"],.narra-mid [data-testid="playback-duration"]{display:none !important;}',
    '.narra-right{display:none !important;}',
    '.narra-mid [data-testid="playback-progressbar"]{display:none !important;}',
    '#narra-prog{position:absolute;left:10px;right:10px;bottom:3px;height:3px;background:#5a5a5a;border-radius:2px;pointer-events:auto;touch-action:none;}',
    '#narra-prog::after{content:"";position:absolute;left:-10px;right:-10px;top:-16px;bottom:-8px;}',
    '#narra-prog i{display:block;height:100%;width:0;background:#fff;border-radius:1px;}',
    '#narra-tabbar{position:fixed;left:0;right:0;bottom:0;height:calc(var(--narra-tab-h) + env(safe-area-inset-bottom,0px));padding-bottom:env(safe-area-inset-bottom,0px);display:flex;background:#000;border-top:1px solid #282828;z-index:2147483000;font-family:system-ui,sans-serif;box-sizing:border-box;}',
    '#narra-tabbar button{flex:1;background:none;border:0;color:#b3b3b3;font-size:11px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;padding:0;cursor:pointer;}',
    '#narra-tabbar button b{font-size:20px;font-weight:normal;line-height:1;}',
    '#narra-tabbar button svg{width:26px;height:26px;display:block;fill:currentColor;}',
    '#narra-tabbar .hm-a{display:none;}',
    '#narra-tabbar button.on .hm-a{display:block;}',
    '#narra-tabbar button.on .hm-i{display:none;}',
    '#narra-tabbar button.on svg path{stroke:currentColor;stroke-width:.8px;}',
    '#narra-tabbar button.on svg .hm-a,#narra-tabbar button.on svg .sr-a{stroke:none;}',
    '#narra-tabbar .sr-a{display:none;}',
    '#narra-tabbar button.on .sr-a{display:block;}',
    '#narra-tabbar button.on .sr-i{display:none;}',
    '#narra-tabbar button.on{color:#fff;}',
    '#narra-sheet{position:fixed;left:0;right:0;bottom:calc(var(--narra-tab-h) + env(safe-area-inset-bottom,0px));background:#181818;color:#fff;border-top:1px solid #333;z-index:2147483001;padding:12px 14px;display:none;font-family:system-ui,sans-serif;font-size:14px;box-sizing:border-box;}',
    '#narra-sheet .row{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap;}',
    '#narra-sheet button{background:#333;color:#fff;border:0;border-radius:18px;padding:8px 14px;font-size:13px;cursor:pointer;}',
    '#narra-sheet .st{color:#b3b3b3;margin-top:6px;font-size:12px;}',
    // 歌詞の表示(右パネルを、画面いっぱいに出す)
    // 歌詞・プレイリストの専用画面
    // キーボードが出ている間は、下のタブとミニプレーヤーを隠して、画面を広く使う
    'html.narra-kb #narra-tabbar,html.narra-kb #narra-sheet,html.narra-kb [data-testid="now-playing-bar"]{display:none !important;}',
    'html.narra-kb .Root__top-container{bottom:0 !important;}',
    'html.narra-kb #narra-pv{bottom:0 !important;}',
    // 大きな独自のメニュー窓
    '#narra-ctx{position:fixed;left:0;right:0;top:0;bottom:0;display:none;z-index:2147483400;font-family:system-ui,sans-serif;}',
    'html.narra-ctx-on #narra-ctx{display:block;}',
    '#narra-ctx .bd{position:absolute;left:0;right:0;top:0;bottom:0;background:rgba(0,0,0,.5);}',
    '#narra-ctx .sheet{position:absolute;left:10px;right:10px;bottom:calc(var(--narra-tab-h,0px) + env(safe-area-inset-bottom,0px) + 12px);max-height:72vh;overflow-y:auto;-webkit-overflow-scrolling:touch;background:#282828;border-radius:18px;box-shadow:0 8px 48px rgba(0,0,0,.75);padding:6px 0;}',
    '#narra-ctx .it{display:flex;align-items:center;min-height:60px;padding:0 22px;font-size:18px;color:#fff;border-bottom:1px solid rgba(255,255,255,.06);box-sizing:border-box;}',
    '#narra-ctx .it:last-child{border-bottom:0;}',
    '#narra-ctx .it .t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
    '#narra-ctx .it .s{color:#b3b3b3;font-size:24px;margin-left:12px;}',
    '#narra-ctx .it:active{background:#3a3a3a;}',
    'html.narra-ctx-on #context-menu,.narra-ctx-hide{opacity:0 !important;}',
    // 「･･･」(その他のオプション)のボタンを、大きく・押しやすくする
    '[data-testid="action-bar-row"] [data-testid="more-button"]{min-width:56px !important;min-height:56px !important;padding:0 12px !important;position:relative;}',
    '[data-testid="action-bar-row"] [data-testid="more-button"] svg{width:34px !important;height:34px !important;}',
    '[data-testid="tracklist-row"] [data-testid="more-button"],[data-testid="more-button"]{position:relative;}',
    '[data-testid="tracklist-row"] [data-testid="more-button"] svg{width:26px !important;height:26px !important;}',
    '[data-testid="more-button"]::after{content:"";position:absolute;left:-12px;right:-12px;top:-10px;bottom:-10px;}',
    // ページの一番下(フッター)が、ミニプレーヤーに隠れないように、下に余白をつける
    'main footer,footer{padding-bottom:96px !important;}',
    // ミニプレーヤーと下のタブの間の細い隙間を、黒で埋める
    '#narra-tabbar{box-shadow:0 -6px 0 0 #000;}',
    '#narra-pv{position:fixed;left:0;right:0;top:var(--narra-top-h,0px);bottom:calc(var(--narra-tab-h) + env(safe-area-inset-bottom,0px) + 76px);display:none;flex-direction:column;background:#121212;color:#fff;z-index:2147481000;font-family:system-ui,sans-serif;}',
    'html.narra-pv-on #narra-pv{display:flex;}',
    '#narra-pvbar{flex:0 0 44px;display:flex;align-items:center;gap:10px;padding:0 10px;font-size:15px;border-bottom:1px solid #2a2a2a;box-sizing:border-box;}',
    '#narra-pvbar button{background:none;border:0;color:#fff;font-size:15px;padding:8px 6px;cursor:pointer;}',
    '#narra-pvbody{flex:1 1 auto;overflow-y:auto;-webkit-overflow-scrolling:touch;padding:14px 18px 40px;box-sizing:border-box;}',
    '#narra-pvbody .ly{font-size:22px;line-height:1.55;font-weight:700;margin:0 0 6px;word-break:break-word;}',
    '#narra-pvbody .gap{height:16px;}',
    '#narra-pvbody .ly{cursor:pointer;transition:color .25s;}',
    '#narra-pvbody .ly.dim{color:#8a8a8a;}',
    '#narra-pvbody .ly.on{color:#fff;}',
    '#narra-pvbody .msg{color:#b3b3b3;font-size:14px;line-height:1.7;white-space:pre-wrap;}',
    '#narra-pvbody h3{font-size:14px;margin:6px 0 12px;color:#b3b3b3;font-weight:700;}',
    '#narra-pvbody .qr{display:flex;align-items:center;gap:12px;padding:8px 0;cursor:pointer;}',
    '#narra-pvbody .qr img{width:46px;height:46px;border-radius:4px;object-fit:cover;background:#2a2a2a;flex:none;}',
    '#narra-pvbody .qr .tx{min-width:0;flex:1;}',
    '#narra-pvbody .qr .t{font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}',
    '#narra-pvbody .qr .s{font-size:13px;color:#b3b3b3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px;}',
    '#narra-pvbody .qr.on .t{color:#1ed760;}',
  ].join('\n');
  function addStyle(){
    if(document.getElementById('narra-layout-style')) return;
    var st=document.createElement('style'); st.id='narra-layout-style'; st.textContent=CSS;
    (document.documentElement||document).appendChild(st);
  }
  addStyle();

  // ---- ページ移動(再読み込みせずに、Spotify の画面遷移を使う) ----
  function go(path){
    try{ var a=document.querySelector('a[href="'+path+'"]'); if(a){ a.click(); return; } }catch(e){}
    try{ history.pushState({},'',path); window.dispatchEvent(new PopStateEvent('popstate',{state:{}})); }
    catch(e){ try{ location.assign(path); }catch(e2){} }
  }

  // ---- スリープタイマー ----
  var sleepT=null, sleepAt=0;
  function anyPlaying(){
    var m=document.querySelectorAll('audio,video');
    for(var i=0;i<m.length;i++){ if(!m[i].paused && !m[i].ended) return true; }
    return false;
  }
  function pauseNow(){
    try{
      var b=document.querySelector('[data-testid="control-button-playpause"]');
      if(anyPlaying() && b) b.click();
      setTimeout(function(){
        try{ if(anyPlaying()){ var m=document.querySelectorAll('audio,video'); for(var i=0;i<m.length;i++){ try{ m[i].pause(); }catch(e){} } } }catch(e){}
      },1500);
    }catch(e){}
  }
  function sleepSet(min){
    if(sleepT){ clearTimeout(sleepT); sleepT=null; }
    sleepAt=0;
    if(min>0){
      sleepAt=Date.now()+min*60000;
      sleepT=setTimeout(function(){ sleepT=null; sleepAt=0; pauseNow(); log('スリープタイマーで停止'); status(); },min*60000);
      log('スリープタイマー '+min+'分');
    } else log('スリープタイマー解除');
    status();
  }
  window.__narraSleep=sleepSet;
  var stEl=null;
  function status(){
    if(!stEl) return;
    if(sleepAt>0){ var r=Math.max(0,Math.ceil((sleepAt-Date.now())/60000)); stEl.textContent='あと約'+r+'分で再生を止めます'; }
    else stEl.textContent='タイマーは設定されていません';
  }

  // ---- 歌詞・プレイリスト(次に再生)の表示 ----
  // アプリ側の再生画面のボタンから呼ばれる。Spotify 本体の右パネルを(見えない状態で)開いて、
  // その中身を読み取り、専用の見やすい画面(#narra-pv)に作り直して出す。
  //  ・歌詞: 右パネルの歌詞の行(lyrics-line)を、大きな文字で全部出す
  //  ・プレイリスト: 右パネル「次に再生」の曲の一覧。曲をタップすると、その曲を再生する
  var panelShown=false, panelPath='', panelKind='', panelClicks=0, panelClickAt=0, panelT0=0, pvSig='';
  function tid(n){ return document.querySelector('[data-testid="'+n+'"]'); }
  function barBtn(re){
    var bs=document.querySelectorAll('[data-testid="now-playing-bar"] button');
    for(var i=0;i<bs.length;i++){ if(re.test(String(bs[i].getAttribute('aria-label')||''))) return bs[i]; }
    return null;
  }
  function lyricsBtn(){ return tid('lyrics-button') || barBtn(/歌詞|lyrics/i); }
  function queueBtn(){ return tid('control-button-queue') || barBtn(/次に再生|キュー|queue/i); }
  function npvBtn(){ return tid('cover-art-button') || barBtn(/再生中ビュー|now playing view/i); }
  function panelEl(){ return document.querySelector('#Desktop_PanelContainer_Id'); }
  function panelWant(kind){
    var a=panelEl(); if(!a) return false;
    var l=String(a.getAttribute('aria-label')||'');
    return kind==='queue' ? /次に再生|キュー|queue/i.test(l) : /再生中ビュー|now playing/i.test(l);
  }
  // 再生中の曲の所を押すと、アプリ側の再生画面が開く仕組みがあるので、この押下だけは素通しにする
  function pressBtn(b){
    window.__narraBypass=true;
    try{ b.click(); }catch(e){}
    window.__narraBypass=false;
  }
  function fireMouse(el,type){
    try{ el.dispatchEvent(new MouseEvent(type,{bubbles:true,cancelable:true,view:window,detail:(type==='dblclick'?2:1)})); }catch(e){}
  }
  // 歌詞を表示している間は、画面のスリープ(自動で消灯)を止める
  var keepOnNow=false;
  function keepScreen(on){
    if(keepOnNow===on) return;
    keepOnNow=on;
    try{ if(window.NarraSpPlayer && window.NarraSpPlayer.state) window.NarraSpPlayer.state(JSON.stringify({keepOn:on})); }catch(e){}
    log('画面を点けたままにする '+(on?'ON':'OFF'));
  }
  function pvBody(){ return document.getElementById('narra-pvbody'); }
  function pvMsg(body,text){
    body.textContent='';
    var d=document.createElement('div'); d.className='msg'; d.textContent=text; body.appendChild(d);
  }
  function pvDiag(){
    var a=panelEl();
    return '\n\n(パネル: '+(a?String(a.getAttribute('aria-label')||'名前なし'):'なし')+' / 開く操作: '+panelClicks+'回 / ボタン: '+
      (panelKind==='queue'?(queueBtn()?'有':'無'):((npvBtn()?'再生中ビュー有 ':'再生中ビュー無 ')+(lyricsBtn()?'歌詞有':'歌詞無')))+')';
  }
  // 右パネルを「見えないけれど、描画はされている」状態にする。
  // (display:none のままだと、Spotify が歌詞の最初の数行しか作らないため)
  var revList=[], revA=null;
  function panelReveal(){
    var a=panelEl(); if(!a || a.__narraRev) return;
    a.__narraRev=1; revA=a;
    var st={display:'block',position:'fixed',left:'0',top:'0',width:'360px',height:'100vh','min-height':'0',visibility:'visible',opacity:'0','pointer-events':'none','z-index':'-1'};
    for(var k in st) a.style.setProperty(k,st[k],'important');
    var p=a.parentElement;
    while(p && p!==document.body && p!==document.documentElement){
      var d=''; try{ d=getComputedStyle(p).display; }catch(e){}
      if(d==='none'){ p.style.setProperty('display','contents','important'); revList.push(p); }
      p=p.parentElement;
    }
    log('右パネルを見えない状態で描画 親の表示を戻した数='+revList.length);
  }
  function panelUnreveal(){
    var i;
    for(i=0;i<revList.length;i++){ try{ revList[i].style.removeProperty('display'); }catch(e){} }
    revList=[];
    if(revA){
      var ks=['display','position','left','top','width','height','min-height','visibility','opacity','pointer-events','z-index'];
      for(i=0;i<ks.length;i++){ try{ revA.style.removeProperty(ks[i]); }catch(e){} }
      try{ delete revA.__narraRev; }catch(e){}
      revA=null;
    }
  }
  // 今歌っている行を推定する。
  //  1) 行の文字の色・太さ・クラスが、両隣と違っていて、隣より明るい行 = 今の行
  //  2) それで決まらないときは、行ごとの状態クラス(過去/今/これから)の並びから、真ん中の1かたまりを選ぶ
  var lyKnown={};
  function lyInfo(el){
    var cn=String(el.className||'');
    if(el.__lyCls!==cn){ el.__lyCls=cn; el.__lyT=Date.now(); }
    var t=el.firstElementChild||el, cs=null, b=0;
    try{ cs=getComputedStyle(t); }catch(e){ return {k:cn,b:0}; }
    var m=/rgba?\(([^)]+)\)/.exec(cs.color||'');
    if(m){
      var p=m[1].split(',').map(parseFloat), a=(p.length>3 && !isNaN(p[3]))?p[3]:1;
      b=(0.2126*p[0]+0.7152*p[1]+0.0722*p[2])/255*a;
    }
    var op=parseFloat(cs.opacity); if(!isNaN(op)) b*=op;
    // クラスが変わって間もない(色が変化の途中の)ときは、そのクラスで前に安定していたときの明るさを使う
    if(Date.now()-(el.__lyT||0)>900) lyKnown[cn]=b;
    else if(lyKnown[cn]!==undefined) b=lyKnown[cn];
    return {k:cn,b:b};
  }
  var lyLogN=0;
  function lyActive(ls){
    var n=ls.length; if(n<3) return [];
    var info=[], i, j;
    for(i=0;i<n;i++) info.push(lyInfo(ls[i]));
    var cand=[];
    for(i=0;i<n;i++){
      var l=i>0?info[i-1]:null, r=i<n-1?info[i+1]:null;
      if(l && l.k===info[i].k) continue;
      if(r && r.k===info[i].k) continue;
      if(l && l.b>=info[i].b-0.02) continue;
      if(r && r.b>=info[i].b-0.02) continue;
      cand.push(i);
    }
    if(cand.length>=1){
      var best=cand[0];
      for(i=1;i<cand.length;i++){ if(info[cand[i]].b>info[best].b) best=cand[i]; }
      return [best];
    }
    // 2) クラスの並びから
    var sets=[];
    for(i=0;i<n;i++) sets.push(String(ls[i].className||'').split(/\s+/).filter(Boolean));
    var common={};
    for(var c=0;c<sets[0].length;c++){
      var all=true;
      for(j=1;j<n;j++){ if(sets[j].indexOf(sets[0][c])<0){ all=false; break; } }
      if(all) common[sets[0][c]]=1;
    }
    var runs=[];
    for(i=0;i<n;i++){
      var key=sets[i].filter(function(x){ return !common[x]; }).sort().join('.');
      if(runs.length && runs[runs.length-1].k===key) runs[runs.length-1].e=i; else runs.push({k:key,s:i,e:i});
    }
    function len(r){ return r.e-r.s+1; }
    var pick=null;
    if(runs.length===3) pick=runs[1];
    else if(runs.length===2){
      // 状態が2種類だけのとき: 歌い終わった行が明るく残る(または、これからの行が明るい)形。明るいかたまりの境目の行を、今の行とする
      var b0=info[runs[0].s].b, b1=info[runs[1].s].b;
      if(b0>b1+0.02) pick={s:runs[0].e,e:runs[0].e};
      else if(b1>b0+0.02) pick={s:runs[1].s,e:runs[1].s};
      else if(len(runs[0])<=2 && len(runs[1])>2) pick=runs[0];
      else if(len(runs[1])<=2 && len(runs[0])>2) pick=runs[1];
    } else if(runs.length>3){
      var cd=[];
      for(i=0;i<runs.length;i++){ if(len(runs[i])<=2) cd.push(runs[i]); }
      if(cd.length===1) pick=cd[0];
    }
    if(lyLogN<6){ lyLogN++; var ks={}; for(i=0;i<n;i++) ks[info[i].k]=1; log('歌詞の強調を判定できず 行の状態の種類='+Object.keys(ks).length+' クラスの並び='+runs.length); }
    var out=[];
    if(pick){ for(i=pick.s;i<=pick.e;i++) out.push(i); }
    return out;
  }
  var pvNodes=[], pvAct='', pvUserT=0, pvScrollInit=false;
  function lyricLines(){
    var a=panelEl();
    return (a||document).querySelectorAll('[data-testid="lyrics-line"]');
  }
  // 歌詞の部分は、最初は数行だけの表示で、「もっと見る」を押すと全部が出る。それを自動で押す
  function expandLyrics(){
    var L=document.querySelector('[data-testid="lyrics-npv-section"]'); if(!L) return;
    var n=L.__narraExpN||0;
    if(n>=3 || Date.now()-(L.__narraExpT||0)<2500) return;
    var bs=L.querySelectorAll('button');
    for(var i=0;i<bs.length;i++){
      var t=String(bs[i].textContent||'')+' '+String(bs[i].getAttribute('aria-label')||'');
      if(/もっと見る|さらに表示|show more|see more/i.test(t)){
        L.__narraExpN=n+1; L.__narraExpT=Date.now();
""",
"""        pressBtn(bs[i]); log('歌詞を展開 '+(n+1)+'回目');
        return;
      }
    }
  }
  function renderLyrics(body){
    expandLyrics();
    var ls=lyricLines(), arr=[], any=false, i;
    for(i=0;i<ls.length;i++){ var t=String(ls[i].textContent||'').trim(); arr.push(t); if(t) any=true; }
    var ti=tid('context-item-info-title'), title=ti?String(ti.textContent||'').trim():'';
    var sig='L|'+title+'|'+arr.join('\n');
    if(!any){
      var waited=Date.now()-panelT0;
      var m=(waited>6000)?'この曲の歌詞は見つかりませんでした。':'歌詞を読み込み中…';
      if(waited>3000) m+=pvDiag();
      sig='LM|'+m; pvNodes=[]; pvAct='';
      if(sig===pvSig) return; pvSig=sig; pvMsg(body,m); return;
    }
    if(sig!==pvSig){
      pvSig=sig; pvAct=''; pvNodes=[]; body.textContent='';
      if(!pvScrollInit){
        pvScrollInit=true;
        var touch=function(){ pvUserT=Date.now(); };
        body.addEventListener('touchstart',touch,{passive:true});
        body.addEventListener('touchmove',touch,{passive:true});
        body.addEventListener('wheel',touch,{passive:true});
      }
      if(title){ var h=document.createElement('h3'); h.textContent=title; body.appendChild(h); }
      for(var k=0;k<arr.length;k++){
        var d=document.createElement('div');
        if(arr[k]){
          d.className='ly'; d.textContent=arr[k];
          (function(idx){ d.addEventListener('click',function(){ var cur=lyricLines()[idx]; if(cur){ var tg=cur.firstElementChild||cur; fireMouse(tg,'mousedown'); fireMouse(tg,'mouseup'); fireMouse(tg,'click'); try{ tg.click(); }catch(e){} log('歌詞の行をタップ(シーク) '+idx); } }); })(k);
        } else d.className='gap';
        body.appendChild(d); pvNodes.push(d);
      }
      log('歌詞の行数 '+arr.length);
    }
    lyApplyAct(ls,arr.length);
  }
  // 今歌っている行を目立たせて、そこへ自動で動く(歌詞の行のクラスが変わったら、すぐに呼ぶ)
  function lyApplyAct(ls,n){
    var act=lyActive(ls), akey=act.join(','), i;
    var tt2=document.getElementById('narra-panelttl'); if(tt2) tt2.textContent='歌詞 ('+n+'行'+(act.length?' / 今'+(act[0]+1):'')+')';
    var body=pvBody();
    if(akey!==pvAct){
      pvAct=akey;
      for(i=0;i<pvNodes.length;i++){
        var on=act.indexOf(i)>=0;
        pvNodes[i].classList.toggle('on',on);
        pvNodes[i].classList.toggle('dim',act.length>0 && !on);
      }
      if(body && act.length && pvNodes[act[0]] && Date.now()-pvUserT>5000){
        var nr=pvNodes[act[0]].getBoundingClientRect(), br=body.getBoundingClientRect();
        var to=body.scrollTop+(nr.top-br.top)-body.clientHeight/2+nr.height/2;
        try{ body.scrollTo({top:Math.max(0,to),behavior:'smooth'}); }catch(e){ body.scrollTop=Math.max(0,to); }
      }
    }
  }
  var lyObs=null, lyRaf=0;
  function lyWatchStart(){
    lyWatchStop();
    var a=panelEl(); if(!a || typeof MutationObserver!=='function') return;
    try{
      lyObs=new MutationObserver(function(){
        if(lyRaf) return;
        lyRaf=requestAnimationFrame(function(){
          lyRaf=0;
          try{ if(panelShown && panelKind==='lyrics' && pvNodes.length){ var ls=lyricLines(); if(ls.length===pvNodes.length) lyApplyAct(ls,ls.length); } }catch(e){}
        });
      });
      lyObs.observe(a,{attributes:true,attributeFilter:['class'],subtree:true});
    }catch(e){ lyObs=null; }
  }
  function lyWatchStop(){ try{ if(lyObs) lyObs.disconnect(); }catch(e){} lyObs=null; }
  function playQueueRow(gi,ri){
    var q=document.getElementById('queue-panel'); if(!q) return;
    var gs=q.querySelectorAll('ul[role="treegrid"]'); if(!gs[gi]) return;
    var row=gs[gi].querySelectorAll('li[role="row"]')[ri]; if(!row) return;
    var bt=row.querySelector('[role="button"]')||row;
    fireMouse(bt,'mousedown'); fireMouse(bt,'mouseup'); fireMouse(bt,'click'); fireMouse(bt,'dblclick');
    log('キューの曲を再生 '+gi+'-'+ri);
  }
  function renderQueue(body){
    var q=document.getElementById('queue-panel');
    if(!q){
      var m='次に再生の一覧を読み込み中…'; if(Date.now()-panelT0>3000) m+=pvDiag();
      var s0='QM|'+m; if(s0===pvSig) return; pvSig=s0; pvMsg(body,m); return;
    }
    var gs=q.querySelectorAll('ul[role="treegrid"]'), data=[], sig='Q|';
    for(var gi=0;gi<gs.length;gi++){
      var rows=gs[gi].querySelectorAll('li[role="row"]'), list=[];
      for(var ri=0;ri<rows.length;ri++){
        var te=rows[ri].querySelector('[id^="listrow-title"]'), se=rows[ri].querySelector('[id^="listrow-subtitle"]'), im=rows[ri].querySelector('img');
        var o={t:te?String(te.textContent||'').trim():'', s:se?String(se.textContent||'').trim():'', i:im?(im.currentSrc||im.src||''):''};
        list.push(o); sig+=o.t+'/'+o.s+'/'+o.i.slice(-12)+';';
      }
      data.push({l:String(gs[gi].getAttribute('aria-label')||''),r:list}); sig+='#'+gi;
    }
    if(sig===pvSig) return;
    pvSig=sig; body.textContent='';
    var total=0;
    for(var g=0;g<data.length;g++){
      if(!data[g].r.length) continue;
      var h=document.createElement('h3'); h.textContent=data[g].l; body.appendChild(h);
      for(var r=0;r<data[g].r.length;r++){
        (function(gi2,ri2,o,playing){
          var row=document.createElement('div'); row.className='qr'+(playing?' on':'');
          var img=document.createElement('img'); if(o.i) img.src=o.i; row.appendChild(img);
          var tx=document.createElement('div'); tx.className='tx';
          var t=document.createElement('div'); t.className='t'; t.textContent=o.t; tx.appendChild(t);
          var s=document.createElement('div'); s.className='s'; s.textContent=o.s; tx.appendChild(s);
          row.appendChild(tx);
          row.addEventListener('click',function(){ playQueueRow(gi2,ri2); });
          body.appendChild(row); total++;
        })(g,r,data[g].r[r],/再生中/.test(data[g].l));
      }
    }
    if(!total) pvMsg(body,'再生待ちの曲はありません。');
  }
  function panelTick(){
    if(panelEl()) panelReveal();
    if(!panelShown) return;
    var body=pvBody(); if(!body) return;
    if(!panelWant(panelKind)){
      // 目的の右パネルが開いていないとき、ボタンを押して開く(最大3回)
      if(panelClicks<3 && Date.now()-panelClickAt>1300){
        var seq=(panelKind==='queue')?[queueBtn,queueBtn,queueBtn]:[npvBtn,lyricsBtn,npvBtn];
        var b=seq[panelClicks]();
        panelClickAt=Date.now(); panelClicks++;
        if(b){ pressBtn(b); log('右パネルを開く操作 '+panelKind+' '+panelClicks+'回目'); }
        else log('右パネルを開くボタンが見つかりません '+panelKind+' '+panelClicks+'回目');
      }
    }
    if(panelKind==='queue') renderQueue(body); else { panelReveal(); renderLyrics(body); if(!lyObs && pvNodes.length) lyWatchStart(); }
  }
  // 再生中の曲のメニュー(「･･･」)を開く。右パネル(次に再生)の「再生中」の行の「･･･」を押す
  function playingMoreBtn(){
    var q=document.getElementById('queue-panel');
    if(q){
      var gs=q.querySelectorAll('ul[role="treegrid"]');
      for(var i=0;i<gs.length;i++){
        if(/再生中|now playing/i.test(String(gs[i].getAttribute('aria-label')||''))){
          var b=gs[i].querySelector('[data-testid="more-button"]'); if(b) return b;
        }
      }
    }
    var a=panelEl();
    if(a){ var b2=a.querySelector('[data-testid="more-button"]'); if(b2) return b2; }
    return null;
  }
  // 再生中の曲のメニュー(「･･･」)を、アプリ側の再生画面の中で出す。
  // Spotify 本体のメニューを(見えない状態で)開いて、項目の文字を読み取り、アプリ側の一覧に渡す。
  // 一覧で項目を選ぶと、本体のメニューの同じ項目を押す。「›」付きの項目は、続きのメニューをもう一度一覧にする。
  var tmItems=[], tmSig='', tmBtn=null, tmActive=false;
  function menuPush(obj){
    if(obj && (obj.done || obj.fail)) tmActive=false;
    try{ if(window.NarraSpPlayer && window.NarraSpPlayer.state) window.NarraSpPlayer.state(JSON.stringify({menu:obj})); }catch(e){}
  }
  function visMenus(){
    var ms=document.querySelectorAll('[role="menu"],#context-menu'), out=[];
    for(var i=0;i<ms.length;i++){ var r=ms[i].getBoundingClientRect(); if(r.width>0 && r.height>0) out.push(ms[i]); }
    // 入れ子になっているときは、内側だけにする
    return out.filter(function(e){
      for(var j=0;j<out.length;j++){ if(out[j]!==e && e.contains(out[j])) return false; }
      return true;
    });
  }
  // 項目の文字(1行目だけ。ショートカットのキー表示などは除く)
  function itemLabel(it){
    var t=String(it.innerText||it.textContent||'').split('\n');
    for(var i=0;i<t.length;i++){ var x=t[i].trim(); if(x) return x.slice(0,80); }
    return '';
  }
  function menuItemsOf(m){
    var its=m.querySelectorAll('[role="menuitem"],[role="menuitemcheckbox"],[role="menuitemradio"]'), out=[], i;
    if(!its.length) its=m.querySelectorAll('button,a[href],[tabindex="0"],[tabindex="-1"]');
    var arr=[];
    for(i=0;i<its.length;i++){ if(itemLabel(its[i])) arr.push(its[i]); }
    // 入れ子のときは、内側の項目を残す
    for(i=0;i<arr.length;i++){
      var inner=false;
      for(var j=0;j<arr.length;j++){ if(j!==i && arr[i].contains(arr[j])){ inner=true; break; } }
      if(!inner) out.push(arr[i]);
    }
    return out;
  }
  function menuSigOf(its){
    var a=[]; for(var i=0;i<its.length;i++) a.push(itemLabel(its[i]).slice(0,40));
    return a.join('|');
  }
  function menuSend(m){
    var its=menuItemsOf(m), arr=[];
    for(var i=0;i<its.length;i++){
      var it=its[i];
      var sub=(it.getAttribute('aria-haspopup') || it.hasAttribute('aria-expanded'))?1:0;
      arr.push({t:itemLabel(it),s:sub});
    }
    tmItems=its; tmSig=menuSigOf(its);
    menuPush({items:arr});
    log('メニューの項目を読み取り '+arr.length+'件');
  }
  window.__narraTrackMenu=function(){
    var tries=0;
    tmBtn=null; tmActive=true;
    setTimeout(function(){ tmActive=false; },30000);
    (function step(){
      try{
        var ms=visMenus();
        for(var i=ms.length-1;i>=0;i--){ if(menuItemsOf(ms[i]).length){ menuSend(ms[i]); return; } }
        if(!tmBtn || tries===0){
          var b=playingMoreBtn();
          if(b){
            tmBtn=b;
            var x=Math.max(8,(window.innerWidth||480)-40), y=96;
            b.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window,clientX:x,clientY:y,button:0}));
            log('再生中の曲のメニューを開いた');
          } else if(tries===0){ var qb=queueBtn(); if(qb) pressBtn(qb); }
        }
      }catch(e){}
      if(++tries<10) setTimeout(step,400);
      else { tmBtn=null; log('再生中の曲のメニューを読み取れません'); menuPush({fail:true}); }
    })();
  };
  window.__narraMenuPick=function(idx){
    try{
      var it=tmItems[idx];
      if(!it){ menuPush({done:true}); return; }
      var p0=barePath(), before=visMenus();
      fireMouse(it,'mouseover'); fireMouse(it,'mousedown'); fireMouse(it,'mouseup'); fireMouse(it,'click');
      setTimeout(function(){
        try{
          var after=visMenus(), newest=null, i;
          for(i=0;i<after.length;i++){ if(before.indexOf(after[i])<0 && menuItemsOf(after[i]).length) newest=after[i]; }
          if(!newest && after.length){
            var last=after[after.length-1];
            if(menuItemsOf(last).length && menuSigOf(menuItemsOf(last))!==tmSig) newest=last;
          }
          if(newest){ menuSend(newest); return; }
          menuPush({done:true,nav:(barePath()!==p0)});
          log('メニューの項目を実行 '+idx);
        }catch(e){ menuPush({done:true}); }
      },700);
    }catch(e){ menuPush({done:true}); }
  };
  window.__narraMenuCancel=function(){
    tmActive=false;
    try{
      var ev=function(t){ return new KeyboardEvent(t,{key:'Escape',code:'Escape',keyCode:27,which:27,bubbles:true,cancelable:true}); };
      var ms=visMenus();
      for(var i=0;i<ms.length;i++){ ms[i].dispatchEvent(ev('keydown')); ms[i].dispatchEvent(ev('keyup')); }
      document.dispatchEvent(ev('keydown')); document.dispatchEvent(ev('keyup'));
      setTimeout(function(){
        try{
          if(visMenus().length){
            var d=document.documentElement;
            fireMouse(d,'mousedown'); fireMouse(d,'mouseup'); fireMouse(d,'click');
          }
        }catch(e){}
      },300);
      log('メニューを閉じた');
    }catch(e){}
  };
  // ---- 「･･･」などで出るメニューを、大きな独自の窓で出す ----
  // Spotify 本体のメニュー(#context-menu)は見えなくして(開いたまま)、項目の文字を読み取り、
  // 大きな窓(画面の下から出る形)に作り直す。項目を押すと、本体のメニューの同じ項目を押す。
  var ctxOpen=false, ctxPicking=false, ctxItems=[], ctxSigS='', ctxEl=null, ctxSuppress=0;
  function ctxBuild(){
    if(ctxEl && document.body.contains(ctxEl)) return ctxEl;
    var d=document.createElement('div'); d.id='narra-ctx';
    d.innerHTML='<div class="bd"></div><div class="sheet"></div>';
    document.body.appendChild(d); ctxEl=d; return d;
  }
  function ctxRender(m){
    var its=menuItemsOf(m); if(!its.length) return false;
    var box=ctxBuild(), sheet=box.querySelector('.sheet');
    sheet.textContent='';
    for(var i=0;i<its.length;i++){
      var it=its[i], row=document.createElement('div'); row.className='it'; row.setAttribute('data-i',String(i));
      var t=document.createElement('span'); t.className='t'; t.textContent=itemLabel(it); row.appendChild(t);
      if(it.getAttribute('aria-haspopup') || it.hasAttribute('aria-expanded')){ var s=document.createElement('span'); s.className='s'; s.textContent='›'; row.appendChild(s); }
      sheet.appendChild(row);
    }
    ctxItems=its; ctxSigS=menuSigOf(its); ctxOpen=true;
    document.documentElement.classList.add('narra-ctx-on');
    log('メニューを大きな窓で表示 '+its.length+'件');
    return true;
  }
  function ctxClose(){
    ctxOpen=false; ctxItems=[];
    document.documentElement.classList.remove('narra-ctx-on');
  }
  function visMenusAll(){ return visMenus(); }
  function ctxWatch(){
    if(tmActive || ctxPicking) return;
    var m=document.getElementById('context-menu'), vis=false;
    if(m){ var r=m.getBoundingClientRect(); vis=(r.width>0 && r.height>0); }
    if(!vis){ if(ctxOpen) ctxClose(); return; }
    if(!ctxOpen && Date.now()>ctxSuppress){ ctxRender(m); }
  }
  function ctxPick(idx){
    var it=ctxItems[idx]; if(!it) return;
    ctxPicking=true;
    var before=visMenusAll(), sig0=ctxSigS;
    fireMouse(it,'mouseover'); fireMouse(it,'mousedown'); fireMouse(it,'mouseup'); fireMouse(it,'click');
    setTimeout(function(){
      ctxPicking=false;
      try{
        var after=visMenusAll(), newest=null, i;
        for(i=0;i<after.length;i++){ if(before.indexOf(after[i])<0 && menuItemsOf(after[i]).length) newest=after[i]; }
        if(newest){ newest.classList.add('narra-ctx-hide'); ctxRender(newest); return; }
        var m=document.getElementById('context-menu');
        if(m){
          var r=m.getBoundingClientRect();
          if(r.width>0 && r.height>0){
            var its=menuItemsOf(m);
            if(its.length && menuSigOf(its)!==sig0){ ctxRender(m); return; }
          }
        }
      }catch(e){}
      ctxClose();
    },700);
  }
  function ctxCancel(){
    ctxClose(); ctxSuppress=Date.now()+1500;
    try{ window.__narraMenuCancel(); }catch(e){}
  }
  // 窓の中の操作は、Spotify 本体の「メニューの外を押した」という検出に届かないようにして、ここで処理する
  ['pointerdown','pointerup','mousedown','mouseup','touchstart','touchend','click'].forEach(function(type){
    window.addEventListener(type,function(e){
      try{
        var tg=e.target; if(!tg || !tg.closest) return;
        if(!tg.closest('#narra-ctx')) return;
        e.stopImmediatePropagation();
        if(type==='mousedown') e.preventDefault();
        if(type==='click'){
          var row=tg.closest('.it');
          if(row){ ctxPick(parseInt(row.getAttribute('data-i'),10)); }
          else if(tg.closest('.bd')){ ctxCancel(); }
        }
      }catch(err){}
    },true);
  });
  setInterval(function(){ try{ ctxWatch(); }catch(e){} },150);
  // 歌詞の強調は、100ミリ秒ごとにも確認する(変化の検知が遅れないように)
  setInterval(function(){
    try{ if(panelShown && panelKind==='lyrics' && pvNodes.length){ var ls=lyricLines(); if(ls.length===pvNodes.length) lyApplyAct(ls,ls.length); } }catch(e){}
  },100);

  function panelOff(){
    lyWatchStop();
    if(!panelShown) return;
    panelShown=false; pvSig=''; pvNodes=[]; pvAct='';
    document.documentElement.classList.remove('narra-pv-on');
    keepScreen(false);
    log('歌詞・プレイリストの表示を閉じた');
  }
  // kind: 'lyrics' = 歌詞 / 'queue' = プレイリスト(次に再生)
  window.__narraPanel=function(kind){
    try{
      panelShown=true; panelKind=(kind==='queue')?'queue':'lyrics'; pvSig=''; pvNodes=[]; pvAct=''; pvUserT=0;
      panelPath=barePath(); panelClicks=0; panelClickAt=0; panelT0=Date.now();
      var tt=document.getElementById('narra-panelttl'); if(tt) tt.textContent=(panelKind==='queue')?'プレイリスト':'歌詞';
      var body=pvBody(); if(body) pvMsg(body,(panelKind==='queue')?'次に再生の一覧を読み込み中…':'歌詞を読み込み中…');
      document.documentElement.classList.add('narra-pv-on');
      keepScreen(panelKind==='lyrics');
      lyWatchStop();
      panelTick();
      log('歌詞・プレイリストの表示を開いた '+panelKind);
    }catch(e){ log('表示エラー '+e); }
  };

  // ---- 画面下のタブとメニュー ----
  var bar=null, sheet=null, btns={};
  function mk(tag,cls,html){ var e=document.createElement(tag); if(cls) e.className=cls; if(html!=null) e.innerHTML=html; return e; }
  function build(){
    if(!document.body) return;
    if(bar && document.body.contains(bar)) return;
    bar=mk('div',null,null); bar.id='narra-tabbar';
    var defs=[['home','<svg viewBox="0 0 24 24" aria-hidden="true"><path class="hm-i" d="M12.5 3.247a1 1 0 0 0-1 0L4 7.577V20h4.5v-6a1 1 0 0 1 1-1h5a1 1 0 0 1 1 1v6H20V7.577zm-2-1.732a3 3 0 0 1 3 0l7.5 4.33a2 2 0 0 1 1 1.732V21a1 1 0 0 1-1 1h-6.5a1 1 0 0 1-1-1v-6h-3v6a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V7.577a2 2 0 0 1 1-1.732z"/><path class="hm-a" d="M13.5 1.515a3 3 0 0 0-3 0L3 5.845a2 2 0 0 0-1 1.732V21a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1v-5h4v5a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1V7.577a2 2 0 0 0-1-1.732z"/></svg>ホーム',function(){ go('/'); }],
              ['search','<svg viewBox="0 0 24 24" aria-hidden="true"><path class="sr-i" d="M10.533 1.27893C5.35215 1.27893 1.12598 5.41887 1.12598 10.5579C1.12598 15.697 5.35215 19.8369 10.533 19.8369C12.767 19.8369 14.8235 19.0671 16.4402 17.7794L20.7929 22.132C21.1834 22.5226 21.8166 22.5226 22.2071 22.132C22.5976 21.7415 22.5976 21.1083 22.2071 20.7178L17.8634 16.3741C19.1616 14.7849 19.94 12.7634 19.94 10.5579C19.94 5.41887 15.7138 1.27893 10.533 1.27893ZM3.12598 10.5579C3.12598 6.55226 6.42768 3.27893 10.533 3.27893C14.6383 3.27893 17.94 6.55226 17.94 10.5579C17.94 14.5636 14.6383 17.8369 10.533 17.8369C6.42768 17.8369 3.12598 14.5636 3.12598 10.5579Z"/><path class="sr-a" d="M15.356 10.558c0 2.623-2.16 4.75-4.823 4.75s-4.824-2.127-4.824-4.75 2.16-4.75 4.824-4.75 4.823 2.127 4.823 4.75"/><path class="sr-a" d="M1.126 10.558c0-5.14 4.226-9.28 9.407-9.28 5.18 0 9.407 4.14 9.407 9.28a9.16 9.16 0 0 1-2.077 5.816l4.344 4.344a1 1 0 0 1-1.414 1.414l-4.353-4.353a9.45 9.45 0 0 1-5.907 2.058c-5.18 0-9.407-4.14-9.407-9.28zm9.407-7.28c-4.105 0-7.407 3.274-7.407 7.28s3.302 7.279 7.407 7.279 7.407-3.273 7.407-7.28c0-4.005-3.302-7.278-7.407-7.278z"/></svg>検索',function(){ go('/search'); }],
              ['lib','<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14.5 2.134a1 1 0 0 1 1 0l6 3.464a1 1 0 0 1 .5.866V21a1 1 0 0 1-1 1h-6a1 1 0 0 1-1-1V3a1 1 0 0 1 .5-.866M16 4.732V20h4V7.041zM3 22a1 1 0 0 1-1-1V3a1 1 0 0 1 2 0v18a1 1 0 0 1-1 1m6 0a1 1 0 0 1-1-1V3a1 1 0 0 1 2 0v18a1 1 0 0 1-1 1"/></svg>マイライブラリ',function(){ go('/collection/playlists'); }],
              ['more','<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg>その他',function(){ toggleSheet(); }]];
    defs.forEach(function(d){
      var b=mk('button',null,d[1]); b.type='button';
      b.addEventListener('click',function(ev){ ev.preventDefault(); if(d[0]!=='more'){ hideSheet(); panelOff(); } d[2](); });
      btns[d[0]]=b; bar.appendChild(b);
    });
    sheet=mk('div',null,null); sheet.id='narra-sheet';
    sheet.innerHTML='<div>スリープタイマー</div><div class="row"></div><div class="st"></div>';
    var row=sheet.querySelector('.row');
    [[15,'15分'],[30,'30分'],[60,'60分'],[0,'解除']].forEach(function(p){
      var b=mk('button',null,p[1]); b.type='button';
      b.addEventListener('click',function(){ sleepSet(p[0]); });
      row.appendChild(b);
    });
    stEl=sheet.querySelector('.st'); status();
    document.body.appendChild(sheet); document.body.appendChild(bar);
    var pv=mk('div',null,'<div id="narra-pvbar"><button type="button">‹ 戻る</button><span id="narra-panelttl"></span></div><div id="narra-pvbody"></div>'); pv.id='narra-pv';
    pv.querySelector('button').addEventListener('click',function(){
      panelOff();
      // 歌詞・プレイリストから「戻る」を押したときは、アプリ側の再生画面に戻る
      try{ if(window.NarraSpPlayer && window.NarraSpPlayer.open) window.NarraSpPlayer.open(); }catch(e){}
    });
    document.body.appendChild(pv);
    markActive();
""",
"""    log('下部タブを作成');
  }
  function toggleSheet(){ if(sheet) sheet.style.display=(sheet.style.display==='block')?'none':'block'; status(); }
  function hideSheet(){ if(sheet) sheet.style.display='none'; }
  // ---- 曲送り(次へ/前へ)した直後の、出だしの雑音を、ミュートする ----
  //  1) 「次へ」「前へ」を押したら、音量を下げる(フェードアウト)。muted は切り替えない
  //     (ミュートを解除した直後に、再生位置の進みが乱れるのが記録に出たため。聞こえない小ささ SK_LOW で鳴らし続ける)
  //  2) ミュート中は、Spotify 側が音量やミュートを書き換えても反映せず、値だけ覚えておく
  //  3) ミュート中に再生を始めた別の音声要素も、同じようにミュートする
  //  4) 新しい曲の再生位置が SK_POS 秒に達したら、SK_IN ミリ秒かけて音量を戻す(急に戻すと「プツッ」と鳴るため)
  //  自然に次の曲へ進むときは、何もしない(曲の頭が欠けるため)。
  var SK_POS=0.45, SK_IN=180, SK_MAX=3000, SK_LOW=0.0001;
  // 押した瞬間に音を一気に切ると、切れ目に雑音が乗ることがあるので、ボタンの処理を SK_FADE ミリ秒だけ待つ。0 にすると、待たずに実行する。
  var SK_FADE=70, skReplay=false, skRec=[], skRecT0=0, skRecOn=false;
  var SK_EVS=['pause','play','playing','seeking','seeked','ratechange','volumechange','emptied','loadstart','loadedmetadata','ended','waiting','stalled','abort'];
  // 曲送りの前後 2 秒間に、音声の要素で何が起きたかを記録する(雑音の原因をたどるため)
  function skRecAttach(el){
    if(el.__skRec) return; el.__skRec=1;
    SK_EVS.forEach(function(ev){
      try{
        el.addEventListener(ev,function(){
          if(!skRecOn) return;
          var t=Date.now()-skRecT0; if(t>2200 || skRec.length>=40) return;
          skRec.push('+'+t+'ms '+ev+' ct='+(+el.currentTime).toFixed(2)+' r='+el.playbackRate+' v='+(+skVol.get.call(el)).toFixed(2)+' m='+(el.muted?1:0)+' p='+(el.paused?1:0));
        },true);
      }catch(e){}
    });
  }
  function skRecStart(){
    skRec=[]; skRecT0=Date.now(); skRecOn=true;
    var a=skAll(); for(var i=0;i<a.length;i++) skRecAttach(a[i]);
    var pos=[], iv=setInterval(function(){
      var a=skAll();
      for(var k=0;k<a.length;k++){
        if(!a[k].paused){ pos.push((Date.now()-skRecT0)+':'+(+a[k].currentTime).toFixed(2)+'/'+(+skVol.get.call(a[k])).toFixed(2)); break; }
      }
      if(Date.now()-skRecT0>2200){ clearInterval(iv); log('再生位置の推移(ms:秒/音量) '+pos.join(' ')); }
    },50);
    setTimeout(function(){ skRecOn=false; log('曲送りの間のイベント('+skRec.length+'件) '+skRec.join(' | ')); },2300);
  }
  var skMedia=[], skHeld=[], skOn=false, skT=0, skTimer=0;
  // muted / volume の本来の書き込み口。曲送りの処理中(el.__sk がある間)は、ページ側の書き込みを保留する
  var skMut=Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype,'muted');
  var skVol=Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype,'volume');
  try{
    Object.defineProperty(HTMLMediaElement.prototype,'muted',{configurable:true,enumerable:true,
      get:skMut.get,
      set:function(v){ if(this.__sk){ this.__sk.m=!!v; return; } skMut.set.call(this,v); }});
    Object.defineProperty(HTMLMediaElement.prototype,'volume',{configurable:true,enumerable:true,
      get:function(){ return this.__sk ? this.__sk.v : skVol.get.call(this); },
      set:function(v){ if(this.__sk){ var n=+v; if(n>=0 && n<=1) this.__sk.v=n; return; } skVol.set.call(this,v); }});
  }catch(e){}
  // 本来の値を覚えて、この要素を曲送りの処理の管理下に置く
  function skTake(el){
    if(!el.__sk) el.__sk={v:skVol.get.call(el), m:skMut.get.call(el), iv:0};
    clearInterval(el.__sk.iv); el.__sk.iv=0;
  }
  // 覚えておいた値に戻して、管理を終える(広告の処理中なら、ミュートは広告側に任せる)
  function skGive(el){
    var s=el.__sk; if(!s) return;
    clearInterval(s.iv); delete el.__sk; el.__nsSkipMuted=false;
    try{ skVol.set.call(el,s.v); skMut.set.call(el, el.__nsSaved ? true : s.m); }catch(e){}
  }
  function skHold(el,isNew){
    try{
      if(el.__nsSaved || (!el.__sk && el.muted)) return;   // 広告の処理中のものと、もともとミュート中のものは除く
      skTake(el);
      skVol.set.call(el,Math.min(SK_LOW,el.__sk.v));
      for(var i=0;i<skHeld.length;i++){ if(skHeld[i].el===el) return; }
      skHeld.push({el:el,src:(el.currentSrc||el.src||''),ct:el.currentTime,last:-1,fresh:!!isNew,done:false});
      skRecAttach(el);
    }catch(e){}
  }
  try{
    var skOrigPlay=HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play=function(){
      try{ if(skMedia.indexOf(this)<0) skMedia.push(this); }catch(e){}
      if(skOn) skHold(this,true);
      return skOrigPlay.apply(this,arguments);
    };
  }catch(e){}
  function skAll(){
    var out=skMedia.slice(), d=document.querySelectorAll('audio,video');
    for(var i=0;i<d.length;i++){ if(out.indexOf(d[i])<0) out.push(d[i]); }
    return out;
  }
  function skFadeIn(el){
    var s=el.__sk; if(!s) return;
    if(el.paused || el.__nsSaved || s.m || SK_IN<=0){ skGive(el); return; }
    var t0=Date.now();
    s.iv=setInterval(function(){
      var r=(Date.now()-t0)/SK_IN;
      if(r>=1 || el.__nsSaved){ skGive(el); return; }
      try{ skVol.set.call(el,s.v*Math.max(r,0)); }catch(e){ skGive(el); }
    },15);
  }
  function skRelease(why){
    var held=skHeld;
    skHeld=[]; skOn=false; clearInterval(skTimer); skTimer=0;
    for(var i=0;i<held.length;i++){ try{ skFadeIn(held[i].el); }catch(e){ skGive(held[i].el); } }
    log('曲送りのミュートを解除('+why+') '+(Date.now()-skT)+'ms 要素'+held.length+'個');
  }
  function skPoll(){
    try{
      var ready=false, waiting=false;
      for(var i=0;i<skHeld.length;i++){
        var m=skHeld[i], el=m.el, ct=el.currentTime;
        // 新しい曲になったか: 音源が変わった、または再生位置が巻き戻った
        if(!m.fresh && ((el.currentSrc||el.src||'')!==m.src || ct<m.ct-0.15)) m.fresh=true;
        // 実際に再生が進んでいることも確かめる
        if(m.fresh && !el.paused && !el.seeking && el.readyState>=2 && ct>=SK_POS && m.last>=0 && ct>m.last) m.done=true;
        m.last=m.fresh?ct:-1;
        if(m.done) ready=true; else if(!el.paused) waiting=true;
      }
      if(ready && !waiting){ skRelease('新しい曲が'+SK_POS+'秒に到達'); return; }
      if(Date.now()-skT>SK_MAX){ skRelease('時間切れ'); return; }
    }catch(e){ skRelease('エラー'); }
  }
  function skStart(){
    skT=Date.now(); skOn=true;
    var i;
    for(i=0;i<skHeld.length;i++){   // 連続して押したときは、音を戻さずに待ち直す
      var m=skHeld[i];
      m.src=(m.el.currentSrc||m.el.src||''); m.ct=m.el.currentTime; m.last=-1; m.fresh=false; m.done=false;
    }
    var all=skAll();
    for(i=0;i<all.length;i++){ if(!all[i].paused || all[i].__sk) skHold(all[i],false); }
    log('曲送り: ミュート開始 '+skHeld.length+'個');
    clearInterval(skTimer); skTimer=setInterval(skPoll,30);
  }
  function skFadeThenClick(btn){
    var pl=[], all=skAll(), i;
    for(i=0;i<all.length;i++){
      var el=all[i];
      try{
        if(!el.paused && !el.muted && !el.__nsSaved){
          var from=skVol.get.call(el);   // 音を戻している途中なら、今の音量から下げる
          skTake(el); pl.push({el:el,from:from});
        }
      }catch(e){}
    }
    skRecStart();
    var replay=function(){ skReplay=true; try{ btn.click(); }catch(e){} skReplay=false; };
    if(!pl.length || SK_FADE<=0){ replay(); return; }
    var steps=7, n=0;
    var iv=setInterval(function(){
      n++;
      for(var k=0;k<pl.length;k++){ try{ skVol.set.call(pl[k].el,Math.max(Math.min(SK_LOW,pl[k].from),pl[k].from*(1-n/steps))); }catch(e){} }
      if(n>=steps){
        clearInterval(iv); replay();
        for(var j=0;j<pl.length;j++){   // ミュートの対象にならなかったもの(広告に切り替わった等)は、元に戻す
          if(!skHeld.some(function(h){ return h.el===pl[j].el; })) skGive(pl[j].el);
        }
      }
    },Math.max(5,Math.round(SK_FADE/steps)));
  }
  document.addEventListener('click',function(e){
    try{
      var t=e.target; if(!t || !t.closest) return;
      var b=t.closest('[data-testid="control-button-skip-forward"],[data-testid="control-button-skip-back"]');
      if(!b) return;
      if(skReplay){ skStart(); return; }          // やり直しのクリック: ミュートを開始して、そのまま通す
      if(SK_FADE>0){ e.stopImmediatePropagation(); e.preventDefault(); skFadeThenClick(b); return; }
      skRecStart(); skStart();
    }catch(er){}
  },true);

  // キーボードが出て、画面の高さが縮んだかを調べる
  var kbMaxH=0, kbW=0, kbOn=false;
  function kbCheck(){
    var h=window.innerHeight||0, w=window.innerWidth||0;
    if(w!==kbW){ kbW=w; kbMaxH=h; } else if(h>kbMaxH) kbMaxH=h;
    var on=(kbMaxH-h)>150;
    if(on!==kbOn){
      kbOn=on;
      document.documentElement.classList.toggle('narra-kb',on);
      log('キーボード '+(on?'表示':'非表示')+' 高さ'+h+'/'+kbMaxH);
    }
  }
  window.addEventListener('resize',function(){ try{ kbCheck(); }catch(e){} });
  function barePath(){
    var p=location.pathname||'/';
    if(p.indexOf('/intl-')===0){ var i=p.indexOf('/',1); p=(i>0)?p.substring(i):'/'; }
    return p;
  }
  var srBox=null, srInp=null, srT=null, srTypeT=0, srEnter=false, srTouchT=0;
  document.addEventListener('touchstart',function(){ srTouchT=Date.now(); },true);
  function doSearch(){
    var q=srInp.value.trim();
    go(q ? '/search/'+encodeURIComponent(q) : '/search');
  }
  // 検索の入力中は、Spotify 側のプログラムが別の部品にフォーカスを移そうとしても、無視する
  // (ページの切り替えのたびに、Spotify が自分の検索欄へフォーカスを移して、キーボードが閉じてしまうため)
  var focusGuardLog=0;
  try{
    var origFocus=HTMLElement.prototype.focus;
    HTMLElement.prototype.focus=function(){
      try{
        if(srInp && srBox && document.activeElement===srInp && this!==srInp && srBox.style.display!=='none'){
          if(focusGuardLog<5){ focusGuardLog++; log('検索入力中のフォーカス移動を無視'); }
          return;
        }
      }catch(e){}
      return origFocus.apply(this,arguments);
    };
    // Spotify 側のプログラムが、入力中の検索欄に blur() をかけて、キーボードが閉じるのも防ぐ
    var origBlur=HTMLElement.prototype.blur;
    HTMLElement.prototype.blur=function(){
      try{
        if(srInp && this===srInp && !srEnter && Date.now()-srTypeT<4000){
          if(focusGuardLog<8){ focusGuardLog++; log('検索入力中の blur を無視'); }
          return;
        }
      }catch(e){}
      return origBlur.apply(this,arguments);
    };
  }catch(e){}
  function buildSearch(){
    if(!document.body) return;
    if(srBox && document.body.contains(srBox)) return;
    srBox=document.createElement('div'); srBox.id='narra-search';
    var pill=document.createElement('div'); pill.className='pill';
    pill.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10.533 1.27893C5.35215 1.27893 1.12598 5.41887 1.12598 10.5579C1.12598 15.697 5.35215 19.8369 10.533 19.8369C12.767 19.8369 14.8235 19.0671 16.4402 17.7794L20.7929 22.132C21.1834 22.5226 21.8166 22.5226 22.2071 22.132C22.5976 21.7415 22.5976 21.1083 22.2071 20.7178L17.8634 16.3741C19.1616 14.7849 19.94 12.7634 19.94 10.5579C19.94 5.41887 15.7138 1.27893 10.533 1.27893ZM3.12598 10.5579C3.12598 6.55226 6.42768 3.27893 10.533 3.27893C14.6383 3.27893 17.94 6.55226 17.94 10.5579C17.94 14.5636 14.6383 17.8369 10.533 17.8369C6.42768 17.8369 3.12598 14.5636 3.12598 10.5579Z"/></svg>';
    srInp=document.createElement('input');
    srInp.type='search'; srInp.placeholder='何を再生したいですか？'; srInp.autocomplete='off';
    srInp.setAttribute('enterkeyhint','search');
    pill.appendChild(srInp); srBox.appendChild(pill); document.body.appendChild(srBox);
    srInp.addEventListener('input',function(){
      clearTimeout(srT); srT=setTimeout(doSearch,600);
      srTypeT=Date.now();
    });
    srInp.addEventListener('blur',function(){
      // 入力中(直前1.5秒以内に入力あり)に、勝手にフォーカスが外れたときは、戻す
      if(Date.now()-srTypeT<1500 && !srEnter && Date.now()-srTouchT>600){
        setTimeout(function(){ try{ if(document.activeElement!==srInp && Date.now()-srTypeT<2500) srInp.focus(); }catch(e){} },60);
      }
    });
    srInp.addEventListener('keydown',function(ev){ if(ev.key==='Enter'){ srEnter=true; clearTimeout(srT); doSearch(); srInp.blur(); setTimeout(function(){ srEnter=false; },300); } });
  }
  function syncSearch(){
    var on=barePath().indexOf('/search')===0;
    if(srBox) srBox.style.display=on?'flex':'none';
    document.documentElement.style.setProperty('--narra-top-h',on?'56px':'0px');
    if(on && srInp && document.activeElement!==srInp){
      var p=barePath(), seg=(p.indexOf('/search/')===0)?p.substring(8).split('/')[0]:'', v=seg;
      try{ v=decodeURIComponent(seg); }catch(e){}
      if(srInp.value!==v) srInp.value=v;
    }
  }
  function markActive(){
    var p=barePath(), k='home';
    if(p.indexOf('/search')===0) k='search'; else if(p.indexOf('/collection')===0) k='lib';
    for(var n in btns){ btns[n].className=(n===k)?'on':''; }
  }
  document.addEventListener('DOMContentLoaded',build);
  setInterval(function(){ try{ addStyle(); build(); buildSearch(); syncSearch(); markActive(); if(panelShown && barePath()!==panelPath) panelOff(); if(sheet && sheet.style.display==='block') status(); }catch(e){} },800);

  // ---- ミニプレーヤーの整形(構造から左・中央・右を見つけて、目印の class を付ける) ----
  function secs(t){
    var a=String(t||'').trim().split(':'), n=0;
    if(a.length<2 || a.length>3) return 0;
    for(var i=0;i<a.length;i++){ var v=parseInt(a[i],10); if(isNaN(v)) return 0; n=n*60+v; }
    return n;
  }
  var progEl=null, progDrag=false;
  function progFrac(ev){
    var r=progEl.getBoundingClientRect();
    return r.width>0 ? Math.max(0,Math.min(1,(ev.clientX-r.left)/r.width)) : 0;
  }
  function progShow(f){ var fill=progEl && progEl.firstChild; if(fill) fill.style.width=(f*100)+'%'; }
  function arrange(){
    var npb=document.querySelector('[data-testid="now-playing-bar"]');
    if(!npb) return;
    var w=npb.querySelector('[data-testid^="now-playing-widget"]');
    var ctl=npb.querySelector('[data-testid="player-controls"]');
    if(w && ctl && !npb.__narraArr){
      var mid=ctl;
      while(mid.parentElement && mid.parentElement!==npb && !mid.parentElement.contains(w)) mid=mid.parentElement;
      var row=mid.parentElement;
      if(row && row.contains(w)){
        var left=w;
        while(left.parentElement && left.parentElement!==row) left=left.parentElement;
        if(left.parentElement===row && left!==mid){
          npb.__narraArr=true;
          row.classList.add('narra-row'); left.classList.add('narra-left'); mid.classList.add('narra-mid');
          for(var i=0;i<row.children.length;i++){ var c=row.children[i]; if(c!==left && c!==mid) c.classList.add('narra-right'); }
          log('ミニプレーヤーの構造を認識(子要素'+row.children.length+'個)');
        }
      }
    }
    if(!npb.__narraRectLog){
      npb.__narraRectLog=true;
      setTimeout(function(){
        try{
          var r=npb.getBoundingClientRect(), c=getComputedStyle(npb), m=npb.querySelector('.narra-mid'), mr=m?m.getBoundingClientRect():null;
          log('再生バー位置 '+Math.round(r.left)+','+Math.round(r.top)+' '+Math.round(r.width)+'x'+Math.round(r.height)+' position='+c.position+' 中央操作部='+(mr?Math.round(mr.width)+'x'+Math.round(mr.height):'なし'));
        }catch(e){}
      },2500);
    }
    if(!progEl || !npb.contains(progEl)){
      progEl=document.createElement('div'); progEl.id='narra-prog'; progEl.innerHTML='<i></i>'; npb.appendChild(progEl);
      progEl.addEventListener('pointerdown',function(ev){
        progDrag=true;
        try{ progEl.setPointerCapture(ev.pointerId); }catch(x){}
        progShow(progFrac(ev)); ev.preventDefault(); ev.stopPropagation();
      });
      progEl.addEventListener('pointermove',function(ev){ if(progDrag){ progShow(progFrac(ev)); ev.preventDefault(); } });
      progEl.addEventListener('pointerup',function(ev){
        if(!progDrag) return;
        progDrag=false;
        var f=progFrac(ev); progShow(f);
        if(window.__narraSp && window.__narraSp.cmd) window.__narraSp.cmd('seek',f);
        ev.preventDefault(); ev.stopPropagation();
      });
      progEl.addEventListener('pointercancel',function(){ progDrag=false; });
    }
    var pos=npb.querySelector('[data-testid="playback-position"]'), dur=npb.querySelector('[data-testid="playback-duration"]');
    var d=secs(dur && dur.textContent), pp=secs(pos && pos.textContent);
    var fill=progEl.firstChild;
    if(fill && !progDrag) fill.style.width=(d>0 ? Math.min(100,Math.max(0,pp/d*100)) : 0)+'%';
  }
  // ---- 画面全体を、上バー・本体・再生バーの縦1列に作り直す(部品名に頼らず、共通の親を探す) ----
  function lca(a,b){ var p=a; while(p && !p.contains(b)) p=p.parentElement; return p; }
  function put(el,k,v){ el.style.setProperty(k,v,'important'); }
  var boxLogged=false;
  function fixGrid(){
    var gn=document.querySelector('#global-nav-bar,[data-testid=\"global-nav-bar\"]');
    var mn=document.querySelector('main');
    var np=document.querySelector('[data-testid=\"now-playing-bar\"]');
    var keys=[gn,mn].filter(function(x){ return x; });
    if(keys.length<2) return;
    var box=keys[0];
    for(var i=1;i<keys.length && box;i++) box=lca(box,keys[i]);
    if(!box || box===document.body || box===document.documentElement) return;
    put(box,'position','fixed'); put(box,'left','0'); put(box,'top','var(--narra-top-h,0px)'); put(box,'right','0');
    put(box,'bottom',kbOn?'0px':'calc(var(--narra-tab-h) + env(safe-area-inset-bottom,0px) + 76px)');
    put(box,'width','auto'); put(box,'height','auto'); put(box,'min-width','0'); put(box,'max-width','none');
    put(box,'margin','0'); put(box,'display','grid'); put(box,'overflow','hidden');
    put(box,'grid-template-areas','none'); put(box,'grid-template-columns','minmax(0,1fr)');
    put(box,'grid-template-rows','minmax(0,1fr)');
    var rowMain=1;
    for(var k=0;k<box.children.length;k++){
      var c=box.children[k];
      if(c.id==='narra-tabbar' || c.id==='narra-sheet' || c.id==='narra-pv') continue;
      var row=0;
      if(gn && c.contains(gn) && !(mn && c.contains(mn))){ c.classList.add('narra-hide'); continue; }   // 上のバーは出さない
      if(mn && c.contains(mn)) row=rowMain;
      if(row){
        put(c,'grid-area','auto'); put(c,'grid-column','1'); put(c,'grid-row',String(row));
        put(c,'min-width','0'); put(c,'min-height','0'); put(c,'width','auto'); put(c,'max-width','none');
        put(c,'height','auto'); put(c,'max-height','100%'); put(c,'overflow','hidden');
        c.classList.remove('narra-hide');
      } else if(np && c.contains(np)){
        put(c,'display','contents');   // 再生バーを含む枠は、再生バーだけを残して場所を取らない
      } else {
        var pos=''; try{ pos=getComputedStyle(c).position; }catch(e){}
        if(pos!=='fixed' && pos!=='absolute' && !c.classList.contains('narra-hide')){
          c.classList.add('narra-hide');
          log('非表示: '+c.tagName.toLowerCase()+(c.id?'#'+c.id:'')+(c.getAttribute('data-testid')?'[t='+c.getAttribute('data-testid')+']':''));
        }
      }
    }
    if(!boxLogged){
      boxLogged=true;
      log('枠='+box.tagName.toLowerCase()+(box.id?'#'+box.id:'')+(box.getAttribute('data-testid')?'[t='+box.getAttribute('data-testid')+']':'')+' 子'+box.children.length+'個 上バー='+(gn?'有':'無')+' 本体='+(mn?'有':'無')+' 再生バー='+(np?'有':'無'));
    }
  }
  // ---- アーティストページ上部: 横長のアート画像は、丸いアイコン表示(ロゴと同じ見た目)に切り替える ----
  //  Spotify はアート画像を画面の裏に固定した層(background-image)に置いて、切って表示するため、
  //  幅によって見切れる。そこで、アートは隠して、同じ画像を丸いアイコンにして、名前の左に出す。
  //  ・もともとロゴ(アイコン)表示のアーティストは、そのまま。
  var artMod=[], artKey='', artRatio={}, avCache={};
  // アーティストの丸いアイコン用の正方形の画像は、Spotify の oEmbed(同じサイトの中の問い合わせ)から取る
  function artistId(){ var m=/\/artist\/([A-Za-z0-9]+)/.exec(location.pathname||''); return m?m[1]:''; }
  function fetchAvatar(id){
    if(!id || avCache[id]!==undefined) return;
    avCache[id]='';
    try{
      fetch('https://open.spotify.com/oembed?url='+encodeURIComponent('https://open.spotify.com/artist/'+id))
        .then(function(r){ return r.json(); })
        .then(function(j){ avCache[id]=(j && j.thumbnail_url)?String(j.thumbnail_url):'-'; log('アイコン画像を取得 '+(avCache[id]==='-'?'失敗':'成功')); })
        .catch(function(){ avCache[id]='-'; log('アイコン画像の取得に失敗'); });
    }catch(e){ avCache[id]='-'; }
  }
  function artPut(el,k,v){
    put(el,k,v);
    var m=el.__narraArt||(el.__narraArt={});
    if(!m[k]){ m[k]=1; artMod.push([el,k]); }
  }
  function artReset(){
    for(var i=0;i<artMod.length;i++){ try{ artMod[i][0].style.removeProperty(artMod[i][1]); delete artMod[i][0].__narraArt; }catch(e){} }
    artMod=[]; artKey='';
    var av=document.getElementById('narra-avatar'); if(av && av.parentNode) av.parentNode.removeChild(av);
  }
  function bgUrl(el,pseudo){
    var s='';
    try{ s=getComputedStyle(el,pseudo||null).backgroundImage||''; }catch(e){}
    var re=/url\(["']?([^"')]+)["']?\)/g, m, last='';
    while((m=re.exec(s))) last=m[1];
    return last;
  }
  function artFix(){
    var p=barePath();
    if(p.indexOf('/artist/')!==0){ if(artMod.length) artReset(); return; }
    var bg=document.querySelector('[data-testid="background-image"]');
    var hd=document.querySelector('[data-testid="entity-header"]');
    if(!bg || !hd) return;
    var url=bgUrl(bg,null);
    if(!url){ var im=bg.querySelector('img'); if(im) url=im.currentSrc||im.src||''; }
    if(!url || url.indexOf('data:')===0){ if(artMod.length) artReset(); return; }
    var rt=artRatio[url];
    if(rt===undefined){
      artRatio[url]=0;
      var img=new Image();
      img.onload=function(){ if(img.naturalWidth>0 && img.naturalHeight>0) artRatio[url]=img.naturalWidth/img.naturalHeight; else artRatio[url]=-1; };
      img.onerror=function(){ artRatio[url]=-1; };
      img.src=url;
      return;
    }
    if(!(rt>0)) return;
    if(rt<1.2){ if(artMod.length) artReset(); return; }   // 正方形などは、もともとアイコン用の画像なので、そのまま
    var av=document.getElementById('narra-avatar');
    var aid=artistId(); fetchAvatar(aid);
    var iconUrl=(aid && avCache[aid] && avCache[aid]!=='-')?avCache[aid]:'';
    var useUrl=iconUrl||url;
    var key=useUrl;
    if(key===artKey && av && av.parentNode===hd) return;
    if(artMod.length && key!==artKey && !iconUrl) artReset();
    artPut(hd,'position','relative');
    artPut(hd,'box-sizing','border-box');
    artPut(hd,'padding-left','160px');
    artPut(hd,'height','auto');
    artPut(hd,'min-height','176px');
    artPut(hd,'max-height','none');
    artPut(bg,'opacity','0');
    av=document.getElementById('narra-avatar');
    if(!av){ av=document.createElement('div'); av.id='narra-avatar'; }
    av.style.cssText='position:absolute;left:16px;top:50%;transform:translateY(-50%);width:128px;height:128px;border-radius:50%;background-repeat:no-repeat;background-size:cover;background-position:'+(iconUrl?'center':'center 30%')+';background-color:#2a2a2a;box-shadow:0 4px 60px rgba(0,0,0,.5);pointer-events:none;';
    av.style.backgroundImage='url("'+useUrl+'")';
    if(av.parentNode!==hd) hd.appendChild(av);
    artKey=key;
    log('アートを丸いアイコン表示に切り替え 比率'+rt.toFixed(2));
  }
  setInterval(function(){ try{ kbCheck(); }catch(e){} try{ arrange(); }catch(e){} try{ fixGrid(); }catch(e){} try{ artFix(); }catch(e){ log('アート処理エラー '+e); } try{ panelTick(); }catch(e){} },500);
  window.addEventListener('resize',function(){ try{ fixGrid(); }catch(e){} });

  // ---- 画面の構造の書き出し(CSS を合わせ直すための資料) ----
  window.__narraLayoutDump=function(){
    var out=[];
    try{
      var q=document.querySelectorAll('[data-testid],[id^="Desktop_"],nav,main,aside,footer,header,.Root__top-container');
      for(var i=0;i<q.length && out.length<150;i++){
""",
"""        var e=q[i], r=e.getBoundingClientRect(), d=0, p=e;
        while(p && p!==document.body && d<30){ p=p.parentElement; d++; }
        if(d>16) continue;
        if(e.closest && e.closest('#narra-tabbar,#narra-sheet')) continue;
        var cs=getComputedStyle(e);
        var tid=e.getAttribute('data-testid'), al=e.getAttribute('aria-label');
        out.push(e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+(tid?'[t='+tid+']':'')+(al?'[aria='+al.slice(0,20)+']':'')+' '+Math.round(r.left)+','+Math.round(r.top)+' '+Math.round(r.width)+'x'+Math.round(r.height)+(cs.display==='none'?' (非表示)':''));
      }
      var root=document.querySelector('.Root__top-container,[data-testid="root"]');
      out.unshift('viewport='+innerWidth+'x'+innerHeight+' root='+(root?getComputedStyle(root).gridTemplateColumns+' / '+getComputedStyle(root).gridTemplateAreas.slice(0,120):'なし')+' path='+location.pathname);
      out=out.concat(['--- 記録 ---'],logs);
    }catch(e){ out.push('err '+e); }
    return out.join('\n');
  };
  log('専用レイアウト 版v28 を開始 幅='+@@WIDTH@@);
}catch(e){}
})();
"""
    ).joinToString("")
}
