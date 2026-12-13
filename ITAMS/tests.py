from datetime import date, timedelta
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from .models import (Department, Employee, AssetCategory, Asset, AssetAssignment,
                     AssetService, AssetDamage)

MODELS = [Department, Employee, AssetCategory, Asset, AssetAssignment, AssetService, AssetDamage]


class ITAMSBase(TestCase):
    @classmethod
    def setUpClass(cls):
        # The ITAMS models are unmanaged (tables come from database/it_asset_management.sql),
        # so the test database needs the tables created explicitly.
        existing = connection.introspection.table_names()
        with connection.schema_editor() as editor:
            for m in MODELS:
                if m._meta.db_table not in existing:
                    editor.create_model(m)
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.dept = Department.objects.create(name='IT')
        cls.emp = Employee.objects.create(employee_code='E1', first_name='A', last_name='B', email='a@x.com', department=cls.dept)
        cls.cat = AssetCategory.objects.create(name='Laptop')
        cls.laptop = Asset.objects.create(asset_code='A1', name='Laptop', asset_type='Personal', category=cls.cat, purchase_date=date(2024, 1, 1))
        cls.switch = Asset.objects.create(asset_code='A2', name='Switch', asset_type='Infrastructure', category=cls.cat,
                                          purchase_date=date(2024, 1, 1), department=cls.dept)
        cls.user = User.objects.create_superuser('admin', 'a@a.com', 'pw')

    def setUp(self):
        self.client.login(username='admin', password='pw')


class PageTests(ITAMSBase):
    def test_every_page_renders(self):
        for name in ['dashboard', 'reports']:
            self.assertEqual(self.client.get(reverse(f'ITAMS:{name}')).status_code, 200)
        for slug in ['departments', 'employees', 'categories', 'assets', 'assignments', 'services', 'damages']:
            self.assertEqual(self.client.get(reverse('ITAMS:module_list', args=[slug])).status_code, 200, slug)
            self.assertEqual(self.client.get(reverse('ITAMS:module_create', args=[slug])).status_code, 200, slug)
            self.assertEqual(self.client.get(reverse('ITAMS:module_list', args=[slug]) + '?q=a').status_code, 200, slug)

    def test_unknown_module_is_404(self):
        self.assertEqual(self.client.get('/nothing/').status_code, 404)

    def test_search_finds_related_fields(self):
        AssetAssignment.objects.create(asset=self.laptop, employee=self.emp)
        r = self.client.get(reverse('ITAMS:module_list', args=['assignments']) + '?q=E1')
        self.assertEqual(len(r.context['objects']), 1)

    def test_success_message_uses_singular_title(self):
        r = self.client.post(reverse('ITAMS:module_create', args=['categories']), {'name': 'Dock', 'description': ''}, follow=True)
        self.assertIn('Asset Category created successfully.', [m.message for m in r.context['messages']])


