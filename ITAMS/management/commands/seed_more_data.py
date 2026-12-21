"""Add a larger set of realistic sample records (employees, assets, assignments, services, damage reports).

    python manage.py seed_more_data            # add anything that is missing
    python manage.py seed_more_data --if-env   # only when SEED_MORE_DATA=true (used by the Railway start command)

Safe to run again: every record is looked up by its code / e-mail first, so nothing is duplicated and
existing records are never changed. Dates are relative to today so warranty alerts and overdue returns show up.
"""
import os
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from ITAMS.models import (Asset, AssetAssignment, AssetCategory, AssetDamage, AssetService, Department, Employee)

DEPARTMENTS = [('Information Technology', 'IT operations and infrastructure'), ('Finance', 'Accounts and finance'), ('Administration', 'Office administration'),
               ('Sales', 'Sales and customer relations'), ('Operations', 'Daily operations and logistics'), ('Marketing', 'Marketing and communications')]
CATEGORIES = [('Laptop', 'Portable computers'), ('Desktop', 'Desktop computers'), ('Monitor', 'Display devices'), ('Network Device', 'Routers and switches'),
              ('CCTV', 'Security cameras'), ('Peripheral', 'Keyboard, mouse and accessories'), ('Printer', 'Printers and scanners'), ('Mobile Phone', 'Phones and tablets'), ('Server', 'Servers and storage'),
              ('UPS / Power', 'Power backup devices'), ('Projector', 'Projectors and meeting-room displays')]
