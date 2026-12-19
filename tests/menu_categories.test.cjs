const test = require('node:test');
const assert = require('node:assert/strict');
const { categoryKey, filterProducts, labels } = require('../miniapp/categories.js');

test('recognizes menu categories in Russian, Uzbek and English', () => {
  for (const value of ['pizza', 'Пицца', 'Pitsa']) assert.equal(categoryKey(value), 'pizza');
  for (const value of ['salad', 'Салаты', 'Salatlar']) assert.equal(categoryKey(value), 'salad');
  for (const value of ['snack', 'Закуски', 'Gazaklar']) assert.equal(categoryKey(value), 'snack');
  assert.equal(labels.salad.uz, 'Salatlar');
});

test('filters products and preserves other categories', () => {
  const products = [
    { id: 1, category: 'pizza' }, { id: 2, category: 'salad' },
    { id: 3, category: 'snack' }, { id: 4, category: 'drinks' },
  ];
  assert.deepEqual(filterProducts(products, 'salad').map(item => item.id), [2]);
  assert.deepEqual(filterProducts(products, 'other').map(item => item.id), [4]);
  assert.equal(filterProducts(products, 'all').length, 4);
});
