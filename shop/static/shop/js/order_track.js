/* Order Tracking, KBZPay Proof Upload & Printable Invoice */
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
        const form = document.getElementById('track-order-form');
        const resultCard = document.getElementById('trk-result-card');
        const errBox = document.getElementById('trk-error');

        async function lookupOrder(orderNum, phone) {
            errBox.hidden = true;
            const clean = orderNum.replace(/^#/, '').trim();
            if (!clean) return;
            const q = phone ? `?phone=${encodeURIComponent(phone.trim())}` : '';
            try {
                const [ordRes, setRes] = await Promise.all([
                    api(`/api/v1/orders/${encodeURIComponent(clean)}${q}`),
                    api('/api/v1/settings'),
                ]);
                const o = ordRes.data.order;
                const cfg = setRes.data.settings;
                const needsPayment = o.payment_method === 'KBZPAY' && ['UNPAID', 'REJECTED'].includes(o.payment_status) && o.order_status !== 'CANCELLED';

                resultCard.hidden = false;
                resultCard.innerHTML = `
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
                        <h2>Order #${esc(o.order_number)}</h2>
                        <span class="status-pill">${esc(o.order_status)}</span>
                    </div>
                    <p><strong>Customer:</strong> ${esc(o.customer_name)} (${esc(o.customer_phone)})</p>
                    <p><strong>Payment:</strong> ${esc(o.payment_method)} — <strong>${esc(o.payment_status)}</strong> | <strong>Total:</strong> ${fmt(o.grand_total)} MMK</p>
                    ${o.invoice_number ? `<p><strong>Invoice #:</strong> ${esc(o.invoice_number)}</p>` : ''}

                    <h3 style="margin-top:15px;">Items</h3>
                    <ul style="margin-left:18px;">
                        ${o.items.map((i) => `<li>${esc(i.product_name)} (${esc(i.variant?.size || '')} / ${esc(i.variant?.color || '')}) × ${i.quantity} — ${fmt(i.line_total)} MMK</li>`).join('')}
                    </ul>

                    ${o.shipment ? `
                        <div class="kbzpay-box" style="margin-top:15px;">
                            <h3>Ninja Van Myanmar Tracking</h3>
                            <p><strong>Tracking ID:</strong> ${esc(o.shipment.tracking_id)} (${esc(o.shipment.booking_mode)} mode)</p>
                            <p><strong>Status:</strong> ${esc(o.shipment.status)}</p>
                            ${o.shipment.tracking_url ? `<p><a href="${esc(o.shipment.tracking_url)}" target="_blank" rel="noopener">Open Ninja Van Tracking</a></p>` : ''}
                            <ul style="margin-left:18px;margin-top:8px;">
                                ${(o.shipment.events || []).map((ev) => `<li><strong>${esc(ev.status)}</strong> — ${esc(ev.description)} (${new Date(ev.event_time).toLocaleString()})</li>`).join('')}
                            </ul>
                        </div>
                    ` : ''}

                    ${needsPayment ? `
                        <div class="kbzpay-box" style="margin-top:15px;">
                            <h3>Submit KBZPay Payment Proof</h3>
                            ${cfg.kbzpay_qr_image_url ? `<img src="${esc(cfg.kbzpay_qr_image_url)}" alt="KBZPay QR" class="kbzpay-qr-img">` : ''}
                            <p><strong>KBZPay Account:</strong> ${esc(cfg.kbzpay_account_name)} (${esc(cfg.kbzpay_account_number)})</p>
                            <p>${esc(cfg.kbzpay_instructions)}</p>
                            ${o.payment?.rejection_reason ? `<p style="color:#E74C3C;"><strong>Previous rejection:</strong> ${esc(o.payment.rejection_reason)}</p>` : ''}
                            <form id="trk-kbzpay-form" class="store-form" style="margin-top:10px;">
                                <div class="form-grid-2">
                                    <div class="field-group">
                                        <label for="trk-ref" class="field-label">Transaction Reference *</label>
                                        <input id="trk-ref" name="customer_reference" type="text" class="store-input" required>
                                    </div>
                                    <div class="field-group">
                                        <label for="trk-amt" class="field-label">Transferred Amount (MMK)</label>
                                        <input id="trk-amt" name="submitted_amount" type="text" inputmode="numeric" class="store-input" value="${Math.round(Number(o.grand_total))}">
                                    </div>
                                </div>
                                <div class="field-group">
                                    <label for="trk-proof" class="field-label">Payment Screenshot (Optional)</label>
                                    <input id="trk-proof" name="proof_image" type="file" accept=".jpg,.jpeg,.png,.webp" class="store-input">
                                </div>
                                <div id="trk-pay-status" class="form-status-banner" hidden></div>
                                <button type="submit" class="btn btn-primary">Submit Payment Proof</button>
                            </form>
                        </div>
                    ` : ''}

                    <h3 style="margin-top:15px;">Order Timeline</h3>
                    <ul style="margin-left:18px;">
                        ${(o.status_history || []).map((h) => `<li><strong>${esc(h.to_status)}</strong> — ${esc(h.note || '')} (${new Date(h.created_at).toLocaleString()})</li>`).join('')}
                    </ul>
                `;

                document.getElementById('trk-kbzpay-form')?.addEventListener('submit', async (e) => {
                    e.preventDefault();
                    const fd = new FormData(e.target);
                    fd.append('customer_phone', phone || o.customer_phone);
                    const st = document.getElementById('trk-pay-status');
                    try {
                        await api(`/api/v1/payments/${encodeURIComponent(o.order_number)}/submit`, { method: 'POST', body: fd });
                        await lookupOrder(o.order_number, phone || o.customer_phone);
                    } catch (ex) {
                        st.className = 'form-status-banner error';
                        st.textContent = ex.message;
                        st.hidden = false;
                    }
                });
            } catch (err) {
                resultCard.hidden = true;
                errBox.textContent = err.message;
                errBox.hidden = false;
            }
        }

        form?.addEventListener('submit', (e) => {
            e.preventDefault();
            lookupOrder(document.getElementById('trk-order-num').value, document.getElementById('trk-phone').value);
        });

        const initial = document.getElementById('trk-order-num')?.value;
        if (initial) lookupOrder(initial, '');
    });
})();
