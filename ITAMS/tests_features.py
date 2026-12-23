import io
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .models import Asset, AssetAssignment, AssetDamage, AssetService, Department
from .reports import build_report, parse_filters, warranty_assets
from .tests import ITAMSBase


def svc(asset, **kw):
    data = dict(asset=asset, vendor='Acme Repairs', service_date=timezone.localdate(), cost=Decimal('25.50'), description='fix', status='Completed')
    data.update(kw)
    return AssetService.objects.create(**data)


class AdminOnlyTests(ITAMSBase):
    def setUp(self):
        User.objects.create_user('viewer', 'v@x.com', 'pw')
        self.client.login(username='viewer', password='pw')

    def test_read_only_user_can_view_everything(self):
        for name in ['dashboard', 'reports']:
            self.assertEqual(self.client.get(reverse(f'ITAMS:{name}')).status_code, 200)
        for slug in ['departments', 'employees', 'categories', 'assets', 'assignments', 'services', 'damages']:
            self.assertEqual(self.client.get(reverse('ITAMS:module_list', args=[slug])).status_code, 200, slug)

    def test_read_only_user_cannot_create_update_or_delete(self):
        r = self.client.post(reverse('ITAMS:module_create', args=['categories']), {'name': 'Dock', 'description': ''})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(self.cat.__class__.objects.filter(name='Dock').exists())
        self.client.post(reverse('ITAMS:module_update', args=['departments', self.dept.pk]), {'name': 'Hacked', 'description': ''})
        self.dept.refresh_from_db(); self.assertEqual(self.dept.name, 'IT')
        self.client.post(reverse('ITAMS:module_delete', args=['assets', self.switch.pk]))
        self.assertTrue(Asset.objects.filter(pk=self.switch.pk).exists())
        self.assertEqual(self.client.get(reverse('ITAMS:module_create', args=['assets'])).status_code, 302)

    def test_read_only_user_sees_no_management_buttons(self):
        html = self.client.get(reverse('ITAMS:module_list', args=['assets'])).content.decode()
        self.assertNotIn('Add New', html)
        self.assertNotIn('Delete this record', html)
        self.assertNotIn('/admin/', html)
        self.assertIn('Read-only', html)

    def test_denied_user_gets_a_message(self):
        r = self.client.post(reverse('ITAMS:module_create', args=['assets']), {}, follow=True)
        self.assertIn('Only administrators can add, change or delete records.', [m.message for m in r.context['messages']])

    def test_admin_still_manages_records(self):
        self.client.login(username='admin', password='pw')
        html = self.client.get(reverse('ITAMS:module_list', args=['assets'])).content.decode()
        self.assertIn('Add New', html)
        r = self.client.post(reverse('ITAMS:module_create', args=['categories']), {'name': 'Dock', 'description': ''})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(self.cat.__class__.objects.filter(name='Dock').exists())

    def test_anonymous_goes_to_login(self):
        self.client.logout()
        r = self.client.post(reverse('ITAMS:module_create', args=['categories']), {'name': 'X'})
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])


