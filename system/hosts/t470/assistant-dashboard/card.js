/* Read-only activity console. All assistant content is rendered as text. */
class AssistantActivityCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: 'open'});
    this.records = new Map();
    this.follow = true;
    this.expanded = new Set();
    this.shadowRoot.addEventListener('click', e => {
      const row = e.target.closest('[data-session]');
      if (row) { this.selected = row.dataset.session; this.follow = false; this.render(); }
      if (e.target.closest('[data-follow]')) { this.follow = true; this.render(); }
    });
    this.shadowRoot.addEventListener('toggle', e => {
      if (!e.target.dataset?.detail) return;
      if (e.target.open) this.expanded.add(e.target.dataset.detail);
      else this.expanded.delete(e.target.dataset.detail);
    }, true);
  }
  setConfig(config) { this.config = config; }
  getCardSize() { return 12; }
  set hass(hass) {
    this._hass = hass;
    this.connect();
    const status = JSON.stringify(this.satellites().map(s => [s.entity_id, s.state]));
    if (status !== this.status) { this.status = status; this.render(); }
  }
  connectedCallback() { this.connect(); this.render(); }
  disconnectedCallback() {
    this.generation = (this.generation || 0) + 1;
    this.unsubscribe?.(); this.unsubscribe = null; this.connection = null;
  }
  async connect() {
    if (!this.isConnected || !this._hass || this.connection === this._hass.connection) return;
    this.unsubscribe?.();
    this.connection = this._hass.connection;
    const generation = this.generation = (this.generation || 0) + 1;
    try {
      const unsub = await this.connection.subscribeMessage(event => {
        if (generation !== this.generation) return;
        if (event.initial) this.records.clear();
        for (const record of event.records) this.records.set(record.id, record);
        const latest = [...this.records.values()].sort((a,b) => a.updated.localeCompare(b.updated));
        for (const old of latest.slice(0, -20)) this.records.delete(old.id);
        this.error = null; this.live = true; this.render();
      }, {type: 'assistant_dashboard/subscribe'});
      if (generation !== this.generation) unsub(); else this.unsubscribe = unsub;
    } catch (e) {
      if (generation !== this.generation) return;
      this.error = e.message || String(e); this.live = false; this.render();
    }
  }
  satellites() {
    return Object.values(this._hass?.states || {}).filter(s => s.entity_id.startsWith('assist_satellite.'));
  }
  esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }
  time(value) { return value ? new Date(value).toLocaleString([], {year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'}) : ''; }
  title(record) { return record.messages.find(m => m.role === 'user')?.content || record.input || 'Voice activity'; }
  label(stage) {
    return ({'run-start':'Starting','wake_word-start':'Wake word','wake_word-end':'Awake',
      'stt-start':'Listening','stt-end':'Transcribed','intent-start':'Thinking',
      'intent-progress':'Generating','intent-end':'Answered','tts-start':'Preparing voice',
      'tts-end':'Voice ready','run-end':'Complete','error':'Error'})[stage] || stage || 'Conversation';
  }
  detail(key, title, value, bad=false) {
    return `<details data-detail="${this.esc(key)}" ${this.expanded.has(key)?'open':''} class="tool ${bad?'bad':''}"><summary>${this.esc(title)}</summary><pre>${this.esc(typeof value === 'string' ? value : JSON.stringify(value,null,2))}</pre></details>`;
  }
  tools(calls, record, key) {
    return (calls || []).map((t,i) => {
      const result = record.messages.find(m => m.role === 'tool_result' && m.tool_call_id === t.id);
      const bad = !!result?.result?.error;
      return this.detail(`${key}-${i}`, `${bad?'✕':result?'✓':'↗'}  ${t.tool_name || t.function?.name || 'Tool call'}  ·  ${bad?'failed':result?'done':'running'}`, t.tool_args || t.function?.arguments || {}) +
        (result ? this.detail(`${key}-${i}-result`, 'Result', result.result?.data ?? result.tool_result, bad) : '');
    }).join('');
  }
  render() {
    if (!this.shadowRoot) return;
    const old = this.shadowRoot.querySelector('.feed');
    const scroll = old?.scrollTop || 0;
    const atBottom = !old || old.scrollHeight - old.clientHeight - scroll < 80;
    const records = [...this.records.values()].sort((a,b) => b.updated.localeCompare(a.updated));
    if (this.follow || !this.records.has(this.selected)) this.selected = records[0]?.id;
    const record = this.records.get(this.selected);
    const sats = this.satellites();
    const online = sats.filter(s => !['unavailable','unknown'].includes(s.state));
    const countTools = record?.messages.reduce((n,m) => n + (m.tool_calls?.length || 0), 0) || 0;
    const duration = record ? Math.max(0,(Date.parse(record.updated)-Date.parse(record.created))/1000).toFixed(1) : '0.0';
    const messages = record?.messages.filter(m => m.role !== 'system') || [];
    const bubble = (role, text, extra='') => `<article class="message ${role}"><div class="who">${role==='user'?'YOU':'ASSISTANT'}${extra}</div><div class="body">${this.esc(text)}</div></article>`;
    let body = '';
    if (record) {
      if (!messages.some(m => m.role === 'user') && record.input) body += bubble('user',record.input, `<time>${this.time(record.created)}</time>`);
      messages.forEach((m,i) => {
        if (m.role === 'user') body += bubble('user',m.content, `<time>${this.time(m.created)}</time>`);
        if (m.role === 'assistant') {
          if (m.content) body += bubble('assistant',m.content, `<time>${this.time(m.created)}</time>`);
          body += this.tools(m.tool_calls,record,`${record.id}-${i}`);
        }
        if (m.role === 'tool_result' && !messages.some(a => a.tool_calls?.some(t => t.id === m.tool_call_id)))
          body += this.detail(`${record.id}-orphan-${i}`, `✓ ${m.tool_name}`, m.result?.data ?? m.tool_result, m.result?.error);
      });
      if (record.pending) body += bubble('assistant',record.pending,'<span class="streaming">STREAMING</span>');
      body += this.tools(record.pending_tools, record,`${record.id}-pending`);
      if (!messages.some(m => m.role === 'assistant' && m.content) && !record.pending && record.reply)
        body += bubble('assistant',record.reply, `<time>${this.time(record.updated)}</time>`);
      if (record.error) body += this.detail(`${record.id}-error`,'Pipeline error',record.error,true);
      if (!body) body = '<div class="empty"><span class="orb">◉</span>Listening for activity…</div>';
    } else body = '<div class="empty"><span class="orb">◉</span><h2>Ready when you are.</h2><p>Talk to any assistant. Requests, live output, and tool calls appear here.</p><small>Recent activity is kept in memory, even while this page is closed.<br>Home Assistant restart clears history.</small></div>';
    this.shadowRoot.innerHTML = `<style>
      :host{display:block;--ink:var(--primary-text-color,#e5e7eb);--muted:var(--secondary-text-color,#98a2b3);--line:var(--divider-color,#30343d);--accent:#65bfae;color:var(--ink);font:14px/1.55 var(--paper-font-body1_-_font-family,system-ui);}
      *{box-sizing:border-box}button{font:inherit;color:inherit;cursor:pointer}header{display:flex;align-items:center;gap:16px;padding:24px 28px;border-bottom:1px solid var(--line)}h1{font-size:25px;letter-spacing:-.8px;margin:0}h2{font-size:21px;font-weight:500}p{margin:5px 0}.eyebrow,.who,.small-label{font-size:10px;font-weight:700;letter-spacing:1.5px;color:var(--muted)}.logo{color:var(--accent);font-size:36px}.live{margin-left:auto;font-size:12px;color:var(--muted)}.dot{display:inline-block;width:7px;height:7px;background:var(--accent);border-radius:50%;margin-right:7px}.offline .dot{background:#e2a366}.console{background:var(--ha-card-background,var(--card-background-color,#171a20));border:1px solid var(--line);border-radius:18px;overflow:hidden;max-width:1550px;margin:8px auto}.layout{display:grid;grid-template-columns:270px minmax(0,1fr);height:calc(100dvh - 205px);min-height:540px;max-height:1150px}aside{border-right:1px solid var(--line);overflow:auto;padding:22px 14px}.small-label{padding:0 10px;margin-bottom:12px}.sat{padding:10px;border:1px solid var(--line);border-radius:9px;margin-bottom:8px}.sat-name{font-size:12px}.sat-state{font-size:11px;color:var(--accent);text-transform:capitalize}.sessions{margin-top:28px}.session{display:block;text-align:left;width:100%;background:none;border:1px solid transparent;border-radius:9px;padding:11px 10px;margin:4px 0}.session.active{border-color:var(--line);background:color-mix(in srgb,var(--accent) 9%,transparent)}.session-title{white-space:nowrap;text-overflow:ellipsis;overflow:hidden;font-size:12px}.session-meta{font-size:10px;color:var(--muted);margin-top:5px}main{min-width:0;display:flex;flex-direction:column}.toolbar{padding:18px 26px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--line);gap:12px}.toolbar-title{font-size:13px;font-weight:600}.follow{background:transparent;border:1px solid var(--line);border-radius:20px;padding:5px 12px;white-space:nowrap;font-size:11px}.follow.on{color:var(--accent)}.feed{flex:1;overflow:auto;padding:25px 30px;overflow-wrap:anywhere}.message{margin:0 0 26px}.message.user{border-left:2px solid var(--line);padding-left:16px}.who{display:flex;align-items:center;gap:12px;margin-bottom:8px}.assistant .who{color:var(--accent)}time{font-weight:400;letter-spacing:0;color:var(--muted);font-size:10px}.body{white-space:pre-wrap;font-size:14px;line-height:1.8}.streaming{font-size:9px;letter-spacing:1px;opacity:.7}.tool{border:1px solid var(--line);border-radius:8px;margin:8px 0 12px;font-family:ui-monospace,monospace;font-size:11px;overflow:hidden}.tool summary{padding:11px 14px;cursor:pointer;color:var(--accent);overflow-wrap:anywhere}.tool pre{margin:0;border-top:1px solid var(--line);padding:14px;overflow:auto;white-space:pre-wrap;max-height:360px;color:var(--muted)}.bad summary{color:#e88f8f}.empty{height:100%;min-height:280px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;color:var(--muted);max-width:470px;margin:auto}.empty p{font-size:13px}.empty small{font-size:11px;margin-top:26px;line-height:1.8}.orb{font-size:40px;color:var(--accent);opacity:.65}.stats{display:flex;flex-wrap:wrap;gap:20px;padding:12px 26px;border-top:1px solid var(--line);font:11px ui-monospace,monospace;color:var(--muted)}.stages{border-top:1px solid var(--line);padding:12px 26px;display:flex;gap:7px;overflow:auto;min-height:46px}.stage{border:1px solid var(--line);border-radius:5px;padding:3px 7px;font-size:10px;white-space:nowrap;color:var(--muted)}.stage:last-child{color:var(--accent)}.notice{padding:10px 25px;background:#9f652222;color:#d99a67;font-size:12px}.none{color:var(--muted);font-size:12px;padding:10px}
      @media(max-width:750px){header{padding:18px}.layout{grid-template-columns:1fr;height:auto;min-height:620px}aside{border-right:0;border-bottom:1px solid var(--line);padding:12px;max-height:210px;display:flex;gap:12px;overflow:auto}.speakers{min-width:165px}.sessions{margin-top:0;min-width:200px}.small-label{font-size:9px;margin-bottom:6px}.sat{padding:6px 9px}.session{padding:5px 9px}main{min-height:520px;height:calc(100dvh - 340px)}.feed{padding:20px}.toolbar{padding:14px 18px}.stats{padding:12px 18px;gap:12px}.console{margin:0;border-radius:10px}.stages{padding:10px 18px}h1{font-size:22px}.live{font-size:10px}}
    </style><div class="console"><header><div class="logo">◉</div><div><div class="eyebrow">VOICE / ACTIVITY</div><h1>Assistant</h1></div><div class="live ${this.live && this._hass?.connected?'':'offline'}"><span class="dot"></span>${this.live && this._hass?.connected?'Live connection':'Not connected'}</div></header>
    ${this.error?`<div class="notice">Activity unavailable: ${this.esc(this.error)}. Admin login required.</div>`:''}
    <div class="layout"><aside><div class="speakers"><div class="small-label">SPEAKERS · ${online.length}/${sats.length} ONLINE</div>${sats.map(s=>`<div class="sat"><div class="sat-name">${this.esc(s.attributes.friendly_name||s.entity_id)}</div><div class="sat-state">${this.esc(s.state)}</div></div>`).join('')||'<div class="none">No satellites found</div>'}</div><div class="sessions"><div class="small-label">RECENT CONVERSATIONS</div>${records.map(r=>`<button class="session ${r.id===this.selected?'active':''}" data-session="${this.esc(r.id)}"><div class="session-title">${this.esc(this.title(r))}</div><div class="session-meta">${this.time(r.updated)} · ${this.esc(this.label(r.stage))}</div></button>`).join('')||'<div class="none">Waiting for first request</div>'}</div></aside><main><div class="toolbar"><div><div class="toolbar-title">${this.esc(record?.satellite ? this._hass?.states[record.satellite]?.attributes.friendly_name || record.satellite : 'Conversation stream')}</div><div class="session-meta">${this.esc(record?.agent || 'Local Assist · live output & tool activity')}</div></div><button class="follow ${this.follow?'on':''}" data-follow>${this.follow?'● Following live':'Follow latest ↗'}</button></div><div class="feed">${body}</div><div class="stages">${record?.events.map(e=>`<span class="stage" title="${this.time(e.time)}">${this.esc(this.label(e.type))}</span>`).join('')||'<span class="stage">Pipeline stages appear during voice requests</span>'}</div><div class="stats"><span>${record?.chunks || 0} streamed chunks</span><span>${countTools} tool calls</span><span>${duration}s activity span</span><span>memory-only history</span></div></main></div></div>`;
    const feed = this.shadowRoot.querySelector('.feed');
    feed.scrollTop = atBottom ? feed.scrollHeight : scroll;
  }
}
customElements.define('assistant-activity-card', AssistantActivityCard);
window.customCards = window.customCards || [];
window.customCards.push({type:'assistant-activity-card',name:'Assistant Activity',description:'Live Assist output, tool calls, and voice stages'});
