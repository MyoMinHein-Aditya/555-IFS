/* Customer Account, Addresses, Wishlist & Orders UI */
(function () {
    function getCookie(name) {
        const m = document.cookie.match(new RegExp('(^|; )' + name + '=([^;]+)'));
        return m ? decodeURIComponent(m[2]) : '';
    }
    function esc(s) {
        return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }
    function fmt(n) {
        return Math.round(Number(n) || 0).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    }
    async function api(url, opts = {}) {
        const headers = opts.headers ? { ...opts.headers } : {};
        if (!(opts.body instanceof FormData) && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
        const csrf = getCookie('csrftoken');
        if (csrf) headers['X-CSRFToken'] = csrf;
        const r = await fetch(url, { credentials: 'same-origin', ...opts, headers });
        const j = await r.json().catch(() => ({}));
        if (!r.ok || j.success === false) throw new Error(j?.error?.message || `Error ${r.status}`);
        return j;
    }

    document.addEventListener('DOMContentLoaded', async () => {
        const authSec = document.getElementById('auth-section');
        const acctSec = document.getElementById('account-section');

        async function loadAccount() {
            try {
                const me = await api('/api/v1/auth/me');
                const u = me.data.user;
                authSec.hidden = true;
                acctSec.hidden = false;
                document.getElementById('acct-welcome').textContent = `Welcome, ${u.full_name}`;
                document.getElementById('acct-email-line').textContent = `${u.email} • ${u.phone || 'No phone set'}`;
                document.getElementById('prof-first').value = u.first_name || '';
                document.getElementById('prof-last').value = u.last_name || '';
                document.getElementById('prof-phone').value = u.phone || '';
                document.getElementById('prof-lang').value = u.preferred_language || 'en';
                await Promise.all([loadOrders(), loadWishlist(), loadAddresses(), loadNotifications()]);
            } catch (_) {
                authSec.hidden = false;
                acctSec.hidden = true;
            }
        }

        async function loadOrders() {
            const box = document.getElementById('tab-orders');
            const res = await api('/api/v1/orders');
            const orders = res.data.orders || [];
            if (!orders.length) {
                box.innerHTML = '<p>You have not placed any orders yet.</p>';
                return;
            }
            box.innerHTML = orders.map((o) => `
                <div class="order-card">
                    <div class="order-card-top">
                        <strong>Order #${esc(o.order_number)}</strong>
                        <span class="status-pill">${esc(o.order_status)}</span>
                    </div>
                    <p>Total: <strong>${fmt(o.grand_total)} MMK</strong> • Payment: ${esc(o.payment_method)} (${esc(o.payment_status)})</p>
                    <div class="order-card-actions">
                        <a href="/orders/track/?order=${encodeURIComponent(o.order_number)}" class="btn btn-outline" style="flex:0 0 auto;">Track / Pay / Invoice</a>
                        ${['PENDING_PAYMENT', 'PAYMENT_SUBMITTED', 'PAYMENT_VERIFICATION', 'CONFIRMED'].includes(o.order_status)
                            ? `<button type="button" class="btn btn-outline js-cancel-order" data-order="${esc(o.order_number)}" style="flex:0 0 auto;border-color:#E74C3C;color:#E74C3C;">Cancel Order</button>`
                            : ''}
                    </div>
                </div>
            `).join('');
            box.querySelectorAll('.js-cancel-order').forEach((btn) => {
                btn.addEventListener('click', async () => {
                    if (!confirm(`Cancel Order #${btn.dataset.order}?`)) return;
                    try {
                        await api(`/api/v1/orders/${encodeURIComponent(btn.dataset.order)}/cancel`, {
                            method: 'POST',
                            body: JSON.stringify({ reason: 'Customer cancelled via account' }),
                        });
                        await loadOrders();
                    } catch (err) {
                        alert(err.message);
                    }
                });
            });
        }

        async function loadWishlist() {
            const box = document.getElementById('tab-wishlist');
            const res = await api('/api/v1/wishlist');
            const items = res.data.items || [];
            if (!items.length) {
                box.innerHTML = '<p>Your wishlist is empty.</p>';
                return;
            }
            box.innerHTML = items.map((w) => `
                <div class="order-card" style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
                    <div>
                        <strong>${esc(w.product_name)}</strong>
                        <div>${fmt(w.price)} MMK • ${w.is_available ? 'In Stock' : 'Unavailable'}</div>
                    </div>
                    <div style="display:flex;gap:8px;">
                        <button type="button" class="btn btn-primary js-move-cart" data-id="${w.product_id}" ${!w.is_available ? 'disabled' : ''}>Move to Bag</button>
                        <button type="button" class="btn btn-outline js-rm-wish" data-id="${w.product_id}">Remove</button>
                    </div>
                </div>
            `).join('');
            box.querySelectorAll('.js-move-cart').forEach((b) => b.addEventListener('click', async () => {
                await api(`/api/v1/wishlist/items/${b.dataset.id}/move-to-cart`, { method: 'POST', body: '{}' });
                await loadWishlist();
                alert('Moved to shopping bag!');
            }));
            box.querySelectorAll('.js-rm-wish').forEach((b) => b.addEventListener('click', async () => {
                await api(`/api/v1/wishlist/items/${b.dataset.id}`, { method: 'DELETE' });
                await loadWishlist();
            }));
        }

        async function loadAddresses() {
            const box = document.getElementById('addresses-list');
            const res = await api('/api/v1/addresses');
            const addrs = res.data.addresses || [];
            box.innerHTML = addrs.length ? addrs.map((a) => `
                <div class="order-card" style="display:flex;justify-content:space-between;align-items:center;gap:10px;">
                    <div>
                        <strong>${esc(a.label)}</strong> ${a.is_default ? '<span class="status-pill">Default</span>' : ''}
                        <div>${esc(a.recipient_name)} • ${esc(a.phone)}</div>
                        <div>${esc(a.address_line1)}, ${esc(a.township)}, ${esc(a.city)}</div>
                    </div>
                    <button type="button" class="btn btn-outline js-del-addr" data-id="${a.id}" style="flex:0 0 auto;">Delete</button>
                </div>
            `).join('') : '<p>No saved addresses yet.</p>';
            box.querySelectorAll('.js-del-addr').forEach((b) => b.addEventListener('click', async () => {
                await api(`/api/v1/addresses/${b.dataset.id}`, { method: 'DELETE' });
                await loadAddresses();
            }));
        }

        async function loadNotifications() {
            const box = document.getElementById('tab-notifications');
            const res = await api('/api/v1/notifications');
            const list = res.data.notifications || [];
            box.innerHTML = list.length ? list.map((n) => `
                <div class="order-card">
                    <strong>${esc(n.title)}</strong> <small>${new Date(n.created_at).toLocaleString()}</small>
                    <p>${esc(n.message)}</p>
                </div>
            `).join('') : '<p>No alerts yet.</p>';
        }

        document.querySelectorAll('.tab-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('.tab-btn').forEach((b) => b.classList.remove('active'));
                document.querySelectorAll('.tab-panel').forEach((p) => (p.hidden = true));
                btn.classList.add('active');
                const panel = document.getElementById(`tab-${btn.dataset.tab}`);
                if (panel) panel.hidden = false;
            });
        });

        document.getElementById('login-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const err = document.getElementById('login-error');
            err.hidden = true;
            const fd = new FormData(e.target);
            try {
                await api('/api/v1/auth/login', { method: 'POST', body: JSON.stringify(Object.fromEntries(fd)) });
                await loadAccount();
            } catch (ex) {
                err.textContent = ex.message;
                err.hidden = false;
            }
        });

        document.getElementById('register-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const err = document.getElementById('register-error');
            err.hidden = true;
            const fd = new FormData(e.target);
            try {
                await api('/api/v1/auth/register', { method: 'POST', body: JSON.stringify(Object.fromEntries(fd)) });
                await loadAccount();
            } catch (ex) {
                err.textContent = ex.message;
                err.hidden = false;
            }
        });

        document.getElementById('logout-btn')?.addEventListener('click', async () => {
            await api('/api/v1/auth/logout', { method: 'POST', body: '{}' });
            await loadAccount();
        });

        document.getElementById('address-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            await api('/api/v1/addresses', { method: 'POST', body: JSON.stringify(Object.fromEntries(fd)) });
            e.target.reset();
            await loadAddresses();
        });

        document.getElementById('profile-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const fd = new FormData(e.target);
            await api('/api/v1/users/profile', { method: 'PATCH', body: JSON.stringify(Object.fromEntries(fd)) });
            const st = document.getElementById('profile-status');
            st.className = 'form-status-banner success';
            st.textContent = 'Profile saved!';
            st.hidden = false;
            await loadAccount();
        });

        loadAccount();
    });
})();
