from django.urls import path
from . import views

app_name = 'ITAMS'

# Fixed: the module slug is now a captured URL parameter so that
# {% url 'ITAMS:module_list' 'departments' %} in the templates can be reversed.
# (Previously slug was passed as an extra kwarg, which made every page that
# extends base.html fail with NoReverseMatch.)
urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('reports/', views.reports, name='reports'),
    path('reports/export/<slug:fmt>/', views.reports_export, name='reports_export'),
    path('damages/<int:pk>/', views.damage_detail, name='damage_detail'),
    path('damages/<int:pk>/photos/add/', views.damage_photo_upload, name='damage_photo_upload'),
    path('damages/<int:pk>/photos/<int:photo_pk>/', views.damage_photo, name='damage_photo'),
    path('damages/<int:pk>/photos/<int:photo_pk>/delete/', views.damage_photo_delete, name='damage_photo_delete'),
    path('assets/labels/', views.asset_labels, name='asset_labels'),
    path('assets/<int:pk>/', views.asset_detail, name='asset_detail'),
    path('assets/<int:pk>/qr.png', views.asset_qr, name='asset_qr'),
    path('<slug:slug>/', views.module_list, name='module_list'),
    path('<slug:slug>/add/', views.module_create, name='module_create'),
    path('<slug:slug>/<int:pk>/edit/', views.module_update, name='module_update'),
    path('<slug:slug>/<int:pk>/delete/', views.module_delete, name='module_delete'),
]
