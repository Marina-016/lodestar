// Restore browser-local colors before CSS/body paint. Also shared with navigation.
(function(root) {
  if (!root.LodestarAppearance) {
const APPEARANCE_KEY='lodestar-appearance';
const HEX_COLOR=/^#[0-9a-f]{6}$/i;
function normalizeAppearance(value) {
  const color=v=>typeof v==='string' && HEX_COLOR.test(v) ? v.toLowerCase() : 'default';
  return {accent:color(value?.accent),bubble:color(value?.bubble)};
}
function luminance(color) {
  const values=[1,3,5].map(i=>parseInt(color.slice(i,i+2),16)/255)
    .map(v=>v<=0.04045 ? v/12.92 : ((v+0.055)/1.055)**2.4);
  return values[0]*0.2126+values[1]*0.7152+values[2]*0.0722;
}
function contrastRatio(a,b) {
  const [dark,light]=[luminance(a),luminance(b)].sort((a,b)=>a-b);
  return (light+0.05)/(dark+0.05);
}
function foreground(background) {
  return contrastRatio(background,'#000000')>contrastRatio(background,'#ffffff') ? '#000000' : '#ffffff';
}
function readableAccent(color,minimum=4.5) {
  const channels=[1,3,5].map(i=>parseInt(color.slice(i,i+2),16));
  for(let step=0;step<=20;step++) {
    const shade='#'+channels.map(v=>Math.round(v*(1-step/20)).toString(16).padStart(2,'0')).join('');
    if(contrastRatio(shade,'#ffffff')>=minimum) return shade;
  }
  return '#000000';
}
function appearanceTokens(value) {
  const settings=normalizeAppearance(value),custom=settings.accent!=='default';
  const raw=custom ? settings.accent : '#7357ca',accent=custom ? readableAccent(raw) : raw;
  const bubble=settings.bubble==='default' ? '#f5f5f7' : settings.bubble;
  return {'--accent':accent,'--focus':accent+'26','--focus-border':accent+'66',
    '--accent-line':accent+'30','--accent-selection':accent+'1a','--accent-soft':accent+'0d','--accent-outline':accent+'24',
    '--table-head-bg':custom ? raw+'14' : 'var(--surface)',
    '--table-head-ink':custom ? readableAccent(raw,5.6) : 'var(--secondary)',
    '--table-accent-line':custom ? accent+'30' : 'var(--line)',
    '--primary-bg':custom ? raw : '#1d1d1f','--primary-fg':custom ? foreground(raw) : '#ffffff',
    '--primary-hover':custom ? raw : '#3a3a3c','--primary-border':custom ? accent+'40' : 'transparent',
    '--nav-active-bg':custom ? raw+'12' : '#ffffff','--nav-active-ink':accent,
    '--continue-ink':custom ? accent : '#68558c','--continue-bg':custom ? raw+'16' : '#f2eef8',
    '--source-bg':custom ? raw+'0d' : '#f6f8fb','--source-border':custom ? accent+'24' : '#dfe4ed',
    '--source-hover-bg':custom ? raw+'1a' : '#eef4fa','--source-hover-ink':custom ? accent : '#17497e',
    '--source-host':custom ? accent : '#5c6b7b',
    '--user-bubble-bg':bubble,'--user-bubble-ink':settings.bubble==='default' ? '#1d1d1f' : foreground(bubble),
    '--user-bubble-shadow':settings.bubble==='default' ? 'none' : 'inset 0 0 0 1px #0000000c'};
}
function readAppearance() {
  try {return normalizeAppearance(JSON.parse(localStorage.getItem(APPEARANCE_KEY) || '{}'));}
  catch {return normalizeAppearance({});}
}
function applyAppearance(value) {
  const prefs=normalizeAppearance(value),tokens=appearanceTokens(prefs);
  const root=document.documentElement;
  if(prefs.accent!=='default'){
    const parts=[1,3,5].map(i=>parseInt(prefs.accent.slice(i,i+2),16));
    let light=prefs.accent;
    for(let step=1;step<=20&&contrastRatio(light,'#33333e')<4.5;step++)
      light='#'+parts.map(v=>Math.round(v+(255-v)*step/20).toString(16).padStart(2,'0')).join('');
    tokens['--custom-dark-accent']=light;
  }else root.style.removeProperty?.('--custom-dark-accent');
  if(prefs.bubble!=='default'){
    tokens['--custom-dark-bubble']=prefs.bubble;
    tokens['--custom-dark-bubble-ink']=foreground(prefs.bubble);
  }else{
    root.style.removeProperty?.('--custom-dark-bubble');
    root.style.removeProperty?.('--custom-dark-bubble-ink');
  }
  for(const [name,color] of Object.entries(tokens)) root.style.setProperty(name,color);
}

function readTheme(){
  try{
    const value=localStorage.getItem('lodestar-theme');
    if(['dark','light','system'].includes(value))return value;
  }catch{}
  return 'light';
}
function applyTheme(value){
  const dark=value==='dark'||(value==='system'&&root.matchMedia('(prefers-color-scheme:dark)').matches);
  document.documentElement.dataset.theme=dark?'dark':'light';
}

    root.LodestarAppearance=Object.freeze({readTheme,applyTheme,APPEARANCE_KEY,normalizeAppearance,contrastRatio,appearanceTokens,readAppearance,applyAppearance});
  }
  if(typeof document!=='undefined') {
    const appearance=root.LodestarAppearance;
    try {document.documentElement.dataset.motion=localStorage.getItem('lodestar-motion')==='reduced'?'reduced':'system';} catch {}
    appearance.applyTheme(appearance.readTheme());
    appearance.applyAppearance(appearance.readAppearance());
    root.matchMedia?.('(prefers-color-scheme:dark)').addEventListener('change',()=>appearance.applyTheme(appearance.readTheme()));
    root.addEventListener?.('storage',e=>{
      if(e.key==='lodestar-motion'||e.key===null)document.documentElement.dataset.motion=e.newValue==='reduced'?'reduced':'system';
      if(e.key==='lodestar-theme'||e.key===null)appearance.applyTheme(appearance.readTheme());
      if(e.key===appearance.APPEARANCE_KEY||e.key===null)appearance.applyAppearance(appearance.readAppearance());
    });
    try {document.documentElement.classList.toggle('sidebar-collapsed',localStorage.getItem('lodestar-sidebar-collapsed')==='true');} catch {}
  }
})(globalThis);
