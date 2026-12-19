const tg = window.Telegram?.WebApp;
const tenantSlug = new URLSearchParams(window.location.search).get('tenant');
const state = document.querySelector('#state');
const orders = document.querySelector('#orders');
const catalogState = document.querySelector('#catalog-state');
const catalog = document.querySelector('#catalog');
const photoSelect = document.querySelector('#new-item-form [name="photo"]');
const summary = document.querySelector('#order-summary');
const statusFilter = document.querySelector('#order-status-filter');
const idFilter = document.querySelector('#order-id-filter');
const dateFrom = document.querySelector('#order-date-from');
const dateTo = document.querySelector('#order-date-to');
let currentOrders = [];
let ordersLoaded = false;
let orderLoadVersion = 0;
let visibleOrderLimit = 50;
let catalogEntries = [];
if (tg) tg.ready();

function authHeaders() {
  const initData = tg?.initData || '';
  const headers = { Authorization: `tma ${initData}`, 'Content-Type': 'application/json' };
  if (tenantSlug) headers['X-Tenant-Slug'] = tenantSlug;
  return headers;
}

async function loadOrders() {
  const version = ++orderLoadVersion;
  state.textContent = 'Загружаем заказы…';
  orders.replaceChildren();
  summary.replaceChildren();
  currentOrders = [];
  ordersLoaded = false;
  try {
    const rows = [];
    const seen = new Set();
    for (let offset = 0; ; offset += 100) {
      const response = await fetch(`/api/v1/admin/orders?limit=100&offset=${offset}`, { headers: authHeaders() });
      if (version !== orderLoadVersion) return;
      if (response.status === 401 || response.status === 403) throw new Error('Нет доступа. Откройте панель из Telegram под учётной записью менеджера.');
      if (response.status === 503) throw new Error('Панель заказов появится после миграции базы.');
      if (!response.ok) throw new Error('Не удалось загрузить заказы.');
      const page = await response.json();
      if (!Array.isArray(page)) throw new Error('Неверный формат списка заказов.');
      let added = 0;
      for (const row of page) {
        if (!seen.has(row.id)) { seen.add(row.id); rows.push(row); added++; }
      }
      if (page.length < 100) break;
      if (!added) throw new Error('Не удалось загрузить следующую страницу заказов.');
    }
    if (version !== orderLoadVersion) return;
    currentOrders = rows;
    ordersLoaded = true;
    visibleOrderLimit = 50;
    renderOrderSummary();
    renderOrders();
  } catch (error) { if (version === orderLoadVersion) state.textContent = error.message; }
}

function renderOrderSummary() {
  const period = ordersInPeriod(currentOrders, dateFrom.value, dateTo.value);
  const completed = period.filter(order => order.status === 'Выполнен');
  const metrics = [
    ['Всего заказов', period.length],
    ['Новые', period.filter(order => order.status === 'Новый').length],
    ['В работе', period.filter(order => order.status === 'В работе').length],
    ['Сумма выполненных', `${completed.reduce((sum, order) => sum + Number(order.total || 0), 0).toLocaleString('ru-RU')} сум`],
  ];
  summary.replaceChildren();
  for (const [label, value] of metrics) {
    const card = document.createElement('div'); card.className = 'summary-card';
    const caption = document.createElement('span'); caption.className = 'muted'; caption.textContent = label;
    const number = document.createElement('strong'); number.textContent = value;
    card.append(caption, number); summary.append(card);
  }
}

function ordersInPeriod(rows, from, to) {
  if (!from && !to) return rows;
  return rows.filter(order => {
    const day = typeof order.created_at === 'string' ? order.created_at.slice(0, 10) : '';
    return /^\d{4}-\d{2}-\d{2}$/.test(day) && (!from || day >= from) && (!to || day <= to);
  });
}

function renderOrders() {
  if (!ordersLoaded) return;
  const status = statusFilter.value;
  const id = idFilter.value.trim();
  const period = ordersInPeriod(currentOrders, dateFrom.value, dateTo.value);
  const visible = period.filter(order => (!status || order.status === status) && (!id || String(order.id) === id));
  orders.replaceChildren();
  state.textContent = visible.length ? `Показано заказов: ${Math.min(visible.length, visibleOrderLimit)} из ${period.length} за период` : 'Заказов по выбранным условиям нет.';
  for (const order of visible.slice(0, visibleOrderLimit)) orders.append(renderOrder(order));
  document.querySelector('#more-orders').hidden = visible.length <= visibleOrderLimit;
}

