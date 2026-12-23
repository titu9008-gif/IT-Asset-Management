from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum,Count,Q,Max
from django.db.models.functions import ExtractYear
from django.db import transaction
import io,re
import segno
from django.conf import settings
from django.http import Http404,HttpResponse
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal
from .reports import parse_filters,build_report,warranty_assets
from .exports import build_xlsx,build_pdf
from django.shortcuts import render,redirect,get_object_or_404
from django.views.decorators.http import require_POST
from .models import Department,Employee,AssetCategory,Asset,AssetAssignment,AssetService,AssetDamage,DamagePhoto
from .images import process_photo,PhotoError,MAX_PHOTOS_PER_REPORT
from .permissions import admin_required
from .forms import DepartmentForm,EmployeeForm,AssetCategoryForm,AssetForm,AssignmentForm,ServiceForm,DamageForm

def _pct(rows,key):
 """Add a 0-100 `pct` to each row, relative to the biggest value of `key`."""
 top=max([r[key] for r in rows] or [0]) or 1
 for r in rows: r['pct']=round(r[key]*100/top)
 return rows

def _dashboard_details(today):
 """Extra, real-data panels for the dashboard (categories, purchase years, departments, open jobs)."""
 cats=_pct(list(Asset.objects.values('category__name').annotate(n=Count('asset_id'),v=Sum('purchase_cost')).order_by('-n','category__name')[:6]),'n')
 years=_pct(list(Asset.objects.annotate(y=ExtractYear('purchase_date')).values('y').annotate(n=Count('asset_id'),v=Sum('purchase_cost')).order_by('-y')[:6]),'n')[::-1]
 depts=_pct(list(Department.objects.annotate(emp=Count('employees',distinct=True),
   held=Count('employees__asset_assignments',filter=Q(employees__asset_assignments__status='Assigned'),distinct=True)).filter(emp__gt=0).order_by('-emp','name').values('name','emp','held')[:6]),'emp')
 open_services=AssetService.objects.filter(status__in=['Open','In Progress'])
 open_damages=AssetDamage.objects.exclude(status='Resolved')
 return {'categories':cats,'years':years,'dept_rows':depts,
  'open_services':open_services.select_related('asset').order_by('service_date')[:4],'open_services_count':open_services.count(),
  'open_damages':open_damages.select_related('asset').annotate(photo_count=Count('photos')).order_by('-reported_date','-damage_id')[:4],'open_damages_count':open_damages.count(),
  'overdue_count':AssetAssignment.objects.filter(status='Assigned',expected_return_date__lt=today).count(),
  'expired_warranties':Asset.objects.exclude(status='Retired').annotate(w=Max('services__warranty_until')).filter(w__lt=today).count()}

@login_required
def dashboard(request):
 today=timezone.localdate()
 counts={r['status']:r['n'] for r in Asset.objects.values('status').annotate(n=Count('asset_id'))}
 total=sum(counts.values())
 statuses=[(n,counts.get(n,0),c) for n,c in [('Available','green'),('Assigned','blue'),('Under Service','amber'),('Damaged','red'),('Retired','slate')]]
 warranties=[]
 for a in warranty_assets(today,today+timedelta(days=90))[:4]:
  a.days_left=(a.w-today).days; warranties.append(a)
 context={'departments':Department.objects.count(),'employees':Employee.objects.count(),'assets':total,
 'assigned':counts.get('Assigned',0),'available':counts.get('Available',0),
 'service':counts.get('Under Service',0),'damaged':counts.get('Damaged',0),
 'attention':counts.get('Under Service',0)+counts.get('Damaged',0),
 'statuses':statuses,'today':today,
 'purchase_value':Asset.objects.aggregate(t=Sum('purchase_cost'))['t'] or Decimal('0'),
 'service_spend':AssetService.objects.aggregate(t=Sum('cost'))['t'] or Decimal('0'),
 'attention_assets':Asset.objects.filter(status__in=['Damaged','Under Service']).select_related('category').order_by('-updated_at')[:5],
 'warranties':warranties,
 'recent_assets':Asset.objects.select_related('category').order_by('-created_at')[:5],
 'recent_assignments':AssetAssignment.objects.select_related('asset','employee').order_by('-created_at')[:5]}
 context.update(_dashboard_details(today))
 return render(request,'ITAMS/dashboard.html',context)

