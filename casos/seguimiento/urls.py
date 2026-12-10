from django.urls import path

from . import views

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('entrar/<str:token>/', views.entrada, name='entrada'),
    path('i/<str:token>/', views.invitacion, name='invitacion'),
    path('v/<str:token>/', views.ver, name='ver'),
    path('salir/', views.salir, name='salir'),
    path('mi-despacho/', views.marca, name='marca'),
    path('casos/nuevo/', views.nuevo, name='nuevo'),
    path('casos/<int:caso_id>/', views.caso, name='caso'),
    path('casos/<int:caso_id>/registrar/', views.registrar, name='registrar'),
    path('casos/<int:caso_id>/contestar/', views.contestar, name='contestar'),
    path('casos/<int:caso_id>/invitar/', views.invitar, name='invitar'),
    path('casos/<int:caso_id>/plazo/', views.plazo, name='plazo'),
    path('casos/<int:caso_id>/nota/', views.nota, name='nota'),
    path('casos/<int:caso_id>/comentario/', views.comentario, name='comentario'),
    path('casos/<int:caso_id>/reporte/', views.reporte, name='reporte'),
    path('casos/<int:caso_id>/compartir/', views.compartir, name='compartir'),
]
