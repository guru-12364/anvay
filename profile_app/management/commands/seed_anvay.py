from decimal import Decimal
from pathlib import Path
from PIL import Image, ImageDraw
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from chatbot_app.models import AIChatbot
from order_app.models import Order
from payment_app.models import Payment, PaymentTransactionMeta
from product_app.models import Product
from profile_app.geo import sync_gardener_location
from profile_app.models import AccountVerification, Admin, Customer, Gardener
from profile_app.security import hash_password


def _generate_botanical_png(filename: str, title: str, category: str, bg_hex: str, accent_hex: str) -> str:
    """Return existing real product photo in media/products/ or generate fallback PNG if missing."""
    products_dir = Path(settings.MEDIA_ROOT) / 'products'
    products_dir.mkdir(parents=True, exist_ok=True)
    file_path = products_dir / filename
    if file_path.exists() and file_path.stat().st_size > 15000:
        return f'products/{filename}'

    img = Image.new('RGB', (480, 360), bg_hex)
    draw = ImageDraw.Draw(img)

    # Decorative pot & foliage silhouette
    draw.ellipse([155, 65, 325, 225], fill=accent_hex)
    draw.ellipse([120, 105, 240, 215], fill='#40916c')
    draw.ellipse([240, 105, 360, 215], fill='#52b788')
    draw.polygon([(195, 215), (285, 215), (268, 290), (212, 290)], fill='#b08968')
    draw.rectangle([185, 205, 295, 222], fill='#7f5539')

    # Label banner
    draw.rectangle([0, 305, 480, 360], fill='#1b4332')
    draw.text((22, 317), f'{title}  [{category}]', fill='#ffffff')
    draw.text((22, 337), 'Anvay Certified Nursery', fill='#d8f3dc')

    img.save(file_path, format='PNG')
    return f'products/{filename}'


