<<<<<<< HEAD
from django.contrib import admin
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("vehicles.urls")),
]

if settings.DEBUG:
=======
from django.contrib import admin
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("vehicles.urls")),
]

if settings.DEBUG:
>>>>>>> d0afe44a9b289cdeadb6bbb7fb45e9ba7022b1dc
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)