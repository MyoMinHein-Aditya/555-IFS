"""Real database-backed e-commerce analytics (no hardcoded numbers)."""

from datetime import datetime
from decimal import Decimal
from django.contrib.auth.models import User
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from orders.models import CouponUsage, Order, OrderItem
from payments.models import Payment
from returns.models import Refund, ReturnRequest
from shop.models import Inventory, Product


def get_analytics_summary(params: dict) -> dict:
    orders_qs = Order.objects.all()

    start_date = params.get('start_date')
    end_date = params.get('end_date')
    if start_date:
        orders_qs = orders_qs.filter(created_at__date__gte=start_date)
    if end_date:
        orders_qs = orders_qs.filter(created_at__date__lte=end_date)
    if params.get('payment_method'):
        orders_qs = orders_qs.filter(payment_method=params['payment_method'].upper())
    if params.get('order_status'):
        orders_qs = orders_qs.filter(order_status=params['order_status'].upper())
    if params.get('category'):
        orders_qs = orders_qs.filter(items__product__category__slug=params['category']).distinct()
    if params.get('product_id'):
        orders_qs = orders_qs.filter(items__product_id=params['product_id']).distinct()

    total_orders = orders_qs.count()
    cancelled_orders = orders_qs.filter(order_status=Order.STATUS_CANCELLED).count()
    returned_orders = orders_qs.filter(order_status__in=[Order.STATUS_RETURNED, Order.STATUS_REFUNDED]).count()

    # Valid (non-cancelled) orders for Gross Sales; Paid orders for Recognized Revenue
    valid_orders = orders_qs.exclude(order_status=Order.STATUS_CANCELLED)
    paid_orders = valid_orders.filter(payment_status__in=[Payment.STATUS_PAID, Payment.STATUS_PARTIALLY_REFUNDED])

    gross_sales = valid_orders.aggregate(val=Sum('subtotal'))['val'] or Decimal('0.00')
    discount_total = valid_orders.aggregate(val=Sum('discount_total'))['val'] or Decimal('0.00')
    recognized_revenue = paid_orders.aggregate(val=Sum('grand_total'))['val'] or Decimal('0.00')

    refunded_total = (
        Refund.objects.filter(order__in=orders_qs, status=Refund.STATUS_COMPLETED).aggregate(val=Sum('amount'))['val']
        or Decimal('0.00')
    )
    net_sales = max(Decimal('0.00'), recognized_revenue - refunded_total)
    paid_count = paid_orders.count()
    aov = (recognized_revenue / paid_count).quantize(Decimal('0.01')) if paid_count > 0 else Decimal('0.00')

    # Payment method split (valid orders)
    payment_split = list(
        valid_orders.values('payment_method').annotate(order_count=Count('id'), total_amount=Sum('grand_total'))
    )
    for row in payment_split:
        row['total_amount'] = str(row['total_amount'] or Decimal('0.00'))

    # Sales by date
    sales_by_date = list(
        paid_orders.annotate(date=TruncDate('created_at'))
        .values('date')
        .annotate(orders=Count('id'), revenue=Sum('grand_total'))
        .order_by('date')
    )
    for row in sales_by_date:
        row['date'] = row['date'].isoformat() if row['date'] else None
        row['revenue'] = str(row['revenue'] or Decimal('0.00'))

    # Top products
    top_products = list(
        OrderItem.objects.filter(order__in=valid_orders)
        .values('product_id', 'product_name_snapshot')
        .annotate(units_sold=Sum('quantity'), revenue=Sum('line_total'))
        .order_by('-units_sold')[:10]
    )
    for row in top_products:
        row['revenue'] = str(row['revenue'] or Decimal('0.00'))

    # Category performance
    category_performance = list(
        OrderItem.objects.filter(order__in=valid_orders, product__isnull=False)
        .values('product__category__name', 'product__category__slug')
        .annotate(units_sold=Sum('quantity'), revenue=Sum('line_total'))
        .order_by('-revenue')
    )
    for row in category_performance:
        row['revenue'] = str(row['revenue'] or Decimal('0.00'))

    # Customer metrics
    customer_qs = User.objects.filter(is_staff=False)
    total_customers = customer_qs.count()
    returning_customers = (
        valid_orders.filter(user__isnull=False).values('user_id').annotate(cnt=Count('id')).filter(cnt__gt=1).count()
    )

    # Stock alerts
    low_stock_count = Inventory.objects.filter(
        variant__is_active=True, variant__product__status=Product.STATUS_ACTIVE, available_qty__gt=0, available_qty__lte=F('low_stock_threshold')
    ).count()
    out_of_stock_count = Inventory.objects.filter(
        variant__is_active=True, variant__product__status=Product.STATUS_ACTIVE, available_qty=0
    ).count()

    # Pending action queues for manager
    pending_verification_count = Order.objects.filter(order_status__in=[Order.STATUS_PAYMENT_SUBMITTED, Order.STATUS_PAYMENT_VERIFICATION]).count()
    awaiting_payment_count = Order.objects.filter(order_status=Order.STATUS_PENDING_PAYMENT).count()
    ready_to_pack_count = Order.objects.filter(order_status__in=[Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING]).count()

    coupon_performance = list(
        CouponUsage.objects.filter(order__in=valid_orders)
        .values('coupon__code')
        .annotate(uses=Count('id'), total_discount=Sum('discount_amount'))
        .order_by('-uses')
    )
    for row in coupon_performance:
        row['total_discount'] = str(row['total_discount'] or Decimal('0.00'))

    branch_performance = list(
        valid_orders.filter(fulfillment_branch__isnull=False)
        .values('fulfillment_branch__code', 'fulfillment_branch__name')
        .annotate(
            total_orders=Count('id'),
            paid_orders=Count('id', filter=Q(payment_status__in=[Payment.STATUS_PAID, Payment.STATUS_PARTIALLY_REFUNDED])),
            revenue=Sum('grand_total', filter=Q(payment_status__in=[Payment.STATUS_PAID, Payment.STATUS_PARTIALLY_REFUNDED])),
        )
        .order_by('fulfillment_branch__code')
    )
    for row in branch_performance:
        row['revenue'] = str(row['revenue'] or Decimal('0.00'))

    return {
        'kpis': {
            'total_orders': total_orders,
            'valid_orders': valid_orders.count(),
            'paid_orders': paid_count,
            'cancelled_orders': cancelled_orders,
            'returned_orders': returned_orders,
            'cancellation_rate_percent': round((cancelled_orders / total_orders) * 100, 2) if total_orders else 0.0,
            'return_rate_percent': round((returned_orders / valid_orders.count()) * 100, 2) if valid_orders.count() else 0.0,
            'gross_sales': str(gross_sales),
            'discount_total': str(discount_total),
            'recognized_revenue': str(recognized_revenue),
            'refunded_total': str(refunded_total),
            'net_sales': str(net_sales),
            'average_order_value': str(aov),
            'total_customers': total_customers,
            'returning_customers': returning_customers,
            'low_stock_variants': low_stock_count,
            'out_of_stock_variants': out_of_stock_count,
        },
        'queues': {
            'awaiting_payment': awaiting_payment_count,
            'payment_verification': pending_verification_count,
            'ready_to_pack': ready_to_pack_count,
            'open_returns': ReturnRequest.objects.filter(status__in=[ReturnRequest.STATUS_REQUESTED, ReturnRequest.STATUS_APPROVED]).count(),
        },
        'payment_split': payment_split,
        'sales_by_date': sales_by_date,
        'top_products': top_products,
        'category_performance': category_performance,
        'coupon_performance': coupon_performance,
        'branch_performance': branch_performance,
    }
