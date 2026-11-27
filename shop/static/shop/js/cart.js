/* ==========================================================
   555 Indian Fashion Store — Live Backend E-Commerce Client
   Connects Storefront UI to /api/v1/ (Cart, Variants, Wishlist,
   Checkout, KBZPay Manual Proof Upload, Search Autocomplete)
   With Bilingual EN / မြန်မာ Support
   ========================================================== */

(function () {
    function getCookie(name) {
        const match = document.cookie.match(new RegExp('(^|; )' + name + '=([^;]+)'));
        return match ? decodeURIComponent(match[2]) : '';
    }

    function escapeHtml(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function formatNumber(num) {
        const n = Math.round(Number(num) || 0);
        return n.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    }

    async function apiFetch(url, options = {}) {
        const headers = options.headers ? { ...options.headers } : {};
        if (!(options.body instanceof FormData) && !headers['Content-Type']) {
            headers['Content-Type'] = 'application/json';
        }
        const csrf = getCookie('csrftoken');
        if (csrf) headers['X-CSRFToken'] = csrf;

        const resp = await fetch(url, { credentials: 'same-origin', ...options, headers });
        const json = await resp.json().catch(() => ({}));
        if (!resp.ok || json.success === false) {
            const msg = json?.error?.message || `Request failed (${resp.status})`;
            throw new Error(msg);
        }
        return json;
    }

    // Light-dismiss polyfill fallback for <dialog closedby="any">
    function wireDialogFallback(dialog) {
        if (!dialog || 'closedBy' in HTMLDialogElement.prototype) return;
        const outside = (e) => {
            const r = dialog.getBoundingClientRect();
            return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
        };
        let pressedOutside = false;
        dialog.addEventListener('pointerdown', (e) => {
            if (dialog.getAttribute('closedby') === 'any') pressedOutside = outside(e);
        });
        dialog.addEventListener('pointerup', (e) => {
            if (dialog.getAttribute('closedby') === 'any' && pressedOutside && outside(e)) dialog.close();
        });
    }

    document.addEventListener('DOMContentLoaded', () => {
        const cartDrawer = document.getElementById('cart-drawer');
        const cartBackdrop = document.getElementById('cart-drawer-backdrop');
        const cartOpenBtn = document.getElementById('cart-open-btn');
        const cartCloseBtn = document.getElementById('cart-close-btn');
        const quickViewModal = document.getElementById('quick-view-modal');
        const quickViewCloseBtn = document.getElementById('quick-view-close-btn');
        const checkoutModal = document.getElementById('checkout-modal');
        const checkoutCloseBtn = document.getElementById('checkout-close-btn');

        wireDialogFallback(quickViewModal);
        wireDialogFallback(checkoutModal);

        let storeSettings = null;
        let currentCart = null;
        let currentQuickProduct = null;
        let activeOrderForPayment = null;

        const uiTranslations = {
            en: {
                brand_tagline: 'Indian Fashion & Essentials',
                search_placeholder: 'Search sarees, mhendi, accessories...',
                hero_subtitle: 'Boutique Collection',
                hero_title: 'Experience the Rich Elegance of Indian Traditions',
                hero_description: 'Browse our handpicked assortment of premium organic Mhendi, luxury fabrics, traditional sarees, and authentic puja items. Exclusively curated for Myanmar, with KBZPay and fast local delivery.',
                hero_cta: 'Start Shopping',
                all_collections: 'All Collections',
                sort_label: 'Sort By:',
                sort_newest: 'Newest First',
                sort_price_low: 'Price: Low to High',
                sort_price_high: 'Price: High to Low',
                showing_results: 'Showing results',
                for_category: 'for category',
                matching_query: 'matching query',
                clear_all_filters: 'Clear All Filters',
                empty_title: 'No Items Found',
                empty_desc: "We couldn't find any products matching your selection. Please adjust your search keyword or check other categories!",
                empty_btn: 'Show All Products',
                cart_title: 'My Shopping Bag',
                cart_subtotal_label: 'Subtotal:',
                cart_delivery_label: 'Delivery Charge:',
                cart_grand_total_label: 'Grand Total:',
                checkout_btn: 'Proceed to Checkout',
                btn_add_bag: 'Add to Bag 🛍️',
                nav_locations: '📍 Locations',
                nav_track: '📦 Track Order',
                nav_account: 'Account',
                cart_empty: 'Your shopping bag is empty.<br>Start adding beautiful items! 🛍️',
                free_delivery_success: '🎉 Your order gets FREE Delivery!',
                free_delivery_warning: 'Add {num} MMK more for FREE Delivery!',
                wa_free: 'FREE',
            },
            my: {
                brand_tagline: 'အိန္ဒိယဖက်ရှင်နှင့် လူသုံးကုန်ပစ္စည်းများ',
                search_placeholder: 'ဆာရီ၊ မဟန္ဒီ၊ အသုံးအဆောင်ပစ္စည်းများကို ရှာဖွေပါ...',
                hero_subtitle: 'လူကြိုက်များသော စုစည်းမှု',
                hero_title: 'ခန့်ညားထည်ဝါပြီး စွဲမက်ဖွယ်ကောင်းသော အိန္ဒိယရိုးရာအလှတရားများ',
                hero_description: 'သဘာဝအော်ဂဲနစ် မဟန္ဒီဆေးများ၊ အဆင့်မြင့် အထည်အလိပ်များ၊ ရိုးရာဆာရီများနှင့် စစ်မှန်သော ပူဂျာဝတ်ပြုပစ္စည်းများကို စုံလင်စွာ ရွေးချယ်ဝယ်ယူနိုင်ပါသည်။ KBZPay နှင့် မြန်ဆန်သော ပြည်တွင်းပို့ဆောင်မှုဖြင့် ပို့ဆောင်ပေးပါသည်။',
                hero_cta: 'စတင်ဝယ်ယူမည်',
                all_collections: 'ပစ္စည်းအားလုံး',
                sort_label: 'အစဉ်လိုက် စီရန်:',
                sort_newest: 'နောက်ဆုံးပေါ် အရင်ပြရန်',
                sort_price_low: 'ဈေးနှုန်း: အနိမ့်မှ အမြင့်',
                sort_price_high: 'ဈေးနှုန်း: အမြင့်မှ အနိမ့်',
                showing_results: 'ပြသထားသော ရလဒ်များ -',
                for_category: 'ကဏ္ဍ -',
                matching_query: 'ရှာဖွေမှု -',
                clear_all_filters: 'ဇကာစစ်မှုအားလုံးကို ဖယ်ရှားမည်',
                empty_title: 'မည်သည့်ပစ္စည်းမှ မတွေ့ရှိပါ',
                empty_desc: 'သင်ရွေးချယ်ထားသော စံနှုန်းများနှင့် ကိုက်ညီသည့် ပစ္စည်းများ မရှိသေးပါ။',
                empty_btn: 'ပစ္စည်းအားလုံး ပြန်ပြပါ',
                cart_title: 'ကျွန်ုပ်၏ ခြင်းတောင်း',
                cart_subtotal_label: 'စုစုပေါင်း ဈေးနှုန်း:',
                cart_delivery_label: 'ပို့ဆောင်ခ:',
                cart_grand_total_label: 'စုစုပေါင်း ကျသင့်ငွေ:',
                checkout_btn: 'အော်ဒါတင်ရန် ဆက်လက်လုပ်ဆောင်မည်',
                btn_add_bag: 'ခြင်းထဲထည့်မည် 🛍️',
                nav_locations: '📍 ဆိုင်ခွဲများ',
                nav_track: '📦 အော်ဒါစစ်ဆေးရန်',
                nav_account: 'အကောင့်',
                cart_empty: 'ခြင်းတောင်းထဲတွင် မည်သည့်ပစ္စည်းမှ မရှိသေးပါ။<br>လှပသောပစ္စည်းများကို စတင်ထည့်သွင်းလိုက်ပါ! 🛍️',
                free_delivery_success: '🎉 သင့်မှာယူမှုသည် ပို့ဆောင်ခ အခမဲ့ ရရှိပါပြီ!',
                free_delivery_warning: 'အခမဲ့ ပို့ဆောင်ခရရှိရန် နောက်ထပ် {num} MMK ထပ်ထည့်ပါ!',
                wa_free: 'အခမဲ့',
            },
        };

        let currentLang = localStorage.getItem('555_language') || 'en';

        function applyTranslations() {
            const langData = uiTranslations[currentLang] || uiTranslations.en;
            document.querySelectorAll('.lang-btn').forEach((b) => b.classList.remove('active'));
            const activeBtn = document.getElementById(`lang-btn-${currentLang}`);
            if (activeBtn) activeBtn.classList.add('active');

            document.querySelectorAll('[data-translate]').forEach((el) => {
                const key = el.getAttribute('data-translate');
                if (langData[key]) el.innerHTML = langData[key];
            });
            document.querySelectorAll('[data-translate-placeholder]').forEach((el) => {
                const key = el.getAttribute('data-translate-placeholder');
                if (langData[key]) el.placeholder = langData[key];
            });
            if (currentCart) renderCart(currentCart);
        }

        document.querySelectorAll('.lang-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
                currentLang = btn.dataset.lang || 'en';
                localStorage.setItem('555_language', currentLang);
                applyTranslations();
            });
        });

        // Sort & Size filters
        const sortSelect = document.getElementById('sort-select');
        if (sortSelect) {
            sortSelect.addEventListener('change', () => {
                const params = new URLSearchParams(window.location.search);
                params.set('sort', sortSelect.value);
                window.location.search = params.toString();
            });
        }
        const sizeFilterSelect = document.getElementById('size-filter-select');
        if (sizeFilterSelect) {
            sizeFilterSelect.addEventListener('change', () => {
                const params = new URLSearchParams(window.location.search);
                if (sizeFilterSelect.value) params.set('size', sizeFilterSelect.value);
                else params.delete('size');
                window.location.search = params.toString();
            });
        }

        // Cart drawer open/close
        function openCart() {
            cartDrawer?.classList.add('open');
            cartBackdrop?.classList.add('open');
        }
        function closeCart() {
            cartDrawer?.classList.remove('open');
            cartBackdrop?.classList.remove('open');
        }
        cartOpenBtn?.addEventListener('click', openCart);
        cartCloseBtn?.addEventListener('click', closeCart);
        cartBackdrop?.addEventListener('click', closeCart);

        function updateCartBadge(count) {
            document.querySelectorAll('.cart-badge').forEach((badge) => {
                badge.textContent = count;
                badge.style.display = count > 0 ? 'flex' : 'none';
            });
        }

        function renderCart(cart) {
            currentCart = cart;
            const langData = uiTranslations[currentLang] || uiTranslations.en;
            const listEl = document.getElementById('cart-items-list');
            const subEl = document.getElementById('cart-subtotal');
            const discRow = document.getElementById('cart-discount-row');
            const discEl = document.getElementById('cart-discount');
            const delFeeEl = document.getElementById('cart-delivery-fee');
            const delInfoEl = document.getElementById('cart-delivery-info');
            const grandEl = document.getElementById('cart-grandtotal');
            const warnEl = document.getElementById('cart-warnings');
            const checkoutBtn = document.getElementById('cart-checkout-btn');
            const couponStatus = document.getElementById('cart-coupon-status');

            if (!listEl) return;
            updateCartBadge(cart.item_count || 0);

            if (warnEl) {
                if (cart.warnings && cart.warnings.length) {
                    warnEl.hidden = false;
                    warnEl.innerHTML = cart.warnings.map((w) => `<div>⚠️ ${escapeHtml(w)}</div>`).join('');
                } else {
                    warnEl.hidden = true;
                    warnEl.innerHTML = '';
                }
            }

            if (couponStatus) {
                if (cart.coupon) {
                    couponStatus.innerHTML = `Applied: <strong>${escapeHtml(cart.coupon.code)}</strong> (-${formatNumber(cart.coupon.discount_amount)} MMK) <button type="button" id="remove-coupon-btn" class="link-btn">Remove</button>`;
                    document.getElementById('remove-coupon-btn')?.addEventListener('click', async () => {
                        const res = await apiFetch('/api/v1/cart/coupon', { method: 'DELETE' });
                        renderCart(res.data.cart);
                    });
                } else {
                    couponStatus.textContent = '';
                }
            }

            if (!cart.items || cart.items.length === 0) {
                listEl.innerHTML = `<div class="cart-empty-msg">${langData.cart_empty}</div>`;
                if (subEl) subEl.textContent = '0 MMK';
                if (discRow) discRow.hidden = true;
                if (delFeeEl) {
                    delFeeEl.className = 'delivery-fee-value is-free';
                    delFeeEl.textContent = langData.wa_free;
                }
                if (delInfoEl) {
                    delInfoEl.className = 'cart-delivery-info';
                    delInfoEl.textContent = '';
                }
                if (grandEl) grandEl.textContent = '0 MMK';
                if (checkoutBtn) checkoutBtn.disabled = true;
                return;
            }

            if (checkoutBtn) checkoutBtn.disabled = false;
            listEl.innerHTML = cart.items.map((item) => `
                <div class="cart-item" data-item-id="${item.id}">
                    <img src="${escapeHtml(item.image_url || 'https://via.placeholder.com/70')}" alt="${escapeHtml(item.product_name)}" class="cart-item-img">
                    <div class="cart-item-info">
                        <h4 class="cart-item-title">${escapeHtml(item.product_name)}</h4>
                        <div class="cart-item-variant">${escapeHtml(item.size)} / ${escapeHtml(item.color)}</div>
                        <div class="cart-item-price">${formatNumber(item.unit_price)} MMK</div>
                        <div class="cart-item-actions">
                            <div class="qty-control">
                                <button type="button" class="qty-btn js-qty-minus" data-item-id="${item.id}" data-qty="${item.quantity - 1}" aria-label="Decrease quantity">-</button>
                                <span class="qty-number">${item.quantity}</span>
                                <button type="button" class="qty-btn js-qty-plus" data-item-id="${item.id}" data-qty="${item.quantity + 1}" aria-label="Increase quantity">+</button>
                            </div>
                            <button type="button" class="cart-item-remove js-remove-item" data-item-id="${item.id}">
                                ${currentLang === 'my' ? 'ဖယ်ရှားမည်' : 'Remove'}
                            </button>
                        </div>
                    </div>
                </div>
            `).join('');

            const sub = Number(cart.subtotal || 0);
            const disc = Number(cart.discount_total || 0);
            const ship = Number(cart.shipping_fee || 0);
            const threshold = Number(cart.free_shipping_threshold || 100000);

            if (subEl) subEl.textContent = `${formatNumber(sub)} MMK`;
            if (discRow && discEl) {
                discRow.hidden = disc <= 0;
                discEl.textContent = `-${formatNumber(disc)} MMK`;
            }
            if (delFeeEl) {
                if (ship <= 0) {
                    delFeeEl.className = 'delivery-fee-value is-free';
                    delFeeEl.textContent = langData.wa_free;
                } else {
                    delFeeEl.className = 'delivery-fee-value';
                    delFeeEl.textContent = `${formatNumber(ship)} MMK`;
                }
            }
            if (delInfoEl) {
                if (sub - disc >= threshold) {
                    delInfoEl.textContent = langData.free_delivery_success;
                    delInfoEl.className = 'cart-delivery-info is-free';
                } else {
                    const diff = Math.max(0, threshold - (sub - disc));
                    delInfoEl.textContent = langData.free_delivery_warning.replace('{num}', formatNumber(diff));
                    delInfoEl.className = 'cart-delivery-info';
                }
            }
            if (grandEl) grandEl.textContent = `${formatNumber(cart.grand_total)} MMK`;
        }

        // Delegate cart item actions
        document.getElementById('cart-items-list')?.addEventListener('click', async (e) => {
            const btn = e.target.closest('button');
            if (!btn) return;
            const itemId = btn.dataset.itemId;
            try {
                if (btn.classList.contains('js-qty-minus') || btn.classList.contains('js-qty-plus')) {
                    const qty = Number(btn.dataset.qty);
                    const res = await apiFetch(`/api/v1/cart/items/${itemId}`, {
                        method: qty <= 0 ? 'DELETE' : 'PATCH',
                        body: qty <= 0 ? undefined : JSON.stringify({ quantity: qty }),
                    });
                    renderCart(res.data.cart);
                } else if (btn.classList.contains('js-remove-item')) {
                    const res = await apiFetch(`/api/v1/cart/items/${itemId}`, { method: 'DELETE' });
                    renderCart(res.data.cart);
                }
            } catch (err) {
                alert(err.message);
            }
        });

        // Coupon submit
        document.getElementById('cart-coupon-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const code = document.getElementById('cart-coupon-input')?.value.trim();
            if (!code) return;
            try {
                const res = await apiFetch('/api/v1/cart/coupon', {
                    method: 'POST',
                    body: JSON.stringify({ code }),
                });
                renderCart(res.data.cart);
            } catch (err) {
                const cs = document.getElementById('cart-coupon-status');
                if (cs) cs.innerHTML = `<span class="text-brand-error">${escapeHtml(err.message)}</span>`;
            }
        });

        // Quick Add from product card
        document.querySelectorAll('.js-quick-add').forEach((btn) => {
            btn.addEventListener('click', async () => {
                const variantId = btn.dataset.variantId;
                const productId = btn.dataset.productId;
                if (!variantId && !productId) return;
                btn.disabled = true;
                try {
                    const res = await apiFetch('/api/v1/cart/items', {
                        method: 'POST',
                        body: JSON.stringify({ variant_id: variantId ? Number(variantId) : null, product_id: Number(productId), quantity: 1 }),
                    });
                    renderCart(res.data.cart);
                    openCart();
                } catch (err) {
                    alert(err.message);
                } finally {
                    btn.disabled = false;
                }
            });
        });

        // Quick View Modal
        async function openQuickViewById(productId) {
            try {
                const res = await apiFetch(`/api/v1/products/${productId}`);
                const p = res.data.product;
                currentQuickProduct = p;

                document.getElementById('modal-img').src = p.main_image_url || 'https://via.placeholder.com/400';
                document.getElementById('modal-category').textContent = p.category?.name || '';
                document.getElementById('modal-title').textContent = p.name;
                document.getElementById('modal-description').textContent = p.description || p.short_description || '';

                const thumbsBox = document.getElementById('modal-gallery-thumbs');
                if (thumbsBox) {
                    thumbsBox.innerHTML = (p.images || []).map((img) => `
                        <button type="button" class="thumb-btn" data-url="${escapeHtml(img.url)}">
                            <img src="${escapeHtml(img.url)}" alt="${escapeHtml(img.alt_text || p.name)}">
                        </button>
                    `).join('');
                    thumbsBox.querySelectorAll('.thumb-btn').forEach((tb) => {
                        tb.addEventListener('click', () => {
                            document.getElementById('modal-img').src = tb.dataset.url;
                        });
                    });
                }

                const variantSelect = document.getElementById('modal-variant-select');
                const variants = (p.variants || []).filter((v) => v.is_active);
                variantSelect.innerHTML = variants.map((v) => `
                    <option value="${v.id}" ${v.available_qty <= 0 ? 'disabled' : ''}>
                        ${escapeHtml(v.size)} / ${escapeHtml(v.color)} — ${formatNumber(v.price)} MMK (${v.available_qty > 0 ? v.available_qty + ' in stock' : 'Sold out'})
                    </option>
                `).join('');

                function updateModalVariantUI() {
                    const selected = variants.find((v) => String(v.id) === variantSelect.value) || variants[0];
                    const statusEl = document.getElementById('modal-status');
                    const addBtn = document.getElementById('modal-add-to-cart-btn');
                    const priceEl = document.getElementById('modal-price');
                    if (!selected) {
                        statusEl.className = 'modal-status-badge sold-out';
                        statusEl.textContent = 'Out of Stock';
                        addBtn.disabled = true;
                        return;
                    }
                    priceEl.textContent = `${formatNumber(selected.price)} MMK`;
                    statusEl.className = 'modal-status-badge';
                    if (selected.available_qty <= 0) {
                        statusEl.classList.add('sold-out');
                        statusEl.textContent = 'Sold Out';
                        addBtn.disabled = true;
                    } else if (selected.available_qty <= 3) {
                        statusEl.classList.add('low-stock');
                        statusEl.textContent = `Only ${selected.available_qty} Left`;
                        addBtn.disabled = false;
                    } else {
                        statusEl.classList.add('in-stock');
                        statusEl.textContent = 'In Stock';
                        addBtn.disabled = false;
                    }
                }
                variantSelect.onchange = updateModalVariantUI;
                updateModalVariantUI();

                const revSummary = document.getElementById('modal-reviews-summary');
                if (revSummary) {
                    revSummary.textContent = p.review_count > 0
                        ? `⭐ ${p.rating_avg} / 5 (${p.review_count} verified store reviews)`
                        : '⭐ No reviews yet';
                }

                quickViewModal.showModal();
            } catch (err) {
                alert(err.message);
            }
        }

        document.querySelectorAll('.js-open-quickview').forEach((el) => {
            el.addEventListener('click', () => openQuickViewById(el.dataset.productId));
        });
        quickViewCloseBtn?.addEventListener('click', () => quickViewModal?.close());

        document.getElementById('modal-add-to-cart-btn')?.addEventListener('click', async () => {
            const variantId = document.getElementById('modal-variant-select')?.value;
            if (!variantId) return;
            try {
                const res = await apiFetch('/api/v1/cart/items', {
                    method: 'POST',
                    body: JSON.stringify({ variant_id: Number(variantId), quantity: 1 }),
                });
                quickViewModal?.close();
                renderCart(res.data.cart);
                openCart();
            } catch (err) {
                alert(err.message);
            }
        });

        document.getElementById('modal-wishlist-btn')?.addEventListener('click', async () => {
            if (!currentQuickProduct) return;
            const variantId = document.getElementById('modal-variant-select')?.value;
            try {
                await apiFetch('/api/v1/wishlist/items', {
                    method: 'POST',
                    body: JSON.stringify({ product_id: currentQuickProduct.id, variant_id: variantId ? Number(variantId) : null }),
                });
                alert('Added to your wishlist!');
            } catch (err) {
                if (err.message.toLowerCase().includes('authentication')) {
                    window.location.href = '/account/';
                } else {
                    alert(err.message);
                }
            }
        });

        // Search autocomplete
        const searchInput = document.getElementById('search-input');
        const autoBox = document.getElementById('search-autocomplete');
        let autoTimer = null;
        searchInput?.addEventListener('input', () => {
            clearTimeout(autoTimer);
            const q = searchInput.value.trim();
            if (q.length < 2) {
                if (autoBox) autoBox.hidden = true;
                return;
            }
            autoTimer = setTimeout(async () => {
                try {
                    const res = await apiFetch(`/api/v1/search/autocomplete?q=${encodeURIComponent(q)}`);
                    const list = res.data.suggestions || [];
                    if (!list.length) {
                        autoBox.hidden = true;
                        return;
                    }
                    autoBox.innerHTML = list.map((s) => `
                        <button type="button" class="autocomplete-item" data-id="${s.id}">
                            <span>${escapeHtml(s.name)}</span>
                            <span style="color:var(--primary-maroon);font-weight:700;">${formatNumber(s.price)} MMK</span>
                        </button>
                    `).join('');
                    autoBox.hidden = false;
                    autoBox.querySelectorAll('.autocomplete-item').forEach((item) => {
                        item.addEventListener('click', () => {
                            autoBox.hidden = true;
                            openQuickViewById(item.dataset.id);
                        });
                    });
                } catch (_) {
                    autoBox.hidden = true;
                }
            }, 220);
        });

        // Checkout flow
        async function openCheckoutDialog() {
            if (!currentCart || !currentCart.items || !currentCart.items.length) return;
            document.getElementById('checkout-step-form').hidden = false;
            document.getElementById('checkout-step-payment').hidden = true;
            document.getElementById('checkout-error-msg').hidden = true;

            // Load zones & saved addresses if signed in
            try {
                const zRes = await apiFetch('/api/v1/shipping/zones');
                const dl = document.getElementById('township-datalist');
                if (dl) {
                    dl.innerHTML = (zRes.data.zones || []).map((z) => `<option value="${escapeHtml(z.township)}">${escapeHtml(z.township)} (${escapeHtml(z.city)} - ${formatNumber(z.base_fee)} MMK)</option>`).join('');
                }
            } catch (_) {}

            try {
                const meRes = await apiFetch('/api/v1/auth/me');
                const user = meRes.data.user;
                document.getElementById('co-name').value ||= user.full_name || '';
                document.getElementById('co-phone').value ||= user.phone || '';
                document.getElementById('co-email').value ||= user.email || '';

                const addrRes = await apiFetch('/api/v1/addresses');
                const addrs = addrRes.data.addresses || [];
                const savedBar = document.getElementById('checkout-saved-addresses');
                const addrSel = document.getElementById('checkout-address-select');
                if (addrs.length && savedBar && addrSel) {
                    savedBar.hidden = false;
                    addrSel.innerHTML = `<option value="">-- Enter new address --</option>` + addrs.map((a) =>
                        `<option value="${a.id}" ${a.is_default ? 'selected' : ''}>${escapeHtml(a.label)}: ${escapeHtml(a.recipient_name)} - ${escapeHtml(a.township)}, ${escapeHtml(a.city)}</option>`
                    ).join('');
                    const applyAddr = () => {
                        const sel = addrs.find((a) => String(a.id) === addrSel.value);
                        if (sel) {
                            document.getElementById('co-name').value = sel.recipient_name;
                            document.getElementById('co-phone').value = sel.phone;
                            document.getElementById('co-township').value = sel.township;
                            document.getElementById('co-city').value = sel.city;
                            document.getElementById('co-address').value = sel.address_line1;
                        }
                    };
                    addrSel.onchange = applyAddr;
                    applyAddr();
                }
            } catch (_) {}

            const summaryBox = document.getElementById('checkout-summary-box');
            if (summaryBox) {
                summaryBox.innerHTML = `
                    <div><strong>Items (${currentCart.item_count}):</strong> ${formatNumber(currentCart.subtotal)} MMK</div>
                    <div><strong>Delivery Estimate:</strong> ${Number(currentCart.shipping_fee) <= 0 ? 'FREE' : formatNumber(currentCart.shipping_fee) + ' MMK'}</div>
                    <div style="font-size:1.1rem;color:var(--primary-maroon);font-weight:700;margin-top:4px;">Total: ${formatNumber(currentCart.grand_total)} MMK</div>
                `;
            }
            closeCart();
            checkoutModal.showModal();
        }

        document.getElementById('cart-checkout-btn')?.addEventListener('click', openCheckoutDialog);
        checkoutCloseBtn?.addEventListener('click', () => checkoutModal?.close());

        document.getElementById('checkout-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const errBox = document.getElementById('checkout-error-msg');
            const submitBtn = document.getElementById('place-order-submit-btn');
            errBox.hidden = true;
            submitBtn.disabled = true;

            const fd = new FormData(e.target);
            const payload = {
                customer_name: fd.get('customer_name'),
                customer_phone: fd.get('customer_phone'),
                customer_email: fd.get('customer_email'),
                payment_method: fd.get('payment_method'),
                customer_notes: fd.get('customer_notes'),
                idempotency_key: 'web-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8),
                shipping_address: {
                    recipient_name: fd.get('customer_name'),
                    phone: fd.get('customer_phone'),
                    township: fd.get('township'),
                    city: fd.get('city'),
                    address_line1: fd.get('address_line1'),
                },
            };

            try {
                const res = await apiFetch('/api/v1/checkout/place-order', {
                    method: 'POST',
                    body: JSON.stringify(payload),
                });
                const order = res.data.order;
                activeOrderForPayment = order;

                // Refresh cart (now cleared by backend)
                const cRes = await apiFetch('/api/v1/cart');
                renderCart(cRes.data.cart);

                document.getElementById('checkout-step-form').hidden = true;
                document.getElementById('checkout-step-payment').hidden = false;
                document.getElementById('order-placed-banner').innerHTML = `
                    <p><strong>Order Number:</strong> #${escapeHtml(order.order_number)}</p>
                    <p><strong>Status:</strong> ${escapeHtml(order.order_status)} | <strong>Total:</strong> ${formatNumber(order.grand_total)} MMK</p>
                `;

                const trackLink = document.getElementById('track-created-order-link');
                if (trackLink) trackLink.href = `/orders/track/?order=${encodeURIComponent(order.order_number)}`;

                const viberNum = document.body.dataset.viberNumber || '+959988072590';
                const cleanViberNum = viberNum.replace(/[^\d+]/g, '');

                // Format comprehensive order details message for manager chat with Burmese address and labels
                const addr = order.shipping_address || {};

                // Map English cities/townships to Burmese
                const burmeseCityMap = {
                    'Yangon': 'ရန်ကုန်မြို့',
                    'Mandalay': 'မန္တလေးမြို့',
                    'Naypyidaw': 'နေပြည်တော်',
                    'Bago': 'ပဲခူးမြို့',
                    'Taunggyi': 'တောင်ကြီးမြို့',
                    'Mawlamyine': 'မော်လမြိုင်မြို့',
                    'Pathein': 'ပုသိမ်မြို့',
                    'Monywa': 'မုံရွာမြို့',
                    'Meiktila': 'မိတ္ထီလာမြို့',
                    'Pyin Oo Lwin': 'ပြင်ဦးလွင်မြို့'
                };

                const burmeseTownshipMap = {
                    'Bahan': 'ဗဟန်းမြို့နယ်',
                    'Hlaing': 'လှိုင်မြို့နယ်',
                    'Kamayut': 'ကမာရွတ်မြို့နယ်',
                    'Kyauktada': 'ကျောက်တံတားမြို့နယ်',
                    'Latha': 'လသာမြို့နယ်',
                    'Lanmadaw': 'လမ်းမတော်မြို့နယ်',
                    'Pabedan': 'ပန်းဘဲတန်းမြို့နယ်',
                    'Sanchaung': 'စမ်းချောင်းမြို့နယ်',
                    'Thingangyun': 'သင်္ဃန်းကျွန်းမြို့နယ်',
                    'Yankin': 'ရန်ကင်းမြို့နယ်',
                    'Dagon': 'ဒဂုံမြို့နယ်',
                    'Mayangone': 'မရမ်းကုန်းမြို့နယ်',
                    'Tamwe': 'တာမွေမြို့နယ်',
                    'Chanayethazan': 'ချမ်းအေးသာစံမြို့နယ်',
                    'Mahaaungmyay': 'မဟာအောင်မြေမြို့နယ်',
                    'Aungmyethazan': 'အောင်မြေသာစံမြို့နယ်',
                    'Chanmyathazi': 'ချမ်းမြသာစည်မြို့နယ်',
                    'Pyigyitagon': 'ပြည်ကြီးတံခွန်မြို့နယ်',
                    'Zabuthiri': 'ဇမ္ဗူသီရိမြို့နယ်',
                    'Ottarathiri': 'ဥတ္တရသီရိမြို့နယ်',
                    'Dekkhinathiri': 'ဒက္ခိဏသီရိမြို့နယ်',
                    'Pobbathiri': 'ပုဗ္ဗသီရိမြို့နယ်'
                };

                const rawLine1 = String(addr.address_line1 || '').trim();
                const rawTownship = String(addr.township || '').trim();
                const rawCity = String(addr.city || '').trim();

                const burmeseTownship = burmeseTownshipMap[rawTownship] || (rawTownship ? (rawTownship.includes('မြို့နယ်') ? rawTownship : `${rawTownship}မြို့နယ်`) : '');
                const burmeseCity = burmeseCityMap[rawCity] || (rawCity ? (rawCity.includes('မြို့') ? rawCity : `${rawCity}မြို့`) : '');

                const burmeseAddressParts = [rawLine1, burmeseTownship, burmeseCity].filter(Boolean);
                const burmeseAddressText = burmeseAddressParts.length > 0 ? burmeseAddressParts.join('၊ ') : 'လိပ်စာ မရှိပါ';

                // Payment method in Burmese
                const paymentMethodMap = {
                    'COD': 'ပစ္စည်းရောက်ငွေချေ (Cash on Delivery)',
                    'KBZPAY': 'KBZPay (ကေဘီဇက်ပေး)',
                    'BANK_TRANSFER': 'ဘဏ်လွှဲငွေချေခြင်း'
                };
                const burmesePaymentMethod = paymentMethodMap[order.payment_method] || order.payment_method;

                const itemsSummary = (order.items || []).map((it, idx) => {
                    const variantInfo = it.variant ? ` (${it.variant.color || ''} / ${it.variant.size || ''})` : '';
                    return `${idx + 1}. ${it.product_name}${variantInfo} x ${it.quantity} = ${formatNumber(it.line_total)} MMK`;
                }).join('\n');

                const viberOrderMessage = [
                    `🛍️ အော်ဒါအမှတ် (Order Number): #${order.order_number}`,
                    `👤 ဝယ်ယူသူအမည် (Customer Name): ${order.customer_name}`,
                    `📞 ဆက်သွယ်ရန်ဖုန်း (Phone): ${order.customer_phone}`,
                    `📍 ပို့ဆောင်ရမည့်လိပ်စာ (Address): ${burmeseAddressText}`,
                    `💳 ငွေပေးချေမှုပုံစံ (Payment Method): ${burmesePaymentMethod}`,
                    `📦 မှာယူထားသောပစ္စည်းများ (Products):`,
                    itemsSummary,
                    `💰 စုစုပေါင်းကျသင့်ငွေ (Total Bill): ${formatNumber(order.grand_total)} MMK`,
                ].join('\n');

                const rawPhoneDigits = cleanViberNum.replace(/^\+/, '');
                // Standard Viber URI schemes
                // 1) viber://chat?number=%2B... (Mobile app & standard desktop)
                // 2) viber://contact?number=%2B... (Alternative contact opener)
                // 3) viber://pa?chatURI=... (Public account)
                const viberDeepLinkWithDraft = `viber://chat?number=${encodeURIComponent(cleanViberNum)}&draft=${encodeURIComponent(viberOrderMessage)}`;
                const viberDeepLinkSimple = `viber://chat?number=${encodeURIComponent(cleanViberNum)}`;
                const viberDeepLinkNoPlus = `viber://chat?number=${encodeURIComponent(rawPhoneDigits)}`;

                // Show preview box on checkout completion dialog
                const previewBox = document.getElementById('viber-order-preview-box');
                const textContent = document.getElementById('viber-order-text-content');
                const copyBtn = document.getElementById('copy-viber-order-btn');
                const copyStatus = document.getElementById('viber-copy-status');

                if (previewBox && textContent) {
                    previewBox.hidden = false;
                    textContent.textContent = viberOrderMessage;
                }

                const handleCopy = () => {
                    if (navigator.clipboard && navigator.clipboard.writeText) {
                        navigator.clipboard.writeText(viberOrderMessage).then(() => {
                            if (copyStatus) copyStatus.hidden = false;
                        }).catch(() => {
                            fallbackCopyText(viberOrderMessage);
                        });
                    } else {
                        fallbackCopyText(viberOrderMessage);
                    }
                };

                const fallbackCopyText = (str) => {
                    const el = document.createElement('textarea');
                    el.value = str;
                    el.setAttribute('readonly', '');
                    el.style.position = 'absolute';
                    el.style.left = '-9999px';
                    document.body.appendChild(el);
                    el.select();
                    try {
                        document.execCommand('copy');
                        if (copyStatus) copyStatus.hidden = false;
                    } catch (_) {}
                    document.body.removeChild(el);
                };

                if (copyBtn) {
                    copyBtn.onclick = handleCopy;
                }

                const viberLink = document.getElementById('viber-chat-order-link');
                if (viberLink) {
                    viberLink.href = viberDeepLinkWithDraft;
                    viberLink.onclick = (ev) => {
                        handleCopy();
                        // Try opening primary scheme; if prevented by browser security on desktop, provide fallback
                        window.location.href = viberDeepLinkWithDraft;
                    };
                }

                // Automatically copy to clipboard right away
                handleCopy();

                // Attempt to launch Viber protocol via hidden iframe or window location
                try {
                    const ifr = document.createElement('iframe');
                    ifr.style.display = 'none';
                    ifr.src = viberDeepLinkWithDraft;
                    document.body.appendChild(ifr);
                    setTimeout(() => {
                        try { document.body.removeChild(ifr); } catch (_) {}
                    }, 2000);
                } catch (_) {
                    try {
                        window.location.href = viberDeepLinkWithDraft;
                    } catch (err) {
                        console.log('Direct Viber redirection failed', err);
                    }
                }

                const kbzBox = document.getElementById('kbzpay-instructions-box');
                if (order.payment_method === 'KBZPAY' && kbzBox) {
                    kbzBox.hidden = false;
                    if (!storeSettings) {
                        const sRes = await apiFetch('/api/v1/settings');
                        storeSettings = sRes.data.settings;
                    }
                    document.getElementById('kbzpay-acct-name').textContent = storeSettings.kbzpay_account_name || '';
                    document.getElementById('kbzpay-acct-num').textContent = storeSettings.kbzpay_account_number || '';
                    document.getElementById('kbzpay-amount-due').textContent = `${formatNumber(order.grand_total)} MMK`;
                    document.getElementById('kbzpay-instructions-text').textContent = storeSettings.kbzpay_instructions || '';
                    document.getElementById('kp-amount').value = Math.round(Number(order.grand_total));
                    const qrContainer = document.getElementById('kbzpay-qr-container');
                    qrContainer.innerHTML = storeSettings.kbzpay_qr_image_url
                        ? `<img src="${escapeHtml(storeSettings.kbzpay_qr_image_url)}" alt="Store KBZPay QR Code" class="kbzpay-qr-img">`
                        : `<div class="kbzpay-qr-placeholder">KBZPay QR not uploaded yet.<br>Transfer to <strong>${escapeHtml(storeSettings.kbzpay_account_number)}</strong></div>`;
                } else if (kbzBox) {
                    kbzBox.hidden = true;
                }
            } catch (err) {
                errBox.textContent = err.message;
                errBox.hidden = false;
            } finally {
                submitBtn.disabled = false;
            }
        });

        // KBZPay proof submission
        document.getElementById('kbzpay-proof-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            if (!activeOrderForPayment) return;
            const statusBanner = document.getElementById('kp-status-msg');
            const btn = document.getElementById('kp-submit-btn');
            btn.disabled = true;
            statusBanner.hidden = true;

            const fd = new FormData(e.target);
            fd.append('customer_phone', activeOrderForPayment.customer_phone);

            try {
                await apiFetch(`/api/v1/payments/${encodeURIComponent(activeOrderForPayment.order_number)}/submit`, {
                    method: 'POST',
                    body: fd,
                });
                statusBanner.className = 'form-status-banner success';
                statusBanner.textContent = 'Payment proof submitted! Our shop manager will verify receipt and confirm your order shortly.';
                statusBanner.hidden = false;
            } catch (err) {
                statusBanner.className = 'form-status-banner error';
                statusBanner.textContent = err.message;
                statusBanner.hidden = false;
            } finally {
                btn.disabled = false;
            }
        });

        // Initial boot: migrate any legacy localStorage cart items once, load server cart & settings
        async function bootstrap() {
            applyTranslations();
            try {
                const legacyRaw = localStorage.getItem('555_shop_cart');
                if (legacyRaw) {
                    const legacyItems = JSON.parse(legacyRaw);
                    if (Array.isArray(legacyItems)) {
                        for (const item of legacyItems) {
                            if (item.id && item.qty > 0) {
                                await apiFetch('/api/v1/cart/items', {
                                    method: 'POST',
                                    body: JSON.stringify({ product_id: Number(item.id), quantity: Number(item.qty) }),
                                }).catch(() => {});
                            }
                        }
                    }
                    localStorage.removeItem('555_shop_cart');
                }
                const [cartRes, settingsRes] = await Promise.all([
                    apiFetch('/api/v1/cart'),
                    apiFetch('/api/v1/settings'),
                ]);
                storeSettings = settingsRes.data.settings;
                renderCart(cartRes.data.cart);
            } catch (err) {
                console.error('Storefront init error:', err);
            }
        }

        bootstrap();
    });
})();