# code, first, last, email, phone, designation, department, joined (days ago), status
EMPLOYEES = [
    ('EMP-1006', 'Farhana', 'Rahman', 'farhana.rahman@example.com', '01710000006', 'Sales Manager', 'Sales', 1500, 'Active'),
    ('EMP-1007', 'Imran', 'Hossain', 'imran.hossain@example.com', '01710000007', 'Sales Executive', 'Sales', 700, 'Active'),
    ('EMP-1008', 'Sadia', 'Karim', 'sadia.karim@example.com', '01710000008', 'Operations Lead', 'Operations', 1900, 'Active'),
    ('EMP-1009', 'Arif', 'Chowdhury', 'arif.chowdhury@example.com', '01710000009', 'Logistics Officer', 'Operations', 900, 'Active'),
    ('EMP-1010', 'Tasnim', 'Sultana', 'tasnim.sultana@example.com', '01710000010', 'Marketing Executive', 'Marketing', 500, 'Active'),
    ('EMP-1011', 'Kamal', 'Uddin', 'kamal.uddin@example.com', '01710000011', 'Network Engineer', 'Information Technology', 1200, 'Active'),
    ('EMP-1012', 'Rubina', 'Begum', 'rubina.begum@example.com', '01710000012', 'Payroll Officer', 'Finance', 1700, 'Active'),
    ('EMP-1013', 'Jahid', 'Alam', 'jahid.alam@example.com', '01710000013', 'Support Technician', 'Information Technology', 2100, 'Inactive'),
]
# code, name, type, category, serial, bought (days ago), cost, department or '', location, description
ASSETS = [
    ('AST-0007', 'Lenovo ThinkPad T14', 'Personal', 'Laptop', 'LNV-T14-007', 420, 105000, '', '', 'Sales team laptop'),
    ('AST-0008', 'HP EliteBook 840', 'Personal', 'Laptop', 'HP-EB840-008', 610, 112000, '', '', 'Management laptop'),
    ('AST-0009', 'Dell OptiPlex 7010', 'Personal', 'Desktop', 'DL-OP7010-009', 800, 68000, '', '', 'Accounts desktop'),
    ('AST-0010', 'Dell Latitude 3440', 'Personal', 'Laptop', 'DL-3440-010', 300, 86000, '', '', 'Marketing laptop'),
    ('AST-0011', 'Apple MacBook Air M2', 'Personal', 'Laptop', 'APL-MBA-011', 520, 145000, '', '', 'Design laptop'),
    ('AST-0012', 'LG 27-inch Monitor', 'Personal', 'Monitor', 'LG-27-012', 450, 24500, '', '', '27 inch IPS monitor'),
    ('AST-0013', 'Dell 24-inch Monitor', 'Personal', 'Monitor', 'DL-24-013', 700, 17500, '', '', 'Full HD monitor'),
    ('AST-0014', 'Logitech MX Keys Keyboard', 'Personal', 'Peripheral', 'LOG-MXK-014', 300, 11500, '', '', 'Wireless keyboard'),
    ('AST-0015', 'Logitech MX Master Mouse', 'Personal', 'Peripheral', 'LOG-MXM-015', 300, 9800, '', '', 'Wireless mouse'),
    ('AST-0016', 'Samsung Galaxy A54', 'Personal', 'Mobile Phone', 'SAM-A54-016', 380, 42000, '', '', 'Field staff phone'),
    ('AST-0017', 'iPhone 13', 'Personal', 'Mobile Phone', 'APL-IP13-017', 650, 98000, '', '', 'Manager phone'),
    ('AST-0018', 'Samsung Galaxy Tab S8', 'Personal', 'Mobile Phone', 'SAM-TS8-018', 540, 76000, '', '', 'Sales presentation tablet'),
    ('AST-0019', 'HP LaserJet Pro M404', 'Infrastructure', 'Printer', 'HP-LJ404-019', 900, 38000, 'Administration', 'Front Office', 'Shared mono laser printer'),
    ('AST-0020', 'Epson EcoTank L3250', 'Infrastructure', 'Printer', 'EPS-L3250-020', 250, 27500, 'Finance', 'Accounts Room', 'Colour ink-tank printer'),
    ('AST-0021', 'Cisco Catalyst 2960 Switch', 'Infrastructure', 'Network Device', 'CSC-2960-021', 1100, 85000, 'Information Technology', 'Server Room', 'Access switch'),
    ('AST-0022', 'MikroTik RB4011 Router', 'Infrastructure', 'Network Device', 'MKT-4011-022', 700, 36000, 'Information Technology', 'Server Room', 'Edge router'),
    ('AST-0023', 'Ubiquiti UniFi AP', 'Infrastructure', 'Network Device', 'UBQ-UAP-023', 480, 14500, 'Operations', 'Warehouse', 'Wi-Fi access point'),
    ('AST-0024', 'Dell PowerEdge T150', 'Infrastructure', 'Server', 'DL-PE150-024', 840, 210000, 'Information Technology', 'Server Room', 'File and backup server'),
    ('AST-0025', 'APC Smart-UPS 1500VA', 'Infrastructure', 'UPS / Power', 'APC-SU1500-025', 950, 52000, 'Information Technology', 'Server Room', 'Server UPS'),
    ('AST-0026', 'Hikvision CCTV Camera', 'Infrastructure', 'CCTV', 'HK-CAM-026', 650, 12500, 'Operations', 'Warehouse Gate', 'Gate camera'),
    ('AST-0027', 'Hikvision 8-channel NVR', 'Infrastructure', 'CCTV', 'HK-NVR-027', 650, 24000, 'Operations', 'Warehouse Office', 'Camera recorder'),
    ('AST-0028', 'Epson EB-X49 Projector', 'Infrastructure', 'Projector', 'EPS-X49-028', 1300, 58000, 'Administration', 'Meeting Room 1', 'Meeting room projector'),
    ('AST-0029', 'Dell Latitude 5420 (old)', 'Personal', 'Laptop', 'DL-5420-029', 2300, 76000, '', '', 'Replaced, pending disposal'),
    ('AST-0030', 'HP 18-inch Monitor (old)', 'Personal', 'Monitor', 'HP-18-030', 2600, 9000, '', '', 'Replaced, pending disposal'),
]
RETIRED = {'AST-0029', 'AST-0030'}
# asset, employee, assigned (days ago), expected return (days from today, None = open), returned (days ago, None = still out), remarks
ASSIGNMENTS = [
    ('AST-0007', 'EMP-1006', 400, None, None, 'Sales manager laptop'),
    ('AST-0008', 'EMP-1008', 580, None, None, 'Operations lead laptop'),
    ('AST-0009', 'EMP-1012', 780, None, None, 'Payroll workstation'),
    ('AST-0010', 'EMP-1010', 280, -20, None, 'Short-term loan, return is overdue'),
    ('AST-0011', 'EMP-1010', 500, None, None, 'Design work'),
    ('AST-0012', 'EMP-1011', 430, None, None, 'Second monitor'),
    ('AST-0016', 'EMP-1009', 360, 30, None, 'Field delivery phone'),
    ('AST-0017', 'EMP-1006', 620, None, None, 'Manager phone'),
    ('AST-0013', 'EMP-1007', 650, None, 200, 'Returned when moved to remote work'),
    ('AST-0014', 'EMP-1003', 280, None, 100, 'Returned, keyboard replaced'),
    ('AST-0029', 'EMP-1013', 2200, None, 400, 'Returned on laptop upgrade'),
]
# asset, vendor, service date (days ago), warranty until (days from today), cost, description, status
SERVICES = [
    ('AST-0021', 'NetCore Solutions', 60, 45, 4200, 'Firmware upgrade and port check', 'Completed'),
    ('AST-0024', 'Dell Service Centre', 35, 20, 9500, 'Disk replacement and RAID rebuild', 'Completed'),
    ('AST-0025', 'PowerBack Ltd', 20, 300, 7800, 'Battery pack replacement', 'Completed'),
    ('AST-0019', 'PrintFix', 90, -15, 2800, 'Fuser and roller service', 'Completed'),
    ('AST-0028', 'AV Point', 10, None, 3200, 'Lamp replacement', 'In Progress'),
    ('AST-0026', 'TechCare Services', 5, None, 1800, 'Lens cleaning and night-vision check', 'Open'),
    ('AST-0008', 'HP Authorised Service', 150, 12, 6500, 'Battery and keyboard replacement', 'Completed'),
    ('AST-0017', 'iCare Mobile', 200, 120, 15500, 'Screen replacement', 'Completed'),
]
# asset, reported (days ago), by, description, resolution, status
DAMAGES = [
    ('AST-0010', 25, 'Tasnim Sultana', 'Hinge is loose and the screen wobbles when opened', '', 'Under Review'),
    ('AST-0016', 12, 'Arif Chowdhury', 'Phone dropped, back glass cracked but still works', '', 'Reported'),
    ('AST-0012', 160, 'Kamal Uddin', 'Dead pixels on the lower left corner', 'Panel replaced under warranty', 'Resolved'),
    ('AST-0023', 45, 'Sadia Karim', 'Access point lost power after a storm', 'Power adapter replaced', 'Resolved'),
]


