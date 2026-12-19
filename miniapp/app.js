const tg = window.Telegram?.WebApp;
tg?.ready();
tg?.expand();

const API_BASE_URL = String(window.PIZZABOT_API_URL || "").replace(/\/+$/, "");
const TENANT_SLUG = new URLSearchParams(window.location.search).get("tenant")
  || window.PIZZABOT_TENANT_SLUG || "pizzabot";
let products = [];
let selectedCategory = "all";
let catalogLoaded = false;
let catalogLoading = true;
let usingCatalogSnapshot = false;
let submitting = false;
let checkoutIdempotencyKey = null;

const words = {
  ru: {
    subtitle: "Горячая пицца рядом", tag: "ИЗ ПЕЧИ — С ЛЮБОВЬЮ",
    title: "Твоя пицца.<br>Твой момент.", copy: "Выбирай любимую — остальное мы устроим.",
    menutag: "НАШЕ МЕНЮ", menutitle: "Выбирай вкус", itemsCount: "позиций",
    loading: "Загружаем меню…", loadError: "Не удалось загрузить меню. Проверьте соединение и обновите приложение.",
    checkout: "Оформление заказа",
    help: "Выберите доставку или самовывоз. Ранее сохранённые телефон и адрес подставятся автоматически.",
    delivery: "Доставка", dsub: "Привезём к вам", pickup: "Самовывоз", psub: "Заберёте сами",
    phoneTitle: "Телефон для связи", phoneHelp: "При желании отправьте новый номер через Telegram",
    sharePhone: "Поделиться номером", phoneDone: "Номер отправлен в чат с ботом",
    phoneError: "Разрешите Telegram отправить ваш номер", locationTitle: "Адрес доставки",
    locationHelp: "Можно отправить новую геопозицию или оставить сохранённый адрес",
    shareLocation: "Отправить геолокацию", locationDone: "Геопозиция добавлена к заказу",
    locationError: "Не удалось получить геопозицию. Разрешите доступ и попробуйте ещё раз.",
    paymentTitle: "Как оплатите?", cash: "Наличными", card: "Картой",
    submit: "Подтвердить заказ", secure: "Итог заказа проверит сервер перед сохранением.",
    cart: "Корзина", items: "позиций", orderSuccess: "Заказ №{id} принят. Получение: {delivery}. Адрес: {address}. Сумма: {total}. Оплата: {payment}.",
    chatFallback: "Продолжите оформление в чате с ботом.",
    apiError: "Не удалось подтвердить заказ через сервер. Попробуйте позже.",
    managerWarning: " Заказ сохранён, но менеджеру не удалось отправить уведомление.",
  },
  uz: {
    subtitle: "Yaqin atrofdagi issiq pitsa", tag: "MEHR BILAN PECHDAN",
    title: "Sizning pitsangiz.<br>Yoqimli lahza.", copy: "Sevimli ta’mni tanlang — qolganini biz hal qilamiz.",
    menutag: "BIZNING MENYU", menutitle: "Ta’mni tanlang", itemsCount: "ta mahsulot",
    loading: "Menyu yuklanmoqda…", loadError: "Menyuni yuklab bo‘lmadi. Ulanishni tekshirib, ilovani yangilang.",
    checkout: "Buyurtmani rasmiylashtirish",
    help: "Yetkazib berish yoki olib ketishni tanlang. Avval saqlangan telefon va manzil avtomatik ishlatiladi.",
    delivery: "Yetkazib berish", dsub: "Sizga olib boramiz", pickup: "Olib ketish", psub: "O‘zingiz olib ketasiz",
    phoneTitle: "Bog‘lanish uchun telefon", phoneHelp: "Xohlasangiz, yangi raqamni Telegram orqali yuboring",
    sharePhone: "Raqamni yuborish", phoneDone: "Raqam bot chatiga yuborildi",
    phoneError: "Telegram orqali raqam yuborishga ruxsat bering", locationTitle: "Yetkazib berish manzili",
    locationHelp: "Yangi joylashuvni yuboring yoki saqlangan manzildan foydalaning",
    shareLocation: "Joylashuvni yuborish", locationDone: "Joylashuv buyurtmaga qo‘shildi",
    locationError: "Joylashuv olinmadi. Ruxsat bering va qayta urinib ko‘ring.",
    paymentTitle: "Qanday to‘laysiz?", cash: "Naqd pul", card: "Karta orqali",
    submit: "Buyurtmani tasdiqlash", secure: "Buyurtma saqlanishidan oldin serverda tekshiriladi.",
    cart: "Savat", items: "ta mahsulot", orderSuccess: "{id}-buyurtma qabul qilindi. Olish: {delivery}. Manzil: {address}. Jami: {total}. To‘lov: {payment}.",
    chatFallback: "Buyurtmani bot chatida davom ettiring.",
    apiError: "Buyurtmani serverda tasdiqlab bo‘lmadi. Keyinroq urinib ko‘ring.",
    managerWarning: " Buyurtma saqlandi, ammo menejerga xabar yuborilmadi.",
  },
};

