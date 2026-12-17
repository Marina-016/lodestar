import { escape as esc } from './markdown.mjs';
import { modelOptionsHTML, hiddenModelsHTML } from './models.mjs';
import { showFormError } from './navigation.mjs';
import { $ } from './ui.mjs';

export function initializeModelSettings({api, getState, getItemId, isBusy, reload, notify, applySettings}) {
  const dialog=$('#settings-dialog'),form=$('#settings-form'),save=$('#pref-save');
  let capabilityPending=false;
  function renderModelControls() {
    if(!$('#model-settings'))return;
    const model = getState().configuration.model;
    $("#model-label").textContent = model;
    $("#model-settings").dataset.enabled = String(getState().enabled);
    $("#model-settings").title = model + " · 模型与推理设置";
    $("#thinking span").textContent = "思考强度";
    $("#thinking").title = "调整思考强度";
  }
  let modelCatalog = {}, modelAvailability = {}, settingsGeneration = 0, catalogGeneration = 0;
  function selectedModel() {
    return $("#model-select").value === "__custom__"
      ? $("#model-id").value.trim() : $("#model-select").value;
  }
  function modelOptions(ids, selected) {
    $("#model-select").innerHTML = modelOptionsHTML(ids, selected, modelAvailability);
  }

  function hiddenModels(selection) {
    const target = $('#hidden-models');
    target.innerHTML = hiddenModelsHTML(selection?.unavailable);
    target.hidden = !selection?.unavailable?.length;
  }
  function reasoningOptions(capability, value = capability.value) {
    $("#reasoning-setting").innerHTML = capability.options.map((o) =>
      `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("");
    $("#reasoning-setting").value = capability.options.some((o) => o.value === value) ? value : "default";
    $("#reasoning-note").textContent = capability.note;
    $('#reasoning-setting').hidden=true;
    const hints={default:'由模型服务决定',none:'关闭额外思考',off:'关闭额外思考',disabled:'关闭额外思考',low:'较少的思考时间',medium:'适中的思考时间',high:'更多的思考时间',xhigh:'更充分地思考'};
    $('#reasoning-options').innerHTML=capability.options.map(o=>`<button type="button" class="reasoning-choice" data-reasoning="${esc(o.value)}" aria-pressed="${o.value===$('#reasoning-setting').value}"><strong>${esc(o.label)}</strong><small>${esc(hints[o.value] || '按当前模型能力执行')}</small><span class="choice-check" aria-hidden="true">✓</span></button>`).join('');
  }
  async function openModelSettings(focus='model') {
    if (!getState()) return;
    settingsGeneration++;modelCatalog={};capabilityPending=false;
    const currentItem = getItemId(), revision = ++catalogGeneration;
    dialog.editingItem=currentItem;
    $("#model-id").value = getState().configuration.model;
    $("#model-id").hidden = true;$("#model-id").required=false;
    modelAvailability = getState().model_selection?.availability || {};
    modelOptions(getState().models, getState().configuration.model);
    hiddenModels(getState().model_selection);
    reasoningOptions(getState().reasoning);
    $("#enabled-setting").checked = getState().enabled;
    $("#catalog-status").textContent = "正在加载可选模型…";
    $('#settings-space').textContent=getState().item.name;
    $('#reasoning-options').hidden=false;

    try {
      const catalog = await api("/api/models", { item: currentItem });
      if (revision !== catalogGeneration || currentItem !== getItemId() || !$("#settings-dialog").open) return;
      modelCatalog = catalog.reasoning;
      modelAvailability = catalog.availability;
      hiddenModels(catalog);
      const selected = selectedModel();
      if ($("#model-select").value !== "__custom__") modelOptions(catalog.models, selected);
      $("#catalog-status").textContent = catalog.models.length ? "" : "暂无可选模型";
    } catch (error) {
      if (revision === catalogGeneration)
        $("#catalog-status").textContent = "暂时无法加载模型，也可以手动填写。";
    }
  }
  async function chooseModel() {
    const custom = $("#model-select").value === "__custom__";
    $("#model-id").hidden = !custom;$("#model-id").required=custom;
    if (custom) $("#model-id").focus();
    const model = selectedModel(), revision = ++settingsGeneration;
    capabilityPending=false;
    save.disabled=!model;
    $('#reasoning-options').hidden=!model;
    if (!model) {$('#reasoning-note').textContent='先选择模型或填写模型 ID，再设置推理方式。';return;}
    if (model === getState().configuration.model) return reasoningOptions(getState().reasoning);
    let capability = modelCatalog[model];
    if (!capability) {
      capabilityPending=true;save.disabled=true;
      $('#reasoning-options').hidden=true;$('#reasoning-note').textContent='正在读取推理选项…';
      try { capability = await api("/api/reasoning", {model}); }
      catch {
        if(revision===settingsGeneration){
          $('#reasoning-note').textContent='未能读取推理选项，请检查模型 ID 后重试。';
          capabilityPending=false;
        }
        return;
      }
      if (revision !== settingsGeneration || !dialog.open) return;
      capabilityPending=false;save.disabled=false;$('#reasoning-options').hidden=false;
    }
    reasoningOptions(capability, capability.efforts[0] || "default");
  }
  dialog.loadModel=focus=>{
    if(!getState())return false;
    openModelSettings(focus);
    return true;
  };
  dialog.onclose=()=>{catalogGeneration++;settingsGeneration++;};
  if($('#model-settings'))$("#model-settings").onclick = ()=>dialog.openPane('model');
  if($('#thinking'))$("#thinking").onclick = ()=>dialog.openPane('model','reasoning');
  $('#reasoning-options').onclick=event=>{
    const button=event.target.closest('[data-reasoning]');if(!button)return;
    $('#reasoning-setting').value=button.dataset.reasoning;
    for(const choice of $('#reasoning-options').querySelectorAll('button'))choice.setAttribute('aria-pressed',String(choice===button));
  };
  $("#model-select").onchange = chooseModel;
  $("#model-id").oninput = chooseModel;
  $('#hidden-models').onclick = async (event) => {
    const button = event.target.closest('[data-restore-model]');
    if (!button) return;
    const targetItem = getItemId();
    button.disabled = true;
    try {
      await api('/api/model-restore', {item:targetItem, model:button.dataset.restoreModel});
      if (targetItem !== getItemId()) return;
      const catalog = await api('/api/models', {item:targetItem});
      if (targetItem !== getItemId() || !$('#settings-dialog').open) return;
      modelAvailability = catalog.availability;
      modelCatalog = catalog.reasoning;
      modelOptions(catalog.models, selectedModel());
      hiddenModels(catalog);
      $('#catalog-status').textContent = '已重新允许手动尝试，未验证额度，也未发起模型请求。';
    } catch (error) { if(!showFormError(error.message)) notify(error.message); }
    finally { button.disabled = false; }
  };
  $("#settings-form").onsubmit = async (e) => {
    e.preventDefault();
    if(form.getAttribute('aria-busy')==='true'||capabilityPending||save.disabled||dialog.dataset.pane!=='model')return;
    const targetItem = getItemId();
    if(targetItem!==dialog.editingItem)return showFormError('对话已切换，请重新打开设置。');
    if (!selectedModel()) return showFormError('请先选择模型或填写模型 ID。');
    form.setAttribute('aria-busy','true');form.inert=true;
    save.disabled=true;save.textContent='正在保存…';
    dialog.querySelector('.form-feedback').hidden=true;
    try {
      const updated = await api("/api/item-settings", {
        item: targetItem,
        settings: {
          model: selectedModel(),
          reasoning: $("#reasoning-setting").value,
          enabled: $("#enabled-setting").checked,
        },
      });
      $("#settings-dialog").close();
      if (targetItem !== getItemId()) return;
      // Refresh saved settings even while the existing answer keeps streaming with
      // its frozen run config. Never replace its draft or restart its polling.
      applySettings(updated);
      renderModelControls();
      if (isBusy()) notify("已保存，下一轮生效");
      else await reload();
    } catch (error) {
      if(!showFormError(error.message)) notify(error.message);
    } finally {
      form.removeAttribute('aria-busy');form.inert=false;
      save.disabled=false;save.textContent='保存设置';
    }
  };
  return {render: renderModelControls, open:focus=>dialog.openPane('model',focus)};
}
