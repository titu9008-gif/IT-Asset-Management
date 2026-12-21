from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone

class Department(models.Model):
    department_id=models.AutoField(primary_key=True)
    name=models.CharField(max_length=120,unique=True)
    description=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: db_table='departments'; ordering=['name']; managed=False
    def __str__(self): return self.name

class Employee(models.Model):
    STATUS=[('Active','Active'),('Inactive','Inactive')]
    employee_id=models.AutoField(primary_key=True)
    employee_code=models.CharField(max_length=30,unique=True)
    first_name=models.CharField(max_length=80)
    last_name=models.CharField(max_length=80,blank=True)
    email=models.EmailField(unique=True)
    phone=models.CharField(max_length=30,blank=True)
    designation=models.CharField(max_length=100,blank=True)
    department=models.ForeignKey(Department,on_delete=models.PROTECT,related_name='employees')
    joining_date=models.DateField(null=True,blank=True)
    status=models.CharField(max_length=20,choices=STATUS,default='Active')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: db_table='employees'; ordering=['employee_code']; managed=False
    @property
    def full_name(self): return f'{self.first_name} {self.last_name}'.strip()
    def __str__(self): return f'{self.employee_code} - {self.full_name}'

class AssetCategory(models.Model):
    category_id=models.AutoField(primary_key=True)
    name=models.CharField(max_length=100,unique=True)
    description=models.TextField(blank=True)
    class Meta: db_table='asset_categories'; ordering=['name']; managed=False
    def __str__(self): return self.name

class Asset(models.Model):
    TYPES=[('Personal','Personal'),('Infrastructure','Infrastructure')]
    STATUSES=[('Available','Available'),('Assigned','Assigned'),('Under Service','Under Service'),('Damaged','Damaged'),('Retired','Retired')]
    asset_id=models.AutoField(primary_key=True)
    asset_code=models.CharField(max_length=50,unique=True)
    name=models.CharField(max_length=150)
    asset_type=models.CharField(max_length=20,choices=TYPES)
    category=models.ForeignKey(AssetCategory,on_delete=models.PROTECT,related_name='assets')
    serial_number=models.CharField(max_length=100,blank=True)
    purchase_date=models.DateField()
    purchase_cost=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    status=models.CharField(max_length=30,choices=STATUSES,default='Available')
    department=models.ForeignKey(Department,on_delete=models.PROTECT,null=True,blank=True,related_name='infrastructure_assets')
    location=models.CharField(max_length=150,blank=True)
    description=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta: db_table='assets'; ordering=['asset_code']; managed=False
    def clean(self):
        if self.asset_type=='Infrastructure' and not (self.department_id or self.location):
            raise ValidationError('Infrastructure assets need a Department or Location.')
        if self.asset_type=='Personal' and self.department_id:
            raise ValidationError('Personal assets are assigned to employees, not directly to a department.')
    def sync_status(self):
        """Recompute status from open services, unresolved damage and active assignment.
        Retired assets are never changed automatically."""
        self.refresh_from_db(fields=['status'])
        if self.status=='Retired': return
        if self.services.filter(status__in=['Open','In Progress']).exists(): new='Under Service'
        elif self.damage_reports.exclude(status='Resolved').exists(): new='Damaged'
        elif self.assignments.filter(status='Assigned').exists(): new='Assigned'
        else: new='Available'
        if new!=self.status:
            Asset.objects.filter(pk=self.pk).update(status=new,updated_at=timezone.now())
            self.status=new
    @property
    def warranty_until(self):
        """Latest warranty end date recorded on any service record for this asset (or None)."""
        return self.services.exclude(warranty_until__isnull=True).aggregate(latest=models.Max('warranty_until'))['latest']
    def __str__(self): return f'{self.asset_code} - {self.name}'

