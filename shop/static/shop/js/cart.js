/* ==========================================================================
   555 Store — bag, product quick view, checkout, KBZPay proof, Viber hand-off
   Runs on every storefront page (bag + checkout live in base.html).
   ========================================================================== */
(function () {
    'use strict';
    const { api, esc, ks, bi, statusText, toast, toastError, copyText, openDialog } = window.Store;
    const $ = (id) => document.getElementById(id);
    const PLACEHOLDER_IMG = 'data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 5"><rect width="4" height="5" fill="%23EFE4DA"/></svg>';

    let currentCart = null;
    let storeSettings = null;
    let zones = [];
    let activeOrder = null;

    // ---------------------------------------------------------------- Bag drawer
    const drawer = $('cart-drawer');
    const backdrop = $('cart-backdrop');

    function openCart() {
        if (!drawer) return;
        backdrop.hidden = false;
        drawer.removeAttribute('inert');
        drawer.setAttribute('aria-hidden', 'false');
        requestAnimationFrame(() => drawer.classList.add('is-open'));
        document.body.style.overflow = 'hidden';
        drawer.querySelector('.js-close-cart')?.focus();
    }
    function closeCart() {
        if (!drawer) return;
        drawer.classList.remove('is-open');
        drawer.setAttribute('aria-hidden', 'true');
        drawer.setAttribute('inert', '');
        backdrop.hidden = true;
        document.body.style.removeProperty('overflow');
    }
    document.querySelectorAll('.js-open-cart').forEach((b) => b.addEventListener('click', openCart));
    drawer?.querySelector('.js-close-cart')?.addEventListener('click', closeCart);
    backdrop?.addEventListener('click', closeCart);
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && drawer?.classList.contains('is-open')) closeCart();
    });

    function updateBadges(count) {
        document.querySelectorAll('.cart-badge').forEach((el) => {
            el.textContent = count > 99 ? '99+' : String(count);
            el.hidden = !count;
        });
    }

    function renderCart(cart) {
        currentCart = cart;
        updateBadges(cart.item_count || 0);
        const list = $('cart-items-list');
        if (!list) return;

        const warn = $('cart-warnings');
        warn.hidden = !(cart.warnings && cart.warnings.length);
        warn.innerHTML = (cart.warnings || []).map((w) => `<div>${esc(w)}</div>`).join('');

        const couponStatus = $('cart-coupon-status');
        couponStatus.innerHTML = cart.coupon
            ? `<span class="is-free">✓ <strong>${esc(cart.coupon.code)}</strong> −${ks(cart.coupon.discount_amount)}</span> <button type="button" class="link-btn" id="remove-coupon-btn">Remove · ဖယ်မည်</button>`
            : '';

        const footer = $('cart-footer');
        const checkoutBtn = $('cart-checkout-btn');
        if (!cart.items || !cart.items.length) {
            list.innerHTML = `
                <div class="cart-empty">
                    ${bi('Your bag is empty', 'ခြင်းတောင်းထဲတွင် ပစ္စည်း မရှိသေးပါ')}
                    <a href="/" class="btn btn--outline">${bi('Start shopping', 'ဈေးဝယ်ရန်')}</a>
                </div>`;
            footer.hidden = true;
            checkoutBtn.disabled = true;
            return;
        }
        footer.hidden = false;
        checkoutBtn.disabled = false;

        list.innerHTML = cart.items.map((item) => `
            <div class="cart-item">
                <img src="${esc(item.image_url || PLACEHOLDER_IMG)}" alt="" class="cart-item-img" loading="lazy">
                <div>
                    <p class="cart-item-name">${esc(item.product_name)}${item.product_name_my ? `<span lang="my">${esc(item.product_name_my)}</span>` : ''}</p>
                    <p class="cart-item-variant">${[item.size, item.color].filter(Boolean).map(esc).join(' · ')}</p>
                    ${Number(item.base_price) > Number(item.unit_price) ? `<p class="cart-item-bulk"><s class="price-was">${ks(item.base_price)}</s> ${ks(item.unit_price)} each · တစ်ခုလျှင်</p>` : ''}
                    <div class="cart-item-row">
                        <div class="qty" role="group" aria-label="Quantity · အရေအတွက်">
                            <button type="button" class="js-qty" data-item-id="${item.id}" data-qty="${item.quantity - 1}" aria-label="Less · လျှော့">−</button>
                            <span>${item.quantity}</span>
                            <button type="button" class="js-qty" data-item-id="${item.id}" data-qty="${item.quantity + 1}" aria-label="More · တိုး">+</button>
                        </div>
                        <strong class="price">${ks(item.line_total ?? item.unit_price * item.quantity)}</strong>
                    </div>
                </div>
            </div>`).join('');

        const sub = Number(cart.subtotal || 0);
        const disc = Number(cart.discount_total || 0);
        const ship = Number(cart.shipping_fee || 0);
        const threshold = Number(cart.free_shipping_threshold || 0);
        $('cart-subtotal').textContent = ks(sub);
        const saved = Number(cart.savings_total || 0);
        $('cart-savings').hidden = saved <= 0;
        $('cart-savings').innerHTML = saved > 0 ? bi(`Bulk price saves you ${ks(saved)}`, `အများဝယ်စျေးဖြင့် ${ks(saved)} သက်သာသည်`) : '';
        $('cart-discount-row').hidden = disc <= 0;
        $('cart-discount').textContent = `−${ks(disc)}`;
        const fee = $('cart-delivery-fee');
        fee.innerHTML = ship <= 0 ? `<span class="is-free">${bi('Free', 'အခမဲ့')}</span>` : esc(ks(ship));
        $('cart-grandtotal').textContent = ks(cart.grand_total);

        const meter = $('free-delivery-meter');
        if (threshold > 0) {
            const spent = Math.max(0, sub - disc);
            const remaining = Math.max(0, threshold - spent);
            meter.hidden = false;
            meter.classList.toggle('is-done', remaining <= 0);
            $('free-delivery-fill').style.width = `${Math.min(100, (spent / threshold) * 100)}%`;
            $('free-delivery-text').innerHTML = remaining <= 0
                ? `<span>🎉 You get free delivery!</span><span lang="my">ပို့ခ အခမဲ့ ရပါပြီ!</span>`
                : `<span>Add <strong>${ks(remaining)}</strong> more for free delivery</span><span lang="my">နောက်ထပ် ${ks(remaining)} ဝယ်ပါက ပို့ခ အခမဲ့</span>`;
        } else {
            meter.hidden = true;
        }
    }

    $('cart-items-list')?.addEventListener('click', async (e) => {
        const btn = e.target.closest('.js-qty');
        if (!btn) return;
        const qty = Number(btn.dataset.qty);
        btn.disabled = true;
        try {
            const res = await api(`/api/v1/cart/items/${btn.dataset.itemId}`, {
                method: qty <= 0 ? 'DELETE' : 'PATCH',
                body: qty <= 0 ? undefined : JSON.stringify({ quantity: qty }),
            });
            renderCart(res.data.cart);
        } catch (err) {
            toastError(err);
            btn.disabled = false;
        }
    });

    $('cart-coupon-status')?.addEventListener('click', async (e) => {
        if (e.target.id !== 'remove-coupon-btn') return;
        try {
            const res = await api('/api/v1/cart/coupon', { method: 'DELETE' });
            renderCart(res.data.cart);
        } catch (err) { toastError(err); }
    });

    $('cart-coupon-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const code = $('cart-coupon-input').value.trim();
        if (!code) return;
        try {
            const res = await api('/api/v1/cart/coupon', { method: 'POST', body: JSON.stringify({ code }) });
            renderCart(res.data.cart);
            toast('Coupon applied', 'ကူပွန် အသုံးပြုပြီး', 'ok');
        } catch (err) {
            $('cart-coupon-status').innerHTML = `<span class="notice notice--error">${esc(err.message)}</span>`;
        }
    });

    async function addToBag(payload, button) {
        if (button) button.disabled = true;
        try {
            const res = await api('/api/v1/cart/items', { method: 'POST', body: JSON.stringify({ quantity: 1, ...payload }) });
            renderCart(res.data.cart);
            toast('Added to your bag', 'ခြင်းထဲ ထည့်ပြီးပါပြီ', 'ok');
            return true;
        } catch (err) {
            toastError(err);
            return false;
        } finally {
            if (button) button.disabled = false;
        }
    }

    // -------------------------------------------------------- Catalog controls
    function setParam(key, value) {
        const params = new URLSearchParams(window.location.search);
        if (value) params.set(key, value); else params.delete(key);
        window.location.search = params.toString();
    }
    $('sort-select')?.addEventListener('change', (e) => setParam('sort', e.target.value === 'newest' ? '' : e.target.value));
    $('size-filter-select')?.addEventListener('change', (e) => setParam('size', e.target.value));

    document.querySelectorAll('.js-quick-add').forEach((btn) => {
        btn.addEventListener('click', () => {
            // Several sizes/colours: let the customer choose first.
            if (Number(btn.dataset.variantCount) > 1) return openQuickView(btn.dataset.productId);
            addToBag({ variant_id: btn.dataset.variantId ? Number(btn.dataset.variantId) : null, product_id: Number(btn.dataset.productId) }, btn);
        });
    });

    // ---------------------------------------------------------- Quick view
    const quickView = $('quick-view-modal');
    let qvProduct = null;
    let qvVariantId = null;
    let qvRows = new Map(); // variant id -> pieces chosen (products with several options)

    const piecesInBag = (productId) => (currentCart?.items || [])
        .filter((i) => i.product_id === productId)
        .reduce((sum, i) => sum + i.quantity, 0);

    // Same rule as the server (shop/pricing.py): the cheaper of the option price and the tier reached.
    function bulkPrice(variant, pieces) {
        const reached = (qvProduct.price_tiers || []).filter((t) => pieces >= t.min_quantity).map((t) => Number(t.unit_price));
        return Math.min(Number(variant.price), ...reached);
    }

    function renderTiers() {
        const box = $('modal-tiers');
        const tiers = qvProduct.price_tiers || [];
        box.hidden = !tiers.length;
        box.innerHTML = tiers.length ? `
            <p class="label">${bi('Buy more, pay less', 'များများဝယ် စျေးသက်သာ')}</p>
            <ul>${tiers.map((t) => `<li><span>${t.min_quantity}+ pcs · ခု</span><strong>${ks(t.unit_price)}</strong></li>`).join('')}</ul>` : '';
    }

    function renderRows(variants) {
        $('modal-variant-options').innerHTML = variants.map((v) => `
            <div class="pick-row" data-id="${v.id}">
                ${v.image_url
                    ? `<img class="pick-thumb" src="${esc(v.image_url)}" alt="" loading="lazy">`
                    : `<span class="variant-swatch" style="background:${esc(v.color_hex || '#EFE4DA')}"></span>`}
                <div class="pick-info">
                    <p class="pick-name">${esc([v.size, v.color].filter(Boolean).join(' · ') || v.sku)}</p>
                    <p class="pick-meta"><strong class="pick-price"></strong>
                        <span class="stock ${v.available_qty <= 0 ? 'is-out' : v.available_qty <= 3 ? 'is-low' : 'is-in'}">${
                            v.available_qty <= 0 ? 'Out of stock · ကုန်ပြီ' : `${v.available_qty} left · ကျန်`}</span></p>
                    <p class="pick-error" role="alert" hidden></p>
                </div>
                <div class="qty">
                    <button type="button" data-step="-1" aria-label="Less · လျှော့">−</button>
                    <span aria-live="polite">0</span>
                    <button type="button" data-step="1" aria-label="More · တိုး">+</button>
                </div>
            </div>`).join('');
    }

    function updateRows(variants) {
        const chosen = [...qvRows.values()].reduce((sum, n) => sum + n, 0);
        const inBag = piecesInBag(qvProduct.id);
        let total = 0;
        $('modal-variant-options').querySelectorAll('.pick-row').forEach((row) => {
            const v = variants.find((x) => x.id === Number(row.dataset.id));
            const count = qvRows.get(v.id) || 0;
            const unit = bulkPrice(v, chosen + inBag);
            total += unit * count;
            row.querySelector('.pick-price').textContent = ks(unit);
            row.querySelector('.qty span').textContent = count;
            row.querySelector('[data-step="-1"]').disabled = count <= 0;
            row.querySelector('[data-step="1"]').disabled = count >= v.available_qty;
        });
        $('modal-bag-note').hidden = !(inBag && (qvProduct.price_tiers || []).length);
        $('modal-bag-note').textContent = `${inBag} already in your bag also count · ခြင်းထဲရှိ ${inBag} ခုလည်း ရေတွက်ပါသည်`;
        const addBtn = $('modal-add-to-cart-btn');
        addBtn.disabled = !chosen;
        addBtn.innerHTML = chosen
            ? bi(`Add ${chosen} · ${ks(total)}`, `${chosen} ခု ထည့်မည်`)
            : bi('Choose how many', 'အရေအတွက် ရွေးပါ');
    }

    function renderVariantState(variants) {
        const v = variants.find((x) => x.id === qvVariantId);
        const status = $('modal-status');
        const addBtn = $('modal-add-to-cart-btn');
        if (!v) {
            status.className = 'stock is-out';
            status.innerHTML = bi('Out of stock', 'ကုန်သွားပါပြီ');
            addBtn.disabled = true;
            return;
        }
        $('modal-price').textContent = ks(v.price);
        if (v.available_qty <= 0) {
            status.className = 'stock is-out';
            status.innerHTML = bi('Out of stock', 'ကုန်သွားပါပြီ');
            addBtn.disabled = true;
        } else if (v.available_qty <= 3) {
            status.className = 'stock is-low';
            status.innerHTML = bi(`Only ${v.available_qty} left`, `${v.available_qty} ခုသာ ကျန်ပါသည်`);
            addBtn.disabled = false;
        } else {
            status.className = 'stock is-in';
            status.innerHTML = bi('In stock', 'ပစ္စည်း ရှိပါသည်');
            addBtn.disabled = false;
        }
        $('modal-variant-options').querySelectorAll('.variant-opt').forEach((b) => {
            b.setAttribute('aria-checked', String(Number(b.dataset.id) === qvVariantId));
        });
    }

    async function openQuickView(productId) {
        if (!quickView) return;
        try {
            const res = await api(`/api/v1/products/${productId}`);
            const p = res.data.product;
            qvProduct = p;
            const img = $('modal-img');
            img.src = p.main_image_url || PLACEHOLDER_IMG;
            img.alt = p.name;
            $('modal-category').textContent = p.category?.name_my || p.category?.name || '';
            $('modal-title').textContent = p.name;
            $('modal-title-my').textContent = p.name_my || '';
            $('modal-title-my').hidden = !p.name_my;
            $('modal-description').textContent = p.description || p.short_description || '';
            $('modal-description-my').textContent = p.description_my || '';
            $('modal-description-my').hidden = !p.description_my;
            const mrp = Number(p.mrp), price = Number(p.price);
            $('modal-mrp').textContent = mrp > price ? ks(mrp) : '';
            $('modal-mrp').hidden = !(mrp > price);

            const thumbs = $('modal-gallery-thumbs');
            const images = (p.images || []).filter((i) => i.url);
            thumbs.innerHTML = images.length > 1 ? images.map((i, idx) => `
                <button type="button" class="${idx === 0 ? 'is-active' : ''}" data-url="${esc(i.url)}" aria-label="Photo ${idx + 1}">
                    <img src="${esc(i.url)}" alt="" loading="lazy">
                </button>`).join('') : '';
            thumbs.onclick = (e) => {
                const b = e.target.closest('button');
                if (!b) return;
                img.src = b.dataset.url;
                thumbs.querySelectorAll('button').forEach((x) => x.classList.toggle('is-active', x === b));
            };

            const variants = (p.variants || []).filter((v) => v.is_active);
            const firstAvailable = variants.find((v) => v.available_qty > 0) || variants[0];
            qvVariantId = firstAvailable ? firstAvailable.id : null;
            const box = $('modal-variant-options');
            const showPicker = variants.length > 1 || (variants[0] && (variants[0].size || variants[0].color));
            $('modal-variants-box').hidden = !showPicker;
            const multi = variants.length > 1;
            qvRows = new Map();
            renderTiers();
            box.classList.toggle('is-rows', multi);
            box.setAttribute('role', multi ? 'group' : 'radiogroup');
            $('variant-label').innerHTML = multi
                ? bi('Choose colours and how many', 'အရောင်နှင့် အရေအတွက် ရွေးပါ')
                : bi('Choose size / colour', 'ဆိုဒ် / အရောင် ရွေးပါ');
            $('modal-status').hidden = multi;
            $('modal-bag-note').hidden = true;
            $('modal-add-to-cart-btn').innerHTML = bi('Add to bag', 'ခြင်းထဲ ထည့်မည်');
            box.innerHTML = variants.map((v) => `
                <button type="button" role="radio" class="variant-opt" data-id="${v.id}" ${v.available_qty <= 0 ? 'disabled' : ''}>
                    ${v.color_hex ? `<span class="variant-swatch" style="background:${esc(v.color_hex)}"></span>` : ''}
                    ${esc([v.size, v.color].filter(Boolean).join(' · ') || 'Standard')}
                </button>`).join('');
            box.onclick = (e) => {
                const step = e.target.closest('[data-step]');
                if (step) {
                    const id = Number(step.closest('.pick-row').dataset.id);
                    const max = variants.find((v) => v.id === id).available_qty;
                    qvRows.set(id, Math.max(0, Math.min(max, (qvRows.get(id) || 0) + Number(step.dataset.step))));
                    qvVariantId = id; // the wishlist button saves the option last touched
                    return updateRows(variants);
                }
                const b = e.target.closest('.variant-opt');
                if (!b || b.disabled) return;
                qvVariantId = Number(b.dataset.id);
                renderVariantState(variants);
            };
            if (multi) {
                $('modal-price').textContent = ks(p.price);
                renderRows(variants);
                updateRows(variants);
            } else {
                renderVariantState(variants);
            }

            $('modal-reviews-summary').textContent = p.review_count > 0
                ? `★ ${Number(p.rating_avg).toFixed(1)} / 5 · ${p.review_count} reviews · သုံးသပ်ချက် ${p.review_count} ခု`
                : '';
            openDialog(quickView);
        } catch (err) {
            toastError(err);
        }
    }

    document.querySelectorAll('.js-open-quickview').forEach((el) => {
        el.addEventListener('click', () => openQuickView(el.dataset.productId));
    });

    async function addRows(button) {
        const items = [...qvRows].filter(([, n]) => n > 0).map(([id, n]) => ({ variant_id: id, quantity: n }));
        if (!items.length) return;
        button.disabled = true;
        const variants = qvProduct.variants.filter((v) => v.is_active);
        try {
            const res = await api('/api/v1/cart/items/bulk', { method: 'POST', body: JSON.stringify({ items }) });
            renderCart(res.data.cart);
            const failed = new Map(res.data.errors.map((x) => [x.variant_id, x.message]));
            $('modal-variant-options').querySelectorAll('.pick-row').forEach((row) => {
                const id = Number(row.dataset.id);
                const note = row.querySelector('.pick-error');
                note.hidden = !failed.has(id);
                note.textContent = failed.get(id) || '';
                if (!failed.has(id)) qvRows.delete(id); // added: do not add it twice
            });
            updateRows(variants);
            if (res.data.added) toast(`${res.data.added} added to your bag`, `${res.data.added} ခု ခြင်းထဲ ထည့်ပြီးပါပြီ`, 'ok');
            if (!failed.size) {
                quickView.close();
                openCart();
            }
        } catch (err) {
            toastError(err);
            button.disabled = false;
        }
    }

    $('modal-add-to-cart-btn')?.addEventListener('click', async (e) => {
        if ($('modal-variant-options').classList.contains('is-rows')) return addRows(e.currentTarget);
        if (!qvVariantId) return;
        if (await addToBag({ variant_id: qvVariantId }, e.currentTarget)) {
            quickView.close();
            openCart();
        }
    });

    $('modal-wishlist-btn')?.addEventListener('click', async () => {
        if (!qvProduct) return;
        try {
            await api('/api/v1/wishlist/items', {
                method: 'POST',
                body: JSON.stringify({ product_id: qvProduct.id, variant_id: qvVariantId }),
            });
            toast('Saved to your wishlist', 'နှစ်သက်စာရင်းတွင် သိမ်းပြီးပါပြီ', 'ok');
        } catch (err) {
            if (err.status === 401) {
                toast('Please sign in to save items', 'သိမ်းရန် အကောင့်ဝင်ပေးပါ');
                setTimeout(() => { window.location.href = '/account/'; }, 900);
            } else {
                toastError(err);
            }
        }
    });

    // --------------------------------------------------------- Search suggest
    const searchInput = $('search-input');
    const auto = $('search-autocomplete');
    let autoTimer = null;
    searchInput?.addEventListener('input', () => {
        clearTimeout(autoTimer);
        const q = searchInput.value.trim();
        if (q.length < 2) { auto.hidden = true; return; }
        autoTimer = setTimeout(async () => {
            try {
                const res = await api(`/api/v1/search/autocomplete?q=${encodeURIComponent(q)}`);
                const list = res.data.suggestions || [];
                auto.hidden = !list.length;
                auto.innerHTML = list.map((s) => `
                    <button type="button" class="autocomplete-item" data-id="${s.id}">
                        <img src="${esc(s.image_url || PLACEHOLDER_IMG)}" alt="" loading="lazy">
                        <span class="autocomplete-text"><span>${esc(s.name)}</span>${s.name_my ? `<span lang="my">${esc(s.name_my)}</span>` : ''}</span>
                        <span class="autocomplete-price">${ks(s.price)}</span>
                    </button>`).join('');
            } catch (_) {
                auto.hidden = true;
            }
        }, 220);
    });
    auto?.addEventListener('click', (e) => {
        const item = e.target.closest('.autocomplete-item');
        if (!item) return;
        auto.hidden = true;
        if (quickView) openQuickView(item.dataset.id);
        else window.location.href = `/?q=${encodeURIComponent(searchInput.value.trim())}`;
    });
    document.addEventListener('click', (e) => {
        if (auto && !e.target.closest('.search')) auto.hidden = true;
    });

    // ---------------------------------------------------------- Search by photo
    const photoInput = $('photo-search-input');
    const photoModal = $('photo-search-modal');

    // Phone photos are several MB; the server only needs the colours.
    async function shrinkPhoto(file) {
        const url = URL.createObjectURL(file);
        try {
            const img = new Image();
            img.src = url;
            await img.decode();
            const scale = Math.min(1, 512 / Math.max(img.naturalWidth, img.naturalHeight));
            const canvas = document.createElement('canvas');
            canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
            canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
            canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
            const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.85));
            return { blob, preview: canvas.toDataURL('image/jpeg', 0.7) };
        } finally {
            URL.revokeObjectURL(url);
        }
    }

    $('photo-search-btn')?.addEventListener('click', () => photoInput.click());
    photoInput?.addEventListener('change', async () => {
        const file = photoInput.files[0];
        photoInput.value = ''; // so the same photo can be chosen again
        if (!file) return;
        let shrunk;
        try {
            shrunk = await shrinkPhoto(file);
        } catch (_) {
            return toast('This photo could not be opened', 'ဓာတ်ပုံကို ဖွင့်၍ မရပါ');
        }
        const status = $('photo-search-status');
        const results = $('photo-search-results');
        $('photo-search-preview').src = shrunk.preview;
        results.innerHTML = '';
        status.innerHTML = bi('Searching…', 'ရှာနေပါသည်…');
        if (!photoModal.open) openDialog(photoModal);
        try {
            const body = new FormData();
            body.append('photo', shrunk.blob, 'photo.jpg');
            const found = (await api('/api/v1/search/photo', { method: 'POST', body })).data.results;
            status.innerHTML = found.length ? '' : bi('No product photos to compare yet', 'နှိုင်းယှဉ်ရန် ပစ္စည်းပုံ မရှိသေးပါ');
            results.innerHTML = found.map((p) => `
                <button type="button" class="photo-result" data-id="${p.id}" data-name="${esc(p.name)}">
                    <img src="${esc(p.image_url || PLACEHOLDER_IMG)}" alt="" loading="lazy">
                    <span>${esc(p.name)}</span>
                    <strong class="price">${ks(p.price)}</strong>
                </button>`).join('');
        } catch (err) {
            status.textContent = err.message;
        }
    });
    $('photo-search-results')?.addEventListener('click', (e) => {
        const item = e.target.closest('.photo-result');
        if (!item) return;
        if (!quickView) {
            window.location.href = `/?q=${encodeURIComponent(item.dataset.name)}`;
            return;
        }
        photoModal.close();
        openQuickView(item.dataset.id);
    });

    // --------------------------------------------------------------- Checkout
    const checkout = $('checkout-modal');
    const zoneSelect = $('co-zone');
    const otherPlace = $('co-other-place');

    const CITY_ORDER = ['yangon', 'mandalay'];
    function cityRank(city) {
        const i = CITY_ORDER.indexOf(String(city).toLowerCase());
        return i === -1 ? CITY_ORDER.length : i;
    }
    function zoneLabel(z) {
        return `${z.township}${z.township_my ? ' · ' + z.township_my : ''} — ${ks(z.base_fee)}`;
    }

    function selectPlace(township, city) {
        const match = zones.find((z) => z.township.toLowerCase() === String(township || '').toLowerCase()
            && (!city || z.city.toLowerCase() === String(city).toLowerCase()));
        if (match) {
            zoneSelect.value = String(match.id);
        } else if (township) {
            zoneSelect.value = 'other';
        }
        applyZone();
        if (!match && township) {
            $('co-township').value = township;
            $('co-city').value = city || 'Yangon';
        }
    }

    function applyZone() {
        const val = zoneSelect.value;
        const zone = zones.find((z) => String(z.id) === val);
        otherPlace.hidden = val !== 'other';
        if (zone) {
            $('co-township').value = zone.township;
            $('co-city').value = zone.city;
        } else if (val === 'other') {
            $('co-township').value = '';
            $('co-township').focus();
        }
        const cod = $('cod-choice');
        const codOk = !zone || zone.cod_available !== false;
        cod.classList.toggle('is-disabled', !codOk);
        cod.querySelector('input').disabled = !codOk;
        if (!codOk && cod.querySelector('input').checked) checkout.querySelector('input[value="KBZPAY"]').checked = true;
        refreshQuote();
    }
    zoneSelect?.addEventListener('change', applyZone);

    let quoteTimer = null;
    function refreshQuote() {
        clearTimeout(quoteTimer);
        quoteTimer = setTimeout(async () => {
            const township = $('co-township').value.trim();
            const city = $('co-city').value.trim();
            let fee = Number(currentCart?.shipping_fee || 0);
            let eta = '';
            if (township || city) {
                try {
                    const q = await api('/api/v1/shipping/quote', { method: 'POST', body: JSON.stringify({ township, city }) });
                    fee = Number(q.data.shipping_fee);
                    eta = q.data.estimated_delivery || '';
                } catch (_) { /* keep cart estimate */ }
            }
            renderSummary(fee, eta);
        }, 150);
    }

    function renderSummary(fee, eta) {
        if (!currentCart) return;
        const sub = Number(currentCart.subtotal || 0);
        const disc = Number(currentCart.discount_total || 0);
        const tax = Number(currentCart.tax_total || 0);
        const total = Math.max(0, sub - disc) + fee + (currentCart.tax_inclusive === false ? tax : 0);
        $('checkout-summary-box').innerHTML = `
            <dl class="totals">
                <div class="totals-row"><dt>${bi(`Items (${currentCart.item_count})`, `ပစ္စည်း (${currentCart.item_count})`)}</dt><dd>${ks(sub)}</dd></div>
                ${disc > 0 ? `<div class="totals-row totals-row--discount"><dt>${bi('Discount', 'လျှော့စျေး')}</dt><dd>−${ks(disc)}</dd></div>` : ''}
                <div class="totals-row"><dt>${bi('Delivery', 'ပို့ခ')}${eta ? `<span class="hint">${esc(eta)}</span>` : ''}</dt><dd>${fee <= 0 ? `<span class="is-free">${bi('Free', 'အခမဲ့')}</span>` : ks(fee)}</dd></div>
                <div class="totals-row totals-row--grand"><dt>${bi('Total to pay', 'ပေးချေရမည့် စုစုပေါင်း')}</dt><dd>${ks(total)}</dd></div>
            </dl>
            <p class="hint">${bi('Final amount is confirmed when you place the order.', 'အော်ဒါတင်ချိန်တွင် နောက်ဆုံး ကျသင့်ငွေကို အတည်ပြုပါမည်။')}</p>`;
    }

    async function loadZones() {
        if (zones.length) return;
        try {
            const res = await api('/api/v1/shipping/zones');
            zones = res.data.zones || [];
        } catch (_) { zones = []; }
        const byCity = {};
        zones.forEach((z) => { (byCity[z.city] = byCity[z.city] || []).push(z); });
        zoneSelect.innerHTML = '<option value="">Choose township · မြို့နယ် ရွေးပါ</option>'
            + Object.entries(byCity).sort(([a], [b]) => cityRank(a) - cityRank(b) || a.localeCompare(b)).map(([city, list]) => {
                const cityMy = list[0].city_my;
                return `<optgroup label="${esc(city)}${cityMy ? ' · ' + esc(cityMy) : ''}">${list.map((z) => `<option value="${z.id}">${esc(zoneLabel(z))}</option>`).join('')}</optgroup>`;
            }).join('')
            + '<option value="other">Other township · အခြား မြို့နယ်</option>';
    }

    async function prefillCustomer() {
        let user;
        try {
            user = (await api('/api/v1/auth/me')).data.user;
        } catch (_) { return; }
        const setIfEmpty = (id, v) => { const el = $(id); if (el && !el.value) el.value = v || ''; };
        setIfEmpty('co-name', user.full_name);
        setIfEmpty('co-phone', user.phone);
        setIfEmpty('co-email', user.email);
        try {
            const addrs = (await api('/api/v1/addresses')).data.addresses || [];
            const bar = $('checkout-saved-addresses');
            const sel = $('checkout-address-select');
            if (!addrs.length) return;
            bar.hidden = false;
            sel.innerHTML = '<option value="">New address · လိပ်စာအသစ်</option>' + addrs.map((a) =>
                `<option value="${a.id}" ${a.is_default ? 'selected' : ''}>${esc(a.label)} — ${esc(a.recipient_name)}, ${esc(a.township)} ${esc(a.city)}</option>`).join('');
            const apply = () => {
                const a = addrs.find((x) => String(x.id) === sel.value);
                if (!a) return;
                $('co-name').value = a.recipient_name;
                $('co-phone').value = a.phone;
                $('co-address').value = a.address_line1;
                selectPlace(a.township, a.city);
            };
            sel.onchange = apply;
            apply();
        } catch (_) { /* no saved addresses */ }
    }

    async function openCheckout() {
        if (!currentCart?.items?.length) return;
        $('checkout-step-form').hidden = false;
        $('checkout-step-payment').hidden = true;
        $('checkout-error-msg').hidden = true;
        closeCart();
        openDialog(checkout);
        renderSummary(Number(currentCart.shipping_fee || 0), '');
        await loadZones();
        await prefillCustomer();
    }
    $('cart-checkout-btn')?.addEventListener('click', openCheckout);

    function markInvalid(form) {
        let first = null;
        form.querySelectorAll('[required]').forEach((el) => {
            const bad = !el.value.trim();
            el.setAttribute('aria-invalid', String(bad));
            if (bad && !first) first = el;
        });
        if (zoneSelect.value === 'other' && !$('co-township').value.trim()) {
            $('co-township').setAttribute('aria-invalid', 'true');
            first = first || $('co-township');
        }
        return first;
    }

    $('checkout-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const form = e.currentTarget;
        const errBox = $('checkout-error-msg');
        const submitBtn = $('place-order-submit-btn');
        errBox.hidden = true;

        const firstInvalid = markInvalid(form);
        if (firstInvalid) {
            errBox.textContent = 'Please fill in the highlighted fields. · အနီရောင်ပြထားသော အကွက်များကို ဖြည့်ပေးပါ။';
            errBox.hidden = false;
            firstInvalid.focus();
            return;
        }

        const fd = new FormData(form);
        const payload = {
            customer_name: fd.get('customer_name'),
            customer_phone: fd.get('customer_phone'),
            customer_email: fd.get('customer_email'),
            payment_method: fd.get('payment_method'),
            customer_notes: fd.get('customer_notes'),
            idempotency_key: `web-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
            shipping_address: {
                recipient_name: fd.get('customer_name'),
                phone: fd.get('customer_phone'),
                township: fd.get('township'),
                city: fd.get('city'),
                address_line1: fd.get('address_line1'),
            },
        };

        submitBtn.disabled = true;
        try {
            const res = await api('/api/v1/checkout/place-order', { method: 'POST', body: JSON.stringify(payload) });
            activeOrder = res.data.order;
            const cartRes = await api('/api/v1/cart');
            renderCart(cartRes.data.cart);
            await showOrderPlaced(activeOrder);
        } catch (err) {
            errBox.textContent = err.message;
            errBox.hidden = false;
            errBox.scrollIntoView({ behavior: 'smooth', block: 'center' });
        } finally {
            submitBtn.disabled = false;
        }
    });

    function burmeseAddress(addr) {
        const zone = zones.find((z) => z.township.toLowerCase() === String(addr.township || '').toLowerCase());
        const township = zone?.township_my ? `${zone.township_my}မြို့နယ်` : (addr.township || '');
        const city = zone?.city_my ? `${zone.city_my}မြို့` : (addr.city || '');
        return [addr.address_line1, township, city].filter(Boolean).join('၊ ') || 'လိပ်စာ မရှိပါ';
    }

    function viberMessage(order) {
        const paymentMy = { COD: 'အိမ်ရောက်ငွေချေ (Cash on Delivery)', KBZPAY: 'KBZPay' }[order.payment_method] || order.payment_method;
        const items = (order.items || []).map((it, i) => {
            const variant = it.variant ? ` (${[it.variant.color, it.variant.size].filter(Boolean).join(' / ')})` : '';
            return `${i + 1}. ${it.product_name}${variant} x ${it.quantity} = ${ks(it.line_total)}`;
        }).join('\n');
        return [
            `🛍️ အော်ဒါအမှတ် (Order No.): #${order.order_number}`,
            `👤 ဝယ်ယူသူ (Name): ${order.customer_name}`,
            `📞 ဖုန်း (Phone): ${order.customer_phone}`,
            `📍 လိပ်စာ (Address): ${burmeseAddress(order.shipping_address || {})}`,
            `💳 ငွေပေးချေမှု (Payment): ${paymentMy}`,
            '📦 ပစ္စည်းများ (Items):',
            items,
            `💰 စုစုပေါင်း (Total): ${ks(order.grand_total)}`,
        ].join('\n');
    }

    async function showOrderPlaced(order) {
        $('checkout-step-form').hidden = true;
        $('checkout-step-payment').hidden = false;
        checkout.querySelector('.sheet-body:not([hidden])')?.scrollTo(0, 0);
        $('order-placed-banner').innerHTML = `
            <p>Order · အော်ဒါ <strong>#${esc(order.order_number)}</strong></p>
            <p>${esc(statusText(order.order_status))} · <strong>${ks(order.grand_total)}</strong></p>`;
        $('track-created-order-link').href = `/orders/track/?order=${encodeURIComponent(order.order_number)}`;
        // Lets the tracking page open this guest order without re-typing the phone (tab-scoped, never in the URL).
        try { sessionStorage.setItem('555_last_order', JSON.stringify({ order: order.order_number, phone: order.customer_phone })); } catch (_) { /* storage disabled */ }

        // Viber hand-off to the shop manager: pre-filled draft + clipboard copy.
        const message = viberMessage(order);
        const viberNum = (document.body.dataset.viberNumber || '').replace(/[^\d+]/g, '');
        const encoded = encodeURIComponent(message);
        const viberLink = `viber://chat?number=${encodeURIComponent(viberNum)}&text=${encoded}&draft=${encoded}`;
        $('viber-order-preview-box').hidden = false;
        $('viber-order-text-content').textContent = message;
        const copy = async () => {
            if (await copyText(message)) toast('Order details copied — paste in Viber', 'အော်ဒါ အချက်အလက် ကူးပြီးပါပြီ — Viber တွင် Paste လုပ်ပါ', 'ok');
        };
        $('copy-viber-order-btn').onclick = copy;
        const link = $('viber-chat-order-link');
        link.href = viberLink;
        link.onclick = () => { copy(); };
        await copy();
        // Hand the pre-filled draft straight to Viber (no-op where Viber isn't installed).
        try { window.location.href = viberLink; } catch (_) { /* ignore */ }

        // A previous order in this tab may have left the proof form filled in and locked.
        const proofForm = $('kbzpay-proof-form');
        proofForm.reset();
        proofForm.querySelectorAll('input, button').forEach((el) => { el.disabled = false; });
        $('kp-status-msg').hidden = true;

        const kbz = $('kbzpay-instructions-box');
        kbz.hidden = order.payment_method !== 'KBZPAY';
        if (order.payment_method === 'KBZPAY') {
            if (!storeSettings) storeSettings = (await api('/api/v1/settings')).data.settings;
            $('kbzpay-acct-name').textContent = storeSettings.kbzpay_account_name || '—';
            $('kbzpay-acct-num').textContent = storeSettings.kbzpay_account_number || '—';
            $('kbzpay-amount-due').textContent = ks(order.grand_total);
            $('kbzpay-instructions-text').textContent = storeSettings.kbzpay_instructions || '';
            $('kp-amount').value = Math.round(Number(order.grand_total));
            $('kbzpay-qr-container').innerHTML = storeSettings.kbzpay_qr_image_url
                ? `<img src="${esc(storeSettings.kbzpay_qr_image_url)}" alt="KBZPay QR">`
                : `<div class="pay-qr-empty">${bi('Transfer to the KBZPay number', 'KBZPay နံပါတ်သို့ လွှဲပါ')}<br><strong>${esc(storeSettings.kbzpay_account_number || '')}</strong></div>`;
        }
    }

    $('kbzpay-proof-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (!activeOrder) return;
        const form = e.currentTarget; // currentTarget is null after any await
        const msg = $('kp-status-msg');
        const btn = $('kp-submit-btn');
        const ref = $('kp-ref');
        if (!ref.value.trim()) {
            ref.setAttribute('aria-invalid', 'true');
            ref.focus();
            return;
        }
        btn.disabled = true;
        msg.hidden = true;
        const fd = new FormData(form);
        fd.append('customer_phone', activeOrder.customer_phone);
        try {
            await api(`/api/v1/payments/${encodeURIComponent(activeOrder.order_number)}/submit`, { method: 'POST', body: fd });
            msg.className = 'notice notice--ok';
            msg.innerHTML = bi('Payment proof sent! We will check it and confirm your order soon.', 'ငွေလွှဲ အထောက်အထား ရရှိပါပြီ။ စစ်ဆေးပြီး မကြာမီ အတည်ပြုပေးပါမည်။');
            form.querySelectorAll('input, button').forEach((el) => { el.disabled = true; });
        } catch (err) {
            msg.className = 'notice notice--error';
            msg.textContent = err.message;
            btn.disabled = false;
        }
        msg.hidden = false;
    });

    // ------------------------------------------------------------------ Boot
    async function migrateLegacyCart() {
        const raw = localStorage.getItem('555_shop_cart');
        if (!raw) return;
        try {
            const items = JSON.parse(raw);
            if (Array.isArray(items)) {
                for (const item of items) {
                    if (item.id && item.qty > 0) {
                        await api('/api/v1/cart/items', {
                            method: 'POST',
                            body: JSON.stringify({ product_id: Number(item.id), quantity: Number(item.qty) }),
                        }).catch(() => {});
                    }
                }
            }
        } catch (_) { /* corrupt legacy data */ }
        localStorage.removeItem('555_shop_cart');
    }

    async function boot() {
        localStorage.removeItem('555_language'); // language toggle retired: site is always bilingual
        try {
            await migrateLegacyCart();
            const res = await api('/api/v1/cart');
            renderCart(res.data.cart);
        } catch (err) {
            console.error('Bag failed to load', err);
        }
    }

    window.StoreCart = { openCart, renderCart, addToBag };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
})();
