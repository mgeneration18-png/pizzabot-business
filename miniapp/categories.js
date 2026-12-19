(function (root) {
  const labels = {
    all: { ru: 'Все', uz: 'Barchasi' },
    pizza: { ru: 'Пицца', uz: 'Pitsa' },
    salad: { ru: 'Салаты', uz: 'Salatlar' },
    snack: { ru: 'Закуски', uz: 'Gazaklar' },
    other: { ru: 'Другое', uz: 'Boshqa' },
  };
  const aliases = {
    pizza: ['pizza', 'pizzas', 'пицца', 'пиццы', 'pitsa', 'pitsalar'],
    salad: ['salad', 'salads', 'салат', 'салаты', 'salat', 'salatlar'],
    snack: ['snack', 'snacks', 'appetizer', 'appetizers', 'закуска', 'закуски', 'gazak', 'gazaklar'],
  };
  function categoryKey(value) {
    const normalized = String(value || '').trim().toLocaleLowerCase();
    return Object.keys(aliases).find(key => aliases[key].includes(normalized)) || 'other';
  }
  function filterProducts(products, category) {
    return category === 'all' ? products : products.filter(product => categoryKey(product.category) === category);
  }
  const api = { labels, categoryKey, filterProducts };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.PizzaCategories = api;
})(typeof window !== 'undefined' ? window : globalThis);