class AssetAssignment(models.Model):
    STATUSES=[('Assigned','Assigned'),('Returned','Returned')]
    assignment_id=models.AutoField(primary_key=True)
    asset=models.ForeignKey(Asset,on_delete=models.PROTECT,related_name='assignments')
    employee=models.ForeignKey(Employee,on_delete=models.PROTECT,related_name='asset_assignments')
    assigned_date=models.DateField(default=timezone.localdate)
    expected_return_date=models.DateField(null=True,blank=True)
    actual_return_date=models.DateField(null=True,blank=True)
    status=models.CharField(max_length=20,choices=STATUSES,default='Assigned')
    remarks=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: db_table='asset_assignments'; ordering=['-assigned_date','-assignment_id']; managed=False
    def clean(self):
        errors={}
        if self.asset_id:
            if self.asset.asset_type!='Personal': errors['asset']='Infrastructure assets cannot be assigned to employees.'
            elif self.status=='Assigned':
                # Status is only checked for a new assignment or when the asset is changed,
                # so an existing active assignment can still be edited while its asset is being serviced.
                original=AssetAssignment.objects.filter(pk=self.pk,status='Assigned').values_list('asset_id',flat=True).first() if self.pk else None
                if original!=self.asset_id and self.asset.status in ['Under Service','Damaged','Retired']:
                    errors['asset']='This asset cannot be assigned in its current status.'
                if AssetAssignment.objects.filter(asset=self.asset,status='Assigned').exclude(pk=self.pk).exists():
                    errors['asset']='This asset already has an active assignment.'
        if self.status=='Assigned' and not self.pk and self.employee_id and self.employee.status!='Active':
            errors['employee']='Inactive employees cannot receive new assets.'
        if self.status=='Returned' and not self.actual_return_date: errors['actual_return_date']='Return date is required for returned assets.'
        if self.status=='Assigned' and self.actual_return_date: errors['actual_return_date']='Remove the return date or set the status to Returned.'
        if self.assigned_date:
            if self.expected_return_date and self.expected_return_date<self.assigned_date: errors['expected_return_date']='Expected return date cannot be before the assigned date.'
            if self.actual_return_date and self.actual_return_date<self.assigned_date: errors['actual_return_date']='Return date cannot be before the assigned date.'
        if errors: raise ValidationError(errors)
    def __str__(self): return f'{self.asset} → {self.employee}'

class AssetService(models.Model):
    STATUSES=[('Open','Open'),('In Progress','In Progress'),('Completed','Completed')]
    service_id=models.AutoField(primary_key=True)
    asset=models.ForeignKey(Asset,on_delete=models.PROTECT,related_name='services')
    vendor=models.CharField(max_length=150)
    service_date=models.DateField()
    warranty_until=models.DateField(null=True,blank=True)
    cost=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    description=models.TextField()
    status=models.CharField(max_length=20,choices=STATUSES,default='Open')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: db_table='asset_services'; ordering=['-service_date']; managed=False
    def __str__(self): return f'{self.asset} - {self.vendor}'

class AssetDamage(models.Model):
    STATUSES=[('Reported','Reported'),('Under Review','Under Review'),('Resolved','Resolved')]
    damage_id=models.AutoField(primary_key=True)
    asset=models.ForeignKey(Asset,on_delete=models.PROTECT,related_name='damage_reports')
    reported_date=models.DateField(default=timezone.localdate)
    reported_by=models.CharField(max_length=120,blank=True)
    description=models.TextField()
    resolution=models.TextField(blank=True)
    status=models.CharField(max_length=20,choices=STATUSES,default='Reported')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: db_table='asset_damages'; ordering=['-reported_date']; managed=False
    def __str__(self): return f'Damage: {self.asset} ({self.status})'


class DamagePhoto(models.Model):
    """Photo proof attached to a damage report. The (resized) image is stored in the database so it
    survives redeploys without needing a separate file volume."""
    photo_id=models.AutoField(primary_key=True)
    # db_constraint=False: asset_damages is created by the SQL import, not by migrations.
    damage=models.ForeignKey(AssetDamage,on_delete=models.CASCADE,related_name='photos',db_constraint=False)
    image=models.BinaryField(editable=False)
    content_type=models.CharField(max_length=40,default='image/jpeg')
    filename=models.CharField(max_length=150,blank=True)
    uploaded_by=models.CharField(max_length=150,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: db_table='damage_photos'; ordering=['created_at','photo_id']
    def __str__(self): return f'Photo {self.photo_id} for damage {self.damage_id}'
