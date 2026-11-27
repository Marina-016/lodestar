import test from 'node:test';
import assert from 'node:assert/strict';
import {statusView} from '../lodestar/web/static/retrieval-status.mjs';

test('a cooldown counts down to retryable, never a fabricated healthy service',()=>{
  const state={state:'cooldown',retry_at:110,observed_at:90};
  assert.equal(statusView(state,100).label,'冷却 10s');
  assert.equal(statusView(state,109.1).label,'冷却 1s');
  const expired=statusView(state,111);
  assert.equal(expired.state,'can_retry');assert.equal(expired.label,'可重试');assert.notEqual(expired.tone,'ok');
});
test('old successful observations lose their green current-status signal',()=>{
  assert.equal(statusView({state:'healthy',observed_at:100},200).tone,'ok');
  const stale=statusView({state:'healthy',observed_at:100},1001);
  assert.equal(stale.state,'stale');assert.equal(stale.tone,'neutral');
});
test('verification, timeout, offline and unreadable status remain distinct',()=>{
  assert.equal(statusView({state:'checking'}).label,'检测中');
  assert.equal(statusView({state:'checking'}).tone,'neutral');
  assert.equal(statusView({state:'verification'}).label,'需验证');
  assert.equal(statusView({state:'timeout'}).label,'上次超时');
  assert.equal(statusView({state:'unknown'}).tone,'neutral');
  assert.equal(statusView({state:'mock'}).label,'离线');
});
