from django.conf import settings
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path, re_path
from django.views.static import serve


def healthz(_request):
    return JsonResponse({'status': 'ok', 'service': 'anvay-backend'})


urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('dj-admin/', admin.site.urls),
    path('', include('profile_app.urls')),
    path('products/', include('product_app.urls')),
    path('orders/', include('order_app.urls')),
    path('payments/', include('payment_app.urls')),
    path('chatbot/', include('chatbot_app.urls')),
    # Serve uploaded media files in both local DEBUG and Render production deployments
    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
]
