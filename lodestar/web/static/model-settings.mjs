import { escape as esc } from './markdown.mjs';
import { modelOptionsHTML, hiddenModelsHTML } from './models.mjs';
import { showFormError } from './navigation.mjs';
import { $, icon } from './ui.mjs';

export function initializeModelSettings({api, getState, getItemId, isBusy, reload, notify, applySettings}) {
  function renderModelControls() {
    const model = getState().configuration.model;
    $("#model-label").textContent = model;
    $("#model-settings").dataset.enabled = String(getState().enabled);
    $("#model-settings").title = model + " · 模型与推理设置";
    const reasoning = getState().reasoning;
    const label = reasoning.options.find((o) => o.value === reasoning.value)?.label || "服务默认";
    const compact = label.replace("当前思考预算 · ", "");
    $("#thinking span").textContent = (label.startsWith("当前思考预算") ? "预算 · " : "推理 · ") + compact;
    $("#thinking").title = "推理设置 · " + label;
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
    $('#reasoning-options').innerHTML=capability.options.map(o=>`<button type="button" class="reasoning-choice" data-reasoning="${esc(o.value)}" aria-pressed="${o.value===$('#reasoning-setting').value}"><strong>${esc(o.label)}</strong><small>${esc(hints[o.value] || '按当前模型能力执行')}</small><span class="choice-check" aria-hidden="true">${icon('check')}</span></button>`).join('');
  }
  async function openModelSettings(focus='model') {
    if (!getState()) return;
    const currentItem = getItemId(), revision = ++catalogGeneration;
    $("#model-id").value = getState().configuration.model;
    $("#model-id").hidden = true;$("#model-id").required=false;
    modelAvailability = getState().model_selection?.availability || {};
    modelOptions(getState().models, getState().configuration.model);
    hiddenModels(getState().model_selection);
    reasoningOptions(getState().reasoning);
    $("#enabled-setting").checked = getState().enabled;
    $("#catalog-status").textContent = "正在读取服务端模型目录…";
    $('#settings-space').textContent=getState().item.name;
    $("#settings-dialog").showModal();$('#reasoning-options').hidden=false;
    if(focus==='reasoning') $('#reasoning-options button[aria-pressed="true"]')?.focus();
    try {
      const catalog = await api("/api/models", { item: currentItem });
      if (revision !== catalogGeneration || currentItem !== getItemId() || !$("#settings-dialog").open) return;
      modelCatalog = catalog.reasoning;
      modelAvailability = catalog.availability;
      hiddenModels(catalog);
      const selected = selectedModel();
      if ($("#model-select").value !== "__custom__") modelOptions(catalog.models, selected);
      $("#catalog-status").textContent = `${catalog.models.length} 个候选，已隐藏 ${catalog.unavailable.length} 个不可用模型。未验证不代表有免费额度。`;
    } catch (error) {
      if (revision === catalogGeneration)
        $("#catalog-status").textContent = "目录读取失败，仍可输入模型 ID。";
    }
  }
  async function chooseModel() {
    const custom = $("#model-select").value === "__custom__";
    $("#model-id").hidden = !custom;$("#model-id").required=custom;
    if (custom) $("#model-id").focus();
    const model = selectedModel(), revision = ++settingsGeneration;
    $('#reasoning-options').hidden=!model;
    if (!model) {$('#reasoning-note').textContent='先选择模型或填写模型 ID，再设置推理方式。';return;}
    if (model === getState().configuration.model) return reasoningOptions(getState().reasoning);
    let capability = modelCatalog[model];
    if (!capability) {
      try { capability = await api("/api/reasoning", {model}); }
      catch { return; }
      if (revision !== settingsGeneration) return;
    }
    reasoningOptions(capability, capability.efforts[0] || "default");
  }
  $("#model-settings").onclick = ()=>openModelSettings("model");
  $("#thinking").onclick = ()=>openModelSettings("reasoning");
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
    const targetItem = getItemId();
    if (!selectedModel()) return showFormError('请先选择模型或填写模型 ID。');
    try {
      const updated = await api("/api/item", {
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
    }
  };
  return {render: renderModelControls, open: openModelSettings};
}