let lang = (tg?.initDataUnsafe?.user?.language_code || "ru").startsWith("uz") ? "uz" : "ru";
let cart = {};
let type = "delivery";
let payment = "cash";
let contactShared = false;
let locationData = null;

const $ = (id) => document.getElementById(id);
const money = (amount) => `${Number(amount).toLocaleString("ru-RU")} ${lang === "uz" ? "so'm" : "сум"}`;

function apiUrl(path) {
  return `${API_BASE_URL}${path}`;
}

async function apiRequest(path, options = {}) {
  const response = await fetch(apiUrl(path), {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-Tenant-Slug": TENANT_SLUG,
      ...(options.headers || {}),
    },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.detail || `API request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return data;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function setCheckoutStatus(text, kind = "") {
  $("checkout-status").textContent = text;
  $("checkout-status").classList.toggle("success", kind === "success");
  $("checkout-status").classList.toggle("error", kind === "error");
}

function resetIdempotencyKey() {
  checkoutIdempotencyKey = null;
}

function newIdempotencyKey() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(16).slice(2)}-${Math.random().toString(16).slice(2)}`;
}

function validateCheckout() {
  $("location-step").classList.toggle("hidden", type !== "delivery");
  $("submit").disabled = !catalogLoaded || submitting || Object.keys(cart).length === 0;
}

function renderCategories() {
  const nav = $("menu-categories");
  const keys = ['all', 'pizza', 'salad', 'snack'];
  if (products.some(product => PizzaCategories.categoryKey(product.category) === 'other')) keys.push('other');
  if (!keys.includes(selectedCategory)) selectedCategory = 'all';
  nav.replaceChildren();
  nav.setAttribute('aria-label', lang === 'ru' ? 'Разделы меню' : 'Menyu bo‘limlari');
  for (const key of keys) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = PizzaCategories.labels[key][lang];
    button.setAttribute('aria-pressed', String(key === selectedCategory));
    button.onclick = () => {
      selectedCategory = key;
      render();
      nav.querySelector('[aria-pressed="true"]')?.focus();
    };
    nav.append(button);
  }
  const back = $("back-to-categories");
  back.textContent = lang === 'ru' ? '← Все разделы' : '← Barcha bo‘limlar';
  back.classList.toggle('hidden', selectedCategory === 'all');
}

