// Unsent text belongs to its conversation, including when storage is unavailable.
export function initializeDrafts({prompt, reference, onRestore = () => {}, storage = () => sessionStorage}) {
  const drafts = new Map();
  let currentId = null;
  const capture = () => ({prompt: prompt.value, reference: reference.value});
  const same = (a, b) => a.prompt === b.prompt && a.reference === b.reference;
  function read(id) {
    if (drafts.has(id)) return drafts.get(id);
    const draft = {prompt: '', reference: ''};
    try {
      draft.prompt = (storage().getItem('lodestar-draft:' + id) || '').slice(0, 24000);
      draft.reference = (storage().getItem('lodestar-reference:' + id) || '').slice(0, 24000);
    } catch {}
    return draft;
  }
  function store(id, draft) {
    drafts.set(id, draft);
    try {
      for (const [prefix, text] of [['lodestar-draft:', draft.prompt], ['lodestar-reference:', draft.reference]]) {
        if (text) storage().setItem(prefix + id, text);
        else storage().removeItem(prefix + id);
      }
    } catch {}
  }
  function restore(draft) {
    prompt.value = draft.prompt;
    reference.value = draft.reference;
    onRestore();
  }
  function save() {
    if (currentId !== null) store(currentId, capture());
  }
  return {
    capture, save,
    activate(id) {
      if (id === currentId) return;
      const initial = currentId === null ? capture() : null;
      save();
      const draft = initial && (initial.prompt || initial.reference) ? initial : read(id);
      currentId = id;
      restore(draft);
    },
    submitted(id, submitted) {
      // A send can finish after navigation or after the user edits another draft.
      const draft = id === currentId ? capture() : read(id);
      if (!same(draft, submitted)) return;
      const empty = {prompt: '', reference: ''};
      store(id, empty);
      if (id === currentId) restore(empty);
    },
  };
}