# slug: (model, form, plural title, primary key name, singular title)
MODULES={
 'departments':(Department,DepartmentForm,'Departments','department_id','Department'),
 'employees':(Employee,EmployeeForm,'Employees','employee_id','Employee'),
 'categories':(AssetCategory,AssetCategoryForm,'Asset Categories','category_id','Asset Category'),
 'assets':(Asset,AssetForm,'Assets','asset_id','Asset'),
 'assignments':(AssetAssignment,AssignmentForm,'Asset Assignments','assignment_id','Asset Assignment'),
 'services':(AssetService,ServiceForm,'Asset Servicing','service_id','Service Record'),
 'damages':(AssetDamage,DamageForm,'Asset Damage','damage_id','Damage Report'),
}
def get_module(slug):
 if slug not in MODULES: raise Http404('Unknown module')
 return MODULES[slug]
LABELS={'departments':['Department','Description'],'employees':['Employee Code','Name','Email','Department','Status'],
'categories':['Category','Description'],'assets':['Asset Code','Name','Type','Category','Serial Number','Status'],
'assignments':['Asset','Employee','Assigned Date','Return Date','Status'],
'services':['Asset','Vendor','Service Date','Cost','Status'],'damages':['Asset','Reported Date','Reported By','Status']}
FIELDS={'departments':['name','description'],'employees':['employee_code','full_name','email','department','status'],
'categories':['name','description'],'assets':['asset_code','name','asset_type','category','serial_number','status'],
'assignments':['asset','employee','assigned_date','actual_return_date','status'],
'services':['asset','vendor','service_date','cost','status'],'damages':['asset','reported_date','reported_by','status']}
# Fields searched by the list-page search box (relations use a text field of the related table;
# a plain icontains lookup on a ForeignKey raises FieldError).
SEARCH={'departments':['name','description'],
'employees':['employee_code','first_name','last_name','email','department__name','status'],
'categories':['name','description'],
'assets':['asset_code','name','asset_type','category__name','serial_number','status'],
'assignments':['asset__asset_code','asset__name','employee__employee_code','employee__first_name','employee__last_name','status'],
'services':['asset__asset_code','asset__name','vendor','status'],
'damages':['asset__asset_code','asset__name','reported_by','status']}
@login_required
def module_list(request,slug):
 model,form,title,pk,single=get_module(slug)
 qs=model.objects.select_related(*[f.name for f in model._meta.get_fields() if f.many_to_one])
 search=request.GET.get('q','').strip()
 if search:
  filters=Q()
  for f in SEARCH[slug]: filters |= Q(**{f+'__icontains':search})
  qs=qs.filter(filters)
 return render(request,'ITAMS/module_list.html',{'slug':slug,'title':title,'objects':qs,'fields':FIELDS[slug],'labels':LABELS[slug],'search':search})
def _collect_photos(request,existing=0):
 """Read and validate pictures from the form (field name 'photos'). Returns (list of (filename,jpeg bytes),list of error texts)."""
 files=request.FILES.getlist('photos'); photos=[]; errors=[]
 if len(files)>MAX_PHOTOS_PER_REPORT-existing:
  errors.append(f'You can attach at most {MAX_PHOTOS_PER_REPORT} photos to a report ({existing} already attached, {len(files)} chosen).'); return photos,errors
 for f in files:
  try: photos.append((f.name[:150],process_photo(f)))
  except PhotoError as e: errors.append(str(e))
 return photos,errors
