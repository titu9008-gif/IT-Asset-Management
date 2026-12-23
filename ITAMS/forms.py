from django import forms
from django.db import transaction
from .models import Department,Employee,AssetCategory,Asset,AssetAssignment,AssetService,AssetDamage

class StyledModelForm(forms.ModelForm):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for field in self.fields.values():
            old=field.widget.attrs.get('class','')
            field.widget.attrs['class']=(old+' form-control').strip()
            if isinstance(field.widget,forms.CheckboxInput): field.widget.attrs['class']='form-check-input'
            if isinstance(field.widget,forms.Select): field.widget.attrs['class']='form-select'

class DepartmentForm(StyledModelForm):
 class Meta: model=Department; fields=['name','description']
class EmployeeForm(StyledModelForm):
 class Meta: model=Employee; fields=['employee_code','first_name','last_name','email','phone','designation','department','joining_date','status']; widgets={'joining_date':forms.DateInput(attrs={'type':'date'})}
class AssetCategoryForm(StyledModelForm):
 class Meta: model=AssetCategory; fields=['name','description']
class AssetForm(StyledModelForm):
 class Meta: model=Asset; labels={'purchase_cost':'Purchase cost (৳)'}; fields=['asset_code','name','asset_type','category','serial_number','purchase_date','purchase_cost','status','department','location','description']; widgets={'purchase_date':forms.DateInput(attrs={'type':'date'}),'purchase_cost':forms.NumberInput(attrs={'min':'0','step':'0.01'})}
 def clean(self):
  data=super().clean()
  if data.get('asset_type')=='Infrastructure' and not (data.get('department') or data.get('location')): self.add_error('location','Provide a department or location for infrastructure assets.')
  if data.get('asset_type')=='Personal' and data.get('department'): self.add_error('department','Personal assets are assigned through Asset Assignment.')
  return data
class AssetStatusSyncMixin:
    """After saving, recompute the status of the asset (and of the previous asset if it was changed)."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._original_asset_id=self.instance.asset_id if self.instance.pk else None
    def save(self,commit=True):
        if not commit: return super().save(commit=False)
        with transaction.atomic():
            obj=super().save(commit=True)
            obj.asset.sync_status()
            if self._original_asset_id and self._original_asset_id!=obj.asset_id:
                Asset.objects.get(pk=self._original_asset_id).sync_status()
        return obj

class AssignmentForm(AssetStatusSyncMixin,StyledModelForm):
 class Meta: model=AssetAssignment; fields=['asset','employee','assigned_date','expected_return_date','actual_return_date','status','remarks']; widgets={'assigned_date':forms.DateInput(attrs={'type':'date'}),'expected_return_date':forms.DateInput(attrs={'type':'date'}),'actual_return_date':forms.DateInput(attrs={'type':'date'})}
 # Business rules live in AssetAssignment.clean() (run automatically by ModelForm validation).
class ServiceForm(AssetStatusSyncMixin,StyledModelForm):
 class Meta: model=AssetService; labels={'cost':'Cost (৳)'}; fields=['asset','vendor','service_date','warranty_until','cost','description','status']; widgets={'service_date':forms.DateInput(attrs={'type':'date'}),'warranty_until':forms.DateInput(attrs={'type':'date'}),'cost':forms.NumberInput(attrs={'min':'0','step':'0.01'})}
class DamageForm(AssetStatusSyncMixin,StyledModelForm):
 class Meta: model=AssetDamage; fields=['asset','reported_date','reported_by','description','resolution','status']; widgets={'reported_date':forms.DateInput(attrs={'type':'date'})}
