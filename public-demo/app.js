"use strict";
// One order from tests.office_roundtrip. Monetary calculations use integer kopecks.
const $ = id => document.getElementById(id);
let en = false;
let stage = 0, checked = false, original = false, blocked = false;
const t = (ru,eng) => en ? eng : ru;
const number = cents => (cents/100).toLocaleString(en?"en-US":"ru-RU",{minimumFractionDigits:2,maximumFractionDigits:2})+" ₽";
const record = Object.freeze({gross:214350, cost:124323, fee:5359, refund:10000, extraFee:200});
function snapshot(adjusted){
  const gross=record.gross, cost=record.cost;
  const refund=adjusted?record.refund:0, fee=record.fee+(adjusted?record.extraFee:0);
  const tax=Math.round((gross-refund)*6/100);
  return Object.freeze({gross,cost,fee,refund,tax,result:gross-refund-cost-fee-tax});
}
const old=snapshot(false);
function line(name, file, value, note, refund=false){
  return '<details class="bank '+(refund?'refund':'')+'"><summary><div class="line"><span>'+name+'<small>'+file+'</small></span><strong>'+value+'</strong></div></summary><p>'+note+'</p></details>';
}
function button(key,name,primary=false,active=null){
  return '<button data-action="'+key+'" class="'+(primary?'primary':'')+'"'+(active===null?'':' aria-pressed="'+active+'"')+'>'+name+'</button>';
}
function render(focus){
  const pending=stage===1, done=stage===2;
  document.documentElement.lang=en?'en':'ru';
  $('lang').textContent=t("EN","RU");
  $('lang').setAttribute("aria-label",t("Switch to English","Переключить на русский"));
  $('reset').textContent=t("Сбросить","Reset");
  $('label').textContent=t("Paper Lab / Сверка · 0","Paper Lab / Review · 0")+(stage+1)+" / 03";
  $('headline').textContent=t("Возврат после отчёта","Refund after close");
  $('context').textContent=t("Контролёр уже принял позднюю оплату. Банк прислал возврат. Проверьте, как он меняет итог, не затрагивая старый отчёт.","A reviewer accepted a late payment. Now a refund has arrived. Check its effect without rewriting the original report.");
  $('ledgerTitle').textContent=t("Исходные строки","Source rows");
  $('rows').innerHTML=line(t("Заказ · 15 ноября","Order · 15 Nov"),"orders.csv : 492",number(record.gross),t("Polar Loom · Графитовый карандаш. Себестоимость ","Polar Loom · Graphite pencil. Cost ")+number(record.cost))+
    line(t("Оплата · 27 ноября","Payment · 27 Nov"),"bank.csv : 542 · P-0541",number(record.gross),t("Поступила через 12 дней, за пределами окна в 7 дней. Контролёр подтвердил связь с заказом. Комиссия ","Received after 12 days, beyond the 7-day window. Manually matched to the order. Fee ")+number(record.fee))+
    (stage ? line(t("Возврат · 26 декабря","Refund · 26 Dec"),"late-refund.csv : 2 · RF-0491","−"+number(record.refund),t("Относится к SO-0491. Комиссия за возврат: ","Linked to SO-0491. Additional fee: ")+number(record.extraFee),true):"");
  $('action').innerHTML=stage===0?button("import",t("Добавить возврат 100 ₽","Add ₽100 refund"),true):
    pending?'<label><input id="refundCheck" type="checkbox" '+(checked?'checked':'')+'>'+t("Учесть RF-0491 и комиссию 2 ₽","Include RF-0491 and the ₽2 fee")+'</label>'+button("confirm",t("Подтвердить сверку","Confirm match"),true):
    '<div class="equation">−100 ₽ − 2 ₽ + 6 ₽ = −96 ₽</div>';
  $('status').dataset.mode=blocked?"error":done?"ok":"notice";
  $('status').textContent=blocked?t("Нельзя пропустить возврат. Отметьте операцию или оставьте заказ на проверке.","You cannot skip the refund. Select it or leave the order under review."):
    done?t("Обновлён один заказ. Выручка снизилась на 100 ₽. Комиссия выросла на 2 ₽, а расчётный налог уменьшился на 6 ₽.","One order updated. Revenue fell by ₽100. Fees rose by ₽2; the estimated tax fell by ₽6."):
    pending?t("Заказ временно исключён из нового отчёта. Оплата закреплена за ним и не попадёт в другой заказ.","The new report excludes this order pending review. Its payment stays reserved."):
    t("Сейчас в отчёте 481 заказ. Откройте любую исходную строку, чтобы проверить данные.","481 orders are in the report. Open a row to inspect the source.");
  $('sheetTitle').textContent=t("Вклад заказа","Order contribution");
  const showOriginal=stage===0||original;
  const view=showOriginal?old:snapshot(true);
  $('sheetIndex').textContent=pending&&!original?t("480 заказов","480 orders"):t("481 заказ","481 orders");
  $('switches').innerHTML=stage?button("original",t("Исходный","Original"),false,original)+button("latest",t("Новый","Latest"),false,!original):"";
  const metric=(label,amount,ending=false)=>'<div class="metric '+(ending?'result':'')+'"><span>'+label+'</span><b>'+number(amount)+'</b></div>';
  $('totals').innerHTML=pending&&!original ?
    '<p>'+t("480 заказов в отчёте. SO-0491 остаётся на проверке. Исходный снимок по-прежнему доступен.","480 orders in this snapshot. SO-0491 is under review. The original snapshot remains available.")+'</p>':
    metric(t("Поступление","Payment"),view.gross)+metric(t("Возврат","Refund"),-view.refund||0)+
    metric(t("Себестоимость","Cost"),-view.cost)+metric(t("Комиссии","Fees"),-view.fee)+
    metric(t("Оценка налога · 6%","Estimated tax · 6%"),-view.tax)+metric(t("Итог","Total"),view.result,true)+
    '<p>'+ (done&&!original?t("Изменение к исходному снимку: ","Change from original: ")+number(view.result-old.result):
    t("Снимок зафиксирован. Налог рассчитан с суммы после возврата.","Snapshot locked. Tax is estimated on revenue after refunds."))+'</p>';
  $('safety').textContent=t("Интерактивный пример в памяти вкладки. Данные вымышлены. Без подключения к банку, загрузки файлов и платежей.","In-tab simulation using fictional records. No bank, uploads or payments. Reload to reset.");
  $('proofTitle').textContent=t("Что проверено в приложении","What the local app verified");
  $('proof').textContent=t("В тесте LibreOffice Calc повторно сохранил оба XLSX. По каждому файлу сверены 5 листов, 7 итогов и 481 заказ. В первом 531 банковская операция, во втором 532. Здесь показан только изменившийся заказ.","LibreOffice Calc re-saved both XLSX reports. Each was checked for 5 tabs, 7 totals and 481 orders. They contained 531 and 532 bank entries respectively. Only the changed order is shown here.");
  if(focus) document.querySelector(focus)?.focus({preventScroll:true});
}
$('lang').onclick=()=>{en=!en;render()};
$('reset').onclick=()=>{stage=0;original=checked=blocked=false;render()};
$('action').onchange=e=>{if(e.target.id==='refundCheck'){checked=e.target.checked;blocked=false;render('#refundCheck')}};
document.addEventListener("click",e=>{
  const action=e.target.closest('button')?.dataset.action;
  if(action==="import"&&stage===0){stage=1;render("#refundCheck")}
  else if(action==="confirm"&&stage===1){
    if(!checked){blocked=true;render("#refundCheck");return}
    stage=2;blocked=original=false;render('[data-action="original"]');
  } else if((action==="original"||action==="latest")&&stage>0){
    original=action==="original";render('[data-action="'+action+'"]');
  }
});
render();