def _save_with_photos(request,form,slug,existing=0):
 """Validate photos first, then save the record and its photos together. Returns True on success; otherwise errors are on the form."""
 photos,errors=_collect_photos(request,existing) if slug=='damages' else ([],[])
 for e in errors: form.add_error(None,e)
 if errors: return False
 try:
  with transaction.atomic():
   obj=form.save()
   for name,data in photos: DamagePhoto.objects.create(damage=obj,image=data,filename=name,uploaded_by=request.user.get_username())
 except Exception as e: form.add_error(None,str(e)); return False
 return len(photos)
def _form_context(form,title,slug,damage=None):
 return {'form':form,'title':title,'cancel_url':'ITAMS:module_list','slug':slug,'photos_enabled':slug=='damages','max_photos':MAX_PHOTOS_PER_REPORT,'photo_count':damage.photos.count() if damage else 0}
@admin_required
def module_create(request,slug):
 model,Form,title,key,single=get_module(slug); form=Form(request.POST or None)
 if request.method=='POST' and form.is_valid():
  ok=_save_with_photos(request,form,slug)
  if ok is not False:
   messages.success(request,f'{single} created successfully'+(f' with {ok} photo{"s" if ok!=1 else ""}.' if ok else '.')); return redirect('ITAMS:module_list',slug=slug)
 return render(request,'ITAMS/form.html',_form_context(form,'Add '+single,slug))
@admin_required
def module_update(request,slug,pk):
 model,Form,title,key,single=get_module(slug); obj=get_object_or_404(model,pk=pk); form=Form(request.POST or None,instance=obj)
 if request.method=='POST' and form.is_valid():
  ok=_save_with_photos(request,form,slug,obj.photos.count() if slug=='damages' else 0)
  if ok is not False:
   messages.success(request,f'{single} updated successfully'+(f' and {ok} photo{"s" if ok!=1 else ""} added.' if ok else '.')); return redirect('ITAMS:module_list',slug=slug)
 return render(request,'ITAMS/form.html',_form_context(form,'Edit '+single,slug,obj if slug=='damages' else None))
@admin_required
@require_POST
def module_delete(request,slug,pk):
 model,Form,title,key,single=get_module(slug); obj=get_object_or_404(model,pk=pk)
 asset=obj.asset if hasattr(obj,'asset_id') else None
 try:
  with transaction.atomic():
   obj.delete()
   if asset: asset.sync_status()  # e.g. deleting an active assignment frees the asset again
  messages.success(request,'Record deleted.')
 except Exception: messages.error(request,'This record is linked to historical records and cannot be deleted.')
 return redirect('ITAMS:module_list',slug=slug)
@login_required
def reports(request):
 f=parse_filters(request.GET); data=build_report(f)
 for e in f['errors']: messages.warning(request,e)
 q=request.GET.copy(); q.pop('section',None)
 return render(request,'ITAMS/reports.html',{**data,'filters':f,'categories':AssetCategory.objects.all(),'query':q.urlencode()})
@login_required
def reports_export(request,fmt):
 """Download the report as Excel (xlsx) or PDF. ?section=<key> exports one table, default is everything; filters are kept."""
 if fmt not in ('xlsx','pdf'): raise Http404('Unknown export format')
 data=build_report(parse_filters(request.GET)); key=request.GET.get('section','all'); sections=data['sections']
 if key!='all':
  sections=[s for s in sections if s.key==key]
  if not sections: raise Http404('Unknown report section')
 body=build_xlsx(data,sections) if fmt=='xlsx' else build_pdf(data,sections)
 ctype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if fmt=='xlsx' else 'application/pdf'
 name='itams-report%s-%s.%s'%('' if key=='all' else '-'+key,timezone.localtime().strftime('%Y%m%d-%H%M'),fmt)
 resp=HttpResponse(body,content_type=ctype); resp['Content-Disposition']='attachment; filename="%s"'%name
 return resp

# ---------- Asset detail page and QR codes ----------
def asset_url(request,asset):
 """Absolute address of the asset detail page (what the QR code opens)."""
 path=reverse('ITAMS:asset_detail',args=[asset.pk])
 return (settings.SITE_URL+path) if settings.SITE_URL else request.build_absolute_uri(path)
