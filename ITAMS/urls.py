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
    path('<slug:slug>/', views.module_list, name='module_list'),
    path('<slug:slug>/add/', views.module_create, name='module_create'),
    path('<slug:slug>/<int:pk>/edit/', views.module_update, name='module_update'),
    path('<slug:slug>/<int:pk>/delete/', views.module_delete, name='module_delete'),
]
