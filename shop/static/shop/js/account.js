/* ==========================================================================
   555 Store — customer account: sign in / register, orders, wishlist,
   addresses, profile, alerts
   ========================================================================== */
(function () {
    'use strict';
    const { api, esc, ks, bi, biText, statusBadge, paymentMethod, dateTime, toast, toastError } = window.Store;
    const $ = (id) => document.getElementById(id);
    const CANCELLABLE = ['PENDING_PAYMENT', 'PAYMENT_SUBMITTED', 'PAYMENT_VERIFICATION', 'CONFIRMED'];

    function emptyState(en, my, action = '') {
        return `<div class="card empty">${bi(en, my)}${action}</div>`;
    }

    const ORDER_TABS = [
        ['', 'All', 'အားလုံး'],
        ['to_pay', 'To pay', 'ငွေချေရန်'],
        ['checking', 'Checking', 'စစ်ဆေးနေ'],
        ['preparing', 'Preparing', 'ပြင်ဆင်နေ'],
        ['shipping', 'On the way', 'ပို့နေ'],
        ['delivered', 'Delivered', 'ရောက်ပြီး'],
        ['closed', 'Cancelled / returns', 'ပယ်ဖျက် / ပြန်ပို့'],
    ];
    let orderBucket = '';
    let orderPage = 1;

    function payTimeLeft(expiresAt) {
        const minutes = Math.ceil((new Date(expiresAt) - Date.now()) / 60000);
        if (minutes <= 0) return bi('Payment time has ended', 'ငွေချေရမည့် အချိန် ကုန်ပါပြီ');
        const h = Math.floor(minutes / 60);
        const left = h ? `${h} h ${minutes % 60} min` : `${minutes} min`;
        return bi(`${left} left to pay`, `ငွေချေရန် ${left} ကျန်သည်`);
    }

    function orderCard(o) {
        const toPay = o.order_status === 'PENDING_PAYMENT';
        const pieces = (o.items || []).reduce((sum, i) => sum + i.quantity, 0);
        return `
            <article class="list-item">
                <div class="list-item-top">
                    <div>
                        <p class="list-item-title">#${esc(o.order_number)}</p>
                        <p class="list-item-meta">${esc(dateTime(o.created_at))}</p>
                    </div>
                    ${statusBadge(o.order_status)}
                </div>
                <p class="list-item-meta">${esc((o.items || []).map((i) => i.product_name).filter((n, k, a) => a.indexOf(n) === k).join(', '))} · ${pieces} pcs</p>
                <p class="list-item-meta">${paymentMethod(o.payment_method)} · <strong class="price">${ks(o.grand_total)}</strong></p>
                ${toPay && o.reservation_expires_at ? `<p class="pay-timer js-pay-timer" data-expires="${esc(o.reservation_expires_at)}">${payTimeLeft(o.reservation_expires_at)}</p>` : ''}
                <div class="btn-row">
                    <a href="/orders/track/?order=${encodeURIComponent(o.order_number)}" class="btn ${toPay ? 'btn--primary' : 'btn--outline'} btn--sm">${
                        toPay ? bi('Pay now', 'ငွေချေမည်') : bi('Details', 'အသေးစိတ်')}</a>
                    ${CANCELLABLE.includes(o.order_status)
                        ? `<button type="button" class="btn btn--danger btn--sm js-cancel-order" data-order="${esc(o.order_number)}">${bi('Cancel order', 'အော်ဒါ ပယ်ဖျက်မည်')}</button>`
                        : ''}
                </div>
            </article>`;
    }

    async function loadOrders(more = false) {
        const box = $('tab-orders');
        orderPage = more ? orderPage + 1 : 1;
        const bucket = orderBucket;
        const res = await api(`/api/v1/orders?page=${orderPage}${bucket ? `&bucket=${bucket}` : ''}`);
        if (bucket !== orderBucket) return; // another tab was tapped meanwhile
        const orders = res.data.orders || [];
        const counts = res.data.bucket_counts || {};
        const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
        if (!total) {
            box.innerHTML = emptyState('No orders yet', 'အော်ဒါ မရှိသေးပါ', `<a href="/" class="btn btn--outline">${bi('Start shopping', 'ဈေးဝယ်ရန်')}</a>`);
            return;
        }
        if (more) {
            $('order-list').insertAdjacentHTML('beforeend', orders.map(orderCard).join(''));
        } else {
            const scrolled = box.querySelector('.order-filters')?.scrollLeft || 0;
            box.innerHTML = `
                <div class="order-filters" role="group" aria-label="Order status · အော်ဒါ အခြေအနေ">${ORDER_TABS.map(([key, en, my]) => `
                    <button type="button" class="order-filter" data-bucket="${key}" aria-pressed="${key === orderBucket}">
                        ${bi(en, my)}<span class="order-count">${key ? counts[key] || 0 : total}</span>
                    </button>`).join('')}
                </div>
                <div id="order-list" class="list">${orders.length ? orders.map(orderCard).join('') : emptyState('No orders here', 'ဤအခြေအနေတွင် အော်ဒါ မရှိပါ')}</div>
                <button type="button" id="orders-more" class="btn btn--outline">${bi('Show more', 'ထပ်ပြပါ')}</button>`;
            box.querySelector('.order-filters').scrollLeft = scrolled;
        }
        $('orders-more').hidden = !res.meta?.has_next;
    }

    $('tab-orders')?.addEventListener('click', (e) => {
        const filter = e.target.closest('.order-filter');
        if (filter) {
            orderBucket = filter.dataset.bucket;
            return loadOrders().catch(toastError);
        }
        if (e.target.closest('#orders-more')) loadOrders(true).catch(toastError);
    });

    setInterval(() => {
        document.querySelectorAll('.js-pay-timer').forEach((el) => { el.innerHTML = payTimeLeft(el.dataset.expires); });
    }, 30000);

    async function loadWishlist() {
        const box = $('tab-wishlist');
        const items = (await api('/api/v1/wishlist')).data.items || [];
        if (!items.length) {
            box.innerHTML = emptyState('Your wishlist is empty', 'နှစ်သက်စာရင်းတွင် ပစ္စည်း မရှိသေးပါ');
            return;
        }
        box.innerHTML = items.map((w) => `
            <article class="list-item">
                <div class="list-item-top">
                    <div>
                        <p class="list-item-title">${esc(w.product_name)}</p>
                        <p class="list-item-meta"><strong class="price">${ks(w.price)}</strong> · ${w.is_available ? bi('In stock', 'ပစ္စည်း ရှိသည်') : bi('Unavailable', 'မရနိုင်ပါ')}</p>
                    </div>
                </div>
                <div class="btn-row">
                    <button type="button" class="btn btn--primary btn--sm js-move-cart" data-id="${w.product_id}" ${!w.is_available ? 'disabled' : ''}>${bi('Move to bag', 'ခြင်းထဲ ရွှေ့မည်')}</button>
                    <button type="button" class="btn btn--outline btn--sm js-rm-wish" data-id="${w.product_id}">${bi('Remove', 'ဖယ်ရှားမည်')}</button>
                </div>
            </article>`).join('');
    }

    async function loadAddresses() {
        const box = $('addresses-list');
        const addrs = (await api('/api/v1/addresses')).data.addresses || [];
        box.innerHTML = addrs.length ? addrs.map((a) => `
            <article class="list-item">
                <div class="list-item-top">
                    <p class="list-item-title">${esc(a.label)} ${a.is_default ? `<span class="status status--ok"><span>Default</span><span lang="my">ပုံသေ</span></span>` : ''}</p>
                    <button type="button" class="link-btn js-del-addr" data-id="${a.id}">Delete · ဖျက်မည်</button>
                </div>
                <p class="list-item-meta">${esc(a.recipient_name)} · ${esc(a.phone)}</p>
                <p class="list-item-meta">${esc([a.address_line1, a.township, a.city].filter(Boolean).join(', '))}</p>
            </article>`).join('') : emptyState('No saved addresses', 'သိမ်းထားသော လိပ်စာ မရှိသေးပါ');
    }

    async function loadNotifications() {
        const box = $('tab-notifications');
        const list = (await api('/api/v1/notifications')).data.notifications || [];
        box.innerHTML = list.length ? list.map((n) => `
            <article class="list-item">
                <p class="list-item-title">${esc(n.title)}</p>
                <p>${esc(n.message)}</p>
                <p class="list-item-meta">${esc(dateTime(n.created_at))}</p>
            </article>`).join('') : emptyState('No alerts yet', 'အသိပေးချက် မရှိသေးပါ');
    }

    async function loadAccount() {
        let user;
        try {
            user = (await api('/api/v1/auth/me')).data.user;
        } catch (_) {
            $('account-loading').hidden = true;
            $('auth-section').hidden = false;
            $('account-section').hidden = true;
            return;
        }
        $('account-loading').hidden = true;
        $('auth-section').hidden = true;
        $('account-section').hidden = false;
        $('acct-welcome').innerHTML = bi(`Hello, ${user.first_name || user.full_name}`, 'မင်္ဂလာပါ');
        $('acct-email-line').textContent = [user.email, user.phone].filter(Boolean).join(' · ');
        $('prof-first').value = user.first_name || '';
        $('prof-last').value = user.last_name || '';
        $('prof-phone').value = user.phone || '';
        $('prof-lang').value = user.preferred_language || 'my';
        const results = await Promise.allSettled([loadOrders(), loadWishlist(), loadAddresses(), loadNotifications()]);
        const failed = results.find((r) => r.status === 'rejected');
        if (failed) toastError(failed.reason);
    }

    // Tabs
    document.querySelectorAll('.tab').forEach((tab) => {
        tab.addEventListener('click', () => {
            document.querySelectorAll('.tab').forEach((t) => t.setAttribute('aria-selected', String(t === tab)));
            document.querySelectorAll('.tab-panel').forEach((p) => { p.hidden = p.id !== `tab-${tab.dataset.tab}`; });
        });
    });

    // Delegated list actions
    document.addEventListener('click', async (e) => {
        const btn = e.target.closest('.js-cancel-order, .js-move-cart, .js-rm-wish, .js-del-addr');
        if (!btn) return;
        try {
            if (btn.classList.contains('js-cancel-order')) {
                if (!confirm(biText(`Cancel order #${btn.dataset.order}?`, `အော်ဒါ #${btn.dataset.order} ကို ပယ်ဖျက်မလား?`))) return;
                await api(`/api/v1/orders/${encodeURIComponent(btn.dataset.order)}/cancel`, {
                    method: 'POST', body: JSON.stringify({ reason: 'Customer cancelled via account' }),
                });
                toast('Order cancelled', 'အော်ဒါ ပယ်ဖျက်ပြီးပါပြီ', 'ok');
                await loadOrders();
            } else if (btn.classList.contains('js-move-cart')) {
                const res = await api(`/api/v1/wishlist/items/${btn.dataset.id}/move-to-cart`, { method: 'POST', body: '{}' });
                if (res.data?.cart) window.StoreCart?.renderCart(res.data.cart);
                else window.StoreCart && api('/api/v1/cart').then((r) => window.StoreCart.renderCart(r.data.cart));
                toast('Moved to your bag', 'ခြင်းထဲ ရွှေ့ပြီးပါပြီ', 'ok');
                await loadWishlist();
            } else if (btn.classList.contains('js-rm-wish')) {
                await api(`/api/v1/wishlist/items/${btn.dataset.id}`, { method: 'DELETE' });
                await loadWishlist();
            } else if (btn.classList.contains('js-del-addr')) {
                if (!confirm(biText('Delete this address?', 'ဤလိပ်စာကို ဖျက်မလား?'))) return;
                await api(`/api/v1/addresses/${btn.dataset.id}`, { method: 'DELETE' });
                await loadAddresses();
            }
        } catch (err) {
            toastError(err);
        }
    });

    function bindForm(formId, errorId, handler) {
        $(formId)?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const err = $(errorId);
            if (err) err.hidden = true;
            const submit = form.querySelector('button[type="submit"]');
            submit.disabled = true;
            try {
                await handler(Object.fromEntries(new FormData(form)), form);
            } catch (ex) {
                if (err) { err.textContent = ex.message; err.hidden = false; } else toastError(ex);
            } finally {
                submit.disabled = false;
            }
        });
    }

    bindForm('login-form', 'login-error', async (data) => {
        await api('/api/v1/auth/login', { method: 'POST', body: JSON.stringify(data) });
        window.location.reload(); // refresh header name + merged guest bag
    });
    bindForm('register-form', 'register-error', async (data) => {
        await api('/api/v1/auth/register', { method: 'POST', body: JSON.stringify({ ...data, preferred_language: 'my' }) });
        window.location.reload();
    });
    bindForm('address-form', 'address-error', async (data, form) => {
        await api('/api/v1/addresses', { method: 'POST', body: JSON.stringify(data) });
        form.reset();
        form.closest('details')?.removeAttribute('open');
        toast('Address saved', 'လိပ်စာ သိမ်းပြီးပါပြီ', 'ok');
        await loadAddresses();
    });
    bindForm('profile-form', 'profile-status', async (data) => {
        await api('/api/v1/users/profile', { method: 'PATCH', body: JSON.stringify(data) });
        toast('Profile saved', 'သိမ်းဆည်းပြီးပါပြီ', 'ok');
        await loadAccount();
    });

    $('logout-btn')?.addEventListener('click', async () => {
        try { await api('/api/v1/auth/logout', { method: 'POST', body: '{}' }); } catch (_) { /* already signed out */ }
        window.location.reload();
    });

    loadAccount();
})();
