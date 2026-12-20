from django.urls import path
from . import views

urlpatterns = [
    path('events/', views.event_list, name='event_list'),
    path('events/manage/', views.manage_events, name='manage_events'),
    path('events/<int:event_id>/book/', views.book_ticket_view, name='book_ticket'),
    path('events/<int:event_id>/close/', views.close_event_view, name='close_event'),
    path('my-tickets/', views.my_tickets, name='my_tickets'),
    path('tickets/qr/<str:ticket_code>.png', views.ticket_qr_image, name='ticket_qr_image'),
    path('tickets/scan/', views.scan_ticket_view, name='scan_ticket'),
    path('fines/<int:fine_id>/pay/', views.pay_fine_view, name='pay_fine'),
    path('events/<int:event_id>/results/publish/', views.publish_match_result_view, name='publish_match_result'),
    path('match-results/', views.match_results, name='match_results'),
]