class AssignmentRuleTests(ITAMSBase):
    def post_assignment(self, **kw):
        data = {'asset': self.laptop.pk, 'employee': self.emp.pk, 'assigned_date': '2024-02-01', 'status': 'Assigned', 'remarks': ''}
        data.update(kw)
        return self.client.post(reverse('ITAMS:module_create', args=['assignments']), data)

    def test_assign_marks_asset_assigned_and_return_frees_it(self):
        self.assertEqual(self.post_assignment().status_code, 302)
        self.laptop.refresh_from_db(); self.assertEqual(self.laptop.status, 'Assigned')
        a = AssetAssignment.objects.get()
        self.client.post(reverse('ITAMS:module_update', args=['assignments', a.pk]),
                         {'asset': self.laptop.pk, 'employee': self.emp.pk, 'assigned_date': '2024-02-01',
                          'actual_return_date': '2024-03-01', 'status': 'Returned', 'remarks': ''})
        self.laptop.refresh_from_db(); self.assertEqual(self.laptop.status, 'Available')

    def test_infrastructure_cannot_be_assigned(self):
        r = self.post_assignment(asset=self.switch.pk)
        self.assertEqual(r.status_code, 200); self.assertFalse(AssetAssignment.objects.exists())

    def test_no_double_active_assignment(self):
        self.post_assignment(); self.assertEqual(self.post_assignment().status_code, 200)
        self.assertEqual(AssetAssignment.objects.count(), 1)

    def test_blocked_statuses(self):
        for st in ['Under Service', 'Damaged', 'Retired']:
            Asset.objects.filter(pk=self.laptop.pk).update(status=st)
            self.assertEqual(self.post_assignment().status_code, 200, st)
        self.assertFalse(AssetAssignment.objects.exists())

    def test_returned_requires_date_and_inactive_employee_blocked(self):
        self.assertEqual(self.post_assignment(status='Returned').status_code, 200)
        Employee.objects.filter(pk=self.emp.pk).update(status='Inactive')
        self.assertEqual(self.post_assignment().status_code, 200)
        self.assertFalse(AssetAssignment.objects.exists())

    def test_return_before_assigned_date_rejected(self):
        r = self.post_assignment(status='Returned', actual_return_date='2024-01-01')
        self.assertEqual(r.status_code, 200)

    def test_returning_a_damaged_asset_keeps_it_damaged(self):
        self.post_assignment()
        a = AssetAssignment.objects.get()
        d = {'asset': self.laptop.pk, 'reported_date': '2024-02-05', 'description': 'cracked', 'status': 'Reported', 'resolution': '', 'reported_by': ''}
        self.client.post(reverse('ITAMS:module_create', args=['damages']), d)
        self.laptop.refresh_from_db(); self.assertEqual(self.laptop.status, 'Damaged')
        r = self.client.post(reverse('ITAMS:module_update', args=['assignments', a.pk]),
                             {'asset': self.laptop.pk, 'employee': self.emp.pk, 'assigned_date': '2024-02-01',
                              'actual_return_date': '2024-03-01', 'status': 'Returned', 'remarks': ''})
        self.assertEqual(r.status_code, 302)  # returning a damaged asset must be allowed
        self.laptop.refresh_from_db(); self.assertEqual(self.laptop.status, 'Damaged')

    def test_deleting_active_assignment_frees_asset(self):
        self.post_assignment(); a = AssetAssignment.objects.get()
        self.client.post(reverse('ITAMS:module_delete', args=['assignments', a.pk]))
        self.laptop.refresh_from_db(); self.assertEqual(self.laptop.status, 'Available')


class StatusSyncTests(ITAMSBase):
    def test_service_cycle_restores_assigned_status(self):
        AssetAssignment.objects.create(asset=self.laptop, employee=self.emp)
        self.laptop.sync_status(); self.assertEqual(self.laptop.status, 'Assigned')
        s = {'asset': self.laptop.pk, 'vendor': 'V', 'service_date': '2024-05-01', 'cost': '10', 'description': 'fix', 'status': 'Open'}
        self.client.post(reverse('ITAMS:module_create', args=['services']), s)
        self.laptop.refresh_from_db(); self.assertEqual(self.laptop.status, 'Under Service')
        svc = AssetService.objects.get()
        s['status'] = 'Completed'
        self.client.post(reverse('ITAMS:module_update', args=['services', svc.pk]), s)
        self.laptop.refresh_from_db()
        # still held by the employee, so it must go back to Assigned, not Available
        self.assertEqual(self.laptop.status, 'Assigned')

    def test_damage_resolved_makes_asset_available(self):
        d = {'asset': self.switch.pk, 'reported_date': '2024-05-01', 'description': 'x', 'status': 'Reported', 'resolution': '', 'reported_by': ''}
        self.client.post(reverse('ITAMS:module_create', args=['damages']), d)
        self.switch.refresh_from_db(); self.assertEqual(self.switch.status, 'Damaged')
        dm = AssetDamage.objects.get(); d['status'] = 'Resolved'
        self.client.post(reverse('ITAMS:module_update', args=['damages', dm.pk]), d)
        self.switch.refresh_from_db(); self.assertEqual(self.switch.status, 'Available')

    def test_retired_asset_status_never_auto_changed(self):
        Asset.objects.filter(pk=self.switch.pk).update(status='Retired')
        s = {'asset': self.switch.pk, 'vendor': 'V', 'service_date': '2024-05-01', 'cost': '0', 'description': 'x', 'status': 'Open'}
        self.client.post(reverse('ITAMS:module_create', args=['services']), s)
        self.switch.refresh_from_db(); self.assertEqual(self.switch.status, 'Retired')
