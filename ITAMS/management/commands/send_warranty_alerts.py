"""E-mail a digest of assets whose warranty ends soon.

    python manage.py send_warranty_alerts              # window from WARRANTY_ALERT_DAYS (default 30)
    python manage.py send_warranty_alerts --days 60
    python manage.py send_warranty_alerts --dry-run    # print the e-mail, send nothing

Recipients: WARRANTY_ALERT_RECIPIENTS (comma separated) or, if empty, every active admin user that has
an e-mail address. Nothing is sent when no warranty is ending in the window.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from datetime import timedelta

from ITAMS.reports import warranty_assets


def _link(asset):
    return f"{settings.SITE_URL}{reverse('ITAMS:asset_detail', args=[asset.pk])}" if settings.SITE_URL else ''


def recipients():
    if settings.WARRANTY_ALERT_RECIPIENTS:
        return list(settings.WARRANTY_ALERT_RECIPIENTS)
    User = get_user_model()
    mails = User.objects.filter(is_active=True, is_staff=True).exclude(email='').values_list('email', flat=True)
    return sorted(set(mails))


def build_message(items, days):
    """items: list of (asset, warranty_date, days_left). Returns (subject, text, html)."""
    n = len(items)
    subject = f'ITAMS: {n} warrant{"y" if n == 1 else "ies"} ending within {days} days'
    lines, rows = [], []
    for asset, when, left in items:
        link = _link(asset)
        lines.append(f'- {asset.asset_code} {asset.name} ({asset.category}): {when} ({left} day{"s" if left != 1 else ""} left)' + (f' {link}' if link else ''))
        name = f'<a href="{escape(link)}">{escape(asset.asset_code)}</a>' if link else escape(asset.asset_code)
        rows.append(f'<tr><td style="padding:6px 10px;border-bottom:1px solid #eee">{name}</td><td style="padding:6px 10px;border-bottom:1px solid #eee">{escape(asset.name)}</td>'
                    f'<td style="padding:6px 10px;border-bottom:1px solid #eee">{escape(str(asset.category))}</td><td style="padding:6px 10px;border-bottom:1px solid #eee">{when}</td>'
                    f'<td style="padding:6px 10px;border-bottom:1px solid #eee;text-align:right">{left}</td></tr>')
    text = f'These assets have a warranty ending within {days} days:\n\n' + '\n'.join(lines) + '\n\nReview them in ITAMS before the warranty runs out.\n'
    html = (f'<p>These assets have a warranty ending within <b>{days} days</b>:</p>'
            '<table style="border-collapse:collapse;font-family:Arial,sans-serif;font-size:14px"><thead><tr style="background:#f1f5f9">'
            '<th align="left" style="padding:6px 10px">Code</th><th align="left" style="padding:6px 10px">Asset</th><th align="left" style="padding:6px 10px">Category</th>'
            '<th align="left" style="padding:6px 10px">Warranty until</th><th align="right" style="padding:6px 10px">Days left</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table><p>Review them in ITAMS before the warranty runs out.</p>')
    return subject, text, html


class Command(BaseCommand):
    help = 'E-mail a digest of assets whose warranty ends within the next N days.'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=settings.WARRANTY_ALERT_DAYS, help='Look-ahead window in days.')
        parser.add_argument('--dry-run', action='store_true', help='Print the e-mail instead of sending it.')

    def handle(self, *args, **opts):
        days = opts['days']
        if days < 1:
            raise CommandError('--days must be at least 1.')
        today = timezone.localdate()
        items = [(a, a.w, (a.w - today).days) for a in warranty_assets(today, today + timedelta(days=days))]
        if not items:
            self.stdout.write(f'No warranties end within {days} days - nothing to send.')
            return
        subject, text, html = build_message(items, days)
        to = recipients()
        if opts['dry_run']:
            self.stdout.write(f'Subject: {subject}\nTo: {", ".join(to) or "(no recipients configured)"}\n\n{text}')
            return
        if not to:
            raise CommandError('No recipients: set WARRANTY_ALERT_RECIPIENTS or give an admin user an e-mail address.')
        if not settings.EMAIL_HOST:
            self.stderr.write('EMAIL_HOST is not set, so the e-mail is only printed below, not delivered.')
        msg = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, to)
        msg.attach_alternative(html, 'text/html')
        try:
            msg.send(fail_silently=False)
        except Exception as exc:  # SMTP/auth/network problems must fail the job visibly
            raise CommandError(f'Could not send the e-mail: {exc}')
        self.stdout.write(self.style.SUCCESS(f'Sent warranty alert for {len(items)} asset(s) to {len(to)} recipient(s).'))
