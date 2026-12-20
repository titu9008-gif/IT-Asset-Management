from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum,Count,Q
from django.db import transaction
import io,re
import segno
from django.conf import settings
from django.http import Http404,HttpResponse
from django.urls import reverse
from django.utils import timezone
from .reports import parse_filters,build_report
from .exports import build_xlsx,build_pdf
from django.shortcuts import render,redirect,get_object_or_404
from django.views.decorators.http import require_POST
from .models import Department,Employee,AssetCategory,Asset,AssetAssignment,AssetService,AssetDamage
from .permissions import admin_required
from .forms import DepartmentForm,EmployeeForm,AssetCategoryForm,AssetForm,AssignmentForm,ServiceForm,DamageForm

@login_required
def dashboard(request):
 context={'departments':Department.objects.count(),'employees':Employee.objects.count(),'assets':Asset.objects.count(),
 'assigned':Asset.objects.filter(status='Assigned').count(),'available':Asset.objects.filter(status='Available').count(),
 'service':Asset.objects.filter(status='Under Service').count(),'damaged':Asset.objects.filter(status='Damaged').count(),
 'recent_assets':Asset.objects.select_related('category').order_by('-created_at')[:6],
 'recent_assignments':AssetAssignment.objects.select_related('asset','employee').order_by('-created_at')[:5]}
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
@admin_required
def module_create(request,slug):
 model,Form,title,key,single=get_module(slug); form=Form(request.POST or None)
 if request.method=='POST' and form.is_valid():
  try: form.save(); messages.success(request,f'{single} created successfully.'); return redirect('ITAMS:module_list',slug=slug)
  except Exception as e: form.add_error(None,str(e))
 return render(request,'ITAMS/form.html',{'form':form,'title':'Add '+single,'cancel_url':'ITAMS:module_list','slug':slug})
@admin_required
def module_update(request,slug,pk):
 model,Form,title,key,single=get_module(slug); obj=get_object_or_404(model,pk=pk); form=Form(request.POST or None,instance=obj)
 if request.method=='POST' and form.is_valid():
  try: form.save(); messages.success(request,f'{single} updated successfully.'); return redirect('ITAMS:module_list',slug=slug)
  except Exception as e: form.add_error(None,str(e))
 return render(request,'ITAMS/form.html',{'form':form,'title':'Edit '+single,'cancel_url':'ITAMS:module_list','slug':slug})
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
