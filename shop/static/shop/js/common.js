/* ==========================================================================
   555 Store — shared storefront helpers (window.Store)
   API client, escaping, Kyat formatting, bilingual labels, toasts, dialogs.
   ========================================================================== */
(function () {
    'use strict';

    function getCookie(name) {
        const m = document.cookie.match(new RegExp('(^|; )' + name + '=([^;]+)'));
        return m ? decodeURIComponent(m[2]) : '';
    }

    function esc(value) {
        return String(value ?? '')
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    /** 26000 -> "26,000" */
    function num(value) {
        return Math.round(Number(value) || 0).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    }

    /** 26000 -> "26,000 Ks" */
    function ks(value) {
        return `${num(value)} Ks`;
    }

    /** Bilingual label markup — English first, Burmese beneath. Inputs are escaped. */
    function bi(en, my) {
        if (!my || my === en) return `<span class="bi"><span class="bi-en">${esc(en)}</span></span>`;
        return `<span class="bi"><span class="bi-en" lang="en">${esc(en)}</span><span class="bi-my" lang="my">${esc(my)}</span></span>`;
    }

    /** Plain-text bilingual string for alerts/confirm dialogs. */
    function biText(en, my) {
        return my ? `${en}\n${my}` : en;
    }

    // Vercel rejects request bodies over about 4.5 MB before they reach Django.
    const MAX_UPLOAD_BYTES = 4 * 1024 * 1024;

    async function api(url, options = {}) {
        if (options.body instanceof FormData) {
            const size = [...options.body.values()].reduce((n, v) => n + (v instanceof Blob ? v.size : 0), 0);
            if (size > MAX_UPLOAD_BYTES) {
                throw new Error(biText('Photo is too large. Please use one under 4 MB.', 'ဓာတ်ပုံ ကြီးလွန်းပါသည်။ 4 MB အောက် ပုံကို သုံးပါ။'));
            }
        }
        const headers = { ...(options.headers || {}) };
        if (!(options.body instanceof FormData) && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
        const csrf = getCookie('csrftoken');
        if (csrf) headers['X-CSRFToken'] = csrf;
        let resp;
        try {
            resp = await fetch(url, { credentials: 'same-origin', ...options, headers });
        } catch (_) {
            throw new Error(biText('No internet connection. Please try again.', 'အင်တာနက် မရပါ။ ထပ်မံကြိုးစားပါ။'));
        }
        const json = await resp.json().catch(() => ({}));
        if (!resp.ok || json.success === false) {
            const err = new Error(json?.error?.message || biText(`Something went wrong (${resp.status}).`, 'တစ်ခုခု မှားယွင်းနေပါသည်။'));
            err.status = resp.status;
            err.code = json?.error?.code;
            throw err;
        }
        return json;
    }

    // --- Bilingual status vocabulary (order / payment / delivery) ----------
    const STATUS = {
        PENDING_PAYMENT: ['Awaiting payment', 'ငွေပေးချေရန် စောင့်နေသည်', 'warn'],
        PAYMENT_SUBMITTED: ['Payment sent', 'ငွေလွှဲ ပို့ပြီး', 'info'],
        PAYMENT_VERIFICATION: ['Checking payment', 'ငွေလွှဲ စစ်ဆေးနေသည်', 'info'],
        VERIFYING: ['Checking payment', 'ငွေလွှဲ စစ်ဆေးနေသည်', 'info'],
        CONFIRMED: ['Confirmed', 'အတည်ပြုပြီး', 'ok'],
        PROCESSING: ['Preparing', 'ပြင်ဆင်နေသည်', 'info'],
        PACKED: ['Packed', 'ထုပ်ပိုးပြီး', 'info'],
        SHIPPED: ['On the way', 'ပို့ဆောင်နေသည်', 'info'],
        SHIPMENT_CREATED: ['Delivery booked', 'ပို့ဆောင်မှု စီစဉ်ပြီး', 'info'],
        PENDING_PICKUP: ['Waiting for rider', 'ပို့ဆောင်သူ စောင့်နေသည်', 'info'],
        PICKED_UP: ['Picked up', 'ပစ္စည်း ယူသွားပြီ', 'info'],
        IN_TRANSIT: ['On the way', 'လမ်းတွင် ရှိသည်', 'info'],
        OUT_FOR_DELIVERY: ['Out for delivery', 'ယနေ့ ပို့ဆောင်မည်', 'info'],
        DELIVERED: ['Delivered', 'ပို့ဆောင်ပြီး', 'ok'],
        CANCELLED: ['Cancelled', 'ပယ်ဖျက်ပြီး', 'err'],
        DELIVERY_FAILED: ['Delivery failed', 'ပို့ဆောင်၍ မရပါ', 'err'],
        RETURN_TO_ORIGIN: ['Returning to shop', 'ဆိုင်သို့ ပြန်ပို့နေသည်', 'warn'],
        RETURN_REQUESTED: ['Return requested', 'ပြန်အပ်ရန် တောင်းဆိုထားသည်', 'warn'],
        RETURNED: ['Returned', 'ပြန်အပ်ပြီး', 'warn'],
        REFUND_PENDING: ['Refund pending', 'ငွေပြန်အမ်းရန် စောင့်နေသည်', 'warn'],
        PARTIALLY_REFUNDED: ['Partly refunded', 'ငွေ တစ်စိတ်တစ်ပိုင်း ပြန်အမ်းပြီး', 'ok'],
        REFUNDED: ['Refunded', 'ငွေပြန်အမ်းပြီး', 'ok'],
        UNPAID: ['Not paid yet', 'မပေးချေရသေး', 'warn'],
        PAID: ['Paid', 'ပေးချေပြီး', 'ok'],
        REJECTED: ['Payment not accepted', 'ငွေလွှဲ လက်မခံပါ', 'err'],
    };
    const PAYMENT_METHOD = {
        KBZPAY: ['KBZPay', 'KBZPay'],
        COD: ['Cash on delivery', 'အိမ်ရောက်ငွေချေ'],
        BANK_TRANSFER: ['Bank transfer', 'ဘဏ်ငွေလွှဲ'],
    };

    function statusBadge(code) {
        const [en, my, tone] = STATUS[code] || [String(code || '').replace(/_/g, ' ').toLowerCase(), '', ''];
        return `<span class="status${tone ? ' status--' + tone : ''}"><span>${esc(en)}</span>${my ? `<span lang="my">${esc(my)}</span>` : ''}</span>`;
    }
    function statusText(code) {
        const s = STATUS[code];
        return s ? `${s[0]} · ${s[1]}` : String(code || '');
    }
    function paymentMethod(code) {
        const m = PAYMENT_METHOD[code];
        return m ? bi(m[0], m[1] === m[0] ? '' : m[1]) : esc(code);
    }

    /** Myanmar-friendly date, e.g. "2 Dec 2026, 3:40 PM" in Yangon time. */
    function dateTime(iso) {
        if (!iso) return '';
        try {
            return new Date(iso).toLocaleString('en-GB', {
                timeZone: 'Asia/Yangon', day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true,
            });
        } catch (_) {
            return iso;
        }
    }

    // --- Toasts -------------------------------------------------------------
    function toast(en, my, tone) {
        const region = document.getElementById('toast-region');
        if (!region) return;
        const el = document.createElement('div');
        el.className = `toast${tone ? ' toast--' + tone : ''}`;
        el.innerHTML = `<span>${esc(en)}</span>${my ? `<span lang="my">${esc(my)}</span>` : ''}`;
        region.appendChild(el);
        setTimeout(() => el.remove(), 3600);
    }
    function toastError(err) {
        const [en, ...rest] = String(err?.message || err || 'Error').split(/\n| · /);
        toast(en, rest.join(' '), 'error');
    }

    // --- Clipboard ----------------------------------------------------------
    async function copyText(text) {
        try {
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(text);
                return true;
            }
        } catch (_) { /* fall back below */ }
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.cssText = 'position:fixed;left:-9999px;top:0';
        document.body.appendChild(ta);
        ta.select();
        let ok = false;
        try { ok = document.execCommand('copy'); } catch (_) { ok = false; }
        ta.remove();
        return ok;
    }

    // --- Dialogs: close buttons + click-outside for every <dialog class="sheet"> ---
    function wireDialogs() {
        document.querySelectorAll('dialog.sheet').forEach((dlg) => {
            dlg.querySelectorAll('.js-close-dialog').forEach((b) => b.addEventListener('click', () => dlg.close()));
            dlg.addEventListener('click', (e) => {
                if (e.target === dlg) dlg.close();
            });
            dlg.addEventListener('close', () => document.body.style.removeProperty('overflow'));
        });
    }
    function openDialog(dlg) {
        if (!dlg) return;
        if (typeof dlg.showModal === 'function') dlg.showModal();
        else dlg.setAttribute('open', '');
        document.body.style.overflow = 'hidden';
    }

    // Generic [data-copy-target] buttons
    document.addEventListener('click', async (e) => {
        const btn = e.target.closest('.js-copy');
        if (!btn) return;
        const target = document.getElementById(btn.dataset.copyTarget);
        if (target && await copyText(target.textContent.trim())) toast('Copied', 'ကူးယူပြီးပါပြီ', 'ok');
    });

    document.addEventListener('DOMContentLoaded', wireDialogs);

    // Header: solid once the page scrolls; the home hero slides under it on desktop.
    const header = document.querySelector('.site-header');
    if (header) {
        const syncHeader = () => header.classList.toggle('is-scrolled', window.scrollY > 24);
        const syncHeight = () => document.documentElement.style.setProperty('--hdr-h', `${header.offsetHeight}px`);
        window.addEventListener('scroll', syncHeader, { passive: true });
        window.addEventListener('resize', syncHeight);
        syncHeader();
        syncHeight();
    }

    window.Store = {
        api, esc, num, ks, bi, biText, statusBadge, statusText, paymentMethod, dateTime,
        toast, toastError, copyText, openDialog, STATUS,
    };
})();
