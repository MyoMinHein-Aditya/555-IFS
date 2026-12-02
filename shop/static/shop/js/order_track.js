/* ==========================================================================
   555 Store — order tracking, progress, KBZPay proof re-submission
   ========================================================================== */
(function () {
    'use strict';
    const { api, esc, ks, bi, statusBadge, paymentMethod, dateTime } = window.Store;
    const $ = (id) => document.getElementById(id);

    const STEPS = [
        ['Ordered', 'မှာယူပြီး'],
        ['Confirmed', 'အတည်ပြုပြီး'],
        ['On the way', 'ပို့ဆောင်နေသည်'],
        ['Delivered', 'ရောက်ရှိပြီး'],
    ];
    const STEP_OF = {
        PENDING_PAYMENT: 0, PAYMENT_SUBMITTED: 0, PAYMENT_VERIFICATION: 0,
        CONFIRMED: 1, PROCESSING: 1, PACKED: 1,
        SHIPPED: 2, OUT_FOR_DELIVERY: 2,
        DELIVERED: 3,
    };

    function progress(status) {
        const current = STEP_OF[status];
        if (current === undefined) return '';
        return `<ol class="progress" aria-label="Order progress">${STEPS.map(([en, my], i) => `
            <li class="progress-step${i <= current ? ' is-done' : ''}${i === current ? ' is-current' : ''}">
                <span class="progress-dot">${i <= current ? '✓' : ''}</span>${bi(en, my)}
            </li>`).join('')}</ol>`;
    }

    function rememberedPhone(orderNumber) {
        try {
            const last = JSON.parse(sessionStorage.getItem('555_last_order') || 'null');
            return last && last.order === orderNumber ? last.phone : '';
        } catch (_) { return ''; }
    }

    function paymentSection(o, cfg) {
        const needsPayment = o.payment_method === 'KBZPAY' && ['UNPAID', 'REJECTED'].includes(o.payment_status) && o.order_status !== 'CANCELLED';
        if (!needsPayment) return '';
        return `
            <section class="card pay-box">
                <h2 class="pay-title">${bi('Pay with KBZPay', 'KBZPay ဖြင့် ငွေပေးချေရန်')}</h2>
                ${o.payment?.rejection_reason ? `<p class="notice notice--error">${bi('Your last payment proof was not accepted:', 'ယခင် ငွေလွှဲ အထောက်အထားကို လက်မခံပါ -')} ${esc(o.payment.rejection_reason)}</p>` : ''}
                <div class="pay-grid">
                    <div class="pay-qr">${cfg.kbzpay_qr_image_url ? `<img src="${esc(cfg.kbzpay_qr_image_url)}" alt="KBZPay QR">` : ''}</div>
                    <dl class="pay-details">
                        <div><dt>${bi('Account name', 'အကောင့်အမည်')}</dt><dd>${esc(cfg.kbzpay_account_name || '—')}</dd></div>
                        <div><dt>${bi('KBZPay number', 'KBZPay နံပါတ်')}</dt><dd><span id="trk-kbz-num">${esc(cfg.kbzpay_account_number || '—')}</span> <button type="button" class="link-btn js-copy" data-copy-target="trk-kbz-num">Copy · ကူးမည်</button></dd></div>
                        <div><dt>${bi('Amount to pay', 'ပေးချေရမည့် ငွေ')}</dt><dd class="pay-amount">${ks(o.grand_total)}</dd></div>
                    </dl>
                </div>
                ${cfg.kbzpay_instructions ? `<p class="hint">${esc(cfg.kbzpay_instructions)}</p>` : ''}
                <form id="trk-kbzpay-form" class="form">
                    <div class="field">
                        <label for="trk-ref" class="label">${bi('Transaction ID', 'ငွေလွှဲ ID')} <span class="req">*</span></label>
                        <input id="trk-ref" name="customer_reference" type="text" inputmode="numeric" class="input" required>
                    </div>
                    <div class="field">
                        <label for="trk-amt" class="label">${bi('Amount you sent (Ks)', 'လွှဲခဲ့သော ငွေ (ကျပ်)')}</label>
                        <input id="trk-amt" name="submitted_amount" type="text" inputmode="numeric" class="input" value="${Math.round(Number(o.grand_total))}">
                    </div>
                    <div class="field">
                        <label for="trk-proof" class="label">${bi('Receipt screenshot', 'ပြေစာ Screenshot')}</label>
                        <input id="trk-proof" name="proof_image" type="file" accept="image/jpeg,image/png,image/webp" class="input input--file">
                    </div>
                    <div id="trk-pay-status" class="notice" hidden></div>
                    <button type="submit" class="btn btn--primary btn--block">${bi('Send payment proof', 'ငွေလွှဲ အထောက်အထား ပို့မည်')}</button>
                </form>
            </section>`;
    }

    function render(o, cfg, phone) {
        const card = $('trk-result-card');
        const addr = o.shipping_address || {};
        card.hidden = false;
        card.innerHTML = `
            <section class="card">
                <div class="list-item-top">
                    <div>
                        <p class="muted">${bi('Order', 'အော်ဒါ')}</p>
                        <h2 class="page-title" style="font-size:22px">#${esc(o.order_number)}</h2>
                    </div>
                    ${statusBadge(o.order_status)}
                </div>
                ${progress(o.order_status)}
                <dl class="kv" style="margin-top:12px">
                    <dt>${bi('Payment', 'ငွေပေးချေမှု')}</dt><dd>${paymentMethod(o.payment_method)} ${statusBadge(o.payment_status)}</dd>
                    <dt>${bi('Total', 'စုစုပေါင်း')}</dt><dd><strong class="price">${ks(o.grand_total)}</strong></dd>
                    <dt>${bi('Deliver to', 'ပို့ရမည့်နေရာ')}</dt><dd>${esc(o.customer_name)}<br>${esc([addr.address_line1, addr.township, addr.city].filter(Boolean).join(', '))}</dd>
                    ${o.invoice_number ? `<dt>${bi('Invoice', 'ပြေစာ')}</dt><dd>${esc(o.invoice_number)}</dd>` : ''}
                </dl>
            </section>

            ${paymentSection(o, cfg)}

            ${o.shipment ? `
            <section class="card">
                <h2 class="card-title">${bi('Delivery', 'ပို့ဆောင်မှု')}</h2>
                <dl class="kv">
                    <dt>${bi('Tracking no.', 'ခြေရာခံ နံပါတ်')}</dt><dd>${esc(o.shipment.tracking_id || '—')}</dd>
                    <dt>${bi('Status', 'အခြေအနေ')}</dt><dd>${statusBadge(o.shipment.status)}</dd>
                </dl>
                ${o.shipment.tracking_url ? `<p style="margin-top:10px"><a class="btn btn--outline btn--sm" href="${esc(o.shipment.tracking_url)}" target="_blank" rel="noopener">${bi('Open courier tracking', 'ပို့ဆောင်ရေး လင့်ခ် ဖွင့်ရန်')}</a></p>` : ''}
                ${(o.shipment.events || []).length ? `<ul class="timeline" style="margin-top:12px">${o.shipment.events.map((ev) => `
                    <li><strong>${esc(window.Store.statusText(ev.status))}</strong> ${esc(ev.description || '')}<time>${esc(dateTime(ev.event_time))}</time></li>`).join('')}</ul>` : ''}
            </section>` : ''}

            <section class="card">
                <h2 class="card-title">${bi('Items', 'ပစ္စည်းများ')}</h2>
                <div class="line-items">
                    ${(o.items || []).map((i) => `
                        <div class="line-item">
                            <span>${esc(i.product_name)} <span class="muted">${esc([i.variant?.size, i.variant?.color].filter(Boolean).join(' · '))} × ${i.quantity}</span></span>
                            <strong>${ks(i.line_total)}</strong>
                        </div>`).join('')}
                </div>
            </section>

            ${(o.status_history || []).length ? `
            <section class="card">
                <h2 class="card-title">${bi('History', 'မှတ်တမ်း')}</h2>
                <ul class="timeline">${o.status_history.map((h) => `
                    <li><strong>${esc(window.Store.statusText(h.to_status))}</strong>${h.note ? ` — ${esc(h.note)}` : ''}<time>${esc(dateTime(h.created_at))}</time></li>`).join('')}</ul>
            </section>` : ''}`;

        $('trk-kbzpay-form')?.addEventListener('submit', async (e) => {
            e.preventDefault();
            const ref = $('trk-ref');
            if (!ref.value.trim()) { ref.setAttribute('aria-invalid', 'true'); ref.focus(); return; }
            const fd = new FormData(e.currentTarget);
            fd.append('customer_phone', phone || o.customer_phone);
            const st = $('trk-pay-status');
            const btn = e.currentTarget.querySelector('button[type="submit"]');
            btn.disabled = true;
            try {
                await api(`/api/v1/payments/${encodeURIComponent(o.order_number)}/submit`, { method: 'POST', body: fd });
                window.Store.toast('Payment proof sent', 'ငွေလွှဲ အထောက်အထား ပို့ပြီးပါပြီ', 'ok');
                await lookup(o.order_number, phone || o.customer_phone);
            } catch (ex) {
                st.className = 'notice notice--error';
                st.textContent = ex.message;
                st.hidden = false;
                btn.disabled = false;
            }
        });
    }

    async function lookup(orderNum, phone, { quiet = false } = {}) {
        const errBox = $('trk-error');
        errBox.hidden = true;
        const clean = String(orderNum || '').replace(/^#/, '').trim();
        if (!clean) return;
        const q = phone ? `?phone=${encodeURIComponent(phone.trim())}` : '';
        try {
            const [ordRes, setRes] = await Promise.all([
                api(`/api/v1/orders/${encodeURIComponent(clean)}${q}`),
                api('/api/v1/settings'),
            ]);
            render(ordRes.data.order, setRes.data.settings, phone);
            $('trk-result-card').scrollIntoView({ behavior: 'smooth', block: 'start' });
        } catch (err) {
            $('trk-result-card').hidden = true;
            if (quiet && err.status === 403) {
                $('trk-phone').focus();
                return;
            }
            errBox.innerHTML = err.status === 403
                ? bi('Please enter the phone number you used for this order.', 'ဤအော်ဒါအတွက် အသုံးပြုခဲ့သော ဖုန်းနံပါတ်ကို ထည့်ပါ။')
                : err.status === 404
                    ? bi('We could not find that order number.', 'ဤအော်ဒါ နံပါတ်ကို ရှာမတွေ့ပါ။')
                    : esc(err.message);
            errBox.hidden = false;
        }
    }

    $('track-order-form')?.addEventListener('submit', (e) => {
        e.preventDefault();
        const num = $('trk-order-num');
        if (!num.value.trim()) { num.setAttribute('aria-invalid', 'true'); num.focus(); return; }
        lookup(num.value, $('trk-phone').value);
    });

    const initial = $('trk-order-num')?.value.trim();
    if (initial) {
        const phone = rememberedPhone(initial);
        if (phone) $('trk-phone').value = phone;
        lookup(initial, phone, { quiet: true });
    }
})();