def _qr(request,asset): return segno.make(asset_url(request,asset),error='m')
@login_required
def asset_detail(request,pk):
 asset=get_object_or_404(Asset.objects.select_related('category','department'),pk=pk)
 return render(request,'ITAMS/asset_detail.html',{'asset':asset,'warranty_until':asset.warranty_until,
  'current':asset.assignments.select_related('employee').filter(status='Assigned').first(),
  'assignments':asset.assignments.select_related('employee')[:10],'services':asset.services.all()[:10],'damages':asset.damage_reports.all()[:10],
  'qr_uri':_qr(request,asset).svg_data_uri(scale=6,border=1)})
@login_required
def asset_qr(request,pk):
 asset=get_object_or_404(Asset,pk=pk); buf=io.BytesIO(); _qr(request,asset).save(buf,kind='png',scale=10,border=2)
 resp=HttpResponse(buf.getvalue(),content_type='image/png')
 if request.GET.get('download'): resp['Content-Disposition']='attachment; filename="%s-qr.png"'%(re.sub(r'[^A-Za-z0-9_.-]+','_',asset.asset_code) or 'asset')
 return resp
@login_required
def asset_labels(request):
 """Printable sheet of QR labels. ?ids=1,2,3 limits it to chosen assets; ?q= reuses the list search."""
 qs=Asset.objects.select_related('category')
 ids=[int(i) for i in request.GET.get('ids','').split(',') if i.strip().isdigit()]
 if ids: qs=qs.filter(pk__in=ids)
 elif request.GET.get('q','').strip():
  q=request.GET['q'].strip(); filters=Q()
  for f in SEARCH['assets']: filters|=Q(**{f+'__icontains':q})
  qs=qs.filter(filters)
 labels=[{'asset':a,'qr':_qr(request,a).svg_data_uri(scale=4,border=1)} for a in qs]
 return render(request,'ITAMS/asset_labels.html',{'labels':labels})

# ---------- Damage report photo proof ----------
@login_required
def damage_detail(request,pk):
 damage=get_object_or_404(AssetDamage.objects.select_related('asset'),pk=pk)
 return render(request,'ITAMS/damage_detail.html',{'damage':damage,'photos':damage.photos.only('photo_id','filename','created_at','uploaded_by'),'max_photos':MAX_PHOTOS_PER_REPORT})
@admin_required
@require_POST
def damage_photo_upload(request,pk):
 damage=get_object_or_404(AssetDamage,pk=pk); files=request.FILES.getlist('photos')
 if not files: messages.error(request,'Choose at least one picture first.'); return redirect('ITAMS:damage_detail',pk=pk)
 room=MAX_PHOTOS_PER_REPORT-damage.photos.count()
 if room<=0: messages.error(request,f'This report already has the maximum of {MAX_PHOTOS_PER_REPORT} photos.'); return redirect('ITAMS:damage_detail',pk=pk)
 added=0
 for f in files[:room]:
  try: data=process_photo(f)
  except PhotoError as e: messages.error(request,str(e)); continue
  DamagePhoto.objects.create(damage=damage,image=data,filename=f.name[:150],uploaded_by=request.user.get_username()); added+=1
 if len(files)>room: messages.warning(request,f'Only {room} more photo(s) fit on this report; the rest were skipped.')
 if added: messages.success(request,f'{added} photo{"s" if added!=1 else ""} added.')
 return redirect('ITAMS:damage_detail',pk=pk)
@login_required
def damage_photo(request,pk,photo_pk):
 photo=get_object_or_404(DamagePhoto,pk=photo_pk,damage_id=pk)
 resp=HttpResponse(bytes(photo.image),content_type='image/jpeg')
 resp['X-Content-Type-Options']='nosniff'; resp['Cache-Control']='private, max-age=3600'
 return resp
@admin_required
@require_POST
def damage_photo_delete(request,pk,photo_pk):
 get_object_or_404(DamagePhoto,pk=photo_pk,damage_id=pk).delete(); messages.success(request,'Photo removed.')
 return redirect('ITAMS:damage_detail',pk=pk)
