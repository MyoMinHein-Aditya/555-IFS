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
    function showBanner(el, msg, isError = false) {
        if (!el) return;
        el.className = `form-status-banner ${isError ? 'error' : 'success'}`;
        el.textContent = msg;
        el.hidden = false;
    }
    function branchStatusClass(status) {
        const s = String(status || '').toUpperCase();
        if (s === 'PAUSED') return 'status-paused';
        if (s === 'CLOSED') return 'status-closed';
        return 'status-active';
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
        document.getElementById('admin-logout-btn')?.addEventListener('click', async () => {
            await api('/api/v1/auth/logout', { method: 'POST', body: '{}' }).catch(() => {});
            window.location.reload();
        });
        document.getElementById('admin-switch-acct-btn')?.addEventListener('click', async () => {
            await api('/api/v1/auth/logout', { method: 'POST', body: '{}' }).catch(() => {});
            window.location.reload();
        });

        const loginForm = document.getElementById('mgr-login-form');
        if (loginForm) {
            loginForm.addEventListener('submit', async (e) => {
                e.preventDefault();
                const err = document.getElementById('mgr-login-error');
                err.hidden = true;
                try {
                    const res = await api('/api/v1/auth/login', {
                        method: 'POST',
                        body: JSON.stringify(Object.fromEntries(new FormData(loginForm))),
                    });
                    const u = res.data?.user || {};
                    const roles = Array.isArray(u.roles) ? u.roles : [];
                    const isAdmin = Boolean(u.is_superuser || roles.includes('super_admin') || roles.includes('store_admin'));
                    if (!isAdmin) {
                        await api('/api/v1/auth/logout', { method: 'POST', body: '{}' }).catch(() => {});
                        throw new Error('Access denied: Only authorized store administrators can access the Admin Panel.');
                    }
                    window.location.reload();
                } catch (ex) {
                    err.textContent = ex.message;
                    err.hidden = false;
                }
            });
            return;
        }

        if (!document.getElementById('mgr-orders-tbody')) return;

        const orderDialog = document.getElementById('mgr-order-dialog');
        document.getElementById('mgr-od-close')?.addEventListener('click', () => orderDialog?.close());
        const receiptDialog = document.getElementById('mgr-receipt-dialog');
        document.getElementById('mgr-rcpt-close')?.addEventListener('click', () => receiptDialog?.close());

        let activeOrderTab = 'all';
        let activeReceiptStatus = '';
        let cachedBranches = [];
        let biLowStockOnly = false;

        const OFFICIAL_BRANCH_FALLBACK = [
            { code: 'MDY', name: '555 Indian Fashion Store Mandalay' },
            { code: 'YGN', name: '555 Indian Fashion Store Yangon' },
        ];

        function getBranchOptionsList() {
            if (cachedBranches.length) {
                const knownCodes = new Set(cachedBranches.map((b) => b.code));
                const extras = OFFICIAL_BRANCH_FALLBACK.filter((f) => !knownCodes.has(f.code));
                return [...cachedBranches, ...extras];
            }
            return OFFICIAL_BRANCH_FALLBACK;
        }

        async function loadKPIs() {
            const box = document.getElementById('mgr-kpi-grid');
            if (!box) return;
            try {
                const res = await api('/api/v1/analytics/summary');
                const k = res.data.kpis;
                const q = res.data.queues;
                const bp = Array.isArray(res.data.branch_performance) ? res.data.branch_performance : [];
                const branchSummaryHtml = bp.map((b) => `
                    <div class="kpi-card">
                        <span>${esc(b.fulfillment_branch__code)} Branch Orders</span>
                        <strong>${b.total_orders} (${fmt(b.revenue)} MMK)</strong>
                    </div>
                `).join('');
                box.innerHTML = `
                    <div class="kpi-card"><span>Revenue (Paid)</span><strong>${fmt(k.recognized_revenue)} MMK</strong></div>
                    <div class="kpi-card"><span>Awaiting Verification</span><strong>${q.payment_verification}</strong></div>
                    <div class="kpi-card"><span>Ready to Pack</span><strong>${q.ready_to_pack}</strong></div>
                    <div class="kpi-card"><span>Low Stock Variants</span><strong>${k.low_stock_variants}</strong></div>
                    ${branchSummaryHtml}
                `;
            } catch (_) {
                box.innerHTML = '';
            }
        }

        async function loadOrders() {
            const tbody = document.getElementById('mgr-orders-tbody');
            const q = document.getElementById('mgr-order-search')?.value.trim() || '';
            const branch = document.getElementById('mgr-order-branch-filter')?.value || '';
            const params = new URLSearchParams();
            if (activeOrderTab && activeOrderTab !== 'all') params.set('tab', activeOrderTab);
            if (branch) params.set('branch', branch);
            if (q) params.set('q', q);

            const res = await api(`/api/v1/admin/orders?${params.toString()}`);
            const orders = res.data.orders || [];
            if (!orders.length) {
                tbody.innerHTML = '<tr><td colspan="7">No orders in this view.</td></tr>';
                return;
            }
            tbody.innerHTML = orders.map((o) => `
                <tr>
                    <th>#${esc(o.order_number)}</th>
                    <td>${esc(o.customer_name)}<br><small>${esc(o.customer_phone)}</small></td>
                    <td>${o.fulfillment_branch ? `<span class="branch-code-badge">${esc(o.fulfillment_branch.code)}</span>` : '<span class="muted-text">—</span>'}</td>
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
            const fb = o.fulfillment_branch;
            const canOverrideBranch = !['SHIPPED', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED', 'REFUNDED'].includes(o.order_status);
            const branchOpts = getBranchOptionsList();
            const lifecycle = ['PENDING_PAYMENT', 'PAYMENT_VERIFICATION', 'CONFIRMED', 'PROCESSING', 'PACKED', 'SHIPPED', 'OUT_FOR_DELIVERY', 'DELIVERED'];
            const currentIdx = lifecycle.indexOf(o.order_status);
            const stepperHtml = `
                <div class="order-stepper" aria-label="Order progress">
                    ${lifecycle.map((st, idx) => {
                        const cls = st === o.order_status ? 'is-current' : (currentIdx > idx ? 'is-done' : '');
                        return `<span class="step-chip ${cls}">${esc(st.replace(/_/g, ' '))}</span>`;
                    }).join('')}
                </div>
            `;

            body.innerHTML = `
                <h1 id="mgr-od-title" class="checkout-heading">Order #${esc(o.order_number)}</h1>
                ${stepperHtml}
                <p><strong>Customer:</strong> ${esc(o.customer_name)} — <a href="tel:${esc(o.customer_phone)}">${esc(o.customer_phone)}</a></p>
                <p><strong>Address:</strong> ${esc(addr.address_line1 || '')}, ${esc(addr.township || '')}, ${esc(addr.city || '')}</p>
                <p><strong>Status:</strong> <span class="status-pill">${esc(o.order_status)}</span> | <strong>Payment:</strong> ${esc(o.payment_method)} (<span class="status-pill">${esc(o.payment_status)}</span>)</p>
                <p><strong>Fulfillment Branch:</strong> ${fb ? `<span class="branch-code-badge">${esc(fb.code)}</span> ${esc(fb.name)}` : 'Unassigned'}</p>
                ${o.branch_override_reason ? `<p class="muted-text"><strong>Branch Override Reason:</strong> ${esc(o.branch_override_reason)}</p>` : ''}

                <div class="kbzpay-box" style="margin:12px 0;">
                    <strong>Items</strong>
                    <ul style="margin-left:18px;">
                        ${o.items.map((i) => `<li>${esc(i.product_name)} (${esc(i.variant?.size || '')}/${esc(i.variant?.color || '')}) × ${i.quantity} — ${fmt(i.line_total)} MMK</li>`).join('')}
                    </ul>
                    <div style="margin-top:8px;"><strong>Grand Total: ${fmt(o.grand_total)} MMK</strong></div>
                </div>

                ${canOverrideBranch ? `
                    <div class="kbzpay-box" style="margin:12px 0;">
                        <h3>Reassign / Override Branch</h3>
                        <form id="mgr-assign-branch-form" class="store-form" style="margin-top:8px;">
                            <div class="form-grid-2">
                                <div class="field-group">
                                    <label for="mab-code" class="field-label">Target Branch *</label>
                                    <select id="mab-code" name="branch_code" class="store-input" required>
                                        ${branchOpts.map((b) => `<option value="${esc(b.code)}" ${fb && fb.code === b.code ? 'selected' : ''}>${esc(b.code)} — ${esc(b.name)}</option>`).join('')}
                                    </select>
                                </div>
                                <div class="field-group">
                                    <label for="mab-reason" class="field-label">Override Reason *</label>
                                    <input id="mab-reason" name="reason" type="text" class="store-input" placeholder="e.g. Consolidate dispatch or closer stock" required>
                                </div>
                            </div>
                            <div id="mgr-assign-branch-status" class="form-status-banner" aria-live="polite" hidden></div>
                            <div>
                                <button type="submit" class="btn btn-outline">Reassign / Override Branch</button>
                            </div>
                        </form>
                    </div>
                ` : ''}

                ${pay && o.payment_method === 'KBZPAY' && pay.status !== 'PAID' && o.order_status !== 'CANCELLED' ? `
                    <div class="kbzpay-box" style="margin:12px 0;">
                        <h3>KBZPay Receipt Inspection &amp; Payment Approval</h3>
                        <p>Expected: <strong>${fmt(pay.expected_amount)} MMK</strong> | Submitted: <strong>${pay.submitted_amount ? fmt(pay.submitted_amount) + ' MMK' : '—'}</strong> | Customer Ref: <strong>${esc(pay.customer_reference || 'None')}</strong></p>
                        ${pay.proof_image_url ? `
                            <div style="margin:10px 0;">
                                <img src="/api/v1/admin/payments/${pay.id}/proof" alt="KBZPay Receipt" class="receipt-preview-large">
                                <p style="text-align:center;"><a href="/api/v1/admin/payments/${pay.id}/proof" target="_blank" rel="noopener">Open Full Receipt in New Tab</a></p>
                            </div>
                        ` : '<p class="muted-text">No receipt screenshot uploaded yet.</p>'}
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
                                <button type="button" id="mgr-reject-pay-btn" class="btn btn-outline btn-danger-brand">Reject Payment</button>
                            </div>
                        </form>
                    </div>
                ` : ''}

                ${['CONFIRMED', 'PROCESSING', 'PACKED'].includes(o.order_status) ? `
                    <div class="kbzpay-box" style="margin:12px 0;">
                        <h3>Fulfillment &amp; Delivery Dispatch</h3>
                        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
                            ${o.order_status === 'CONFIRMED' ? `<button type="button" class="btn btn-outline js-step-status" data-status="PROCESSING">Mark Processing</button>` : ''}
                            ${['CONFIRMED', 'PROCESSING'].includes(o.order_status) ? `<button type="button" class="btn btn-outline js-step-status" data-status="PACKED">Mark Packed</button>` : ''}
                        </div>
                        <form id="mgr-ship-form" class="store-form">
                            <div class="form-grid-2">
                                <div class="field-group">
                                    <label for="ms-trk" class="field-label">Dispatch / Tracking ID *</label>
                                    <input id="ms-trk" name="tracking_id" type="text" class="store-input" placeholder="e.g. DLV-2026-001" required>
                                </div>
                                <div class="field-group">
                                    <label for="ms-cost" class="field-label">Delivery Cost (MMK)</label>
                                    <input id="ms-cost" name="delivery_cost" type="text" inputmode="numeric" class="store-input" value="${Math.round(Number(o.shipping_fee))}">
                                </div>
                            </div>
                            <button type="submit" class="btn btn-primary">Save Dispatch &amp; Mark Shipped</button>
                        </form>
                    </div>
                ` : ''}

                ${ship ? `
                    <div class="kbzpay-box" style="margin:12px 0;">
                        <h3>Delivery Tracking (${esc(ship.provider)})</h3>
                        <p>Tracking ID: <strong>${esc(ship.tracking_id)}</strong> | Current Status: <span class="status-pill">${esc(ship.status)}</span></p>
                        ${o.order_status !== 'DELIVERED' ? `
                            <form id="mgr-track-step-form" class="store-form" style="margin-top:10px;">
                                <div class="form-grid-2">
                                    <div class="field-group">
                                        <label for="mts-status" class="field-label">Select Tracking Step *</label>
                                        <select id="mts-status" name="status" class="store-input">
                                            <option value="PICKED_UP">Picked Up (Shipped)</option>
                                            <option value="IN_TRANSIT">In Transit</option>
                                            <option value="OUT_FOR_DELIVERY">Out for Delivery</option>
                                            <option value="DELIVERED" selected>Delivered</option>
                                            <option value="DELIVERY_FAILED">Delivery Failed</option>
                                        </select>
                                    </div>
                                    <div class="field-group">
                                        <label for="mts-loc" class="field-label">Current Location</label>
                                        <input id="mts-loc" name="location" type="text" class="store-input" placeholder="e.g. Yangon Hub / Customer Address">
                                    </div>
                                </div>
                                <div class="field-group">
                                    <label for="mts-desc" class="field-label">Tracking Note</label>
                                    <input id="mts-desc" name="description" type="text" class="store-input" placeholder="e.g. Handed over to customer">
                                </div>
                                <button type="submit" class="btn btn-primary">Update Delivery Tracking</button>
                            </form>
                        ` : '<p style="margin-top:6px;"><strong>✅ Order has been delivered.</strong></p>'}
                        ${(ship.events && ship.events.length) ? `
                            <ul style="margin:10px 0 0 18px;font-size:0.85rem;">
                                ${ship.events.map((ev) => `<li><strong>${esc(ev.status)}</strong> — ${esc(ev.description)} ${ev.location ? `(${esc(ev.location)})` : ''} <small>${new Date(ev.event_time).toLocaleString()}</small></li>`).join('')}
                            </ul>
                        ` : ''}
                    </div>
                ` : ''}

                <div class="kbzpay-box" style="margin:12px 0;">
                    <strong>Order Status Timeline</strong>
                    <ul style="margin:6px 0 0 18px;font-size:0.84rem;">
                        ${(o.status_history || []).map((h) => `<li><strong>${esc(h.to_status)}</strong> — ${esc(h.note || '')} <small>(${new Date(h.created_at).toLocaleString()})</small></li>`).join('')}
                    </ul>
                </div>

                <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;">
                    <button type="button" id="mgr-resend-viber-btn" class="btn btn-accent">Resend Viber Alert</button>
                    ${!['DELIVERED', 'CANCELLED', 'REFUNDED'].includes(o.order_status) ? `<button type="button" id="mgr-cancel-order-btn" class="btn btn-outline btn-danger-brand">Cancel Order</button>` : ''}
                </div>
            `;

            document.getElementById('mgr-assign-branch-form')?.addEventListener('submit', async (e) => {
                e.preventDefault();
                const st = document.getElementById('mgr-assign-branch-status');
                const payload = Object.fromEntries(new FormData(e.target));
                try {
                    await api(`/api/v1/admin/orders/${encodeURIComponent(o.order_number)}/assign-branch`, {
                        method: 'POST',
                        body: JSON.stringify(payload),
                    });
                    await refreshAll();
                    await openOrderModal(o.order_number);
                } catch (ex) {
                    showBanner(st, ex.message, true);
                }
            });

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

            document.getElementById('mgr-track-step-form')?.addEventListener('submit', async (e) => {
                e.preventDefault();
                try {
                    await api(`/api/v1/admin/shipping/shipments/${ship.id}/tracking`, {
                        method: 'POST',
                        body: JSON.stringify(Object.fromEntries(new FormData(e.target))),
                    });
                    await refreshAll();
                    await openOrderModal(o.order_number);
                } catch (ex) { alert(ex.message); }
            });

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

        // --- Receipts & Payments Tab ---
        async function loadReceipts() {
            const tbody = document.getElementById('mgr-receipts-tbody');
            const stBanner = document.getElementById('mgr-receipts-status');
            if (!tbody) return;
            const params = new URLSearchParams({ per_page: '50' });
            if (activeReceiptStatus) params.set('status', activeReceiptStatus);
            const res = await api(`/api/v1/admin/payments?${params.toString()}`);
            const list = res.data.payments || [];
            if (!list.length) {
                tbody.innerHTML = '<tr><td colspan="6">No payment receipts found in this filter.</td></tr>';
                return;
            }
            tbody.innerHTML = list.map((p) => `
                <tr>
                    <th>#${esc(p.order_number)}</th>
                    <td>${esc(p.method)}<br><span class="status-pill">${esc(p.status)}</span></td>
                    <td>Exp: <strong>${fmt(p.expected_amount)} MMK</strong><br>Sub: ${p.submitted_amount ? fmt(p.submitted_amount) + ' MMK' : '—'}<br>Ver: ${fmt(p.verified_amount)} MMK</td>
                    <td>Cust: ${esc(p.customer_reference || '—')}<br>Txn: ${esc(p.transaction_reference || '—')}</td>
                    <td>
                        ${p.proof_image_url
                            ? `<img src="/api/v1/admin/payments/${p.id}/proof" alt="Receipt" class="receipt-thumb js-inspect-rcpt" data-pay-id="${p.id}">`
                            : '<span class="muted-text">No image</span>'}
                    </td>
                    <td>
                        <div class="branch-actions-cell">
                            <button type="button" class="btn btn-primary js-inspect-rcpt" data-pay-id="${p.id}">Check Receipt</button>
                            <button type="button" class="btn btn-outline js-rcpt-open-ord" data-order="${esc(p.order_number)}">Track Order</button>
                        </div>
                    </td>
                </tr>
            `).join('');

            tbody.querySelectorAll('.js-inspect-rcpt').forEach((el) => {
                el.addEventListener('click', () => {
                    const p = list.find((item) => String(item.id) === String(el.dataset.payId));
                    if (p) openReceiptModal(p, stBanner);
                });
            });
            tbody.querySelectorAll('.js-rcpt-open-ord').forEach((btn) => {
                btn.addEventListener('click', () => openOrderModal(btn.dataset.order));
            });
        }

        function openReceiptModal(p, stBanner) {
            const body = document.getElementById('mgr-rcpt-body');
            if (!body || !receiptDialog) return;
            body.innerHTML = `
                <h1 id="mgr-rcpt-title" class="checkout-heading">Receipt Check — Order #${esc(p.order_number)}</h1>
                <p><strong>Method:</strong> ${esc(p.method)} | <strong>Status:</strong> <span class="status-pill">${esc(p.status)}</span></p>
                <p><strong>Expected:</strong> ${fmt(p.expected_amount)} MMK | <strong>Submitted:</strong> ${p.submitted_amount ? fmt(p.submitted_amount) + ' MMK' : '—'} | <strong>Customer Ref:</strong> ${esc(p.customer_reference || 'None')}</p>
                ${p.rejection_reason ? `<p class="text-brand-error"><strong>Previous Rejection:</strong> ${esc(p.rejection_reason)}</p>` : ''}
                ${p.proof_image_url
                    ? `<img src="/api/v1/admin/payments/${p.id}/proof" alt="Customer Payment Receipt" class="receipt-preview-large"><p style="text-align:center;"><a href="/api/v1/admin/payments/${p.id}/proof" target="_blank" rel="noopener">Open Full Size Image</a></p>`
                    : '<div class="kbzpay-box" style="margin:10px 0;">No receipt screenshot uploaded for this payment.</div>'}
                ${p.status !== 'PAID' && p.status !== 'CANCELLED' ? `
                    <form id="rcpt-verify-form" class="store-form" style="margin-top:12px;">
                        <div class="form-grid-2">
                            <div class="field-group">
                                <label for="rv-amt" class="field-label">Verified Received Amount (MMK) *</label>
                                <input id="rv-amt" name="received_amount" type="text" inputmode="numeric" class="store-input" value="${Math.round(Number(p.expected_amount))}" required>
                            </div>
                            <div class="field-group">
                                <label for="rv-ref" class="field-label">KBZPay / Bank Transaction Ref *</label>
                                <input id="rv-ref" name="transaction_reference" type="text" class="store-input" value="${esc(p.customer_reference || '')}" required>
                            </div>
                        </div>
                        <div class="field-group">
                            <label for="rv-notes" class="field-label">Admin Notes</label>
                            <input id="rv-notes" name="notes" type="text" class="store-input">
                        </div>
                        <div id="rcpt-modal-status" class="form-status-banner" hidden></div>
                        <div style="display:flex;gap:10px;flex-wrap:wrap;">
                            <button type="submit" class="btn btn-primary">Approve Payment (Mark PAID)</button>
                            <button type="button" id="rcpt-reject-btn" class="btn btn-outline btn-danger-brand">Reject Receipt</button>
                        </div>
                    </form>
                ` : `<p style="margin-top:10px;"><strong>Verified By:</strong> ${esc(p.verified_by || '—')} | <strong>Txn Ref:</strong> ${esc(p.transaction_reference || '—')}</p>`}
            `;

            document.getElementById('rcpt-verify-form')?.addEventListener('submit', async (e) => {
                e.preventDefault();
                const ms = document.getElementById('rcpt-modal-status');
                try {
                    await api(`/api/v1/admin/payments/${p.id}/verify`, {
                        method: 'POST',
                        body: JSON.stringify(Object.fromEntries(new FormData(e.target))),
                    });
                    receiptDialog.close();
                    showBanner(stBanner, `Payment for Order #${p.order_number} approved and marked PAID.`);
                    await Promise.all([loadReceipts(), refreshAll()]);
                } catch (ex) {
                    showBanner(ms, ex.message, true);
                }
            });

            document.getElementById('rcpt-reject-btn')?.addEventListener('click', async () => {
                const reason = prompt('Reason for rejecting receipt:');
                if (!reason) return;
                const ms = document.getElementById('rcpt-modal-status');
                try {
                    await api(`/api/v1/admin/payments/${p.id}/reject`, {
                        method: 'POST',
                        body: JSON.stringify({ reason }),
                    });
                    receiptDialog.close();
                    showBanner(stBanner, `Receipt for Order #${p.order_number} rejected.`);
                    await Promise.all([loadReceipts(), refreshAll()]);
                } catch (ex) {
                    showBanner(ms, ex.message, true);
                }
            });

            receiptDialog.showModal();
        }

        // --- Deliveries & Tracking Tab ---
        async function loadDeliveries() {
            const tbody = document.getElementById('mgr-deliveries-tbody');
            if (!tbody) return;
            const res = await api('/api/v1/admin/orders?per_page=100');
            const orders = (res.data.orders || []).filter((o) =>
                ['CONFIRMED', 'PROCESSING', 'PACKED', 'SHIPPED', 'OUT_FOR_DELIVERY', 'DELIVERED', 'DELIVERY_FAILED'].includes(o.order_status)
            );
            if (!orders.length) {
                tbody.innerHTML = '<tr><td colspan="6">No confirmed orders or active deliveries yet.</td></tr>';
                return;
            }
            tbody.innerHTML = orders.map((o) => {
                const addr = o.shipping_address || {};
                const trk = o.shipment ? o.shipment.tracking_id : 'Not Dispatched';
                return `
                    <tr>
                        <th>#${esc(o.order_number)}</th>
                        <td>${esc(o.customer_name)}<br><small>${esc(addr.township || '')}, ${esc(addr.city || '')}</small></td>
                        <td>${o.fulfillment_branch ? `<span class="branch-code-badge">${esc(o.fulfillment_branch.code)}</span>` : '—'}</td>
                        <td>${esc(trk)}</td>
                        <td><span class="status-pill">${esc(o.order_status)}</span></td>
                        <td><button type="button" class="btn btn-primary js-deliv-track" data-order="${esc(o.order_number)}">Dispatch / Track</button></td>
                    </tr>
                `;
            }).join('');
            tbody.querySelectorAll('.js-deliv-track').forEach((btn) => {
                btn.addEventListener('click', () => openOrderModal(btn.dataset.order));
            });
        }

        // --- Catalog & Items (Upload & Delete) Tab ---
        async function loadCatalog() {
            const catSel = document.getElementById('new-prod-cat');
            const tbody = document.getElementById('mgr-products-tbody');
            const stBanner = document.getElementById('mgr-catalog-status');
            if (!tbody) return;

            const [catsRes, prodsRes] = await Promise.all([
                api('/api/v1/admin/categories'),
                api('/api/v1/admin/products?per_page=100'),
            ]);
            const cats = catsRes.data.categories || [];
            if (catSel && cats.length) {
                const prev = catSel.value;
                catSel.innerHTML = cats.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
                if (prev) catSel.value = prev;
            }

            const products = prodsRes.data.products || [];
            if (!products.length) {
                tbody.innerHTML = '<tr><td colspan="7">No products in catalog.</td></tr>';
                return;
            }
            tbody.innerHTML = products.map((p) => `
                <tr>
                    <td>${p.main_image_url ? `<img src="${esc(p.main_image_url)}" alt="${esc(p.name)}" class="prod-thumb">` : '—'}</td>
                    <th>${esc(p.name)}<br><small class="muted-text">${esc(p.sku || '')}</small></th>
                    <td>${esc(p.category?.name || '')}</td>
                    <td>${fmt(p.price)} MMK</td>
                    <td>${p.stock}</td>
                    <td><span class="status-pill">${esc(p.status)}</span></td>
                    <td>
                        <div class="branch-actions-cell">
                            <button type="button" class="btn btn-outline js-prod-photo" data-id="${p.id}">📷 Photo</button>
                            <button type="button" class="btn btn-outline js-prod-var" data-id="${p.id}">+ Variant</button>
                            <button type="button" class="btn btn-outline js-prod-toggle" data-id="${p.id}" data-status="${esc(p.status)}">${p.status === 'ACTIVE' ? 'Draft' : 'Activate'}</button>
                            <button type="button" class="btn btn-outline btn-danger-brand js-prod-del" data-id="${p.id}" data-name="${esc(p.name)}">Delete</button>
                        </div>
                    </td>
                </tr>
            `).join('');

            tbody.querySelectorAll('.js-prod-photo').forEach((btn) => {
                btn.addEventListener('click', () => {
                    const input = document.createElement('input');
                    input.type = 'file';
                    input.accept = '.jpg,.jpeg,.png,.webp';
                    input.onchange = async () => {
                        if (!input.files || !input.files[0]) return;
                        const fd = new FormData();
                        fd.append('image', input.files[0]);
                        fd.append('is_main', 'true');
                        try {
                            await api(`/api/v1/admin/products/${btn.dataset.id}/images`, { method: 'POST', body: fd });
                            showBanner(stBanner, 'Product photo uploaded.');
                            await loadCatalog();
                        } catch (ex) { showBanner(stBanner, ex.message, true); }
                    };
                    input.click();
                });
            });

            tbody.querySelectorAll('.js-prod-var').forEach((btn) => {
                btn.addEventListener('click', async () => {
                    const size = prompt('Variant Size (e.g. M, L, Free Size):', 'M');
                    if (size === null) return;
                    const color = prompt('Variant Color (e.g. Red, Gold):', 'Red');
                    if (color === null) return;
                    const stockRaw = prompt('Initial stock (MDY branch):', '5');
                    if (stockRaw === null) return;
                    try {
                        await api(`/api/v1/admin/products/${btn.dataset.id}/variants`, {
                            method: 'POST',
                            body: JSON.stringify({ size, color, initial_stock: Number(stockRaw || 0) }),
                        });
                        showBanner(stBanner, `Added variant ${size}/${color}.`);
                        await loadCatalog();
                    } catch (ex) { showBanner(stBanner, ex.message, true); }
                });
            });

            tbody.querySelectorAll('.js-prod-toggle').forEach((btn) => {
                btn.addEventListener('click', async () => {
                    const nextStatus = btn.dataset.status === 'ACTIVE' ? 'DRAFT' : 'ACTIVE';
                    try {
                        await api(`/api/v1/admin/products/${btn.dataset.id}`, {
                            method: 'PATCH',
                            body: JSON.stringify({ status: nextStatus }),
                        });
                        showBanner(stBanner, `Product status set to ${nextStatus}.`);
                        await loadCatalog();
                    } catch (ex) { showBanner(stBanner, ex.message, true); }
                });
            });

            tbody.querySelectorAll('.js-prod-del').forEach((btn) => {
                btn.addEventListener('click', async () => {
                    if (!confirm(`Delete "${btn.dataset.name}"? (Items with past orders will be archived cleanly.)`)) return;
                    try {
                        const res = await api(`/api/v1/admin/products/${btn.dataset.id}`, { method: 'DELETE' });
                        showBanner(stBanner, res.message || 'Product deleted.');
                        await loadCatalog();
                    } catch (ex) { showBanner(stBanner, ex.message, true); }
                });
            });
        }

        // --- Multi-Branch Management ---
        function populateBranchSelect(selectEl, list, preferredValue) {
            if (!selectEl || !list.length) return '';
            const current = preferredValue || selectEl.value;
            selectEl.innerHTML = list.map((b) => `<option value="${esc(b.code)}">${esc(b.code)} — ${esc(b.name)}</option>`).join('');
            const match = list.some((b) => b.code === current);
            selectEl.value = match ? current : list[0].code;
            return selectEl.value;
        }

        function populateBranchEditForm(branchCode) {
            const b = cachedBranches.find((item) => item.code === branchCode);
            if (!b) return;
            document.getElementById('edit-branch-code').value = b.code;
            document.getElementById('edit-branch-status').value = b.operational_status || 'ACTIVE';
            document.getElementById('edit-branch-contact').value = b.contact_number || '';
            document.getElementById('edit-branch-hours').value = b.opening_hours || '';
            document.getElementById('edit-branch-priority').value = b.fulfillment_priority || 1;
            document.getElementById('edit-branch-manager').value = b.manager ? b.manager.id : '';
            const hint = document.getElementById('edit-branch-manager-hint');
            if (hint) {
                hint.textContent = b.manager ? `(Current: ${b.manager.username})` : '(Unassigned)';
            }
            document.getElementById('edit-branch-del-notes').value = b.delivery_notes || '';
            document.getElementById('edit-branch-del-enabled').checked = Boolean(b.delivery_enabled);
            document.getElementById('edit-branch-default').checked = Boolean(b.is_default_fulfillment);
        }

        async function loadBranchCards() {
            const box = document.getElementById('mgr-branch-cards');
            if (!box) return;
            try {
                const res = await api('/api/v1/admin/branches');
                const baseList = res.data.branches || [];
                const detailed = await Promise.all(
                    baseList.map(async (b) => {
                        try {
                            const d = await api(`/api/v1/admin/branches/${encodeURIComponent(b.code)}`);
                            return { ...d.data.branch, performance: d.data.performance || {} };
                        } catch (_) {
                            return { ...b, performance: {} };
                        }
                    })
                );
                cachedBranches = detailed;

                if (!detailed.length) {
                    box.innerHTML = '<p class="muted-text">No authorized branches assigned to your account.</p>';
                    return;
                }

                box.innerHTML = detailed.map((b) => {
                    const p = b.performance || {};
                    const contactHtml = b.contact_number ? esc(b.contact_number) : '<span class="branch-meta-muted">Not configured</span>';
                    const hoursHtml = b.opening_hours ? esc(b.opening_hours) : '<span class="branch-meta-muted">Not configured</span>';
                    return `
                        <article class="branch-card">
                            <div class="branch-card-header">
                                <div>
                                    <div class="branch-badges-row">
                                        <span class="branch-code-badge">${esc(b.code)}</span>
                                        <span class="branch-priority-badge">Priority #${esc(b.fulfillment_priority)}</span>
                                        ${b.is_default_fulfillment ? '<span class="branch-default-badge">Default Fulfillment</span>' : ''}
                                    </div>
                                    <h3 class="branch-card-title">${esc(b.name)}</h3>
                                </div>
                                <span class="branch-status-badge ${branchStatusClass(b.operational_status)}">${esc(b.operational_status)}</span>
                            </div>

                            <div class="branch-meta-list">
                                <div><strong>Address:</strong> ${esc(b.address)}</div>
                                <div><strong>Contact:</strong> ${contactHtml}</div>
                                <div><strong>Hours:</strong> ${hoursHtml}</div>
                                <div><strong>Delivery:</strong> ${b.delivery_enabled ? 'Enabled' : 'Disabled'}${b.delivery_notes ? ` — ${esc(b.delivery_notes)}` : ''}</div>
                                <div><strong>Manager:</strong> ${b.manager ? `${esc(b.manager.username)} (ID ${b.manager.id})` : '<span class="branch-meta-muted">Unassigned</span>'}</div>
                            </div>

                            <div class="branch-perf-grid">
                                <div class="branch-perf-stat"><span>Total Orders</span><strong>${p.total_orders ?? 0}</strong></div>
                                <div class="branch-perf-stat"><span>Paid Orders</span><strong>${p.paid_orders ?? 0}</strong></div>
                                <div class="branch-perf-stat"><span>Revenue</span><strong>${fmt(p.revenue || 0)} MMK</strong></div>
                                <div class="branch-perf-stat"><span>Avail. Units</span><strong>${p.total_available_units ?? 0}</strong></div>
                                <div class="branch-perf-stat"><span>Damaged</span><strong>${p.total_damaged_units ?? 0}</strong></div>
                            </div>

                            <div class="branch-card-actions">
                                <button type="button" class="btn btn-outline js-edit-branch" data-code="${esc(b.code)}">Edit Branch</button>
                                <button type="button" class="btn btn-primary js-view-branch-inv" data-code="${esc(b.code)}">View Inventory</button>
                            </div>
                        </article>
                    `;
                }).join('');

                box.querySelectorAll('.js-edit-branch').forEach((btn) => {
                    btn.addEventListener('click', () => {
                        populateBranchEditForm(btn.dataset.code);
                        document.getElementById('mgr-branch-edit-card')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                    });
                });

                box.querySelectorAll('.js-view-branch-inv').forEach((btn) => {
                    btn.addEventListener('click', async () => {
                        const sel = document.getElementById('bi-branch-select');
                        if (sel) sel.value = btn.dataset.code;
                        await loadBranchInventory();
                        document.getElementById('mgr-branch-inv-card')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                    });
                });

                const editCode = populateBranchEditFormCode();
                if (editCode) populateBranchEditForm(editCode);

                populateBranchSelect(document.getElementById('bi-branch-select'), detailed);
                const fromSel = document.getElementById('trf-from-branch');
                const toSel = document.getElementById('trf-to-branch');
                const fromVal = populateBranchSelect(fromSel, detailed);
                const allTargets = getBranchOptionsList();
                const otherTarget = allTargets.find((t) => t.code !== fromVal);
                populateBranchSelect(toSel, allTargets, toSel?.value && toSel.value !== fromVal ? toSel.value : otherTarget?.code);
            } catch (ex) {
                box.innerHTML = `<div class="form-error-banner">${esc(ex.message)}</div>`;
            }
        }

        function populateBranchEditFormCode() {
            const sel = document.getElementById('edit-branch-code');
            return populateBranchSelect(sel, cachedBranches);
        }

        async function loadBranchInventory() {
            const tbody = document.getElementById('mgr-branch-inv-tbody');
            const sel = document.getElementById('bi-branch-select');
            const statusBanner = document.getElementById('mgr-branch-inv-status');
            if (!tbody || !sel) return;
            const branchCode = sel.value;
            if (!branchCode) return;

            try {
                const params = new URLSearchParams({ per_page: '100' });
                if (biLowStockOnly) params.set('low_stock', 'true');
                const res = await api(`/api/v1/admin/branches/${encodeURIComponent(branchCode)}/inventory?${params.toString()}`);
                const items = res.data.inventory || [];
                if (!items.length) {
                    tbody.innerHTML = `<tr><td colspan="7">No ${biLowStockOnly ? 'low stock ' : ''}inventory records found for ${esc(branchCode)}.</td></tr>`;
                    return;
                }
                tbody.innerHTML = items.map((v) => `
                    <tr>
                        <th>${esc(v.sku)}</th>
                        <td>
                            <strong>${esc(v.product_name)}</strong>
                            <br><small>${esc(v.size)} / ${esc(v.color)}</small>
                            ${v.is_low_stock ? '<span class="low-stock-tag">Low Stock</span>' : ''}
                        </td>
                        <td>${v.available_qty}</td>
                        <td>${v.reserved_qty}</td>
                        <td>${v.sold_qty}</td>
                        <td>${v.damaged_qty}</td>
                        <td>
                            <div class="branch-actions-cell">
                                <button type="button" class="btn btn-outline js-bi-set" data-variant-id="${v.variant_id}" data-sku="${esc(v.sku)}" data-qty="${v.available_qty}">Set Stock</button>
                                <button type="button" class="btn btn-outline btn-danger-brand js-bi-dmg" data-variant-id="${v.variant_id}" data-sku="${esc(v.sku)}" data-qty="${v.available_qty}">Mark Damaged</button>
                            </div>
                        </td>
                    </tr>
                `).join('');

                tbody.querySelectorAll('.js-bi-set').forEach((btn) => {
                    btn.addEventListener('click', async () => {
                        const raw = prompt(`Set available stock for ${btn.dataset.sku} in ${branchCode} (current: ${btn.dataset.qty}):`, btn.dataset.qty);
                        if (raw === null) return;
                        const qty = Number(raw.trim());
                        if (!Number.isInteger(qty) || qty < 0) {
                            alert('Please enter a valid non-negative whole number.');
                            return;
                        }
                        try {
                            await api(`/api/v1/admin/branches/${encodeURIComponent(branchCode)}/inventory/${btn.dataset.variantId}/adjust`, {
                                method: 'POST',
                                body: JSON.stringify({ set_available_qty: qty, notes: 'Adjusted in Manager Dashboard' }),
                            });
                            showBanner(statusBanner, `Updated ${btn.dataset.sku} in ${branchCode} to ${qty} available.`);
                            await Promise.all([loadBranchInventory(), loadBranchCards(), loadTransferVariants(), loadKPIs()]);
                        } catch (ex) {
                            showBanner(statusBanner, ex.message, true);
                        }
                    });
                });

                tbody.querySelectorAll('.js-bi-dmg').forEach((btn) => {
                    btn.addEventListener('click', async () => {
                        const raw = prompt(`Quantity to mark damaged for ${btn.dataset.sku} in ${branchCode} (available: ${btn.dataset.qty}):`, '1');
                        if (raw === null) return;
                        const dmg = Number(raw.trim());
                        if (!Number.isInteger(dmg) || dmg <= 0) {
                            alert('Please enter a valid positive whole number.');
                            return;
                        }
                        const notes = prompt('Damage reason / notes (optional):', '') || 'Marked damaged in Manager Dashboard';
                        try {
                            await api(`/api/v1/admin/branches/${encodeURIComponent(branchCode)}/inventory/${btn.dataset.variantId}/adjust`, {
                                method: 'POST',
                                body: JSON.stringify({ damaged_delta: dmg, notes }),
                            });
                            showBanner(statusBanner, `Marked ${dmg} unit(s) of ${btn.dataset.sku} as damaged in ${branchCode}.`);
                            await Promise.all([loadBranchInventory(), loadBranchCards(), loadTransferVariants(), loadKPIs()]);
                        } catch (ex) {
                            showBanner(statusBanner, ex.message, true);
                        }
                    });
                });
            } catch (ex) {
                tbody.innerHTML = `<tr><td colspan="7">${esc(ex.message)}</td></tr>`;
            }
        }

        async function loadTransferVariants() {
            const fromCode = document.getElementById('trf-from-branch')?.value;
            const variantSel = document.getElementById('trf-variant-id');
            if (!fromCode || !variantSel) return;
            try {
                const res = await api(`/api/v1/admin/branches/${encodeURIComponent(fromCode)}/inventory?per_page=100`);
                const items = res.data.inventory || [];
                if (!items.length) {
                    variantSel.innerHTML = '<option value="">No variants available in source branch</option>';
                    return;
                }
                variantSel.innerHTML = items.map((v) => `
                    <option value="${v.variant_id}">${esc(v.sku)} — ${esc(v.product_name)} (${esc(v.size)}/${esc(v.color)}) [Avail: ${v.available_qty}]</option>
                `).join('');
            } catch (_) {
                variantSel.innerHTML = '<option value="">Unable to load source branch variants</option>';
            }
        }

        async function loadTransferHistory() {
            const tbody = document.getElementById('mgr-transfer-history-tbody');
            if (!tbody) return;
            try {
                const res = await api('/api/v1/admin/branches/transfers?per_page=50');
                const list = res.data.transfers || [];
                if (!list.length) {
                    tbody.innerHTML = '<tr><td colspan="7">No inter-branch stock transfers recorded yet.</td></tr>';
                    return;
                }
                tbody.innerHTML = list.map((t) => `
                    <tr>
                        <th>${esc(t.transfer_number)}</th>
                        <td><span class="branch-code-badge">${esc(t.from_branch)}</span> &rarr; <span class="branch-code-badge">${esc(t.to_branch)}</span></td>
                        <td><strong>${esc(t.product_name)}</strong><br><small>${esc(t.variant_sku)}</small></td>
                        <td>${t.quantity}</td>
                        <td><span class="status-pill">${esc(t.status)}</span></td>
                        <td>${esc(t.notes || '—')}</td>
                        <td>${esc(t.created_by || 'System')}<br><small>${new Date(t.created_at).toLocaleString()}</small></td>
                    </tr>
                `).join('');
            } catch (ex) {
                tbody.innerHTML = `<tr><td colspan="7">${esc(ex.message)}</td></tr>`;
            }
        }

        async function loadBranches() {
            await loadBranchCards();
            await Promise.all([loadBranchInventory(), loadTransferVariants(), loadTransferHistory()]);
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
            document.getElementById('set-viber-num').value = s.store_viber_number || '';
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
                    ${l.error_message ? `<div class="text-brand-error" style="font-size:0.85rem;">${esc(l.error_message)}</div>` : ''}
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
                if (btn.dataset.section === 'receipts') await loadReceipts();
                if (btn.dataset.section === 'deliveries') await loadDeliveries();
                if (btn.dataset.section === 'catalog') await loadCatalog();
                if (btn.dataset.section === 'branches') await loadBranches();
                if (btn.dataset.section === 'inventory') await loadInventory(false);
                if (btn.dataset.section === 'returns') await loadReturns();
                if (btn.dataset.section === 'settings') await loadSettings();
                if (btn.dataset.section === 'logs') await loadLogs();
            });
        });

        // Receipts filter tabs
        document.querySelectorAll('#mgr-receipt-tabs .order-filter-pill').forEach((pill) => {
            pill.addEventListener('click', () => {
                document.querySelectorAll('#mgr-receipt-tabs .order-filter-pill').forEach((p) => p.classList.remove('active'));
                pill.classList.add('active');
                activeReceiptStatus = pill.dataset.payStatus || '';
                loadReceipts();
            });
        });
        document.getElementById('mgr-refresh-receipts-btn')?.addEventListener('click', loadReceipts);
        document.getElementById('mgr-refresh-deliveries-btn')?.addEventListener('click', loadDeliveries);
        document.getElementById('mgr-refresh-catalog-btn')?.addEventListener('click', loadCatalog);

        document.getElementById('mgr-create-product-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const st = document.getElementById('mgr-create-product-status');
            const form = e.target;
            const imgInput = document.getElementById('new-prod-image');
            const payload = {
                name: document.getElementById('new-prod-name').value.trim(),
                name_my: document.getElementById('new-prod-name-my').value.trim(),
                category_id: Number(document.getElementById('new-prod-cat').value),
                price: Number(document.getElementById('new-prod-price').value),
                mrp: document.getElementById('new-prod-mrp').value ? Number(document.getElementById('new-prod-mrp').value) : null,
                default_size: document.getElementById('new-prod-size').value.trim() || 'Free Size',
                default_color: document.getElementById('new-prod-color').value.trim() || 'Standard',
                initial_stock: Number(document.getElementById('new-prod-stock').value || 0),
                status: document.getElementById('new-prod-status').value,
                description: document.getElementById('new-prod-desc').value.trim(),
                description_my: document.getElementById('new-prod-desc-my').value.trim(),
            };
            try {
                const res = await api('/api/v1/admin/products', { method: 'POST', body: JSON.stringify(payload) });
                const prodId = res.data.product.id;
                if (imgInput?.files?.[0]) {
                    const fd = new FormData();
                    fd.append('image', imgInput.files[0]);
                    fd.append('is_main', 'true');
                    await api(`/api/v1/admin/products/${prodId}/images`, { method: 'POST', body: fd });
                }
                showBanner(st, `Item "${res.data.product.name}" uploaded and published!`);
                form.reset();
                await loadCatalog();
            } catch (ex) {
                showBanner(st, ex.message, true);
            }
        });

        // Order filter tabs & branch filter
        document.querySelectorAll('#mgr-order-tabs .order-filter-pill').forEach((pill) => {
            pill.addEventListener('click', () => {
                document.querySelectorAll('#mgr-order-tabs .order-filter-pill').forEach((p) => p.classList.remove('active'));
                pill.classList.add('active');
                activeOrderTab = pill.dataset.tab;
                loadOrders();
            });
        });

        document.getElementById('mgr-order-branch-filter')?.addEventListener('change', loadOrders);
        document.getElementById('mgr-order-search-btn')?.addEventListener('click', loadOrders);
        document.getElementById('mgr-order-search')?.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                loadOrders();
            }
        });

        // Branch management controls
        document.getElementById('mgr-refresh-branches-btn')?.addEventListener('click', loadBranches);
        document.getElementById('edit-branch-code')?.addEventListener('change', (e) => {
            populateBranchEditForm(e.target.value);
        });

        document.getElementById('mgr-branch-edit-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const st = document.getElementById('mgr-branch-edit-status');
            const code = document.getElementById('edit-branch-code').value;
            const mgrRaw = document.getElementById('edit-branch-manager').value.trim();
            const payload = {
                operational_status: document.getElementById('edit-branch-status').value,
                contact_number: document.getElementById('edit-branch-contact').value.trim(),
                opening_hours: document.getElementById('edit-branch-hours').value.trim(),
                fulfillment_priority: Math.max(1, Number(document.getElementById('edit-branch-priority').value || 1)),
                delivery_notes: document.getElementById('edit-branch-del-notes').value.trim(),
                delivery_enabled: document.getElementById('edit-branch-del-enabled').checked,
                is_default_fulfillment: document.getElementById('edit-branch-default').checked,
                manager_id: mgrRaw === '' ? null : Number(mgrRaw),
            };
            try {
                await api(`/api/v1/admin/branches/${encodeURIComponent(code)}`, {
                    method: 'PATCH',
                    body: JSON.stringify(payload),
                });
                showBanner(st, `Branch ${code} configuration saved.`);
                await loadBranchCards();
            } catch (ex) {
                showBanner(st, ex.message, true);
            }
        });

        document.getElementById('bi-branch-select')?.addEventListener('change', () => {
            loadBranchInventory();
        });

        document.getElementById('bi-low-stock-btn')?.addEventListener('click', (e) => {
            biLowStockOnly = !biLowStockOnly;
            e.currentTarget.textContent = biLowStockOnly ? 'Show All Branch Stock' : 'Show Low Stock Only';
            loadBranchInventory();
        });

        document.getElementById('trf-from-branch')?.addEventListener('change', (e) => {
            const fromCode = e.target.value;
            const toSel = document.getElementById('trf-to-branch');
            if (toSel && toSel.value === fromCode) {
                const other = Array.from(toSel.options).find((opt) => opt.value !== fromCode);
                if (other) toSel.value = other.value;
            }
            loadTransferVariants();
        });

        document.getElementById('mgr-transfer-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const st = document.getElementById('mgr-transfer-status');
            const fromCode = document.getElementById('trf-from-branch').value;
            const toCode = document.getElementById('trf-to-branch').value;
            const variantId = document.getElementById('trf-variant-id').value;
            const quantity = Number(document.getElementById('trf-quantity').value);
            const notes = document.getElementById('trf-notes').value.trim();

            if (fromCode === toCode) {
                showBanner(st, 'Source and destination branches must be different.', true);
                return;
            }
            if (!variantId) {
                showBanner(st, 'Select a product variant to transfer.', true);
                return;
            }
            try {
                const res = await api('/api/v1/admin/branches/transfers', {
                    method: 'POST',
                    body: JSON.stringify({
                        from_branch_code: fromCode,
                        to_branch_code: toCode,
                        variant_id: Number(variantId),
                        quantity,
                        notes,
                    }),
                });
                showBanner(st, `Transfer ${res.data.transfer_number} completed (${fromCode} -> ${toCode}).`);
                document.getElementById('trf-quantity').value = '1';
                document.getElementById('trf-notes').value = '';
                await Promise.all([loadBranchCards(), loadBranchInventory(), loadTransferVariants(), loadTransferHistory()]);
            } catch (ex) {
                showBanner(st, ex.message, true);
            }
        });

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
                showBanner(st, 'Store settings saved!');
            } catch (ex) {
                showBanner(st, ex.message, true);
            }
        });

        // Preload branch list silently so order modal & filters reflect authorized branches when available
        api('/api/v1/admin/branches')
            .then((res) => {
                if (Array.isArray(res.data?.branches)) cachedBranches = res.data.branches;
            })
            .catch(() => {});

        refreshAll().then(() => {
            const initOrder = document.body.dataset.initialOrder;
            if (initOrder) openOrderModal(initOrder).catch(() => {});
        });
    });
})();
