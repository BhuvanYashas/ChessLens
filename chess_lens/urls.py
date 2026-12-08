"""
URL configuration for chess_lens project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
import re

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path('admin/', admin.site.urls),
    path('live/', include('live.urls')),
    path('profile/', include('users.urls')),
    path('', include('scans.urls')),
    path('', include('play.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif settings.MEDIA_URL.startswith('/'):
    # Production on a single Daphne service + persistent MEDIA_ROOT volume:
    # serve uploaded media without a separate web server / S3.
    _media_prefix = settings.MEDIA_URL.lstrip('/').rstrip('/') + '/'
    urlpatterns += [
        re_path(
            r'^' + re.escape(_media_prefix) + r'(?P<path>.*)$',
            serve,
            {'document_root': settings.MEDIA_ROOT},
        ),
    ]

