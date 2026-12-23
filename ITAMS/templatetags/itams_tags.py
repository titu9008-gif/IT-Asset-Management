from django import template
from decimal import Decimal,InvalidOperation,ROUND_HALF_UP
from ITAMS.reports import format_cell,CURRENCY
register=template.Library()
@register.filter
def lookup(obj,field):
 value=obj
 for part in field.split('__'):
  try: value=getattr(value,part)
  except Exception: return ''
 return value

@register.filter
def badge(value):
 """Map a status/type string to a colour class, e.g. 'Under Service' -> b-amber."""
 v=str(value).strip().lower()
 m={'available':'green','active':'green','completed':'green','resolved':'green','returned':'slate','assigned':'blue','in progress':'blue','open':'amber','under service':'amber','under review':'amber','reported':'red','damaged':'red','retired':'slate','inactive':'slate','overdue':'red','expired':'red','expiring in 30 days':'amber','expiring in 90 days':'blue','personal':'violet','infrastructure':'cyan'}
 return 'b-'+m.get(v,'slate')

@register.filter
def cell(value):
 return format_cell(value)

@register.filter
def taka(value,places=0):
 """Money with the taka sign and thousands separators, e.g. ৳1,686,000 (places=2 for ৳1,234.50)."""
 try: d=Decimal(str(value))
 except (InvalidOperation,ValueError,TypeError): return value
 d=d.quantize(Decimal(1).scaleb(-int(places)),rounding=ROUND_HALF_UP)  # same rounding as the Reports page
 return f'{CURRENCY}{d:,.{int(places)}f}'
