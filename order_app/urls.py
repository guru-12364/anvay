from django.urls import path
from . import views

urlpatterns = [
    path('cart/', views.cart_view, name='cart_view'),
    path('cart/add/<int:p_id>/', views.add_to_cart, name='add_to_cart'),
    path('buy-now/<int:p_id>/', views.buy_now, name='buy_now'),
    path('cart/update/<int:p_id>/', views.update_cart, name='update_cart'),
    path('cart/remove/<int:p_id>/', views.remove_from_cart, name='remove_from_cart'),
    path('checkout/', views.checkout_view, name='checkout'),
    path('track/', views.track_order_public, name='track_order_public'),
    path('my/', views.customer_orders, name='customer_orders'),
    path('gardener/', views.gardener_orders, name='gardener_orders'),
    path('admin/', views.admin_orders, name='admin_orders'),
    path('admin/export-csv/', views.admin_orders_csv, name='admin_orders_csv'),
    path('<int:o_id>/', views.order_detail, name='order_detail'),
    path('<int:o_id>/cancel/', views.cancel_order, name='cancel_order'),
    path('<int:o_id>/status/', views.update_order_status, name='update_order_status'),
]
