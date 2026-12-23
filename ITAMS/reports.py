"""Report data for the Reports page and the Excel / PDF exports.

`build_report()` returns the same sections for all three outputs, so what you see on screen is
exactly what you download. Cell values stay raw (Decimal, date, int, str); formatting is done by
the template filter `cell` or by the exporters.
"""
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, Max, Prefetch, Q, Sum
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import Asset, AssetAssignment, AssetCategory, AssetDamage, AssetService, Department

ZERO = Decimal('0')
CURRENCY = '৳'   # Bangladeshi taka
STATUS_ORDER = [s for s, _ in Asset.STATUSES]
WARRANTY_EXPIRED_LOOKBACK_DAYS = 180
WARRANTY_LOOKAHEAD_DAYS = 90


@dataclass
class Section:
    key: str
    title: str
    headers: list
    rows: list = field(default_factory=list)   # each row: {'cells': [...], 'css': ''}
    numeric: set = field(default_factory=set)  # column indexes that are numbers (right aligned)
    badges: set = field(default_factory=set)   # column indexes rendered as coloured status pills
    note: str = ''
    totals: list = None                        # optional totals row, same length as headers


def _money0(value):
    """Whole-number money for the headline cards (tables keep the exact decimals)."""
    return f'{CURRENCY}{value.quantize(Decimal(1), rounding=ROUND_HALF_UP):,}'


def _row(cells, css=''):
    return {'cells': cells, 'css': css}


def parse_filters(params):
    """Read ?date_from=&date_to=&category= safely. Bad input is ignored and reported."""
    f = {'date_from': None, 'date_to': None, 'category': None, 'errors': []}
    for key, label in (('date_from', 'start date'), ('date_to', 'end date')):
        raw = (params.get(key) or '').strip()
        if raw:
            try:
                f[key] = parse_date(raw)
            except ValueError:
                f[key] = None
            if f[key] is None:
                f['errors'].append(f'The {label} "{raw}" is not a valid date (use YYYY-MM-DD) and was ignored.')
    cat = (params.get('category') or '').strip()
    if cat.isdigit():
        f['category'] = int(cat)
    if f['date_from'] and f['date_to'] and f['date_from'] > f['date_to']:
        f['date_from'], f['date_to'] = f['date_to'], f['date_from']
        f['errors'].append('The start date was after the end date, so the two were swapped.')
    return f


def warranty_assets(start, end, assets=None):
    """Non-retired assets whose latest recorded warranty end date is within [start, end].

    Returns a queryset of Asset annotated with `w` (that date), ordered soonest first.
    """
    assets = Asset.objects.all() if assets is None else assets
    return (assets.exclude(status='Retired')
            .annotate(w=Max('services__warranty_until'))
            .filter(w__isnull=False, w__gte=start, w__lte=end)
            .select_related('category', 'department').order_by('w', 'asset_code'))