function render() {
  const w = words[lang];
  renderCategories();
  $("subtitle").textContent = w.subtitle;
  $("hero-tag").textContent = w.tag;
  $("hero-title").innerHTML = w.title;
  $("hero-copy").textContent = w.copy;
  $("menu-tag").textContent = w.menutag;
  $("menu-title").textContent = w.menutitle;
  $("menu-count").textContent = `${products.length} ${w.itemsCount}`;
  const sampleNotice = $("sample-notice");
  sampleNotice.classList.toggle("hidden", selectedCategory !== "all" || !products.some(p => p.demo));
  sampleNotice.textContent = lang === "ru"
    ? "Новинки · Салаты и закуски · Тестовые образцы"
    : "Yangiliklar · Salatlar va gazaklar · Sinov namunalari";
  $("checkout-title").textContent = w.checkout;
  $("checkout-help").textContent = w.help;
  $("delivery").textContent = w.delivery;
  $("delivery-sub").textContent = w.dsub;
  $("pickup").textContent = w.pickup;
  $("pickup-sub").textContent = w.psub;
  $("phone-title").textContent = w.phoneTitle;
  $("phone-help").textContent = w.phoneHelp;
  $("contact-label").textContent = w.sharePhone;
  $("location-title").textContent = w.locationTitle;
  $("location-help").textContent = w.locationHelp;
  $("location-label").textContent = w.shareLocation;
  $("payment-title").textContent = w.paymentTitle;
  $("cash-label").textContent = w.cash;
  $("card-label").textContent = w.card;
  $("submit").firstChild.textContent = submitting ? `${w.submit}…` : w.submit;
  $("secure").textContent = w.secure;
  $("cart-label").textContent = w.cart;
  $("lang").textContent = `${lang.toUpperCase()}⌄`;
  $("contact-status").textContent = contactShared ? w.phoneDone : "";
  $("location-status").textContent = locationData ? w.locationDone : "";

  if (catalogLoading) {
    $("products").innerHTML = `<p class="catalog-message">${escapeHtml(w.loading)}</p>`;
  } else if (!catalogLoaded || !products.length) {
    $("products").innerHTML = "";
  } else {
    const filteredProducts = PizzaCategories.filterProducts(products, selectedCategory);
    const visibleProducts = selectedCategory === "all"
      ? [...filteredProducts.filter(p => p.demo), ...filteredProducts.filter(p => !p.demo)]
      : filteredProducts;
    if (!visibleProducts.length) {
      $("products").innerHTML = '<p class="catalog-message">' + (lang === 'ru' ? 'В этом разделе пока нет позиций.' : 'Bu bo‘limda hozircha mahsulot yo‘q.') + '</p>';
    } else $("products").innerHTML = visibleProducts.map((product) => {
      const name = product.name[lang] || product.name.ru;
      const description = product.desc[lang] || product.desc.ru;
      const image = product.img ? escapeHtml(product.img) : "";
      const photo = image
        ? `<img src="${image}" alt="${escapeHtml(name)}" onerror="this.outerHTML='<div class=\'fallback\'>🍕</div>'">`
        : "<div class=\"fallback\">🍕</div>";
      const controls = product.demo
        ? `<span class="sample-label">${lang === "ru" ? "Тестовый образец" : "Sinov namunasi"}</span>`
        : cart[product.id]
        ? `<div class="qty"><button data-id="${product.id}" data-delta="-1">−</button>${cart[product.id]}<button data-id="${product.id}" data-delta="1">+</button></div>`
        : `<button class="add" data-id="${product.id}" data-delta="1">+</button>`;
      const interaction = product.demo ? "" : `tabindex="0" role="button" aria-label="${escapeHtml(name)}"`;
      return `<article class="card" data-product-id="${product.id}" ${interaction}><div class="photo">${photo}</div><div class="card-body"><h3>${escapeHtml(name)}</h3><p class="desc">${escapeHtml(description)}</p><div class="card-bottom">${product.demo ? "" : `<span class="price">${money(product.price)}</span>`}${controls}</div></div></article>`;
    }).join("");
  }

  const addProduct = (id, delta = 1) => {
    const productId = String(id);
    if (!products.some(product => product.id === productId && !product.demo)) return;
    cart[productId] = (cart[productId] || 0) + delta;
    if (cart[productId] <= 0) delete cart[productId];
    resetIdempotencyKey();
    setCheckoutStatus("");
    renderCart();
    render();
  };

  $("products").querySelectorAll(".card").forEach((card) => {
    card.onclick = (event) => {
      if (event.target.closest("button")) return;
      addProduct(card.dataset.productId);
    };
    card.onkeydown = (event) => {
      if ((event.key === "Enter" || event.key === " ") && !event.target.closest("button")) {
        event.preventDefault();
        addProduct(card.dataset.productId);
      }
    };
  });
  $("products").querySelectorAll("[data-id]").forEach((button) => {
    button.onclick = () => addProduct(button.dataset.id, Number(button.dataset.delta));
  });

  document.querySelectorAll(".choice-btn").forEach((button) => button.classList.toggle("selected", button.dataset.type === type));
  document.querySelectorAll(".payment-btn").forEach((button) => button.classList.toggle("selected", button.dataset.payment === payment));
  renderCart();
  validateCheckout();
}

