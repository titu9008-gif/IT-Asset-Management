"""Creates an admin user from ADMIN_USERNAME / ADMIN_PASSWORD once. Never changes an existing user."""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.contrib.auth import get_user_model
username = os.getenv('ADMIN_USERNAME', '').strip()
password = os.getenv('ADMIN_PASSWORD', '')
if username and password:
    User = get_user_model()
    if User.objects.filter(username=username).exists():
        print(f'Admin "{username}" already exists - leaving it unchanged.')
    else:
        User.objects.create_superuser(username=username, email=os.getenv('ADMIN_EMAIL', ''), password=password)
        print(f'Admin "{username}" created.')
else:
    print('ADMIN_USERNAME/ADMIN_PASSWORD not set - skipping admin creation.')
