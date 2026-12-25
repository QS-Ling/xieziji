'use strict';
window.WorkbenchAccess=(()=>{
  let status={required:true,multi_ai:true,mine:false,occupied:false,account:null,active_ai_count:0,my_ai_count:0,active_accounts:[]},pending=false,ready=false,refreshEpoch=0,libraryLoaded=false;
  const panel=document.createElement('section');panel.className='workbench-access';panel.setAttribute('aria-label','AI 连接与共享工作台');panel.dataset.plotterSlot='workbench-access';
  panel.innerHTML='<div class="access-heading"><div><p class="eyebrow">YOUR WORKBENCH · MULTI-AI</p><h2>共享写字台，连接你的 AI。</h2><p id="accessStatus" role="status" aria-live="polite">正在检查工作台…</p></div><a class="secondary" href="/ai-help.html" target="_blank" rel="noopener">如何调用 AI ↗</a></div><div class="access-actions"><label id="accessAccountWrap">当前账户<input id="accessName" maxlength="40" placeholder="未检测到统一认证账户" autocomplete="nickname"></label><button id="claimWorkbench" class="primary" type="button" hidden>启用本账户 AI</button><button id="pairAI" class="primary" type="button">连接我的 AI</button><button id="releaseWorkbench" class="secondary" type="button" hidden>断开本账户 AI</button><button id="emergencyStop" class="danger" type="button">紧急停止机器</button></div><details id="joinWorkbench" hidden><summary>已在 AI 中领取？用网页配对码加入</summary><div class="access-actions"><label>网页配对码<input id="accessCode" maxlength="12" autocomplete="off" placeholder="输入 AI 提供的 12 位配对码"></label><button id="redeemWorkbench" class="secondary" type="button">加入我的工作台</button></div></details><div id="aiPairing" class="pairing-result" hidden><strong>把下面这段发给你的 AI</strong><textarea id="aiPairingPrompt" readonly rows="4" aria-label="AI 配对提示词"></textarea><button id="copyAIPrompt" class="secondary" type="button">复制配对提示词</button><p class="hint">配对码 5 分钟有效，仅能使用一次。可重复点击「连接我的 AI」同时接入多个 AI，各账户互不抢占。</p></div><p id="accessError" class="access-error" role="alert" hidden></p><p class="hint">已支持多账户与多 AI 并发协作编辑共享文档；断开本账户 AI 不影响他人与当前书写。</p>';
  document.querySelector('body > header').after(panel);
  const libraryPanel=document.createElement('section');
  libraryPanel.id='personalDocuments';
  libraryPanel.className='shared-docs-card';
  libraryPanel.dataset.plotterSlot='shared-documents';
  libraryPanel.setAttribute('aria-labelledby','sharedDocsTitle');
  libraryPanel.hidden=true;
  libraryPanel.innerHTML='<details class="shared-docs-details" open><summary class="shared-docs-summary"><div class="shared-docs-head"><span class="shared-docs-eyebrow">SHARED DOCUMENTS</span><div class="shared-docs-title-row"><strong id="sharedDocsTitle">本机共享文档库</strong><span id="sharedDocsCount" class="shared-docs-badge">加载中…</span></div><span class="shared-docs-sub">保存、切换或新建共享文档，所有成员与 AI 实时共用</span></div><span class="shared-docs-toggle">展开 / 收起</span></summary><div class="shared-docs-body"><div class="access-actions shared-docs-row"><label>保存当前文档为<input id="personalTitle" maxlength="80" placeholder="例如：数学题与解答"></label><button id="savePersonalDocument" class="primary" type="button">保存当前文档</button><button id="newPersonalDocument" class="secondary" type="button">新建空白文档</button></div><div class="access-actions shared-docs-row"><label>已保存的共享文档<select id="personalDocumentList" aria-label="本机共享文档"></select></label><button id="loadPersonalDocument" class="secondary" type="button">载入选中文档</button><button id="refreshPersonalDocuments" class="text-button" type="button">刷新列表</button></div><p class="hint">载入或新建前会自动备份已有正文。同一台机器的文档库、预览和书写进度对所有网页共享。</p></div></details>';
  panel.append(libraryPanel);
  const el=id=>document.getElementById(id);
  function storageKey(){return 'plotter.workbench.v1:'+((window.PLOTTER_API_BASE||location.origin).replace(/\/$/,''))+':'+controllerId;}
  function record(){try{return JSON.parse(localStorage.getItem(storageKey())||'{}');}catch{return {};}}
  function store(value){try{localStorage.setItem(storageKey(),JSON.stringify(value));}catch{throw new Error('浏览器无法保存使用凭证，请允许本站本地存储后重试');}}
  function headers(path=''){
    const saved=record(),result={};
    if(saved.profile_key)result['X-Workbench-Web']=saved.profile_key;
    if(path.startsWith('/api/workbench/')&&saved.key)result['X-Workbench-Key']=saved.key;
    return result;
  }
  function canEdit(){return ready;}
  function ownsSlot(){return ready&&(!!status.account||(status.mine&&status.role==='browser'));}
  function render(){
    if(!ready)return;
    const hasAccount=!!status.account;
    const mine=ownsSlot();
    libraryPanel.hidden=!status.required;
    const totalAi=status.active_ai_count||0;
    const myAi=status.my_ai_count||0;
    const acctList=(status.active_accounts||[]).join('、');
    if(!status.required){
      el('accessStatus').textContent='当前为兼容测试模式';
    }else if(hasAccount){
      el('accessStatus').textContent=totalAi>0
        ? `当前账户：${status.account} · 本账户已连 ${myAi} 个 AI（全站共 ${totalAi} 个：${acctList}）· 支持多 AI 共用`
        : `当前账户：${status.account} · 暂无已连 AI · 点击「连接我的 AI」即可接入（支持多 AI 共用）`;
      el('accessName').value=status.account;
      el('accessName').readOnly=true;
      el('accessName').disabled=false;
    }else{
      el('accessStatus').textContent=mine
        ? `已就绪 · ${status.owner_name||'当前用户'} · 本账户已连 ${myAi} 个 AI（全站共 ${totalAi} 个）`
        : '当前未检测到统一认证账户，可填写名称后启用 AI 连接';
      el('accessName').readOnly=false;
      el('accessName').disabled=pending;
    }
    el('claimWorkbench').hidden=hasAccount||mine;
    el('claimWorkbench').disabled=pending;
    el('pairAI').hidden=!mine;
    el('pairAI').disabled=pending;
    el('releaseWorkbench').hidden=!(mine&&myAi>0);
    el('releaseWorkbench').disabled=pending;
    el('joinWorkbench').hidden=hasAccount||mine;
    el('redeemWorkbench').disabled=pending;
    $('compose').inert=false;$('device').inert=false;$('paperView').inert=false;
    const reset=$('refreshInterface');if(reset)reset.disabled=false;
    window.dispatchEvent(new CustomEvent('plotter:workbench-status',{detail:{...status}}));
  }
  function clearView(){
    el('aiPairing').hidden=true;el('aiPairingPrompt').value='';
  }
  async function refresh(){
    const epoch=++refreshEpoch;
    const selected=controllerId,askedKey=record().key;
    const next=await api('/api/workbench/status');
    if(selected!==controllerId||epoch!==refreshEpoch)return;
    status=next;ready=true;
    if(!status.account&&askedKey&&record().key===askedKey&&!status.mine){store({...record(),key:''});clearView();}
    if(!status.account&&!el('accessName').value)el('accessName').value=record().name||'';
    render();
    if(!libraryLoaded&&status.required){libraryLoaded=true;refreshLibrary().catch(()=>{});}
  }
  async function perform(fn){
    if(pending)return;pending=true;el('accessError').hidden=true;render();
    try{await fn();}catch(error){el('accessError').textContent=error.message;el('accessError').hidden=false;}
    finally{pending=false;render();}
  }
  async function accept(result){
    if(result.role!=='browser')throw new Error('此码用于 AI，请让 AI 生成“网页配对码”后再加入');
    refreshEpoch++;
    const previous=record();store({...previous,key:result.key,profile_key:result.profile_key||previous.profile_key,name:result.owner_name});
    status=result;ready=true;clearView();render();
    if(!window.sharedWorkspace?.ready)await load();await refreshLibrary();
  }
  el('claimWorkbench').onclick=()=>perform(async()=>{
    const previous=record();
    await accept(await api('/api/workbench/claim',{name:el('accessName').value.trim(),profile_key:previous.profile_key||'',role:'browser'}));
  });
  el('redeemWorkbench').onclick=()=>perform(async()=>accept(await api('/api/workbench/redeem',{code:el('accessCode').value.trim(),kind:'browser'})));
  el('pairAI').onclick=()=>perform(async()=>{
    await window.sharedWorkspace?.save();
    const result=await api('/api/workbench/pair',{kind:'ai'});
    const base=(window.PLOTTER_API_BASE||location.origin).replace(/\/$/,'');
    el('aiPairingPrompt').value=`请使用写字机 MCP，连接业务服务 ${base}，调用 pair_workbench，controller="${controllerId}"，code="${result.code}"。当前网页设备为 ${profilePort||'default'}。连接后先读取当前文档；把我要求的内容写入，按预览调整。未经我要求不要改正文事实。`;
    el('aiPairing').hidden=false;
  });
  el('copyAIPrompt').onclick=()=>perform(async()=>{
    if(navigator.clipboard?.writeText)await navigator.clipboard.writeText(el('aiPairingPrompt').value);
    else{el('aiPairingPrompt').focus();el('aiPairingPrompt').select();if(!document.execCommand('copy'))throw new Error('请选中文本手动复制');}
    notice('配对提示词已复制');
  });
  el('releaseWorkbench').onclick=()=>perform(async()=>{
    await api('/api/workbench/release',{});
    if(!status.account)store({...record(),key:''});
    clearView();await refresh();
    notice('已断开本账户下的所有 AI 连接');
  });
  el('emergencyStop').onclick=()=>perform(async()=>{state=await api('/api/stop',{});renderState();notice('已请求终止机器动作，请等待停稳');});
  async function refreshLibrary(){
    if(!canEdit()||!status.required)return;
    const result=await api('/api/library'),select=el('personalDocumentList'),selected=select.value;
    select.replaceChildren();
    for(const item of result.documents){const option=document.createElement('option');option.value=item.id;option.textContent=item.title+' · '+new Date(item.saved_at*1000).toLocaleString();select.append(option);}
    if([...select.options].some(o=>o.value===selected))select.value=selected;
    el('loadPersonalDocument').disabled=!result.documents.length;
    const badge=el('sharedDocsCount');
    if(badge)badge.textContent=`共 ${result.documents.length} 份已保存`;
  }
  async function currentDocument(){await window.sharedWorkspace.save();return api('/api/workspaces/'+encodeURIComponent(profilePort||'default'));}
  el('savePersonalDocument').onclick=()=>perform(async()=>{
    const current=await currentDocument();await api('/api/library/save',{device:profilePort||'default',expected_revision:current.revision,title:el('personalTitle').value});
    await refreshLibrary();notice('已保存到本机共享文档');
  });
  async function switchDocument(path,extra={}){
    const current=await currentDocument();
    await api(path,{device:profilePort||'default',expected_revision:current.revision,...extra});
    window.sharedWorkspace.detach();await window.sharedWorkspace.open(profilePort);await refreshLibrary();
  }
  el('loadPersonalDocument').onclick=()=>perform(()=>switchDocument('/api/library/load',{id:el('personalDocumentList').value}));
  el('newPersonalDocument').onclick=()=>perform(()=>switchDocument('/api/library/new'));
  el('refreshPersonalDocuments').onclick=()=>perform(refreshLibrary);
  libraryPanel.querySelector('details').addEventListener('toggle',()=>{if(libraryPanel.querySelector('details').open)refreshLibrary().catch(error=>notice(error.message,true));});
  window.addEventListener('storage',event=>{if(event.key===storageKey())refresh().then(async()=>{if(canEdit()&&!window.sharedWorkspace?.ready)await load();}).catch(()=>{});});
  setInterval(()=>{if(ready)refresh().catch(error=>{el('accessError').textContent='工作台状态未同步：'+error.message;el('accessError').hidden=false;});},2500);
  window.PLOTTER_UI=Object.freeze({
    version:'1',
    slots:{
      header:document.querySelector('[data-plotter-slot="header"]'),
      headerMeta:document.querySelector('[data-plotter-slot="header-meta"]'),
      headerExtra:document.getElementById('headerExtraSlot'),
      shell:document.getElementById('pageShell'),
      workbenchAccess:panel,
      sharedDocuments:libraryPanel,
      footer:document.querySelector('[data-plotter-slot="footer"]'),
    },
    getWorkbenchStatus:()=>({...status}),
  });
  window.dispatchEvent(new CustomEvent('plotter:workbench-ready',{detail:{panel,libraryPanel}}));
  return {init:refresh,refresh,headers,render,get canEdit(){return canEdit();},get ownsSlot(){return ownsSlot();}};
})();
