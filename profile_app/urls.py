from django.urls import path
from . import views

urlpatterns = [
    path('', views.landing_page, name='landing'),
    path('login/', views.login_view, name='login'),
    path('login/<str:role>/', views.login_view, name='login_role'),
    path('register/', views.register_view, name='register'),
    path('register/<str:role>/', views.register_view, name='register_role'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('report/', views.admin_report_view, name='admin_report'),
    path('report/pdf/', views.admin_report_pdf, name='admin_report_pdf'),
    path('gardeners/nearby/', views.nearby_gardeners_page, name='nearby_gardeners'),
    path('api/gardeners/nearby/', views.api_nearby_gardeners, name='api_nearby_gardeners'),
    path('profile/', views.profile_view, name='profile'),
    path('manage-users/', views.manage_users_view, name='manage_users'),
    path('manage-users/add/<str:role>/', views.admin_create_user, name='admin_create_user'),
    path('manage-users/<str:role>/<int:user_id>/verify/', views.admin_toggle_verify_user, name='admin_verify_user'),
    path('manage-users/<str:role>/<int:user_id>/edit/', views.admin_edit_user, name='admin_edit_user'),
    path('manage-users/<str:role>/<int:user_id>/delete/', views.admin_delete_user, name='admin_delete_user'),
]
