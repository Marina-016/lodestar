// Shared DOM vocabulary; state and lifecycle stay with their owning controllers.
export const $ = selector => document.querySelector(selector);
export const icon = name => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;

export function initializePageRefresh({replace=false}={}) {
  const link=$('#reload-page[href]');
  if (!link) return;
  const current=new URL(location.href);
  if (current.searchParams.has('_refresh')) {
    current.searchParams.delete('_refresh');
    history.replaceState(history.state,'',current);
  }
  const stamp=new URL(link.href).searchParams.get('_refresh');
  link.addEventListener('click',event=>{
    const target=new URL(location.href);
    target.searchParams.set('_refresh',stamp);
    link.href=target;
    if(replace&&event.button===0&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey){
      event.preventDefault();
      location.replace(target.href);
    }
  });
}

export function apiClient(failureMessage) {
  return async (path, body) => {
    const response = await fetch(path, body ? {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Lodestar-Token': $('meta[name="lodestar-token"]').content},
      body: JSON.stringify(body),
    } : undefined);
    const result = await response.json();
    if (!response.ok) throw Object.assign(new Error(result.error || failureMessage), {data:result,status:response.status});
    return result;
  };
}

export function pagination(page, total, pageSize, {previous='上一页', next='下一页', separator=' / '} = {}) {
  const pages = Math.ceil(total / pageSize);
  if (!(pages > 1)) return '';
  return `<button class="subtle" data-page="${page - 1}"${page <= 1 ? ' disabled' : ''}>${previous}</button>`
    + `<span>${page}${separator}${pages}</span>`
    + `<button class="subtle" data-page="${page + 1}"${page >= pages ? ' disabled' : ''}>${next}</button>`;
}