class QrCodeTests(ITAMSBase):
    def test_detail_page_shows_asset_and_qr(self):
        svc(self.laptop, warranty_until=timezone.localdate() + timedelta(days=10))
        AssetAssignment.objects.create(asset=self.laptop, employee=self.emp)
        r = self.client.get(reverse('ITAMS:asset_detail', args=[self.laptop.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'A1')
        self.assertContains(r, 'data:image/svg+xml')
        self.assertContains(r, self.emp.full_name)

    def test_qr_png_encodes_detail_url(self):
        r = self.client.get(reverse('ITAMS:asset_qr', args=[self.laptop.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'image/png')
        self.assertTrue(r.content.startswith(b'\x89PNG'))
        self.assertNotIn('attachment', r.get('Content-Disposition', ''))
        d = self.client.get(reverse('ITAMS:asset_qr', args=[self.laptop.pk]) + '?download=1')
        self.assertIn('A1-qr.png', d['Content-Disposition'])

    @override_settings(SITE_URL='https://itams.example.com')
    def test_site_url_setting_is_used_in_qr(self):
        from .views import asset_url
        req = type('R', (), {'build_absolute_uri': lambda self, p: 'http://wrong' + p})()
        self.assertEqual(asset_url(req, self.laptop), f'https://itams.example.com/assets/{self.laptop.pk}/')

    def test_labels_page_all_selected_and_search(self):
        r = self.client.get(reverse('ITAMS:asset_labels'))
        self.assertEqual(len(r.context['labels']), 2)
        r = self.client.get(reverse('ITAMS:asset_labels') + f'?ids={self.switch.pk}')
        self.assertEqual([l['asset'].pk for l in r.context['labels']], [self.switch.pk])
        r = self.client.get(reverse('ITAMS:asset_labels') + '?ids=abc,;')  # junk ids fall back to everything
        self.assertEqual(r.status_code, 200)
        r = self.client.get(reverse('ITAMS:asset_labels') + '?q=Switch')
        self.assertEqual(len(r.context['labels']), 1)

    def test_missing_asset_is_404(self):
        self.assertEqual(self.client.get(reverse('ITAMS:asset_detail', args=[99999])).status_code, 404)
        self.assertEqual(self.client.get(reverse('ITAMS:asset_qr', args=[99999])).status_code, 404)

    def test_list_links_to_detail_and_edit_url_still_works(self):
        html = self.client.get(reverse('ITAMS:module_list', args=['assets'])).content.decode()
        self.assertIn(f'/assets/{self.laptop.pk}/', html)
        self.assertEqual(self.client.get(reverse('ITAMS:module_update', args=['assets', self.laptop.pk])).status_code, 200)
        self.assertEqual(self.client.get('/assets/add/').status_code, 200)


class ReportTests(ITAMSBase):
    def setUp(self):
        super().setUp()
        today = timezone.localdate()
        Asset.objects.filter(pk=self.laptop.pk).update(purchase_cost=Decimal('1000.00'))
        Asset.objects.filter(pk=self.switch.pk).update(purchase_cost=Decimal('500.50'))
        AssetAssignment.objects.create(asset=self.laptop, employee=self.emp, assigned_date=today - timedelta(days=40),
                                       expected_return_date=today - timedelta(days=5))
        svc(self.laptop, warranty_until=today + timedelta(days=10), cost=Decimal('40'))
        svc(self.switch, warranty_until=today - timedelta(days=20), vendor='Other Co', cost=Decimal('10'))
        AssetDamage.objects.create(asset=self.switch, description='bent', status='Reported')
        self.laptop.sync_status(); self.switch.sync_status()  # forms do this in the app; the ORM shortcut does not

    def sections(self, params=None):
        data = build_report(parse_filters(params or {}))
        return data, {s.key: s for s in data['sections']}

    def test_dashboard_shows_attention_warranty_and_totals(self):
        r = self.client.get(reverse('ITAMS:dashboard'))
        self.assertEqual(r.status_code, 200)
        for text in ['Needs attention', 'Warranties ending soon', 'Asset status', 'Purchase Value', 'Recent assignments']:
            self.assertContains(r, text)
        self.assertContains(r, self.laptop.name)  # laptop has a warranty ending in 10 days
        self.assertEqual(r.context['purchase_value'], Decimal('1500.50'))
        self.assertEqual(r.context['warranties'][0].days_left, 10)
        self.assertEqual(r.context['attention'], r.context['damaged'] + r.context['service'])
        # detail panels
        for text in ['Assets by category', 'Purchases by year', 'Open service jobs', 'Open damage reports', 'Departments']:
            self.assertContains(r, text)
        self.assertEqual(r.context['open_damages_count'], 1)           # the bent switch
        self.assertEqual(r.context['overdue_count'], 1)                # laptop assignment expected back 5 days ago
        self.assertEqual(r.context['expired_warranties'], 1)           # the switch's warranty ended 20 days ago
        self.assertEqual(sum(c['n'] for c in r.context['categories']), 2)
        self.assertEqual(sum(y['n'] for y in r.context['years']), 2)
        self.assertTrue(all(0 <= c['pct'] <= 100 for c in r.context['categories']))

    def test_page_renders_with_all_sections(self):
        r = self.client.get(reverse('ITAMS:reports'))
        self.assertEqual(r.status_code, 200)
        for title in ['Assets by status', 'Assets by category', 'Departments', 'Current assignments', 'Service records',
                      'Service spend by vendor', 'Warranty tracker', 'Damage reports', 'Asset register']:
            self.assertContains(r, title)

    def test_action_buttons_are_colour_coded(self):
        r = self.client.get(reverse('ITAMS:module_list', args=['assets']))
        for cls in ['icon-btn view', 'icon-btn edit', 'icon-btn danger']:
            self.assertContains(r, cls)

    def test_numbers(self):
        data, s = self.sections()
        kpi = {k['label']: k['value'] for k in data['kpis']}
        self.assertEqual(kpi['Assets'], 2)
        self.assertEqual(kpi['Purchase value'], '৳1,501')  # headline cards show whole numbers (1,500.50 rounds up)
        self.assertEqual(kpi['Overdue returns'], 1)
        self.assertEqual(kpi['Warranty ending in 30 days'], 1)
        self.assertEqual(kpi['Unresolved damage'], 1)
        self.assertEqual(kpi['Service spend'], '৳50')
        status = {r['cells'][0]: r['cells'][1] for r in s['status'].rows}
        self.assertEqual(status['Assigned'] + status['Damaged'], 2)
        self.assertEqual(s['assignments'].rows[0]['cells'][-1], 'Overdue')
        self.assertEqual(s['assignments'].rows[0]['css'], 'danger-row')
        self.assertEqual([r['cells'][0] for r in s['vendors'].rows], ['Acme Repairs', 'Other Co'])
        states = {r['cells'][0]: r['cells'][-1] for r in s['warranty'].rows}
        self.assertEqual(states, {'A1': 'Expiring in 30 days', 'A2': 'Expired'})
        dept = s['department'].rows[0]['cells']
        self.assertEqual(dept[0], 'IT'); self.assertEqual(dept[1:], [1, 1, 1, 1])
        reg = {r['cells'][0]: r['cells'] for r in s['register'].rows}
        self.assertEqual(reg['A1'][9], str(self.emp))

    def test_date_filter_and_category_filter(self):
        today = timezone.localdate()
        _, s = self.sections({'date_from': (today + timedelta(days=1)).isoformat()})
        self.assertEqual(len(s['services'].rows), 0); self.assertEqual(len(s['assignments'].rows), 0)
        self.assertEqual(len(s['register'].rows), 2)  # register is not date filtered
        _, s = self.sections({'category': str(self.cat.pk + 999)})
        self.assertEqual(len(s['register'].rows), 0)
        self.assertEqual(self.client.get(reverse('ITAMS:reports') + f'?category={self.cat.pk}').status_code, 200)

    def test_bad_filters_do_not_crash(self):
        f = parse_filters({'date_from': '2024-13-45', 'date_to': 'junk', 'category': 'x'})
        self.assertEqual((f['date_from'], f['date_to'], f['category']), (None, None, None))
        self.assertEqual(len(f['errors']), 2)
        f = parse_filters({'date_from': '2024-05-02', 'date_to': '2024-05-01'})
        self.assertLess(f['date_from'], f['date_to']); self.assertEqual(len(f['errors']), 1)
        r = self.client.get(reverse('ITAMS:reports') + '?date_from=2024-13-45&category=zzz')
        self.assertEqual(r.status_code, 200)
        self.assertIn('not a valid date', ''.join(str(m) for m in r.context['messages']))

    def test_excel_export(self):
        AssetService.objects.filter(vendor='Other Co').update(vendor='=HYPERLINK("http://evil","x")')
        r = self.client.get(reverse('ITAMS:reports_export', args=['xlsx']))
        self.assertEqual(r.status_code, 200)
        self.assertIn('spreadsheetml', r['Content-Type'])
        self.assertIn('.xlsx', r['Content-Disposition'])
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames[0], 'Summary')
        self.assertIn('Asset register', wb.sheetnames)
        ws = wb['Service records']
        self.assertEqual([c.value for c in ws[1]][:3], ['Asset code', 'Asset', 'Vendor'])
        vendors = [ws.cell(i, 3) for i in range(2, 4)]
        evil = [c for c in vendors if str(c.value).startswith('=')][0]
        self.assertEqual(evil.data_type, 's')  # stays text, never a formula
        reg = wb['Asset register']
        self.assertEqual(reg.cell(2, 8).value, 1000.0)  # money is a real number
        self.assertIn('৳', reg.cell(2, 8).number_format)  # ...shown with the taka sign
        self.assertTrue(reg.cell(2, 7).is_date)

    def test_single_section_and_pdf_export(self):
        r = self.client.get(reverse('ITAMS:reports_export', args=['pdf']) + '?section=warranty')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b'%PDF'))
        self.assertIn('-warranty-', r['Content-Disposition'])
        r = self.client.get(reverse('ITAMS:reports_export', args=['pdf']))
        self.assertTrue(r.content.startswith(b'%PDF'))
        r = self.client.get(reverse('ITAMS:reports_export', args=['xlsx']) + '?section=status')
        self.assertEqual(load_workbook(io.BytesIO(r.content)).sheetnames, ['Summary', 'Assets by status'])

    def test_taka_sign_on_screen_and_tk_in_pdf(self):
        from ITAMS.exports import _pdf_text
        self.assertEqual(_pdf_text('৳1,000.00'), 'Tk 1,000.00')
        page = self.client.get(reverse('ITAMS:reports'))
        self.assertContains(page, '৳1,000.00')
        dash = self.client.get(reverse('ITAMS:dashboard'))
        self.assertContains(dash, '৳1,501')
        self.assertContains(self.client.get(reverse('ITAMS:module_list', args=['services'])), '৳40.00')  # service cost column
        detail = self.client.get(reverse('ITAMS:asset_detail', args=[self.laptop.pk]))
        self.assertContains(detail, '৳1,000.00')
        self.assertTrue(self.client.get(reverse('ITAMS:reports_export', args=['pdf'])).content.startswith(b'%PDF'))

    def test_special_characters_survive_pdf(self):
        Asset.objects.filter(pk=self.laptop.pk).update(name='R&D <b>laptop</b> "x"')
        r = self.client.get(reverse('ITAMS:reports_export', args=['pdf']))
        self.assertEqual(r.status_code, 200)

    def test_export_errors_and_login(self):
        self.assertEqual(self.client.get(reverse('ITAMS:reports_export', args=['csv'])).status_code, 404)
        self.assertEqual(self.client.get(reverse('ITAMS:reports_export', args=['pdf']) + '?section=nope').status_code, 404)
        self.client.logout()
        r = self.client.get(reverse('ITAMS:reports_export', args=['pdf']))
        self.assertEqual(r.status_code, 302)

    def test_read_only_user_can_export(self):
        User.objects.create_user('viewer', 'v@x.com', 'pw')
        self.client.login(username='viewer', password='pw')
        self.assertEqual(self.client.get(reverse('ITAMS:reports_export', args=['xlsx'])).status_code, 200)

    def test_empty_database_reports(self):
        AssetService.objects.all().delete(); AssetDamage.objects.all().delete(); AssetAssignment.objects.all().delete()
        Asset.objects.all().delete()
        self.assertEqual(self.client.get(reverse('ITAMS:reports')).status_code, 200)
        self.assertEqual(self.client.get(reverse('ITAMS:reports_export', args=['pdf'])).status_code, 200)
        self.assertEqual(self.client.get(reverse('ITAMS:reports_export', args=['xlsx'])).status_code, 200)

    def test_warranty_assets_uses_latest_date_and_skips_retired(self):
        today = timezone.localdate()
        svc(self.laptop, warranty_until=today + timedelta(days=200))  # a newer, longer warranty replaces the 10 day one
        self.assertEqual(list(warranty_assets(today, today + timedelta(days=30))), [])
        Asset.objects.filter(pk=self.switch.pk).update(status='Retired')
        self.assertEqual(list(warranty_assets(today - timedelta(days=100), today + timedelta(days=1))), [])

    def media_boxes(self, pdf):
        import re
        return {(round(float(a)), round(float(b))) for a, b in re.findall(rb'/MediaBox \[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]', pdf)}

    def test_pdf_pages_are_a4(self):
        A4_UPRIGHT, A4_SIDEWAYS = (595, 842), (842, 595)
        boxes = self.media_boxes(self.client.get(reverse('ITAMS:reports_export', args=['pdf'])).content)
        self.assertTrue(boxes <= {A4_UPRIGHT, A4_SIDEWAYS}, boxes)
        self.assertIn(A4_UPRIGHT, boxes)      # the report itself is upright A4
        self.assertIn(A4_SIDEWAYS, boxes)     # the 11-column asset register is on sideways A4
        narrow = self.client.get(reverse('ITAMS:reports_export', args=['pdf']) + '?section=status').content
        self.assertEqual(self.media_boxes(narrow), {A4_UPRIGHT})
        wide = self.client.get(reverse('ITAMS:reports_export', args=['pdf']) + '?section=register').content
        self.assertEqual(self.media_boxes(wide), {A4_SIDEWAYS})

    def test_excel_is_a4_and_fits_page_width(self):
        wb = load_workbook(io.BytesIO(self.client.get(reverse('ITAMS:reports_export', args=['xlsx'])).content))
        for ws in wb.worksheets:
            self.assertEqual(ws.page_setup.paperSize, 9, ws.title)  # 9 = A4
            self.assertTrue(ws.sheet_properties.pageSetUpPr.fitToPage)
            self.assertEqual(ws.page_setup.fitToWidth, 1)
            self.assertEqual(ws.page_setup.orientation, 'landscape' if ws.max_column >= 9 else 'portrait', ws.title)
        self.assertEqual(wb['Asset register'].print_title_rows, '$1:$1')


class WarrantyAlertTests(ITAMSBase):
    def setUp(self):
        super().setUp()
        User.objects.filter(username='admin').update(email='boss@example.com')
        today = timezone.localdate()
        svc(self.laptop, warranty_until=today + timedelta(days=12))
        svc(self.switch, warranty_until=today + timedelta(days=90))

    def run_cmd(self, *args):
        out = io.StringIO()
        call_command('send_warranty_alerts', *args, stdout=out, stderr=io.StringIO())
        return out.getvalue()

    def test_sends_one_digest_to_admins(self):
        out = self.run_cmd()
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ['boss@example.com'])
        self.assertIn('1 warranty ending within 30 days', m.subject)
        self.assertIn('A1', m.body); self.assertNotIn('A2', m.body)
        self.assertIn('12 days left', m.body)
        self.assertEqual(m.alternatives[0][1], 'text/html')
        self.assertIn('Sent warranty alert', out)

    def test_days_option_widens_window(self):
        self.run_cmd('--days', '120')
        self.assertIn('2 warranties', mail.outbox[0].subject)

    def test_nothing_to_send(self):
        out = self.run_cmd('--days', '5')
        self.assertEqual(mail.outbox, []); self.assertIn('nothing to send', out)

    def test_dry_run_sends_nothing(self):
        out = self.run_cmd('--dry-run')
        self.assertEqual(mail.outbox, []); self.assertIn('A1', out); self.assertIn('boss@example.com', out)

    @override_settings(WARRANTY_ALERT_RECIPIENTS=['it@example.com', 'ops@example.com'])
    def test_configured_recipients_win(self):
        self.run_cmd()
        self.assertEqual(mail.outbox[0].to, ['it@example.com', 'ops@example.com'])

    def test_no_recipients_is_an_error(self):
        User.objects.filter(username='admin').update(email='')
        with self.assertRaises(CommandError):
            self.run_cmd()
        self.assertEqual(mail.outbox, [])

    def test_bad_days_value(self):
        with self.assertRaises(CommandError):
            self.run_cmd('--days', '0')

    def test_html_is_escaped_and_links_use_site_url(self):
        Asset.objects.filter(pk=self.laptop.pk).update(name='<script>alert(1)</script>')
        with override_settings(SITE_URL='https://itams.example.com'):
            self.run_cmd()
        html = mail.outbox[0].alternatives[0][0]
        self.assertNotIn('<script>', html)
        self.assertIn(f'https://itams.example.com/assets/{self.laptop.pk}/', html)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='127.0.0.1', EMAIL_PORT=1, EMAIL_TIMEOUT=2)
    def test_delivery_failure_fails_loudly(self):
        with self.assertRaises(CommandError):
            self.run_cmd()