class Command(BaseCommand):
    help = 'Add extra sample records. Safe to run more than once.'

    def add_arguments(self, parser):
        parser.add_argument('--if-env', action='store_true', help='Do nothing unless the SEED_MORE_DATA environment variable is "true".')

    @transaction.atomic
    def handle(self, *args, **opts):
        if opts['if_env'] and os.environ.get('SEED_MORE_DATA', '').strip().lower() != 'true':
            self.stdout.write('SEED_MORE_DATA is not "true" - skipping extra sample data.')
            return
        today = timezone.localdate()
        day = lambda n: today + timedelta(days=n)
        added = {}

        def bump(key, created):
            added[key] = added.get(key, 0) + int(created)

        depts = {}
        for name, desc in DEPARTMENTS:
            depts[name], c = Department.objects.get_or_create(name=name, defaults={'description': desc}); bump('departments', c)
        for d in Department.objects.all():
            depts.setdefault(d.name, d)
        cats = {}
        for name, desc in CATEGORIES:
            cats[name], c = AssetCategory.objects.get_or_create(name=name, defaults={'description': desc}); bump('categories', c)
        for c_ in AssetCategory.objects.all():
            cats.setdefault(c_.name, c_)
        emps = {}
        for code, first, last, email, phone, desig, dept, joined, status in EMPLOYEES:
            if dept not in depts:
                self.stderr.write(f'Skipping {code}: department "{dept}" does not exist.'); continue
            emps[code], c = Employee.objects.get_or_create(employee_code=code, defaults=dict(
                first_name=first, last_name=last, email=email, phone=phone, designation=desig, department=depts[dept], joining_date=day(-joined), status=status))
            bump('employees', c)
        for e in Employee.objects.all():
            emps.setdefault(e.employee_code, e)
        assets = {}
        for code, name, typ, cat, serial, bought, cost, dept, loc, desc in ASSETS:
            assets[code], c = Asset.objects.get_or_create(asset_code=code, defaults=dict(
                name=name, asset_type=typ, category=cats[cat], serial_number=serial, purchase_date=day(-bought), purchase_cost=Decimal(cost),
                status='Retired' if code in RETIRED else 'Available', department=depts[dept] if dept else None, location=loc, description=desc))
            bump('assets', c)
        for code, emp, given, due, back, remarks in ASSIGNMENTS:
            a, e = assets.get(code), emps.get(emp)
            if not a or not e or AssetAssignment.objects.filter(asset=a, employee=e, assigned_date=day(-given)).exists():
                continue
            AssetAssignment.objects.create(asset=a, employee=e, assigned_date=day(-given), expected_return_date=day(due) if due is not None else None,
                                           actual_return_date=day(-back) if back is not None else None, status='Returned' if back is not None else 'Assigned', remarks=remarks)
            bump('assignments', True)
        for code, vendor, ago, warranty, cost, desc, status in SERVICES:
            a = assets.get(code)
            if not a or AssetService.objects.filter(asset=a, vendor=vendor, description=desc).exists():
                continue
            AssetService.objects.create(asset=a, vendor=vendor, service_date=day(-ago), warranty_until=day(warranty) if warranty is not None else None,
                                        cost=Decimal(cost), description=desc, status=status)
            bump('services', True)
        for code, ago, by, desc, res, status in DAMAGES:
            a = assets.get(code)
            if not a or AssetDamage.objects.filter(asset=a, description=desc).exists():
                continue
            AssetDamage.objects.create(asset=a, reported_date=day(-ago), reported_by=by, description=desc, resolution=res, status=status)
            bump('damage reports', True)
        for a in assets.values():
            a.sync_status()
        summary = ', '.join(f'{n} {k}' for k, n in added.items() if n) or 'nothing new (already present)'
        self.stdout.write(self.style.SUCCESS(f'Extra sample data: added {summary}.'))
