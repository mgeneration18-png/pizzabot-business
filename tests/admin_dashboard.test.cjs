const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function createDashboard() {
  const elements = new Map();
  function element() {
    return {
      value: '', textContent: '', children: [],
      append(...children) { this.children.push(...children); },
      replaceChildren(...children) { this.children = children; },
      addEventListener() {},
      setAttribute() {},
    };
  }
  const document = {
    querySelector(selector) {
      if (!elements.has(selector)) elements.set(selector, element());
      return elements.get(selector);
    },
    createElement: element,
  };
  const context = vm.createContext({
    document, window: { location: { search: '', hash: '' }, addEventListener() {} }, URLSearchParams,
    fetch: () => new Promise(() => {}),
  });
  const source = fs.readFileSync(path.join(__dirname, '../adminapp/assets/admin.js'), 'utf8');
  vm.runInContext(source, context);
  vm.runInContext("renderOrder = order => order", context);
  return { context, document };
}

test('summary counts orders and sums only completed orders', () => {
  const { context, document } = createDashboard();
  vm.runInContext(`currentOrders = [
    {id: 1, status: 'Новый', total: 100},
    {id: 2, status: 'В работе', total: 200},
    {id: 3, status: 'Выполнен', total: 300},
    {id: 4, status: 'Отменён', total: 400}
  ]; renderOrderSummary();`, context);
  const cards = document.querySelector('#order-summary').children;
  assert.deepEqual(cards.map(card => String(card.children[1].textContent)), ['4', '1', '1', '300 сум']);
});

test('filters combine status and exact order number', () => {
  const { context, document } = createDashboard();
  vm.runInContext(`currentOrders = [
    {id: 1, status: 'Новый'}, {id: 12, status: 'В работе'}, {id: 13, status: 'Новый'}
  ]; ordersLoaded = true;`, context);
  document.querySelector('#order-status-filter').value = 'Новый';
  document.querySelector('#order-id-filter').value = '13';
  vm.runInContext('renderOrders()', context);
  assert.deepEqual(document.querySelector('#orders').children.map(order => order.id), [13]);
  document.querySelector('#order-id-filter').value = '12';
  vm.runInContext('renderOrders()', context);
  assert.equal(document.querySelector('#orders').children.length, 0);
});

test('period includes both boundary dates and skips undated orders when filtered', () => {
  const { context } = createDashboard();
  const rows = [
    { id: 1, created_at: '2026-12-14T10:00:00' },
    { id: 2, created_at: '2026-12-15T23:59:59' },
    { id: 3, created_at: '2026-12-16T00:00:00' },
    { id: 4, created_at: null },
  ];
  const filter = vm.runInContext('ordersInPeriod', context);
  assert.deepEqual(Array.from(filter(rows, '2026-12-14', '2026-12-15'), row => row.id), [1, 2]);
  assert.equal(filter(rows, '', '').length, 4);
  assert.equal(filter(rows, '2026-12-16', '').length, 1);
});