def build_report(f):
    today = timezone.localdate()
    cat, d1, d2 = f['category'], f['date_from'], f['date_to']

    def in_range(qs, field_name):
        if d1:
            qs = qs.filter(**{field_name + '__gte': d1})
        if d2:
            qs = qs.filter(**{field_name + '__lte': d2})
        return qs

    assets = Asset.objects.all()
    if cat:
        assets = assets.filter(category_id=cat)

    sections = []

    # 1. Assets by status ---------------------------------------------------------------
    agg = {r['status']: r for r in assets.values('status').annotate(n=Count('asset_id'), cost=Sum('purchase_cost')).order_by('status')}
    rows = [_row([s, agg.get(s, {}).get('n', 0), agg.get(s, {}).get('cost') or ZERO]) for s in STATUS_ORDER]
    total_assets = sum(r['cells'][1] for r in rows)
    total_cost = sum((r['cells'][2] for r in rows), ZERO)
    sections.append(Section('status', 'Assets by status', ['Status', 'Assets', 'Purchase value'], rows,
                            numeric={1, 2}, badges={0}, totals=['Total', total_assets, total_cost]))

    # 2. Assets by category -------------------------------------------------------------
    cats = AssetCategory.objects.all()
    if cat:
        cats = cats.filter(pk=cat)
    cats = cats.annotate(
        total=Count('assets'),
        available=Count('assets', filter=Q(assets__status='Available')),
        assigned=Count('assets', filter=Q(assets__status='Assigned')),
        service=Count('assets', filter=Q(assets__status='Under Service')),
        damaged=Count('assets', filter=Q(assets__status='Damaged')),
        retired=Count('assets', filter=Q(assets__status='Retired')),
        cost=Sum('assets__purchase_cost')).order_by('name')
    rows = [_row([c.name, c.total, c.available, c.assigned, c.service, c.damaged, c.retired, c.cost or ZERO]) for c in cats]
    sections.append(Section('category', 'Assets by category',
                            ['Category', 'Total', 'Available', 'Assigned', 'Under service', 'Damaged', 'Retired', 'Purchase value'],
                            rows, numeric=set(range(1, 8)),
                            totals=['Total'] + [sum(r['cells'][i] for r in rows) for i in range(1, 7)] + [sum((r['cells'][7] for r in rows), ZERO)]))

    # 3. Departments --------------------------------------------------------------------
    infra_q = Q(infrastructure_assets__category_id=cat) if cat else Q()
    held_q = Q(employees__asset_assignments__status='Assigned')
    if cat:
        held_q &= Q(employees__asset_assignments__asset__category_id=cat)
    depts = Department.objects.annotate(
        employees_total=Count('employees', distinct=True),
        employees_active=Count('employees', filter=Q(employees__status='Active'), distinct=True),
        infra=Count('infrastructure_assets', filter=infra_q, distinct=True),
        held=Count('employees__asset_assignments', filter=held_q, distinct=True)).order_by('name')
    rows = [_row([d.name, d.employees_total, d.employees_active, d.infra, d.held]) for d in depts]
    sections.append(Section('department', 'Departments',
                            ['Department', 'Employees', 'Active employees', 'Infrastructure assets', 'Assets held by staff'], rows,
                            numeric={1, 2, 3, 4},
                            totals=['Total'] + [sum(r['cells'][i] for r in rows) for i in range(1, 5)]))

    # 4. Current assignments ------------------------------------------------------------
    asg = AssetAssignment.objects.filter(status='Assigned').select_related('asset', 'employee__department')
    if cat:
        asg = asg.filter(asset__category_id=cat)
    asg = list(in_range(asg, 'assigned_date'))
    asg.sort(key=lambda a: (not (a.expected_return_date and a.expected_return_date < today), a.assigned_date))
    rows, overdue_count = [], 0
    for a in asg:
        overdue = bool(a.expected_return_date and a.expected_return_date < today)
        overdue_count += overdue
        rows.append(_row([a.asset.asset_code, a.asset.name, a.employee.full_name, a.employee.department.name, a.assigned_date,
                          a.expected_return_date, (today - a.assigned_date).days, 'Overdue' if overdue else ''],
                         'danger-row' if overdue else ''))
    sections.append(Section('assignments', 'Current assignments',
                            ['Asset code', 'Asset', 'Employee', 'Department', 'Assigned', 'Expected return', 'Days held', 'Return'],
                            rows, numeric={6}, badges={7},
                            note='Assets that are out right now. Overdue = expected return date has passed.'))

    # 5. Service records and spend ------------------------------------------------------
    svc = AssetService.objects.select_related('asset')
    if cat:
        svc = svc.filter(asset__category_id=cat)
    svc = in_range(svc, 'service_date')
    svc_rows = list(svc.order_by('-service_date', '-service_id'))
    rows = [_row([s.asset.asset_code, s.asset.name, s.vendor, s.service_date, s.warranty_until, s.cost, s.status]) for s in svc_rows]
    service_spend = sum((s.cost for s in svc_rows), ZERO)
    sections.append(Section('services', 'Service records',
                            ['Asset code', 'Asset', 'Vendor', 'Service date', 'Warranty until', 'Cost', 'Status'], rows,
                            numeric={5}, badges={6}, totals=['Total', None, None, None, None, service_spend, None],
                            note='Filtered by service date.'))
    vendors = svc.order_by().values('vendor').annotate(jobs=Count('service_id'), cost=Sum('cost')).order_by('-cost', 'vendor')
    rows = [_row([v['vendor'], v['jobs'], v['cost'] or ZERO]) for v in vendors]
    sections.append(Section('vendors', 'Service spend by vendor', ['Vendor', 'Jobs', 'Total cost'], rows, numeric={1, 2},
                            totals=['Total', sum(r['cells'][1] for r in rows), service_spend], note='Filtered by service date.'))

    # 6. Warranty tracker ---------------------------------------------------------------
    rows, expiring_30 = [], 0
    for a in warranty_assets(today - timedelta(days=WARRANTY_EXPIRED_LOOKBACK_DAYS),
                             today + timedelta(days=WARRANTY_LOOKAHEAD_DAYS), assets):
        days = (a.w - today).days
        if days < 0:
            state, css = 'Expired', 'danger-row'
        elif days <= 30:
            state, css = 'Expiring in 30 days', 'warn-row'
            expiring_30 += 1
        else:
            state, css = 'Expiring in 90 days', ''
        rows.append(_row([a.asset_code, a.name, a.category.name, a.w, days, state], css))
    sections.append(Section('warranty', 'Warranty tracker', ['Asset code', 'Asset', 'Category', 'Warranty until', 'Days left', 'State'],
                            rows, numeric={4}, badges={5},
                            note=f'Latest warranty date per asset: expired in the last {WARRANTY_EXPIRED_LOOKBACK_DAYS} days or '
                                 f'ending in the next {WARRANTY_LOOKAHEAD_DAYS} days. Retired assets are skipped.'))

    # 7. Damage reports -----------------------------------------------------------------
    dmg = AssetDamage.objects.select_related('asset')
    if cat:
        dmg = dmg.filter(asset__category_id=cat)
    dmg = list(in_range(dmg, 'reported_date').order_by('-reported_date', '-damage_id'))
    rows = [_row([d.asset.asset_code, d.asset.name, d.reported_date, d.reported_by, d.status, d.description, d.resolution],
                 '' if d.status == 'Resolved' else 'warn-row') for d in dmg]
    sections.append(Section('damages', 'Damage reports',
                            ['Asset code', 'Asset', 'Reported', 'Reported by', 'Status', 'Description', 'Resolution'], rows,
                            badges={4}, note='Filtered by reported date. Highlighted rows are not resolved yet.'))
    open_damage = AssetDamage.objects.exclude(status='Resolved')
    open_service = AssetService.objects.filter(status__in=['Open', 'In Progress'])
    if cat:
        open_damage, open_service = open_damage.filter(asset__category_id=cat), open_service.filter(asset__category_id=cat)

    # 8. Full asset register ------------------------------------------------------------
    register = (assets.select_related('category', 'department').annotate(w=Max('services__warranty_until'))
                .prefetch_related(Prefetch('assignments', queryset=AssetAssignment.objects.filter(status='Assigned').select_related('employee'),
                                           to_attr='active_assignments')).order_by('asset_code'))
    rows = []
    for a in register:
        holder = a.active_assignments[0].employee if a.active_assignments else None
        rows.append(_row([a.asset_code, a.name, a.asset_type, a.category.name, a.serial_number, a.status, a.purchase_date,
                          a.purchase_cost, (a.department.name if a.department else a.location), str(holder) if holder else '', a.w]))
    sections.append(Section('register', 'Asset register',
                            ['Asset code', 'Asset', 'Type', 'Category', 'Serial', 'Status', 'Purchased', 'Cost', 'Department / location',
                             'Assigned to', 'Warranty until'], rows, numeric={7}, badges={2, 5}, totals=['Total', None, None, None, None, None, None, total_cost, None, None, None]))

    kpis = [
        {'label': 'Assets', 'value': total_assets, 'icon': 'laptop', 'tone': 'g3'},
        {'label': 'Purchase value', 'value': _money0(total_cost), 'icon': 'cash-coin', 'tone': 'g2'},
        {'label': 'Assigned now', 'value': len(asg), 'icon': 'person-check-fill', 'tone': 'g4'},
        {'label': 'Overdue returns', 'value': overdue_count, 'icon': 'alarm-fill', 'tone': 'g1'},
        {'label': 'Warranty ending in 30 days', 'value': expiring_30, 'icon': 'shield-exclamation', 'tone': 'g1'},
        {'label': 'Open services', 'value': open_service.count(), 'icon': 'wrench-adjustable', 'tone': 'g2'},
        {'label': 'Unresolved damage', 'value': open_damage.count(), 'icon': 'exclamation-triangle-fill', 'tone': 'g1'},
        {'label': 'Service spend', 'value': _money0(service_spend), 'icon': 'receipt', 'tone': 'g3'},
    ]
    parts = []
    if d1 or d2:
        parts.append(f"Dates: {d1 or 'start'} to {d2 or 'today'}")
    if cat:
        name = AssetCategory.objects.filter(pk=cat).values_list('name', flat=True).first()
        parts.append(f'Category: {name or cat}')
    return {'kpis': kpis, 'sections': sections, 'generated': timezone.localtime(),
            'filter_text': ' · '.join(parts) or 'No filters (all records)'}


def format_cell(value):
    """Human text for a raw cell value (used on screen and in the PDF)."""
    from datetime import date, datetime
    if value is None or value == '':
        return '—'
    if isinstance(value, Decimal):
        return f'{CURRENCY}{value:,.2f}'
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M')
    if isinstance(value, date):
        return value.isoformat()
    return str(value)
