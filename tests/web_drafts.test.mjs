import test from 'node:test';
import assert from 'node:assert/strict';
import { initializeDrafts } from '../lodestar/web/static/drafts.mjs';

function fixture(storage) {
  const values = new Map();
  const session = storage || {getItem: key => values.get(key), setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key)};
  const prompt = {value: ''}, reference = {value: ''};
  let restores = 0;
  const drafts = initializeDrafts({prompt, reference, storage: () => session, onRestore: () => restores++});
  return {prompt, reference, drafts, values, session, restores: () => restores};
}

test('switching tasks restores each question and reference independently', () => {
  const {prompt, reference, drafts} = fixture();
  drafts.activate('A');
  prompt.value = 'A question'; reference.value = 'A reference';
  drafts.activate('B');
  assert.deepEqual(drafts.capture(), {prompt: '', reference: ''});
  prompt.value = 'B question'; reference.value = 'B reference';
  drafts.activate('A');
  assert.deepEqual(drafts.capture(), {prompt: 'A question', reference: 'A reference'});
  drafts.activate('B');
  assert.deepEqual(drafts.capture(), {prompt: 'B question', reference: 'B reference'});
});

test('reload and management-page navigation retain drafts while same-task refresh preserves edits', () => {
  const first = fixture(); first.drafts.activate('A');
  first.prompt.value = 'unsent'; first.reference.value = 'selected text';
  first.drafts.save();
  const second = fixture(first.session); second.drafts.activate('A');
  assert.deepEqual(second.drafts.capture(), {prompt: 'unsent', reference: 'selected text'});
  second.prompt.value = 'new edits';
  second.drafts.activate('A');
  assert.equal(second.prompt.value, 'new edits');
  assert.equal(second.restores(), 1);
});

test('storage rejection still isolates drafts and does not resurrect submitted text', () => {
  const blocked = {getItem() {throw Error('denied');}, setItem() {throw Error('denied');}, removeItem() {throw Error('denied');}};
  const {prompt, reference, drafts} = fixture(blocked);
  drafts.activate('A'); prompt.value = 'question'; reference.value = 'reference';
  const sent = drafts.capture(); drafts.activate('B');
  assert.equal(prompt.value, ''); assert.equal(reference.value, '');
  drafts.activate('A'); assert.deepEqual(drafts.capture(), sent);
  drafts.submitted('A', sent); drafts.activate('B'); drafts.activate('A');
  assert.deepEqual(drafts.capture(), {prompt: '', reference: ''});
});

test('a send finishing after navigation clears only the accepted task draft', () => {
  const {prompt, reference, drafts} = fixture();
  drafts.activate('A'); prompt.value = 'send A'; reference.value = 'source A';
  const sent = drafts.capture();
  drafts.activate('B'); prompt.value = 'keep B'; reference.value = 'source B';
  drafts.submitted('A', sent);
  assert.deepEqual(drafts.capture(), {prompt: 'keep B', reference: 'source B'});
  drafts.activate('A'); assert.deepEqual(drafts.capture(), {prompt: '', reference: ''});
});

test('a delayed send never clears edits typed after submission, even across navigation', () => {
  for (const switchAway of [false, true]) {
    const {prompt, reference, drafts} = fixture();
    drafts.activate('A'); prompt.value = 'sent';
    const sent = drafts.capture(); prompt.value = 'new draft'; reference.value = 'new reference';
    if (switchAway) drafts.activate('B');
    drafts.submitted('A', sent);
    drafts.activate('A');
    assert.deepEqual(drafts.capture(), {prompt: 'new draft', reference: 'new reference'});
  }
});
