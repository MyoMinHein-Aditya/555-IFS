/* Mobile-Friendly Manager Dashboard Client */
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

    document.addEventListener('DOMContentLoaded', () => {
        const loginForm = document.getElementById('mgr-login-form');
        if (loginForm) {
            loginForm.addEventListener('submit', async (e) => {
                e.preventDefault();
                const err = document.getElementById('mgr-login-error');
                err.hidden = true;
                try {
                    await api('/api/v1/auth/login', {
                        method: 'POST',
                        body: JSON.stringify(Object.fromEntries(new FormData(loginForm))),
                    });
                    window.location.reload();
                } catch (ex) {
                    err.textContent = ex.message;
                    err.hidden = false;
                }
            });
            return;
        }

        const orderDialog = document.getElementById('mgr-order-dialog');
        document.getElementById('mgr-od-close')?.addEventListener('click', () => orderDialog?.close());

        let activeOrderTab = 'all';

        async function loadKPIs() {
            const box = document.getElementById('mgr-kpi-grid');
            if (!box) return;
            try {
                const res = await api('/api/v1/analytics/summary');
                const k = res.data.kpis;
                const q = res.data.queues;
                box.innerHTML = `
                    <div class="kpi-card"><span>Revenue (Paid)</span><strong>${fmt(k.recognized_revenue)} MMK</strong></div>
                    <div class="kpi-card"><span>Awaiting Verification</span><strong>${q.payment_verification}</strong></div>
                    <div class="kpi-card"><span>Ready to Pack</span><strong>${q.ready_to_pack}</strong></div>
                    <div class="kpi-card"><span>Low Stock Variants</span><strong>${k.low_stock_variants}</strong></div>
                `;
            } catch (_) {
                box.innerHTML = '';
            }
        }

        async function loadOrders() {
            const tbody = document.getElementById('mgr-orders-tbody');
            const q = document.getElementById('mgr-order-search')?.value.trim() || '';
            const params = new URLSearchParams();
            if (activeOrderTab && activeOrderTab !== 'all') params.set('tab', activeOrderTab);
            if (q) params.set('q', q);

            const res = await api(`/api/v1/admin/orders?${params.toString()}`);
            const orders = res.data.orders || [];
            if (!orders.length) {
                tbody.innerHTML = '<tr><td colspan="6">No orders in this view.</td></tr>';
                return;
            }
            tbody.innerHTML = orders.map((o) => `
                <tr>
                    <th>#${esc(o.order_number)}</th>
                    <td>${esc(o.customer_name)}<br><small>${esc(o.customer_phone)}</small></td>
                    <td>${fmt(o.grand_total)} MMK</td>
                    <td>${esc(o.payment_method)}<br><span class="status-pill">${esc(o.payment_status)}</span></td>
                    <td><span class="status-pill">${esc(o.order_status)}</span></td>
                    <td><button type="button" class="btn btn-primary js-open-order" data-order="${esc(o.order_number)}">Manage</button></td>
                </tr>
            `).join('');
            tbody.querySelectorAll('.js-open-order').forEach((b) => {
                b.addEventListener('click', () => openOrderModal(b.dataset.order));
            });
        }

        async function openOrderModal(orderNum) {
            const res = await api(`/api/v1/admin/orders/${encodeURIComponent(orderNum)}`);
            const o = res.data.order;
            const body = document.getElementById('mgr-od-body');
            const pay = o.payment;
            const ship = o.shipment;
            const addr = o.shipping_address || {};

            body.innerHTML = `
                <h1 id="mgr-od-title" class="checkout-heading">Order #${esc(o.order_number)}</h1>
                <p><strong>Customer:</strong> ${esc(o.customer_name)} — <a href="tel:${esc(o.customer_phone)}">${esc(o.customer_phone)}</a></p>
                <p><strong>Address:</strong> ${esc(addr.address_line1 || '')}, ${esc(addr.township || '')}, ${esc(addr.city || '')}</p>
                <p><strong>Status:</strong> <span class="status-pill">${esc(o.order_status)}</span> | <strong>Payment:</strong> ${esc(o.payment_method)} (<span class="status-pill">${esc(o.payment_status)}</span>)</p>

                <div class="kbzpay-box" style="margin:12px 0;">
                    <strong>Items</strong>
                    <ul style="margin-left:18px;">
                        ${o.items.map((i) => `<li>${esc(i.product_name)} (${esc(i.variant?.size || '')}/${esc(i.variant?.color || '')}) × ${i.quantity} — ${fmt(i.line_total)} MMK</li>`).join('')}
                    </ul>
                    <div style="margin-top:8px;"><strong>Grand Total: ${fmt(o.grand_total)} MMK</strong></div>
                </div>

                ${pay && o.payment_method === 'KBZPAY' && pay.status !== 'PAID' && o.order_status !== 'CANCELLED' ? `
                    <div class="kbzpay-box" style="margin:12px 0;">
                        <h3>KBZPay Payment Verification</h3>
                        <p>Expected: <strong>${fmt(pay.expected_amount)} MMK</strong> | Customer Ref: <strong>${esc(pay.customer_reference || 'None')}</strong></p>
                        ${pay.proof_image_url ? `<p><a href="/api/v1/admin/payments/${pay.id}/proof" target="_blank">View Customer Payment Proof</a></p>` : '<p>No screenshot uploaded.</p>'}
                        <form id="mgr-verify-pay-form" class="store-form" style="margin-top:10px;">
                            <div class="form-grid-2">
                                <div class="field-group">
                                    <label for="mv-amt" class="field-label">Actual Received Amount (MMK) *</label>
                                    <input id="mv-amt" name="received_amount" type="text" inputmode="numeric" class="store-input" value="${Math.round(Number(pay.expected_amount))}" required>
                                </div>
                                <div class="field-group">
                                    <label for="mv-ref" class="field-label">Verified Transaction Ref *</label>
                                    <input id="mv-ref" name="transaction_reference" type="text" class="store-input" value="${esc(pay.customer_reference || '')}" required>
                                </div>
                            </div>
                            <div class="field-group">
                                <label for="mv-note" class="field-label">Verification Notes</label>
                                <input id="mv-note" name="notes" type="text" class="store-input">
                            </div>
                            <div style="display:flex;gap:10px;flex-wrap:wrap;">
                                <button type="submit" class="btn btn-primary">Verify &amp; Mark PAID</button>
                                <button type="button" id="mgr-reject-pay-btn" class="btn btn-outline" style="border-color:#E74C3C;color:#E74C3C;">Reject Payment</button>
                            </div>
                        </form>
                    </div>
                ` : ''}

                ${['CONFIRMED', 'PROCESSING', 'PACKED'].includes(o.order_status) ? `
                    <div class="kbzpay-box" style="margin:12px 0;">
                        <h3>Fulfillment &amp; Ninja Van Myanmar</h3>
                        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
                            ${o.order_status === 'CONFIRMED' ? `<button type="button" class="btn btn-outline js-step-status" data-status="PROCESSING">Mark Processing</button>` : ''}
                            ${['CONFIRMED', 'PROCESSING'].includes(o.order_status) ? `<button type="button" class="btn btn-outline js-step-status" data-status="PACKED">Mark Packed</button>` : ''}
                        </div>
                        <form id="mgr-ship-form" class="store-form">
                            <div class="form-grid-2">
                                <div class="field-group">
                                    <label for="ms-trk" class="field-label">Ninja Van Tracking ID *</label>
                                    <input id="ms-trk" name="tracking_id" type="text" class="store-input" placeholder="e.g. NVMM..." required>
                                </div>
                                <div class="field-group">
                                    <label for="ms-cost" class="field-label">Delivery Cost (MMK)</label>
                                    <input id="ms-cost" name="delivery_cost" type="text" inputmode="numeric" class="store-input" value="${Math.round(Number(o.shipping_fee))}">
                                </div>
                            </div>
                            <button type="submit" class="btn btn-primary">Save Ninja Van Shipment &amp; Mark Shipped</button>
                        </form>
                    </div>
                ` : ''}

                ${ship ? `
                    <div class="kbzpay-box" style="margin:12px 0;">
                        <h3>Shipment (${esc(ship.booking_mode)} Mode)</h3>
                        <p>Tracking ID: <strong>${esc(ship.tracking_id)}</strong> | Status: <strong>${esc(ship.status)}</strong></p>
                        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">
                            <button type="button" class="btn btn-outline js-ship-upd" data-status="OUT_FOR_DELIVERY">Out for Delivery</button>
                            <button type="button" class="btn btn-primary js-ship-upd" data-status="DELIVERED">Mark Delivered</button>
                            <button type="button" class="btn btn-outline js-ship-upd" data-status="DELIVERY_FAILED">Delivery Failed</button>
                        </div>
                    </div>
                ` : ''}

                <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;">
                    <button type="button" id="mgr-resend-viber-btn" class="btn btn-accent">Resend Viber Alert</button>
                    ${!['DELIVERED', 'CANCELLED', 'REFUNDED'].includes(o.order_status) ? `<button type="button" id="mgr-cancel-order-btn" class="btn btn-outline" style="border-color:#E74C3C;color:#E74C3C;">Cancel Order</button>` : ''}
                </div>
            `;

            document.getElementById('mgr-verify-pay-form')?.addEventListener('submit', async (e) => {
                e.preventDefault();
                try {
                    await api(`/api/v1/admin/payments/${pay.id}/verify`, {
                        method: 'POST',
                        body: JSON.stringify(Object.fromEntries(new FormData(e.target))),
                    });
                    await refreshAll();
                    await openOrderModal(o.order_number);
                } catch (ex) { alert(ex.message); }
            });

            document.getElementById('mgr-reject-pay-btn')?.addEventListener('click', async () => {
                const reason = prompt('Reason for rejecting payment:');
                if (!reason) return;
                try {
                    await api(`/api/v1/admin/payments/${pay.id}/reject`, {
                        method: 'POST',
                        body: JSON.stringify({ reason }),
                    });
                    await refreshAll();
                    await openOrderModal(o.order_number);
                } catch (ex) { alert(ex.message); }
            });

            body.querySelectorAll('.js-step-status').forEach((btn) => btn.addEventListener('click', async () => {
                try {
                    await api(`/api/v1/admin/orders/${encodeURIComponent(o.order_number)}/status`, {
                        method: 'POST',
                        body: JSON.stringify({ status: btn.dataset.status }),
                    });
                    await refreshAll();
                    await openOrderModal(o.order_number);
                } catch (ex) { alert(ex.message); }
            }));

            document.getElementById('mgr-ship-form')?.addEventListener('submit', async (e) => {
                e.preventDefault();
                try {
                    const data = Object.fromEntries(new FormData(e.target));
                    data.mark_shipped = true;
                    await api(`/api/v1/admin/shipping/orders/${encodeURIComponent(o.order_number)}/shipments`, {
                        method: 'POST',
                        body: JSON.stringify(data),
                    });
                    await refreshAll();
                    await openOrderModal(o.order_number);
                } catch (ex) { alert(ex.message); }
            });

            body.querySelectorAll('.js-ship-upd').forEach((btn) => btn.addEventListener('click', async () => {
                try {
                    await api(`/api/v1/admin/shipping/shipments/${ship.id}/tracking`, {
                        method: 'POST',
                        body: JSON.stringify({ status: btn.dataset.status }),
                    });
                    await refreshAll();
                    await openOrderModal(o.order_number);
                } catch (ex) { alert(ex.message); }
            }));

            document.getElementById('mgr-resend-viber-btn')?.addEventListener('click', async () => {
                const r = await api(`/api/v1/admin/notifications/orders/${encodeURIComponent(o.order_number)}/resend-viber`, { method: 'POST', body: '{}' });
                alert(`Viber notification status: ${r.data.status}${r.data.error_message ? ' (' + r.data.error_message + ')' : ''}`);
            });

            document.getElementById('mgr-cancel-order-btn')?.addEventListener('click', async () => {
                const reason = prompt('Cancellation reason:');
                if (!reason) return;
                try {
                    await api(`/api/v1/admin/orders/${encodeURIComponent(o.order_number)}/status`, {
                        method: 'POST',
                        body: JSON.stringify({ status: 'CANCELLED', note: reason }),
                    });
                    await refreshAll();
                    orderDialog.close();
                } catch (ex) { alert(ex.message); }
            });

            if (!orderDialog.open) orderDialog.showModal();
        }

        async function loadInventory(lowOnly = false) {
            const tbody = document.getElementById('mgr-inventory-tbody');
            const url = lowOnly ? '/api/v1/admin/inventory/low-stock' : '/api/v1/admin/inventory';
            const res = await api(url);
            const list = lowOnly ? (res.data.low_stock_variants || []) : (res.data.inventory || []);
            tbody.innerHTML = list.map((v) => `
                <tr>
                    <th>${esc(v.sku)}</th>
                    <td>${esc(v.size)} / ${esc(v.color)}</td>
                    <td>${v.available_qty}</td>
                    <td>${v.reserved_qty}</td>
                    <td>${v.sold_qty}</td>
                    <td><button type="button" class="btn btn-outline js-adj-inv" data-id="${v.id}" data-qty="${v.available_qty}">Set Stock</button></td>
                </tr>
            `).join('');
            tbody.querySelectorAll('.js-adj-inv').forEach((b) => b.addEventListener('click', async () => {
                const newQty = prompt(`Set available stock for SKU (current: ${b.dataset.qty}):`, b.dataset.qty);
                if (newQty === null) return;
                try {
                    await api(`/api/v1/admin/inventory/${b.dataset.id}/adjust`, {
                        method: 'POST',
                        body: JSON.stringify({ set_available_qty: Number(newQty), notes: 'Adjusted in Manager Dashboard' }),
                    });
                    await loadInventory(lowOnly);
                    await loadKPIs();
                } catch (ex) { alert(ex.message); }
            }));
        }

        async function loadReturns() {
            const box = document.getElementById('mgr-returns-list');
            const res = await api('/api/v1/admin/returns');
            const list = res.data.returns || [];
            box.innerHTML = list.length ? list.map((r) => `
                <div class="order-card">
                    <strong>${esc(r.return_number)}</strong> — Order #${esc(r.order_number)} (${esc(r.request_type)}) <span class="status-pill">${esc(r.status)}</span>
                    <p>Reason: ${esc(r.reason)}</p>
                </div>
            `).join('') : '<p>No return requests.</p>';
        }

        async function loadSettings() {
            const res = await api('/api/v1/admin/settings');
            const s = res.data.settings;
            document.getElementById('set-kp-name').value = s.kbzpay_account_name || '';
            document.getElementById('set-kp-num').value = s.kbzpay_account_number || '';
            document.getElementById('set-free-ship').value = s.free_shipping_threshold || '';
            document.getElementById('set-ship-fee').value = s.default_shipping_fee || '';
            document.getElementById('set-nv-mode').value = s.ninjavan_mode || 'MANUAL';
            document.getElementById('set-kp-inst').value = s.kbzpay_instructions || '';
        }

        async function loadLogs() {
            const box = document.getElementById('mgr-notif-logs');
            const res = await api('/api/v1/admin/notifications');
            const logs = res.data.logs || [];
            box.innerHTML = logs.length ? logs.map((l) => `
                <div class="order-card">
                    <strong>${esc(l.channel)} • ${esc(l.message_type)}</strong> (${esc(l.order_number || '-')}) <span class="status-pill">${esc(l.status)}</span>
                    <small style="display:block;">Attempts: ${l.attempt_count} • ${new Date(l.created_at).toLocaleString()}</small>
                    ${l.error_message ? `<div style="color:#E74C3C;font-size:0.85rem;">${esc(l.error_message)}</div>` : ''}
                </div>
            `).join('') : '<p>No notification logs yet.</p>';
        }

        async function refreshAll() {
            await Promise.all([loadKPIs(), loadOrders()]);
        }

        // Top section tabs
        document.querySelectorAll('.tab-btn').forEach((btn) => {
            btn.addEventListener('click', async () => {
                document.querySelectorAll('.tab-btn').forEach((b) => b.classList.remove('active'));
                document.querySelectorAll('.mgr-section').forEach((s) => (s.hidden = true));
                btn.classList.add('active');
                const sec = document.getElementById(`sec-${btn.dataset.section}`);
                if (sec) sec.hidden = false;
                if (btn.dataset.section === 'inventory') await loadInventory(false);
                if (btn.dataset.section === 'returns') await loadReturns();
                if (btn.dataset.section === 'settings') await loadSettings();
                if (btn.dataset.section === 'logs') await loadLogs();
            });
        });

        // Order filter tabs
        document.querySelectorAll('#mgr-order-tabs .order-filter-pill').forEach((pill) => {
            pill.addEventListener('click', () => {
                document.querySelectorAll('#mgr-order-tabs .order-filter-pill').forEach((p) => p.classList.remove('active'));
                pill.classList.add('active');
                activeOrderTab = pill.dataset.tab;
                loadOrders();
            });
        });

        document.getElementById('mgr-order-search-btn')?.addEventListener('click', loadOrders);
        document.getElementById('mgr-low-stock-btn')?.addEventListener('click', () => loadInventory(true));
        document.getElementById('mgr-retry-viber-btn')?.addEventListener('click', async () => {
            const r = await api('/api/v1/admin/notifications/retry-viber', { method: 'POST', body: '{}' });
            alert(`Retried: ${r.data.retried}, Succeeded: ${r.data.succeeded}`);
            await loadLogs();
        });

        document.getElementById('mgr-settings-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const st = document.getElementById('mgr-settings-status');
            const fd = new FormData(e.target);
            if (!fd.get('kbzpay_qr_image') || fd.get('kbzpay_qr_image').size === 0) fd.delete('kbzpay_qr_image');
            try {
                await api('/api/v1/admin/settings', { method: 'POST', body: fd });
                st.className = 'form-status-banner success';
                st.textContent = 'Store settings saved!';
                st.hidden = false;
            } catch (ex) {
                st.className = 'form-status-banner error';
                st.textContent = ex.message;
                st.hidden = false;
            }
        });

        refreshAll().then(() => {
            const initOrder = document.body.dataset.initialOrder;
            if (initOrder) openOrderModal(initOrder).catch(() => {});
        });
    });
})();