statusFilter.addEventListener('change', () => { visibleOrderLimit = 50; renderOrders(); });
idFilter.addEventListener('input', () => { visibleOrderLimit = 50; renderOrders(); });
document.querySelector('#more-orders').addEventListener('click', () => { visibleOrderLimit += 50; renderOrders(); });
function refreshOrderPeriod() {
  dateFrom.max = dateTo.value || '';
  dateTo.min = dateFrom.value || '';
  if (!ordersLoaded) return;
  renderOrderSummary();
  renderOrders();
}
dateFrom.addEventListener('change', refreshOrderPeriod);
dateTo.addEventListener('change', refreshOrderPeriod);
document.querySelector('#clear-order-dates').addEventListener('click', () => {
  dateFrom.value = '';
  dateTo.value = '';
  refreshOrderPeriod();
});

function renderOrder(order) {
  const card = document.createElement('article'); card.className = 'order';
  const title = document.createElement('div'); title.className = 'top';
  const heading = document.createElement('strong'); heading.textContent = `Заказ №${order.id} · ${order.total.toLocaleString('ru-RU')} сум`;
  const status = document.createElement('span'); status.textContent = order.status;
  title.append(heading, status);
  const customer = document.createElement('p'); customer.className = 'muted';
  customer.textContent = `${order.customer.name || 'Клиент'} · ${order.customer.phone || 'Телефон не указан'} · Telegram ID ${order.customer.telegram_id}`;
  const delivery = document.createElement('p'); delivery.textContent = `${order.delivery_type === 'delivery' ? 'Доставка' : 'Самовывоз'}: ${order.address || 'адрес не указан'}`;
  const payment = document.createElement('p'); payment.className = 'muted'; payment.textContent = `Оплата: ${order.payment_method || 'не указана'}`;
  const date = document.createElement('p'); date.className = 'muted'; date.textContent = order.created_at ? `Дата: ${order.created_at.replace('T', ' ').slice(0, 16)}` : 'Дата не указана';
  const items = document.createElement('ul'); items.className = 'items';
  for (const item of order.items || []) {
    const line = document.createElement('li');
    line.textContent = `${item.name} × ${item.quantity} · ${Number(item.price).toLocaleString('ru-RU')} сум`;
    items.append(line);
  }
  const actions = document.createElement('div'); actions.className = 'actions';
  const nextActions = order.status === 'Новый' ? [['Взять в работу','В работе'], ['Отменить','Отменён']]
    : order.status === 'В работе' ? [['Завершить','Выполнен'], ['Отменить','Отменён']] : [];
  for (const [label, value] of nextActions) {
    const button = document.createElement('button'); button.className = 'secondary'; button.textContent = label;
    button.addEventListener('click', () => updateStatus(order.id, value)); actions.append(button);
  }
  card.append(title, date, customer, delivery, payment, items, actions); return card;
}

async function updateStatus(id, status) {
  const response = await fetch(`/api/v1/admin/orders/${id}/status`, { method: 'PATCH', headers: authHeaders(), body: JSON.stringify({ status }) });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    state.textContent = response.status === 409 ? (detail.detail || 'Статус уже изменился.')
      : response.status === 403 ? 'Нет прав для изменения заказа.' : 'Не удалось изменить статус.';
    return;
  }
  await loadOrders();
}

async function catalogRequest(path, options = {}) {
  const response = await fetch(path, { ...options, headers: authHeaders() });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || 'Не удалось изменить меню.');
  return data;
}

async function loadCatalog() {
  catalogState.textContent = 'Загружаем меню…';
  catalog.replaceChildren();
  try {
    const [items, photos] = await Promise.all([
      catalogRequest('/api/v1/admin/menu'),
      catalogRequest('/api/v1/admin/menu/photos'),
    ]);
    photoSelect.replaceChildren(new Option('Без фото', ''));
    for (const photo of photos) photoSelect.add(new Option(photo, photo));
    catalogEntries = items.map(item => ({ item, element: renderCatalogItem(item, photos) }));
    for (const entry of catalogEntries) catalog.append(entry.element);
    const categoryFilter = document.querySelector('#catalog-category');
    const previous = categoryFilter.value;
    categoryFilter.replaceChildren(new Option('Все категории', ''));
    for (const category of [...new Set(items.map(item => item.category).filter(Boolean))].sort()) {
      categoryFilter.add(new Option(categoryLabel(category), category));
    }
    categoryFilter.value = [...categoryFilter.options].some(option => option.value === previous) ? previous : '';
    filterCatalog();
  } catch (error) {
    catalogState.textContent = error.message;
  }
}