function renderCart() {
  const count = Object.values(cart).reduce((sum, quantity) => sum + quantity, 0);
  const total = products.reduce((sum, product) => sum + product.price * (cart[product.id] || 0), 0);
  $("cartbar").classList.toggle("hidden", !count);
  $("cart-total").textContent = money(total);
  $("cart-count").textContent = `${count} ${words[lang].items}`;
}

function showContactStatus(ok) {
  contactShared = ok;
  $("contact-status").textContent = ok ? words[lang].phoneDone : words[lang].phoneError;
  $("contact-status").classList.toggle("success", ok);
  validateCheckout();
}

function receiveLocation(location) {
  if (!location || typeof location.latitude !== "number" || typeof location.longitude !== "number") {
    $("location-status").textContent = words[lang].locationError;
    $("location-status").classList.remove("success");
    return;
  }
  locationData = { latitude: location.latitude, longitude: location.longitude };
  resetIdempotencyKey();
  $("location-status").textContent = words[lang].locationDone;
  $("location-status").classList.add("success");
  validateCheckout();
}

async function loadCatalog() {
  catalogLoading = true;
  usingCatalogSnapshot = false;
  $("catalog-status").classList.remove("error");
  $("catalog-status").textContent = words[lang].loading;
  try {
    let data;
    try {
      data = await apiRequest("/api/v1/menu");
    } catch (error) {
      if (!window.PIZZABOT_CATALOG_FALLBACK) throw error;
      const response = await fetch(window.PIZZABOT_CATALOG_FALLBACK, { cache: "no-cache" });
      if (!response.ok) throw error;
      data = await response.json();
      usingCatalogSnapshot = true;
    }
    if (!Array.isArray(data)) throw new Error("Invalid catalog response");
    products = data.map((item) => {
      const id = Number(item.id);
      const price = Number(item.price);
      if (!Number.isSafeInteger(id) || id < 1 || !Number.isFinite(price) || price < 0) return null;
      const imagePath = typeof item.image === "string" && /^\/api\/v1\/media\/[A-Za-z0-9._-]+$/.test(item.image)
        ? item.image
        : "";
      return {
        id: String(id),
        name: { ru: String(item.name || ""), uz: String(item.name || "") },
        desc: { ru: String(item.description || ""), uz: String(item.description || "") },
        category: String(item.category || ""),
        price,
        img: usingCatalogSnapshot ? String(item.image || "") : (imagePath ? apiUrl(imagePath) : ""),
      };
    }).filter(Boolean);
    if (usingCatalogSnapshot) {
      const response = await fetch("demo-menu.json", { cache: "no-cache" });
      if (response.ok) {
        const samples = await response.json();
        if (Array.isArray(samples)) products.push(...samples.filter(p =>
          p.demo === true && /^demo-[a-z]+$/.test(p.id) && p.name && p.desc));
      }
    }
    catalogLoaded = true;
    catalogLoading = false;
    $("catalog-status").textContent = products.length ? "" : words[lang].loadError;
  } catch (error) {
    catalogLoaded = false;
    catalogLoading = false;
    $("catalog-status").textContent = words[lang].loadError;
  }
  $("catalog-status").classList.toggle("error", !catalogLoaded || !products.length);
  render();
}

