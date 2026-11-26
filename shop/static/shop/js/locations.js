/* ==========================================================
   555 Indian Fashion Store — Store Locations Client
   Refreshes live branches from /api/v1/branches, builds
   address-based Google Maps directions, and syncs EN / မြန်မာ
   translations via localStorage.getItem('555_language').
   ========================================================== */

(function () {
    const LANG_STORAGE_KEY = '555_language';

    const uiTranslations = {
        en: {
            brand_tagline: 'Indian Fashion &amp; Essentials',
            search_placeholder: 'Search sarees, mhendi, accessories...',
            nav_shop: '🛍️ Shop',
            nav_track: '📦 Track Order',
            nav_account: 'Account',
            loc_hero_subtitle: 'Official Boutiques in Myanmar',
            loc_hero_title: 'Visit Our Store Locations',
            loc_hero_desc: 'Experience authentic Indian sarees, organic Mehendi, traditional attire, and puja essentials in person at our official Mandalay and Yangon branches.',
            loc_section_title: 'Our Official Branches',
            loc_section_subtitle: 'Verified store addresses, live operational status, and direct Google Maps navigation.',
            loc_branches_unit: 'Branches',
            branch_type_primary: 'Primary Branch',
            branch_type_secondary: 'Secondary Branch',
            status_active: 'Active',
            status_paused: 'Paused',
            status_closed: 'Closed',
            loc_city_label: 'City',
            loc_address_label: 'Address',
            loc_phone_label: 'Contact Number',
            loc_hours_label: 'Opening Hours',
            loc_directions_btn: 'Get Directions',
            loc_copy_address: '📋 Copy Address',
            loc_copied_address: '✓ Copied',
            loc_empty_title: 'No Store Locations Available',
            loc_empty_desc: 'Branch location details are currently unavailable.',
            footer_about: 'Your premium gateway to exquisite Indian fashion, pure organic mehendi, elegant traditional dress wear, and authentic puja essentials across Myanmar. We bridge quality, tradition, and reliable service.',
            footer_col_collections: 'Our Collections',
            all_collections: 'All Products',
            footer_col_support: 'Delivery &amp; Support',
            footer_phone: 'Phone',
            footer_hours: 'Hours',
            footer_policy_note: '🛵 Downtown delivery &amp; nationwide shipping across Myanmar.<br>💳 Pay securely via KBZPay (manual manager verification) or eligible Cash on Delivery.',
            footer_privacy: 'Privacy Policy',
            footer_terms: 'Terms of Service',
        },
        my: {
            brand_tagline: 'အိန္ဒိယဖက်ရှင်နှင့် လူသုံးကုန်ပစ္စည်းများ',
            search_placeholder: 'ဆာရီ၊ မဟန္ဒီ၊ အသုံးအဆောင်ပစ္စည်းများကို ရှာဖွေပါ...',
            nav_shop: '🛍️ ဆိုင်သို့',
            nav_track: '📦 အော်ဒါစစ်ဆေးရန်',
            nav_account: 'အကောင့်',
            loc_hero_subtitle: 'မြန်မာနိုင်ငံရှိ တရားဝင်ဆိုင်ခွဲများ',
            loc_hero_title: 'ကျွန်ုပ်တို့၏ ဆိုင်ခွဲတည်နေရာများသို့ လာရောက်လေ့လာပါ',
            loc_hero_desc: 'မန္တလေးနှင့် ရန်ကုန်ရှိ 555 Indian Fashion Store ဆိုင်ခွဲများတွင် စစ်မှန်သော အိန္ဒိယဆာရီများ၊ သဘာဝမဟန္ဒီနှင့် ပူဂျာပစ္စည်းများကို ကိုယ်တိုင်လာရောက် ရွေးချယ်ဝယ်ယူနိုင်ပါသည်။',
            loc_section_title: 'တရားဝင် ဆိုင်ခွဲများ',
            loc_section_subtitle: 'တရားဝင် ဆိုင်ခွဲလိပ်စာများ၊ လက်ရှိဆိုင်အခြေအနေနှင့် Google Maps လမ်းညွှန်ချက်များ။',
            loc_branches_unit: 'ဆိုင်ခွဲ',
            branch_type_primary: 'ပင်မဆိုင်ခွဲ',
            branch_type_secondary: 'ဒုတိယဆိုင်ခွဲ',
            status_active: 'ဖွင့်လှစ်ထားသည်',
            status_paused: 'ခေတ္တရပ်နားထားသည်',
            status_closed: 'ပိတ်ထားသည်',
            loc_city_label: 'မြို့',
            loc_address_label: 'လိပ်စာ',
            loc_phone_label: 'ဆက်သွယ်ရန် ဖုန်းနံပါတ်',
            loc_hours_label: 'ဆိုင်ဖွင့်ချိန်',
            loc_directions_btn: 'လမ်းညွှန်ကြည့်ရန်',
            loc_copy_address: '📋 လိပ်စာကူးယူရန်',
            loc_copied_address: '✓ ကူးယူပြီးပါပြီ',
            loc_empty_title: 'ဆိုင်ခွဲအချက်အလက် မရှိသေးပါ',
            loc_empty_desc: 'လက်ရှိတွင် ပြသနိုင်သည့် ဆိုင်ခွဲအချက်အလက် မရှိသေးပါ။',
            footer_about: 'မြန်မာနိုင်ငံတစ်ဝှမ်းသို့ အဆင့်မြင့် အိန္ဒိယဖက်ရှင်များ၊ သဘာဝမဟန္ဒီနှင့် စစ်မှန်သော ပူဂျာပစ္စည်းများကို အရည်အသွေးမီစွာ ဝန်ဆောင်မှုပေးလျက်ရှိပါသည်။',
            footer_col_collections: 'ကျွန်ုပ်တို့၏ စုစည်းမှုများ',
            all_collections: 'ပစ္စည်းအားလုံး',
            footer_col_support: 'ပို့ဆောင်မှုနှင့် အကူအညီ',
            footer_phone: 'ဖုန်း',
            footer_hours: 'ဆိုင်ဖွင့်ချိန်',
            footer_policy_note: '🛵 မြန်မာနိုင်ငံတစ်ဝှမ်း မြို့တွင်းနှင့် နယ်ဝေးပို့ဆောင်မှုများ ရှိပါသည်။<br>💳 KBZPay (မန်နေဂျာ စစ်ဆေးအတည်ပြုမှု) သို့မဟုတ် အိမ်ရောက်ငွေချေစနစ်ဖြင့် ပေးချေနိုင်ပါသည်။',
            footer_privacy: 'ကိုယ်ရေးအချက်အလက် မူဝါဒ',
            footer_terms: 'ဝန်ဆောင်မှု စည်းကမ်းချက်များ',
        },
    };

    function escapeHtml(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function buildDirectionsUrl(address) {
        const cleanAddress = String(address ?? '').trim();
        return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(cleanAddress)}`;
    }

    function getStatusMeta(operationalStatus) {
        const normalized = String(operationalStatus || 'ACTIVE').toUpperCase();
        if (normalized === 'PAUSED') {
            return { code: 'PAUSED', cssClass: 'status-paused', translateKey: 'status_paused', fallback: 'Paused' };
        }
        if (normalized === 'CLOSED') {
            return { code: 'CLOSED', cssClass: 'status-closed', translateKey: 'status_closed', fallback: 'Closed' };
        }
        return { code: 'ACTIVE', cssClass: 'status-active', translateKey: 'status_active', fallback: 'Active' };
    }

    function getTypeMeta(branchType) {
        const normalized = String(branchType || 'SECONDARY').toUpperCase();
        if (normalized === 'PRIMARY') {
            return { code: 'PRIMARY', translateKey: 'branch_type_primary', fallback: 'Primary Branch' };
        }
        return { code: 'SECONDARY', translateKey: 'branch_type_secondary', fallback: 'Secondary Branch' };
    }

    function getSavedLanguage() {
        const stored = localStorage.getItem(LANG_STORAGE_KEY);
        return stored === 'my' ? 'my' : 'en';
    }

    document.addEventListener('DOMContentLoaded', () => {
        const gridEl = document.getElementById('locations-grid');
        const countTextEl = document.getElementById('locations-count-text');
        let currentLang = getSavedLanguage();

        function applyTranslations() {
            const langData = uiTranslations[currentLang] || uiTranslations.en;
            document.documentElement.lang = currentLang === 'my' ? 'my' : 'en';

            document.querySelectorAll('.lang-btn').forEach((btn) => {
                btn.classList.toggle('active', btn.dataset.lang === currentLang);
            });

            document.querySelectorAll('[data-translate]').forEach((el) => {
                const key = el.getAttribute('data-translate');
                if (key && langData[key]) {
                    el.innerHTML = langData[key];
                }
            });

            document.querySelectorAll('[data-translate-placeholder]').forEach((el) => {
                const key = el.getAttribute('data-translate-placeholder');
                if (key && langData[key]) {
                    el.placeholder = langData[key];
                }
            });
        }

        document.querySelectorAll('.lang-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
                currentLang = btn.dataset.lang === 'my' ? 'my' : 'en';
                localStorage.setItem(LANG_STORAGE_KEY, currentLang);
                applyTranslations();
            });
        });

        function renderBranches(branches) {
            if (!gridEl) return;
            const list = Array.isArray(branches) ? branches : [];

            if (countTextEl) {
                countTextEl.textContent = String(list.length);
            }

            if (!list.length) {
                gridEl.innerHTML = `
                    <div class="locations-empty-state" id="locations-empty-state">
                        <h3 data-translate="loc_empty_title">No Store Locations Available</h3>
                        <p data-translate="loc_empty_desc">Branch location details are currently unavailable.</p>
                    </div>
                `;
                applyTranslations();
                return;
            }

            gridEl.innerHTML = list.map((branch) => {
                const name = String(branch.name || '').trim();
                const code = String(branch.code || '').trim();
                const city = String(branch.city || '').trim();
                const country = String(branch.country || '').trim();
                const address = String(branch.address || '').trim();
                const contactNumber = String(branch.contact_number || '').trim();
                const openingHours = String(branch.opening_hours || '').trim();

                const statusMeta = getStatusMeta(branch.operational_status);
                const typeMeta = getTypeMeta(branch.branch_type);
                const directionsUrl = buildDirectionsUrl(address);
                const cityDisplay = country ? `${city}, ${country}` : city;

                return `
                    <article class="branch-card"
                             data-branch-code="${escapeHtml(code)}"
                             data-branch-status="${escapeHtml(statusMeta.code)}"
                             data-branch-type="${escapeHtml(typeMeta.code)}">
                        <div class="branch-card-top">
                            <div class="branch-badges-group">
                                <span class="branch-code-badge">${escapeHtml(code)}</span>
                                <span class="branch-type-badge" data-translate="${typeMeta.translateKey}">${escapeHtml(typeMeta.fallback)}</span>
                            </div>
                            <span class="branch-status-badge ${statusMeta.cssClass}" data-status="${escapeHtml(statusMeta.code)}">
                                <span class="branch-status-dot" aria-hidden="true"></span>
                                <span data-translate="${statusMeta.translateKey}">${escapeHtml(statusMeta.fallback)}</span>
                            </span>
                        </div>

                        <h3 class="branch-name">${escapeHtml(name)}</h3>

                        <div class="branch-details-list">
                            <div class="branch-detail-item">
                                <span class="branch-detail-icon" aria-hidden="true">🏙️</span>
                                <div>
                                    <span class="branch-detail-label" data-translate="loc_city_label">City</span>
                                    <span class="branch-detail-value">${escapeHtml(cityDisplay)}</span>
                                </div>
                            </div>

                            <div class="branch-detail-item">
                                <span class="branch-detail-icon" aria-hidden="true">📍</span>
                                <div>
                                    <span class="branch-detail-label" data-translate="loc_address_label">Address</span>
                                    <address class="branch-detail-value">${escapeHtml(address)}</address>
                                </div>
                            </div>

                            ${contactNumber ? `
                                <div class="branch-detail-item">
                                    <span class="branch-detail-icon" aria-hidden="true">📞</span>
                                    <div>
                                        <span class="branch-detail-label" data-translate="loc_phone_label">Contact Number</span>
                                        <span class="branch-detail-value">
                                            <a href="tel:${escapeHtml(contactNumber.replace(/\s+/g, ''))}" class="branch-phone-link">${escapeHtml(contactNumber)}</a>
                                        </span>
                                    </div>
                                </div>
                            ` : ''}

                            ${openingHours ? `
                                <div class="branch-detail-item">
                                    <span class="branch-detail-icon" aria-hidden="true">🕒</span>
                                    <div>
                                        <span class="branch-detail-label" data-translate="loc_hours_label">Opening Hours</span>
                                        <span class="branch-detail-value">${escapeHtml(openingHours)}</span>
                                    </div>
                                </div>
                            ` : ''}
                        </div>

                        <div class="branch-actions">
                            <a href="${escapeHtml(directionsUrl)}"
                               target="_blank"
                               rel="noopener noreferrer"
                               class="branch-directions-btn"
                               aria-label="Get Google Maps directions to ${escapeHtml(name)}">
                                <span aria-hidden="true">🧭</span>
                                <span data-translate="loc_directions_btn">Get Directions</span>
                            </a>
                            <button type="button"
                                    class="branch-copy-btn js-copy-address"
                                    data-address="${escapeHtml(address)}">
                                <span data-translate="loc_copy_address">📋 Copy Address</span>
                            </button>
                        </div>
                    </article>
                `;
            }).join('');

            applyTranslations();
        }

        // Delegate copy-address clicks for both SSR and live-refreshed cards
        gridEl?.addEventListener('click', async (event) => {
            const btn = event.target.closest('.js-copy-address');
            if (!btn) return;
            const address = btn.getAttribute('data-address') || '';
            if (!address || !navigator.clipboard?.writeText) return;

            try {
                await navigator.clipboard.writeText(address);
                const labelSpan = btn.querySelector('[data-translate]') || btn;
                const langData = uiTranslations[currentLang] || uiTranslations.en;
                labelSpan.textContent = langData.loc_copied_address;
                setTimeout(() => {
                    const activeLangData = uiTranslations[currentLang] || uiTranslations.en;
                    labelSpan.textContent = activeLangData.loc_copy_address;
                }, 1800);
            } catch (_err) {
                // Clipboard unavailable; ignore silently
            }
        });

        async function refreshBranchesFromApi() {
            try {
                const resp = await fetch('/api/v1/branches', { credentials: 'same-origin' });
                if (!resp.ok) return;
                const json = await resp.json().catch(() => null);
                if (!json || json.success === false) return;

                const branches =
                    json?.data?.branches ??
                    json?.branches ??
                    (Array.isArray(json?.data) ? json.data : null) ??
                    (Array.isArray(json) ? json : null);

                if (Array.isArray(branches)) {
                    renderBranches(branches);
                }
            } catch (_err) {
                // Keep server-rendered branch cards intact if API refresh is unavailable
            }
        }

        applyTranslations();
        refreshBranchesFromApi();
    });
})();
