import test from 'node:test';
import assert from 'node:assert/strict';
import { waitingHTML,waitingCopy,responseNotice,canContinue,answerBody } from '../lodestar/web/static/response-ui.mjs';

test('continue requires interrupted prose and copying excludes error chrome',()=>{
  const partial={kind:'error',content:'prose plus failure',metadata:{partial_answer:'prose'}};
  assert.equal(canContinue(partial),true);assert.equal(answerBody(partial),'prose');
  assert.equal(canContinue({kind:'error',metadata:{}}),false);
  assert.equal(canContinue({kind:'text',content:'complete'}),false);
  assert.equal(canContinue({...partial,kind:'cancelled'}),true);
});
test('waiting shows honest phases and elapsed time without invented progress',()=>{
  assert.match(waitingHTML(),/wait-spark/); assert.match(waitingHTML(),/0 秒/);
  assert.doesNotMatch(waitingHTML(),/\d+%/);
  assert.match(waitingCopy('read_paper').detail,/读取相关段落/);
  assert.match(waitingCopy('model_request',15).detail,/还没开始输出/);
  for(const seconds of [0,15,25,30,299,300]) assert.doesNotMatch(waitingCopy('model_request',seconds).detail,/停止|暂停|重试|停下/);
  assert.match(waitingCopy('model_request',300.001).detail,/可以先停止.*重试/);
  for(const phase of ['await_command_approval','stopping','read_file','run_local_command'])
    assert.equal(waitingCopy(phase,600).detail,waitingCopy(phase,0).detail);
});
test('friendly notices retain diagnostics safely and distinguish cancellation',()=>{
  const failed=responseNotice('error',{model_error:{code:'authentication',http_status:403}});
  assert.match(failed,/这次没接上/); assert.match(failed,/HTTP 403/);
  assert.match(failed,/查看错误详情/);
  assert.doesNotMatch(responseNotice('error',{},'<script>bad</script>'),/<script>/);
  assert.match(responseNotice('cancelled'),/lolo 已停下/);
  assert.doesNotMatch(responseNotice('cancelled'),/查看错误详情/);
});