async function submitOrder() {
  if (!Object.keys(cart).length || submitting) return;
  if (!tg) {
    alert("Откройте приложение через Telegram-бота.");
    return;
  }

  submitting = true;
  setCheckoutStatus("");
  if (!checkoutIdempotencyKey) checkoutIdempotencyKey = newIdempotencyKey();
  render();

  try {
    if (usingCatalogSnapshot && typeof tg.sendData === "function") {
      setCheckoutStatus(words[lang].chatFallback);
      tg.sendData(JSON.stringify({
        action: "checkout", cart, delivery_type: type, payment_method: payment,
        location: type === "delivery" ? locationData : null,
      }));
      return;
    }
    if (usingCatalogSnapshot) throw new Error("Telegram chat is required");
    const result = await apiRequest("/api/v1/orders", {
      method: "POST",
      headers: {
        Authorization: `tma ${tg.initData || ""}`,
        "Idempotency-Key": checkoutIdempotencyKey,
      },
      body: JSON.stringify({
        cart,
        delivery_type: type,
        payment_method: payment,
        location: type === "delivery" ? locationData : null,
      }),
    });
    const message = words[lang].orderSuccess
      .replace("{id}", result.order_id)
      .replace("{total}", money(result.total))
      .replace("{delivery}", result.delivery_type === "delivery" ? words[lang].delivery : words[lang].pickup)
      .replace("{address}", result.address || "—")
      .replace("{payment}", result.payment_method || "—");
    cart = {};
    checkoutIdempotencyKey = null;
    setCheckoutStatus(
      message + (result.manager_notified ? "" : words[lang].managerWarning),
      result.manager_notified ? "success" : "error",
    );
  } catch (error) {
    if ([401, 422].includes(error.status) && typeof tg.sendData === "function") {
      setCheckoutStatus(words[lang].chatFallback);
      tg.sendData(JSON.stringify({
        action: "checkout",
        cart,
        delivery_type: type,
        payment_method: payment,
        location: type === "delivery" ? locationData : null,
      }));
      return;
    }
    setCheckoutStatus(words[lang].apiError, "error");
  } finally {
    submitting = false;
    render();
  }
}

$("lang").onclick = () => {
  lang = lang === "ru" ? "uz" : "ru";
  render();
  if (catalogLoading) $("catalog-status").textContent = words[lang].loading;
  else if (!catalogLoaded) $("catalog-status").textContent = words[lang].loadError;
};
$("cart-button").onclick = () => {
  $("checkout").classList.remove("hidden");
  $("checkout").scrollIntoView({ behavior: "smooth", block: "center" });
};
document.querySelectorAll(".choice-btn").forEach((button) => button.onclick = () => {
  type = button.dataset.type;
  resetIdempotencyKey();
  setCheckoutStatus("");
  render();
});
document.querySelectorAll(".payment-btn").forEach((button) => button.onclick = () => {
  payment = button.dataset.payment;
  resetIdempotencyKey();
  setCheckoutStatus("");
  render();
});
$("contact-button").onclick = () => {
  if (!tg?.requestContact) {
    showContactStatus(false);
    return;
  }
  tg.requestContact((ok) => showContactStatus(Boolean(ok)));
};
$("location-button").onclick = () => {
  const manager = tg?.LocationManager;
  if (manager?.init && manager?.getLocation) {
    manager.init(() => manager.getLocation(receiveLocation));
    return;
  }
  if (navigator.geolocation) {
    navigator.geolocation.getCurrentPosition(
      (position) => receiveLocation(position.coords),
      () => receiveLocation(null),
      { enableHighAccuracy: true, timeout: 15000 },
    );
    return;
  }
  receiveLocation(null);
};
$("submit").onclick = submitOrder;
$("back-to-categories").onclick = () => {
  selectedCategory = 'all';
  render();
  $("menu-categories").querySelector('[aria-pressed="true"]')?.focus();
};

render();
loadCatalog();
