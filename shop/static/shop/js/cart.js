/* ==========================================
   555 Indian Fashion Store - E-commerce Logic
   Local Storage Cart & Viber Multi-Checkout
   With Bilingual Myanmar/English i18n System
   ========================================== */

document.addEventListener('DOMContentLoaded', () => {
    // Initialize elements
    const cartDrawer = document.getElementById('cart-drawer');
    const cartBackdrop = document.getElementById('cart-drawer-backdrop');
    const cartOpenBtn = document.getElementById('cart-open-btn');
    const cartCloseBtn = document.getElementById('cart-close-btn');
    const quickViewModal = document.getElementById('quick-view-modal');
    const quickViewCloseBtn = document.getElementById('quick-view-close-btn');
    
    // Load cart state from LocalStorage
    let cart = JSON.parse(localStorage.getItem('555_shop_cart')) || [];

    // --- BILINGUAL MULTI-LANGUAGE DICTIONARY ---
    const uiTranslations = {
        en: {
            brand_tagline: "Indian Fashion & Essentials",
            search_placeholder: "Search sarees, mhendi, accessories...",
            hero_subtitle: "Boutique Collection",
            hero_title: "Experience the Rich Elegance of Indian Traditions",
            hero_description: "Browse our handpicked assortment of premium organic Mhendi, luxury fabrics, traditional sarees, and authentic puja items. Exclusively curated for Myanmar, with fast local cash on delivery.",
            hero_cta: "Start Shopping",
            all_collections: "All Collections",
            sort_label: "Sort By:",
            sort_newest: "Newest First",
            sort_price_low: "Price: Low to High",
            sort_price_high: "Price: High to Low",
            showing_results: "Showing results",
            for_category: "for category",
            matching_query: "matching query",
            clear_all_filters: "Clear All Filters",
            empty_title: "No Items Found",
            empty_desc: "We couldn't find any products matching your selection. Please adjust your search keyword or check other categories!",
            empty_btn: "Show All Products",
            cart_title: "My Shopping Bag",
            cart_subtotal_label: "Subtotal:",
            cart_delivery_label: "Delivery Charge:",
            cart_grand_total_label: "Grand Total:",
            checkout_btn: "Checkout via Viber",
            btn_add_bag: "Add to Bag 🛍️",
            footer_about: "Your premium gateway to exquisite Indian fashion, pure organic mehendi, elegant traditional dress wear, and authentic puja essentials based right here in Yangon, Myanmar. We bridge quality, tradition, and reliable service.",
            footer_col_collections: "Our Collections",
            footer_col_support: "Delivery & Support",
            footer_phone: "Phone",
            footer_hours: "Hours",
            footer_policy_note: "🛵 Downtown Yangon delivery: Same-Day / Next-Day.<br>📦 Cities across Myanmar: Swift Cash on Delivery via Royal Express.",
            footer_copy: "© 2026 555 Indian Fashion Store. All Rights Reserved. Yangon, Myanmar.",
            footer_privacy: "Privacy Policy",
            footer_terms: "Terms of Service",
            
            // Dynamic UI elements
            instock: "In Stock",
            outstock: "Out of Stock",
            soldout: "Sold Out",
            details: "Details",
            lowstock_count: "Only {num} Left",
            
            // Cart messages
            cart_empty: "Your shopping bag is empty.<br>Start adding beautiful items! 🛍️",
            free_delivery_success: "🎉 Your order gets FREE Delivery!",
            free_delivery_warning: "Add {num} MMK more for FREE Delivery!",
            
            // Viber message compiler strings
            wa_mingalabar: "Mingalabar 555 Store! 🇲🇲✨\nI would like to place an order for the following items:\n\n",
            wa_order_details: "📦 ORDER DETAILS:\n",
            wa_quantity: "   - Quantity: ",
            wa_price: "   - Price: ",
            wa_subtotal: "   - Subtotal: ",
            wa_sub: "💵 SUB-TOTAL: ",
            wa_del: "🚚 DELIVERY CHARGE: ",
            wa_grand: "💰 GRAND TOTAL: ",
            wa_thanks: "Please confirm the stock, payment, and delivery options! Thank you! 😊",
            wa_free: "FREE",
            
            // Database Category Maps
            mhendi: "Mhendi"
        },
        my: {
            brand_tagline: "အိန္ဒိယဖက်ရှင်နှင့် လူသုံးကုန်ပစ္စည်းများ",
            search_placeholder: "ဆာရီ၊ မဟန္ဒီ၊ အသုံးအဆောင်ပစ္စည်းများကို ရှာဖွေပါ...",
            hero_subtitle: "လူကြိုက်များသော စုစည်းမှု",
            hero_title: "ခန့်ညားထည်ဝါပြီး စွဲမက်ဖွယ်ကောင်းသော အိန္ဒိယရိုးရာအလှတရားများ",
            hero_description: "သဘာဝအော်ဂဲနစ် မဟန္ဒီဆေးများ၊ အဆင့်မြင့် အထည်အလိပ်များ၊ ရိုးရာဆာရီများနှင့် စစ်မှန်သော ပူဂျာဝတ်ပြုပစ္စည်းများကို စုံလင်စွာ ရွေးချယ်ဝယ်ယူနိုင်ပါသည်။ မြန်မာတစ်နိုင်ငံလုံးသို့ ငွေချေစနစ်ဖြင့် အမြန်ပို့ဆောင်ပေးပါသည်။",
            hero_cta: "စတင်ဝယ်ယူမည်",
            all_collections: "ပစ္စည်းအားလုံး",
            sort_label: "အစဉ်လိုက် စီရန်:",
            sort_newest: "နောက်ဆုံးပေါ် အရင်ပြရန်",
            sort_price_low: "ဈေးနှုန်း: အနိမ့်မှ အမြင့်",
            sort_price_high: "ဈေးနှုန်း: အမြင့်မှ အနိမ့်",
            showing_results: "ပြသထားသော ရလဒ်များ -",
            for_category: "ကဏ္ဍ -",
            matching_query: "ရှာဖွေမှု -",
            clear_all_filters: "ဇကာစစ်မှုအားလုံးကို ဖယ်ရှားမည်",
            empty_title: "မည်သည့်ပစ္စည်းမှ မတွေ့ရှိပါ",
            empty_desc: "သင်ရွေးချယ်ထားသော စံနှုန်းများနှင့် ကိုက်ညီသည့် ပစ္စည်းများ မရှိသေးပါ။ အခြားကဏ္ဍများကို ရှာဖွေကြည့်ပါ!",
            empty_btn: "ပစ္စည်းအားလုံး ပြန်ပြပါ",
            cart_title: "ကျွန်ုပ်၏ ခြင်းတောင်း",
            cart_subtotal_label: "စုစုပေါင်း ဈေးနှုန်း:",
            cart_delivery_label: "ပို့ဆောင်ခ:",
            cart_grand_total_label: "စုစုပေါင်း ကျသင့်ငွေ:",
            checkout_btn: "Viber မှတစ်ဆင့် မှာယူမည်",
            btn_add_bag: "ခြင်းထဲထည့်မည် 🛍️",
            footer_about: "၅၅၅ စတိုးသည် ကောင်းမွန်သောအရည်အသွေး၊ အစဉ်အလာနှင့် စိတ်ချရသော ဝန်ဆောင်မှုများကို ပေါင်းကူးပေးပြီး၊ အဆင့်မြင့် အိန္ဒိယဖက်ရှင်၊ သဘာဝအော်ဂဲနစ် မဟန္ဒီ နှင့် စစ်မှန်သော ပူဂျာဝတ်ပြုပစ္စည်းများကို ရန်ကုန်မြို့တွင် အကောင်းဆုံးဝန်ဆောင်မှုများဖြင့် တင်သွင်းရောင်းချပေးနေပါသည်။",
            footer_col_collections: "ကျွန်ုပ်တို့၏ ကဏ္ဍများ",
            footer_col_support: "ပို့ဆောင်ရေးနှင့် အကူအညီ",
            footer_phone: "ဖုန်း",
            footer_hours: "ဖွင့်ချိန်",
            footer_policy_note: "🛵 ရန်ကုန်မြို့တွင်း ပို့ဆောင်မှု- တစ်ရက်တည်း သို့မဟုတ် နောက်တစ်ရက် အရောက်ပို့ဆောင်ပေးပါသည်။<br>📦 နယ်မြို့များသို့ ပို့ဆောင်မှု- Royal Express ဖြင့် အိမ်ရောက်ငွေချေစနစ်ဖြင့် ပို့ဆောင်ပေးပါသည်။",
            footer_copy: "© ၂၀၂၆ ၅၅၅ အိန္ဒိယဖက်ရှင်နှင့် လူသုံးကုန်စတိုး။ မူပိုင်ခွင့်များအားလုံး ရယူပြီးဖြစ်သည်။ ရန်ကုန်မြို့၊ မြန်မာနိုင်ငံ။",
            footer_privacy: "ကိုယ်ရေးအချက်အလက် မူဝါဒ",
            footer_terms: "အသုံးပြုမှု စည်းကမ်းချက်များ",
            
            // Dynamic UI elements
            instock: "ပစ္စည်းရှိသည်",
            outstock: "ပစ္စည်းပြတ်နေသည်",
            soldout: "ပစ္စည်းပြတ်နေသည်",
            details: "အသေးစိတ်",
            lowstock_count: "{num} ခုသာ ကျန်ပါတော့သည်",
            
            // Cart messages
            cart_empty: "ခြင်းတောင်းထဲတွင် မည်သည့်ပစ္စည်းမှ မရှိသေးပါ။<br>လှပသောပစ္စည်းများကို စတင်ထည့်သွင်းလိုက်ပါ! 🛍️",
            free_delivery_success: "🎉 သင့်မှာယူမှုသည် ပို့ဆောင်ခ အခမဲ့ ရရှိပါပြီ!",
            free_delivery_warning: "အခမဲ့ ပို့ဆောင်ခရရှိရန် နောက်ထပ် {num} MMK ထပ်ထည့်ပါ!",
            
            // Viber message compiler strings
            wa_mingalabar: "မင်္ဂလာပါ ၅၅၅ စတိုးရှင်ခင်ဗျာ! 🇲🇲✨\nအောက်ပါပစ္စည်းများကို မှာယူလိုပါသည် -\n\n",
            wa_order_details: "📦 မှာယူမှုအသေးစိတ် -\n",
            wa_quantity: "   - အရေအတွက် - ",
            wa_price: "   - ဈေးနှုန်း - ",
            wa_subtotal: "   - စုစုပေါင်း - ",
            wa_sub: "💵 စုစုပေါင်းဈေးနှုန်း - ",
            wa_del: "🚚 ပို့ဆောင်ခ - ",
            wa_grand: "💰 စုစုပေါင်းကျသင့်ငွေ - ",
            wa_thanks: "ပစ္စည်းများ ရရှိနိုင်မှု၊ ငွေပေးချေမှုနှင့် ပို့ဆောင်ခအသေးစိတ်ကို အတည်ပြုပေးပါရန်! ကျေးဇူးတင်ပါသည်ခင်ဗျာ! 😊",
            wa_free: "အခမဲ့",
            
            // Database Category Maps
            mhendi: "မဟန္ဒီဆေးဆိုးဆေး"
        }
    };

    // Current active language loaded from local storage
    let currentLang = localStorage.getItem('555_language') || 'en';

    window.changeLanguage = function(lang) {
        currentLang = lang;
        localStorage.setItem('555_language', lang);
        applyTranslations();
    };

    function applyTranslations() {
        const langData = uiTranslations[currentLang];
        if (!langData) return;

        // 1. Update language switcher button active styles
        document.querySelectorAll('.lang-btn').forEach(btn => {
            btn.classList.remove('active');
        });
        const activeBtn = document.getElementById(`lang-btn-${currentLang}`);
        if (activeBtn) activeBtn.classList.add('active');

        // 2. Translate standard elements with [data-translate]
        document.querySelectorAll('[data-translate]').forEach(el => {
            const key = el.getAttribute('data-translate');
            if (langData[key]) {
                el.innerHTML = langData[key];
            }
        });

        // 3. Translate input placeholders with [data-translate-placeholder]
        document.querySelectorAll('[data-translate-placeholder]').forEach(el => {
            const key = el.getAttribute('data-translate-placeholder');
            if (langData[key]) {
                el.placeholder = langData[key];
            }
        });

        // 4. Translate Category Pill Names dynamically from DB outputs
        document.querySelectorAll('[data-translate-category]').forEach(el => {
            const catName = el.getAttribute('data-translate-category');
            if (currentLang === 'my') {
                if (catName.toLowerCase() === 'mhendi') {
                    el.textContent = langData.mhendi;
                }
            } else {
                el.textContent = catName;
            }
        });

        // 5. Translate stock statuses inside the product cards
        document.querySelectorAll('.stock-status').forEach(el => {
            if (el.classList.contains('sold-out')) {
                el.textContent = langData.soldout;
            } else {
                el.textContent = langData.instock;
            }
        });

        // 6. Translate dynamic overlay badges in the grid
        document.querySelectorAll('.badge').forEach(el => {
            if (el.classList.contains('badge-sold-out')) {
                el.textContent = langData.soldout;
            } else if (el.classList.contains('badge-low-stock')) {
                const text = el.textContent;
                const match = text.match(/\d+/);
                if (match) {
                    el.textContent = langData.lowstock_count.replace('{num}', match[0]);
                }
            } else if (el.classList.contains('badge-new')) {
                el.textContent = currentLang === 'my' ? "လူကြိုက်များ" : "Popular";
            }
        });

        // 7. Translate details buttons
        document.querySelectorAll('.btn-outline').forEach(el => {
            el.textContent = langData.details;
        });

        // 8. Translate Add to Bag buttons on the grid cards
        document.querySelectorAll('.btn-primary').forEach(el => {
            if (el.id !== 'modal-add-to-cart-btn') {
                el.innerHTML = langData.btn_add_bag;
            }
        });

        // 9. Re-render cart drawer to ensure correct labels
        renderCart();
    }

    // --- CART DRAWER CONTROLS ---
    function openCart() {
        cartDrawer.classList.add('open');
        cartBackdrop.classList.add('open');
    }

    function closeCart() {
        cartDrawer.classList.remove('open');
        cartBackdrop.classList.remove('open');
    }

    if (cartOpenBtn) cartOpenBtn.addEventListener('click', openCart);
    if (cartCloseBtn) cartCloseBtn.addEventListener('click', closeCart);
    if (cartBackdrop) cartBackdrop.addEventListener('click', closeCart);

    // --- QUICK VIEW MODAL CONTROLS ---
    function closeQuickView() {
        quickViewModal.classList.remove('open');
    }

    if (quickViewCloseBtn) quickViewCloseBtn.addEventListener('click', closeQuickView);
    if (quickViewModal) {
        quickViewModal.addEventListener('click', (e) => {
            if (e.target === quickViewModal) closeQuickView();
        });
    }

    // --- CART SYSTEM LOGIC ---
    function saveCart() {
        localStorage.setItem('555_shop_cart', JSON.stringify(cart));
        updateCartBadge();
        renderCart();
    }

    function updateCartBadge() {
        const cartBadges = document.querySelectorAll('.cart-badge');
        const totalItemsCount = cart.reduce((sum, item) => sum + item.qty, 0);
        
        cartBadges.forEach(badge => {
            badge.textContent = totalItemsCount;
            if (totalItemsCount > 0) {
                badge.style.display = 'flex';
            } else {
                badge.style.display = 'none';
            }
        });
    }

    window.addToCart = function(id, name, price, image) {
        const parsedPrice = parseFloat(price);
        const existingItem = cart.find(item => item.id === id);
        
        if (existingItem) {
            existingItem.qty += 1;
        } else {
            cart.push({
                id: id,
                name: name,
                price: parsedPrice,
                image: image,
                qty: 1
            });
        }
        
        saveCart();
        openCart();
    };

    window.changeQty = function(id, amount) {
        const item = cart.find(item => item.id === id);
        if (item) {
            item.qty += amount;
            if (item.qty <= 0) {
                cart = cart.filter(item => item.id !== id);
            }
            saveCart();
        }
    };

    window.removeFromCart = function(id) {
        cart = cart.filter(item => item.id !== id);
        saveCart();
    };

    // Format numbers with commas (e.g. 10000 -> 10,000)
    function formatNumber(num) {
        return num.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    }

    function renderCart() {
        const cartItemsList = document.getElementById('cart-items-list');
        const cartSubtotal = document.getElementById('cart-subtotal');
        const cartGrandtotal = document.getElementById('cart-grandtotal');
        const checkoutBtn = document.getElementById('cart-checkout-btn');
        
        if (!cartItemsList) return;

        const langData = uiTranslations[currentLang];
        if (!langData) return;

        if (cart.length === 0) {
            cartItemsList.innerHTML = `<div class="cart-empty-msg">${langData.cart_empty}</div>`;
            if (cartSubtotal) cartSubtotal.textContent = "0 MMK";
            if (cartGrandtotal) cartGrandtotal.textContent = "0 MMK";
            if (checkoutBtn) checkoutBtn.disabled = true;
            return;
        }

        if (checkoutBtn) checkoutBtn.disabled = false;
        
        let subtotal = 0;
        cartItemsList.innerHTML = '';

        cart.forEach(item => {
            const itemTotal = item.price * item.qty;
            subtotal += itemTotal;

            const itemHtml = `
                <div class="cart-item">
                    <img src="${item.image}" alt="${item.name}" class="cart-item-img">
                    <div class="cart-item-info">
                        <h4 class="cart-item-title">${item.name}</h4>
                        <div class="cart-item-price">${formatNumber(item.price)} MMK</div>
                        <div class="cart-item-actions">
                            <div class="qty-control">
                                <button class="qty-btn" onclick="changeQty(${item.id}, -1)">-</button>
                                <span class="qty-number">${item.qty}</span>
                                <button class="qty-btn" onclick="changeQty(${item.id}, 1)">+</button>
                            </div>
                            <button class="cart-item-remove" onclick="removeFromCart(${item.id})">${currentLang === 'my' ? 'ဖယ်ရှားမည်' : 'Remove'}</button>
                        </div>
                    </div>
                </div>
            `;
            cartItemsList.insertAdjacentHTML('beforeend', itemHtml);
        });

        // Delivery calculations (Free delivery for orders >= 100,000 MMK)
        const DELIVERY_FREE_THRESHOLD = 100000;
        const STANDARD_DELIVERY_FEE = 2000;
        
        const cartDeliveryFee = document.getElementById('cart-delivery-fee');
        const cartDeliveryInfo = document.getElementById('cart-delivery-info');
        
        let deliveryFee = 0;
        if (subtotal >= DELIVERY_FREE_THRESHOLD) {
            deliveryFee = 0;
            if (cartDeliveryFee) {
                cartDeliveryFee.style.color = '#2ECC71';
                cartDeliveryFee.textContent = langData.wa_free;
            }
            if (cartDeliveryInfo) {
                cartDeliveryInfo.textContent = langData.free_delivery_success;
                cartDeliveryInfo.style.color = '#2ECC71';
            }
        } else {
            deliveryFee = STANDARD_DELIVERY_FEE;
            if (cartDeliveryFee) {
                cartDeliveryFee.style.color = 'var(--text-charcoal)';
                cartDeliveryFee.textContent = formatNumber(STANDARD_DELIVERY_FEE) + ' MMK';
            }
            if (cartDeliveryInfo) {
                const diff = DELIVERY_FREE_THRESHOLD - subtotal;
                cartDeliveryInfo.textContent = langData.free_delivery_warning.replace('{num}', formatNumber(diff));
                cartDeliveryInfo.style.color = 'var(--accent-gold)';
            }
        }

        const grandtotal = subtotal + deliveryFee;
        if (cartSubtotal) cartSubtotal.textContent = formatNumber(subtotal) + " MMK";
        if (cartGrandtotal) cartGrandtotal.textContent = formatNumber(grandtotal) + " MMK";
    }

    // --- VIBER CHECKOUT COMPILER ---
    window.checkoutViber = function() {
        if (cart.length === 0) return;

        const langData = uiTranslations[currentLang];
        let message = langData.wa_mingalabar;
        message += langData.wa_order_details;
        
        let subtotal = 0;
        cart.forEach((item, index) => {
            const itemTotal = item.price * item.qty;
            subtotal += itemTotal;
            message += `${index + 1}. ${item.name}\n${langData.wa_quantity}${item.qty}\n${langData.wa_price}${formatNumber(item.price)} MMK\n${langData.wa_subtotal}${formatNumber(itemTotal)} MMK\n\n`;
        });

        const deliveryFee = subtotal >= 100000 ? 0 : 2000;
        const grandTotal = subtotal + deliveryFee;

        message += `${langData.wa_sub}${formatNumber(subtotal)} MMK\n`;
        message += `${langData.wa_del}${deliveryFee === 0 ? langData.wa_free : formatNumber(deliveryFee) + ' MMK'}\n`;
        message += `${langData.wa_grand}${formatNumber(grandTotal)} MMK\n\n`;
        message += langData.wa_thanks;

        // Copy order details to clipboard since Viber doesn't support pre-filled URL parameters
        navigator.clipboard.writeText(message).then(() => {
            const alertMsg = currentLang === 'my' 
                ? "🛍️ မှာယူမှုအသေးစိတ်ကို copy ကူးယူပြီးပါပြီ။\n\nViber သို့ ကူးပြောင်းနေပါသည်... စာတိုရိုက်သည့်နေရာတွင် paste (ဖိပြီးထည့်ခြင်း) ပြုလုပ်၍ ပေးပို့မှာယူနိုင်ပါပြီခင်ဗျာ!" 
                : "🛍️ Order summary copied to your clipboard!\n\nOpening Viber chat... Please paste (Ctrl+V) the order details in the chat to place your order!";
            alert(alertMsg);
            
            // Clear cart
            localStorage.removeItem('555_shop_cart');
            cart = [];
            saveCart();
            closeCart();

            // Open Viber
            window.location.href = 'viber://chat?number=%2B9595108541';
        }).catch(err => {
            console.error("Clipboard copy failed: ", err);
            // Graceful fallback to Viber directly if clipboard block occurs
            window.location.href = 'viber://chat?number=%2B9595108541';
        });
    };

    // --- PRODUCT QUICK VIEW MODAL LOGIC ---
    window.openQuickView = function(id, name, price, image, description, categoryName, stockCount) {
        const modalImg = document.getElementById('modal-img');
        const modalTitle = document.getElementById('modal-title');
        const modalCategory = document.getElementById('modal-category');
        const modalPrice = document.getElementById('modal-price');
        const modalDesc = document.getElementById('modal-description');
        const modalStatus = document.getElementById('modal-status');
        const modalAddToCartBtn = document.getElementById('modal-add-to-cart-btn');
        
        if (!quickViewModal) return;

        const langData = uiTranslations[currentLang];
        if (!langData) return;

        // Set content
        if (modalImg) modalImg.src = image;
        if (modalTitle) modalTitle.textContent = name;
        
        // Translate dynamic DB category
        if (modalCategory) {
            if (currentLang === 'my' && categoryName.toLowerCase() === 'mhendi') {
                modalCategory.textContent = langData.mhendi;
            } else {
                modalCategory.textContent = categoryName;
            }
        }
        
        if (modalPrice) modalPrice.textContent = formatNumber(price) + " MMK";
        if (modalDesc) modalDesc.textContent = description || "No detailed description is available for this product yet.";

        // Manage Stock Status Badge
        const stockNum = parseInt(stockCount);
        if (modalStatus) {
            modalStatus.className = 'modal-status-badge';
            if (stockNum <= 0) {
                modalStatus.classList.add('sold-out');
                modalStatus.textContent = langData.soldout;
                if (modalAddToCartBtn) modalAddToCartBtn.disabled = true;
            } else if (stockNum <= 3) {
                modalStatus.classList.add('low-stock');
                modalStatus.textContent = langData.lowstock_count.replace('{num}', stockNum);
                if (modalAddToCartBtn) modalAddToCartBtn.disabled = false;
            } else {
                modalStatus.classList.add('in-stock');
                modalStatus.textContent = langData.instock;
                if (modalAddToCartBtn) modalAddToCartBtn.disabled = false;
            }
        }

        // Configure Add to Cart Button on Modal
        if (modalAddToCartBtn) {
            modalAddToCartBtn.onclick = function() {
                addToCart(id, name, price, image);
                closeQuickView();
            };
        }

        // Open Modal
        quickViewModal.classList.add('open');
    };

    // Initial translation run
    applyTranslations();
});
