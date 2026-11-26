import os
import django
import shutil
import urllib.request
from pathlib import Path

# Setup Django Environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'store_backend.settings')
django.setup()

from shop.models import Category, Product

def download_image(url, dest_path):
    """
    Downloads a high-quality product photo from the web with user-agent headers.
    Falls back gracefully if download fails.
    """
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as response:
            with open(dest_path, 'wb') as f:
                f.write(response.read())
        print(f"📥 Downloaded premium photo: {dest_path.name}")
        return True
    except Exception as e:
        print(f"⚠️ Could not download {dest_path.name} from web: {e}. Will fall back to local placeholder.")
        return False

def populate_database():
    print("--------------------------------------------------")
    print("🌸 555 Store - Premium Sample Data Injector 🌸")
    print("--------------------------------------------------")
    
    # Setup media products directory
    base_dir = Path(__file__).resolve().parent
    media_products_dir = base_dir / 'media' / 'products'
    media_products_dir.mkdir(parents=True, exist_ok=True)
    
    # Locate backup local source image
    local_backup_img = base_dir / 'Products' / 'Mhendi' / 'henna-packof5.jpg'
    if not local_backup_img.exists():
        local_backup_img = base_dir / 'media' / 'products' / 'henna-packof5.jpg'

    # High-quality premium product photo URLs (royalty-free stable CDNs)
    image_web_urls = {
        'henna_cones.jpg': 'https://images.unsplash.com/photo-1564419320461-6870880221ad?w=600&auto=format&fit=crop&q=80',
        'silk_saree.jpg': 'https://images.unsplash.com/photo-1610030469983-98e550d6193c?w=600&auto=format&fit=crop&q=80',
        'cotton_kurti.jpg': 'https://images.unsplash.com/photo-1617627143750-d86bc21e42bb?w=600&auto=format&fit=crop&q=80',
        'brass_diya.jpg': 'https://images.unsplash.com/photo-1504196606672-aef5c9cefc92?w=600&auto=format&fit=crop&q=80',
        'pooja_thali.jpg': 'https://images.unsplash.com/photo-1609137144813-7d84b2518e38?w=600&auto=format&fit=crop&q=80',
        'jewelry_set.jpg': 'https://images.unsplash.com/photo-1599643478518-a784e5dc4c8f?w=600&auto=format&fit=crop&q=80',
        'garland.jpg': 'https://images.unsplash.com/photo-1621274790572-7c325d6bc67f?w=600&auto=format&fit=crop&q=80',
        
        # New Sarees & Kurtis URLs
        'banarasi_saree.jpg': 'https://images.unsplash.com/photo-1610030469668-93535c17b6b3?w=600&auto=format&fit=crop&q=80',
        'peach_saree.jpg': 'https://images.unsplash.com/photo-1583391733956-3750e0ff4e8b?w=600&auto=format&fit=crop&q=80',
        'anarkali_kurti.jpg': 'https://images.unsplash.com/photo-1631857455684-a54a2f03665f?w=600&auto=format&fit=crop&q=80',
        'bandhani_kurti.jpg': 'https://images.unsplash.com/photo-1608748010899-18f300247112?w=600&auto=format&fit=crop&q=80'
    }

    # Fetch/Download or copy placeholders
    for filename, url in image_web_urls.items():
        dest_path = media_products_dir / filename
        
        # Try downloading first
        success = download_image(url, dest_path)
        
        # If download fails, copy local backup image as fallback
        if not success and not dest_path.exists():
            if local_backup_img.exists():
                shutil.copy(local_backup_img, dest_path)
                print(f"📁 Copied fallback local image: {filename}")
            else:
                print(f"❌ Error: Local backup image not found for fallback: {filename}")

    # Define Sample Categories
    categories_data = [
        {'name': 'Mhendi', 'slug': 'mhendi'},
        {'name': 'Sarees & Traditional Wear', 'slug': 'sarees-traditional-wear'},
        {'name': 'Puja Essentials', 'slug': 'puja-essentials'},
        {'name': 'Traditional Jewelry', 'slug': 'traditional-jewelry'}
    ]
    
    categories = {}
    for cat_info in categories_data:
        cat, created = Category.objects.get_or_create(
            slug=cat_info['slug'],
            defaults={'name': cat_info['name']}
        )
        categories[cat_info['slug']] = cat
        if created:
            print(f"Category Created: {cat.name}")

    # Define Sample Products (now 11 premium items in total!)
    products_data = [
        {
            'category': 'mhendi',
            'name': 'Premium Rajasthani Organic Mehendi Cones (Pack of 6)',
            'price': 9000.00,
            'stock': 15,
            'image': 'products/henna_cones.jpg',
            'description': 'Premium 100% organic Rajasthani mehendi cones. Provides rich, deep reddish-brown stains, completely free from chemicals, PPD, or artificial colorants.'
        },
        {
            'category': 'sarees-traditional-wear',
            'name': 'Royal Kanchipuram Silk Saree (Crimson Gold)',
            'price': 85000.00,
            'stock': 5,
            'image': 'products/silk_saree.jpg',
            'description': 'Exquisite authentic Kanchipuram silk saree with intricate gold zari brocade borders and rich pallu. Ideal for weddings, traditional functions, and festive celebrations.'
        },
        {
            'category': 'sarees-traditional-wear',
            'name': 'Designer Floral Printed Cotton Kurti Set',
            'price': 38000.00,
            'stock': 8,
            'image': 'products/cotton_kurti.jpg',
            'description': 'Highly breathable and soft premium cotton kurti with elegant floral embroidery. Perfect for keeping stylish and cool in the Yangon weather.'
        },
        # New Sarees & Kurtis
        {
            'category': 'sarees-traditional-wear',
            'name': 'Banarasi Brocade Silk Saree (Midnight Blue)',
            'price': 95000.00,
            'stock': 4,
            'image': 'products/banarasi_saree.jpg',
            'description': 'Exquisite Banarasi silk saree hand-woven with fine gold zari work. Features royal traditional floral motifs and a grand rich brocade pallu. Perfect regal wear.'
        },
        {
            'category': 'sarees-traditional-wear',
            'name': 'Elegant Georgette Floral Saree (Pastel Peach)',
            'price': 42000.00,
            'stock': 6,
            'image': 'products/peach_saree.jpg',
            'description': 'Lightweight pastel peach georgette saree decorated with subtle sequined floral borders. Highly breathable, drapable, and ideal for warm daytime events.'
        },
        {
            'category': 'sarees-traditional-wear',
            'name': 'Anarkali Kurti Suit Set with Dupatta (Deep Emerald)',
            'price': 55000.00,
            'stock': 5,
            'image': 'products/anarkali_kurti.jpg',
            'description': 'Rayon Anarkali-style flared kurti with intricate Lucknowi Chikankari embroidery patterns, accompanied by a matching chiffon dupatta and matching trousers.'
        },
        {
            'category': 'sarees-traditional-wear',
            'name': 'Jaipuri Bandhani Cotton Kurti (Sunset Orange)',
            'price': 26000.00,
            'stock': 10,
            'image': 'products/bandhani_kurti.jpg',
            'description': 'Traditional Jaipuri Bandhani tie-dye printed kurti in 100% pure premium cotton. Elegant round neck, incredibly comfortable, and perfect for casual outings.'
        },
        # End of new items
        {
            'category': 'puja-essentials',
            'name': 'Solid Brass Five-Faced Peacock Diya',
            'price': 18500.00,
            'stock': 12,
            'image': 'products/brass_diya.jpg',
            'description': 'Traditional oil lamp crafted in solid brass featuring an elegant peacock design. Perfect for your home shrine, meditation space, or daily prayers.'
        },
        {
            'category': 'puja-essentials',
            'name': 'Embossed Brass Pooja Thali Set (8 Pieces)',
            'price': 45000.00,
            'stock': 4,
            'image': 'products/pooja_thali.jpg',
            'description': 'A beautifully decorated solid brass puja plate complete with small cups for roli/chawal, an incense holder, brass bell, diya, and a holy water tumbler.'
        },
        {
            'category': 'traditional-jewelry',
            'name': 'Antique Gold-Plated Traditional Temple Jewelry Set',
            'price': 65000.00,
            'stock': 2,
            'image': 'products/jewelry_set.jpg',
            'description': 'Stunning gold-plated choker necklace featuring traditional temple motifs and matching dangling earrings. Adorned with premium ruby red synthetic stones.'
        },
        {
            'category': 'puja-essentials',
            'name': 'Vibrant Yellow & Orange Marigold Garland (Set of 5)',
            'price': 5500.00,
            'stock': 20,
            'image': 'products/garland.jpg',
            'description': 'Vibrant, realistic artificial marigold flower strings. Perfect for decorating shrines, entryways, and building a colorful festive atmosphere at home.'
        }
    ]

    for prod_info in products_data:
        cat = categories[prod_info['category']]
        prod, created = Product.objects.get_or_create(
            name=prod_info['name'],
            defaults={
                'category': cat,
                'price': prod_info['price'],
                'stock': prod_info['stock'],
                'image': prod_info['image'],
                'description': prod_info['description']
            }
        )
        if created:
            print(f"🎁 Added Product: {prod.name} ({format(int(prod.price), ',')} MMK)")
        else:
            prod.price = prod_info['price']
            prod.stock = prod_info['stock']
            prod.description = prod_info['description']
            prod.save()
            print(f"🔄 Updated Product: {prod.name}")

    print("--------------------------------------------------")
    print("🎉 Success! Premium sample photos & products loaded!")
    print("--------------------------------------------------")

if __name__ == '__main__':
    populate_database()
