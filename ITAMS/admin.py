from django.contrib import admin
from .models import Department,Employee,AssetCategory,Asset,AssetAssignment,AssetService,AssetDamage
for model in [Department,Employee,AssetCategory,Asset,AssetAssignment,AssetService,AssetDamage]:
 admin.site.register(model)
