// Sales reporting in the management panel.
const reportFrom = document.querySelector('#report-from');
const reportTo = document.querySelector('#report-to');
const reportState = document.querySelector('#report-state');
const reportExport = document.querySelector('#report-export');
let currentReport = null;
let reportVersion = 0;

function setReportPeriod(days) {
  const end = new Date();
  const start = new Date(end);
  start.setUTCDate(start.getUTCDate() - days + 1);
  reportFrom.value = start.toISOString().slice(0, 10);
  reportTo.value = end.toISOString().slice(0, 10);
}

function reportMoney(value) {
  return Number(value || 0).toLocaleString('ru-RU') + ' сум';
}

function renderReport(data) {
  const metrics = document.querySelector('#report-metrics');
  metrics.replaceChildren();
  for (const [label, value] of [
    ['Заказов', data.orders], ['Выполнено', data.completed],
    ['Выручка выполненных', reportMoney(data.revenue)],
    ['Средний чек выполненных', reportMoney(data.average_completed)],
  ]) {
    const card = document.createElement('div'); card.className = 'summary-card';
    const caption = document.createElement('span'); caption.className = 'muted'; caption.textContent = label;
    const number = document.createElement('strong'); number.textContent = value;
    card.append(caption, number); metrics.append(card);
  }
  const daily = document.querySelector('#report-daily');
  daily.replaceChildren();
  for (const day of data.daily) {
    const row = document.createElement('tr');
    for (const value of [day.date, day.orders, day.completed, reportMoney(day.revenue)]) {
      const cell = document.createElement('td'); cell.textContent = value; row.append(cell);
    }
    daily.append(row);
  }
  const top = document.querySelector('#report-top');
  top.replaceChildren();
  for (const item of data.top_items) {
    const line = document.createElement('li');
    line.textContent = item.name + ' × ' + item.quantity + ' · ' + reportMoney(item.revenue);
    top.append(line);
  }
  const statuses = document.querySelector('#report-statuses');
  statuses.textContent = Object.entries(data.statuses).map(([name, count]) => name + ' · ' + count).join(' / ') || 'Заказов нет';
}

async function loadReport() {
  const version = ++reportVersion;
  currentReport = null;
  reportExport.disabled = true;
  if (!reportFrom.value || !reportTo.value || reportFrom.value > reportTo.value) {
    reportState.textContent = 'Выберите корректный период.';
    return;
  }
  reportState.textContent = 'Загружаем отчёт…';
  try {
    const params = new URLSearchParams({from: reportFrom.value, to: reportTo.value});
    const response = await fetch('/api/v1/admin/reports/sales?' + params, {headers: authHeaders()});
    if (!response.ok) throw new Error('Не удалось загрузить отчёт. Проверьте период и доступ.');
    const data = await response.json();
    if (version !== reportVersion) return;
    currentReport = data;
    renderReport(data);
    reportState.textContent = data.orders ? 'Период указан в UTC.' : 'За выбранный период заказов нет.';
    reportExport.disabled = !data.daily.length;
  } catch (error) {
    if (version === reportVersion) reportState.textContent = error.message;
  }
}

reportExport.addEventListener('click', () => {
  if (!currentReport) return;
  const rows = [['Дата', 'Заказы', 'Выполнено', 'Выручка'], ...currentReport.daily.map(
    day => [day.date, day.orders, day.completed, day.revenue]
  )];
  const blob = new Blob(['\uFEFF' + rows.map(row => row.join(';')).join('\r\n')], {type: 'text/csv;charset=utf-8'});
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url; link.download = 'sales-' + currentReport.from + '-' + currentReport.to + '.csv';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
document.querySelector('#report-apply').addEventListener('click', loadReport);
for (const button of document.querySelectorAll('[data-report-days]')) {
  button.addEventListener('click', () => { setReportPeriod(Number(button.dataset.reportDays)); loadReport(); });
}
function onReportNavigation() {
  if (window.location.hash === '#reports-panel') loadReport();
}
setReportPeriod(30);
window.addEventListener('hashchange', onReportNavigation);
onReportNavigation();

document.querySelector('#refresh').addEventListener('click', () => {
  if (window.location.hash === '#reports-panel') loadReport();
});