function categoryLabel(category) {
  return ({ pizza: 'Пицца', salad: 'Салаты', snack: 'Закуски' })[category] || category;
}

function matchesCatalog(item, search, category, availability) {
  const text = [item.name, item.description, item.category, categoryLabel(item.category)].join(' ').toLocaleLowerCase();
  return (!search || text.includes(search.trim().toLocaleLowerCase()))
    && (!category || item.category === category)
    && (!availability || Boolean(item.is_available) === (availability === 'available'));
}

function filterCatalog() {
  const search = document.querySelector('#catalog-search').value;
  const category = document.querySelector('#catalog-category').value;
  const availability = document.querySelector('#catalog-availability').value;
  let count = 0;
  for (const entry of catalogEntries) {
    const visible = matchesCatalog(entry.item, search, category, availability);
    entry.element.hidden = !visible;
    if (visible) count++;
  }
  catalogState.textContent = `Показано позиций: ${count} из ${catalogEntries.length}`;
}
document.querySelector('#catalog-search').addEventListener('input', filterCatalog);
document.querySelector('#catalog-category').addEventListener('change', filterCatalog);
document.querySelector('#catalog-availability').addEventListener('change', filterCatalog);

function renderCatalogItem(item, photos) {
  const form = document.createElement('form'); form.className = 'catalog-item';
  const label = document.createElement('label'); label.className = 'catalog-name'; label.textContent = `Позиция №${item.id}`;
  const available = document.createElement('label');
  const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.name = 'is_available'; checkbox.checked = item.is_available;
  available.append(checkbox, document.createTextNode(' В продаже'));
  const name = document.createElement('input'); name.name = 'name'; name.required = true; name.maxLength = 120; name.value = item.name;
  const category = document.createElement('input'); category.name = 'category'; category.required = true; category.maxLength = 40; category.value = item.category; category.setAttribute('list', 'category-options');
  const price = document.createElement('input'); price.name = 'price'; price.type = 'number'; price.min = '1'; price.step = '1'; price.required = true; price.value = item.price;
  const photo = document.createElement('select'); photo.name = 'photo';
  photo.add(new Option('Без фото', ''));
  for (const file of photos) photo.add(new Option(file, file));
  photo.value = item.photo || '';
  const description = document.createElement('textarea'); description.name = 'description'; description.maxLength = 1000; description.value = item.description || '';
  const save = document.createElement('button'); save.type = 'submit'; save.textContent = 'Сохранить';
  form.append(label, available, name, category, price, photo, description, save);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const body = {
      name: name.value,
      category: category.value,
      price: Number(price.value),
      description: description.value,
      photo: photo.value || null,
      is_available: checkbox.checked,
    };
    try {
      await catalogRequest(`/api/v1/admin/menu/${item.id}`, { method: 'PATCH', body: JSON.stringify(body) });
      await loadCatalog();
    } catch (error) { catalogState.textContent = error.message; }
  });
  return form;
}

document.querySelector('#new-item-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const body = {
    name: data.get('name'), category: data.get('category'), price: Number(data.get('price')),
    description: data.get('description') || null, photo: data.get('photo') || null,
  };
  try {
    await catalogRequest('/api/v1/admin/menu', { method: 'POST', body: JSON.stringify(body) });
    form.reset();
    form.elements.category.value = 'pizza';
    await loadCatalog();
  } catch (error) { catalogState.textContent = error.message; }
});

document.querySelector('#refresh').addEventListener('click', () => { loadOrders(); loadCatalog(); });
function showPanel() {
  const catalogOpen = window.location.hash === '#catalog-panel';
  const reportsOpen = window.location.hash === '#reports-panel';
  document.querySelector('#orders-panel').hidden = catalogOpen || reportsOpen;
  document.querySelector('#catalog-panel').hidden = !catalogOpen;
  document.querySelector('#reports-panel').hidden = !reportsOpen;
  document.querySelector('#orders-link').setAttribute('aria-current', catalogOpen || reportsOpen ? 'false' : 'page');
  document.querySelector('#catalog-link').setAttribute('aria-current', catalogOpen ? 'page' : 'false');
  document.querySelector('#reports-link').setAttribute('aria-current', reportsOpen ? 'page' : 'false');
}
document.querySelector('#back-to-orders').addEventListener('click', () => { window.location.hash = '#orders-panel'; });
window.addEventListener('hashchange', showPanel);
showPanel();
loadOrders();
loadCatalog();
