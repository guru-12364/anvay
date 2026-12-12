from django.urls import path
from . import views

urlpatterns = [
    path('', views.chatbot_page, name='chatbot_page'),
    path('ask/', views.chatbot_ask, name='chatbot_ask'),
    path('manage/', views.admin_chatbot_manage, name='admin_chatbot_manage'),
    path('manage/<int:chat_id>/delete/', views.admin_chatbot_delete, name='admin_chatbot_delete'),
    path('contribute/', views.gardener_contribute, name='gardener_contribute'),
]
