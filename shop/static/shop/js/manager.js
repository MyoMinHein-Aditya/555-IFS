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

            body.innerHTML = `
                <h1 id="mgr-od-title" class="checkout-heading">Order #${esc(o.order_number)}</h1>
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
                        <h3>Delivery (${esc(ship.provider)})</h3>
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
                if (btn.dataset.section === 'branches') await loadBranches();
                if (btn.dataset.section === 'inventory') await loadInventory(false);
                if (btn.dataset.section === 'returns') await loadReturns();
                if (btn.dataset.section === 'settings') await loadSettings();
                if (btn.dataset.section === 'logs') await loadLogs();
            });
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
