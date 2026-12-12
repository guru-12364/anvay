from django.urls import path
from . import views

urlpatterns = [
    path('', views.product_catalog, name='product_catalog'),
    path('services/', views.services_catalog, name='services_catalog'),
    path('<int:p_id>/', views.product_detail, name='product_detail'),
    path('<int:p_id>/review/', views.add_product_review, name='add_product_review'),
    path('manage/', views.gardener_products, name='gardener_products'),
    path('add/', views.add_product, name='add_product'),
    path('<int:p_id>/edit/', views.edit_product, name='edit_product'),
    path('<int:p_id>/stock/', views.update_stock, name='update_stock'),
    path('<int:p_id>/delete/', views.delete_product, name='delete_product'),
    path('approvals/', views.admin_product_approvals, name='admin_product_approvals'),
    path('<int:p_id>/toggle-approval/', views.toggle_product_approval, name='toggle_product_approval'),
]