class Command(BaseCommand):
    help = 'Seed the Anvay database with default users, botanical products, chatbot rules, orders, and payments.'

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write('Seeding Anvay database...')

        # 1. Admin (1)
        admin_obj, created = Admin.objects.update_or_create(
            a_login_id='admin',
            defaults={
                'a_name': 'Anvay Admin',
                'a_gender': 'M',
                'a_email': 'admin@anvay.in',
                'a_password': hash_password('admin123'),
                'a_phone': '+919800000001',
                'a_addrs': 'Anvay HQ, Koramangala, Bengaluru',
            },
        )

        # 2. Gardeners (2)
        g1, _ = Gardener.objects.update_or_create(
            g_login_id='gardener1',
            defaults={
                'g_name': 'Ravi Verma',
                'g_gender': 'M',
                'g_business_name': 'Verdant Greens Nursery',
                'g_gst_no': '29ABCDE1234F1Z5',
                'g_email': 'ravi@anvay.in',
                'g_password': hash_password('gard123'),
                'g_phone': '+919811110001',
                'g_addrs': 'Lalbagh Road, Bengaluru',
            },
        )
        g2, _ = Gardener.objects.update_or_create(
            g_login_id='gardener2',
            defaults={
                'g_name': 'Meera Nair',
                'g_gender': 'F',
                'g_business_name': 'FloraCraft Gardens',
                'g_gst_no': '27FGHIJ5678K1Z2',
                'g_email': 'meera@anvay.in',
                'g_password': hash_password('gard123'),
                'g_phone': '+919811110002',
                'g_addrs': 'Koregaon Park, Pune',
            },
        )
        g3, _ = Gardener.objects.update_or_create(
            g_login_id='gardener3',
            defaults={
                'g_name': 'Karthik Hegde',
                'g_gender': 'M',
                'g_business_name': 'Deccan Terrace Care',
                'g_gst_no': '29LMNOP4321Q1Z9',
                'g_email': 'karthik@anvay.in',
                'g_password': hash_password('gard123'),
                'g_phone': '+919811110003',
                'g_addrs': 'Indiranagar 100ft Rd, Bengaluru',
            },
        )
        sync_gardener_location(g1, latitude=12.9507, longitude=77.5848, city='Bengaluru', service_radius_km=20)
        sync_gardener_location(g2, latitude=18.5362, longitude=73.8940, city='Pune', service_radius_km=25)
        sync_gardener_location(g3, latitude=12.9784, longitude=77.6408, city='Bengaluru', service_radius_km=15)

        # 3. Customers (2)
        c1, _ = Customer.objects.update_or_create(
            c_login_id='cust1',
            defaults={
                'c_name': 'Aarav Sharma',
                'c_gender': 'M',
                'c_email': 'aarav@anvay.in',
                'c_password': hash_password('cust123'),
                'c_phone': '+919822220001',
                'c_addrs': 'Indiranagar 100ft Rd, Bengaluru',
            },
        )
        c2, _ = Customer.objects.update_or_create(
            c_login_id='cust2',
            defaults={
                'c_name': 'Diya Patel',
                'c_gender': 'F',
                'c_email': 'diya@anvay.in',
                'c_password': hash_password('cust123'),
                'c_phone': '+919822220002',
                'c_addrs': 'Navrangpura, Ahmedabad',
            },
        )

        for role, uid in [('Gardener', g1.g_id), ('Gardener', g2.g_id), ('Gardener', g3.g_id), ('Customer', c1.c_id), ('Customer', c2.c_id)]:
            AccountVerification.objects.update_or_create(
                role=role,
                user_id=uid,
                defaults={'is_verified': True, 'verified_by': admin_obj},
            )

        # 4. Products (8 approved + 2 pending)
        product_specs = [
            ('Monstera Deliciosa', 'Indoor', Decimal('649.00'), 18, True, g1, 'monstera.png', '#e8f5e9', '#2d6a4f',
             'Bright indirect light; water weekly when top 2 inches of soil feel dry.'),
            ('Snake Plant Laurentii', 'Indoor', Decimal('399.00'), 25, True, g1, 'snake_plant.png', '#f1f8e9', '#1b4332',
             'Air-purifying indoor plant; thrives in low light and needs watering every 10-14 days.'),
            ('Areca Palm Trio', 'Indoor', Decimal('549.00'), 14, True, g2, 'areca_palm.png', '#e0f2f1', '#2d6a4f',
             'Loves filtered sunlight and misting; keeps indoor humidity balanced naturally.'),
            ('Hibiscus Red Double', 'Outdoor', Decimal('299.00'), 20, True, g1, 'hibiscus.png', '#fce4ec', '#2d6a4f',
             'Needs 5-6 hours of direct morning sun and regular watering for vibrant blooms.'),
            ('Bougainvillea Bonsai', 'Outdoor', Decimal('799.00'), 10, True, g2, 'bougainvillea.png', '#f3e5f5', '#2d6a4f',
             'Full sun outdoor climber; allow soil to dry slightly between waterings.'),
            ('Heirloom Basil Seeds', 'Seeds', Decimal('149.00'), 50, True, g2, 'basil_seeds.png', '#fffde7', '#40916c',
             'High-germination sweet basil seed pack; sow 0.5 cm deep in moist seed mix.'),
            ('Organic Vermicompost', 'Fertilizer', Decimal('249.00'), 40, True, g1, 'vermicompost.png', '#efebe9', '#2d6a4f',
             '5 kg nutrient-rich earthworm compost; apply 200g monthly per potted plant.'),
            ('Brass Watering Can', 'Tools', Decimal('899.00'), 12, True, g2, 'watering_can.png', '#e3f2fd', '#2d6a4f',
             '1.2L long-spout precision watering can ideal for indoor pots and succulents.'),
            ('Balcony Garden Setup', 'Service', Decimal('2499.00'), 8, True, g1, 'balcony_setup.png', '#e8f5e9', '#1b4332',
             'Complete balcony makeover with 6 planters, drip tray, and soil prep by experts.'),
            ('Lawn & Terrace Care', 'Service', Decimal('1499.00'), 15, True, g3, 'lawn_care_service.png', '#e8f5e9', '#1b4332',
             'Doorstep lawn mowing, hedge shaping, organic fertilizing & pest check visit.'),
            ('Soil & Repotting Visit', 'Service', Decimal('599.00'), 20, True, g2, 'repotting_service.png', '#f1f8e9', '#2d6a4f',
             'On-site pot upgrade, root pruning & nutrient-rich cocopeat soil refresh for up to 8 plants.'),
            ('Drip Irrigation Setup', 'Service', Decimal('1899.00'), 10, True, g3, 'drip_irrigation.png', '#e0f2f1', '#1b4332',
             'Automated timer micro-drip watering line installed for up to 20 balcony or terrace pots.'),
            ('Fiddle Leaf Fig Tree', 'Indoor', Decimal('1199.00'), 7, False, g2, 'fiddle_fig.png', '#f1f8e9', '#2d6a4f',
             'Architectural indoor statement tree; bright filtered sun and consistent schedule.'),
            ('Monsoon Pruning Plan', 'Service', Decimal('799.00'), 6, False, g1, 'lawn_care_service.png', '#e8f5e9', '#2d6a4f',
             'Seasonal fungal protection, canopy trimming & drainage check for outdoor plants.'),
        ]

        products = []
        for name, cat, price, stock, approved, owner, fname, bg, acc, desc in product_specs:
            rel_img = _generate_botanical_png(fname, name, cat, bg, acc)
            prod, _ = Product.objects.update_or_create(
                p_name=name,
                g_id=owner,
                defaults={
                    'p_category': cat,
                    'p_price': price,
                    'p_description': desc,
                    'p_image': rel_img,
                    'p_stock': stock,
                    'is_approved': approved,
                },
            )
            products.append(prod)

        # 5. AIChatbot Rules (6 predefined rules strictly matching max_length 50 / 50 / 100)
        rules_data = [
            ('water,watering,schedule,dry,moisture',
             'How often should I water my plants?',
             'Water when top 2 inches of soil feel dry. Indoor plants need weekly watering; outdoor daily in summer.'),
            ('sunlight,sun,light,shade,window',
             'How much sunlight do indoor plants need?',
             'Most indoor plants thrive in bright indirect light near east windows; outdoor blooms need 5h+ sun.'),
            ('fertilizer,compost,manure,feed,nutrients',
             'When should I apply fertilizer or compost?',
             'Feed organic vermicompost or balanced liquid fertilizer every 3-4 weeks during spring and monsoon.'),
            ('track,tracking,delivery,shipping,dispatch',
             'How can I track my Anvay plant order?',
             'Open My Orders in your dashboard or share your ANV-XXXXXX tracking number here for live status.'),
            ('return,refund,damaged,replace,policy',
             'What is Anvay return and refund policy?',
             'Cancel Pending orders anytime for stock restoration. Admin processes refunds for damaged deliveries.'),
            ('gardener,consult,expert,service,setup',
             'Can I book a gardener consultation or setup?',
             'Yes! Browse our Service category for Balcony Garden Setup or contact verified nursery experts.'),
        ]
        for rules, question, response in rules_data:
            AIChatbot.objects.update_or_create(
                chat_question=question[:50],
                defaults={
                    'chat_rules': rules[:50],
                    'chat_response': response[:100],
                },
            )

        # 6. Sample Orders & Payments (idempotent check)
        if not Order.objects.exists():
            o1 = Order.objects.create(
                c_id=c1,
                p_id=products[0],
                o_quantity=2,
                o_total_amt=products[0].p_price * 2,
                o_status='Delivered',
                o_track_no='ANV-100101',
            )
            p1 = Payment.objects.create(
                o_id=o1,
                c_id=c1,
                pay_amount=o1.o_total_amt,
                pay_method='UPI',
                pay_status='Paid',
            )
            PaymentTransactionMeta.objects.create(
                payment=p1,
                razorpay_order_id='order_anv_seed01',
                razorpay_payment_id='pay_anv_seed01',
                method_detail='UPI (aarav@okicici)',
                receipt_no='REC-00001-SEED',
                is_simulated=True,
            )

            o2 = Order.objects.create(
                c_id=c2,
                p_id=products[2],
                o_quantity=1,
                o_total_amt=products[2].p_price,
                o_status='Shipped',
                o_track_no='ANV-100102',
            )
            p2 = Payment.objects.create(
                o_id=o2,
                c_id=c2,
                pay_amount=o2.o_total_amt,
                pay_method='Card',
                pay_status='Paid',
            )
            PaymentTransactionMeta.objects.create(
                payment=p2,
                razorpay_order_id='order_anv_seed02',
                razorpay_payment_id='pay_anv_seed02',
                method_detail='Card ending 1111',
                receipt_no='REC-00002-SEED',
                is_simulated=True,
            )

            o3 = Order.objects.create(
                c_id=c1,
                p_id=products[6],
                o_quantity=2,
                o_total_amt=products[6].p_price * 2,
                o_status='Pending',
                o_track_no='ANV-100103',
            )
            p3 = Payment.objects.create(
                o_id=o3,
                c_id=c1,
                pay_amount=o3.o_total_amt,
                pay_method='NetBanking',
                pay_status='Paid',
            )
            PaymentTransactionMeta.objects.create(
                payment=p3,
                razorpay_order_id='order_anv_seed03',
                razorpay_payment_id='pay_anv_seed03',
                method_detail='Net Banking (HDFC Bank)',
                receipt_no='REC-00003-SEED',
                is_simulated=True,
            )

        self.stdout.write(self.style.SUCCESS('Anvay database seeded successfully!'))
        self.stdout.write('Credentials -> Admin: admin/admin123 | Gardener: gardener1/gard123 | Customer: cust1/cust123')
